# Окружение для ручных прогонов бенча с ноутбука: GLM через туннель на стенд (порт 18080),
# эмбеддинги/реранк — OpenRouter личным ключом. Использование: `source qa_bench/qa_env.sh`.
# В репозиторий и в результаты ключи не попадают: читаются из локальной папки secrets при запуске.
# Туннель: ssh -i secrets/deploy_actions_ed25519 -o IdentitiesOnly=yes -N -L 18080:127.0.0.1:18080 deploy@176.53.245.185
SECRETS_DIR="${SECRETS_DIR:-$HOME/Documents/Kurs/secrets}"
export SERVER_LLM_BASE_URL="http://127.0.0.1:18080/v1"
export SERVER_LLM_API_KEY="$(tr -d '[:space:]' < "$SECRETS_DIR/inference_model_key.md")"
export MODEL_SERVER_ADVANCED="glm-5.3-flash"
export MODEL_SERVER_BASIC="glm-5.3-flash"
export MODEL_SERVER_RESERVE="glm-5.3-flash"
export OPENROUTER_API_KEY="$(tr -d '[:space:]' < "$SECRETS_DIR/openrouter-token.md")"
