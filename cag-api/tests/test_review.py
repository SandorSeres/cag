import importlib
import json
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
        assert mod.review.md.read_text() == "## [M0001]\nA jelzés ibolya.\n"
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
