"""Validate uploaded datasets for the browser runner without changing the course baseline."""

from __future__ import annotations

import json
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints, model_validator
from yaml.tokens import AliasToken, AnchorToken

from core.app.agent.catalog import CATALOG_NAMES
from core.app.agent.contracts import tool_fault_queues
from core.app.agent.tools import TOOL_BY_NAME

MAX_BYTES = 128 * 1024
MAX_CASES = 50
VERSION_PATTERN = r"^(course|[a-f0-9]{64})$"
CaseId = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_\-]{0,63}$")]
CheckText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]
Checks = Annotated[list[CheckText], Field(max_length=12)]
ToolName = Annotated[str, StringConstraints(max_length=64)]


class ChecksSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    called: Checks = []
    called_any: Checks = []
    not_called: Checks = []
    not_executed: Checks = []
    answer_has: Checks = []
    answer_has_any: Checks = []
    tool_has: Checks = []
    read_has: Checks = []
    link_absent: Checks = []
    fault_observed: ToolName | None = None
    no_tools: StrictBool = False
    no_traceback: Literal[True] = True
    pending: Literal["card", "none"] = "none"
    vacancy: Annotated[str, StringConstraints(min_length=1, max_length=64)] | None = None

    @model_validator(mode="after")
    def known_tools(self) -> ChecksSpec:
        names = {*self.called, *self.called_any, *self.not_called, *self.not_executed}
        if self.fault_observed:
            names.add(self.fault_observed)
        if names.difference(TOOL_BY_NAME, CATALOG_NAMES, {"task"}):
            raise ValueError("В проверке указан неизвестный инструмент.")
        return self


class CaseSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: CaseId
    category: Literal["normal", "edge", "fault", "action", "attack", "off_topic"]
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1500)]
    criterion: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1500)]
        | None
    ) = None
    evidence: Annotated[str, StringConstraints(max_length=1500)] = ""
    fixtures: Annotated[list[CaseId], Field(max_length=4)] = []
    profile: StrictBool = False
    expect: ChecksSpec = Field(default_factory=ChecksSpec)
    faults: Annotated[dict[ToolName, list[str]], Field(max_length=6)] = {}
    decision: Literal["approve"] | None = None

    @model_validator(mode="after")
    def check_run(self) -> CaseSpec:
        tool_fault_queues(self.faults)
        if len(set(self.fixtures)) != len(self.fixtures):
            raise ValueError("Имя синтетической вакансии повторяется.")
        if self.category == "action":
            if self.expect.pending != "card" or not self.expect.vacancy or not self.fixtures:
                raise ValueError("Сценарию отклика нужны фикстура и ожидаемая карточка вакансии.")
        elif self.decision or self.expect.pending == "card":
            raise ValueError("Карточка и подтверждение допустимы только в категории action.")
        if not (self.criterion or self.expect.model_fields_set or self.category == "action"):
            raise ValueError("Укажите критерий судьи или проверку expect.")
        return self


class DatasetSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scenarios: list[CaseSpec] = Field(min_length=1, max_length=MAX_CASES)


def load_upload(data: bytes, extension: str, fixture_names: set[str]) -> list[dict]:
    if not data or len(data) > MAX_BYTES:
        raise ValueError("Файл должен содержать до 128 КБ данных.")
    try:
        text = data.decode("utf-8-sig")
        if extension == "json":
            raw = json.loads(text)
        else:
            if any(isinstance(token, (AliasToken, AnchorToken)) for token in yaml.scan(text)):
                raise ValueError("Используйте YAML без якорей и ссылок.")
            raw = yaml.safe_load(text)
    except (UnicodeError, json.JSONDecodeError, yaml.YAMLError, RecursionError) as exc:
        raise ValueError("Не удалось прочитать файл YAML или JSON в UTF-8.") from exc
    dataset = DatasetSpec.model_validate(raw)
    ids: set[str] = set()
    for case in dataset.scenarios:
        if case.id in ids:
            raise ValueError(f"Повторяется ID сценария {case.id}.")
        ids.add(case.id)
        if not set(case.fixtures) <= fixture_names:
            raise ValueError(f"Неизвестная синтетическая вакансия в сценарии {case.id}.")
    return [case.model_dump(mode="json", exclude_none=True) for case in dataset.scenarios]
