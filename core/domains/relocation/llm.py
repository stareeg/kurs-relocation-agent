"""LLM-фичи домена relocation: вопросы по базе знаний стран (K-1, проект NLP)."""

from __future__ import annotations

from core.platform.llm.registry import LlmFeature, register

KB_ANSWER_PROMPT = "prompts/relocation/answer.md"
KB_NO_RAG_PROMPT = "prompts/relocation/no_rag.md"
KB_EVALUATE_PROMPT = "prompts/relocation/evaluate.md"

# Ответ по документам: basic — GLM на стенде (как исполнитель шага агента), temperature 0 —
# в бенче сравниваем версии поиска, а не разброс генерации. Потолок 2048: ответ короткий,
# но thinking-модели тратят токены на рассуждение.
KB_ANSWER = register(
    LlmFeature(
        name="kb_answer",
        tier="basic",
        prompt=KB_ANSWER_PROMPT,
        temperature=0.0,
        max_tokens=2048,
        budget_ms=60_000,
        reasoning_effort="low",
    )
)
# Бейзлайн без базы: та же инструкция «не уверен — не знаю», но без документов.
KB_NO_RAG = register(
    LlmFeature(
        name="kb_no_rag",
        tier="basic",
        prompt=KB_NO_RAG_PROMPT,
        temperature=0.0,
        max_tokens=2048,
        budget_ms=60_000,
        reasoning_effort="low",
    )
)
# HyDE: гипотетический ответ на вопрос, чтобы искать по нему эмбеддингом.
KB_HYPOTHESIS = register(
    LlmFeature(
        name="kb_hypothesis",
        tier="basic",
        prompt_in_code=True,
        temperature=0.0,
        max_tokens=1024,
        budget_ms=45_000,
        reasoning_effort="low",
    )
)
# Оценка найденных фрагментов (CRAG/Self-RAG): модель решает, есть ли в них ответ.
KB_EVALUATE = register(
    LlmFeature(
        name="kb_evaluate",
        tier="basic",
        prompt=KB_EVALUATE_PROMPT,
        temperature=0.0,
        max_tokens=1024,
        budget_ms=45_000,
        reasoning_effort="low",
    )
)
# Переформулировка запроса, когда первая выдача не отвечает на вопрос.
KB_REWRITE = register(
    LlmFeature(
        name="kb_rewrite",
        tier="basic",
        prompt_in_code=True,
        temperature=0.0,
        max_tokens=1024,
        budget_ms=30_000,
        reasoning_effort="low",
    )
)

FEATURES: tuple[LlmFeature, ...] = (KB_ANSWER, KB_NO_RAG, KB_HYPOTHESIS, KB_EVALUATE, KB_REWRITE)

PROMPT_PATHS: dict[str, str] = {
    "kb_answer": KB_ANSWER_PROMPT,
    "kb_no_rag": KB_NO_RAG_PROMPT,
    "kb_evaluate": KB_EVALUATE_PROMPT,
}

__all__ = [
    "FEATURES",
    "KB_ANSWER",
    "KB_ANSWER_PROMPT",
    "KB_EVALUATE",
    "KB_EVALUATE_PROMPT",
    "KB_HYPOTHESIS",
    "KB_NO_RAG",
    "KB_NO_RAG_PROMPT",
    "KB_REWRITE",
    "PROMPT_PATHS",
]
