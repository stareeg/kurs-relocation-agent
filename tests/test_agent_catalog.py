import json

import pytest

from core.app.agent.catalog import catalog_tools, search_catalog, wants_catalog
from core.app.agent.contracts import ToolContext
from core.app.agent.tools import StepRecorder


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("часовой пояс города", "city_timezone"),
        ("официальные источники базы знаний и даты", "knowledge_sources"),
        ("сохраненные ограничения в памяти", "saved_facts"),
        ("языки и уровни из резюме", "resume_languages"),
        ("калькулятор зарплаты на руки", "calculate_net_pay"),
    ],
)
def test_catalog_ranks_function_by_goal(query, expected):
    assert search_catalog(query)[0].name == expected


def test_catalog_does_not_replace_reading_salary_expectations_from_profile():
    assert not wants_catalog("Какой минимум по оплате я указал в резюме?", "find_agent_tool")
    assert wants_catalog("Какие языки указаны в резюме?", "find_agent_tool")


async def test_catalog_calls_only_discovered_contracts_with_valid_arguments():
    recorder = StepRecorder("s1", 1)
    search, invoke = catalog_tools(ToolContext(), recorder)
    city = {"name": "city_timezone", "arguments": {"city": "Тбилиси"}}
    assert json.loads(await invoke.ainvoke(city))["error"]["type"] == "not_found"
    matches = json.loads(await search.ainvoke({"query": "часовой пояс города"}))["matches"]
    assert matches[0]["parameters"]["required"] == ["city"]
    invalid = json.loads(await invoke.ainvoke({**city, "arguments": {}}))
    assert invalid["error"]["type"] == "validation"
    assert json.loads(await invoke.ainvoke(city))["timezone"] == "Asia/Tbilisi"
    assert recorder.tools == ["find_agent_tool", "city_timezone", "city_timezone"]
