#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

compose=(docker compose --env-file .env -f deploy/compose.yaml)
"${compose[@]}" up -d --wait postgres
"${compose[@]}" build api frontend
"${compose[@]}" run --rm -T api uv run --no-sync python -m core.platform.db.migrate
"${compose[@]}" up -d --wait api frontend
