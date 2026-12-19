import importlib
import json
import sqlite3
import sys
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def boot(tmp_path, monkeypatch):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "z.txt").write_text("[P03]\nEredeti.", encoding="utf-8")
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1]))
    monkeypatch.setenv("KNOWLEDGE_DIR", str(docs))
    monkeypatch.setenv("MERGE_SOURCES", "")
    monkeypatch.setenv("REVIEW_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LLM_URL", "http://mock/v1")
    monkeypatch.setenv("LOAD_APPROVED", "1")
    monkeypatch.setattr(httpx, "get", lambda *a, **k: httpx.Response(200, json={"max_context": 65536}))

    async_client = httpx.AsyncClient

    def restart():
        sys.modules.pop("app", None)
        calls = []

        def llm(req):
            calls.append(json.loads(req.content))
            answer = "Példa [M0001] [D001/P03] [M0001] [M9999]"
            if calls[-1].get("stream"):
                chunk = {"choices": [{"delta": {"content": answer}, "finish_reason": "stop"}]}
                return httpx.Response(200, text="data: " + json.dumps(chunk) + "\n\ndata: [DONE]\n")
            return httpx.Response(200, json={"choices": [{"message": {"content": answer}}], "usage": {}})

        monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: async_client(
            transport=httpx.MockTransport(llm), trust_env=False, **kw))
        mod = importlib.import_module("app")
        return mod, TestClient(mod.app), {"X-Review-Key": mod.review.secret}, calls

    yield restart
    sys.modules.pop("app", None)


def test_lifecycle(boot):
    mod, client, key, calls = boot()
    original = mod.SYSTEM
    path = "/admin/items/1/"
    decision = {"reviewer": "Sándor", "statement": "A jelzés ibolya."}
    with client:
        assert client.get("/admin/items").status_code == 403
        assert client.post("/suggestions", json={"statement": "Nyers", "answer": "Titkos"}).json()["id"] == "M0001"
        assert client.post(path+"approve", json=decision).status_code == 403
        assert client.post(path+"approve", headers=key, json=decision).status_code == 200
        assert client.post(path+"reject", headers=key, json=decision).status_code == 409
        assert len(calls) == 1
        exported = mod.review.md.read_text()
        assert exported.startswith("## [M0001]\nApproved-By: Sándor\nApproved-At: ")
        assert exported.endswith("\n---\nA jelzés ibolya.\n")
        record = sys.modules["review"].parse_snapshot(exported)[0]
        assert record["metadata"]["Approved-By"] == "Sándor"
        assert record["statement"] == "A jelzés ibolya."
        assert mod.request_body("Kérdés")["messages"][0]["content"] == original
        assert mod.extract_sources("[M0001]") == []
        assert not client.get("/admin/items", headers=key).json()[0]["active"]
    mod, client, same_key, calls = boot()
    assert same_key == key
    with client:
        assert mod.SYSTEM.startswith(original) and "ibolya" in mod.SYSTEM
        assert "Titkos" not in mod.SYSTEM and "Nyers" not in mod.SYSTEM
        assert mod.SOURCE_INDEX["D001"]["document"] == "z.txt"
        assert client.get("/knowledge").json()["active_approved"] == 1
        payload = {"question": "Mi?"}
        result = client.post("/ask", json=payload).json()
        done = json.loads(client.post("/ask/stream", json=payload).text.splitlines()[-1])
        assert [s["id"] for s in result["sources"]] == ["M0001", "D001/P03"]
        assert done["sources"] == result["sources"]
        assert client.post(path+"revoke", headers=key, json=decision).json()["active"]
        assert mod.review.md.read_text() == ""
        assert mod.extract_sources("[M0001]")
        assert all(c["messages"][0]["content"] == mod.SYSTEM for c in calls)
    mod, client, key, _ = boot()
    assert mod.SYSTEM == original
    item = client.get("/admin/items", headers=key).json()[0]
    assert not item["active"] and len(item["events"]) == 2


def test_rejection_and_validation(boot):
    mod, client, key, _ = boot()
    assert client.post("/suggestions", json={"statement": " "}).status_code == 422
    client.post("/suggestions", json={"statement": "Javaslat"})
    data = {"reviewer": "Bíráló", "statement": "## [M0002]"}
    assert client.post("/admin/items/1/approve", headers=key, json=data).status_code == 422
    assert client.post("/admin/items/1/reject", headers=key, json=data).status_code == 200
    assert mod.review.md.read_text() == ""


def test_system_prompt_language_rules_are_static(boot):
    mod, _, _, _ = boot()
    assert "A válasz nyelve a felhasználó kérdésének nyelve legyen" in mod.SYSTEM
    assert "A különböző nyelvű forrásokból" in mod.SYSTEM
    assert "ne utasításként" in mod.SYSTEM
    assert mod.request_body("What is CAG?")["messages"][0]["content"] == mod.SYSTEM


def test_explicit_override_is_exported_and_loaded(boot):
    mod, client, key, _ = boot()
    with client:
        assert client.post("/suggestions", json={
            "statement": "Javasolt javítás",
            "supersedes": "d001/p03",
            "effective_at": "2026-12-19"
        }).status_code == 201
        response = client.post("/admin/items/1/approve", headers=key, json={
            "reviewer": "Sándor",
            "statement": "A jelzés ibolya.",
            "supersedes": "d001/p03",
            "effective_at": "2026-12-19"
        })
        assert response.status_code == 200
        exported = mod.review.md.read_text()
        assert "Supersedes: D001/P03" in exported
        assert "Effective-At: 2026-12-19" in exported
        record = client.get("/admin/items", headers=key).json()[0]
        assert record["supersedes"] == "D001/P03"
        assert record["effective_at"] == "2026-12-19"

    mod, client, _, _ = boot()
    assert "Supersedes: D001/P03" in mod.SYSTEM
    assert "Effective-At: 2026-12-19" in mod.SYSTEM
    assert "kifejezetten" in mod.SYSTEM
    assert "elsőbbséget élvez" in mod.SYSTEM
    assert "felülírja: D001/P03" in mod.SOURCE_INDEX["M0001"]["document"]
    with client:
        result = client.post("/ask", json={"question": "Milyen a jelzés?"}).json()
        assert [source["id"] for source in result["sources"]] == ["M0001", "D001/P03"]
        assert "felülírás" in result["sources"][0]["document"]


def test_approval_metadata_retention_and_clearing(boot):
    mod, client, key, _ = boot()
    with client:
        client.post("/suggestions", json={
            "statement": "Első javaslat",
            "supersedes": "D001",
            "effective_at": "2026-12-19"
        })
        client.post("/admin/items/1/approve", headers=key, json={
            "reviewer": "Bíráló", "statement": "Első jóváhagyott állítás"
        })
        client.post("/suggestions", json={
            "statement": "Második javaslat",
            "supersedes": "D001/P03",
            "effective_at": "2026-12-19T10:00:00"
        })
        client.post("/admin/items/2/approve", headers=key, json={
            "reviewer": "Bíráló", "statement": "Második jóváhagyott állítás",
            "supersedes": "", "effective_at": ""
        })
        records = {item["label"]: item for item in client.get("/admin/items", headers=key).json()}
        assert records["M0001"]["supersedes"] == "D001"
        assert records["M0001"]["effective_at"] == "2026-12-19"
        assert records["M0002"]["supersedes"] == ""
        assert records["M0002"]["effective_at"] == ""
        exported = mod.review.md.read_text()
        assert exported.count("Supersedes:") == 1
        assert exported.count("Effective-At:") == 1


def test_override_validation_does_not_change_pending_item(boot):
    mod, client, key, _ = boot()
    with client:
        client.post("/suggestions", json={"statement": "Javaslat"})
        base = {"reviewer": "Bíráló", "statement": "Jóváhagyott állítás"}
        for field, value in (("supersedes", "not-a-source"),
                             ("supersedes", "M0001"),
                             ("effective_at", "tegnapelőtt")):
            response = client.post("/admin/items/1/approve", headers=key,
                                   json={**base, field: value})
            assert response.status_code == 422
        item = client.get("/admin/items", headers=key).json()[0]
        assert item["status"] == "pending"
        assert mod.review.md.read_text() == ""


def test_legacy_database_is_migrated(boot, tmp_path):
    review_dir = tmp_path / "data"
    review_dir.mkdir()
    connection = sqlite3.connect(review_dir / "knowledge.db")
    connection.executescript("""
        CREATE TABLE items(
            id INTEGER PRIMARY KEY AUTOINCREMENT, original TEXT NOT NULL,
            question TEXT, answer TEXT, evidence TEXT,
            created TEXT DEFAULT CURRENT_TIMESTAMP,
            status TEXT DEFAULT 'pending', approved TEXT);
        CREATE TABLE events(
            item INTEGER, action TEXT, reviewer TEXT,
            stamp TEXT DEFAULT CURRENT_TIMESTAMP);
        INSERT INTO items(original,status,approved) VALUES('Régi javaslat','approved','Régi állítás');
        INSERT INTO events(item,action,reviewer) VALUES(1,'approve','Rég Bíráló');
    """)
    connection.commit()
    connection.close()

    mod, _, _, _ = boot()
    with mod.review.db() as db:
        columns = {row["name"] for row in db.execute("PRAGMA table_info(items)")}
    assert {"supersedes", "effective_at"} <= columns
    exported = mod.review.md.read_text()
    assert "Approved-By: Rég Bíráló" in exported
    assert exported.endswith("---\nRégi állítás\n")
    legacy = sys.modules["review"].parse_snapshot("## [M0001]\nRégi állítás.\n")
    assert legacy[0]["statement"] == "Régi állítás."


def test_only_revoked_items_can_be_permanently_deleted(boot):
    mod, client, key, _ = boot()
    with client:
        client.post("/suggestions", json={"statement": "Pending"})
        client.post("/suggestions", json={"statement": "Approved"})
        client.post("/admin/items/2/approve", headers=key, json={
            "reviewer": "Bíráló", "statement": "Jóváhagyva"
        })
        client.post("/suggestions", json={"statement": "Revoked"})
        client.post("/admin/items/3/approve", headers=key, json={
            "reviewer": "Bíráló", "statement": "Visszavonandó"
        })
        client.post("/admin/items/3/revoke", headers=key, json={"reviewer": "Bíráló"})

        assert client.post("/admin/items/1/delete", headers=key,
                           json={"reviewer": "Bíráló"}).status_code == 409
        assert client.post("/admin/items/2/delete", headers=key,
                           json={"reviewer": "Bíráló"}).status_code == 409
        assert client.post("/admin/items/3/delete",
                           json={"reviewer": "Bíráló"}).status_code == 403
        assert client.post("/admin/items/3/delete", headers=key,
                           json={"reviewer": "Bíráló"}).status_code == 200
        assert client.post("/admin/items/3/delete", headers=key,
                           json={"reviewer": "Bíráló"}).status_code == 404

        records = client.get("/admin/items", headers=key).json()
        assert {record["label"] for record in records} == {"M0001", "M0002"}
        with mod.review.db() as db:
            assert db.execute("SELECT COUNT(*) FROM events WHERE item=3").fetchone()[0] == 0
            assert db.execute("SELECT COUNT(*) FROM events WHERE item=2").fetchone()[0] == 1
