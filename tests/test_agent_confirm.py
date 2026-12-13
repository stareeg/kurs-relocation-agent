"""A-3 подтверждение действия: interrupt/resume графа, «да» выполняет, «нет» отклоняет.

Живых моделей нет: планировщик/перестройка — `ScriptedChatModel` с JSON, исполнитель
вызывает `queue_application` на демо-данных. Чекпойнтер — MemorySaver; «перезапуск API»
в тесте — новый граф с тем же чекпойнтером: состояние резюмится (критерий A-3).
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any

import pytest
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command

from core.app.agent.contracts import ToolContext
from core.app.agent.graph import (
    EDITABLE_PARAMS,
    AgentDeps,
    apply_edits,
    build_agent_graph,
    confirm_node,
)
from core.app.agent.state import AgentState
from core.app.agent.tools import TOOLS, ensure_tools_registered
from tests.fakes import FakeDemoDb, ScriptedChatModel

ensure_tools_registered()

GOAL = "Поставь отклик на вакансию demo-101"
NOTE = "Здравствуйте! Готов обсудить позицию backend."


def _plan_spec(*steps: tuple[str, str, str]) -> dict[str, Any]:
    return {
        "steps": [
            {"id": sid, "title": title, "done_criteria": criteria} for sid, title, criteria in steps
        ],
        "scope": "career",
        "note": "цель понята: поставить отклик",
    }


def _replan_spec(action: str) -> dict[str, Any]:
    return {"action": action, "reason": "решение по наблюдениям", "steps": []}


def _executor() -> ScriptedChatModel:
    """Исполнитель: вызывает queue_application и заканчивает шаг текстом."""
    return ScriptedChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "queue_application",
                        "args": {"vacancy_id": "demo-101", "cover_note": NOTE},
                        "id": "c1",
                    }
                ],
            ),
            AIMessage(content="Действие отложено до подтверждения человека."),
        ]
    )


def _deps(
    db: FakeDemoDb,
    *,
    planner_responses: list[AIMessage] | None = None,
    executor: ScriptedChatModel | None = None,
    replanner_responses: list[AIMessage] | None = None,
) -> AgentDeps:
    return AgentDeps(
        planner=ScriptedChatModel(
            responses=planner_responses
            or [
                AIMessage(
                    content=json.dumps(_plan_spec(("s1", "Поставить отклик", "отклик в очереди")))
                )
            ]
        ),
        executor=executor or _executor(),
        replanner=ScriptedChatModel(
            responses=replanner_responses or [AIMessage(content=json.dumps(_replan_spec("finish")))]
        ),
        tools=TOOLS,
        tool_context=ToolContext(account_id=1, db=db),
    )


_QUEUE_ARGS = {"vacancy_id": "demo-101", "cover_note": NOTE}


@pytest.mark.parametrize(
    ("scope", "goal", "expected_card"),
    [
        ("application", "Подготовь письмо и отклик. Хочу сначала проверить карточку.", True),
        ("career", "Покажи черновик письма. Отклик не нужен.", False),
    ],
)
async def test_finish_after_draft_only_pauses_for_requested_application(
    monkeypatch: pytest.MonkeyPatch, scope: str, goal: str, expected_card: bool
):
    async def draft_letter(*args: Any, **kwargs: Any) -> Any:
        return SimpleNamespace(cover_letter_text=NOTE, lang="ru")

    monkeypatch.setattr("core.app.scenarios.cover_letter.generate_for_job", draft_letter)
    plan = _plan_spec(("s1", "Составить черновик", "письмо готово"))
    plan["scope"] = scope
    executor = ScriptedChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "draft",
                        "name": "write_cover_letter",
                        "args": {"vacancy_id": "demo-101", "lang": "ru"},
                    }
                ],
            ),
            AIMessage(content="Черновик готов. Проверьте текст."),
            *_executor().responses,
        ]
    )
    db = FakeDemoDb()
    graph = build_agent_graph(
        _deps(db, planner_responses=[AIMessage(content=json.dumps(plan))], executor=executor),
        checkpointer=MemorySaver(),
    )
    outcome = await graph.ainvoke({"goal": goal}, config={"configurable": {"thread_id": "draft"}})
    interrupts = outcome.get("__interrupt__") or ()
    if expected_card:
        assert len(interrupts) == 1
        assert interrupts[0].value["params"] == _QUEUE_ARGS
    else:
        assert not interrupts
        assert outcome["stop_reason"] == "answered"
    assert db.executed == []


async def test_confirm_pauses_and_approval_executes_action():
    """Пауза на карточке → «да» → действие выполнено, шаг закрыт, запуск отвечает."""
    db = FakeDemoDb()
    saver = MemorySaver()
    config = {"configurable": {"thread_id": "t-approve"}}
    graph = build_agent_graph(_deps(db), checkpointer=saver)

    paused = await graph.ainvoke({"goal": GOAL}, config=config)
    interrupts = paused.get("__interrupt__") or ()
    assert interrupts, "граф встал на подтверждении"
    card = interrupts[0].value
    assert card["action"] == "queue_application"
    assert card["params"] == _QUEUE_ARGS
    assert str(card["action_id"]).startswith("a_")
    expires = datetime.fromisoformat(card["expires_at"])
    assert expires > datetime.now(timezone.utc) + timedelta(minutes=25)
    assert expires < datetime.now(timezone.utc) + timedelta(minutes=35)
    snapshot = await graph.aget_state(config)
    assert snapshot.values["pending_action"]["action"] == "queue_application"
    assert db.executed == [], "без «да» человека ничего не пишется в базу"

    final = await graph.ainvoke(Command(resume={"approved": True}), config=config)
    assert final["stop_reason"] == "answered"
    assert final["pending_action"] is None
    writes = [sql for sql, _ in db.executed]
    assert any("update jobs" in sql for sql in writes), "текст письма ушёл в карточку"
    assert any("auto_apply_queue_overrides" in sql for sql in writes), "вакансия в очереди"
    assert final["plan"][0].status == "done"
    executed = [
        o for o in final["observations"] if "выполнено после подтверждения" in o.summaries[-1]
    ]
    assert executed, "наблюдение про выполнение действия записано"


async def test_pause_survives_graph_rebuild():
    """Рестарт API: новый граф с тем же чекпойнтером резюмит паузу и доводит до конца."""
    db = FakeDemoDb()
    saver = MemorySaver()
    config = {"configurable": {"thread_id": "t-restart"}}
    first = build_agent_graph(_deps(db), checkpointer=saver)
    paused = await first.ainvoke({"goal": GOAL}, config=config)
    assert paused.get("__interrupt__"), "пауза на подтверждении"

    # «Рестарт»: процесс умер, граф собирается заново с тем же чекпойнтером.
    second = build_agent_graph(_deps(db), checkpointer=saver)
    final = await second.ainvoke(Command(resume={"approved": True}), config=config)
    assert final["stop_reason"] == "answered"
    writes = [sql for sql, _ in db.executed]
    assert any("auto_apply_queue_overrides" in sql for sql in writes)
    assert final["pending_action"] is None


async def test_successful_approval_finishes_even_if_step_judge_would_retry():
    db = FakeDemoDb()
    executor = _executor()
    executor.responses += executor.responses
    deps = _deps(db, executor=executor)
    deps.judge_step = ScriptedChatModel(
        responses=[AIMessage(content='{"reason":"Отклик только в очереди","verdict":"fail"}')]
    )
    graph = build_agent_graph(deps, checkpointer=MemorySaver())
    config = {"configurable": {"thread_id": "t-no-second-card"}}

    paused = await graph.ainvoke({"goal": GOAL}, config=config)
    card = paused["__interrupt__"][0].value
    assert db.executed == []

    final = await graph.ainvoke(
        Command(resume={"approved": True, "action_id": card["action_id"]}), config=config
    )

    assert not final.get("__interrupt__"), "после записи отклика появилась вторая карточка"
    assert final["stop_reason"] == "answered"
    assert not (await graph.aget_state(config)).next
    assert final["pending_action"] is None
    assert final["plan"][0].status == "done"
    assert "поставлен в очередь" in final["answer"]
    assert sum("auto_apply_queue_overrides" in sql for sql, _ in db.executed) == 1


async def test_rejection_finishes_without_another_card():
    """«Нет» закрывает запуск и сохраняет причину отказа."""
    db = FakeDemoDb()
    saver = MemorySaver()
    config = {"configurable": {"thread_id": "t-reject"}}
    executor = _executor()
    executor.responses += executor.responses
    graph = build_agent_graph(_deps(db, executor=executor), checkpointer=saver)
    paused = await graph.ainvoke({"goal": GOAL}, config=config)
    assert paused.get("__interrupt__")

    final = await graph.ainvoke(Command(resume={"approved": False}), config=config)
    assert final["stop_reason"] == "answered"
    assert db.executed == [], "отклонённое действие не пишется в базу"
    rejected = [o for o in final["observations"] if o.error and "отклонил" in o.error]
    assert rejected, "наблюдение про отклонение записано"
    assert not final.get("__interrupt__")
    assert final["steps_taken"] == 1
    assert final["plan"][0].status == "dropped"


def _tiny_graph(db: FakeDemoDb, observer: Any | None = None) -> Any:
    """Граф из одного узла confirm — прямой тест решения без полного цикла."""
    graph: StateGraph = StateGraph(AgentState)
    graph.add_node(
        "confirm",
        confirm_node(ToolContext(account_id=1, db=db), observer, pausable=True),
    )
    graph.add_edge(START, "confirm")
    graph.add_edge("confirm", END)
    return graph.compile(checkpointer=MemorySaver())


async def test_confirm_node_rejection_observation_and_clear():
    """Отклонение в узле: наблюдение с ошибкой, карточка снята, база не тронута."""
    db = FakeDemoDb()
    graph = _tiny_graph(db)
    config = {"configurable": {"thread_id": "tiny-reject"}}
    state: dict[str, Any] = {
        "pending_action": {
            "action": "queue_application",
            "params": _QUEUE_ARGS,
            "step_id": "s1",
            "index": 1,
        }
    }
    paused = await graph.ainvoke(state, config=config)
    assert paused.get("__interrupt__")
    final = await graph.ainvoke(Command(resume={"approved": False}), config=config)
    assert final["pending_action"] is None
    observations = final["observations"]
    assert observations[-1].error and "отклонил" in observations[-1].error
    assert observations[-1].step_id == "s1"
    assert db.executed == []


@pytest.mark.parametrize("approved", [True, False])
async def test_confirm_node_approval_executes_tool(approved: bool):
    """«Да» в узле: execute_tool с автоподтверждением; тот же контекст — те же submissions."""
    db = FakeDemoDb()
    graph = _tiny_graph(db)
    config = {"configurable": {"thread_id": f"tiny-{approved}"}}
    state: dict[str, Any] = {
        "pending_action": {
            "action": "queue_application",
            "params": _QUEUE_ARGS,
            "step_id": "s1",
            "index": 1,
        }
    }
    await graph.ainvoke(state, config=config)
    final = await graph.ainvoke(Command(resume={"approved": approved}), config=config)
    observations = final["observations"]
    if approved:
        assert observations[-1].error is None
        assert any("auto_apply_queue_overrides" in sql for sql, _ in db.executed)
    else:
        assert observations[-1].error and "отклонил" in observations[-1].error
        assert db.executed == []


# ---------------------------------------------------------------- U-1: правка и автоподтверждение

EDITED = "Здравствуйте! Пишу сам: пять лет backend на Python, готов к собеседованию на этой неделе."


class _Events:
    def __init__(self) -> None:
        self.events: list[Any] = []

    def emit(self, event: Any) -> None:
        self.events.append(event)

    def of_type(self, event_type: str) -> list[Any]:
        return [e for e in self.events if e.type == event_type]


def _pending_state(**extra: Any) -> dict[str, Any]:
    return {
        "pending_action": {
            "action": "queue_application",
            "params": _QUEUE_ARGS,
            "step_id": "s1",
            "index": 1,
        },
        **extra,
    }


def _written(db: FakeDemoDb) -> str:
    return "\n".join(f"{sql} {args}" for sql, args in db.executed)


def test_apply_edits_whitelist_only_cover_note():
    """Править можно только текст для работодателя; вакансию правкой не подменить."""
    params, changed = apply_edits(
        "queue_application",
        dict(_QUEUE_ARGS),
        {"cover_note": f"  {EDITED}  ", "vacancy_id": "demo-999"},
    )
    assert params == {"vacancy_id": "demo-101", "cover_note": EDITED}
    assert changed == ["cover_note"]
    # Тот же текст, пустая строка и не-словарь — не правка.
    assert apply_edits("queue_application", dict(_QUEUE_ARGS), {"cover_note": NOTE})[1] == []
    assert apply_edits("queue_application", dict(_QUEUE_ARGS), {"cover_note": "  "})[1] == []
    assert apply_edits("queue_application", dict(_QUEUE_ARGS), None)[1] == []
    assert EDITABLE_PARAMS["queue_application"] == frozenset({"cover_note"})


async def test_approval_with_edit_sends_human_text():
    """«Да» с правкой: в базу уходит текст человека, вакансия прежняя, наблюдение знает о правке."""
    db = FakeDemoDb()
    graph = _tiny_graph(db)
    config = {"configurable": {"thread_id": "tiny-edit"}}
    await graph.ainvoke(_pending_state(), config=config)
    final = await graph.ainvoke(
        Command(
            resume={"approved": True, "edits": {"cover_note": EDITED, "vacancy_id": "demo-999"}}
        ),
        config=config,
    )
    written = _written(db)
    assert EDITED in written, "в карточку вакансии записан текст человека"
    assert NOTE not in written, "текст агента не ушёл"
    assert "demo-999" not in written, "вакансию правкой не подменить"
    last = final["observations"][-1]
    assert last.error is None
    assert "поправил cover_note" in last.summaries[-1]


async def test_auto_confirm_executes_without_pause():
    """Режим «подтверждать автоматически»: паузы нет, действие выполнено, событие с карточкой."""
    db = FakeDemoDb()
    events = _Events()
    graph = _tiny_graph(db, observer=events)
    config = {"configurable": {"thread_id": "tiny-auto"}}
    final = await graph.ainvoke(_pending_state(auto_confirm=True), config=config)
    assert not final.get("__interrupt__"), "без паузы на подтверждении"
    assert final["pending_action"] is None
    assert any("auto_apply_queue_overrides" in sql for sql, _ in db.executed)
    resolved = events.of_type("confirmation_resolved")
    assert resolved and resolved[-1].payload["auto"] is True
    assert resolved[-1].payload["card"]["params"]["vacancy_id"] == "demo-101"
    assert "автоматически" in final["observations"][-1].summaries[-1]


async def test_auto_confirm_works_without_checkpointer():
    """Без чекпойнта пауза невозможна, но автоподтверждению она и не нужна."""
    db = FakeDemoDb()
    graph: StateGraph = StateGraph(AgentState)
    graph.add_node("confirm", confirm_node(ToolContext(account_id=1, db=db), None, pausable=False))
    graph.add_edge(START, "confirm")
    graph.add_edge("confirm", END)
    final = await graph.compile().ainvoke(_pending_state(auto_confirm=True))
    assert final["pending_action"] is None
    assert any("auto_apply_queue_overrides" in sql for sql, _ in db.executed)
