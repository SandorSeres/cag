# Repository Guidelines

CAG is a containerized RAG gateway: a minimal FastAPI service loads a local knowledge tree and
answers questions through an **already running** OpenAI-compatible LLM server. CAG does not start
an inference engine; it only connects to one. PDF sources are converted to text by a one-shot
container that exits before the gateway starts.

## Project Structure & Module Organization

- `docker-compose.yml` — defines `pdf-prep` and `cag-api`. Do not add a `vllm` service here;
  the model server is owned by another stack (`basalt-qwen38-spark-basalt-1`, host port 8013).
- `cag-api/app.py` — the whole API: knowledge loader, prompt, `/ask` endpoint.
- `cag-api/Dockerfile` — gateway image (Python 3.12 slim, FastAPI/uvicorn/httpx).
- `pdf-prep/convert.sh` — one-shot `pdftotext -layout` pass over `knowledge/`.
- `merge-knowledge.py` — merges the read-only source trees into one gateway-visible tree.
- `knowledge/` — **input**: hand-written `.md`/`.txt` plus any `.pdf`. Local-only, see below.
- `knowledge-txt/`, `pdf-archive/` — **generated**: converted text and archived originals.
  Keep both out of version control.

Sources nest arbitrarily; the relative path labels each excerpt in the prompt.

**No corpus is committed.** `knowledge/` holds the locally dropped PDFs and notes, so every
contributor answers from their own material; the generated trees are ignored too. A fresh clone
therefore starts with an empty corpus and `/ask` answers from nothing until someone puts files in
`knowledge/` and runs `./start.sh`.

## Build, Test, and Development Commands

- `./start.sh` — the normal entry point. Checks the shared LLM first and refuses to start
  without it, rebuilds, runs `pdf-prep`, waits for the gateway, then prints the corpus size.
  Override with `LLM_URL=` or `CAG_PORT=`.
- `./stop.sh` — stop the stack, keeping the volume (see the non-root section for why).
- `./logs.sh` — follow both services; `./logs.sh cag-api`, `./logs.sh pdf-prep -n 50`, or
  `./logs.sh --no-follow` for a snapshot.
- `curl -s http://localhost:8013/v1/models` — confirm the shared LLM is up. It must list
  `shared-local`; CAG has no fallback if this server is down.
- `curl -s localhost:8091/ask -H 'content-type: application/json' -d '{"question":"mi a CAG?"}'`
  — smoke-test the gateway.
- `curl -s localhost:8091/knowledge` — corpus size vs limit, see Corpus Size Limit.
- `docker compose logs -f pdf-prep` — which PDFs converted, which were skipped.
- `docker compose up -d` — re-run PDF conversion after editing `knowledge/`, no rebuild needed.
- Iterate without rebuilding:
  `LLM_URL=http://localhost:8013/v1 KNOWLEDGE_DIR=./knowledge MERGE_SOURCES= \`
  `uvicorn app:app --reload --port 8091`

## Configuration

- `KNOWLEDGE_MAX_TOKENS` — corpus ceiling, default `100000` tokens (`tiktoken o200k_base`).
  Exceeding it logs a startup warning naming how much to cut, and reports it on `/knowledge` and
  in every `/ask` response (`knowledge.too_large`).
- `LLM_URL` — base URL of the OpenAI-compatible server, no trailing slash, `/chat/completions` is
  appended. In Compose this is `http://host.docker.internal:8013/v1`, resolved by the
  `host-gateway` entry in `extra_hosts`. Outside Docker use `http://localhost:8013/v1`.
- `LLM_MODEL` — served model id, defaults to `shared-local`.
- `CAG_PORT` — host port for the gateway, default `8091`. Port 8080 is taken by open-webui.
  `VLLM_URL` is the old variable name and is no longer read.
- `CAG_MAX_TOKENS` — the completion budget, default `4096`. The server pays thinking *and*
  answer out of this one budget (`thinking budget ... (answer-room auto)`), so a small value
  silently truncates answers.
- `CAG_REASONING_EFFORT` — default `none`. Valid values are `none|low|medium|high|max`; an invalid
  value is accepted and treated as `none`, so a typo will not fail loudly. Measured with a long
  question at cap 4096:

  | effort | thinking | answer | finish |
  | --- | --- | --- | --- |
  | `none` | 0 | 3982 | `stop` |
  | `medium` | 213 | 3883 | `length` |
  | unset | 259 | 3837 | `length` |
  | `low` | 344 | 3752 | `length` |

  Every setting except `none` ran out of budget, so `none` is the default: the whole cap goes to
  the answer and the answer completes. Thinking is also the noisy part of the budget — it does
  not track question difficulty, and `low` measured *higher* than unset here. If you want
  reasoning anyway, raise `CAG_MAX_TOKENS` as well or you will trade truncation for thinking.
- `CAG_UID` / `CAG_GID` — uid:gid both containers run as, default `1004:1004`, shared via the
  `x-runas` anchor. Set it to your own `id -u`/`id -g` if that is not you, or the containers
  write files you cannot delete.

## Running as a Non-Root User

Both containers run as `CAG_UID:CAG_GID`, so `knowledge-txt/`, `pdf-archive/` and the
`knowledge-all` volume stay owned by the human, not root. Two Docker behaviours make this
non-obvious, and both already bit this repo:

- A **named volume** root starts as `0755 root` and Docker cannot fix it afterwards. The fix is
  in `cag-api/Dockerfile`: the image creates `/knowledge-all` with the right owner, because the
  daemon copies an existing image directory into a volume when it first creates it. Run
  `docker compose down -v` after changing that ownership — copy-on-create happens only once.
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
cost, not a context-window problem. `shared-local` has a 262144 token window (`k8v4` KV, 1 slot);
the slot is the binding limit because prompt processing is serial:

| Corpus | Prompt time |
| --- | --- |
| 39k tokens | ~20 s |
| 78k tokens | ~38 s |
| 93k tokens | ~47 s |
| 157k tokens | ~80 s |

`KNOWLEDGE_MAX_TOKENS` (default `100000`) therefore budgets response time, not the window:
~50 s per question, leaving ~28k tokens of the 262144 for the answer. Raise it only if you accept
the linear wait; the server is shared, so every request blocks other stacks for that time too.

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
curl -s localhost:8013/tokenize -d '{"model":"x","content":"<szöveg>"}' | wc -w   # szerver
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

No test suite exists. Validate the pipeline end to end: drop a PDF in `knowledge/`, confirm
`pdf-prep` logs `OK`, confirm the merged tree has no `.pdf`, and ask the gateway about text that
exists only in the PDF. If adding tests, use `pytest` plus `pytest-asyncio` in `cag-api/tests/test_*.py` and mock the LLM
HTTP call so no GPU or running server is required.

## Architecture Notes

- PDF handling, in order: `pdf-prep` writes text to `knowledge-txt/` and copies originals to
  `pdf-archive/`; `cag-api` then runs `merge-knowledge.py` into the writable `knowledge-all`
  volume. `pdf-prep` **cannot** write into `knowledge/` — that mount is `:ro`, and a bind mount
  cannot be both source and destination of one conversion.
- `cag-api` starts only after `pdf-prep` exits 0 (`service_completed_successfully`). If every PDF
  fails to convert, `convert.sh` exits 1, so the gateway cannot start on empty knowledge. Scanned
  or image PDFs are not extractable by `pdftotext` and need OCR, not this pipeline.
- A converted PDF is **moved** (`mv`) out of `knowledge/` into `pdf-archive/`, so no PDF is on
  disk twice and the source tree keeps only what still needs conversion. The move happens only
  after a successful conversion: a PDF that fails stays in `knowledge/` so it can be retried.
  `pdf-prep` scans both trees, and the checkpoint is the archive mtime vs the text mtime (`mv`
  preserves the source mtime, so the archive can never look newer — the earlier `cp -u` version
  got this backwards and reconverted forever). Filenames may contain spaces, so the scan uses
  NUL-delimited `find -print0`; line-based iteration splits such names. `merge-knowledge.py` drops
  them, so a PDF is never double-counted in the corpus. Conversion is incremental: a PDF is
  skipped when `pdf-archive/` matches it byte for byte (`cmp`) and the converted text is not
  older than the PDF. Compare **content**, never the archive's mtime — `cp -u` makes the archive
  copy *newer* than the source, so an "archive is older" test never fires and reconverts forever.
  Touch a PDF to force reconversion, or delete its archive copy.
- `merge-knowledge.py` filters to `.md`/`.txt`. Keep that filter: the gateway reads every file it
  globs as text, so a stray binary would be pasted into the prompt verbatim.
- The corpus is read once at import into `SYSTEM`, so corpus changes need a restart.
- Prefix caching is the main performance lever: `SYSTEM` must stay byte-identical across
  requests, and the server reports hits as `usage.prompt_tokens_details.cached_tokens`. Never
  interpolate timestamps or request data into `SYSTEM`, and keep the `sorted()` in
  `load_knowledge` — unstable ordering defeats the cache. `ask("Szia", max_tokens=1)` on startup
  warms it deliberately.
- The `shared-local` server emits chain-of-thought in a separate `reasoning_content` field, not in
  `message.content`. `ask_endpoint` reads `content` only, so reasoning stays hidden; do not
  switch to a raw-text completion endpoint without deciding how to strip it.
- Thinking is billed from the same `max_tokens` as the answer, and its budget scales **with the
  cap**: 512 gave ~250 thinking tokens, 4096 gave 3071. A long answer therefore needs a large
  cap, and `/ask` returns `finish_reason` so truncation (`length`) is visible instead of looking
  like a complete answer. Measured at cap 4096: reasoning 3071 + answer, `finish_reason: length`.
- `LLM_URL` and `KNOWLEDGE_DIR` use `os.environ[...]` and fail fast when unset.

## Security & Configuration

- `knowledge/` is mounted `:ro` — the gateway must never write there.
- `convert.sh` deliberately does not silence `pdftotext`: an `2>/dev/null` there reported a real
  permission failure as "scanned image", which sends you hunting for OCR instead of `chown`.
- The gateway binds `0.0.0.0:8080` in-container and `/ask` is unauthenticated. It reaches a shared
  host model server, so keep the published port unpublished or reverse-proxied on shared hosts.
- The model server is shared with other stacks; its context and slots are not dedicated to CAG,
  so keep `max_tokens` modest instead of raising it to compensate.

## Commit & Pull Request Guidelines

No Git history exists yet to inherit conventions from. Use imperative, scoped subjects such as
`api: raise default max_tokens` or `compose: retarget model server`. PRs should state what changed
and why, link issues, and include the exact `curl` invocation plus response for any change to
`/ask` or the prompt.
