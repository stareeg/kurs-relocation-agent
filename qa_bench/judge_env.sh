# Окружение для судьи и бейзлайна B1: только OpenRouter (личный ключ), без серверного режима GLM.
# Использование: `source qa_bench/judge_env.sh && uv run python qa_bench/bench.py judge ...`
SECRETS_DIR="${SECRETS_DIR:-$HOME/Documents/Kurs/secrets}"
unset SERVER_LLM_BASE_URL SERVER_LLM_API_KEY MODEL_SERVER_ADVANCED MODEL_SERVER_BASIC MODEL_SERVER_RESERVE
export OPENROUTER_API_KEY="$(tr -d '[:space:]' < "$SECRETS_DIR/openrouter-token.md")"
