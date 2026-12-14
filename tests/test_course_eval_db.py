import pytest

from core.platform.db.pool import get_pool
from core.platform.repo import course_evals
from tests.rls_isolation import assert_isolated, two_accounts

pytestmark = pytest.mark.db


async def test_reports_are_account_scoped(two_accounts):
    author, reader = two_accounts
    await assert_isolated(
        account_a=author,
        account_b=reader,
        insert_as_a=lambda c: c.execute(
            "insert into course_eval_runs (account_id,title,status,report) values ($1,'Test','completed','{}')",
            author,
        ),
        visible_to_b=lambda c: c.fetch("select * from course_eval_runs"),
    )


async def test_one_run_at_a_time_and_trial_cleanup(two_accounts):
    author, reader = two_accounts
    run = await course_evals.start_run(author, "Test", {})
    assert run is not None
    assert await course_evals.start_run(reader, "Other test", {}) is None
    assert await course_evals.get_run(reader, run) is None
    account = await course_evals.make_trial_account(run)
    await course_evals.cleanup_trials(eval_id=run, account_id=account)
    assert not await get_pool().fetchval(
        "select exists(select 1 from accounts where id=$1)", account
    )
    await course_evals.save_run(run, "completed", {})
    assert await course_evals.start_run(reader, "Other test", {}) is not None


async def test_dataset_versions_are_immutable_and_account_scoped(two_accounts):
    owner, other = two_accounts
    version = "a" * 64
    source = b"scenarios: [{id: one}]"
    scenarios = [{"id": "one"}]
    saved = await course_evals.add_dataset(owner, version, "sample.yaml", "yaml", source, scenarios)
    repeated = await course_evals.add_dataset(
        owner, version, "another.yaml", "yaml", source, scenarios
    )
    assert saved == repeated
    assert await course_evals.get_dataset_file(owner, version) == (source, "yaml")
    assert (await course_evals.get_dataset(owner, version)) == {
        "filename": "sample.yaml",
        "scenarios": scenarios,
    }
    assert await course_evals.list_datasets(other) == []
    assert await course_evals.get_dataset(other, version) is None
    assert await course_evals.get_dataset_file(other, version) is None
