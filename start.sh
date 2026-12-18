#!/usr/bin/env bash
# CAG inditasa: a HAX futo LLM-t ellenorzi, konvertalja a PDF-eket, majd elinditja
# a gatewayt. Ha a shared-local nem elerheto, ki sem indul a CAG.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

LLM_URL=${LLM_URL:-http://localhost:8013}
CAG_PORT=${CAG_PORT:-8091}

echo "=> LLM ellenorzese: $LLM_URL"
if ! curl -fsS -m 10 "$LLM_URL/v1/models" 2>/dev/null | grep -q shared-local; then
    echo "HIBA: a shared-local nem talalhato a $LLM_URL cimen." >&2
    echo "     Inditsd el a modell szervert (basalt-qwen38-spark-basalt-1), vagy" >&2
    echo "     add meg mas cimmel: LLM_URL=http://masik:8013 $0" >&2
    exit 1
fi
echo "   rendben"

echo "=> epites es inditas (pdf-prep -> cag-api)"
# A build kimenete maszkolna a rovid statuszt, ezert csak hibanal lattatszunk tobbet.
docker compose up -d --build --quiet-pull > /dev/null
docker compose ps --format '   {{.Service}}\t{{.Status}}'

echo "=> varakozas a gateway-re: http://localhost:$CAG_PORT"
for _ in $(seq 1 60); do
    if curl -fsS -m 3 "http://localhost:$CAG_PORT/knowledge" >/dev/null 2>&1; then
        echo "   felkelt"
        curl -s "http://localhost:$CAG_PORT/knowledge" | python3 -m json.tool
        echo
        # Meret -> valaszido es hard korlat. A shared-localon a prefix feldolgozas
        # ~1800 tok/s (AGENTS.md), igy a corpus merete nem ablakkerdes, ido kerdes.
        curl -s "http://localhost:$CAG_PORT/knowledge" > /tmp/cag-knowledge.json
        python3 - /tmp/cag-knowledge.json <<'PY'
import json, sys
# A JSON-t argumentumkent kapjuk: ha a pipe-bol olvasnanank, a heredoc elnyele a
# python stdinjet, es a becsles sose futna le.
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
        echo "Kesz. Kerdes (CAG_MAX_TOKENS=${CAG_MAX_TOKENS:-4096}, CAG_REASONING_EFFORT=${CAG_REASONING_EFFORT:-<szerver default>}, CAG_CONCURRENCY=${CAG_CONCURRENCY:-2}):"
        echo "  curl -s localhost:$CAG_PORT/ask -H 'content-type: application/json' -d '{\"question\":\"...\"}'"
        echo "Megel: ./stop.sh   Naperok: ./logs.sh"
        exit 0
    fi
    sleep 2
done

echo "HIBA: a gateway 120 mp alatt nem lett elerheto a $CAG_PORT porton." >&2
echo "     A naplok: docker compose ps -a  es  ./logs.sh" >&2
exit 1
