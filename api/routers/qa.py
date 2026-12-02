"""Раздел «База знаний»: вопрос по правилам стран → ответ версии ассистента с цитатами.

Один POST = один вопрос; версия выбирает поиск (BM25, эмбеддинги, гибрид с реранком,
самопроверка, HyDE) — промпт ответа один. «Сравнить версии» гоняет несколько версий на одном
вопросе параллельно: так видно, где модель без базы выдумывает, а самопроверка отказывается.
Расход токенов считается захватом usage (тот же, что у чата) и уходит в `llm_usage`.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException

from api.errors import to_http
from api.schemas.qa import (
    QaAnswerRequest,
    QaAnswerResponse,
    QaCompareRequest,
    QaUsage,
)
from api.security import AccountContext, require_account_context
from core.domains.relocation.qa import ASSISTANTS, answer_many, assistant_options
from core.kernel.errors import DomainError
from core.platform.llm.embeddings import embed_texts, rerank_scores
from core.platform.llm.usage import begin_usage_capture, end_usage_capture, flush_usage_capture

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/qa", tags=["qa"])


def _check_assistants(names: list[str]) -> None:
    unknown = sorted(set(names) - set(ASSISTANTS))
    if unknown:
        raise HTTPException(status_code=422, detail=f"Неизвестные версии: {', '.join(unknown)}")


async def _run(question: str, assistants: list[str]) -> QaAnswerResponse:
    """Ответы версий + расход; ошибка провайдера эмбеддингов — 503, остальное — как домен."""
    facts, token = begin_usage_capture()
    try:
        answers = await answer_many(
            question, assistants, embedder=embed_texts, reranker=rerank_scores
        )
    except DomainError as exc:
        raise to_http(exc) from exc
    except Exception as exc:  # noqa: BLE001 — сбой OpenRouter (эмбеддинги/реранк) → 503
        logger.warning("qa: поиск по базе недоступен: %s", exc)
        raise HTTPException(
            status_code=503, detail="Поиск по базе знаний временно недоступен"
        ) from exc
    finally:
        end_usage_capture(token)
        flush_usage_capture(facts)
    usage = QaUsage(
        tokens_in=sum(fact.tokens_in for fact in facts),
        tokens_out=sum(fact.tokens_out for fact in facts),
        model_calls=len(facts),
    )
    return QaAnswerResponse(answers=answers, usage=usage)


@router.get("/assistants", response_model=list[dict[str, str]])
async def get_assistants(
    account: AccountContext = Depends(require_account_context),
) -> list[dict[str, str]]:
    """Версии ассистента для селектора: id, название, что делает."""
    return assistant_options()


@router.post("/answer", response_model=QaAnswerResponse)
async def post_answer(
    body: QaAnswerRequest, account: AccountContext = Depends(require_account_context)
) -> QaAnswerResponse:
    """Ответ одной версии: текст, цитаты с адресом, найденные фрагменты, трасса."""
    _check_assistants([body.assistant])
    return await _run(body.question, [body.assistant])


@router.post("/compare", response_model=QaAnswerResponse)
async def post_compare(
    body: QaCompareRequest, account: AccountContext = Depends(require_account_context)
) -> QaAnswerResponse:
    """Ответы нескольких версий на один вопрос."""
    _check_assistants(body.assistants)
    return await _run(body.question, list(dict.fromkeys(body.assistants)))


__all__ = ["router"]
