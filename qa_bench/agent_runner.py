"""A6 — агентная версия в бенчмарке: полный граф агента на вопросах датасетов.

Пайплайн A1–A5 — один вызов `qa.answer()`; A6 гоняет граф plan/step/judge с инструментом
`search_country_facts` и субагентами (Agentic RAG). Отдельный модуль: граф тянет
langgraph/deepagents, остальному бенчу это не нужно.

Формат записи — тот же, что у A1–A5 (`answers/a6__ds{1,3}__{split}.jsonl`): фазы `judge` и
`report` в bench.py подхватывают файлы по маске. Цитаты агента сверяются с материалами
запуска (`evidence_texts`) дословной подстрокой — как у RAG-версий с их фрагментами;
адрес (закон, страница) подставляется по базе знаний.
"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from typing import Any

from core.app.agent.budget import RunBudget, put_budget
from core.app.agent.graph import build_agent_graph, default_deps
from core.app.agent.judge import evidence_texts, extract_quotes, final_answer_text
from core.domains.relocation import qa
from core.domains.relocation.qa import Citation, TraceStep

AGENT_ID = "a6"


def _norm(text: str) -> str:
    return " ".join(text.split()).casefold()


class _FragmentAddress:
    """Адрес цитаты по базе знаний: фрагмент, где цитата — дословная подстрока."""

    def __init__(self, fragments: list[Any]) -> None:
        self._texts = [(_norm(fragment.text), fragment) for fragment in fragments]

    def find(self, quote: str) -> dict[str, Any] | None:
        needle = _norm(quote)
        for text, fragment in self._texts:
            if needle in text:
                return {
                    "doc": fragment.doc,
                    "page_start": fragment.page_start,
                    "page_end": fragment.page_end,
                    "title": fragment.title,
                }
        return None


def make_agent_worker(
    kb_fragments: list[Any],
) -> Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]:
    """Фабрика воркера A6: граф один на прогон, бюджет — на вопрос."""
    deps = default_deps()
    graph = build_agent_graph(deps)
    address = _FragmentAddress(kb_fragments)

    async def worker(row: dict[str, Any]) -> dict[str, Any]:
        started = time.monotonic()
        failure: str | None = None
        state: dict[str, Any] | None = None
        budget = RunBudget(deps.limits)
        try:
            state = await graph.ainvoke(
                {"goal": row["question"]},
                config=put_budget({"configurable": {}}, budget),
            )
        except Exception as exc:  # noqa: BLE001 — падение фиксируем, не роняем прогон
            failure = f"{type(exc).__name__}: {str(exc)[:160]}"
        # Текст итога — тот, что видит человек в продукте (узел `finalize`).
        text = (
            (state.get("answer") or final_answer_text(state)) if state is not None else ""
        )
        evidence = evidence_texts(state) if state is not None else []
        citations: list[Citation] = []
        if text:
            normalized = [_norm(item) for item in evidence]
            for quote in dict.fromkeys(extract_quotes(text)):
                # «В документах»: цитата дословно есть в базе знаний (инструмент читает
                # её фрагменты) или в материалах запуска (вакансии и пр.).
                where = address.find(quote)
                found = where is not None or any(_norm(quote) in body for body in normalized)
                citations.append(
                    Citation(
                        doc=(where or {}).get("doc", ""),
                        page_start=(where or {}).get("page_start", 0),
                        page_end=(where or {}).get("page_end", 0),
                        title=(where or {}).get("title", ""),
                        quote=quote,
                        found=found,
                    )
                )
        answer = (
            qa.Answer(
                assistant=AGENT_ID,
                question=row["question"],
                text=text,
                citations=citations,
                # Материалы запуска как «retrieved»: по ним судья-бенч меряет опорочность.
                retrieved=[
                    {"id": f"ev-{index}", "text": item}
                    for index, item in enumerate(evidence[:20])
                ],
                trace=[
                    TraceStep(
                        step="answer",
                        detail=(
                            f"шагов: {state.get('steps_taken')}, перестроек: "
                            f"{state.get('replans_used')}"
                        ),
                    )
                ],
                refused=qa.is_refusal(text),
                latency_ms=int((time.monotonic() - started) * 1000),
            )
            if state is not None and not failure
            else None
        )
        return {
            "row_id": row["id"],
            "question": row["question"],
            "gold": row.get("answer"),
            "chunk_id": row.get("chunk_id"),
            "options": row.get("options"),
            "correct_index": row.get("correct_index"),
            "country": row.get("country"),
            "tokens_in": budget.tokens_in,
            "tokens_out": budget.tokens_out,
            "model_calls": budget.calls,
            "wall_ms": int((time.monotonic() - started) * 1000),
            "answer": answer.model_dump() if answer else None,
            "failure": failure,
        }

    return worker


__all__ = ["AGENT_ID", "make_agent_worker"]
