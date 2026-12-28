#!/usr/bin/env bash
# Isolate the experiment from the interactive gateway, without stopping the LLM.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
mkdir -p benchmark-results
if ! docker compose ps --status running --services | grep -Fxq cag-api; then
    echo "Indítsd el előbb a feature ágat: ./start.sh" >&2
    exit 1
fi
restore() {
    local rc=$?
    trap - EXIT
    echo "=> CAG gateway újraindítása"
    docker compose start cag-api || rc=1
    exit "$rc"
}
trap restore EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
echo "=> A CAG UI átmenetileg leáll; a shared-local modell fut tovább."
docker compose stop cag-api
docker compose run --rm --no-deps -T \
    -e MERGE_SOURCES= -e CAG_SHARED_SESSIONS=0 -e CAG_SESSION_AFFINITY=false \
    -e CAG_KNOWLEDGE_MAP=1 \
    -v "$PWD/benchmark-results:/benchmark-results" \
    cag-api python -u benchmark.py --output-dir /benchmark-results "$@"
