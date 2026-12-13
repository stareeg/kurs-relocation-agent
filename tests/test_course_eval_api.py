from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.routers.agent import evaluation
from api.security import AccountContext, require_account_context


def _client(role):
    app = FastAPI()
    app.include_router(evaluation.router)
    app.dependency_overrides[require_account_context] = lambda: AccountContext(
        account_id=7, telegram_user_id=70, telegram_username="team", role=role
    )
    return TestClient(app)


def test_member_cannot_start_or_read_a_course_eval():
    with _client("member") as client:
        assert client.get("/api/eval/catalog").status_code == 403
        assert client.get("/api/eval/runs/1").status_code == 403
        assert client.post("/api/eval/runs", json={
            "mode": "course", "cases": ["normal_search"], "repeats": 1,
        }).status_code == 403


def test_custom_scenario_cannot_approve_an_action_or_inject_tool_faults(monkeypatch):
    monkeypatch.setattr(evaluation, "_unavailable", lambda: None)
    base = {
        "mode": "custom", "title": "Short search", "message": "Find Pebble Harbor",
        "criterion": "Pebble Harbor is named",
    }
    with _client("owner") as client:
        for field in ({"decision": "approve"}, {"faults": {"read_work_terms": ["timeout"]}}):
            assert client.post("/api/eval/runs", json=base | field).status_code == 422
        assert client.post("/api/eval/runs", json=base | {"criterion": " "}).status_code == 422


def test_course_scenarios_must_be_unique_and_known(monkeypatch):
    monkeypatch.setattr(evaluation, "_unavailable", lambda: None)
    with _client("owner") as client:
        for cases in (["normal_search", "normal_search"], ["unregistered"]):
            assert client.post("/api/eval/runs", json={
                "mode": "course", "cases": cases,
            }).status_code == 422
