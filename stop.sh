#!/usr/bin/env bash
# Stop CAG. Keep the volumes: knowledge-all ownership depends on setup
# (see AGENTS.md "Running as a Non-Root User"), so do not delete them.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

docker compose down

echo "Meghagyva: a knowledge-all volume es a generalt konyvtarak."
echo "Teljes tisztas ( uj volume a helyes jogokkal): docker compose down -v"
