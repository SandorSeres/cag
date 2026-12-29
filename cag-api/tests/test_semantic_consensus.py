import importlib
import json
import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import knowledge_map as km
import relation_map as raw
import semantic_denoise_v1 as v1
import semantic_denoise as v2
import semantic_consensus as v3

BASE = "Anna ismerte Bélát a faluban."
EXTRA = "Béla korábban Péter néven dolgozott."
GAP = "Anna felismerte Bélát, és hazatértek együtt."
SOURCE = "[P03]\n" + "\n".join((BASE, EXTRA, GAP))
RAW = {"mentions": [["Anna", BASE], ["Béla", EXTRA]],
       "relations": [["Anna", "ismerte", "Bélát", BASE], ["Béla", "néven dolgozott", "Péter", EXTRA]]}
BASE_FACT = {"candidates": [0], "statement": BASE, "entities": ["Anna", "Bélát"], "evidence": BASE}
EXTRA_FACT = {"candidates": [1], "statement": EXTRA, "entities": ["Béla", "Péter"], "evidence": EXTRA}
V1 = {"mentions": [0], "facts": [BASE_FACT]}
V2 = {"mentions": [1], "facts": [EXTRA_FACT]}  # deliberately drops the V1 fact
SELECTION = {"keep_v2": [0], "evidence": [{"quote": GAP, "entities": ["Anna", "Bélát"]}]}


def setup_layers(tmp_path, count=len, hierarchy=True):
    root, raw_dir, cache = [tmp_path / d for d in ("source", "raw", "denoise")]
    root.mkdir()
    (root / "a.txt").write_text(SOURCE, encoding="utf-8")
    hierarchy_dir = tmp_path / "map" if hierarchy else None
    raw.build([root], raw_dir, "local", "1", count, lambda _: RAW)
    if hierarchy:
        km.build([root], hierarchy_dir, "local", "1", count,
                 lambda _: {"topics": ["Anna"], "summary": "Anna ismerőse."})
    v1.build([root], raw_dir, cache, "local", "1", count,
             lambda piece, candidates: v1.validate(V1, candidates, piece))
    v2.build([root], raw_dir, v3.v2_root(cache, hierarchy_dir), "local", "1", count,
             lambda piece, candidates, context=None: v2.validate(V2, candidates, piece, allow_new=context is not None),
             hierarchy_cache=hierarchy_dir)
    return root, raw_dir, cache, hierarchy_dir


def test_v3_cannot_delete_v1_or_invent_facts():
    second = {"facts": [BASE_FACT, EXTRA_FACT]}
    result = v3.validate({"keep_v2": [0, 1, 1, True, 99],
                          "evidence": [{"quote": "Anna kitalált szerepe és Béla.", "entities": ["Anna"]},
                                       {"quote": GAP, "entities": ["Anna", "Bélát"]}]}, V1, second, SOURCE)
    assert result["keep_v2"] == [1]
    assert result["evidence"] == SELECTION["evidence"]
    assert result["invalid"] == 3
    assert v3.validate({"keep_v2": [], "evidence": [{"quote": BASE, "entities": ["Anna"]}]},
                       V1, second, SOURCE)["evidence"] == []


@pytest.mark.parametrize("hierarchy", [True, False])
def test_preservation_budget_reuse_and_stale(tmp_path, hierarchy):
    root, raw_dir, cache, maps = setup_layers(tmp_path, hierarchy=hierarchy)
    docs = [("D001", "a.txt", km.digest(SOURCE))]
    calls = []
    def extract(piece, a, b, context):
        calls.append(piece)
        return v3.validate(SELECTION, a, b, piece)
    args = ([root], raw_dir, cache, "local", "1", len, extract)
    render_args = (docs, raw_dir, cache, "local", "1", len)
    baseline, base_stats = v1.render(*render_args, 100000)
    assert v3.build(*args, hierarchy_cache=maps)["generated_blocks"] == 1
    tail, stats = v3.render(*render_args, 100000, hierarchy_cache=maps)
    assert tail.startswith(baseline) and EXTRA in tail and GAP in tail
    assert stats["protected_v1_included"] == stats["protected_v1_facts"] == base_stats["included_facts"] == 1
    assert stats["included_added_facts"] == stats["included_evidence_quotes"] == 1
    assert "[D001/P03]" in tail and "KAPCSOLATJELÖLT" not in tail
    assert v3.render(*render_args, len(baseline), hierarchy_cache=maps)[0] == baseline
    assert v3.build(*args, hierarchy_cache=maps)["reused"] == 1
    km.document_file(v3.v3_root(cache, maps), "a.txt").unlink()
    assert v3.build(*args, hierarchy_cache=maps)["reused_blocks"] == 1 and len(calls) == 1
    path = km.document_file(v3.v2_root(cache, maps) / "hierarchy-aware" if hierarchy else v3.v2_root(cache, maps), "a.txt")
    manifest = km.read_json(path)
    manifest["blocks"][0]["facts"] = []
    km.write_json(path, manifest)
    assert v3.render(*render_args, 100000, hierarchy_cache=maps)[0] == ""
    assert v3.render(*render_args, 100000, hierarchy_cache=maps)[1]["indexed_documents"] == 0


def test_failed_no_manifest(tmp_path):
    root, raw_dir, cache, maps = setup_layers(tmp_path)
    def fail(*args):
        raise RuntimeError("model failed")
    stats = v3.build([root], raw_dir, cache, "local", "1", len, fail, hierarchy_cache=maps)
    assert stats["failed_documents"] == stats["failed_blocks"] == 1
    assert not km.document_file(v3.v3_root(cache, maps), "a.txt").exists()


def test_raw_fallback_all_layers_recover(tmp_path):
    root, raw_dir, cache, maps = [tmp_path / d for d in ("source", "raw", "denoise", "map")]
    root.mkdir()
    (root / "a.txt").write_text(SOURCE, encoding="utf-8")
    km.build([root], maps, "local", "1", len,
             lambda _: {"topics": ["Anna"], "summary": "Anna ismerőse."})

    def fail(*args):
        raise RuntimeError("model failed")

    def unexpected(*args):
        pytest.fail("Skipped raw block must not call any semantic review")

    assert raw.build([root], raw_dir, "local", "1", len, fail)["fallback_blocks"] == 1
    args = ([root], raw_dir, cache, "local", "1", len)
    assert v1.build(*args, unexpected)["failed_documents"] == 0
    assert v2.build([root], raw_dir, v3.v2_root(cache, maps), "local", "1", len,
                    unexpected, hierarchy_cache=maps)["failed_documents"] == 0
    assert v3.build(*args, unexpected, hierarchy_cache=maps)["failed_documents"] == 0
    docs = [("D001", "a.txt", km.digest(SOURCE))]
    assert raw.render(docs, raw_dir, "local", "1", len, 100000)[1]["fallback_blocks"] == 1
    tail, stats = v3.render(docs, raw_dir, cache, "local", "1", len, 100000, hierarchy_cache=maps)
    assert stats["indexed_documents"] == 1 and stats["facts"] == 0
    assert BASE not in tail

    assert raw.build([root], raw_dir, "local", "1", len, lambda _: RAW)["fallback_blocks"] == 0
    assert v1.build(*args, lambda piece, candidates: v1.validate(V1, candidates, piece))["generated_blocks"] == 1
    assert v2.build([root], raw_dir, v3.v2_root(cache, maps), "local", "1", len,
                    lambda piece, candidates, context: v2.validate(V2, candidates, piece, allow_new=True),
                    hierarchy_cache=maps)["generated_blocks"] == 1
    assert v3.build(*args, lambda piece, a, b, context: v3.validate(SELECTION, a, b, piece),
                    hierarchy_cache=maps)["generated_blocks"] == 1
    tail, stats = v3.render(docs, raw_dir, cache, "local", "1", len, 100000, hierarchy_cache=maps)
    assert BASE in tail and EXTRA in tail
    assert raw.render(docs, raw_dir, "local", "1", len, 100000)[1]["fallback_blocks"] == 0


def test_retry_and_exact_quote():
    calls = []
    def handler(request):
        calls.append(request)
        payload = json.loads(json.loads(request.content)["messages"][1]["content"])
        assert payload["source"] == SOURCE and payload["v1"] == V1["facts"]
        return httpx.Response(200, json={"choices": [{"finish_reason": "length" if len(calls) == 1 else "stop",
            "message": {"content": json.dumps(SELECTION)}}]})
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        value = v3.model_entry(client, "http://mock/v1", "local", SOURCE, V1, V2, None, "low")
    assert len(calls) == 2 and value["evidence"] == SELECTION["evidence"]


def test_default_gateway_and_fixed_prefix(tmp_path, monkeypatch):
    import tiktoken
    count = lambda text: len(tiktoken.get_encoding("o200k_base").encode_ordinary(text))
    root, raw_dir, cache, maps = setup_layers(tmp_path, count)
    v3.build([root], raw_dir, cache, "local", "1", count,
             lambda piece, a, b, context: v3.validate(SELECTION, a, b, piece), hierarchy_cache=maps)
    for k, v in {"LLM_URL": "http://unused/v1", "KNOWLEDGE_DIR": str(root), "MERGE_SOURCES": "",
                 "REVIEW_DIR": "", "LLM_CONTEXT_TOKENS": "65536", "LLM_MODEL": "local",
                 "CAG_RELATION_DIR": str(raw_dir), "CAG_DENOISE_DIR": str(cache),
                 "CAG_MAP_DIR": str(maps), "CAG_KNOWLEDGE_MAP": "1", "CAG_RELATION_MAP": "1",
                 "CAG_MAP_REVISION": "1", "CAG_SEMANTIC_DENOISE": "1"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("CAG_DENOISE_VERSION", raising=False)
    async_client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: async_client(trust_env=False, **kw))
    try:
        sys.modules.pop("app", None)
        mod = importlib.import_module("app")
        assert mod.DENOISE_STATUS["version"] == 3
        assert mod.SYSTEM == mod.MAP_SYSTEM + mod.denoise_tail
        assert mod.SYSTEM != mod.V2_DENOISE_SYSTEM
        assert BASE in mod.denoise_tail and GAP in mod.denoise_tail
        assert mod.request_body("x")["messages"][0]["content"] == mod.request_body("y")["messages"][0]["content"]
        assert not mod.RELATION_STATUS["included_in_prefix"]
    finally:
        sys.modules.pop("app", None)


def test_prep_default_reuses_existing_v1_v2(tmp_path, monkeypatch):
    root, raw_dir, cache, maps = setup_layers(tmp_path)
    def unexpected(*args):
        raise AssertionError("existing layers must not be regenerated")
    monkeypatch.setattr(km, "model_entry", unexpected)
    monkeypatch.setattr(raw, "model_entry", unexpected)
    monkeypatch.setattr(v1, "model_entry", unexpected)
    monkeypatch.setattr(v2, "model_entry", unexpected)
    calls = []
    def extract(client, url, model, piece, a, b, context, effort):
        calls.append(context)
        return v3.validate(SELECTION, a, b, piece)
    monkeypatch.setattr(v3, "model_entry", extract)
    for k, v in {"LLM_URL": "http://unused/v1", "KNOWLEDGE_DIR": str(root), "MERGE_SOURCES": "",
                 "LLM_MODEL": "local", "CAG_RELATION_DIR": str(raw_dir), "CAG_DENOISE_DIR": str(cache),
                 "CAG_MAP_DIR": str(maps), "CAG_KNOWLEDGE_MAP": "1", "CAG_RELATION_MAP": "1",
                 "CAG_MAP_REVISION": "1", "CAG_SEMANTIC_DENOISE": "1"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("CAG_DENOISE_VERSION", raising=False)
    km.main()
    km.main()
    assert len(calls) == 1 and calls[0]["current"]["summary"] == "Anna ismerőse."


def test_unavailable_review_preserves_v1_and_retries_only_failed_block(tmp_path):
    root, raw_dir, cache, maps = setup_layers(tmp_path)
    calls = []
    def extract(piece, a, b, context):
        calls.append(piece)
        if len(calls) == 1:
            raise v3.ReviewUnavailable("all_rows_invalid")
        return v3.validate(SELECTION, a, b, piece)
    args = ([root], raw_dir, cache, "local", "1", len, extract)
    render_args = ([("D001", "a.txt", km.digest(SOURCE))], raw_dir, cache, "local", "1", len, 100000)
    stats = v3.build(*args, hierarchy_cache=maps)
    assert stats["failed_documents"] == stats["failed_blocks"] == 0
    assert stats["fallback_blocks"] == 1
    tail, status = v3.render(*render_args, hierarchy_cache=maps)
    assert tail == v1.render(*render_args)[0]
    assert status["indexed_documents"] == 1
    assert status["fallback_blocks"] == 1 and status["fallback_locations"] == ["[D001/P03] #1"]
    assert v3.build(*args, hierarchy_cache=maps)["generated_blocks"] == 1
    tail, status = v3.render(*render_args, hierarchy_cache=maps)
    assert EXTRA in tail and GAP in tail and status["fallback_blocks"] == 0
    assert v3.build(*args, hierarchy_cache=maps)["reused"] == 1 and len(calls) == 2


def test_bad_model_output_reports_failure_after_compact_retries():
    calls = []
    def handler(request):
        calls.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop",
            "message": {"content": "not JSON"}}]})
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(v3.ReviewUnavailable, match="invalid_json_or_schema"):
            v3.model_entry(client, "http://mock/v1", "local", SOURCE, V1, V2, None, "low")
    assert len(calls) == 3 and "RETRY" in calls[1]["messages"][0]["content"]


def test_corrupt_fallback_cannot_include_unverified_selection():
    with pytest.raises(ValueError, match="fallback"):
        v3.checked({"keep_v2": [0], "evidence": [], "fallback": True}, V1, V2, SOURCE)
