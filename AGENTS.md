# Repository Guidelines

Hierarchical Knowledge-Augmented CAG (Cache-Augmented Generation with Hierarchical Knowledge Navigation) is a containerized full-context knowledge gateway: a minimal FastAPI service loads a local knowledge tree and
answers questions through an **already running** OpenAI-compatible LLM server. CAG does not start
an inference engine; it only connects to one. PDF sources are converted to text by a one-shot
container that exits before the gateway starts.

## Project Structure & Module Organization

- `docker-compose.yml` — defines `pdf-prep`, `knowledge-prep`, and `cag-api`. Do not add a `vllm` service here;
  the model server is owned by another stack (`basalt-qwen38-spark-basalt-1`, host port 8013).
- `cag-api/app.py` — the whole API: knowledge loader, prompt, `/ask`, `/ask/stream`, and the
  chat UI at `/`.
- `cag-api/knowledge_map.py` — offline local-model navigation map, content-addressed
  checkpoints in review-data, and bounded deterministic rendering.
- `cag-api/review.py` — suggestion storage, admin decisions, approved-knowledge export, and
  human-approved override metadata.
- `cag-api/static/index.html` — the chat UI. Plain HTML/JS, no build step; served by
  `FileResponse`, not a `StaticFiles` mount, so it needs no extra path config.
- `cag-api/static/ui.js` — shared plain-JS theme and Hungarian/English interface localization,
  loaded by both HTML pages through `/ui.js`.
- `cag-api/Dockerfile` — gateway image (Python 3.12 slim, FastAPI/uvicorn/httpx).
- `pdf-prep/convert.sh` — one-shot `pdftotext -layout` pass over `knowledge/`.
- `merge-knowledge.py` — merges the read-only source trees into one gateway-visible tree. It is
  **not** in the gateway image (`COPY app.py .` only); Compose mounts the repo root to `/merge`,
  and `MERGE` in `app.py` is only the path to it.
- `knowledge/` — **input**: hand-written `.md`/`.txt` plus any `.pdf`. Local-only, see below.
- `knowledge-txt/`, `pdf-archive/` — **generated**: converted text and archived originals.
  Keep both out of version control.

Sources nest arbitrarily; each document gets a stable `[Dxxx]` ID and relative path in
the prompt. PDF pages use compact `[Pxx]` markers.

**No corpus is committed.** `knowledge/` holds the locally dropped PDFs and notes, so every
contributor answers from their own material; the generated trees are ignored too. A fresh clone
therefore starts with an empty corpus and `/ask` answers from nothing until someone puts files in
`knowledge/` and runs `./start.sh`.

## Build, Test, and Development Commands

- `./start.sh` — the normal entry point. Checks the shared LLM first and refuses to start
  without it, rebuilds, runs `pdf-prep` and `knowledge-prep`, waits for the gateway, then prints the corpus size.
  Override with `LLM_URL=` or `CAG_PORT=`.
- `./stop.sh` — stop the stack, keeping the volume (see the non-root section for why).
- `./logs.sh` — follow all services; `./logs.sh cag-api`, `./logs.sh pdf-prep -n 50`, or
  `./logs.sh --no-follow` for a snapshot.
- `curl -s http://localhost:8013/v1/models` — confirm the shared LLM is up. It must list
  `shared-local`; CAG has no fallback if this server is down.
- `curl -s localhost:8091/ask -H 'content-type: application/json' -d '{"question":"mi a CAG?"}'`
  — smoke-test the gateway.
- `curl -s localhost:8091/knowledge` — corpus size vs limit, see Corpus Size Limit.
- `docker compose logs -f pdf-prep` — which PDFs converted, which were skipped.
- `docker compose up -d` — re-run PDF conversion after editing `knowledge/`, no rebuild needed.
- Iterate without rebuilding:
  `pip install fastapi uvicorn httpx tiktoken tzdata`, then
  `LLM_URL=http://localhost:8013/v1 KNOWLEDGE_DIR=./knowledge MERGE_SOURCES= \`
  `uvicorn app:app --reload --port 8091` (from `cag-api/`). Needs the same deps as the image,
  `tiktoken` included: `app.py` imports it at module level, so a host without it fails at import.

## Configuration

- `KNOWLEDGE_MAX_TOKENS` — optional configured soft corpus ceiling (`tiktoken o200k_base`).
  If unset or empty, the effective soft limit is `0.75 * context_limit`; if set, it is the
  upper cap in `min(KNOWLEDGE_MAX_TOKENS, 0.75 * context_limit)`. At 85% of the soft limit the gateway
  reports `knowledge.warning`; above the soft limit `too_large` is also true. This is a
  **tuning knob for latency and quality, not the hard limit**.
- The hard context limit is read from the model server (`/health` `max_context`, falling back to
  `/v1/models` `max_model_len`) and is `model_context - CAG_MAX_TOKENS`. At 90% of this hard
  limit the gateway exits at startup with a request to reduce the knowledge base. The
  thresholds and sizes are reported by `/knowledge` and included in `/ask` responses.
- `LLM_URL` — base URL of the OpenAI-compatible server, no trailing slash, `/chat/completions` is
  appended. In Compose this is `http://host.docker.internal:8013/v1`, resolved by the
  `host-gateway` entry in `extra_hosts`. Outside Docker use `http://localhost:8013/v1`.
- `LLM_MODEL` — served model id, defaults to `shared-local`.
- `CAG_PORT` — host port for the gateway, default `8091`. Port 8080 is taken by open-webui.
  `VLLM_URL` is the old variable name and is no longer read.
- `CAG_MAX_TOKENS` — the completion budget, default `8192`. The server pays thinking *and*
  answer out of this one budget (`thinking budget ... (answer-room auto)`), so a small value
  silently truncates answers.
  It also sets the corpus ceiling: the server rejects any request where prompt plus
  `max_tokens` exceeds the window, so raising this lowers `context_limit` one-for-one.
- `CAG_SESSION_AFFINITY` defaults to `false`. Only `true` (case-insensitive) enables
  one process-wide upstream `x-session-id` for warmup, chat and streaming. Keep the
  header out of the prompt. Verify cache reuse on the actual engine.
  On our NVIDIA DGX Spark running Basalt, the engine reprocessed the entire corpus
  on every question after a restart with a shared session ID. Omitting the header
  restored prefix cache reuse. Keep affinity off unless a comparison on the target
  engine shows a benefit. Use the same corpus and different questions after warmup
  in both runs. Compare cached prompt tokens and time to first token.
- `CAG_SHARED_SESSIONS` — the number of pre-warmed, per-slot upstream sessions. Direct
  application runs default to `0`; Compose and `start.sh` default to `2`. A nonzero value
  also determines the gateway concurrency and uses fixed per-slot session headers.
  Set it to `0` to use the ordinary `CAG_SESSION_AFFINITY` behavior instead.
- `CAG_CONCURRENCY` — maximum concurrent LLM requests made by this gateway. Direct runs default
  to `1`; Compose defaults to `2`. When `CAG_SHARED_SESSIONS` is nonzero, it overrides this
  setting. The model server must independently allow at least the same number of sequences
  (`MAX_SEQS` in `nemo-spark/compose.yaml`). Raising either setting requires enough GPU/KV-cache
  memory and a load/OOM test; do not raise it blindly on the shared server.
- `LLM_CONTEXT_TOKENS` — overrides the model window. Leave it unset: the gateway first reads
  `/health` `max_context`, then falls back to `/v1/models` `max_model_len` for servers whose
  health response is empty.
- `CAG_REASONING_EFFORT` — optional; Compose defaults to `low`, while direct application runs
  omit it unless set. The value is passed through to the server/model unchanged (empty or `none`
  omits the field), because accepted values differ between
  servers/models, for example `xHigh`. The following is a historical measurement from an earlier
  server; current models may accept different values and have different defaults:

  | effort | thinking | answer | finish |
  | --- | --- | --- | --- |
  | `none` | 0 | 3982 | `stop` |
  | `medium` | 213 | 3883 | `length` |
  | unset | 259 | 3837 | `length` |
  | `low` | 344 | 3752 | `length` |

  These measurements do not define a gateway default. Reasoning and answer share
  `CAG_MAX_TOKENS`, so long reasoning can still end with `finish_reason: length`; choose a value
  supported by the current model or raise the completion budget.
- `CAG_UID` / `CAG_GID` — uid:gid all containers run as, default `1004:1004`, shared via the
  `x-runas` anchor. Set it to your own `id -u`/`id -g` if that is not you, or the containers
  write files you cannot delete.

## Running as a Non-Root User

All containers run as `CAG_UID:CAG_GID`, so `knowledge-txt/`, `pdf-archive/` and the
`knowledge-all` volume stay owned by the human, not root. Two Docker behaviours make this
non-obvious, and both already bit this repo:

- A **named volume** root inherits its owner from the image directory of the same path, and
  Docker will not fix it afterwards. That is why `cag-api/Dockerfile` creates `/knowledge-all`
  with `chown 1004:1004`: without it the volume root is `0755 root` and `merge-knowledge.py` dies
  with `PermissionError` at gateway startup. Verified after `docker compose down -v`: a fresh
  volume root is `1004:1004`. Re-create the volume after changing that ownership — the copy
  happens only on first creation, so an existing volume keeps the old owner forever.
- A **host bind** whose source does not exist is created by the daemon as root, so a bind mount
  cannot bootstrap `knowledge-all`: it reproduces the same root-ownership loop. Keep that path a
  named volume.
- `docker compose run` overrides neither `user:` nor `entrypoint`. For debugging pass
  `--entrypoint bash --no-deps`; a plain `docker run` must repeat the mounts itself.
- `KNOWLEDGE_DIR` — tree the gateway reads, `/knowledge-all` in the container.
- `MERGE_SOURCES` — colon-separated input trees for the merge, precedence order first. Set it
  empty to skip merging and read `KNOWLEDGE_DIR` directly (local iteration).

## Corpus Size Limit

The whole corpus is sent as the system prompt on **every** request, so its size is a latency
cost and KV memory requirement as well as a context-window constraint. An earlier `shared-local`
configuration had a 262144 token window (`k8v4` KV, 1 slot); the historical cold-prefill timings were:

| Corpus | Prompt time |
| --- | --- |
| 39k tokens | ~20 s |
| 78k tokens | ~38 s |
| 93k tokens | ~47 s |
| 157k tokens | ~80 s |

Re-measured with high-entropy filler (cold prefix, 1 slot) the curve is linear at roughly
1800 tok/s: 30k ~15 s, 60k ~33 s, 109k ~60 s, 139k ~72 s.

`KNOWLEDGE_MAX_TOKENS` therefore budgets response time, not the window. By default the effective
soft ceiling is 75% of the hard context limit; an explicitly configured value is an optional
upper cap. 85% of that soft ceiling produces a warning. Raise it only if you accept the linear wait;
the server is shared, so every request blocks other stacks for that time too.

The window is a **hard wall**, and it moves with the answer budget. The server rejects a request
when prompt plus `max_tokens` exceeds it, and never truncates: `prompt (109241 tokens) + max
tokens (153000) exceeds the context (262144)`. The usable corpus is therefore
`model_context - CAG_MAX_TOKENS`, which `/knowledge` reports as `context_limit` with
`context_overflow` when the corpus passes it. At 90% of `context_limit` startup is refused;
growing the corpus to the wall buys nothing: at
~1800 tok/s the prompt alone is a ~145 s wait, and the thinking budget scales with the same
`max_tokens`, so a big corpus only fits at a small answer budget. Keep `KNOWLEDGE_MAX_TOKENS` far
below `context_limit` and treat 100k as a ceiling, not a target.

Size is measured with `tiktoken` `o200k_base`. That is a **measured match, not a general truth**:
over the current corpus the server reported 36987 tokens against tiktoken's 36824, and per-text
ratios ran 0.90–1.00 (magyar 0.95, angol 1.00, kód 0.93, SQL 0.95). `cl100k_base` is 1.19× and
`gpt2` 1.52× off, so neither is usable.

The match holds because of how the engine tokenizes, not because the model is an OpenAI model.
The serving code (`/opt/basalt/tools/tokenizer.py`) reads its tokenizer out of the model file and
pre-tokenizer from `tokenizer.ggml.pre`, defaulting to `qwen35`; the `qwen4` pre-tokenizer is
commented as "the qwen35 split, tiktoken-encoded". So `o200k_base` is right **for this model on
this host** — re-measure after any model or engine change:

```
curl -s localhost:8013/tokenize -d '{"model":"x","content":"<szöveg>"}' \
  | python3 -c 'import sys,json;print(len(json.load(sys.stdin)["tokens"]))'
```

(`POST /tokenize` with a `content` string is the server's own endpoint, not the OpenAI
`/v1/tokenize`, and it ignores `model`.) The corpus is Hungarian, so expect tiktoken to read a few
percent **low** — that is the one direction a budget must not err in. Keep it comfortably under
262144 to leave room for reasoning and the answer.

The chatml wrapper is added separately: tiktoken does not fold `im_start`/`im_end` into plain
text, so `CHATML_OVERHEAD_TOKENS` covers it. A token count alone is not comparable across these.

## Coding Style & Naming Conventions

- Python 3.12, 4-space indentation, PEP 8. No linter/formatter is configured; keep imports at
  module top and helpers as plain module-level functions (see `load_knowledge`, `ask`).
- `SCREAMING_CASE` for module constants (`LLM`, `KDIR`, `SYSTEM`), `snake_case` for functions.
- Comments should state a constraint, not narrate the code.
- Add dependencies to the single `pip install` line in the Dockerfile, not ad hoc pins.
- The gateway needs `tiktoken` for the corpus budget; its BPE file ships in the wheel, so the
  count works with no network at startup. Do not swap it for a heuristic ratio — the earlier
  2.26 chars/token estimate was 1.52× high on this corpus and fired the warning far too early.
- Shell here is **bash**, not POSIX `sh`. Debian's `/bin/sh` is dash, which rejects `read -d` and
  `mapfile`; that failure is silent and converts zero files.

## Testing Guidelines

The review API tests use `pytest` in `cag-api/tests/test_*.py` and mock the LLM HTTP call, so no
GPU or running server is required. Run them with
`python -m pytest -q cag-api/tests/test_review.py`. Also validate the pipeline end to end: drop a
PDF in `knowledge/`, confirm `pdf-prep` logs `OK`, confirm the merged tree has no `.pdf`, and ask
the gateway about text that exists only in the PDF.

## Approved Knowledge Overrides

- Approved `M` items are additional facts unless the reviewer explicitly supplies
  `supersedes` with a `Dxxx`, `Dxxx/Pxx`, or `Mxxxx` reference. An explicit reference gives
  the approved statement precedence over the named source; without it, no override occurs.
  Self-references and malformed references are rejected. The original source remains in the
  prompt, and the trusted system prompt explains the precedence rule; do not move that rule
  into untrusted approved statement text.
- The export contains `Approved-By`, `Approved-At`, optional `Supersedes`, and optional
  `Effective-At` metadata followed by `---` and the approved statement. Existing databases
  are migrated with `ALTER TABLE`; omitted decision metadata retains the submitted value,
  while an explicitly empty value clears it. Evaluate effective dates at export and
  startup (Europe/Budapest unless an offset is given). Never mutate a live prefix.
- Keep the path-to-ID registry in the review database across corpus rebuilds.
  A D override pins the current text digest at submission and approval. Never infer
  missing legacy digests from current file ordering. Exclude unresolved targets,
  changed versions, cycles and dependent items from the export. Keep the records
  visible for review. Without REVIEW_DIR only transient sorted numbering is available.
- Reviewer names and approval timestamps are sent to the model in the system prompt. The
  question, model answer, rationale, and decision history are not exported. Source labels
  identify human-approved facts and explicit overrides in API/UI source lists.
- Only revoked items can be permanently deleted from the admin UI/API. Deletion requires
  the admin key and reviewer name and removes both the item and its events from SQLite;
  pending, approved, and rejected items must not be deleted. A running gateway still needs
  a restart before the removed item disappears from its prompt.
- Approved knowledge and revocations require a gateway restart. Keep `SYSTEM` byte-identical
  across requests for prefix caching, and do not add request-specific data to it.

## Architecture Notes

- PDF handling, in order: `pdf-prep` writes text to `knowledge-txt/` and moves the original into
  `pdf-archive/`; `cag-api` then runs `merge-knowledge.py` into the writable `knowledge-all`
  volume, and the merge keeps only `.md`/`.txt`. The `pdf-prep` mount of `knowledge/` is
  writeable because it moves files out of it; the gateway's own mount (`/knowledge-src`) is `:ro`.
  `convert_pdf.py` splits `pdftotext`'s form-feed page boundaries and writes `[Pxx]` markers;
  the API builds the document/page source index from those markers.
- `knowledge-prep` starts only after `pdf-prep` exits 0; `cag-api` starts only after
  `knowledge-prep` exits 0 (`service_completed_successfully`). If every PDF
  fails to convert, `convert.sh` exits 1, so the gateway cannot start on empty knowledge. Scanned
  or image PDFs are not extractable by `pdftotext` and need OCR, not this pipeline.
- A converted PDF is **moved** (`mv`) out of `knowledge/` into `pdf-archive/`, so no PDF is on
  disk twice and the source tree keeps only what still needs conversion. The move happens only
  after a successful conversion: a failing PDF stays in `knowledge/` so it can be retried.
- `pdf-prep` scans **both** trees, so a lost `.txt` is rebuilt from the archive. The checkpoint is
  `mtime(.txt) >= mtime(archive PDF)` plus the presence of a `[Pxx]` marker. `mv` preserves the
  source mtime, so the archive can never look newer than what it was converted from; the marker
  check regenerates old, unmarked output after the format change. Do not "improve" this to a
  `cp -u`/`cmp` content test — that was the previous design, and because `cp` stamps the copy with
  the *current* time, an "archive is older" comparison never fires and every PDF reconverts on
  every start.
- Filenames may contain spaces, so both scans use NUL-delimited `find -print0`; line-based
  iteration splits such names into several bogus entries. Touch an archive PDF (or delete its
  `.txt`) to force reconversion.
- `merge-knowledge.py` filters to `.md`/`.txt`, so a PDF left in either tree is never counted
  twice in the corpus. Keep that filter: the gateway reads every file it globs as text, so a stray
  binary would be pasted into the prompt verbatim.
- The corpus is read once at import into `SYSTEM`, so corpus changes need a restart.
- The one-shot map builder reads the same visible text files in the same source precedence,
  creates page-aware semantic navigation entries with the existing local LLM, and writes
  only under `/review/knowledge-map`. The loader accepts entries only for matching content
  digest and schema/model/revision signature, then adds a bounded core topic list and
  map at the prefix boundaries. Never expose a generated map as a new D/M source or let
  it override approved knowledge. Keep the original text intact. Map preparation must
  finish before warmup, and must not run per request or mutate a live prefix.
- The navigation map is enabled by default on master. `CAG_KNOWLEDGE_MAP=0` removes it
  from the prefix and skips its offline preparation without dropping any source or checkpoints.
  `CAG_MAP_REVISION` must be changed when the served model changes under the same ID.
  `CAG_MAP_MAX_TOKENS` caps the map in the prompt (default 20000, further limited by
  corpus size and context headroom). Run `python -m pytest -q cag-api/tests`.
- `/ask/stream` filters the upstream SSE: it drops `: keep-alive` comment lines,
  forwards `delta.reasoning` or `delta.reasoning_content` as `thinking` NDJSON events,
  and forwards only `delta.content` as `token` NDJSON events. The final `done` event includes
  validated `sources`; the UI renders them as a list. The UI is NDJSON, not `EventSource`,
  because `EventSource` cannot POST.
- Streaming hides prompt processing, not its cost. Measured through the gateway: 2.6 s to the
  first token on a fresh question (prefix cache hits on the shared prompt), but a cold cache
  scales with corpus size (39k tokens ~20 s). The "waiting" line in the UI is there for that case.
- Prefix caching is the main performance lever: `SYSTEM` must stay byte-identical across
  requests, and the server reports hits as `usage.prompt_tokens_details.cached_tokens`. Never
  interpolate timestamps or request data into `SYSTEM`, and keep the `sorted()` in
  `load_knowledge` — unstable ordering defeats the cache. `ask("Szia", max_tokens=1)` on startup
  warms it deliberately.
- On the historical **single-slot** `shared-local` configuration, only one prompt was cached at a time: the engine
  parks a single conversation (`/metrics` -> `conversation.parked == 1`), so a second corpus
  evicts the first and switching back re-prefills it. Splitting the corpus into 2-4 system
  prompts and walking the list therefore costs a full cold prefill *per segment*, which is worse
  than one large prompt. A byte-identical shared head is not reused either: a warm 30k prefix
  reused by a 139k prompt reported `cached_tokens=0`. Do not split the corpus into per-query prompts.
  The 2026-12-28 DGX Spark A/B benchmark with a 1M window confirmed two distinct full
  prefixes can remain resident on a suitably provisioned multi-slot Basalt server.
- On that single-slot configuration, `x-session-id` did not change this, nor did `--conversation-cache-mib`: with
  `--max-running 1` there is one slot, and the cache holds one parked conversation regardless of
  budget. Historical per-slot KV usage was ~13.8 KiB/token at `k8v4` (100k tokens ~1.3 GiB).
  On multi-slot servers, both slot availability and KV memory capacity matter.
- The `shared-local` server emits chain-of-thought in separate `reasoning`/`reasoning_content`
  fields, not in `message.content`. The non-streaming `ask_endpoint` reads `content` only;
  `/ask/stream` forwards it as `thinking` for the collapsible UI. Do not switch to a raw-text
  completion endpoint without deciding how to handle it.
- Thinking is billed from the same `max_tokens` as the answer, so `/ask` returns `finish_reason`:
  without it a truncated answer (`length`) looks complete. See the `CAG_REASONING_EFFORT` table in
  Configuration for the measured split.
- `LLM_URL` and `KNOWLEDGE_DIR` use `os.environ[...]` and fail fast when unset.

## Security & Configuration

- `knowledge/` is `:ro` for the gateway and writeable for `pdf-prep`, which only ever `mv`s a
  converted PDF out of it. Neither may create files inside it.
- `convert.sh` deliberately does not silence `pdftotext`: an `2>/dev/null` there reported a real
  permission failure as "scanned image", which sends you hunting for OCR instead of `chown`.
- The gateway binds `0.0.0.0:8080` in-container and `/ask` is unauthenticated. It reaches a shared
  host model server, so keep the published port unpublished or reverse-proxied on shared hosts.
- The model server is shared with other stacks; its context and slots are not dedicated to CAG,
  so keep `max_tokens` modest instead of raising it to compensate.

## Commit & Pull Request Guidelines

History holds a single `initial commit`, so there is no convention to inherit yet. Use imperative,
scoped subjects such as `api: raise default max_tokens` or `compose: retarget model server`. PRs
should state what changed
and why, link issues, and include the exact `curl` invocation plus response for any change to
`/ask` or the prompt.



## A/B benchmark

- `./benchmark.sh` pauses and restores the gateway and uses the existing local model. Keep the two fixed logical sessions and verify server-reported cached prompt tokens after both warmups; never assume a physical slot number or report invalid cache measurements as valid.
- `BASE_SYSTEM` is the pre-map prefix; both variants use identical request parameters and the same intent suffix. Do not send corpus or answers outside the local engine. `benchmark-results/` is ignored. Use `python -m unittest discover -s cag-api/tests -p test_benchmark.py` for mocked streaming tests.

- The 2026-12-28 three-repeat DGX Spark benchmark (66 valid LLM requests) measured 99.94%+ cache hits for both prefixes and 31.03/30.95 s median total time (base/map). The map is integrated as an optional navigation feature, not a correctness guarantee. Keep benchmark raw output local; see README for measured values and limitations.
- Keep multi-step processing and validation orchestration outside CAG; the planned AI-Dashboard CAG skill consumes this gateway. Do not add a per-question harness or mutate the fixed prefix without explicit design approval.

## Semantic relation map (default on)

- `cag-api/relation_map.py` extracts literal-evidence-anchored name mentions
  and relation candidates during knowledge preparation, not per request.
  Store checkpoints separately in `/review/relation-map`, bind them to
  source digests and model/revision/schema, and reject stale or unmarked partial
  documents. Retry invalid model responses with a compact request, then bounded
  smaller source spans, merging only validated rows into the original block.
  Persistent extraction errors may publish an explicit empty fallback marker
  in an otherwise aligned manifest, never a successful block checkpoint.
  Retry markers at next preparation, preserve valid checkpoint keys, expose
  fallback counts/locations in relation status, and refuse relation-based
  benchmarks until these markers are resolved.
  Validate verbatim excerpts and both names; use actual block page ranges.
  Literal presence does not prove semantic correctness or identity. Equal
  name strings are only navigation hints; never auto-merge unrelated entities
  or promote generated edges to authoritative D/M sources.
- Preserve `BASE_SYSTEM`, `MAP_SYSTEM` and the final `SYSTEM` as fixed
  byte-identical prefixes. Both layers default to `1` in Compose. `CAG_KNOWLEDGE_MAP=0` and
  `CAG_RELATION_MAP=0` independently skip preparation and rendering of their
  layer, preserve checkpoints, and preserve the original source prefix. The
  relation layer is bounded by `CAG_RELATION_MAX_TOKENS` (20000),
  corpus fraction and remaining context headroom.
- `./benchmark.sh --comparison relations` compares exactly two variants
  using two preflight-verified logical sessions; existing default hierarchy
  A/B excludes relations on both sides. `--comparison semantic` compares base
  with the relation-only prefix; all comparisons require previously prepared
  checkpoints and do not change the gateway flags. Test all four configurations.
  Human source scoring remains required.

## Semantic denoising

- The application includes an optional offline review layer after raw relation extraction
  (`CAG_SEMANTIC_DENOISE=1` in Compose; requires the relation layer). It replaces the raw
  relation tail, never appends noise alongside the reviewed facts. Preserve raw checkpoints
  and keep the base and hierarchy prefixes identical. No per-request model calls.
- Use the original block, indexed raw candidates and (if enabled) the source/version-aligned
  hierarchy entry plus up to four deterministic same-document distant matching entries as
  untrusted data. Review for semantic fidelity, not compression. Prefer complementary evidence
  to trivial repetitions; preserve important overlap and do not assume hierarchy coverage.
  Require original-block verbatim evidence and entity anchors; existing candidate indices are
  required for reviewed raw facts. In hierarchy-aware mode only, allow empty candidate indices
  for important newly discovered facts grounded in the original block. Distant summaries are
  navigation hints, never evidence; preserve uncertainty, negation, direction, conditions and attribution. Model
  review plus lexical validation does not establish semantic truth. Do not infer identity
  across documents or create a new authoritative source.
- Cache in `/review/semantic-denoise` (hierarchy-aware mode in its own subdirectory), signed
  against model/prompt/revision and source/raw/selected hierarchy context digests. The raw
  and hierarchy builders retain their signatures. A changed context invalidates affected blocks. Never publish unmarked partial, stale or failed documents; fail enabled preparation
  explicitly rather than silently reverting to raw relations. The explicitly marked raw
  fallback block is the exception: keep original alignment with empty review entries
  (including hierarchy-aware and consensus passes), never generate substitute facts
  from it, and invalidate those review inputs when raw extraction recovers.
  Disabling retains checkpoints.
- `CAG_DENOISE_MAX_TOKENS` defaults to 40000, bounded by context headroom, not a compression
  target. Report candidate counts, coverage and included facts separately from accuracy.
- `./benchmark.sh --comparison denoise` compares hierarchy+raw with hierarchy+reviewed
  using exactly two existing preflight-verified logical sessions; existing comparisons
  explicitly disable denoising. Source review and recall/noise measurements are required.


### V3 semantic consensus (default)

- `CAG_DENOISE_VERSION=3` by default, 1/2 for reproducibility. V1
  implementation and signature are frozen in `semantic_denoise_v1.py`;
  V2 remains unchanged. V3 selects V2 indices and up to two original-block
  verbatim source excerpts; never generate new free-text statements or
  allow the model to delete/rewrite V1. Preserve V1's exact budgeted tail
  before adding anything. A budget shortfall or retained V1 noise must
  be surfaced, not represented as a quality win.
- Reuse V1 root and V2 hierarchy-aware cache; isolate standalone V2
  and V3's two modes. All V3 manifests bind to source/version, prior
  outputs and hierarchy context. Validate quote anchors and candidate
  indices, atomically publish complete documents only. No retrieval or
  extra per-question calls; no changes to base text/hierarchy or KV routing.
- `--comparison denoise-v3` measures V2 vs V3 using the same two
  preflight-verified logical sessions, cache statistics and questions.
  `--comparison denoise` compares raw vs active denoise. Require
  source-checked quality before promoting V3 or claiming superiority.

- V3 model review exhaustion is an explicit exception to fail-closed preparation: after three attempts, use only the already validated V1 baseline for that source block, marked with `fallback_blocks` and `fallback_locations`. Do not checkpoint this as a successful review; retry it on the next preparation. Corrupt/stale/missing source data, storage and other errors remain fatal. Benchmark results with fallback blocks represent degraded V3, not a fully reviewed V3.

