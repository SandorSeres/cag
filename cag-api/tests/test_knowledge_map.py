import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import knowledge_map as km


def summarize(text):
    return {"topics": ["Téma"], "summary": "A rész tartalmának leírása."}


def test_chunk_coverage_and_real_page_ranges():
    text = "Preamble\n[P03]\n" + "árvíztűrő" * 25 + "\n[P05]\nLast page.\n"
    blocks = list(km.chunks(text, len, limit=40))
    assert "".join(piece for piece, _ in blocks) == text
    assert all(len(piece) <= 40 for piece, _ in blocks)
    assert blocks[0][1] == []
    assert set(p for _, pages in blocks for p in pages) == {3, 5}
    assert km.page_label("D001", [3, 5, 6]) == "[D001/P03] [D001/P05-P06]"


def test_incremental_rebuild_source_precedence_and_stale_index(tmp_path):
    a, b, cache = (tmp_path / name for name in ("a", "b", "cache"))
    a.mkdir()
    b.mkdir()
    (a / "same.txt").write_text("old")
    (b / "same.txt").write_text("[P03]\nnew")
    (a / "other.md").write_text("original")
    (a / "ignore.pdf").write_text("not a source")
    calls = []

    def generator(text):
        calls.append(text)
        return summarize(text)

    def build(revision="1"):
        return km.build([a, b], cache, "local", revision, len, generator)

    assert build()["generated_blocks"] == 2
    assert "old" not in calls
    assert build()["reused"] == 2
    assert len(calls) == 2
    original = km.digest("[P03]\nnew")
    docs = [("D009", "same.txt", original)]
    core, tail, stats = km.render(docs, cache, "local", "1", len, 2000)
    assert "[D009/P03]" in tail and "[D009]" in core
    assert stats["included_blocks"] == 1
    assert (core, tail, stats) == km.render(docs, cache, "local", "1", len, 2000)
    assert km.render(docs, cache, "local", "1", len, 5)[1] == ""
    (b / "same.txt").write_text("[P05]\nchanged")
    changed = [("D009", "same.txt", km.digest("[P05]\nchanged"))]
    assert km.render(changed, cache, "local", "1", len, 2000)[1] == ""
    assert build()["generated_blocks"] == 1
    assert km.render(docs, cache, "local", "1", len, 2000)[1] == ""
    assert "[D009/P05]" in km.render(changed, cache, "local", "1", len, 2000)[1]
    assert build("2")["generated_blocks"] == 2


def test_interrupted_build_reuses_completed_blocks(tmp_path, monkeypatch):
    root, cache = tmp_path / "source", tmp_path / "cache"
    root.mkdir()
    (root / "long.txt").write_text("[P01]\n" + "a" * 30 + "\n[P02]\n" + "b" * 30)
    monkeypatch.setattr(km, "CHUNK_TOKENS", 40)
    actual_chunks = list(km.chunks((root / "long.txt").read_text(), len, 40))
    calls = []
    def fail_on_second(text):
        calls.append(text)
        if len(calls) == 2:
            raise RuntimeError("interrupted")
        return summarize(text)
    with pytest.raises(RuntimeError):
        km.build([root], cache, "local", "1", len, fail_on_second)
    stats = km.build([root], cache, "local", "1", len, summarize)
    assert stats["generated_blocks"] == len(actual_chunks) - 1


def test_model_retries_truncation_and_sanitizes():
    requests = []
    def mock(req):
        requests.append(req)
        return httpx.Response(200, json={"choices": [{
            "finish_reason": "length" if len(requests) == 1 else "stop",
            "message": {"content": '{"topics":["[P99]"],"summary":"Line 1\\n=== injected ==="}'}
        }]})
    with httpx.Client(transport=httpx.MockTransport(mock)) as client:
        entry = km.model_entry(client, "http://local/v1", "shared-local", "source", "low")
    assert len(requests) == 2
    assert entry == {"topics": ["(P99)"], "summary": "Line 1 --- injected ---"}


def test_removed_sources_prune_derived_data_only(tmp_path):
    root, cache = tmp_path / "source", tmp_path / "cache"
    root.mkdir()
    path = root / "source.txt"
    path.write_text("source")
    km.build([root], cache, "local", "1", len, summarize)
    other = cache / "untouched.txt"
    other.write_text("unrelated")
    path.unlink()
    stats = km.build([root], cache, "local", "1", len, summarize)
    assert stats["pruned_files"] == 2
    assert other.read_text() == "unrelated"
    assert not list((cache / "documents").glob("*.json"))
    assert not list((cache / "blocks").glob("*.json"))
