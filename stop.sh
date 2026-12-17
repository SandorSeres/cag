#!/usr/bin/env bash
# CAG leallitasa. A volume-okat meghagyjuk: a knowledge-all jogtulajdonsaga egy
# feltettol fugg (lasd AGENTS.md "Running as a Non-Root User"), ezert nem toroljuk.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

docker compose down

echo "Meghagyva: a knowledge-all volume es a generalt konyvtarak."
echo "Teljes tisztas ( uj volume a helyes jogokkal): docker compose down -v"
