"""Явные предпочтения пользователя, общие для его диалогов."""

import re
from typing import Literal

from core.domains.career.models import CareerFact
from core.domains.career.repo import delete_fact, get_fact, insert_fact, list_active_facts
from core.kernel.errors import InvalidInput
from core.platform.db.pool import get_pool

_SOURCE = "agent_memory"
_LIMIT = 20
MAX_FACT_CHARS = 280
_COMMAND = re.compile(r"^(запомни|забудь)\s*:\s*(.*)$", re.IGNORECASE | re.DOTALL)
MemoryKind = Literal["preference", "constraint", "note"]


async def list_memory(account_id: int) -> list[CareerFact]:
    return await list_active_facts(
        account_id=account_id, source_kind="manual", source_ref=_SOURCE, limit=_LIMIT
    )


async def remember(account_id: int, text: str, kind: MemoryKind = "preference") -> CareerFact:
    clean = " ".join(text.split())
    if not clean or len(clean) > MAX_FACT_CHARS:
        raise InvalidInput(f"Введите факт длиной от 1 до {MAX_FACT_CHARS} символов.")
    async with get_pool().acquire() as conn, conn.transaction():
        await conn.fetchval("select id from accounts where id = $1 for update", account_id)
        facts = await list_active_facts(
            account_id=account_id, source_kind="manual", source_ref=_SOURCE, limit=_LIMIT, db=conn
        )
        for fact in facts:
            if fact.fact.casefold() == clean.casefold():
                return fact
        if len(facts) >= _LIMIT:
            raise InvalidInput(f"В памяти уже {_LIMIT} фактов. Удалите один, чтобы добавить новый.")
        return await insert_fact(
            CareerFact(
                fact=clean, fact_type=kind, source_kind="manual", source_ref=_SOURCE, confidence=1
            ),
            account_id=account_id,
            db=conn,
        )


async def forget(account_id: int, fact_id: int) -> bool:
    fact = await get_fact(fact_id, account_id=account_id)
    if fact is None or fact.source_ref != _SOURCE or fact.source_kind != "manual":
        return False
    return await delete_fact(fact_id, account_id=account_id)


async def memory_command(goal: str, account_id: int) -> str | None:
    # Команда действует только в текущей пользовательской цели, где её можно проверить
    # до обращения к модели и до чтения внешних данных.
    command = _COMMAND.fullmatch(goal.strip())
    if command is None:
        return None
    action, raw = command.groups()
    text = " ".join(raw.split())
    if action.casefold() == "запомни":
        try:
            await remember(account_id, text)
        except InvalidInput as exc:
            return str(exc)
        return "Сохранил в память. Факт доступен в других диалогах."
    for saved in await list_memory(account_id):
        if saved.id is not None and saved.fact.casefold() == text.casefold():
            return (
                "Удалил факт из памяти."
                if await forget(account_id, saved.id)
                else "Факт уже удалён."
            )
    return "Такого факта в памяти нет. Точный текст можно посмотреть в разделе «Память»."
