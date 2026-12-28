import importlib
import json
import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import knowledge_map as km
import relation_map as rm


def test_literal_evidence_and_bad_rows():
    piece = "[P03]\nÉva neve itt Evelina.\nÁdám is megérkezik."
    result = rm.validate({
        "mentions": [["Éva", "Éva neve itt Evelina."],
                     ["Éva", "Éva sohasem létezett."],
                     ["Péter", "Éva neve itt Evelina."]],
        "relations": [["Éva", "névváltozat", "Evelina", "Éva neve itt Evelina."],
                      ["Éva", "névváltozat", "Ádám", "Éva neve itt Evelina."],
                      ["Éva", "[P99]", "Evelina", "Éva neve itt Evelina."]]}, piece)
    assert len(result["mentions"]) == len(result["relations"]) == 1
    assert result["rejected"] == 4


def test_model_retries_truncation_and_rejects_invented_quote():
    attempts = []
    def handler(req):
        attempts.append(req)
        return httpx.Response(200, json={"choices": [{
            "finish_reason": "length" if len(attempts) == 1 else "stop",
            "message": {"content": json.dumps({"mentions": [
                ["Éva", "Éva neve itt Evelina."], ["Éva", "Éva más történetben él."]],
                "relations": []})}}]})
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        value = rm.model_entry(client, "http://mock/v1", "local", "Éva neve itt Evelina.", "low")
    assert len(attempts) == 2 and value["rejected"] == 1
    assert len(value["mentions"]) == 1


def test_versions_checkpoints_and_bounded_cross_block_hints(tmp_path, monkeypatch):
    monkeypatch.setattr(rm, "CHUNK_TOKENS", 42)
    root, cache = tmp_path / "source", tmp_path / "cache"
    root.mkdir()
    source = root / "novel.txt"
    text = "[P01]\nÉva neve itt Evelina.\n[P90]\nEvelina ismét hazatér."
    source.write_text(text, encoding="utf-8")
    calls = []
    def extract(piece):
        calls.append(piece)
        if "neve" in piece:
            return {"mentions": [], "relations": [
                ["Éva", "névváltozat", "Evelina", "Éva neve itt Evelina."]]}
        return {"mentions": [["Evelina", "Evelina ismét hazatér."]], "relations": []}

    def build(revision="1"):
        return rm.build([root], cache, "local", revision, len, extract)

    assert build()["generated_blocks"] == 2
    assert build()["reused"] == 1 and len(calls) == 2
    doc = [("D008", "novel.txt", km.digest(text))]
    tail, status = rm.render(doc, cache, "local", "1", len, 2000)
    assert "NÉVALAK | Evelina | [D008/P01]" in tail
    assert "[D008/P90]" in tail and "névváltozat" in tail
    assert status["included_relations"] == 1 and status["included_names"] == 1
    assert "nem azonossági állítások" in tail
    assert len(tail) == status["tokens"] <= 2000
    assert rm.render(doc, cache, "local", "1", len, 2000) == (tail, status)
    assert rm.render(doc, cache, "local", "1", len, 5)[0] == ""
    assert rm.render(doc, cache, "local", "2", len, 2000)[0] == ""
    new = text.replace("hazatér", "elutazik")
    source.write_text(new, encoding="utf-8")
    assert rm.render([("D008", "novel.txt", km.digest(new))], cache, "local", "1", len, 2000)[0] == ""
    assert build()["reused_blocks"] == 1
    assert rm.render(doc, cache, "local", "1", len, 2000)[0] == ""
    assert build("2")["generated_blocks"] == 2


def test_failed_block_not_published_and_resume(tmp_path, monkeypatch):
    monkeypatch.setattr(rm, "CHUNK_TOKENS", 42)
    root, cache = tmp_path / "source", tmp_path / "cache"
    root.mkdir()
    text = "[P01]\nÉva neve itt Evelina.\n[P90]\nEvelina ismét hazatér."
    (root / "novel.txt").write_text(text, encoding="utf-8")
    def extract(piece):
        if "hazatér" in piece:
            raise RuntimeError("model failed")
        return {"mentions": [["Éva", "Éva neve itt Evelina."]], "relations": []}
    first = rm.build([root], cache, "local", "1", len, extract)
    assert first["failed_blocks"] == 1
    doc = [("D008", "novel.txt", km.digest(text))]
    assert rm.render(doc, cache, "local", "1", len, 2000)[0] == ""
    second = rm.build([root], cache, "local", "1", len, lambda piece: {
        "mentions": [["Evelina", "Evelina ismét hazatér."]], "relations": []})
    assert second["reused_blocks"] == 1 and second["generated_blocks"] == 1
    assert rm.render(doc, cache, "local", "1", len, 2000)[1]["indexed_documents"] == 1


def test_cross_document_homonyms_are_not_merged(tmp_path):
    root, cache = tmp_path / "source", tmp_path / "cache"
    root.mkdir()
    a, b = "[P01]\nÁdám az egyik szereplő.", "[P20]\nÁdám a másik szereplő."
    (root / "a.txt").write_text(a, encoding="utf-8")
    (root / "b.txt").write_text(b, encoding="utf-8")
    rm.build([root], cache, "local", "1", len, lambda t: {
        "mentions": [["Ádám", t.splitlines()[-1]]], "relations": []})
    doc = [("D001", "a.txt", km.digest(a)), ("D002", "b.txt", km.digest(b))]
    tail, status = rm.render(doc, cache, "local", "1", len, 2000)
    assert "NÉVALAK | Ádám | [D001/P01]" in tail and "[D002/P20]" in tail
    assert status["relations"] == 0 and "KAPCSOLATJELÖLT |" not in tail


def test_gateway_prefix_is_optional_and_stable(tmp_path, monkeypatch):
    import tiktoken
    count = lambda text: len(tiktoken.get_encoding("o200k_base").encode_ordinary(text))
    root, cache, maps = tmp_path / "source", tmp_path / "links", tmp_path / "maps"
    root.mkdir()
    text = "[P03]\nÉva neve itt Evelina."
    (root / "a.txt").write_text(text, encoding="utf-8")
    km.build([root], maps, "shared-local", "1", count, lambda t: {
        "topics": ["Éva"], "summary": "Névváltozat."})
    rm.build([root], cache, "shared-local", "1", count, lambda t: {
        "mentions": [], "relations": [["Éva", "névváltozat", "Evelina", "Éva neve itt Evelina."]]})
    for k, v in {"LLM_URL": "http://unused/v1", "KNOWLEDGE_DIR": str(root),
                 "MERGE_SOURCES": "", "REVIEW_DIR": "", "LLM_CONTEXT_TOKENS": "65536",
                 "CAG_RELATION_DIR": str(cache), "CAG_MAP_DIR": str(maps),
                 "CAG_MAP_REVISION": "1", "LLM_MODEL": "shared-local",
                 "CAG_KNOWLEDGE_MAP": "1", "CAG_RELATION_MAP": "1"}.items():
        monkeypatch.setenv(k, v)
    async_client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: async_client(trust_env=False, **kw))
    sys.modules.pop("app", None)
    try:
        mod = importlib.import_module("app")
        assert mod.SYSTEM.startswith(mod.MAP_SYSTEM)
        assert mod.SYSTEM != mod.MAP_SYSTEM and mod.MAP_SYSTEM != mod.BASE_SYSTEM
        assert mod.RELATION_STATUS["included_relations"] == 1
        assert mod.request_body("a")["messages"][0]["content"] == mod.request_body("b")["messages"][0]["content"]
        assert mod.knowledge_payload()["relation_map"]["tokens"] > 0
        prefix = mod.MAP_SYSTEM
        monkeypatch.setenv("CAG_RELATION_MAP", "0")
        sys.modules.pop("app", None)
        mod = importlib.import_module("app")
        assert mod.SYSTEM == prefix and mod.RELATION_STATUS["tokens"] == 0
    finally:
        sys.modules.pop("app", None)
