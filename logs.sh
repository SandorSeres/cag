#!/usr/bin/env bash
# Naperok. Kapcsolit nelo: ./logs.sh            mindket szolgaltatas, kovetessel
#                 ./logs.sh cag-api            csak a gateway
#                 ./logs.sh pdf-prep -n 50     csak a PDF elokeszito, 50 sor
#                 ./logs.sh --no-follow        kilistazza, nem koveti
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

FOLLOW=(-f)
if [[ "${1:-}" == "--no-follow" ]]; then
    FOLLOW=()
    shift
fi

docker compose logs --no-color "${FOLLOW[@]}" "$@"
