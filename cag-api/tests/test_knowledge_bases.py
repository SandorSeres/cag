import asyncio
import json
import sys
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parents[1]))
from knowledge_bases import load_specs


@pytest.fixture
def multiple_bases(tmp_path, monkeypatch):
    first = tmp_path / "first"
    second = tmp_path / "second"
    first.mkdir()
    second.mkdir()
    (first / "a.txt").write_text("[P01]\nA dokumentum.", encoding="utf-8")
    (second / "b.txt").write_text("[P02]\nB dokumentum.", encoding="utf-8")
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1]))
    monkeypatch.setenv("KNOWLEDGE_DIR", str(first))
    monkeypatch.setenv("REVIEW_DIR", str(tmp_path / "review"))
    monkeypatch.setenv("LLM_URL", "http://mock/v1")
    monkeypatch.setenv("LLM_CONTEXT_TOKENS", "65536")
    monkeypatch.setenv("MERGE_SOURCES", "")
    monkeypatch.setenv("CAG_KNOWLEDGE_MAP", "0")
    monkeypatch.setenv("CAG_RELATION_MAP", "0")
    monkeypatch.setenv("CAG_SEMANTIC_DENOISE", "0")
    monkeypatch.setenv("CAG_SHARED_SESSIONS", "4")
    monkeypatch.setenv("CAG_KNOWLEDGE_BASES", json.dumps([
        {"id": "a", "name": "Első", "knowledge_dir": str(first)},
        {"id": "b", "name": "Második", "knowledge_dir": str(second)},
    ]))
    calls = []
    async_client = httpx.AsyncClient

    def llm(request):
        body = json.loads(request.content)
        calls.append((body, request.headers))
        second_base = "B dokumentum" in body["messages"][0]["content"]
        answer = "Válasz [D001/P02]" if second_base else "Válasz [D001/P01]"
        if body.get("stream"):
            chunk = {"choices": [{"delta": {"content": answer}, "finish_reason": "stop"}]}
            return httpx.Response(200, text="data: " + json.dumps(chunk) + "\n\ndata: [DONE]\n")
        return httpx.Response(200, json={
            "choices": [{"message": {"content": answer}, "finish_reason": "stop"}],
            "usage": {},
        })

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: async_client(
        transport=httpx.MockTransport(llm), trust_env=False, **kwargs))
    sys.modules.pop("app", None)
    import app
    yield app, calls
    sys.modules.pop("app", None)


def test_multiple_bases_route_prompts_sources_and_warmup(multiple_bases):
    app, calls = multiple_bases
    with TestClient(app.app) as client:
        assert {headers["x-session-id"] for _, headers in calls} == {"kb-a-1", "kb-a-2"}
        calls.clear()
        response = client.post("/ask", json={"question": "Mi?", "knowledge_base": "b"})
        assert response.status_code == 200
        assert response.json()["knowledge_base"] == "b"
        warmups = [(body, headers) for body, headers in calls if body["max_tokens"] == 1]
        assert {headers["x-session-id"] for _, headers in warmups} == {"kb-b-1", "kb-b-2"}
        body, headers = calls[-1]
        assert "B dokumentum" in body["messages"][0]["content"]
        assert "A dokumentum" not in body["messages"][0]["content"]
        assert headers["x-session-id"].startswith("kb-b-")
        assert response.json()["sources"][0]["id"] == "D001/P02"
        assert client.get("/knowledge?knowledge_base=b").json()["knowledge_base_name"] == "Második"
        assert client.post("/ask", json={"question": "Mi?", "knowledge_base": "missing"}).status_code == 404
        calls.clear()
        assert client.post("/ask", json={"question": "Mi?", "knowledge_base": "b"}).status_code == 200
        assert not any(body["max_tokens"] == 1 for body, _ in calls)


def test_multiple_bases_have_independent_review_routes(multiple_bases):
    app, _ = multiple_bases
    with TestClient(app.app) as client:
        response = client.post("/kb/b/suggestions", json={"statement": "Csak a második bázisban."})
        assert response.status_code == 201
        assert app.KNOWLEDGE_BASES["b"].review.snapshot == ""
        second_review = app.KNOWLEDGE_BASES["b"].review
        default_review = app.DEFAULT_KB.review
        with second_review.db() as db:
            assert db.execute("SELECT COUNT(*) FROM items").fetchone()[0] == 1
        with default_review.db() as db:
            assert db.execute("SELECT COUNT(*) FROM items").fetchone()[0] == 0
        decision = {"reviewer": "Bíráló", "statement": "Javított második bázis."}
        approved = client.post(
            "/kb/b/admin/items/1/approve",
            headers={"X-Review-Key": second_review.secret}, json=decision)
        assert approved.status_code == 200
        assert "Javított második bázis." in second_review.md.read_text(encoding="utf-8")
        assert default_review.md.read_text(encoding="utf-8") == ""
        assert client.get(
            "/admin/items", headers={"X-Review-Key": default_review.secret}).json() == []


def test_knowledge_base_config_is_bounded_and_isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("CAG_KNOWLEDGE_BASES", json.dumps([
        {"id": "a", "knowledge_dir": str(tmp_path / "a")},
        {"id": "b", "knowledge_dir": str(tmp_path / "b")},
    ]))
    specs = load_specs(str(tmp_path / "a"), str(tmp_path / "review"), tmp_path)
    assert specs[1]["review_dir"] == str(tmp_path / "review" / "b")
    assert specs[1]["CAG_MAP_DIR"] != specs[0].get("CAG_MAP_DIR")
    monkeypatch.setenv("CAG_KNOWLEDGE_BASES", json.dumps([
        {"id": "same", "knowledge_dir": "a"},
        {"id": "same", "knowledge_dir": "b"},
    ]))
    with pytest.raises(ValueError, match="Duplicate"):
        load_specs("a", None, tmp_path)
    monkeypatch.setenv("CAG_KNOWLEDGE_BASES", json.dumps([
        {"knowledge_dir": str(index)} for index in range(5)
    ]))
    with pytest.raises(ValueError, match="between 1 and 4"):
        load_specs("a", None, tmp_path)


def test_multiple_bases_session_leases_are_bounded(multiple_bases):
    app, _ = multiple_bases

    async def exercise():
        first = app.KNOWLEDGE_BASES["a"]
        second = app.KNOWLEDGE_BASES["b"]
        releases = [asyncio.Event() for _ in range(4)]
        entered = [asyncio.Event() for _ in range(4)]

        async def hold(kb, session_index, index):
            async with app.upstream_session(kb=kb, session_index=session_index) as headers:
                entered[index].set()
                await releases[index].wait()
                return headers["x-session-id"]

        tasks = [
            asyncio.create_task(hold(first, 1, 0)),
            asyncio.create_task(hold(first, 2, 1)),
            asyncio.create_task(hold(first, None, 2)),
            asyncio.create_task(hold(second, 1, 3)),
        ]
        await asyncio.wait_for(asyncio.gather(entered[0].wait(), entered[1].wait()), 1)
        await asyncio.wait_for(entered[3].wait(), 1)
        await asyncio.sleep(0)
        assert not entered[2].is_set()
        releases[0].set()
        await asyncio.wait_for(entered[2].wait(), 1)
        for release in releases:
            release.set()
        assert await asyncio.wait_for(asyncio.gather(*tasks), 1) == [
            "kb-a-1", "kb-a-2", "kb-a-1", "kb-b-1"]
        assert all(not slot["active"] for slot in app.SLOT_REGISTRY)
        assert set(app.KB_LEASES.values()) == {0}

    asyncio.run(exercise())


def test_preparation_uses_independent_roots_and_caches(tmp_path, monkeypatch):
    import knowledge_map as km

    first = tmp_path / "first"
    second = tmp_path / "second"
    first.mkdir()
    second.mkdir()
    (first / "a.txt").write_text("A", encoding="utf-8")
    (second / "b.txt").write_text("B", encoding="utf-8")
    monkeypatch.setenv("CAG_KNOWLEDGE_BASES", json.dumps([
        {"id": "a", "knowledge_dir": str(first), "relation_enabled": False},
        {"id": "b", "knowledge_dir": str(second), "merge_sources": [str(second)],
         "relation_enabled": False},
    ]))
    monkeypatch.setenv("MERGE_SOURCES", "")
    monkeypatch.setenv("LLM_URL", "http://mock/v1")
    monkeypatch.setenv("CAG_KNOWLEDGE_MAP", "1")
    monkeypatch.setenv("CAG_MAP_DIR", str(tmp_path / "global-map"))
    specs = load_specs(str(first), str(tmp_path / "review"), tmp_path)
    calls = []

    def fake_build(roots, cache, *args):
        calls.append((roots, cache))
        return {"documents": 1, "reused": 0, "generated_blocks": 0, "pruned_files": 0}

    monkeypatch.setattr(km, "build", fake_build)
    for index, spec in enumerate(specs):
        km.prepare(spec, object(), default=index == 0)

    assert calls[0][0] == [str(first)]
    assert calls[1][0] == [str(second)]
    assert calls[0][1] == tmp_path / "global-map"
    assert calls[1][1] == tmp_path / "review" / "b" / "knowledge-map"
