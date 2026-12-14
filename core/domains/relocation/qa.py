"""QA-ассистенты по базе знаний: версии RAG для раздела «База знаний» и бенчмарка.

Один вопрос → один `Answer`: текст, цитаты с адресом (закон, страница), найденные фрагменты
и трасса шагов для панели «Как искал». Версии отличаются только поиском, промпт ответа один
(`prompts/relocation/answer.md`) — так в сводной таблице сравниваются подходы, а не формулировки.

| Id  | Что делает                                                        |
|-----|-------------------------------------------------------------------|
| b0  | LLM без базы (GLM): вопрос → ответ                                |
| b1  | LLM без базы на второй модели (тир reserve)                       |
| a1  | BM25 → ответ                                                      |
| a2  | Эмбеддинги → ответ (Naive RAG)                                    |
| a3  | BM25 + эмбеддинги (RRF) → реранк → ответ (Advanced RAG)           |
| a4  | a3 + оценщик релевантности, переписывание запроса и проверка цитат |
| a5  | HyDE: гипотетический ответ → a3                                   |

Агентная версия (граф plan/step/judge с инструментом `search_country_facts`) живёт в
`core/app/agent/` — ей этот модуль только поставляет поиск.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel

from core.domains.relocation.chunks import source_index
from core.domains.relocation.llm import (
    KB_ANSWER,
    KB_EVALUATE,
    KB_HYPOTHESIS,
    KB_NO_RAG,
    KB_REWRITE,
)
from core.domains.relocation.search import DEFAULT_CANDIDATES, Hit, KnowledgeBase, aget_kb
from core.domains.relocation.vectors import Embedder, Reranker
from core.kernel import ports

logger = logging.getLogger(__name__)

QUOTE_RE = re.compile(r'''«[^«»\n]{8,300}»|“[^“”\n]{8,300}”|"[^"\n]{8,300}"''')
"""Парные кавычки вокруг цитаты, в том числе английские в ответе по англоязычному источнику."""
REFUSAL_PREFIX = "я не знаю"
"""Промпт требует начинать отказ с «Я не знаю» — по этой фразе отказ распознаёт код."""
TOP_K = 5
"""Фрагментов в промпте ответа: 5 статей закона отвечают на вопрос, не перегружая контекст."""
EVALUATE_DOCS = 3
"""Сколько лучших фрагментов читает оценщик релевантности."""
MIN_RELEVANCE = 0.15
"""Порог реранкера для самопроверки: лучший кандидат ниже — считаем, что в базе ответа нет
(на ручных вопросах у релевантных статей 0.6–0.8, у «неотвечаемых» — 0.02–0.1). Подбирается
на dev по abstain против false_refusal."""

_HYPOTHESIS_SYSTEM = (
    "Напиши короткий абзац (3–5 предложений) с гипотетическим ответом на вопрос человека "
    "о правилах страны для удалённой работы — так, как мог бы звучать текст закона или "
    "официального разъяснения. Это не совет, а поисковый запрос: используй термины, которые "
    "встречаются в законах (название налога, визы, процедуры). Пиши на языке закона этой "
    "страны: русский для Казахстана, Армении и Узбекистана, английский для ОАЭ и "
    "Грузии. Ничего кроме абзаца."
)
_REWRITE_SYSTEM = (
    "Переформулируй вопрос человека в поисковый запрос для поиска по текстам законов: убери "
    "обращения и лишние слова, оставь ключевые термины (страна, тема, объект), добавь "
    "2–4 синонима, которые встречаются в законах. Верни только запрос, одной строкой."
)
_SELF_CHECK_NOTE = (
    "В прошлом ответе были цитаты, которых нет в документах дословно. Ответь заново: "
    "каждая цитата в «ёлочках» должна быть точной подстрокой документа, без пересказа."
)


class Citation(BaseModel):
    """Цитата из ответа и её адрес; `found` — цитата дословно есть в выданных фрагментах."""

    doc: str
    page_start: int
    page_end: int
    title: str
    quote: str
    found: bool
    source_url: str | None = None
    source_fetched_at: str | None = None


class TraceStep(BaseModel):
    """Шаг пайплайна для панели «Как искал»."""

    step: str
    detail: str


class Answer(BaseModel):
    """Ответ ассистента: текст, опора, трасса."""

    assistant: str
    question: str
    text: str
    citations: list[Citation]
    retrieved: list[dict[str, Any]]
    trace: list[TraceStep]
    refused: bool
    latency_ms: int


class RetrievalVerdict(BaseModel):
    """Оценка моделью: отвечают ли фрагменты на вопрос (все поля required — правило GLM)."""

    verdict: Literal["relevant", "partial", "irrelevant"]
    reason: str


@dataclass(frozen=True, slots=True)
class AssistantSpec:
    """Что делает версия и как ищет; `tier_override` — бейзлайн на второй модели."""

    id: str
    name: str
    description: str
    mode: str = "none"
    rerank: bool = False
    tier_override: str | None = None
    min_relevance: float = 0.0


ASSISTANTS: dict[str, AssistantSpec] = {
    spec.id: spec
    for spec in (
        AssistantSpec("b0", "LLM без базы", "Вопрос → ответ, без документов"),
        AssistantSpec(
            "b1",
            "LLM без базы (вторая модель)",
            "Вопрос → ответ на модели другого семейства",
            tier_override="reserve",
        ),
        AssistantSpec("a1", "BM25", "Поиск по словам → ответ", mode="bm25"),
        AssistantSpec("a2", "Эмбеддинги", "Naive RAG: поиск по смыслу → ответ", mode="dense"),
        AssistantSpec(
            "a3",
            "Гибрид + реранк",
            "BM25 и эмбеддинги, слияние, реранкер → ответ",
            mode="hybrid",
            rerank=True,
        ),
        AssistantSpec(
            "a4",
            "Самопроверка",
            "Гибрид + реранк, оценщик релевантности, проверка цитат",
            mode="hybrid",
            rerank=True,
            min_relevance=MIN_RELEVANCE,
        ),
        AssistantSpec(
            "a5", "HyDE", "Гипотетический ответ → гибрид + реранк", mode="hybrid", rerank=True
        ),
    )
}
DEFAULT_ASSISTANT = "a3"


def assistant_options() -> list[dict[str, str]]:
    """Список версий для селектора интерфейса."""
    return [
        {"id": spec.id, "name": spec.name, "description": spec.description}
        for spec in ASSISTANTS.values()
    ]


def _norm(text: str) -> str:
    return " ".join(text.split()).casefold()


def is_refusal(text: str) -> bool:
    return _norm(text).startswith(REFUSAL_PREFIX)


def _citations(text: str, hits: list[Hit]) -> list[Citation]:
    """Адреса цитат: цитата относится к тому фрагменту, где она нашлась подстрокой."""
    normalized = [(hit, _norm(hit.fragment.text)) for hit in hits]
    citations: list[Citation] = []
    for quote in dict.fromkeys(match[1:-1] for match in QUOTE_RE.findall(text or "")):
        needle = _norm(quote)
        owner = next((hit for hit, body in normalized if needle in body), None)
        if owner is None:
            citations.append(
                Citation(doc="", page_start=0, page_end=0, title="", quote=quote, found=False)
            )
            continue
        fragment = owner.fragment
        source = source_index().get((fragment.country, fragment.doc), {})
        citations.append(
            Citation(
                doc=fragment.doc,
                page_start=fragment.page_start,
                page_end=fragment.page_end,
                title=fragment.title,
                quote=quote,
                found=True,
                source_url=source.get("url"),
                source_fetched_at=source.get("fetched_at"),
            )
        )
    return citations


def _docs_block(hits: list[Hit]) -> str:
    return "\n\n".join(
        f"[{number}] {hit.fragment.doc}, стр. {hit.fragment.page_start}–{hit.fragment.page_end}"
        f"{f', {hit.fragment.title}' if hit.fragment.title else ''}\n{hit.fragment.text}"
        for number, hit in enumerate(hits, start=1)
    )


def _question_block(question: str, hits: list[Hit], note: str = "") -> str:
    parts = [f"Документы:\n{_docs_block(hits)}", f"Вопрос: {question}"]
    if note:
        parts.insert(0, note)
    return "\n\n".join(parts)


def _trace_search(hits: list[Hit], spec: AssistantSpec, query: str) -> TraceStep:
    head = ", ".join(f"{hit.fragment.id}={hit.score:.3f}" for hit in hits[:TOP_K])
    return TraceStep(
        step="search",
        detail=f"Запрос: «{query[:120]}». Режим: {spec.mode}{' + реранк' if spec.rerank else ''}. "
        f"Лучшие: {head or 'ничего'}",
    )


async def _generate(
    llm: ports.LlmPort,
    question: str,
    hits: list[Hit],
    trace: list[TraceStep],
    *,
    note: str = "",
    tier_override: str | None = None,
    model_override: str | None = None,
) -> str:
    """Ответ по документам; цитаты вне документов → один перезапуск с замечанием."""
    call: dict[str, Any] = {"tier_override": tier_override, "model_override": model_override}
    text = await llm.complete(KB_ANSWER.name, user=_question_block(question, hits, note), **call)
    missing = [citation.quote for citation in _citations(text, hits) if not citation.found]
    if missing and not is_refusal(text):
        trace.append(
            TraceStep(
                step="self_check", detail=f"Цитаты вне документов: {len(missing)} → перезапуск"
            )
        )
        retry = await llm.complete(
            KB_ANSWER.name, user=_question_block(question, hits, _SELF_CHECK_NOTE), **call
        )
        if not [c for c in _citations(retry, hits) if not c.found]:
            text = retry
    return text


async def _judge_hits(
    llm: ports.LlmPort,
    question: str,
    hits: list[Hit],
    trace: list[TraceStep],
    model_override: str | None,
    min_relevance: float,
) -> RetrievalVerdict:
    """Сначала дешёвый порог реранкера, потом модель: зачем читать закон, если поиск не уверен."""
    best = hits[0].score if hits and hits[0].source == "rerank" else None
    if best is not None and best < min_relevance:
        trace.append(
            TraceStep(
                step="evaluate",
                detail=(
                    f"irrelevant: лучший фрагмент по реранкеру {best:.2f} "
                    f"ниже порога {min_relevance:.2f}"
                ),
            )
        )
        return RetrievalVerdict(verdict="irrelevant", reason="поиск не нашёл ничего релевантного")
    return await _evaluate(llm, question, hits, trace, model_override)


async def _evaluate(
    llm: ports.LlmPort,
    question: str,
    hits: list[Hit],
    trace: list[TraceStep],
    model_override: str | None,
) -> RetrievalVerdict:
    docs = hits[:EVALUATE_DOCS]
    if not docs:
        return RetrievalVerdict(verdict="irrelevant", reason="ничего не найдено")
    verdict = await llm.structured(
        KB_EVALUATE.name,
        schema=RetrievalVerdict,
        user=f"Вопрос: {question}\n\nДокументы:\n{_docs_block(docs)}",
        model_override=model_override,
    )
    trace.append(TraceStep(step="evaluate", detail=f"{verdict.verdict}: {verdict.reason}"))
    return verdict


async def _search(
    query: str,
    spec: AssistantSpec,
    trace: list[TraceStep],
    *,
    kb: KnowledgeBase,
    embedder: Embedder | None,
    reranker: Reranker | None,
    rerank_query: str | None = None,
) -> list[Hit]:
    """Поиск версии; `rerank_query` — вопрос человека, когда ищем по гипотезе (HyDE)."""
    hits = await kb.search(
        query,
        mode=spec.mode,
        top_k=TOP_K,
        embedder=embedder,
        reranker=reranker if spec.rerank else None,
        candidates=DEFAULT_CANDIDATES,
        rerank_query=rerank_query,
    )
    trace.append(_trace_search(hits, spec, query))
    return hits


async def answer(
    question: str,
    assistant: str = DEFAULT_ASSISTANT,
    *,
    kb: KnowledgeBase | None = None,
    llm: ports.LlmPort | None = None,
    embedder: Embedder | None = None,
    reranker: Reranker | None = None,
    model_override: str | None = None,
) -> Answer:
    """Ответ одной версии ассистента. `embedder` и `reranker` подставляет слой приложения."""
    spec = ASSISTANTS.get(assistant)
    if spec is None:
        known = ", ".join(ASSISTANTS)
        raise ValueError(f"Неизвестный ассистент «{assistant}». Известные: {known}.")
    question = question.strip()
    if not question:
        raise ValueError("Вопрос пустой.")
    started = time.monotonic()
    llm = llm or ports.llm()
    trace: list[TraceStep] = []
    override: dict[str, Any] = {
        "tier_override": spec.tier_override,
        "model_override": model_override,
    }

    if spec.mode == "none":
        text = await llm.complete(KB_NO_RAG.name, user=question, **override)
        trace.append(
            TraceStep(step="answer", detail="Без документов: модель отвечает по инструкции")
        )
        return _finish(spec, question, text, [], trace, started)

    base = kb or await aget_kb()
    query = question
    if assistant == "a5":
        hypothesis = await llm.complete(
            KB_HYPOTHESIS.name,
            system=_HYPOTHESIS_SYSTEM,
            user=question,
            model_override=model_override,
        )
        trace.append(TraceStep(step="hyde", detail=f"Гипотетический ответ: {hypothesis[:160]}"))
        query = hypothesis.strip()
    hits = await _search(
        query,
        spec,
        trace,
        kb=base,
        embedder=embedder,
        reranker=reranker,
        rerank_query=question if assistant == "a5" else None,
    )

    if assistant == "a4":
        verdict = await _judge_hits(llm, question, hits, trace, model_override, spec.min_relevance)
        if verdict.verdict == "irrelevant":
            rewritten = await llm.complete(
                KB_REWRITE.name,
                system=_REWRITE_SYSTEM,
                user=question,
                model_override=model_override,
            )
            trace.append(
                TraceStep(step="rewrite", detail=f"Новый запрос: «{rewritten.strip()[:120]}»")
            )
            retry_hits = await _search(
                rewritten.strip(), spec, trace, kb=base, embedder=embedder, reranker=reranker
            )
            second = await _judge_hits(
                llm, question, retry_hits, trace, model_override, spec.min_relevance
            )
            if second.verdict == "irrelevant":
                trace.append(
                    TraceStep(step="refuse", detail="Повторный поиск не ответил на вопрос — отказ")
                )
                return _finish(
                    spec,
                    question,
                    "Я не знаю: в предоставленных документах нет ответа на этот вопрос.",
                    retry_hits,
                    trace,
                    started,
                )
            hits = retry_hits

    text = await _generate(
        llm, question, hits, trace, tier_override=spec.tier_override, model_override=model_override
    )
    trace.append(TraceStep(step="answer", detail="Ответ по документам с цитатами"))
    return _finish(spec, question, text, hits, trace, started)


def _finish(
    spec: AssistantSpec,
    question: str,
    text: str,
    hits: list[Hit],
    trace: list[TraceStep],
    started: float,
) -> Answer:
    citations = _citations(text, hits)
    found = sum(citation.found for citation in citations)
    trace.append(
        TraceStep(step="citations", detail=f"Цитат: {len(citations)}, из них в документах: {found}")
    )
    return Answer(
        assistant=spec.id,
        question=question,
        text=text.strip(),
        citations=citations,
        retrieved=[hit.as_dict() for hit in hits],
        trace=trace,
        refused=is_refusal(text),
        latency_ms=int((time.monotonic() - started) * 1000),
    )


async def answer_many(
    question: str,
    assistants: list[str],
    **kwargs: Any,
) -> list[Answer]:
    """Несколько версий на один вопрос («Сравнить версии»); сбой одной не ронит остальные."""

    async def guarded(name: str) -> Answer:
        try:
            return await answer(question, name, **kwargs)
        except Exception:  # noqa: BLE001 — сравнение не должно падать из-за одной версии
            logger.warning("qa: версия %s не ответила", name, exc_info=True)
            return Answer(
                assistant=name,
                question=question.strip(),
                text="Не удалось получить ответ этой версии.",
                citations=[],
                retrieved=[],
                trace=[TraceStep(step="error", detail="сбой версии")],
                refused=False,
                latency_ms=0,
            )

    return list(await asyncio.gather(*(guarded(name) for name in assistants)))


__all__ = [
    "ASSISTANTS",
    "Answer",
    "Citation",
    "DEFAULT_ASSISTANT",
    "MIN_RELEVANCE",
    "QUOTE_RE",
    "TOP_K",
    "TraceStep",
    "answer",
    "answer_many",
    "assistant_options",
    "is_refusal",
]
