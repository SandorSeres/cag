#!/usr/bin/env bash
# Logs. Without arguments: ./logs.sh            both services, following
#                 ./logs.sh cag-api            gateway only
#                 ./logs.sh pdf-prep -n 50     PDF prep only, 50 lines
#                 ./logs.sh --no-follow        list without following
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

FOLLOW=(-f)
if [[ "${1:-}" == "--no-follow" ]]; then
    FOLLOW=()
    shift
fi

docker compose logs --no-color "${FOLLOW[@]}" "$@"
