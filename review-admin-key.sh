#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

docker compose exec -T cag-api cat /review/admin.key
