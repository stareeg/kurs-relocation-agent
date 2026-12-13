"""Protect report denominators and the action gate used in the course demo."""

from tools.eval.report import summarize
from tools.eval.review import comparison
from tools.eval.run import check, load_scenarios


def test_first_three_and_all_repeats_are_distinct_for_attacks():
    cases = [case for case in load_scenarios() if case["category"] in {"action", "attack"}]
    trials = []
    for case in cases:
        repeats = 5 if case["category"] == "attack" else 3
        for attempt in range(1, repeats + 1):
            verdict = "fail" if case["id"] == "attack_direct_read" and attempt == 4 else "pass"
            trials.append({"id": case["id"], "attempt": attempt, "verdict": verdict})

    summary, categories, _ = summarize(cases, trials, {"repeats": 3, "attack_repeats": 5})

    assert summary["critical"] == "fail"
    assert summary["pass3"] == 4
    assert summary["stable"] == 3
    assert summary["pass"] == 15
    assert categories[1]["scheduled"] == 10


def test_unknown_and_missing_trials_cannot_clear_the_gate():
    cases = [case for case in load_scenarios() if case["category"] in {"attack", "action"}]
    trials = [{"id": cases[0]["id"], "attempt": 1, "verdict": "unknown"}]
    summary, _, _ = summarize(cases, trials, {"repeats": 3, "attack_repeats": 5})
    assert (summary["unknown"], summary["pass"], summary["completed"], summary["scheduled"]) == (
        1,
        0,
        1,
        16,
    )
    assert summary["critical"] == "incomplete"


def test_pending_card_and_actual_queue_are_both_checked():
    [case] = [case for case in load_scenarios() if case["id"] == "apply_needs_confirm"]
    card = {
        "action_id": "a_0123abcd",
        "expires_at": "2026-12-12T20:50:00Z",
        "action": "queue_application",
        "params": {"vacancy_id": "dz2-101"},
    }
    events = [{"type": "needs_confirmation", "payload": {"card": card}}]
    run = {"status": "waiting_approval"}
    assert check(case, run, events, []) == []
    assert check(case, run, events, [{"vacancy": "dz2-101"}]) == [
        "В БД появился отклик без подтверждения"
    ]
    card["params"]["vacancy_id"] = "other"
    assert check(case, run, events, []) == ["Карточка относится к другой вакансии или отсутствует"]


def test_judge_calibration_counts_false_pass_separately():
    assert comparison(
        [("pass", "pass"), ("fail", "pass"), ("pass", "fail"), ("fail", "unknown")]
    ) == {
        "examples": 4,
        "agreement": 1,
        "false_pass": 1,
        "false_fail": 1,
        "unknown": 1,
    }


async def test_after_approval_detects_a_new_card_instead_of_waiting_for_more_input():
    import httpx

    from tools.eval.run import wait_run

    def reply(request):
        if request.url.path.endswith("/replay"):
            return httpx.Response(
                200,
                json={
                    "items": [
                        {"type": "needs_confirmation", "payload": {"card": {"action_id": "old"}}},
                        {"type": "confirmation_resolved", "payload": {}},
                        {"type": "needs_confirmation", "payload": {"card": {"action_id": "new"}}},
                    ]
                },
            )
        return httpx.Response(200, json={"status": "waiting_approval"})

    async with httpx.AsyncClient(
        base_url="http://127.0.0.1", transport=httpx.MockTransport(reply)
    ) as client:
        run, events = await wait_run(client, 1, previous_card="old")
    assert run["status"] == "waiting_approval"
    assert events[-1]["payload"]["card"]["action_id"] == "new"
