"""Local A/B benchmark of the exact CAG prefixes; no extra inference service."""
import argparse
import csv
import hashlib
import json
import os
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

SESSIONS = {"base": "vizsla-cag-1", "map": "vizsla-cag-2"}
FIELDS = ("phase", "question_id", "repeat", "variant", "session_id", "started_at_utc", "ended_at_utc",
          "prefix_sha256", "question", "expected", "route", "prompt_tokens",
          "cached_tokens", "uncached_tokens", "cache_hit", "speed_valid",
          "ttft_s", "first_answer_s", "total_s", "completion_tokens",
          "finish_reason", "answer", "sources", "error", "manual_score")


def cache_stats(usage, threshold):
    prompt = usage.get("prompt_tokens")
    details = usage.get("prompt_tokens_details") or {}
    cached = details.get("cached_tokens")
    if (type(prompt) is not int or type(cached) is not int
            or not 0 <= cached <= prompt or prompt == 0):
        return {"prompt_tokens": prompt, "cached_tokens": cached,
                "uncached_tokens": None, "cache_hit": None, "speed_valid": False}
    ratio = cached / prompt
    return {"prompt_tokens": prompt, "cached_tokens": cached,
            "uncached_tokens": prompt - cached, "cache_hit": ratio,
            "speed_valid": ratio >= threshold}


def stream_one(client, url, body, session, threshold):
    """Measure from transmission to first generated/visible text and close."""
    start = time.perf_counter()
    first = visible = None
    usage, finish, parts = {}, None, []
    done = False
    headers = {"x-session-id": session, "x-session-conversations": "1"}
    with client.stream("POST", url, headers=headers, json=body) as response:
        response.raise_for_status()
        for line in response.iter_lines():
            if not line.startswith("data:"):
                continue
            payload = line[5:].strip()
            if payload == "[DONE]":
                done = True
                break
            chunk = json.loads(payload)
            if chunk.get("error"):
                raise RuntimeError(str(chunk["error"]))
            choices = chunk.get("choices") or []
            choice = choices[0] if choices else {}
            usage.update(chunk.get("usage") or choice.get("usage") or {})
            finish = choice.get("finish_reason") or finish
            delta = choice.get("delta") or {}
            content = delta.get("content")
            reasoning = delta.get("reasoning_content") or delta.get("reasoning")
            now = time.perf_counter() - start
            if (content or reasoning) and first is None:
                first = now
            if content:
                if visible is None:
                    visible = now
                parts.append(content)
    result = cache_stats(usage, threshold)
    result.update(ttft_s=first, first_answer_s=visible,
                  total_s=time.perf_counter() - start,
                  completion_tokens=usage.get("completion_tokens"),
                  finish_reason=finish, answer="".join(parts))
    if not done or not finish:
        result.update(speed_valid=False, error="Incomplete SSE stream")
    return result


def alternating_order(index, variants=("base", "map")):
    return variants if index % 2 == 0 else variants[::-1]


def pairs(questions, repeats, variants=("base", "map")):
    for repeat in range(1, repeats + 1):
        for index, question in enumerate(questions):
            for variant in alternating_order(index + repeat - 1, variants):
                yield repeat, question, variant


def summarize(rows, variants=("base", "map")):
    summary = {}
    for variant in variants:
        selected = [r for r in rows if r["phase"] == "test" and r["variant"] == variant]
        valid = [r for r in selected if r.get("speed_valid")]
        stats = {"requests": len(selected), "valid_speed": len(valid),
                 "local_metadata": sum(r.get("route") == "local" for r in selected),
                 "truncated": sum(r.get("finish_reason") == "length" for r in selected),
                 "errors": sum(bool(r.get("error")) for r in selected)}
        for key in ("ttft_s", "first_answer_s", "total_s", "cache_hit",
                    "prompt_tokens", "cached_tokens", "uncached_tokens", "completion_tokens"):
            values = [r[key] for r in valid if r.get(key) is not None]
            stats["median_" + key] = statistics.median(values) if values else None
        summary[variant] = stats
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--comparison", choices=("hierarchy", "relations", "semantic", "denoise", "denoise-v3"), default="hierarchy",
                        help="hierarchy: base vs map; relations: map vs map+relations; semantic: base vs relation-only; denoise: raw vs configured reviewed relations; denoise-v3: V2 vs V3 (two slots).")
    parser.add_argument("--questions", type=Path)
    parser.add_argument("--output-dir", type=Path, default=Path("benchmark-results"))
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--min-cache-hit", type=float, default=0.98)
    parser.add_argument("--continue-on-cache-miss", action="store_true",
                        help="Collect answers even if cache reuse cannot be verified; exclude from speed comparison.")
    args = parser.parse_args()
    if args.repeats < 1 or not 0 < args.min_cache_hit <= 1:
        parser.error("repeats must be positive and min-cache-hit must be in (0, 1]")
    question_file = args.questions or Path(__file__).with_name(
        "benchmark-questions.json" if args.comparison == "hierarchy" else "benchmark-relations.json")
    questions = json.loads(question_file.read_text(encoding="utf-8"))
    if (not isinstance(questions, list) or not questions
            or any(not isinstance(q, dict) or not q.get("id") or not q.get("question")
                   for q in questions)
            or len({q["id"] for q in questions}) != len(questions)):
        parser.error("questions must be a non-empty list with unique id and question")

    # Select only the layers needed for this isolated benchmark process.
    # No preparation or change to the running gateway's configuration.
    flags = {"CAG_KNOWLEDGE_MAP": "0" if args.comparison == "semantic" else "1",
             "CAG_RELATION_MAP": "0" if args.comparison == "hierarchy" else "1",
             "CAG_SEMANTIC_DENOISE": "1" if args.comparison in ("denoise", "denoise-v3") else "0"}
    if args.comparison == "denoise-v3":
        flags["CAG_DENOISE_VERSION"] = "3"
    previous = {k: os.environ.get(k) for k in flags}
    os.environ.update(flags)
    try:
        import app as cag
    finally:
        for k, v in previous.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    map_system = getattr(cag, "MAP_SYSTEM", cag.SYSTEM)
    map_tokens = getattr(cag, "MAP_KNOWLEDGE_TOKENS", cag.KNOWLEDGE_TOKENS)
    if args.comparison != "hierarchy" and cag.RELATION_STATUS.get("fallback_blocks", 0):
        parser.error("Incomplete relation blocks (fallback). Retry ./start.sh before benchmarking.")
    if args.comparison == "denoise":
        prefixes = {"raw": cag.RAW_RELATION_SYSTEM, "denoise": cag.SYSTEM}
        estimated = {"raw": cag.RAW_RELATION_KNOWLEDGE_TOKENS, "denoise": cag.KNOWLEDGE_TOKENS}
        if (map_system == cag.BASE_SYSTEM or prefixes["raw"] == map_system
                or prefixes["denoise"] == map_system or prefixes["raw"] == prefixes["denoise"]):
            parser.error("Both non-empty relation layers must be prepared. Run ./start.sh with CAG_SEMANTIC_DENOISE=1.")
        for coverage in (cag.RELATION_STATUS, cag.DENOISE_STATUS):
            if coverage["indexed_documents"] != coverage["documents"]:
                parser.error("Incomplete denoise comparison coverage. Check knowledge-prep logs.")
        sessions = {"raw": "vizsla-cag-1", "denoise": "vizsla-cag-2"}
    elif args.comparison == "denoise-v3":
        prefixes = {"v2": cag.V2_DENOISE_SYSTEM, "v3": cag.SYSTEM}
        estimated = {"v2": cag.V2_DENOISE_KNOWLEDGE_TOKENS, "v3": cag.KNOWLEDGE_TOKENS}
        if (map_system == cag.BASE_SYSTEM or any(p == map_system for p in prefixes.values())
                or prefixes["v2"] == prefixes["v3"]):
            parser.error("Both distinct V2/V3 layers must be prepared. Run CAG_DENOISE_VERSION=3 ./start.sh.")
        for coverage in (cag.V2_DENOISE_STATUS, cag.DENOISE_STATUS):
            if coverage["indexed_documents"] != coverage["documents"]:
                parser.error("Incomplete V2/V3 comparison coverage.")
        sessions = {"v2": "vizsla-cag-1", "v3": "vizsla-cag-2"}
    elif args.comparison == "relations":
        prefixes = {"map": map_system, "relations": cag.SYSTEM}
        estimated = {"map": map_tokens, "relations": cag.KNOWLEDGE_TOKENS}
        if map_system == cag.BASE_SYSTEM or prefixes["map"] == prefixes["relations"]:
            parser.error("Both maps must be prepared. Run CAG_KNOWLEDGE_MAP=1 CAG_RELATION_MAP=1 ./start.sh.")
        coverage = cag.RELATION_STATUS
        if coverage["indexed_documents"] != coverage["documents"]:
            parser.error("Incomplete relation map coverage. Check knowledge-prep logs and retry ./start.sh.")
        sessions = {"map": "vizsla-cag-1", "relations": "vizsla-cag-2"}
    elif args.comparison == "semantic":
        prefixes = {"base": cag.BASE_SYSTEM, "semantic": cag.SYSTEM}
        estimated = {"base": cag.BASE_KNOWLEDGE_TOKENS, "semantic": cag.KNOWLEDGE_TOKENS}
        if map_system != cag.BASE_SYSTEM or prefixes["base"] == prefixes["semantic"]:
            parser.error("Relation-only prefix unavailable. Run CAG_KNOWLEDGE_MAP=0 CAG_RELATION_MAP=1 ./start.sh.")
        coverage = cag.RELATION_STATUS
        if coverage["indexed_documents"] != coverage["documents"]:
            parser.error("Incomplete relation map coverage. Check knowledge-prep logs and retry ./start.sh.")
        sessions = {"base": "vizsla-cag-1", "semantic": "vizsla-cag-2"}
    else:
        prefixes = {"base": cag.BASE_SYSTEM, "map": map_system}
        estimated = {"base": cag.BASE_KNOWLEDGE_TOKENS, "map": map_tokens}
        if prefixes["base"] == prefixes["map"]:
            parser.error("No active navigation map. Run CAG_KNOWLEDGE_MAP=1 ./start.sh to prepare it first.")
        sessions = SESSIONS
    variants = tuple(prefixes)
    hashes = {k: hashlib.sha256(v.encode()).hexdigest() for k, v in prefixes.items()}
    run = args.output_dir / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    run.mkdir(parents=True)
    metadata = {"model": os.getenv("LLM_MODEL", "shared-local"),
                "context": cag.MODEL_CONTEXT, "answer_budget": cag.MAX_TOKENS,
                "reasoning_effort": cag.REASONING_EFFORT, "temperature": 0.2,
                "prefix_sha256": hashes, "sessions": sessions, "comparison": args.comparison,
                "questions_file": question_file.name, "estimated_prefix_tokens": estimated,
                "relation_status": getattr(cag, "RELATION_STATUS", {}),
                "denoise_status": getattr(cag, "DENOISE_STATUS", {}),
                "map_status": cag.MAP_STATUS, "min_cache_hit": args.min_cache_hit,
                "repeats": args.repeats,
                "note": "Logical session IDs only; physical backend slot not asserted. Scores require human source review."}
    (run / "config.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Results: {run}", flush=True)
    rows = []
    status = 0
    preflight_ok = False
    with httpx.Client(timeout=httpx.Timeout(600, connect=10), trust_env=False) as client, \
            (run / "results.jsonl").open("w", encoding="utf-8") as out, \
            (run / "results.csv").open("w", encoding="utf-8", newline="") as table:
        writer = csv.DictWriter(table, fieldnames=FIELDS)
        writer.writeheader()

        def run_one(phase, variant, question, repeat=0):
            row = {"phase": phase, "variant": variant, "session_id": sessions[variant],
                   "prefix_sha256": hashes[variant], "question_id": question["id"],
                   "question": question["question"], "expected": question.get("expected", ""),
                   "repeat": repeat, "manual_score": "", "route": "llm", "speed_valid": False,
                   "started_at_utc": datetime.now(timezone.utc).isoformat()}
            try:
                routed, local = cag.route_question(question["question"]) if phase == "test" else (question["question"], None)
                if local is not None:
                    _, answer, sources = local
                    row.update(route="local", answer=answer, sources=sources,
                               finish_reason="stop")
                else:
                    body = cag.request_body(routed, max_tokens=1 if phase != "test" else None,
                                            stream=True)
                    body["messages"][0]["content"] = prefixes[variant]
                    row.update(stream_one(client, f"{cag.LLM}/chat/completions",
                                          body, sessions[variant], args.min_cache_hit))
                    if phase == "test":
                        row["answer"], row["sources"] = cag.answer_with_sources(row["answer"])
                    else:
                        row["answer"] = ""
                    if phase == "test" and row.get("ttft_s") is None:
                        row.update(speed_valid=False, error="No generated token")
            except Exception as exc:
                row.update(error=str(exc), speed_valid=False)
            row["ended_at_utc"] = datetime.now(timezone.utc).isoformat()
            rows.append(row)
            out.write(json.dumps(row, ensure_ascii=False) + "\n")
            out.flush()
            csv_row = dict(row)
            csv_row["sources"] = json.dumps(row.get("sources", []), ensure_ascii=False)
            writer.writerow(csv_row)
            table.flush()
            ratio = row.get("cache_hit")
            cache = f"{ratio:.2%}" if ratio is not None else "unknown"
            print(f"{phase:5} {variant:4} {question['id']}: cache={cache} "
                  f"TTFT={row.get('ttft_s')} valid={row['speed_valid']} "
                  f"{row.get('error', '')}", flush=True)
            return row

        # Warm both, then alternate distinct suffixes to detect eviction.
        for variant in variants:
            row = run_one("warm", variant, {"id": "warm", "question": "Bemelegítés. Válaszolj egy szóval."})
            if row.get("error"):
                status = 2
                break
        if status == 0:
            checks = []
            for i, variant in enumerate(variants * 2, 1):
                checks.append(run_one("probe", variant, {"id": f"probe-{i}",
                                  "question": f"Cache-próba {i}. Válaszolj egy szóval."}))
            preflight_ok = all(r["speed_valid"] for r in checks)
            if not preflight_ok:
                print("Cache preflight FAILED: two resident prefixes not verified.", flush=True)
                if not args.continue_on_cache_miss:
                    status = 2
        if status == 0:
            for repeat, question, variant in pairs(questions, args.repeats, variants):
                row = run_one("test", variant, question, repeat)
                if row["route"] == "llm" and not row["speed_valid"] and not args.continue_on_cache_miss:
                    print("Cache/stream validation failed; stopping. Partial results retained.", flush=True)
                    status = 2
                    break
    summary = {"complete": status == 0, "cache_preflight_ok": preflight_ok, "variants": summarize(rows, variants)}
    # Avoid publishing a misleading overall speed comparison if some runs were invalid.
    summary["all_llm_tests_valid"] = status == 0 and preflight_ok and any(r["phase"] == "test" and r["route"] == "llm" for r in rows) and all(
        r["speed_valid"] for r in rows if r["phase"] == "test" and r["route"] == "llm")
    (run / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2), flush=True)
    return status


if __name__ == "__main__":
    raise SystemExit(main())
