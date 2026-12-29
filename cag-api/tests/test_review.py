import asyncio
import importlib
import json
import sqlite3
import sys
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient


class CallList(list):
    pass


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
        calls = CallList()
        answers = {"value": "Példa [M0001] [D001/P03] [M0001] [M9999]"}
        calls.answers = answers

        def llm(req):
            body = json.loads(req.content)
            body["_test_session_id"] = req.headers.get("x-session-id")
            body["_test_pin"] = req.headers.get("x-session-conversations")
            calls.append(body)
            answer = answers["value"]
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


def test_pdf_source_uses_original_name_and_url(boot, tmp_path, monkeypatch):
    archive = tmp_path / "pdf-archive"
    archive.mkdir()
    (archive / "z.pdf").write_bytes(b"%PDF-test")
    knowledge = tmp_path / "knowledge"
    knowledge.mkdir()
    url = "https://example.com/original.pdf"
    (knowledge / "z.pdf.url").write_text(url + "\n", encoding="utf-8")
    monkeypatch.setenv("SOURCE_ROOT", str(tmp_path))

    mod, client, _, _ = boot()

    assert mod.SOURCE_INDEX["D001"]["document"] == "z.pdf"
    assert mod.SOURCE_INDEX["D001"]["url"] == url
    assert mod.SOURCE_INDEX["D001/P03"]["document"] == "z.pdf"
    assert mod.SOURCE_INDEX["D001/P03"]["url"] == url
    result = client.post("/ask", json={"question": "Mi?"}).json()
    assert result["sources"][0]["document"] == "z.pdf"
    assert url in result["answer"]
    assert "z.txt" not in result["answer"]


def test_consecutive_pages_are_grouped_in_answer_and_sources(boot, tmp_path):
    docs = tmp_path / "docs"
    (docs / "alpha.txt").write_text(
        "".join(f"[P{number:02d}]\nOldal {number}.\n" for number in range(1, 6)),
        encoding="utf-8")
    mod, client, _, calls = boot()
    calls.answers["value"] = (
        "Összegzés [D001/P02] [D001/P03] [D001/P04].")

    result = client.post("/ask", json={"question": "Mi?"}).json()

    assert "[D001/2-4]" in result["answer"]
    assert "[D001/P02]" not in result["answer"]
    assert [source["id"] for source in result["sources"]] == ["D001/2-4"]
    assert result["sources"][0]["page_start"] == 2
    assert result["sources"][0]["page_end"] == 4
    assert "2–4. oldal" in result["answer"]


def test_page_gaps_split_ranges_and_documents_keep_order(boot, tmp_path):
    docs = tmp_path / "docs"
    (docs / "alpha.txt").write_text(
        "".join(f"[P{number:02d}]\nOldal {number}.\n" for number in (1, 2, 4, 5, 7)),
        encoding="utf-8")
    (docs / "beta.txt").write_text("[P01]\nBeta.\n", encoding="utf-8")
    mod, client, _, calls = boot()
    calls.answers["value"] = (
        "[D001/P01] [D001/P02] [D001/P04] [D001/P05] [D001/P07] "
        "[D002/P01] [D001/P01]")

    result = client.post("/ask", json={"question": "Mi?"}).json()

    assert "[D001/1-2] [D001/4-5] [D001/P07]" in result["answer"]
    assert [source["id"] for source in result["sources"]] == [
        "D001/1-2", "D001/4-5", "D001/P07", "D002/P01"]


def test_existing_ranges_are_normalized_and_invalid_pages_are_ignored(boot, tmp_path):
    docs = tmp_path / "docs"
    (docs / "alpha.txt").write_text(
        "[P01]\nEgy.\n[P02]\nKettő.\n[P04]\nNégy.\n", encoding="utf-8")
    mod, _, _, _ = boot()

    answer, sources = mod.normalized_citations(
        "[D001/P01-P02] [D001/02-04] [D001/P99] [D999/P01]")

    assert answer == "[D001/1-2] [D001/P04] [D001/P99] [D999/P01]"
    assert [source["id"] for source in sources] == ["D001/1-2", "D001/P04"]
    assert mod.normalized_citations(answer)[0] == answer


def test_unicode_ranges_and_model_source_section_are_replaced(boot, tmp_path):
    docs = tmp_path / "docs"
    (docs / "alpha.txt").write_text(
        "[P01]\nEgy.\n[P02]\nKettő.\n[P04]\nNégy.\n", encoding="utf-8")
    mod, _, _, _ = boot()
    raw = ("Összegzés [D001/P01–P02, D001/P04].\n\n"
           "**Források:** [D001] alpha.txt")

    answer, sources = mod.answer_with_sources(raw)

    assert "Összegzés [D001/1-2] [D001/P04]." in answer
    assert answer.count("Források:") == 1
    assert "[D001] alpha.txt" in answer
    assert [source["id"] for source in sources] == ["D001", "D001/1-2", "D001/P04"]


def test_stream_done_contains_normalized_answer_and_sources(boot, tmp_path):
    docs = tmp_path / "docs"
    (docs / "alpha.txt").write_text(
        "[P01]\nEgy.\n[P02]\nKettő.\n[P03]\nHárom.\n", encoding="utf-8")
    mod, client, _, calls = boot()
    calls.answers["value"] = "Összegzés [D001/P01] [D001/P02] [D001/P03]."

    response = client.post("/ask/stream", json={"question": "Mi?"})
    events = [json.loads(line) for line in response.text.splitlines() if line.strip()]

    assert "Összegzés [D001/1-3]." in events[-1]["answer"]
    assert "Források:\n\n- [D001/1-3] alpha.txt — 1–3. oldal" in events[-1]["answer"]
    assert [source["id"] for source in events[-1]["sources"]] == ["D001/1-3"]
    assert "".join(event.get("token", "") for event in events).endswith(
        "[D001/P01] [D001/P02] [D001/P03].")


def test_source_title_is_linked_in_answer(boot, tmp_path, monkeypatch):
    archive = tmp_path / "pdf-archive"
    archive.mkdir()
    (archive / "z.pdf").write_bytes(b"%PDF-test")
    knowledge = tmp_path / "knowledge"
    knowledge.mkdir()
    url = "https://example.com/original.pdf"
    title = "Jókai Mór, Az arany ember"
    (knowledge / "z.pdf.url").write_text(url + "\n", encoding="utf-8")
    (knowledge / "z.pdf.title").write_text(title + "\n", encoding="utf-8")
    monkeypatch.setenv("SOURCE_ROOT", str(tmp_path))

    mod, client, _, _ = boot()

    assert mod.SOURCE_INDEX["D001"]["document"] == title
    assert mod.SOURCE_INDEX["D001/P03"]["document"] == title
    result = client.post("/ask", json={"question": "Mi?"}).json()
    assert result["sources"][0]["document"] == title
    assert f"[{title} — 3. oldal]({url})" in result["answer"]


def test_html_source_uses_original_name_and_url(boot, tmp_path, monkeypatch):
    knowledge = tmp_path / "knowledge"
    knowledge.mkdir()
    (knowledge / "z.html").write_text("<html><body>HTML</body></html>", encoding="utf-8")
    (tmp_path / "docs" / "z.txt").write_text("Konvertált HTML.", encoding="utf-8")
    url = "https://example.com/original.html"
    (knowledge / "z.html.url").write_text(url + "\n", encoding="utf-8")
    monkeypatch.setenv("SOURCE_ROOT", str(tmp_path))

    mod, _, _, _ = boot()

    assert mod.SOURCE_INDEX["D001"]["document"] == "z.html"
    assert mod.SOURCE_INDEX["D001"]["url"] == url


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


def test_metadata_answers_use_verified_document_catalog(boot, tmp_path):
    docs = tmp_path / "docs"
    (docs / "alpha.txt").write_text("[P01]\nElső.\n[P02]\nMásodik.", encoding="utf-8")
    (docs / "beta.txt").write_text("[P01]\nHarmadik.\n[P03]\nNegyedik.", encoding="utf-8")
    mod, client, _, calls = boot()

    result = client.post("/ask", json={"question": "melyik könyvek érhetőek el?"}).json()
    assert "alpha.txt" in result["answer"] and "beta.txt" in result["answer"]
    assert {source["id"] for source in result["sources"]} == {"D001", "D002", "D003"}

    result = client.post("/ask", json={"question": "hány oldalt tartalmaz a beta?"}).json()
    assert "3 PDF-oldalt" in result["answer"]
    assert [source["id"] for source in result["sources"]] == ["D002"]

    result = client.post("/ask", json={"question": "melyik hányoldalas?"}).json()
    assert "2 PDF-oldal" in result["answer"] and "3 PDF-oldal" in result["answer"]
    assert len(calls) == 0


def test_metadata_stream_uses_document_id_not_page_citation(boot, tmp_path):
    docs = tmp_path / "docs"
    (docs / "alpha.txt").write_text("[P01]\nElső.\n[P02]\nMásodik.", encoding="utf-8")
    mod, client, _, calls = boot()

    response = client.post("/ask/stream", json={"question": "hány oldalas alpha?"})
    events = [json.loads(line) for line in response.text.splitlines() if line.strip()]
    assert events[-1]["sources"][0]["id"] == "D001"
    assert events[-1]["sources"][0]["page"] is None
    assert "2 PDF-oldalt" in "".join(event.get("token", "") for event in events)
    assert len(calls) == 0


def test_conversation_memory_keeps_last_three_pairs_and_preserves_system(boot):
    module, client, _, calls = boot()
    conversation_id = "memory-limit"
    for question in ("Első?", "Második?", "Harmadik?", "Negyedik?"):
        response = client.post("/ask", json={
            "question": question, "conversation_id": conversation_id})
        assert response.status_code == 200

    client.post("/ask", json={"question": "Ötödik?", "conversation_id": conversation_id})
    messages = calls[-1]["messages"]
    assert messages[0] == {"role": "system", "content": module.SYSTEM}
    history = messages[1:-1]
    assert [message["role"] for message in history] == ["user", "assistant"] * 3
    assert [message["content"] for message in history[::2]] == [
        "Második?", "Harmadik?", "Negyedik?"]
    assert all("Források:" not in message["content"]
               for message in history if message["role"] == "assistant")


def test_conversation_memory_is_isolated_and_optional(boot):
    module, client, _, calls = boot()
    client.post("/ask", json={"question": "A kérdés", "conversation_id": "a"})
    client.post("/ask", json={"question": "B kérdés", "conversation_id": "b"})
    client.post("/ask", json={"question": "A következő", "conversation_id": "a"})
    messages = calls[-1]["messages"]
    assert messages[1]["content"] == "A kérdés"
    assert messages[2]["role"] == "assistant"
    assert messages[3]["content"] == "A következő" + module.INTENT_GUIDANCE
    assert "B kérdés" not in [message["content"] for message in messages]

    client.post("/ask", json={"question": "Nincs azonosító"})
    assert len(calls[-1]["messages"]) == 2


@pytest.mark.parametrize("endpoint", ["/ask", "/ask/stream"])
def test_metadata_answers_are_conversation_memory(boot, endpoint):
    _, client, _, calls = boot()
    conversation_id = "metadata-memory"
    response = client.post(endpoint, json={
        "question": "hány oldalas z?", "conversation_id": conversation_id})
    assert response.status_code == 200
    assert not calls

    client.post("/ask", json={
        "question": "Mi a z.txt tartalma?", "conversation_id": conversation_id})
    messages = calls[-1]["messages"]
    assert len(messages) == 4
    assert messages[1]["content"] == "hány oldalas z?"
    assert messages[2]["role"] == "assistant"
    assert "PDF-oldalt" in messages[2]["content"]
    assert "Források:" not in messages[2]["content"]


def test_streamed_answer_is_conversation_memory(boot):
    _, client, _, calls = boot()
    conversation_id = "stream-memory"
    response = client.post("/ask/stream", json={
        "question": "Első stream", "conversation_id": conversation_id})
    assert response.status_code == 200
    client.post("/ask", json={
        "question": "Második stream", "conversation_id": conversation_id})
    messages = calls[-1]["messages"]
    assert len(messages) == 4
    assert messages[1]["content"] == "Első stream"
    assert messages[2]["role"] == "assistant"


@pytest.mark.parametrize("setting", [None, "false", "true"])
def test_session_header_on_warmup_and_all_requests(boot, monkeypatch, setting):
    if setting is None:
        monkeypatch.delenv("CAG_SESSION_AFFINITY", raising=False)
    else:
        monkeypatch.setenv("CAG_SESSION_AFFINITY", setting)
    mod, client, _, calls = boot()
    with client:
        assert client.post("/ask", json={"question": "Első"}).status_code == 200
        assert client.post("/ask/stream", json={"question": "Második"}).status_code == 200
    assert len(calls) == 3
    assert all(call["_test_pin"] is None for call in calls)
    ids = [call["_test_session_id"] for call in calls]
    if setting == "true":
        assert ids[0] and len(set(ids)) == 1
        restarted, _, _, _ = boot()
        assert restarted.LLM_HEADERS["x-session-id"] != ids[0]
        assert restarted.SYSTEM == mod.SYSTEM
    else:
        assert ids == [None, None, None]


def test_explicit_override_is_exported_and_loaded(boot):
    mod, client, key, _ = boot()
    with client:
        assert client.post("/suggestions", json={
            "statement": "Javasolt javítás",
            "supersedes": "d001/p03",
            "effective_at": "2020-12-19"
        }).status_code == 201
        response = client.post("/admin/items/1/approve", headers=key, json={
            "reviewer": "Sándor",
            "statement": "A jelzés ibolya.",
            "supersedes": "d001/p03",
            "effective_at": "2020-12-19"
        })
        assert response.status_code == 200
        exported = mod.review.md.read_text()
        assert "Supersedes: D001/P03" in exported
        assert "Effective-At: 2020-12-19" in exported
        record = client.get("/admin/items", headers=key).json()[0]
        assert record["supersedes"] == "D001/P03"
        assert record["effective_at"] == "2020-12-19"

    mod, client, _, _ = boot()
    assert "Supersedes: D001/P03" in mod.SYSTEM
    assert "Effective-At: 2020-12-19" in mod.SYSTEM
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
            "effective_at": "2020-12-19"
        })
        client.post("/admin/items/1/approve", headers=key, json={
            "reviewer": "Bíráló", "statement": "Első jóváhagyott állítás"
        })
        client.post("/suggestions", json={
            "statement": "Második javaslat",
            "supersedes": "D001/P03",
            "effective_at": "2020-12-19T10:00:00"
        })
        client.post("/admin/items/2/approve", headers=key, json={
            "reviewer": "Bíráló", "statement": "Második jóváhagyott állítás",
            "supersedes": "", "effective_at": ""
        })
        records = {item["label"]: item for item in client.get("/admin/items", headers=key).json()}
        assert records["M0001"]["supersedes"] == "D001"
        assert records["M0001"]["effective_at"] == "2020-12-19"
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


def approve(client, key, target="", effective="", statement="Javított tény"):
    result = client.post("/suggestions", json={"statement": statement, "supersedes": target,
                                                "effective_at": effective})
    assert result.status_code == 201
    number = int(result.json()["id"][1:])
    decision = {"reviewer": "Bíráló", "statement": statement}
    assert client.post(f"/admin/items/{number}/approve", headers=key, json=decision).status_code == 200


def test_stable_ids_and_version_guard(boot, tmp_path):
    mod, client, key, _ = boot()
    approve(client, key, "D001/P03")
    docs = tmp_path / "docs"
    (docs / "a.txt").write_text("[P03]\nMásik")
    mod, client, key, _ = boot()
    assert mod.SOURCE_INDEX["D001/P03"]["document"] == "z.txt"
    assert mod.SOURCE_INDEX["D002"]["document"] == "a.txt"
    assert "M0001" in mod.SOURCE_INDEX
    (docs / "z.txt").unlink()
    (docs / "b.txt").write_text("[P03]\nÚj")
    mod, client, key, _ = boot()
    assert "D001" not in mod.SOURCE_INDEX and "D003" in mod.SOURCE_INDEX
    assert "Javított tény" not in mod.SYSTEM
    (docs / "z.txt").write_text("[P03]\nÚj változat")
    mod, client, key, _ = boot()
    assert "D001/P03" in mod.SOURCE_INDEX and "M0001" not in mod.SOURCE_INDEX
    assert client.get("/admin/items", headers=key).json()[0]["eligibility"] == "blocked"


def test_recheck_on_approval_and_legacy_override(boot, tmp_path):
    mod, client, key, _ = boot()
    approve(client, key, "D001")
    with mod.review.db() as db:
        db.execute("UPDATE items SET target_version=NULL")
    client.post("/suggestions", json={"statement": "B", "supersedes": "D001"})
    (tmp_path / "docs" / "z.txt").write_text("Más tartalom")
    mod, client, key, _ = boot()
    assert "M0001" not in mod.SOURCE_INDEX
    decision = {"reviewer": "Teszt", "statement": "B"}
    assert client.post("/admin/items/2/approve", headers=key, json=decision).status_code == 409


def test_missing_references_and_revoked_chain(boot):
    mod, client, key, _ = boot()
    approve(client, key)
    approve(client, key, "M0001", statement="Második")
    mod, client, key, _ = boot()
    assert "M0002" in mod.SOURCE_INDEX
    decision = {"reviewer": "Teszt", "statement": "B"}
    assert client.post("/admin/items/1/revoke", headers=key, json=decision).status_code == 200
    assert "M0002" in mod.SOURCE_INDEX and not mod.review.md.read_text()
    client.post("/suggestions", json={"statement": "Új"})
    for target in ["D999", "D001/P04", "M9999", "M0001", "M0002"]:
        data = {"statement": "Új", "supersedes": target}
        assert client.post("/suggestions", json=data).status_code == 422
        assert client.post("/admin/items/3/approve", headers=key, json={**decision, **data}).status_code == 422
    mod, _, _, _ = boot()
    assert "M0002" not in mod.SOURCE_INDEX


def test_future_activation_and_timezone(boot, monkeypatch):
    from datetime import datetime, timezone

    mod, client, key, _ = boot()
    review = sys.modules["review"]
    assert review.effective_time("2026-07-01") == datetime(2026, 6, 30, 22, tzinfo=timezone.utc)
    assert review.effective_time("2026-01-01T04:30:00+05:30") == review.effective_time("2026-01-01")
    approve(client, key, effective="2099-01-01")
    approve(client, key, "M0001", statement="Második")
    mod, client, key, _ = boot()
    assert not mod.review.md.read_text() and "Második" not in mod.SYSTEM
    assert all(r["eligibility"] == "scheduled" for r in client.get("/admin/items", headers=key).json())

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2098, 12, 31, 23, tzinfo=timezone.utc)

    monkeypatch.setattr(review, "datetime", Clock)
    assert not mod.review.sources
    mod, _, _, _ = boot()
    assert set(mod.review.sources) == {"M0001", "M0002"}


def test_legacy_cycles_are_excluded(boot):
    mod, client, key, _ = boot()
    approve(client, key)
    approve(client, key, "M0001")
    with mod.review.db() as db:
        db.execute("UPDATE items SET supersedes='M0002' WHERE id=1")
    mod, client, key, _ = boot()
    assert not mod.review.sources
    assert [r["eligibility"] for r in client.get("/admin/items", headers=key).json()] == ["blocked"] * 2


@pytest.mark.parametrize("count", [1, 2, 3, 4])
def test_shared_warmup_and_requests(boot, monkeypatch, count):
    monkeypatch.setenv("CAG_SHARED_SESSIONS", str(count))
    monkeypatch.setenv("CAG_SESSION_AFFINITY", "true")
    mod, client, _, calls = boot()
    with client:
        assert len(calls) == count
        assert all(call["max_tokens"] == 1 for call in calls)
        info = client.get("/knowledge").json()
        assert info["shared_sessions"] == info["concurrency"] == count
        for path in ("/ask", "/ask/stream"):
            assert client.post(path, json={"question": "Teszt"}).status_code == 200
    for i, call in enumerate(calls):
        assert call["_test_session_id"] == f"vizsla-cag-{i % count + 1}"
        assert call["_test_pin"] == "1"
        assert call["messages"][0]["content"] == mod.SYSTEM


def test_shared_warmup_is_parallel(boot, monkeypatch):
    monkeypatch.setenv("CAG_SHARED_SESSIONS", "2")
    mod, _, _, _ = boot()

    async def exercise():
        entered = asyncio.Event()
        release = asyncio.Event()
        requests = []

        async def post(*args, **kwargs):
            requests.append(kwargs["headers"])
            if len(requests) == 2:
                entered.set()
            await release.wait()
            return httpx.Response(
                200, json={},
                request=httpx.Request("POST", "http://mock/v1/chat/completions")
            )

        mod.client.post = post
        warmup = asyncio.create_task(mod.warmup())
        try:
            await asyncio.wait_for(entered.wait(), 1)
            assert len(requests) == 2
            assert not warmup.done()
            assert {request["x-session-id"] for request in requests} == {
                "vizsla-cag-1", "vizsla-cag-2"
            }
            assert all(request["x-session-conversations"] == "1" for request in requests)
        finally:
            release.set()
        await asyncio.wait_for(warmup, 1)

    asyncio.run(exercise())


def test_shared_stream_queue_and_release(boot, monkeypatch):
    monkeypatch.setenv("CAG_SHARED_SESSIONS", "2")
    mod, _, _, calls = boot()

    async def stream():
        return (await mod.ask_stream(mod.Q(question="Teszt"))).body_iterator

    async def exercise():
        first, second, third = await stream(), await stream(), await stream()
        assert json.loads(await anext(first))["started"]
        assert json.loads(await anext(second))["started"]
        assert json.loads(await anext(third))["queued"]
        waiting = asyncio.create_task(anext(third))
        await asyncio.sleep(0)
        assert not waiting.done() and len(calls) == 2
        await second.aclose()
        assert json.loads(await asyncio.wait_for(waiting, 1))["started"]
        assert [c["_test_session_id"] for c in calls] == [
            "vizsla-cag-1", "vizsla-cag-2", "vizsla-cag-2"]
        await first.aclose()
        await third.aclose()

        entered = asyncio.Event()

        async def blocked(*args, **kwargs):
            entered.set()
            await asyncio.Event().wait()

        monkeypatch.setattr(mod.client, "post", blocked)
        task = asyncio.create_task(mod.ask("Teszt"))
        await asyncio.wait_for(entered.wait(), 1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert mod.AVAILABLE.qsize() == 2

    asyncio.run(exercise())


def test_answer_export_endpoint(boot):
    _, client, _, _ = boot()
    answer = "# Árvíztűrő válasz\n\nForrások:\n- [D001] Teszt forrás"
    with client:
        pdf = client.post("/answer/export", json={"answer": answer, "format": "pdf"})
        assert pdf.status_code == 200
        assert pdf.content.startswith(b"%PDF")
        assert pdf.headers["content-type"].startswith("application/pdf")
        assert "cag-valasz.pdf" in pdf.headers["content-disposition"]

        docx = client.post("/answer/export", json={"answer": answer, "format": "docx"})
        assert docx.status_code == 200
        assert docx.content.startswith(b"PK")
        assert docx.headers["content-type"].startswith(
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
        assert "cag-valasz.docx" in docx.headers["content-disposition"]

        assert client.post("/answer/export", json={"answer": answer, "format": "html"}).status_code == 422
        assert client.post("/answer/export", json={"answer": " ", "format": "pdf"}).status_code == 422


PAGE_QUESTION = "Hány oldalas a Fekete gyémántok című könyv a betöltött dokumentum szerint?"
CONTENT_QUESTION = (
    "Mi az utolsó öt fejezet címe? Melyik az utolsó elérhető oldal, és mi az utolsó "
    "három mondata? Minden válaszhoz adj pontos forráshivatkozást."
)


@pytest.mark.parametrize("endpoint", ["/ask", "/ask/stream"])
@pytest.mark.parametrize("question", [
    f"{PAGE_QUESTION} {CONTENT_QUESTION}",
    f"{CONTENT_QUESTION} {PAGE_QUESTION}",
    "Hány oldalas a Fekete gyémántok és ki a főszereplője?",
    "Milyen könyvek érhetők el? Foglald össze mindegyiket!",
    "How many pages does Fekete gyémántok have and who is the protagonist?",
])
def test_mixed_catalog_requests_reach_model(boot, tmp_path, endpoint, question):
    docs = tmp_path / "docs"
    (docs / "Fekete gyémántok.txt").write_text("[P292]\nVége.", encoding="utf-8")
    mod, client, _, calls = boot()
    prefix = mod.SYSTEM
    direct = client.post("/ask", json={"question": PAGE_QUESTION}).json()
    assert "292 PDF-oldalt" in direct["answer"] and not calls

    calls.answers["value"] = "Vége. [D001/P292]"
    response = client.post(endpoint, json={"question": question})
    result = (response.json() if endpoint == "/ask"
              else json.loads(response.text.splitlines()[-1]))
    assert result["sources"][0]["id"] == "D001/P292"
    assert len(calls) == 1
    system, user = calls[0]["messages"]
    assert system["content"] == prefix
    assert user["content"].startswith(question + "\n")
    assert "Minden részkérdésre" in user["content"]
    if "Fekete" in question:
        assert "[D001] — 292 PDF-oldal" in user["content"]


@pytest.mark.parametrize("endpoint", ["/ask", "/ask/stream"])
def test_intent_guidance_preserves_prefix_and_original_memory(boot, endpoint):
    mod, client, _, calls = boot()
    prefix = mod.SYSTEM
    first = "Keress minden kockázatot."
    second = "What is the evidence?"
    for question in (first, second):
        response = client.post(endpoint, json={
            "question": question, "conversation_id": "intent-test"})
        assert response.status_code == 200
    assert len(calls) == 2
    for call, question in zip(calls, (first, second)):
        messages = call["messages"]
        assert messages[0] == {"role": "system", "content": prefix}
        assert messages[-1] == {"role": "user", "content": question + mod.INTENT_GUIDANCE}
        assert "VÁLASZADÁSI MÓDSZER" not in messages[0]["content"]
    assert calls[-1]["messages"][1] == {"role": "user", "content": first}
    assert mod.SYSTEM == prefix



def test_navigation_is_fixed_validated_and_not_a_new_source(boot, tmp_path, monkeypatch):
    import knowledge_map as km

    cache = tmp_path / "map"
    monkeypatch.setenv("CAG_MAP_DIR", str(cache))
    km.build([tmp_path / "docs"], cache, "shared-local", "1", len,
             lambda text: {"topics": ["TESZT TÉMA"], "summary": "Navigációs leírás."})
    mod, client, _, calls = boot()
    assert mod.SYSTEM.index("NAVIGÁCIÓS TÉMAJEGYZÉK") < mod.SYSTEM.index("=== TUDÁSANYAG ===")
    assert mod.SYSTEM.index("HIERARCHIKUS TUDÁSTÉRKÉP") > mod.SYSTEM.index("DOKUMENTUMKATALÓGUS")
    assert "[P03]\nEredeti." in mod.SYSTEM
    assert "TESZT TÉMA" in mod.SYSTEM
    assert set(mod.SOURCE_INDEX) == {"D001", "D001/P03"}
    status = client.get("/knowledge").json()
    assert status["knowledge_map"]["included_blocks"] == 1
    assert status["estimated_tokens"] > status["base_knowledge_tokens"]
    for question in ("Mi a tartalom?", "Másik kérdés?"):
        assert client.post("/ask", json={"question": question}).status_code == 200
    assert all(call["messages"][0]["content"] == mod.SYSTEM for call in calls)
    (tmp_path / "docs" / "z.txt").write_text("[P05]\nÚj.", encoding="utf-8")
    restarted, _, _, _ = boot()
    assert "TESZT TÉMA" not in restarted.SYSTEM
    assert "HIERARCHIKUS TUDÁSTÉRKÉP" not in restarted.SYSTEM
