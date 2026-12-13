"""Состояние запуска агента: цель, план, наблюдения, счётчики (A-1).

Состояние — один TypedDict на весь граф. Значения JSON-совместимы (pydantic-модели
поддерживаются сериализацией чекпойнтов langgraph), потому что состояние должно
переживать чекпойнты в Postgres (A-3).

План — список шагов со статусами, хранится в состоянии, а не в файлах deepagents:
узлы «план» и «перестройка» — явные узлы графа (решение по OQ-5/OQ-6, PLAN 3.1).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Literal, NotRequired, TypedDict

from pydantic import BaseModel, Field

StepStatus = Literal["todo", "done", "dropped"]
"""Статус шага плана. Пишут его узлы графа, не модель: модель отдаёт только данные шага."""

StopReason = Literal[
    "answered",
    "plan_exhausted",
    "step_limit",
    "replan_limit",
    "model_budget",
    "model_error",
    "model_schema",
    "judge_failed",
    "cancelled",
]
"""Почему запуск остановился. `answered` — модель ответила по цели; остальное — честный
частичный результат (риски PLAN 4.1): предел шагов/перестроек/бюджета, сбой модели или
итог, не принятый судьёй (A-5, доработки исчерпаны)."""


class PlanStep(BaseModel):
    """Шаг плана в состоянии. `status` и `result` ведут узлы графа, модель их не шлёт."""

    model_config = {"frozen": True}

    id: str = Field(description="короткий id шага, s1, s2…")
    title: str = Field(description="короткое название шага")
    done_criteria: str = Field(description="признак, по которому шаг считается выполненным")
    status: StepStatus = "todo"
    result: str = ""  # краткое доказательство закрытия шага


class Observation(BaseModel):
    """Наблюдение одного шага: что вызвал исполнитель, что получил, чем закончил.

    Сырые результаты инструментов в состояние не складываются (история шага не тащится
    в следующий — риски PLAN 3.3): только короткие сводки и финальный текст шага.
    `evidence_quotes` (A-5) — дословные цитаты из результатов инструментов, которые
    сводка обрезает: их сверяет код-проверка судьи итога.
    """

    model_config = {"frozen": True}

    step_id: str
    index: int = Field(description="номер шага в запуске, начиная с 1")
    tools: list[str] = Field(default_factory=list, description="какие инструменты вызвал шаг")
    summaries: list[str] = Field(default_factory=list, description="короткие сводки результатов")
    evidence_quotes: list[str] = Field(
        default_factory=list, description="дословные цитаты из результатов инструментов"
    )
    error: str | None = Field(
        default=None,
        description="ошибка инструмента, которую шаг так и не обошёл (успешный повтор её снимает)",
    )
    error_type: str | None = Field(
        default=None,
        description="тип этой ошибки (ToolError.type); None — сбой шага целиком",
    )
    answer: str | None = Field(default=None, description="финальный текст шага от модели")
    action_done: bool = Field(
        default=False, description="действие выполнено после подтверждения (узел confirm)"
    )
    empty_vacancy_base: bool = False


class ChatTurn(TypedDict):
    role: Literal["user", "assistant"]
    content: str


class AgentState(TypedDict):
    """Состояние запуска агента (критерий A-1, PLAN 4.1)."""

    # Цель и понимание цели
    goal: str
    note: str  # как агент понял цель (для экрана)
    history: NotRequired[list[ChatTurn]]
    memory: NotRequired[list[str]]
    vacancy_search_only: NotRequired[bool]
    application_requested: NotRequired[bool]

    # План и его история
    plan: list[PlanStep]
    plan_changes: list[dict[str, Any]]  # «было/стало» после перестроек (для экрана A-4)
    replan_reason: str | None  # причина последнего решения перестройки (для экрана A-4)

    # Позиция в плане
    current_step_id: str | None

    # Решение последней перестройки (маршрутное поле, читает ребро после `replan`)
    replan_action: Literal["continue", "rebuild", "finish"] | None

    # Самопроверка (A-5): вердикты судьи как данные (verdict/reason, level)
    step_verdict: dict[str, Any] | None  # проверка шага (уровень 1, узел `check`)
    judge_verdict: dict[str, Any] | None  # проверка итога (уровень 2, узел `judge`)
    reworks_used: int  # сколько раз судья отправлял итог на доработку

    # Наблюдения и собранное
    observations: list[Observation]
    vacancies: list[dict[str, Any]]  # найденные вакансии (из результатов инструментов)
    routes: list[dict[str, Any]]  # маршруты релокации (K-3; в каркасе пусто)
    pending_action: dict[str, Any] | None  # карточка действия, ждущего подтверждения (A-3)
    # Режим подтверждения действий (OQ-8, U-1): True — «подтверждать автоматически».
    # Фиксируется на старте запуска: после резюма узел `confirm` перевыполняется, и чтение
    # настройки там могло бы обойти уже данное «нет».
    auto_confirm: NotRequired[bool]

    # Счётчики и пределы
    steps_taken: int
    replans_used: int
    model_calls: int
    tokens_in: int
    tokens_out: int
    # Расход запуска целиком (E-9): токены, цена, разбивка по группам (`RunBudget.snapshot`).
    # Плоские счётчики выше читают пределы, этот словарь — экран и итог в `agent_runs.usage`.
    usage: NotRequired[dict[str, Any]]
    failure_streak: int  # подряд идущие шаги с ошибкой

    # Итог
    answer: str | None
    stop_reason: StopReason | None
    error: str | None  # текст последнего сбоя модели, если был


@dataclass(frozen=True, slots=True)
class RunLimits:
    """Пределы запуска (PLAN 3.1: шагов, перестроек, токенов; честный частичный итог).

    Выход за любой предел — не ошибка, а остановка с частичным результатом (A-1).
    """

    max_steps: int = 8  # исполненных шагов за запуск
    max_replans: int = 3  # перестроек плана за запуск
    max_model_calls: int = 40  # вызовов модели на запуск, включая вызовы внутри шага
    max_tokens: int = 200_000  # суммарных токенов вход+выход на запуск
    max_failure_streak: int = 2  # подряд идущих неудачных шагов до передачи перестройке
    max_subagent_calls: int = 2  # вызовов `task` (субагентов) на шаг (OQ-28)
    max_judge_reworks: int = 2  # доработок итога по вердикту судьи до честного финала (A-5)
    step_max_turns: int = 4  # ходов модели внутри одного шага (маленький ReAct, OQ-6)
    plan_min_steps: int = 2
    plan_max_steps: int = 6

    @property
    def step_recursion_limit(self) -> int:
        """Потолок узлов внутреннего графа шага: на каждый ход — модель + инструменты."""
        return self.step_max_turns * 2 + 4


def first_todo_step(plan: list[PlanStep]) -> PlanStep | None:
    """Первый незакрытый шаг плана или `None`, если план кончился."""
    for step in plan:
        if step.status == "todo":
            return step
    return None


def render_plan(plan: list[PlanStep]) -> str:
    """План одним текстом для промпта: id, статус, название, критерий."""
    marks = {"todo": "—", "done": "✓", "dropped": "×"}
    lines = []
    for step in plan:
        criteria = f"; критерий: {step.done_criteria}" if step.done_criteria else ""
        result = f"; итог: {step.result}" if step.result else ""
        lines.append(f"[{marks[step.status]}] {step.id}. {step.title}{criteria}{result}")
    return "\n".join(lines) if lines else "(план пуст)"


def apply_replan(plan: list[PlanStep], updates: list[dict[str, Any]]) -> list[PlanStep]:
    """Актуальный план из ответа перестройки (правка по id, PLAN 3.1).

    Существующий id: обновляются title/done_criteria; статус управляется перестройкой,
    но `done` назад в `todo` не откатывается. Новый id — новый шаг в `todo`. Шаги,
    которых нет в ответе, считаются отброшенными (`dropped`), а не удалёнными — история
    плана для экрана важнее чистоты списка.
    """
    update_by_id = {str(u.get("id", "")): u for u in updates}
    result: list[PlanStep] = []
    for step in plan:
        update = update_by_id.get(step.id)
        if update is None:
            if step.status != "dropped":
                step = step.model_copy(update={"status": "dropped"})
            result.append(step)
            continue
        raw_status = update.get("status", step.status)
        new_status: StepStatus = (
            raw_status if raw_status in ("todo", "done", "dropped") else step.status
        )
        if step.status == "done":
            new_status = "done"  # закрытый шаг не откатывается
        result.append(
            step.model_copy(
                update={
                    "title": str(update.get("title", step.title)),
                    "done_criteria": str(update.get("done_criteria", step.done_criteria)),
                    "status": new_status,
                }
            )
        )
        update_by_id.pop(step.id)
    for new_id, update in update_by_id.items():
        if not new_id or any(s.id == new_id for s in result):
            continue
        result.append(
            PlanStep(
                id=new_id,
                title=str(update.get("title", "")),
                done_criteria=str(update.get("done_criteria", "")),
                status="todo" if update.get("status", "todo") != "dropped" else "dropped",
            )
        )
    return result


def plan_diff(before: list[PlanStep], after: list[PlanStep]) -> dict[str, Any]:
    """Короткая запись «было/стало» для экрана (A-4): добавлен, убран, переименован.

    Смена статуса правкой не считается: после пересборки все шаги снова `todo`, и строки
    «s1: done → todo» только шумели на экране. Снятый шаг (`dropped`) — «убран».
    """
    before_by_id = {s.id: s for s in before}
    changes: list[str] = []
    for step in after:
        old = before_by_id.get(step.id)
        if old is None:
            changes.append(f"+ {step.id}: {step.title}")
        elif step.status == "dropped" and old.status != "dropped":
            changes.append(f"- {step.id}: {step.title}")
        elif old.title != step.title:
            changes.append(f"~ {step.id}: {old.title} → {step.title}")
    for step in before:
        if step.id not in {s.id for s in after}:
            changes.append(f"- {step.id}: {step.title}")
    return {
        "was": [s.model_dump() for s in before],
        "now": [s.model_dump() for s in after],
        "changes": changes,
    }


def plan_has_open_steps(plan: list[PlanStep]) -> bool:
    """Остались ли в плане шаги в `todo`."""
    return any(step.status == "todo" for step in plan)


_STEP_GIST_LIMIT = 200
"""Сколько знаков итога шага идёт в список «что удалось»: полный ответ — у самого шага."""
_STEP_PREFIX_RE = re.compile(
    r"^\s*(?:#+\s*)?(?:шаг\s+\S+\s+(?:не\s+)?выполнен\w*(?:\s+частично)?\s*[:.—-]?\s*)",
    re.IGNORECASE,
)


def step_gist(text: str, limit: int = _STEP_GIST_LIMIT) -> str:
    """Первая мысль итога шага одной строкой: без «Шаг s3 выполнен:», разметки и хвоста.

    До 16.11 в «что удалось» шёл полный ответ каждого шага — итог запуска растягивался на
    экран и повторял сам себя (стенд, запуск 16).
    """
    first = next((line for line in text.strip().splitlines() if line.strip()), "")
    first = _STEP_PREFIX_RE.sub("", first)
    first = re.sub(r"[*_`#>]+", "", first)
    first = " ".join(first.split()).strip(" -—:")
    if len(first) <= limit:
        return first
    cut = first[: limit - 1].rsplit(" ", 1)[0]
    return cut.rstrip(" ,.;:—-") + "…"


def done_steps_summary(plan: list[PlanStep], observations: list[Observation]) -> str:
    """Человеческая сводка «что удалось»: шаг и первая мысль его итога."""
    lines: list[str] = []
    for step in plan:
        if step.status != "done":
            continue
        line = f"- {step.title}"
        obs = next((o for o in reversed(observations) if o.step_id == step.id), None)
        source = obs.answer if obs and obs.answer else step.result
        gist = step_gist(source) if source else ""
        if gist:
            line += f": {gist}"
        lines.append(line)
    return "\n".join(lines) if lines else "(шаги не закрыты)"


STOP_REASONS_TEXT: dict[str, str] = {
    "step_limit": "исчерпан лимит шагов запуска",
    "replan_limit": "исчерпан лимит перестроек плана",
    "model_budget": "исчерпан бюджет вызовов/токенов запуска",
    "model_error": "модель не ответила",
    "model_schema": "модель не смогла отдать ответ в нужном формате",
    "plan_exhausted": "план кончился раньше, чем цель закрылась",
    "judge_failed": "итог не принят судьёй, доработки исчерпаны",
    "cancelled": "запуск остановлен человеком кнопкой «Стоп»",
}
