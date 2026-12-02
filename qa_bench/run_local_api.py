"""API из исходников на хосте (для проверки раздела «База знаний» до деплоя).

    /bin/bash -c 'source qa_bench/qa_env.sh && uv run python qa_bench/run_local_api.py'

Останавливает контейнер api не нужно — просто займите другой порт, если 8000 занят:
`PORT=8001`. Печатает, какого размера ключ OpenRouter видит процесс (сам ключ не печатает).
"""

from __future__ import annotations

import hashlib
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _sha(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()[:8] + f"/{len(value)}"


def main() -> int:
    from core.config import get_settings, runtime_openrouter_key

    env_key = os.environ.get("OPENROUTER_API_KEY", "")
    settings = get_settings()
    print(f"[run_local_api] env key {_sha(env_key)} | settings key {_sha(settings.openrouter_api_key)}")
    print(f"[run_local_api] runtime key {_sha(runtime_openrouter_key() or '')}")

    import asyncio

    import uvicorn

    from api.main import app as fastapi_app

    async def app(scope, receive, send):  # type: ignore[no-untyped-def]
        if scope["type"] == "lifespan":

            async def wrapped_send(message):  # type: ignore[no-untyped-def]
                if message["type"] == "lifespan.startup.complete":
                    fresh = get_settings()
                    print(
                        f"[run_local_api] after lifespan: settings key {_sha(fresh.openrouter_api_key)} "
                        f"runtime {_sha(runtime_openrouter_key() or '')} same_object={fresh is settings}",
                        flush=True,
                    )
                await send(message)

            await fastapi_app(scope, receive, wrapped_send)
            return
        await fastapi_app(scope, receive, send)

    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=int(os.environ.get("PORT", "8000")), log_level="info")
    )
    asyncio.run(server.serve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
