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
        echo "Kesz. Kerdes (vegyes 4096 token, gondolkodas kikapcsolva):"
        echo "  curl -s localhost:$CAG_PORT/ask -H 'content-type: application/json' -d '{\"question\":\"...\"}'"
        echo "Megel: ./stop.sh   Naperok: ./logs.sh"
        exit 0
    fi
    sleep 2
done

echo "HIBA: a gateway 120 mp alatt nem lett elerheto a $CAG_PORT porton." >&2
echo "     A naplok: docker compose ps -a  es  ./logs.sh" >&2
exit 1
