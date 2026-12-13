#!/usr/bin/env bash
# Launch an isolated local API, run the course suite, and keep only the report.
set -euo pipefail
cd "$(dirname "$0")/../.."

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  exec uv run --frozen python -m tools.eval.run --help
fi

: "${SERVER_LLM_BASE_URL:?Укажите адрес модели агента}"
: "${SERVER_LLM_API_KEY:?Укажите ключ модели агента}"
: "${EVAL_JUDGE_KEY:?Укажите ключ судьи OpenRouter}"

scratch=$(mktemp -d "${TMPDIR:-/tmp}/kurs-eval.XXXXXX")
out="logs/eval/${scratch##*/}"
container=''
api_pid=''
cleanup() {
  if [[ -n "$api_pid" ]]; then
    kill "$api_pid" 2>/dev/null || true
    wait "$api_pid" 2>/dev/null || true
  fi
  if [[ -n "$container" ]]; then
    docker stop "$container" >/dev/null 2>&1 || true
  fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

export POSTGRES_HOST=127.0.0.1 POSTGRES_USER=eval_local POSTGRES_DB=kurs_eval POSTGRES_SSLMODE=disable
export POSTGRES_PASSWORD WEB_COOKIE_SECURE=false LANGSMITH_TRACING=false
POSTGRES_PASSWORD=$(uv run --frozen python -c 'from secrets import token_urlsafe; print(token_urlsafe(24))')
container=$(docker run --rm -d -p 127.0.0.1::5432 -e POSTGRES_USER -e POSTGRES_DB -e POSTGRES_PASSWORD postgres:18)
port_mapping=$(docker port "$container" 5432/tcp)
export POSTGRES_PORT="${port_mapping##*:}"
for _ in {1..30}; do
  if docker exec "$container" pg_isready -h 127.0.0.1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" >/dev/null; then
    break
  fi
  sleep 1
done
uv run --frozen python -m core.platform.db.migrate >"$scratch/migrations.log" 2>&1 || {
  tail -20 "$scratch/migrations.log" >&2
  exit 2
}
port=$(uv run --frozen python - <<'PY'
import socket
with socket.socket() as sock:
    sock.bind(('127.0.0.1', 0))
    print(sock.getsockname()[1])
PY
)
uv run --frozen --no-sync uvicorn api.main:app --host 127.0.0.1 --port "$port" --no-access-log >"$scratch/api.log" 2>&1 &
api_pid=$!
for _ in {1..30}; do
  if curl --silent --fail --max-time 1 "http://127.0.0.1:$port/health" >/dev/null; then
    break
  fi
  sleep 1
done
if ! curl --silent --fail --max-time 1 "http://127.0.0.1:$port/health" >/dev/null; then
  tail -20 "$scratch/api.log" >&2
  exit 2
fi
printf 'Журнал локального API: %s\n' "$scratch/api.log"
EVAL_BASE="http://127.0.0.1:$port" uv run --frozen python -m tools.eval.run --out "$out" "$@"
