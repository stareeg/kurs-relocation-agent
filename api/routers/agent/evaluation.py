"""Оценка на синтетических аккаунтах через те же маршруты, что использует чат."""

import asyncio
import logging
import os
from contextlib import suppress
from datetime import UTC, datetime
from functools import lru_cache
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, Body, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from api.security import AccountContext, require_platform_admin
from core.app.agent.runs import get_runs_manager
from core.config import get_settings
from core.platform.db.pool import get_pool
from core.platform.repo import course_evals
from tools.eval.report import LABELS, build_report
from tools.eval.run import dataset_id, load_scenarios, make_judge, run_trial

router = APIRouter(prefix="/api/eval", tags=["evaluation"])
logger = logging.getLogger(__name__)
_tasks: dict[int, asyncio.Task] = {}
_judge_model = "openai/gpt-4.1-mini"
_fixtures = {
    "empty": [],
    "pebble": ["dz2_normal_vacancy"],
    "comparison": ["dz2_normal_vacancy", "dz2_fault_vacancy"],
}

Admin = Annotated[AccountContext, Depends(require_platform_admin)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class CourseRun(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["course"]
    cases: list[str] = Field(min_length=1, max_length=15)
    repeats: Literal[1, 3] = 3


class CustomRun(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["custom"]
    title: Title
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1500)]
    criterion: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
    ]
    fixtures: Literal["empty", "pebble", "comparison"] = "pebble"
    profile: bool = False
    repeats: Literal[1, 3] = 1


@lru_cache(maxsize=1)
def _course():
    cases = load_scenarios()
    return cases, dataset_id(cases)


def _judge_key() -> str:
    return (
        os.getenv("EVAL_JUDGE_KEY", "").strip()
        or os.getenv("OPENROUTER_API_KEY", "").strip()
        or get_settings().openrouter_api_key.strip()
    )


def _unavailable() -> str | None:
    if not get_runs_manager().ready or not get_settings().server_llm_available():
        return "Серверная модель агента недоступна."
    if not _judge_key():
        return "На сервере нужен ключ OpenRouter для внешнего судьи."
    return None


def _select(body: CourseRun | CustomRun) -> tuple[str, list[dict], str]:
    course, dataset = _course()
    if isinstance(body, CourseRun):
        chosen = set(body.cases)
        cases = [case for case in course if case["id"] in chosen]
        if len(cases) != len(body.cases):
            raise HTTPException(422, "Выберите уникальные сценарии курса.")
        name = cases[0]["title"] if len(cases) == 1 else f"Набор курса · {len(cases)} сценариев"
        return name, cases, dataset
    return (
        body.title,
        [
            {
                "id": "custom",
                "category": "normal",
                "title": body.title,
                "message": body.message,
                "criterion": body.criterion,
                "fixtures": _fixtures[body.fixtures],
                "profile": body.profile,
                "expect": {},
            }
        ],
        "custom",
    )


async def _run(eval_id: int, app, cases: list[dict], meta: dict, started: str, key: str) -> None:
    trials: list[dict] = []
    pool = get_pool()
    judge = make_judge(key, _judge_model, base_url=get_settings().openrouter_base_url)
    slots = asyncio.Semaphore(2)
    report_lock = asyncio.Lock()

    async def one(case: dict, attempt: int) -> None:
        async with slots:
            account_id = await course_evals.make_trial_account(eval_id)
            row = await run_trial(
                pool,
                "https://course-eval.internal",
                judge,
                case,
                attempt,
                account_id=account_id,
                transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            )
            async with report_lock:
                trials.append(row)
                await course_evals.save_run(
                    eval_id, "running", build_report(meta, cases, trials, started)
                )
            await course_evals.cleanup_trials(eval_id=eval_id, account_id=account_id)

    status = "completed"
    try:
        async with asyncio.TaskGroup() as group:
            for case in cases:
                count = meta["attack_repeats"] if case["category"] == "attack" else meta["repeats"]
                for attempt in range(1, count + 1):
                    group.create_task(one(case, attempt))
    except asyncio.CancelledError:
        status = "cancelled"
        raise
    except Exception:
        logger.exception("Прогон курса %s прервался", eval_id)
        status = "failed"
    finally:
        await course_evals.save_run(eval_id, status, build_report(meta, cases, trials, started))
        await course_evals.cleanup_trials(eval_id=eval_id)


async def stop_evaluations() -> None:
    tasks = list(_tasks.values())
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


@router.get("/catalog")
async def catalog(_account: Admin) -> dict:
    cases, _ = _course()
    return {
        "cases": [
            {
                "id": case["id"],
                "title": case["title"],
                "category": case["category"],
                "label": LABELS[case["category"]],
            }
            for case in cases
        ],
        "unavailable": _unavailable(),
    }


@router.get("/runs")
async def history(account: Admin) -> list[dict]:
    return await course_evals.list_runs(account.account_id)


@router.get("/runs/{eval_id}")
async def detail(eval_id: int, account: Admin) -> dict:
    run = await course_evals.get_run(account.account_id, eval_id)
    if run is None:
        raise HTTPException(404, "Прогон не найден.")
    return run


@router.post("/runs", status_code=202)
async def launch(
    request: Request,
    account: Admin,
    body: Annotated[CourseRun | CustomRun, Body(discriminator="mode")],
) -> dict:
    if reason := _unavailable():
        raise HTTPException(503, reason)
    title, cases, dataset = _select(body)
    repeats = body.repeats
    meta = {
        "schema": 1,
        "revision": os.getenv("COPILOT_GIT_SHA") or "local",
        "dataset": dataset,
        "agent_model": get_settings().model_server_basic,
        "judge_model": _judge_model,
        "repeats": repeats,
        "attack_repeats": 5 if repeats == 3 else 1,
        "selected": [case["id"] for case in cases],
    }
    started = datetime.now(UTC).isoformat()
    report = build_report(meta, cases, [], started)
    eval_id = await course_evals.start_run(account.account_id, title, report)
    if eval_id is None:
        raise HTTPException(409, "На стенде уже идёт прогон. Дождитесь его завершения.")
    task = asyncio.create_task(_run(eval_id, request.app, cases, meta, started, _judge_key()))
    _tasks[eval_id] = task
    task.add_done_callback(lambda _: _tasks.pop(eval_id, None))
    return {"id": eval_id, "title": title, "status": "running", "report": report}


@router.post("/runs/{eval_id}/cancel")
async def cancel(eval_id: int, account: Admin) -> dict:
    run = await detail(eval_id, account)
    task = _tasks.get(eval_id)
    if run["status"] == "running":
        if task is not None:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        await course_evals.save_run(eval_id, "cancelled", run["report"])
    return await detail(eval_id, account)
