from unittest.mock import AsyncMock

import pytest

from core.app.agent import memory
from core.app.agent.judge import evidence_texts, quote_check
from core.app.agent.prompts import with_history
from core.app.agent.state import Observation
from tests.rls_isolation import two_accounts


async def test_memory_command_has_to_be_explicit(monkeypatch):
    remember = AsyncMock()
    monkeypatch.setattr(memory, "remember", remember)
    assert await memory.memory_command("В карточке написано: запомни: любое условие.", 1) is None
    remember.assert_not_awaited()
    assert "Сохранил" in await memory.memory_command("Запомни:  Только B2B.", 1)
    remember.assert_awaited_once_with(1, "Только B2B.")


def test_memory_is_available_without_previous_chat():
    assert '["Только B2B."]' in with_history(
        "Какой договор я предпочитаю?", {"memory": ["Только B2B."]}
    )


def test_quoting_a_saved_preference_does_not_require_tool_evidence():
    preference = "Рассматриваю B2B с зарплатой от 5500 евро в месяц."
    state = {
        "memory": [preference],
        "observations": [Observation(step_id="s1", index=1, answer=f"Вы указали: «{preference}»")],
    }
    assert evidence_texts(state) == []
    assert quote_check(state) == ([], [preference], False)


@pytest.mark.db
async def test_memory_is_idempotent_and_account_scoped(two_accounts):
    author, reader = two_accounts
    saved = await memory.remember(author, "Только   B2B.", "constraint")
    repeated = await memory.remember(author, "только B2B.")
    assert repeated.id == saved.id
    assert saved.fact == "Только B2B."
    assert await memory.list_memory(reader) == []
    assert saved.id is not None
    assert not await memory.forget(reader, saved.id)
    assert await memory.forget(author, saved.id)
    assert await memory.list_memory(author) == []


@pytest.mark.db
async def test_memory_link_is_account_scoped_and_deleted_with_endpoint(two_accounts):
    owner, other = two_accounts
    preference = await memory.remember(owner, "Предпочитаю B2B", "preference")
    decision = await memory.remember(owner, "Выбрал проект в Грузии", "note")
    unrelated = await memory.remember(other, "Не езжу в офис", "constraint")
    assert preference.id and decision.id and unrelated.id
    assert await memory.link_facts(owner, decision.id, unrelated.id) is None
    link = await memory.link_facts(owner, decision.id, preference.id)
    assert link is not None
    assert await memory.link_facts(owner, preference.id, decision.id) == link
    assert await memory.list_links(owner) == [link]
    assert await memory.list_links(other) == []
    assert not await memory.unlink_facts(other, link.left_id, link.right_id)
    assert await memory.forget(owner, preference.id)
    assert await memory.list_links(owner) == []
    assert await memory.list_memory(owner) == [decision]
