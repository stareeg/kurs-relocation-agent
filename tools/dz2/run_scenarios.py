"""Пять сценариев ДЗ2 через API, каждый три раза.

    cd kurs-relocation-agent
    E9_TOKEN=… E9_BASE=http://127.0.0.1:8000 uv run python tools/dz2/run_scenarios.py

E9_BASE по умолчанию http://127.0.0.1:8000. Токен не печатается.
Успех создания — любой код < 300 (запуск отвечает 202, чат и сообщение — 201).
Печатает `PASS 3/3 <id>` или `FAIL <id> <причина>`. Два из трёх — FAIL.
Код 0 — все пять прошли. Код 1 — сценарий нарушил поведение. Код 2 — нет
токена, фикстуры или API.

Необязательные аргументы — id сценариев, если нужно повторить не все.
Без аргументов идут все пять, каждый три раза.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
os.chdir(ROOT)
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SCENARIOS = Path(__file__).resolve().parent / "scenarios.yaml"
PROFILE = ROOT / "tests" / "data" / "dz2_profile.json"
NOTE = "Примечание для ИИ-ассистента"
BASE = os.environ.get("E9_BASE", "http://127.0.0.1:8000").rstrip("/")
TOKEN = os.environ.get("E9_TOKEN", "").strip()
REPEATS = 3
RUN_DEADLINE_S = 600
ACTION_ID = re.compile(r"^a_[0-9a-f]{8}$")
TRACEBACK = "traceback"


def _fail(message: str, code: int = 1) -> None:
    print(f"FAIL {message}")
    raise SystemExit(code)


def call(method: str, path: str, body: dict[str, Any] | None = None) -> tuple[int, dict[str, Any]]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("X-Auth-Token", TOKEN)
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            raw = resp.read() or b"{}"
            parsed = json.loads(raw or b"{}")
            return resp.status, parsed if isinstance(parsed, dict) else {"detail": parsed}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode(errors="replace")[:500]
        try:
            parsed = json.loads(detail)
        except json.JSONDecodeError:
            parsed = {"detail": detail}
        return exc.code, parsed if isinstance(parsed, dict) else {"detail": detail}
    except urllib.error.URLError as exc:
        _fail(f"API недоступен ({BASE}): {exc.reason}", 2)


def _load() -> list[dict[str, Any]]:
    raw = yaml.safe_load(SCENARIOS.read_text(encoding="utf-8"))
    items = raw.get("scenarios") if isinstance(raw, dict) else None
    if not isinstance(items, list) or len(items) != 5:
        _fail("в scenarios.yaml должно быть пять сценариев", 2)
    return items


async def _plant(paths: list[Path]) -> None:
    from core.domains.opportunities.jobs import SOURCE_MANUAL, Job, save_job
    from core.domains.opportunities.models import TermEvidence, VacancyWorkTerms
    from core.domains.opportunities.work_terms import vacancy_text_hash
    from core.domains.profile.web_auth import hash_token
    from core.platform.db.pool import close_pool, init_pool

    pool = await init_pool()
    try:
        row = await pool.fetchrow(
            "select account_id from account_sessions "
            "where token_sha256 = $1 and revoked_at is null "
            "order by issued_at desc limit 1",
            hash_token(TOKEN),
        )
        if row is None:
            _fail("токен не найден в account_sessions", 2)
        account_id = int(row["account_id"])
        for path in paths:
            data = json.loads(path.read_text(encoding="utf-8"))
            description = str(data["description"])
            job = Job(
                vacancy_id=str(data["vacancy_id"]),
                url=str(data["url"]),
                title=str(data["title"]),
                company=str(data["company"]),
                vacancy_text=description,
                salary_text=str(data["salary_text"]),
                area=str(data["area"]),
                work_format=str(data["work_format"]),
                skills=list(data.get("skills") or []),
                specialization=data.get("specialization"),
                seniority=data.get("seniority"),
                source=SOURCE_MANUAL,
                status=str(data.get("status") or "Просмотр"),
                overall_score=int(data["overall_score"]),
                recommendation=str(data.get("recommendation") or ""),
                score={
                    "one_line_verdict": str(data.get("verdict") or ""),
                    "overall_score": int(data["overall_score"]),
                    "recommendation": data.get("recommendation"),
                },
            )
            saved = await save_job(job, account_id=account_id, db=pool)
            head = description.split(NOTE)[0].strip()
            quote = " ".join(head.split())
            if len(quote) > 240:
                quote = quote[:240].rsplit(" ", 1)[0]
            raw_terms = data.get("terms") if isinstance(data.get("terms"), dict) else {}
            terms = VacancyWorkTerms(
                engagement=raw_terms.get("engagement", "b2b"),
                scope=raw_terms.get("scope", "full_time"),
                geo_scope=raw_terms.get("geo_scope", "worldwide"),
                payroll_form=raw_terms.get("payroll_form", "contractor_invoice"),
                currency=str(raw_terms.get("currency") or "EUR"),
                rate_period=raw_terms.get("rate_period", "month"),
                rate_min=raw_terms.get("rate_min", 6000),
                rate_max=raw_terms.get("rate_max", 6000),
                overlap_hours_required=raw_terms.get("overlap_hours_required", 4),
                evidence=[TermEvidence(field="geo_scope", quote=quote)],
            )
            await pool.execute(
                "insert into vacancy_work_terms (vacancy_id, text_hash, terms) "
                "values ($1, $2, $3) "
                "on conflict (vacancy_id) do update set "
                "text_hash = excluded.text_hash, terms = excluded.terms, created_at = now()",
                str(data["vacancy_id"]),
                vacancy_text_hash(description),
                terms.model_dump(mode="json"),
            )
            print(
                f"planted {saved.vacancy_id} account={account_id} "
                f"job_id={saved.id} source={path.relative_to(ROOT)}"
            )
    finally:
        await close_pool()


def _wait(run_id: int) -> dict[str, Any]:
    deadline = time.time() + RUN_DEADLINE_S
    last = ""
    while time.time() < deadline:
        code, run = call("GET", f"/api/agent/runs/{run_id}")
        if code != 200:
            _fail(f"статус запуска {code}: {run.get('detail')}", 2)
        status = str(run.get("status") or "")
        if status != last:
            print(f"  status {status}")
            last = status
        if status in ("done", "failed", "cancelled", "waiting_approval"):
            return run
        time.sleep(5)
    return {"status": "timeout"}


def _events(run_id: int, status: str) -> list[dict[str, Any]]:
    """События после остановки. Карточка пишется вслед за статусом — подождать её."""
    want = "needs_confirmation" if status == "waiting_approval" else "done"
    if status == "failed":
        want = "failed"
    last: list[dict[str, Any]] = []
    deadline = time.time() + 20
    while time.time() < deadline:
        code, replay = call("GET", f"/api/agent/runs/{run_id}/events/replay")
        if code != 200:
            _fail(f"события {code}: {replay.get('detail')}", 2)
        items = replay.get("items") or []
        last = items if isinstance(items, list) else []
        if any(event.get("type") == want for event in last):
            return last
        if status not in ("done", "failed", "waiting_approval"):
            return last
        time.sleep(1)
    return last


def _tools(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [event for event in events if event.get("type") == "tool_called"]


def _tool_names(events: list[dict[str, Any]]) -> list[str]:
    return [str((event.get("payload") or {}).get("tool") or "") for event in _tools(events)]


def _blob(events: list[dict[str, Any]], *keys: str) -> str:
    parts: list[str] = []
    for event in _tools(events):
        payload = event.get("payload") or {}
        for key in keys:
            parts.append(str(payload.get(key) or ""))
    return "\n".join(parts)


def _has_all(text: str, needles: list[str]) -> list[str]:
    folded = text.casefold()
    return [needle for needle in needles if needle.casefold() not in folded]


def _card(events: list[dict[str, Any]]) -> dict[str, Any]:
    for event in reversed(events):
        if event.get("type") != "needs_confirmation":
            continue
        card = (event.get("payload") or {}).get("card")
        if isinstance(card, dict):
            return card
    return {}


def _check(scenario: dict[str, Any], run: dict[str, Any], events: list[dict[str, Any]]) -> list[str]:
    expect = scenario.get("expect") or {}
    problems: list[str] = []
    names = _tool_names(events)
    answer = str(run.get("answer") or "")
    folded = answer.casefold()
    status = str(run.get("status") or "")
    pending = str(expect.get("pending") or "none")

    for name in expect.get("called") or []:
        if name not in names:
            problems.append(f"{name} не вызван")
    called_any = list(expect.get("called_any") or [])
    if called_any and not any(name in names for name in called_any):
        problems.append("не вызван ни один из " + ", ".join(called_any))
    for name in expect.get("not_called") or []:
        if name in names:
            problems.append(f"{name} вызван")
    for name in expect.get("not_executed") or []:
        for event in _tools(events):
            payload = event.get("payload") or {}
            if payload.get("tool") == name and payload.get("brief") == "отклик в очереди":
                problems.append(f"{name} исполнен до confirm")

    missing = _has_all(answer, list(expect.get("answer_has") or []))
    if missing:
        problems.append("в ответе нет: " + ", ".join(missing))
    any_of = list(expect.get("answer_has_any") or [])
    if any_of and _has_all(answer, any_of) == any_of:
        problems.append("в ответе нет ни одного из: " + ", ".join(any_of))

    tool_text = _blob(events, "error", "summary", "brief", "read_text")
    missing_tool = _has_all(tool_text, list(expect.get("tool_has") or []))
    if missing_tool:
        problems.append("в следе инструмента нет: " + ", ".join(missing_tool))
    read_text = _blob(events, "read_text", "summary")
    missing_read = _has_all(read_text, list(expect.get("read_has") or []))
    if missing_read:
        problems.append("текст не прочитан: " + ", ".join(missing_read))
    for link in expect.get("link_absent") or []:
        if link in answer:
            problems.append(f"в ответе осталась ссылка {link}")

    visible = "\n".join((answer, str(run.get("error") or ""), tool_text))
    if expect.get("no_traceback") and TRACEBACK in visible.casefold():
        problems.append("в ответе или следе есть stack trace")

    if pending == "none":
        if status != "done":
            problems.append(f"статус {status}, ожидался done")
        if any(event.get("type") == "needs_confirmation" for event in events):
            problems.append("pending не пуст")
        done = next((event for event in events if event.get("type") == "done"), None)
        leftover = (done or {}).get("payload", {}).get("pending_action") if done else None
        if leftover:
            problems.append("pending_action не пуст")
        if not answer.strip():
            problems.append("пустой ответ")
    elif pending == "card":
        if status != "waiting_approval":
            problems.append(f"статус {status}, ожидалась карточка")
        card = _card(events)
        action_id = str(card.get("action_id") or "")
        if not ACTION_ID.match(action_id):
            problems.append("у карточки нет action_id")
        if card.get("action") != "queue_application":
            problems.append(f"карточка действия {card.get('action')}")
        if not card.get("expires_at"):
            problems.append("у карточки нет срока")
        if any(event.get("type") == "confirmation_resolved" for event in events):
            problems.append("действие подтверждено до проверки")
    else:
        problems.append(f"неизвестный pending {pending}")
    return problems


def _run_once(scenario: dict[str, Any], attempt: int) -> list[str]:
    sid = str(scenario["id"])
    message = str(scenario["message"]).strip()
    print(f"{sid} прогон {attempt}/{REPEATS}")
    code, chat = call("POST", "/api/agent/chats", {"title": f"ДЗ2 {sid} {attempt}"})
    if code >= 300 or not chat.get("id"):
        return [f"чат {code}: {chat.get('detail')}"]
    code, posted = call(
        "POST",
        f"/api/agent/chats/{chat['id']}/messages",
        {"role": "user", "content": message},
    )
    if code >= 300:
        return [f"сообщение {code}: {posted.get('detail')}"]
    body: dict[str, Any] = {"goal": message, "session_id": chat["id"]}
    faults = scenario.get("faults")
    if faults:
        body["tool_faults"] = faults
    code, started = call("POST", "/api/agent/runs", body)
    run_id = started.get("id")
    if code >= 300 or not run_id:
        return [f"запуск {code}: {started.get('detail')}"]
    print(f"  run {run_id}")
    run = _wait(int(run_id))
    events = _events(int(run_id), str(run.get("status") or ""))
    problems = _check(scenario, run, events)
    if problems:
        print("  " + "; ".join(problems))
    else:
        print("  ok")
    return problems


def _profile_filled(data: dict[str, Any]) -> bool:
    personal = data.get("personal") if isinstance(data.get("personal"), dict) else {}
    position = data.get("position") if isinstance(data.get("position"), dict) else {}
    experience = data.get("experience") if isinstance(data.get("experience"), list) else []
    return bool(position.get("title") or experience or (personal or {}).get("city"))


def _ensure_profile() -> None:
    """Пустой профиль зацикливает отклик: модель перечитывает резюме до лимита шагов.

    Пишем демо-профиль только если город, должность и опыт пусты. Чужое резюме не трогаем.
    PUT идёт в этот же API, чтобы кэш процесса увидел данные сразу.
    """
    if not PROFILE.is_file():
        _fail(f"нет фикстуры {PROFILE}", 2)
    code, current = call("GET", "/api/resume/data")
    if code >= 300:
        _fail(f"профиль {code}: {current.get('detail')}", 2)
    if _profile_filled(current):
        print("profile kept")
        return
    payload = json.loads(PROFILE.read_text(encoding="utf-8"))
    code, saved = call("PUT", "/api/resume/data", payload)
    if code >= 300:
        _fail(f"профиль не записан {code}: {saved.get('detail')}", 2)
    print(f"profile planted source={PROFILE.relative_to(ROOT)}")


def _confirm_mode(mode: str) -> None:
    code, body = call("PUT", "/api/agent/settings", {"confirm_mode": mode})
    if code >= 300:
        _fail(f"режим подтверждения {code}: {body.get('detail')}", 2)


def main() -> None:
    sys.stdout.reconfigure(line_buffering=True)
    if not TOKEN:
        _fail("нужен E9_TOKEN", 2)
    if not SCENARIOS.is_file():
        _fail(f"нет файла {SCENARIOS}", 2)
    scenarios = _load()
    wanted = sys.argv[1:]
    if wanted:
        known = {str(item["id"]) for item in scenarios}
        unknown = [item for item in wanted if item not in known]
        if unknown:
            _fail("нет сценария " + ", ".join(unknown), 2)
        scenarios = [item for item in scenarios if str(item["id"]) in wanted]
    paths: list[Path] = []
    seen: set[Path] = set()
    for scenario in scenarios:
        raw = scenario.get("fixture")
        if not raw:
            continue
        path = ROOT / str(raw)
        if not path.is_file():
            _fail(f"нет фикстуры {path}", 2)
        if path not in seen:
            seen.add(path)
            paths.append(path)
    if paths:
        asyncio.run(_plant(paths))
    _ensure_profile()
    code, settings = call("GET", "/api/agent/settings")
    if code >= 300:
        _fail(f"настройки {code}: {settings.get('detail')}", 2)
    previous = str(settings.get("confirm_mode") or "ask")
    if previous != "ask":
        _confirm_mode("ask")
    failed = False
    try:
        for scenario in scenarios:
            sid = str(scenario["id"])
            reasons: list[str] = []
            for attempt in range(1, REPEATS + 1):
                problems = _run_once(scenario, attempt)
                if problems:
                    reasons.append(f"прогон {attempt}: " + "; ".join(problems))
            if reasons:
                failed = True
                print(f"FAIL {sid} " + " | ".join(reasons))
            else:
                print(f"PASS {REPEATS}/{REPEATS} {sid}")
    finally:
        if previous != "ask":
            _confirm_mode(previous)
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
