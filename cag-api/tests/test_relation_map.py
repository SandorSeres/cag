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


def test_failed_block_marked_and_resume(tmp_path, monkeypatch):
    monkeypatch.setattr(rm, "CHUNK_TOKENS", 42)
    root, cache = tmp_path / "source", tmp_path / "cache"
    root.mkdir()
    text = "[P01]\nÉva neve itt Evelina.\n[P90]\nEvelina ismét hazatér."
    (root / "novel.txt").write_text(text, encoding="utf-8")
    def extract(piece):
        if "Éva neve itt Evelina." not in piece:
            raise RuntimeError("model failed")
        return {"mentions": [["Éva", "Éva neve itt Evelina."]], "relations": []}
    first = rm.build([root], cache, "local", "1", len, extract)
    assert first["failed_blocks"] == first["fallback_blocks"] == 1
    assert len(list((cache / "blocks").glob("*.json"))) == 1
    doc = [("D008", "novel.txt", km.digest(text))]
    tail, status = rm.render(doc, cache, "local", "1", len, 2000)
    assert tail == ""
    assert status["fallback_blocks"] == 1
    assert status["fallback_locations"] == ["[D008/P90] #2"]
    assert status["indexed_documents"] == 1
    second = rm.build([root], cache, "local", "1", len, lambda piece: {
        "mentions": [["Evelina", "Evelina ismét hazatér."]], "relations": []})
    assert second["reused_blocks"] == 1 and second["generated_blocks"] == 1
    assert rm.render(doc, cache, "local", "1", len, 2000)[1]["fallback_blocks"] == 0


def test_split_retry_preserves_original_block_and_cache(tmp_path):
    root, cache = tmp_path / "source", tmp_path / "cache"
    root.mkdir()
    a = "Anna a biztonsági felelős."
    b = "Béla a fejlesztői csoport."
    text = a + "\n" + b
    (root / "a.txt").write_text(text, encoding="utf-8")
    calls = []
    def extract(piece):
        calls.append(piece)
        if piece == text:
            raise RuntimeError("truncated")
        return {"mentions": [[n, q] for n, q in (("Anna", a), ("Béla", b)) if q in piece],
                "relations": []}
    stats = rm.build([root], cache, "local", "1", len, extract)
    assert stats["generated_blocks"] == 1 and stats["fallback_blocks"] == 0
    blocks = rm.load_document(cache, "a.txt", km.digest(text), rm.signature("local", "1"))
    assert len(blocks) == 1 and len(blocks[0]["mentions"]) == 2
    assert len(calls) == 3
    assert rm.build([root], cache, "local", "1", len, extract)["reused"] == 1
    assert len(calls) == 3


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
    prefixes = {}
    try:
        # Unset flags are exactly the same configuration as explicit 1/1.
        for h, r in ((None, None), ("1", "1"), ("1", "0"), ("0", "1"), ("0", "0")):
            for flag, value in (("CAG_KNOWLEDGE_MAP", h), ("CAG_RELATION_MAP", r)):
                if value is None:
                    monkeypatch.delenv(flag, raising=False)
                else:
                    monkeypatch.setenv(flag, value)
            sys.modules.pop("app", None)
            mod = importlib.import_module("app")
            enabled_h, enabled_r = h != "0", r != "0"
            prefixes[(h, r)] = (mod.BASE_SYSTEM, mod.MAP_SYSTEM, mod.SYSTEM)
            status = mod.knowledge_payload()
            assert status["knowledge_map"]["enabled"] == enabled_h
            assert status["relation_map"]["enabled"] == enabled_r
            assert (status["knowledge_map"]["tokens"] > 0) == enabled_h
            assert (status["relation_map"]["tokens"] > 0) == enabled_r
            assert (mod.MAP_SYSTEM != mod.BASE_SYSTEM) == enabled_h
            assert (mod.SYSTEM != mod.MAP_SYSTEM) == enabled_r
            assert mod.SYSTEM.startswith(mod.MAP_SYSTEM)
            assert mod.request_body("a")["messages"][0]["content"] == mod.request_body("b")["messages"][0]["content"]
            assert "Éva neve itt Evelina." in mod.BASE_SYSTEM
        assert prefixes[(None, None)] == prefixes[("1", "1")]
        assert len({item[2] for key, item in prefixes.items() if key != (None, None)}) == 4
        assert len({item[0] for item in prefixes.values()}) == 1
        assert prefixes[("1", "0")][2] == prefixes[("1", "1")][1]
    finally:
        sys.modules.pop("app", None)


@pytest.mark.parametrize("h,r", [(None, None), ("1", "1"), ("1", "0"), ("0", "1"), ("0", "0")])
def test_preparation_independent_flags(tmp_path, monkeypatch, h, r):
    root, maps, links = tmp_path / "source", tmp_path / "maps", tmp_path / "links"
    root.mkdir()
    (root / "a.txt").write_text("[P03]\nÉva neve itt Evelina.", encoding="utf-8")
    calls = []
    def extract_map(*args):
        calls.append("hierarchy")
        return {"topics": ["Éva"], "summary": "Névváltozat."}
    def extract_relations(*args):
        calls.append("relations")
        return {"mentions": [], "relations": [["Éva", "névváltozat", "Evelina", "Éva neve itt Evelina."]]}
    monkeypatch.setattr(km, "model_entry", extract_map)
    monkeypatch.setattr(rm, "model_entry", extract_relations)
    for k, v in {"LLM_URL": "http://unused/v1", "KNOWLEDGE_DIR": str(root),
                 "MERGE_SOURCES": "", "CAG_RELATION_DIR": str(links),
                 "CAG_MAP_DIR": str(maps), "LLM_MODEL": "shared-local",
                 "CAG_MAP_REVISION": "1"}.items():
        monkeypatch.setenv(k, v)
    for flag, value in (("CAG_KNOWLEDGE_MAP", h), ("CAG_RELATION_MAP", r)):
        if value is None:
            monkeypatch.delenv(flag, raising=False)
        else:
            monkeypatch.setenv(flag, value)

    km.main()
    expected = (["hierarchy"] if h != "0" else []) + (["relations"] if r != "0" else [])
    assert calls == expected
    assert maps.exists() == (h != "0")
    assert links.exists() == (r != "0")
    # Turning both off must not touch the previous checkpoints or contact the LLM.
    before = {p: p.read_bytes() for d in (maps, links) for p in d.rglob("*.json")}
    monkeypatch.setenv("CAG_KNOWLEDGE_MAP", "0")
    monkeypatch.setenv("CAG_RELATION_MAP", "0")
    monkeypatch.delenv("LLM_URL")
    monkeypatch.delenv("KNOWLEDGE_DIR")
    km.main()
    after = {p: p.read_bytes() for d in (maps, links) for p in d.rglob("*.json")}
    assert before == after and calls == expected
    # Re-enabling both on unchanged sources only builds layers never prepared.
    monkeypatch.setenv("CAG_KNOWLEDGE_MAP", "1")
    monkeypatch.setenv("CAG_RELATION_MAP", "1")
    monkeypatch.setenv("LLM_URL", "http://unused/v1")
    monkeypatch.setenv("KNOWLEDGE_DIR", str(root))
    km.main()
    assert sorted(calls) == ["hierarchy", "relations"]
