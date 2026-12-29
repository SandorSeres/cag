#!/usr/bin/env bash
# Start CAG: check the running LLM, convert PDFs, then start the gateway.
# If shared-local is unavailable, CAG does not start.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

LLM_URL=${LLM_URL:-http://localhost:8013}
CAG_PORT=${CAG_PORT:-8091}

export CAG_SHARED_SESSIONS=${CAG_SHARED_SESSIONS:-2}
if (( $# )); then
    if [[ $1 != --shared || $# -gt 2 || ! ${2-1} =~ ^[1-4]$ ]]; then
        echo "Használat: ./start.sh [--shared [1-4]]" >&2
        exit 2
    fi
    export CAG_SHARED_SESSIONS=${2-1}
    export CAG_CONCURRENCY=$CAG_SHARED_SESSIONS
    echo "=> Megosztott Basalt: $CAG_SHARED_SESSIONS előmelegített CAG-munkamenet"
fi

echo "=> LLM ellenorzese: $LLM_URL"
if ! curl -fsS -m 10 "$LLM_URL/v1/models" 2>/dev/null | grep -q shared-local; then
    echo "HIBA: a shared-local nem talalhato a $LLM_URL cimen." >&2
    echo "     Inditsd el a modell szervert (basalt-qwen38-spark-basalt-1), vagy" >&2
    echo "     add meg mas cimmel: LLM_URL=http://masik:8013 $0" >&2
    exit 1
fi
echo "   rendben"

echo "=> epites es inditas (pdf-prep -> knowledge-prep -> cag-api)"
# Build output would hide the short status, so show more only on errors.
docker compose up -d --build --force-recreate --quiet-pull > /dev/null
docker compose ps --format '   {{.Service}}\t{{.Status}}'

echo "=> varakozas a gateway-re: http://localhost:$CAG_PORT"
attempts=${CAG_STARTUP_ATTEMPTS:-600}
if (( CAG_SHARED_SESSIONS )); then
    attempts=$((attempts + 150 * CAG_SHARED_SESSIONS))
fi
for _ in $(seq 1 "$attempts"); do
    if curl -fsS -m 3 "http://localhost:$CAG_PORT/knowledge" >/dev/null 2>&1; then
        echo "   felkelt"
        curl -s "http://localhost:$CAG_PORT/knowledge" | python3 -m json.tool
        echo
        # Size -> response time and hard limit. On shared-local, prefix processing
        # is ~1800 tok/s (AGENTS.md), so corpus size is a time issue, not a window issue.
        curl -s "http://localhost:$CAG_PORT/knowledge" > /tmp/cag-knowledge.json
        python3 - /tmp/cag-knowledge.json <<'PY'
import json, sys
# Pass JSON as an argument: reading from a pipe would make the heredoc consume
# Python stdin, and the estimate would never run.
k = json.load(open(sys.argv[1]))
print(f"Valart valaszido: ~{k['estimated_prompt_seconds']} mp (hidegen, a prefix cache "
      f"melegenten 2-3 mp).")
if k.get("context_limit"):
    print(f"Korlat: {k['context_limit']} token (ablak {k['model_context']} "
          f"minus {k['answer_reserve']} valaszpoti).")
    print(f"Puha korlat: {k['max_tokens']} token; figyelmeztetes: {k['warning_threshold']} token; "
          f"indítási tiltás: {k['startup_refusal_threshold']} token.")
if k.get("context_overflow"):
    print(f"FIGYELEM: a corpus {k['context_overflow']} tokkenel nagyobb a hard korlatnal. "
          f"A kerdes 400-as valaszt ad! Szedd szet a knowledge/ konyvtarat, "
          f"vagy csokkentsd a CAG_MAX_TOKENS erteket.")
elif k.get("warning"):
    print(f"FIGYELEM: a corpus elerte a puha korlat 85%-os küszöbét "
          f"({k['warning_threshold']} token). Csökkentsd a knowledge/ konyvtarat.")
elif k["too_large"]:
    print(f"FIGYELEM: a corpus {k['overflow_tokens']} tokkenel nagyobb a puha korlatnal "
          f"({k['max_tokens']}). A valasz minosege es a valaszido romlik: "
          f"csökkentsd a knowledge/ konyvtarat.")
PY
        echo
        echo "Kesz. Kerdes (CAG_MAX_TOKENS=${CAG_MAX_TOKENS:-8192}, CAG_REASONING_EFFORT=${CAG_REASONING_EFFORT:-low}, CAG_CONCURRENCY=${CAG_CONCURRENCY:-2}):"
        echo "  curl -s localhost:$CAG_PORT/ask -H 'content-type: application/json' -d '{\"question\":\"...\"}'"
        echo "Leállítás: ./stop.sh   Naplók: ./logs.sh"
        exit 0
    fi
    sleep 2
done

echo "HIBA: a gateway a várakozási időn belül nem lett elerheto a $CAG_PORT porton." >&2
echo "     A naplok: docker compose ps -a  es  ./logs.sh" >&2
exit 1

