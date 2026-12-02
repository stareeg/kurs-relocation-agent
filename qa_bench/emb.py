"""Эмбеддинги и реранк для скриптов бенча — тот же клиент OpenRouter, что в продукте.

На ноутбуке нужен ключ OpenRouter: `OPENROUTER_API_KEY` из `Kurs/secrets/openrouter-token.md`
в окружении запуска (в файлы и результаты ключ не пишем). Серверный режим GLM на эти вызовы
не влияет — у них свой адрес и ключ из `OPENROUTER_BASE_URL`.
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.platform.llm.embeddings import embed_texts, rerank_scores  # noqa: E402


def load_openrouter_key(secret: Path | None = None) -> str:
    """Ключ из окружения или из `Kurs/secrets/openrouter-token.md` (для запуска руками)."""
    key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if key:
        return key
    path = secret or ROOT.parent / "secrets" / "openrouter-token.md"
    if path.is_file():
        return path.read_text(encoding="utf-8").strip()
    raise SystemExit("OPENROUTER_API_KEY не задан и secrets/openrouter-token.md не найден")


async def embed(texts: list[str]) -> list[list[float]]:
    return await embed_texts(texts)


async def rerank(query: str, documents: list[str]) -> list[float]:
    return await rerank_scores(query, documents)


if __name__ == "__main__":
    async def _smoke() -> None:
        vectors = await embed_texts(["разрешение на работу иностранца", "погода в Алматы"])
        print("dim:", len(vectors[0]), "| cosine:", end=" ")
        from core.platform.llm.embeddings import cosine

        print(round(cosine(vectors[0], vectors[1]), 3))
        scores = await rerank_scores(
            "разрешение на работу иностранца",
            ["Иностранец получает разрешение на работу", "Погода в Алматы"],
        )
        print("rerank:", [round(s, 3) for s in scores])

    asyncio.run(_smoke())
