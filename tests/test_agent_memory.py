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
