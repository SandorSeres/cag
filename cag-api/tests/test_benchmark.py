import json
import sys
import tempfile
import types
from unittest.mock import patch
import unittest
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import benchmark


class BenchmarkTests(unittest.TestCase):
    def test_cache_stats_are_strict(self):
        for usage in ({}, {"prompt_tokens": 0}, {"prompt_tokens": 100, "prompt_tokens_details": {"cached_tokens": 101}},
                      {"prompt_tokens": 100, "prompt_tokens_details": {"cached_tokens": 97}}):
            self.assertFalse(benchmark.cache_stats(usage, .98)["speed_valid"])
        result = benchmark.cache_stats({"prompt_tokens": 100, "prompt_tokens_details": {"cached_tokens": 98}}, .98)
        self.assertTrue(result["speed_valid"])
        self.assertEqual(result["uncached_tokens"], 2)

    def test_alternation(self):
        qs = [{"id": "a"}, {"id": "b"}]
        order = [(r, q["id"], v) for r, q, v in benchmark.pairs(qs, 2)]
        self.assertEqual(order[:4], [(1, "a", "base"), (1, "a", "map"),
                                    (1, "b", "map"), (1, "b", "base")])
        self.assertEqual(len(order), 8)
        self.assertEqual(order[4:6], [(2, "a", "map"), (2, "a", "base")])
        self.assertNotEqual(benchmark.SESSIONS["base"], benchmark.SESSIONS["map"])

    def test_stream_and_headers(self):
        def handler(request):
            self.assertEqual(request.headers["x-session-id"], benchmark.SESSIONS["map"])
            self.assertEqual(request.headers["x-session-conversations"], "1")
            self.assertEqual(json.loads(request.content)["messages"][0]["content"], "mapped")
            events = [
                {"choices": [{"delta": {"reasoning": "think"}}]},
                {"choices": [{"delta": {"content": "answer"}}]},
                {"choices": [{"delta": {}, "finish_reason": "stop"}]},
                {"choices": [], "usage": {"prompt_tokens": 1000, "prompt_tokens_details": {"cached_tokens": 999}, "completion_tokens": 2}},
            ]
            return httpx.Response(200, text=": keep-alive\n\n" + "\n\n".join("data: " + json.dumps(e) for e in events) + "\n\ndata: [DONE]\n\n")
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            result = benchmark.stream_one(client, "http://mock", {"messages": [{"content": "mapped"}]}, benchmark.SESSIONS["map"], .98)
        self.assertEqual(result["answer"], "answer")
        self.assertTrue(result["speed_valid"])
        self.assertLessEqual(result["ttft_s"], result["first_answer_s"])
        self.assertEqual(result["finish_reason"], "stop")

    def test_incomplete_stream_invalid(self):
        def handler(request):
            return httpx.Response(200, text='data: {"choices":[{"delta":{"content":"hi"}}],"usage":{"prompt_tokens":100,"prompt_tokens_details":{"cached_tokens":100}}}\n\n')
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            result = benchmark.stream_one(client, "http://mock", {}, "s", .98)
        self.assertFalse(result["speed_valid"])
        self.assertIn("Incomplete", result["error"])

    def test_summary_excludes_probe_and_invalid(self):
        rows = [{"phase": "probe", "variant": "base", "speed_valid": True, "ttft_s": 100},
                {"phase": "test", "variant": "base", "speed_valid": True, "ttft_s": 1},
                {"phase": "test", "variant": "base", "speed_valid": False, "ttft_s": 900}]
        stats = benchmark.summarize(rows)["base"]
        self.assertEqual(stats["median_ttft_s"], 1)
        self.assertEqual(stats["valid_speed"], 1)

    def test_full_workflow_and_failed_preflight(self):
        def fake_app():
            return types.SimpleNamespace(BASE_SYSTEM="baseline", SYSTEM="mapped", MODEL_CONTEXT=1000,
                MAX_TOKENS=50, REASONING_EFFORT="low", MAP_STATUS={"tokens": 10},
                BASE_KNOWLEDGE_TOKENS=100, KNOWLEDGE_TOKENS=110, LLM="http://mock",
                route_question=lambda q: (q, None),
                request_body=lambda q, **kwargs: {"messages": [{"role": "system", "content": "mapped"}, {"role": "user", "content": q}]},
                answer_with_sources=lambda a: (a, []))
        calls = []
        def stream(client, url, body, session, threshold):
            prefix = body["messages"][0]["content"]
            self.assertEqual(prefix, "baseline" if session == benchmark.SESSIONS["base"] else "mapped")
            calls.append(session)
            return {"speed_valid": True, "cache_hit": .999, "ttft_s": .1, "answer": "ok",
                    "finish_reason": "stop"}
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            qfile = path / "q.json"
            qfile.write_text('[{"id":"q","question":"test"}]')
            args = ["benchmark", "--questions", str(qfile), "--output-dir", str(path / "pass"), "--repeats", "1"]
            with patch.dict(sys.modules, {"app": fake_app()}), patch.object(sys, "argv", args), patch.object(benchmark, "stream_one", stream):
                self.assertEqual(benchmark.main(), 0)
            self.assertEqual(calls, [benchmark.SESSIONS[k] for k in ("base", "map", "base", "map", "base", "map", "base", "map")])
            summary = json.loads(next((path / "pass").glob("*/summary.json")).read_text())
            self.assertTrue(summary["all_llm_tests_valid"])
            args[4] = str(path / "fail")
            with patch.dict(sys.modules, {"app": fake_app()}), patch.object(sys, "argv", args), patch.object(benchmark, "stream_one", return_value={"speed_valid": False, "answer": "", "finish_reason": "stop"}):
                self.assertEqual(benchmark.main(), 2)
            summary = json.loads(next((path / "fail").glob("*/summary.json")).read_text())
            self.assertFalse(summary["cache_preflight_ok"])
            self.assertEqual(summary["variants"]["base"]["requests"], 0)

    def test_relations_comparison_exact_two_prefixes(self):
        app = types.SimpleNamespace(BASE_SYSTEM="base", MAP_SYSTEM="hierarchy",
            SYSTEM="hierarchy+relations", MODEL_CONTEXT=1000, MAX_TOKENS=50,
            REASONING_EFFORT="low", MAP_STATUS={"tokens": 10},
            RELATION_STATUS={"tokens": 20, "indexed_documents": 1, "documents": 1}, BASE_KNOWLEDGE_TOKENS=100,
            MAP_KNOWLEDGE_TOKENS=110, KNOWLEDGE_TOKENS=130, LLM="http://mock",
            route_question=lambda q: (q, None),
            request_body=lambda q, **kwargs: {"messages": [
                {"role": "system", "content": "hierarchy+relations"},
                {"role": "user", "content": q}]},
            answer_with_sources=lambda a: (a, []))
        calls = []
        def stream(client, url, body, session, threshold):
            prefix = body["messages"][0]["content"]
            self.assertEqual(prefix, "hierarchy" if session == "vizsla-cag-1" else "hierarchy+relations")
            calls.append(session)
            return {"speed_valid": True, "cache_hit": .999, "ttft_s": .1,
                    "answer": "ok", "finish_reason": "stop"}
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            qfile = path / "q.json"
            qfile.write_text('[{"id":"q","question":"test"}]')
            args = ["benchmark", "--comparison", "relations", "--questions", str(qfile),
                    "--output-dir", str(path / "pass"), "--repeats", "1"]
            with patch.dict(sys.modules, {"app": app}), patch.object(sys, "argv", args), patch.object(benchmark, "stream_one", stream):
                self.assertEqual(benchmark.main(), 0)
            self.assertEqual(calls, ["vizsla-cag-1", "vizsla-cag-2"] * 4)
            config = json.loads(next((path / "pass").glob("*/config.json")).read_text())
            self.assertEqual(config["estimated_prefix_tokens"], {"map": 110, "relations": 130})
            summary = json.loads(next((path / "pass").glob("*/summary.json")).read_text())
            self.assertEqual(set(summary["variants"]), {"map", "relations"})
            self.assertTrue(summary["all_llm_tests_valid"])

    def test_denoise_comparison_exact_two_prefixes(self):
        app = types.SimpleNamespace(BASE_SYSTEM="base", MAP_SYSTEM="hierarchy",
            RAW_RELATION_SYSTEM="hierarchy+relations", SYSTEM="hierarchy+clean", RAW_RELATION_KNOWLEDGE_TOKENS=130, DENOISE_STATUS={"indexed_documents": 1, "documents": 1}, MODEL_CONTEXT=1000, MAX_TOKENS=50,
            REASONING_EFFORT="low", MAP_STATUS={"tokens": 10},
            RELATION_STATUS={"tokens": 20, "indexed_documents": 1, "documents": 1}, BASE_KNOWLEDGE_TOKENS=100,
            MAP_KNOWLEDGE_TOKENS=110, KNOWLEDGE_TOKENS=135, LLM="http://mock",
            route_question=lambda q: (q, None),
            request_body=lambda q, **kwargs: {"messages": [
                {"role": "system", "content": "hierarchy+relations"},
                {"role": "user", "content": q}]},
            answer_with_sources=lambda a: (a, []))
        calls = []
        def stream(client, url, body, session, threshold):
            prefix = body["messages"][0]["content"]
            self.assertEqual(prefix, "hierarchy+relations" if session == "vizsla-cag-1" else "hierarchy+clean")
            calls.append(session)
            return {"speed_valid": True, "cache_hit": .999, "ttft_s": .1,
                    "answer": "ok", "finish_reason": "stop"}
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            qfile = path / "q.json"
            qfile.write_text('[{"id":"q","question":"test"}]')
            args = ["benchmark", "--comparison", "denoise", "--questions", str(qfile),
                    "--output-dir", str(path / "pass"), "--repeats", "1"]
            with patch.dict(sys.modules, {"app": app}), patch.object(sys, "argv", args), patch.object(benchmark, "stream_one", stream):
                self.assertEqual(benchmark.main(), 0)
            self.assertEqual(calls, ["vizsla-cag-1", "vizsla-cag-2"] * 4)
            config = json.loads(next((path / "pass").glob("*/config.json")).read_text())
            self.assertEqual(config["estimated_prefix_tokens"], {"raw": 130, "denoise": 135})
            summary = json.loads(next((path / "pass").glob("*/summary.json")).read_text())
            self.assertEqual(set(summary["variants"]), {"raw", "denoise"})
            self.assertTrue(summary["all_llm_tests_valid"])

    def test_v3_comparison_exact_two_prefixes(self):
        app = types.SimpleNamespace(BASE_SYSTEM="base", MAP_SYSTEM="hierarchy",
            V2_DENOISE_SYSTEM="hierarchy+v2", SYSTEM="hierarchy+v3", V2_DENOISE_KNOWLEDGE_TOKENS=130, V2_DENOISE_STATUS={"indexed_documents": 1, "documents": 1}, DENOISE_STATUS={"indexed_documents": 1, "documents": 1}, MODEL_CONTEXT=1000, MAX_TOKENS=50,
            REASONING_EFFORT="low", MAP_STATUS={"tokens": 10},
            RELATION_STATUS={"tokens": 20, "indexed_documents": 1, "documents": 1}, BASE_KNOWLEDGE_TOKENS=100,
            MAP_KNOWLEDGE_TOKENS=110, KNOWLEDGE_TOKENS=135, LLM="http://mock",
            route_question=lambda q: (q, None),
            request_body=lambda q, **kwargs: {"messages": [
                {"role": "system", "content": "hierarchy+v2"},
                {"role": "user", "content": q}]},
            answer_with_sources=lambda a: (a, []))
        calls = []
        def stream(client, url, body, session, threshold):
            prefix = body["messages"][0]["content"]
            self.assertEqual(prefix, "hierarchy+v2" if session == "vizsla-cag-1" else "hierarchy+v3")
            calls.append(session)
            return {"speed_valid": True, "cache_hit": .999, "ttft_s": .1,
                    "answer": "ok", "finish_reason": "stop"}
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            qfile = path / "q.json"
            qfile.write_text('[{"id":"q","question":"test"}]')
            args = ["benchmark", "--comparison", "denoise-v3", "--questions", str(qfile),
                    "--output-dir", str(path / "pass"), "--repeats", "1"]
            with patch.dict(sys.modules, {"app": app}), patch.object(sys, "argv", args), patch.object(benchmark, "stream_one", stream):
                self.assertEqual(benchmark.main(), 0)
            self.assertEqual(calls, ["vizsla-cag-1", "vizsla-cag-2"] * 4)
            config = json.loads(next((path / "pass").glob("*/config.json")).read_text())
            self.assertEqual(config["estimated_prefix_tokens"], {"v2": 130, "v3": 135})
            summary = json.loads(next((path / "pass").glob("*/summary.json")).read_text())
            self.assertEqual(set(summary["variants"]), {"v2", "v3"})
            self.assertTrue(summary["all_llm_tests_valid"])

    def test_semantic_comparison_exact_two_prefixes(self):
        app = types.SimpleNamespace(BASE_SYSTEM="base", MAP_SYSTEM="base",
            SYSTEM="base+relations", MODEL_CONTEXT=1000, MAX_TOKENS=50,
            REASONING_EFFORT="low", MAP_STATUS={"tokens": 0},
            RELATION_STATUS={"tokens": 20, "indexed_documents": 1, "documents": 1},
            BASE_KNOWLEDGE_TOKENS=100, MAP_KNOWLEDGE_TOKENS=100,
            KNOWLEDGE_TOKENS=120, LLM="http://mock",
            route_question=lambda q: (q, None),
            request_body=lambda q, **kwargs: {"messages": [
                {"role": "system", "content": "base+relations"},
                {"role": "user", "content": q}]},
            answer_with_sources=lambda a: (a, []))
        calls = []
        def stream(client, url, body, session, threshold):
            prefix = body["messages"][0]["content"]
            self.assertEqual(prefix, "base" if session == "vizsla-cag-1" else "base+relations")
            calls.append(session)
            return {"speed_valid": True, "cache_hit": .999, "ttft_s": .1,
                    "answer": "ok", "finish_reason": "stop"}
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            qfile = path / "q.json"
            qfile.write_text('[{"id":"q","question":"test"}]')
            args = ["benchmark", "--comparison", "semantic", "--questions", str(qfile),
                    "--output-dir", str(path / "pass"), "--repeats", "1"]
            with patch.dict(sys.modules, {"app": app}), patch.object(sys, "argv", args), patch.object(benchmark, "stream_one", stream):
                self.assertEqual(benchmark.main(), 0)
            self.assertEqual(calls, ["vizsla-cag-1", "vizsla-cag-2"] * 4)
            config = json.loads(next((path / "pass").glob("*/config.json")).read_text())
            self.assertEqual(config["estimated_prefix_tokens"], {"base": 100, "semantic": 120})
            summary = json.loads(next((path / "pass").glob("*/summary.json")).read_text())
            self.assertEqual(set(summary["variants"]), {"base", "semantic"})
            self.assertTrue(summary["all_llm_tests_valid"])

    def test_relation_fallback_refuses_benchmark_before_model_calls(self):
        for comparison in ("relations", "semantic", "denoise", "denoise-v3"):
            app = types.SimpleNamespace(BASE_SYSTEM="base", SYSTEM="base+map",
                KNOWLEDGE_TOKENS=100, RELATION_STATUS={"fallback_blocks": 1})
            with tempfile.TemporaryDirectory() as temp:
                qfile = Path(temp) / "q.json"
                qfile.write_text('[{"id":"q","question":"test"}]')
                args = ["benchmark", "--comparison", comparison, "--questions", str(qfile)]
                with patch.dict(sys.modules, {"app": app}), patch.object(sys, "argv", args), patch.object(benchmark, "stream_one") as stream:
                    with self.assertRaises(SystemExit) as exc:
                        benchmark.main()
                    self.assertEqual(exc.exception.code, 2)
                    stream.assert_not_called()


if __name__ == "__main__":
    unittest.main()
