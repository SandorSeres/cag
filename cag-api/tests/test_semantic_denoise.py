import importlib
import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import knowledge_map as km
import relation_map as rm
import semantic_denoise as sd

QUOTE = "Evila eltartja nyomorék öccsét, Jánoskát."
TEXT = "[P03]\n" + QUOTE + "\nIván korábban ismerte Félixet."
RAW = {"mentions": [["Evila", QUOTE], ["Jánoskát", QUOTE]],
       "relations": [["Evila", "tartja nyomorék öccsét", "Evila", QUOTE]]}
CLEAN = {"mentions": [0], "facts": [{"candidates": [0], "statement": QUOTE,
         "entities": ["Evila", "Jánoskát"], "evidence": QUOTE}]}


def test_repair_self_loop_and_reject_invented_evidence():
    result = sd.validate(CLEAN, RAW, TEXT)
    assert result["invalid"] == 0
    assert result["facts"][0]["statement"] == QUOTE
    bad = {"mentions": [True, 99], "facts": [
        {**CLEAN["facts"][0], "evidence": "Evila eltartja a kitalált testvérét, Jánoskát."},
        {**CLEAN["facts"][0], "candidates": [False]},
        {**CLEAN["facts"][0], "evidence": "Iván korábban ismerte Félixet.",
         "statement": "Iván és Félixet.", "entities": ["Iván", "Félixet"]}]}
    result = sd.validate(bad, RAW, TEXT)
    assert result["invalid"] == 5
    assert result["facts"] == [] and result["mentions"] == []


def test_reject_duplicate_and_unanchored_candidates():
    fact = CLEAN["facts"][0]
    result = sd.validate({"mentions": [], "facts": [fact, fact, {**fact, "candidates": [99]}]}, RAW, TEXT)
    assert result["invalid"] == 2 and len(result["facts"]) == 1
    assert sd.validate({"mentions": [], "facts": []}, RAW, TEXT)["invalid"] == 0


def fixture(tmp_path, count=len):
    root, raw_cache, cleaned = (tmp_path / name for name in ("source", "raw", "denoise"))
    root.mkdir()
    (root / "a.txt").write_text(TEXT, encoding="utf-8")
    rm.build([root], raw_cache, "shared-local", "1", count, lambda _: RAW)
    return root, raw_cache, cleaned


def test_build_reuse_stale_and_replacement(tmp_path):
    root, raw_cache, cleaned = fixture(tmp_path)
    calls = []
    def extract(piece, candidate):
        calls.append(piece)
        return sd.validate(CLEAN, candidate, piece)
    args = ([root], raw_cache, cleaned, "shared-local", "1", len, extract)
    stats = sd.build(*args)
    assert stats["generated_blocks"] == 1 and len(calls) == 1
    assert sd.build(*args)["reused"] == 1 and len(calls) == 1
    docs = [("D001", "a.txt", km.digest(TEXT))]
    tail, status = sd.render(docs, raw_cache, cleaned, "shared-local", "1", len, 10000)
    assert QUOTE in tail and "[D001/P03]" in tail
    assert status["candidate_relations"] == status["retained_candidates"] == status["included_facts"] == 1
    assert "KAPCSOLATJELÖLT" not in tail
    assert sd.render(docs, raw_cache, cleaned, "shared-local", "1", len, 1)[1]["included_facts"] == 0
    manifest = km.document_file(cleaned, "a.txt")
    manifest.unlink()
    assert sd.build(*args)["reused_blocks"] == 1 and len(calls) == 1
    # Raw candidate change invalidates even unchanged original text.
    raw_path = km.document_file(raw_cache, "a.txt")
    data = km.read_json(raw_path)
    data["blocks"][0]["relations"][0][1] = "másik jelölt"
    km.write_json(raw_path, data)
    assert sd.render(docs, raw_cache, cleaned, "shared-local", "1", len, 10000)[0] == ""
    assert sd.build(*args)["generated_blocks"] == 1 and len(calls) == 2
    new_docs = [("D001", "a.txt", km.digest(TEXT + " változás"))]
    assert sd.render(new_docs, raw_cache, cleaned, "shared-local", "1", len, 10000)[1]["indexed_documents"] == 0


def test_failed_cleaning_does_not_publish(tmp_path):
    root, raw_cache, cleaned = fixture(tmp_path)
    def fail(*args):
        raise RuntimeError("model failed")
    stats = sd.build([root], raw_cache, cleaned, "shared-local", "1", len, fail)
    assert stats["failed_documents"] == 1 and stats["failed_blocks"] == 1
    assert not km.document_file(cleaned, "a.txt").exists()
    assert sd.render([("D001", "a.txt", km.digest(TEXT))], raw_cache, cleaned,
                     "shared-local", "1", len, 10000)[0] == ""


def test_model_response_retry_and_local_only():
    import json
    calls = []
    def handler(request):
        calls.append(request)
        assert request.url.host == "mock"
        body = json.loads(request.content)
        assert "source" in json.loads(body["messages"][1]["content"])
        return httpx.Response(200, json={"choices": [{"finish_reason": "length" if len(calls) == 1 else "stop",
            "message": {"content": json.dumps(CLEAN)}}]})
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        value = sd.model_entry(client, "http://mock/v1", "shared-local", TEXT, RAW, "low")
    assert len(calls) == 2 and value["facts"][0]["statement"] == QUOTE


def test_gateway_raw_vs_reviewed_and_opt_out(tmp_path, monkeypatch):
    import tiktoken
    count = lambda text: len(tiktoken.get_encoding("o200k_base").encode_ordinary(text))
    root, raw_cache, cleaned = fixture(tmp_path, count)
    sd.build([root], raw_cache, cleaned, "shared-local", "1", count,
             lambda text, candidate: sd.validate(CLEAN, candidate, text))
    for k, v in {"LLM_URL": "http://unused/v1", "KNOWLEDGE_DIR": str(root), "MERGE_SOURCES": "",
                 "REVIEW_DIR": "", "LLM_CONTEXT_TOKENS": "65536", "LLM_MODEL": "shared-local",
                 "CAG_RELATION_DIR": str(raw_cache), "CAG_DENOISE_DIR": str(cleaned),
                 "CAG_KNOWLEDGE_MAP": "0", "CAG_RELATION_MAP": "1", "CAG_MAP_REVISION": "1"}.items():
        monkeypatch.setenv(k, v)
    async_client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: async_client(trust_env=False, **kw))
    try:
        monkeypatch.setenv("CAG_SEMANTIC_DENOISE", "1")
        sys.modules.pop("app", None)
        mod = importlib.import_module("app")
        assert mod.SYSTEM == mod.MAP_SYSTEM + mod.denoise_tail
        assert mod.RAW_RELATION_SYSTEM == mod.MAP_SYSTEM + mod.raw_relation_tail
        assert mod.SYSTEM != mod.RAW_RELATION_SYSTEM
        assert "KAPCSOLATJELÖLT" not in mod.relation_tail and QUOTE in mod.relation_tail
        assert mod.DENOISE_STATUS["enabled"] and not mod.RELATION_STATUS["included_in_prefix"]
        assert mod.request_body("a")["messages"][0]["content"] == mod.request_body("b")["messages"][0]["content"]
        raw_system = mod.RAW_RELATION_SYSTEM
        monkeypatch.setenv("CAG_SEMANTIC_DENOISE", "0")
        sys.modules.pop("app", None)
        mod = importlib.import_module("app")
        assert mod.SYSTEM == raw_system and not mod.DENOISE_STATUS["enabled"]
        monkeypatch.setenv("CAG_RELATION_MAP", "0")
        monkeypatch.setenv("CAG_SEMANTIC_DENOISE", "1")
        sys.modules.pop("app", None)
        mod = importlib.import_module("app")
        assert mod.SYSTEM == mod.BASE_SYSTEM and not mod.DENOISE_STATUS["enabled"]
    finally:
        sys.modules.pop("app", None)


def test_prep_respects_switch_and_reuses_raw(tmp_path, monkeypatch):
    root, raw_cache, cleaned = fixture(tmp_path)
    # Use same small single-block partition for the real prep tokenizer.
    calls = []
    def extract(*args):
        calls.append("denoise")
        text, candidate = args[3:5]
        return sd.validate(CLEAN, candidate, text)
    def unexpected(*args):
        raise AssertionError("raw extraction should be reused")
    monkeypatch.setattr(rm, "model_entry", unexpected)
    monkeypatch.setattr(sd, "model_entry", extract)
    for k, v in {"LLM_URL": "http://unused/v1", "KNOWLEDGE_DIR": str(root), "MERGE_SOURCES": "",
                 "LLM_MODEL": "shared-local", "CAG_RELATION_DIR": str(raw_cache),
                 "CAG_DENOISE_DIR": str(cleaned), "CAG_KNOWLEDGE_MAP": "0",
                 "CAG_RELATION_MAP": "1", "CAG_MAP_REVISION": "1"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("CAG_SEMANTIC_DENOISE", "0")
    km.main()
    assert not cleaned.exists()
    monkeypatch.setenv("CAG_SEMANTIC_DENOISE", "1")
    km.main()
    assert calls == ["denoise"] and cleaned.exists()
    km.main()
    assert calls == ["denoise"]
    monkeypatch.setenv("CAG_RELATION_MAP", "0")
    km.main()
    assert calls == ["denoise"]
