"""Эмбеддинги и реранк через OpenRouter: поиск по базе знаний по странам (K-1).

Рядом с чатом базе знаний нужны ещё две операции: вектор текста (фрагмент или запрос) и оценки
модели реранка. Обе живут у OpenRouter (на стенде — через релей, тот же `OPENROUTER_BASE_URL`),
ключ и адрес общие с чатом. Имена моделей — в настройках (`MODEL_EMBEDDING`, `MODEL_RERANKER`).

Это не `LlmFeature`: у операций нет промпта и тира, нет структурного выхода. Расход копеечный
(доли цента за тысячу вопросов), в `llm_usage` не пишем.
"""

from __future__ import annotations

import asyncio
import logging
import math
from collections.abc import Sequence
from typing import Any

import httpx

from core.config import (
    CoreSettings,
    env_openrouter_key,
    get_settings,
    normalize_openrouter_model,
)
from core.platform.llm.openrouter_chat import OpenRouterConnectionError, OpenRouterResponseError

logger = logging.getLogger(__name__)

EMBED_BATCH = 32
"""Строк в одном запросе эмбеддингов: меньше — лишние round trip, больше — риск лимита входа."""
_ATTEMPTS = 3
_TIMEOUT_S = 60.0


def _credentials(settings: CoreSettings) -> tuple[str, str]:
    """Адрес и ключ OpenRouter процесса — пара, а не личный ключ аккаунта.

    Адрес и ключ всегда настраиваются вместе: на стенде это релей со своим токеном из .env,
    дома — openrouter.ai с личным ключом. Личный ключ аккаунта (A-0) и ключ из «Параметров»
    (БД) к этому адресу не подойдут, поэтому берём исходную пару из `.env` — та же, которой
    пользуется reserve-модель чата через серверного провайдера.
    """
    return settings.openrouter_base_url.rstrip("/"), (
        env_openrouter_key() or settings.openrouter_api_key
    )


async def _post(endpoint: str, body: dict[str, Any]) -> dict[str, Any]:
    """POST к OpenRouter с двумя повторами на 429/5xx и обрывы сети."""
    from core.platform.http import get_http_client

    base_url, api_key = _credentials(get_settings())
    if not api_key:
        raise OpenRouterResponseError("OPENROUTER_API_KEY не задан: поиск по базе недоступен")
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    failure: Exception | None = None
    for attempt in range(_ATTEMPTS):
        try:
            resp = await get_http_client().post(
                f"{base_url}/{endpoint}",
                json=body,
                headers=headers,
                timeout=httpx.Timeout(_TIMEOUT_S),
            )
            resp.raise_for_status()
            data = resp.json()
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if status != 429 and status < 500:
                raise OpenRouterResponseError(
                    f"OpenRouter {endpoint}: {status} {exc.response.text[:200]}"
                ) from exc
            failure = exc
        except httpx.HTTPError as exc:
            failure = OpenRouterConnectionError(f"OpenRouter {endpoint} недоступен: {exc}")
        else:
            if not isinstance(data, dict):
                raise OpenRouterResponseError(f"OpenRouter {endpoint}: неожиданный ответ")
            if "error" in data:
                raise OpenRouterResponseError(f"OpenRouter {endpoint}: {data['error']}")
            return data
        if attempt + 1 < _ATTEMPTS:
            await asyncio.sleep(0.5 * (attempt + 1))
    raise failure or OpenRouterConnectionError(f"OpenRouter {endpoint} недоступен")


async def embed_texts(
    texts: Sequence[str],
    *,
    model: str | None = None,
    settings: CoreSettings | None = None,
) -> list[list[float]]:
    """Эмбеддинги текстов в том же порядке; пустой вход — пустой список без запроса."""
    if not texts:
        return []
    cfg = settings or get_settings()
    slug = normalize_openrouter_model(model or cfg.model_embedding)
    if not slug:
        raise OpenRouterResponseError("MODEL_EMBEDDING не задан: эмбеддинги недоступны")
    result: list[list[float]] = []
    for start in range(0, len(texts), EMBED_BATCH):
        batch = list(texts[start : start + EMBED_BATCH])
        data = await _post("embeddings", {"model": slug, "input": batch})
        rows = sorted(
            ((int(item["index"]), item["embedding"]) for item in data.get("data", [])),
            key=lambda row: row[0],
        )
        if len(rows) != len(batch):
            raise OpenRouterResponseError(
                f"эмбеддингов {len(rows)} против {len(batch)} текстов ({slug})"
            )
        for _, embedding in rows:
            result.append([float(value) for value in embedding])
    return result


async def rerank_scores(
    query: str,
    documents: Sequence[str],
    *,
    model: str | None = None,
    settings: CoreSettings | None = None,
) -> list[float]:
    """Оценки релевантности (0–1) по одному на документ; без документов — пустой список."""
    if not documents:
        return []
    cfg = settings or get_settings()
    slug = normalize_openrouter_model(model or cfg.model_reranker)
    if not slug:
        raise OpenRouterResponseError("MODEL_RERANKER не задан: реранк недоступен")
    data = await _post("rerank", {"model": slug, "query": query, "documents": list(documents)})
    scores = [0.0] * len(documents)
    seen = 0
    for item in data.get("results", []):
        index = int(item["index"])
        if 0 <= index < len(documents):
            scores[index] = float(item.get("relevance_score", 0.0))
            seen += 1
    if seen != len(documents):
        logger.warning("реранк %s: оценок %d против %d документов", slug, seen, len(documents))
    return scores


def cosine(left: Sequence[float], right: Sequence[float]) -> float:
    """Похожесть двух векторов (диагностика и тесты)."""
    dot = math.fsum(a * b for a, b in zip(left, right, strict=True))
    norm = math.sqrt(math.fsum(a * a for a in left) * math.fsum(b * b for b in right))
    return dot / norm if norm else 0.0


__all__ = ["EMBED_BATCH", "cosine", "embed_texts", "rerank_scores"]
