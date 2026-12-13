"""Самопроверка шага и судья итога (A-5, уровень 2 по рубрике).

Уровень 1 — проверка шага: модель-судья отвечает «отвечает ли результат шагу плана?»
и дополняет код-эвристику узла `check` (ошибка инструмента по-прежнему проваливает
шаг без вызова модели). Уровень 2 — судья итога: отдельный узел `judge` перед финалом
проверяет, покрыта ли цель и у каждого вывода есть опора-цитата.

Разделение труда (критерий 4.1): цитаты проверяются кодом подстрокой (приём
`core/domains/opportunities/work_terms.py`: нормализация пробелов, casefold, минимум
8 знаков), модель-судья оценивает только смысл. Код возвращает итог только за выдумку —
цитату, у которой ни один кусок не опирается на материалы; неточные (найдена часть кусков)
и согласованные (те же слова в другой грамматической форме) судит модель. Провал отправляет
агента на доработку:
в текущий план добавляется один шаг «собрать итог с дословными цитатами» (сделанные шаги
остаются), петля ограничена `RunLimits.max_judge_reworks`, исчерпание — честный финал
`judge_failed`. После выполненного действия доработки нет: повтор мог бы выполнить его
ещё раз — итог идёт как есть, вердикт судьи виден в событиях.

Сбой судьи — не падение запуска: вердикт `unverified` («не проверяется») идёт как
данные в состояние и события, граф продолжает по прежним правилам (уровень 1 —
прежнее поведение чека, уровень 2 — финал без судебного замечания).

Модель судьи — другой семьи, чем агент (OQ-21): тир `reserve` (DeepSeek V4.1 Flash
через OpenRouter), формат ответа `{reason, verdict}` — причина первой, temperature 0.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Literal

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from pydantic import BaseModel, Field

from core.app.agent.budget import budget_from
from core.app.agent.events import AgentEvent, RunObserver
from core.app.agent.prompts import load_prompt, with_history
from core.app.agent.state import AgentState, Observation, PlanStep, RunLimits, done_steps_summary
from core.domains.opportunities.work_terms import normalize_ws, quote_in_text
from core.platform.llm.openrouter_chat import _StructuredOutputRunnable

Verdict = Literal["pass", "fail", "unverified"]
"""Вердикт судьи. `unverified` ставит код, когда модель-судья недоступна."""


class JudgeSpec(BaseModel):
    """Structured-выход судьи. Причина первой (формат COWORK), все поля required."""

    reason: str = Field(description="одно предложение: почему такой вердикт")
    verdict: Literal["pass", "fail"] = Field(
        description="pass — проверка пройдена; fail — не пройдена"
    )


@dataclass(frozen=True, slots=True)
class JudgeVerdict:
    """Вердикт одной проверки: данные для состояния и события `judge_verdict`."""

    level: Literal["step", "final"]
    verdict: Verdict
    reason: str
    quote_failures: tuple[str, ...] = ()
    """Цитаты вывода, которых нет в собранных материалах (проверка кодом)."""

    def as_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "level": self.level,
            "verdict": self.verdict,
            "reason": self.reason,
        }
        if self.quote_failures:
            payload["quote_failures"] = list(self.quote_failures)
        return payload


# ------------------------------------------------------------------- цитаты кодом

QUOTE_RE = re.compile(r"«([^«»]{8,300})»")
"""Цитата вывода: «…» от 8 знаков (короче — совпадёт с любой мелочью).

Только «ёлочки», как требует промпт шага: в парных "…" до 16.11 ловились куски JSON из
сводок инструментов и проваливали итог ложными «цитатами» (стенд, запуски 17 и 21)."""


def extract_quotes(text: str) -> list[str]:
    """Цитаты-фрагменты из текста вывода в порядке появления, без дублей."""
    quotes: list[str] = []
    for match in QUOTE_RE.finditer(text or ""):
        quote = (match.group(1) or "").strip()
        if quote and quote not in quotes:
            quotes.append(quote)
    return quotes


ELLIPSIS_RE = re.compile(r"\s*(?:…|\.{2,})\s*")
"""Пропуск внутри цитаты: модель склеивает две дословные части статьи через «…» или обрывает цитату
«: …» (стенд, запуски 25 и 26 — итог трижды возвращался из-за одной такой цитаты)."""

_PART_SPLIT_RE = re.compile(r"\s*(?:…|\.{2,}|[,;])\s*")
"""Куски цитаты — между пропусками и запятыми/точками с запятой: куски закона, склеенные моделью
через запятую, по отдельности дословны (стенд, запуск 28: «Статья 6 с изменениями, внесенными…»)."""

_MIN_QUOTE_WORDS = 4
"""Цитата — от четырёх слов. Короче в «ёлочках» почти всегда названия законов и термины («О миграции
населения», «временно пребывающих»), а не дословные выдержки (стенд, запуск 27): проверять их
подстрокой — ложный провал итога. Выдуманная цитата в тестах — четыре слова, она остаётся
цитатой."""

_ABBR_MAX = 4
"""Название с аббревиатурой в конце: «О правовом положении иностранцев в РК» — материал даёт полное
«…в Республике Казахстан». Хвост до 4 знаков считается аббревиатурой, если всё до него найдено."""

_GROUNDED_MIN = 12
"""Кусок цитаты, найденный дословно и такой длинный, «заземляет» цитату: остальное судит судья."""

_STEM_MIN = 4
_STEM_SHARE = 0.7
"""Одна форма одного слова: общий префикс не короче 70% более короткой формы («связанные» /
«связаны», «пребывающих» / «пребывающими»). Короче 4 знаков — только весь более короткий
(«год» / «года»): «не» и «на» — разные слова."""


def _quote_parts(quote: str) -> list[str]:
    """Куски цитаты (от 8 знаков, как сама цитата); без разрывов — вся цитата.

    Замыкающие знаки куска не важны: «…гражданства: …» и «…гражданства.» — одно и то же.
    """
    parts = [part.strip().rstrip(".,;:") for part in _PART_SPLIT_RE.split(quote)]
    parts = [part for part in parts if len(normalize_ws(part)) >= 8]
    return parts or [quote]


def _part_found(part: str, evidence: list[str]) -> bool:
    if any(quote_in_text(part, e) for e in evidence):
        return True
    words = normalize_ws(part).split()
    if len(words) > 1 and len(words[-1]) <= _ABBR_MAX:
        stem = " ".join(words[:-1])
        if any(quote_in_text(stem, e) for e in evidence):
            return True
    return False


def is_quote(quote: str) -> bool:
    """«Ёлочки» в выводе — цитата, если внутри не меньше `_MIN_QUOTE_WORDS` слов.

    Иначе (два-три слова) — название закона или термин. Одно слово цитатой не считается,
    но и названием не прощается: такая «цитата» по-прежнему проверяется и проваливается.
    """
    return len(quote.split()) >= _MIN_QUOTE_WORDS or len(quote.split()) == 1


_WORD_RE = re.compile(r"[^\W_]+")


def _words(text: str) -> list[str]:
    return _WORD_RE.findall((text or "").casefold().replace("ё", "е"))


def _same_stem(left: str, right: str) -> bool:
    if left == right:
        return True
    shorter = min(len(left), len(right))
    shared = 0
    while shared < shorter and left[shared] == right[shared]:
        shared += 1
    if shorter < _STEM_MIN:
        return shared == shorter and shorter >= 2
    return shared >= _STEM_SHARE * shorter


def _part_inflected(part: str, evidence_words: list[list[str]]) -> bool:
    """Кусок стоит в материалах теми же словами подряд, только в другой грамматической форме."""
    words = _words(part)
    if not words:
        return False
    head = words[0]
    for tokens in evidence_words:
        for start in range(len(tokens) - len(words) + 1):
            if not _same_stem(head, tokens[start]):
                continue
            if all(_same_stem(word, tokens[start + i]) for i, word in enumerate(words)):
                return True
    return False


def quote_status_full(
    quotes: list[str], evidence: list[str]
) -> tuple[list[str], list[str], list[str]]:
    """`(провальные, неточные, согласованные)` цитаты по материалам (подстрока, приём work_terms).

    Провал — цитата, у которой ни один кусок не опирается на материалы: это выдумка, итог
    возвращается даже без модели-судьи. Неточная — дословно найдена только часть кусков (или
    найденные короче `_GROUNDED_MIN`). Согласованная — ненайденные куски стоят в материалах
    теми же словами, но агент согласовал окончания со своим предложением («связанные
    с принадлежностью к гражданству» вместо «связаны…» — стенд, запуск 29: три провала
    подряд, судья признавал форму верной). Неточные и согласованные код не судит — решает
    судья по смыслу. Цитата с пропуском «…» верна, когда каждый кусок дословно в материалах.
    Короткие «ёлочки» (названия, термины) цитатой не считаются.
    """
    failures: list[str] = []
    partial: list[str] = []
    inflected: list[str] = []
    evidence_words: list[list[str]] | None = None
    for quote in quotes:
        if len(normalize_ws(quote)) >= 8 and not is_quote(quote):
            continue
        parts = _quote_parts(quote)
        found = [part for part in parts if _part_found(part, evidence)]
        missing = [part for part in parts if part not in found]
        if not missing:
            continue
        if any(len(normalize_ws(part)) >= _GROUNDED_MIN for part in found):
            partial.append(quote)
            continue
        if any(len(normalize_ws(part)) >= _GROUNDED_MIN for part in missing):
            if evidence_words is None:
                evidence_words = [_words(text) for text in evidence]
            if all(_part_inflected(part, evidence_words) for part in missing):
                inflected.append(quote)
                continue
        failures.append(quote)
    return failures, partial, inflected


def quote_status(quotes: list[str], evidence: list[str]) -> tuple[list[str], list[str]]:
    """`(провальные, неточные)`: неточные — все, кого код не судит (неточные и согласованные)."""
    failures, partial, inflected = quote_status_full(quotes, evidence)
    return failures, partial + inflected


def quote_failures_of(quotes: list[str], evidence: list[str]) -> list[str]:
    """Цитаты, которых нет в собранных материалах (подстрока, приём work_terms)."""
    return quote_status(quotes, evidence)[0]


def final_answer_text(state: AgentState) -> str:
    """Текст итога, который судит судья уровня 2: последний ответ модели.

    Машинные сводки инструментов итогом не считаются. Запуск, закончившийся действием
    после «да», судится по тому, что видит человек: что выполнено и что сделано до этого.
    """
    observations = state.get("observations") or []
    if observations and observations[-1].action_done and observations[-1].answer:
        done = done_steps_summary(state.get("plan") or [], observations)
        return f"{observations[-1].answer}\n\nЧто удалось:\n{done}"
    for observation in reversed(observations):
        if observation.answer:
            return observation.answer
    return ""


def evidence_texts(state: AgentState) -> list[str]:
    """Материалы, в которых могут жить цитаты: сводки шагов, дословные цитаты
    инструментов (A-5) и карточки вакансий.

    Ответы модели шагов сюда не входят: цитата должна опираться на результаты
    инструментов, а не на слова самого агента (иначе проверка вырождается —
    вывод сходился бы с самим собой).
    """
    texts: list[str] = []
    for obs in state.get("observations") or []:
        texts.extend(obs.summaries)
        texts.extend(obs.evidence_quotes)
    for item in state.get("vacancies") or []:
        if isinstance(item, dict):
            texts.extend(str(v) for v in item.values() if isinstance(v, (str, int, float)))
    return texts


def has_findings(state: AgentState) -> bool:
    """Есть ли собранные данные, на которые вывод обязан опираться цитатой.

    Шаг с ошибкой инструментов данных не даёт; честное «данных нет» после пустого
    поиска цитаты не требует (пустой результат нельзя перекрасить в вывод).
    """
    return any(o.summaries and o.error is None for o in state.get("observations") or [])


def quote_check_full(
    state: AgentState,
) -> tuple[list[str], list[str], list[str], list[str], bool]:
    """Код-проверка цитат итога: `(провальные, неточные, согласованные, все, без цитат)`.

    Вывод без единой опоры-цитаты при живых данных — провал уровня 2 («вывод без
    цитаты отправляет агента на доработку», критерий 4.1); код возвращает итог только
    за выдумку — неточные и согласованные судит модель-судья по смыслу. Последний
    элемент — «вывод без цитат».
    """
    answer = final_answer_text(state)
    quotes = extract_quotes(answer)
    # Пользователь может попросить повторить своё сохранённое предпочтение дословно.
    # В смысловой проверке память передаётся отдельно от результатов инструментов.
    sources = [*evidence_texts(state), *(state.get("memory") or [])]
    failures, partial, inflected = quote_status_full(quotes, sources)
    missing = has_findings(state) and not quotes
    return failures, partial, inflected, quotes, missing


def quote_check(state: AgentState) -> tuple[list[str], list[str], bool]:
    """`(провальные цитаты, все цитаты, вывод без цитат)` — `quote_check_full` без судимых."""
    failures, _, _, quotes, missing = quote_check_full(state)
    return failures, quotes, missing


# ------------------------------------------------------------------- судья шага (уровень 1)


def step_judge_inputs(step: PlanStep, observation: Observation, goal: str) -> str:
    """Вход проверки шага: шаг и его результат, коротко."""
    result = observation.answer or "; ".join(observation.summaries) or "(текста нет)"
    return (
        f"## Цель\n{goal}\n\n"
        f"## Шаг\n{step.id}. {step.title}\nКритерий выполнения: {step.done_criteria}\n\n"
        f"## Результат шага\nинструменты: {', '.join(observation.tools) or '—'}\n"
        f"результат: {result}" + (f"\nошибка: {observation.error}" if observation.error else "")
    )


def judge_step_call(step: PlanStep, observation: Observation, goal: str, *, state: AgentState):
    """Сообщения вызова судьи шага (отдельно — для тестов двойниками)."""
    return [
        SystemMessage(content=load_prompt("judge")),
        HumanMessage(content=with_history(step_judge_inputs(step, observation, goal), state)),
    ]


# ------------------------------------------------------------------- судья итога (уровень 2)

_EVIDENCE_LIMIT = 4000
"""Потолок материалов в промптах исполнителя и судьи итога."""


def render_evidence(state: AgentState) -> str:
    return "\n".join(evidence_texts(state))[:_EVIDENCE_LIMIT]


def final_judge_inputs(
    state: AgentState,
    failures: list[str],
    quotes: list[str],
    missing: bool,
    partial: list[str] | None = None,
    inflected: list[str] | None = None,
) -> str:
    """Вход судьи итога: цель, итог, материалы и результат код-проверки цитат."""
    evidence = render_evidence(state)
    code_report = (
        f"цитаты в выводе: {len(quotes)}; вывод без цитат: {'да' if missing else 'нет'}; "
        f"цитаты, которых нет в материалах: {', '.join(failures) if failures else 'нет'}; "
        f"цитаты, найденные лишь частично: {', '.join(partial) if partial else 'нет'}; "
        f"цитаты в другой грамматической форме: "
        f"{', '.join(inflected) if inflected else 'нет'}"
    )
    return (
        f"## Цель\n{state['goal']}\n\n"
        f"## Итоговый вывод агента\n{final_answer_text(state) or '(пусто)'}\n\n"
        f"## Собранные материалы (результаты инструментов)\n{evidence or '(пусто)'}\n\n"
        f"## Проверка цитат кодом\n{code_report}"
    )


# ------------------------------------------------------------------- узел судьи итога


def judge_node(
    model: BaseChatModel | None, limits: RunLimits, observer: RunObserver | None = None
) -> Any:
    """Узел `judge` (A-5, уровень 2): цитаты кодом, смысл — моделью, сбой — не падение.

    Проверка кодом детерминирована: цитата, у которой ни один кусок не сходится
    с материалами, — выдумка и провал итога даже при недоступной модели-судье.
    Неточные и согласованные (другая грамматическая форма) код пропускает — их
    судит модель. Отсутствие цитат («missing») — не приговор кода: судья видит это
    данными и решает по смыслу, являются ли фразы выводами, требующими опоры
    (отчёт о действии и честное «данных нет» цитаты не требуют). Провал отправляет
    агента на доработку (ребро ведёт в `plan`), пока не исчерпаны `reworks_used`;
    исчерпание — честный финал `judge_failed`. `unverified` — модель недоступна,
    код-проверка чиста: финал без судебного замечания.
    """

    async def _judge(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
        failures, partial, inflected, quotes, missing = quote_check_full(state)
        code_reason = ""
        if failures:
            code_reason = f"цитаты не сходятся с материалами: {', '.join(failures)}"

        model_reason: str | None = None
        model_verdict: Verdict | None = None
        budget = budget_from(config)
        if not budget.over_budget():
            if model is not None:
                messages = [
                    SystemMessage(content=load_prompt("judge")),
                    HumanMessage(
                        content=with_history(
                            final_judge_inputs(
                                state, failures, quotes, missing, partial, inflected
                            ),
                            state,
                        )
                    ),
                ]
                try:
                    spec = await _StructuredOutputRunnable(model, JudgeSpec, max_retries=1).ainvoke(
                        messages, config=config
                    )
                    model_verdict = spec.verdict
                    model_reason = spec.reason
                except Exception as exc:  # noqa: BLE001 — сбой судьи это unverified, не падение
                    model_reason = f"судья недоступен: {exc}"
            else:
                model_reason = "судья не сконфигурирован"
        else:
            model_reason = "бюджет запуска исчерпан — итог не проверяется"

        if failures:
            verdict: Verdict = "fail"
            reason = code_reason + (f"; судья: {model_reason}" if model_reason else "")
        elif model_verdict == "fail":
            verdict = "fail"
            reason = model_reason or ""
        elif model_verdict is None:
            verdict = "unverified"
            reason = model_reason or "судья не проверил"
        else:
            verdict = "pass"
            reason = model_reason or ""

        reworks = int(state.get("reworks_used", 0))
        out: dict[str, Any] = {
            "judge_verdict": JudgeVerdict(
                level="final", verdict=verdict, reason=reason, quote_failures=tuple(failures)
            ).as_dict(),
            "reworks_used": reworks,
            **budget.state_update(),
        }
        rework: PlanStep | None = None
        if verdict == "fail":
            if any(o.action_done for o in state.get("observations") or []):
                out["stop_reason"] = "answered"
            elif reworks + 1 <= limits.max_judge_reworks:
                out["reworks_used"] = reworks + 1
                rework = rework_step(reworks + 1, reason)
                plan = state.get("plan") or []
                next_step = next(
                    (index for index, step in enumerate(plan) if step.status == "todo"), len(plan)
                )
                out["plan"] = [*plan[:next_step], rework, *plan[next_step:]]
                out["replan_reason"] = f"судья не принял итог: {reason}"
            else:
                out["stop_reason"] = "judge_failed"
                out["note"] = reason
        if observer is not None:
            observer.emit(
                AgentEvent(
                    type="judge_verdict",
                    payload={
                        "level": "final",
                        "verdict": verdict,
                        "reason": reason,
                        "quote_failures": list(failures),
                        "quote_inflected": list(inflected),
                        "missing_quotes": missing,
                        "reworks_used": out.get("reworks_used", reworks),
                    },
                    node="judge",
                )
            )
            if rework is not None:
                observer.emit(
                    AgentEvent(
                        type="plan_changed",
                        payload={
                            "action": "rework",
                            "reason": out["replan_reason"],
                            "plan": [step.model_dump() for step in out["plan"]],
                            "diff": {"changes": [f"+ {rework.id}: {rework.title}"]},
                        },
                        node="judge",
                    )
                )
        return out

    return _judge


_REWORK_REMARK_LIMIT = 300
"""Замечание судьи в критерии шага доработки: коротко, критерий читают модель и человек."""


def rework_step(number: int, reason: str) -> PlanStep:
    """Шаг доработки итога (A-5): дописать ответ по цели, а не переделывать работу.

    Исполнитель видит итоги сделанных шагов и материалы инструментов. До 16.11 провал
    отправлял в планировщик, тот собирал план с нуля и
    повторял поиск, письмо и отклик — запуск доедал бюджет (стенд, запуски 16, 17, 21).
    """
    remark = " ".join(reason.split())
    if len(remark) > _REWORK_REMARK_LIMIT:
        remark = remark[: _REWORK_REMARK_LIMIT - 1] + "…"
    return PlanStep(
        id=f"r{number}",
        title="Собрать итог по цели с дословными цитатами",
        done_criteria=(
            "ответ закрывает цель целиком, опирается на итоги сделанных шагов, каждый вывод — "
            "с дословной «цитатой» из результатов инструментов; новых инструментов-действий не "
            f"вызывать; учесть замечание судьи: {remark}"
        ),
    )


__all__ = [
    "JudgeSpec",
    "JudgeVerdict",
    "evidence_texts",
    "extract_quotes",
    "final_answer_text",
    "final_judge_inputs",
    "has_findings",
    "judge_node",
    "judge_step_call",
    "quote_check",
    "quote_failures_of",
    "quote_status",
    "quote_status_full",
    "render_evidence",
    "rework_step",
    "step_judge_inputs",
]
