#!/bin/bash
# API из исходников на хосте (:8000) с GLM через туннель и OpenRouter-ключом из secrets.
# Нужен для проверки раздела «База знаний» до деплоя: docker-образ api собирается дольше.
# Перед запуском останови контейнер api: docker compose -f deploy/compose.yaml stop api
set -euo pipefail
cd "$(dirname "$0")/.."
source qa_bench/qa_env.sh
echo "run_local_api: keylen=${#OPENROUTER_API_KEY} server=${SERVER_LLM_BASE_URL:-none} srvkeylen=${#SERVER_LLM_API_KEY}" >&2
exec uv run uvicorn api.main:app --host 127.0.0.1 --port "${PORT:-8000}"
