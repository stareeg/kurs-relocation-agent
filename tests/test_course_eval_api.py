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
        assert client.get("/api/eval/datasets").status_code == 403
        assert client.get("/api/eval/datasets/course/file").status_code == 403
        assert client.post("/api/eval/datasets", files={"file": ("new.yaml", b"scenarios: []")}).status_code == 403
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


def test_dataset_template_is_downloadable_and_can_be_reuploaded():
    from tools.eval.datasets import load_upload
    from tools.eval.run import load_scenarios

    with _client("owner") as client:
        response = client.get("/api/eval/datasets/course/file")
    assert response.status_code == 200
    assert response.headers["content-disposition"].endswith('eval-course.yaml"')
    baseline = load_scenarios()
    fixtures = {name for case in baseline for name in case.get("fixtures", [])}
    cases = load_upload(response.content, "yaml", fixtures)
    assert [case["id"] for case in cases] == [case["id"] for case in baseline]


def test_upload_requires_a_runnable_dataset():
    with _client("owner") as client:
        for source in (b"scenarios: []", b"x: &anchor [1]\nscenarios: *anchor"):
            upload = client.post("/api/eval/datasets", files={"file": ("new.yaml", source)})
            assert upload.status_code == 422
