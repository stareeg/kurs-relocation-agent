"""Контракты раздела «База знаний»: вопрос по правилам стран и ответы версий ассистента.

Ответ (`Answer`, цитаты, трасса) — доменная модель `core.domains.relocation.qa`, здесь только
обёртка запроса и расход токенов.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from core.domains.relocation.qa import DEFAULT_ASSISTANT, Answer


class QaAnswerRequest(BaseModel):
    """Один вопрос одной версии ассистента."""

    question: str = Field(min_length=2, max_length=1000, description="Вопрос по правилам страны")
    assistant: str = Field(default=DEFAULT_ASSISTANT, description="id версии: b0, b1, a1…a5")


class QaCompareRequest(BaseModel):
    """Один вопрос нескольким версиям сразу («Сравнить версии»)."""

    question: str = Field(min_length=2, max_length=1000)
    assistants: list[str] = Field(min_length=1, max_length=8)


class QaUsage(BaseModel):
    """Расход запроса: сумма по всем вызовам модели (без эмбеддингов и реранка)."""

    tokens_in: int = 0
    tokens_out: int = 0
    model_calls: int = 0


class QaAnswerResponse(BaseModel):
    answers: list[Answer]
    usage: QaUsage


__all__ = [
    "QaAnswerRequest",
    "QaAnswerResponse",
    "QaCompareRequest",
    "QaUsage",
]
