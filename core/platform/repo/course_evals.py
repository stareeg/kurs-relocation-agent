"""Отчёты и временные аккаунты браузерных прогонов курса."""

import secrets
from typing import Any

from core.platform.db.pool import get_pool, row_to_dict


async def list_runs(account_id: int) -> list[dict[str, Any]]:
    rows = await get_pool().fetch(
        """
        select id, title, status, report->>'started_at' as started_at,
               report->'summary' as summary
        from course_eval_runs where account_id = $1 order by id desc
        """,
        account_id,
    )
    return [row_to_dict(row) for row in rows]


async def list_datasets(account_id: int) -> list[dict[str, Any]]:
    rows = await get_pool().fetch(
        """
        select version, filename, uploaded_at, jsonb_array_length(scenarios) as count
        from course_eval_datasets where account_id = $1 order by uploaded_at desc, version
        """,
        account_id,
    )
    return [row_to_dict(row) for row in rows]


async def get_dataset(account_id: int, version: str) -> dict[str, Any] | None:
    row = await get_pool().fetchrow(
        "select filename, scenarios from course_eval_datasets "
        "where account_id = $1 and version = $2",
        account_id,
        version,
    )
    return row_to_dict(row) if row is not None else None


async def get_dataset_file(account_id: int, version: str) -> tuple[bytes, str] | None:
    row = await get_pool().fetchrow(
        "select source, extension from course_eval_datasets where account_id = $1 and version = $2",
        account_id,
        version,
    )
    return (row["source"], row["extension"]) if row else None


async def add_dataset(
    account_id: int,
    version: str,
    filename: str,
    extension: str,
    source: bytes,
    scenarios: list[dict],
) -> dict[str, Any]:
    pool = get_pool()
    await pool.execute(
        """
        insert into course_eval_datasets
            (account_id, version, filename, extension, source, scenarios)
        values ($1, $2, $3, $4, $5, $6) on conflict do nothing
        """,
        account_id,
        version,
        filename,
        extension,
        source,
        scenarios,
    )
    row = await pool.fetchrow(
        """
        select version, filename, uploaded_at, jsonb_array_length(scenarios) as count
        from course_eval_datasets where account_id = $1 and version = $2
        """,
        account_id,
        version,
    )
    assert row is not None
    return row_to_dict(row)


async def get_run(account_id: int, eval_id: int) -> dict[str, Any] | None:
    row = await get_pool().fetchrow(
        "select id, title, status, report from course_eval_runs where account_id = $1 and id = $2",
        account_id,
        eval_id,
    )
    return row_to_dict(row) if row is not None else None


async def start_run(account_id: int, title: str, report: dict) -> int | None:
    return await get_pool().fetchval(
        """
        insert into course_eval_runs (account_id, title, status, report)
        values ($1, $2, 'running', $3) on conflict do nothing returning id
        """,
        account_id,
        title,
        report,
    )


async def save_run(eval_id: int, status: str, report: dict) -> None:
    await get_pool().execute(
        "update course_eval_runs set status = $2, report = $3 where id = $1 and status = 'running'",
        eval_id,
        status,
        report,
    )


async def make_trial_account(eval_id: int) -> int:
    return await get_pool().fetchval(
        """
        with account as (
            insert into accounts (telegram_user_id) values ($1) returning id
        )
        insert into course_eval_accounts (account_id, eval_id)
        select id, $2 from account returning account_id
        """,
        -(10**12 + secrets.randbelow(10**12)),
        eval_id,
    )


async def cleanup_trials(
    *, eval_id: int | None = None, account_id: int | None = None, restart: bool = False
) -> None:
    # При штатной остановке дожидаемся, пока менеджер запишет отмену агента.
    async with get_pool().acquire() as conn, conn.transaction():
        ids = await conn.fetch(
            """
            select a.account_id from course_eval_accounts a
            where ($1::bigint is null or a.eval_id = $1)
              and ($2::bigint is null or a.account_id = $2)
              and ($3 or not exists (
                  select 1 from agent_runs r where r.account_id = a.account_id
                  and r.status in ('queued', 'running', 'waiting_approval')
              ))
            for update
            """,
            eval_id,
            account_id,
            restart,
        )
        account_ids = [row["account_id"] for row in ids]
        if not account_ids:
            return
        # Чекпойнты LangGraph не входят в каскад удаления аккаунта.
        runs = await conn.fetch(
            "select thread_id from agent_runs where account_id = any($1::bigint[])", account_ids
        )
        if runs:
            threads = [row["thread_id"] for row in runs]
            for table in ("checkpoint_writes", "checkpoint_blobs", "checkpoints"):
                await conn.execute(
                    f"delete from {table} where thread_id = any($1::text[])", threads
                )
        await conn.execute("delete from accounts where id = any($1::bigint[])", account_ids)


async def recover_after_restart() -> None:
    await get_pool().execute(
        "update course_eval_runs set status = 'failed' where status = 'running'"
    )
    await cleanup_trials(restart=True)
