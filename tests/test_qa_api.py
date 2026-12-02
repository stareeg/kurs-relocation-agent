"""Раздел «База знаний»: контракты `/api/qa/assistants`, `/api/qa/answer`, `/api/qa/compare`.

Пайплайны подменены — здесь проверяем транспорт: форма ответа, расход токенов из захвата usage,
422 на неизвестную версию, 503 при сбое провайдера эмбеддингов. Сами версии — в
`test_relocation_search.py`.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.routers import qa as qa_router
from api.security import AccountContext, require_account_context
from core.domains.relocation.qa import Answer, TraceStep
from core.kernel.errors import InvalidInput

_ACCOUNT = AccountContext(account_id=7, telegram_user_id=70, telegram_username="u7", role="member")


def _answer(assistant: str, text: str) -> Answer:
    return Answer(
        assistant=assistant,
        question="На какой срок выдаётся разрешение?",
        text=text,
        citations=[],
        retrieved=[],
        trace=[TraceStep(step="answer", detail="ответ")],
        refused=False,
        latency_ms=12,
    )


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    seen: list[dict[str, Any]] = []

    async def fake_answer_many(question: str, assistants: list[str], **kwargs: Any) -> list[Answer]:
        seen.append({"question": question, "assistants": assistants, **kwargs})
        return [_answer(name, f"Ответ версии {name}") for name in assistants]

    monkeypatch.setattr(qa_router, "answer_many", fake_answer_many)
    return seen


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(qa_router.router)
    app.dependency_overrides[require_account_context] = lambda: _ACCOUNT
    return TestClient(app)


def test_assistants_list_for_selector() -> None:
    with _client() as client:
        body = client.get("/api/qa/assistants").json()
    assert {item["id"] for item in body} == {"b0", "b1", "a1", "a2", "a3", "a4", "a5"}
    assert all({"id", "name", "description"} <= set(item) for item in body)


def test_answer_returns_answer_with_usage(calls: list[dict[str, Any]]) -> None:
    with _client() as client:
        response = client.post(
            "/api/qa/answer",
            json={"question": "На какой срок выдаётся разрешение?", "assistant": "a3"},
        )
    assert response.status_code == 200
    body = response.json()
    assert body["answers"][0]["assistant"] == "a3"
    assert body["answers"][0]["trace"][0]["step"] == "answer"
    assert body["usage"] == {"tokens_in": 0, "tokens_out": 0, "model_calls": 0}
    assert calls[0]["assistants"] == ["a3"]
    assert "embedder" in calls[0] and "reranker" in calls[0]


def test_compare_dedups_assistants_and_keeps_order(calls: list[dict[str, Any]]) -> None:
    with _client() as client:
        response = client.post(
            "/api/qa/compare",
            json={"question": "Ставка налога?", "assistants": ["b0", "a3", "b0"]},
        )
    assert response.status_code == 200
    assert [a["assistant"] for a in response.json()["answers"]] == ["b0", "a3"]
    assert calls[0]["assistants"] == ["b0", "a3"]


def test_unknown_assistant_is_422(calls: list[dict[str, Any]]) -> None:
    with _client() as client:
        assert (
            client.post(
                "/api/qa/answer", json={"question": "Вопрос", "assistant": "zzz"}
            ).status_code
            == 422
        )
        assert (
            client.post(
                "/api/qa/compare", json={"question": "Вопрос", "assistants": ["a1", "nope"]}
            ).status_code
            == 422
        )
    assert calls == []


def test_short_question_is_rejected_by_schema() -> None:
    with _client() as client:
        assert (
            client.post("/api/qa/answer", json={"question": "а", "assistant": "a1"}).status_code
            == 422
        )


def test_domain_error_keeps_status(monkeypatch: pytest.MonkeyPatch) -> None:
    async def failing(question: str, assistants: list[str], **kwargs: Any) -> list[Answer]:
        raise InvalidInput("Не знаю страну «Атлантида».")

    monkeypatch.setattr(qa_router, "answer_many", failing)
    with _client() as client:
        response = client.post(
            "/api/qa/answer", json={"question": "Вопрос по Атлантиде", "assistant": "a1"}
        )
    assert response.status_code == 400
    assert "Атлантида" in response.text


def test_provider_failure_is_503(monkeypatch: pytest.MonkeyPatch) -> None:
    async def failing(question: str, assistants: list[str], **kwargs: Any) -> list[Answer]:
        raise RuntimeError("OpenRouter embeddings: 401")

    monkeypatch.setattr(qa_router, "answer_many", failing)
    with _client() as client:
        response = client.post(
            "/api/qa/answer", json={"question": "Вопрос по налогам", "assistant": "a3"}
        )
    assert response.status_code == 503
    assert "временно недоступен" in response.text
