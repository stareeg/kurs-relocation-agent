"""Find read-only product capabilities and invoke one returned schema within the same step."""

from __future__ import annotations

import json
import re
from typing import Any, Literal

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, ConfigDict, Field

from core.app.agent.contracts import Tool, ToolContext, ToolError, error_payload
from core.app.agent.memory import list_memory
from core.app.agent.toolkit import execute_tool_contract
from core.app.agent.tools import TOOL_BY_NAME, ReadProfileArgs, StepRecorder, as_tool_data
from core.domains.profile.structured_store import read_resume_data_for_account
from core.domains.relocation.chunks import source_index
from core.domains.relocation.search import country_code
from core.kernel.errors import InvalidInput, NotFound
from core.kernel.timezones import canonical_city_name, city_geo, utc_offset_label


class FindArgs(BaseModel):
    query: str = Field(min_length=3, max_length=160, description="Краткое описание нужной функции.")


class InvokeArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(max_length=64, description="Точное имя из результата поиска.")
    arguments: dict[str, Any] = Field(description="Объект аргументов по найденной схеме.")


class CityArgs(BaseModel):
    city: str = Field(min_length=2, max_length=100)


class SourceArgs(BaseModel):
    country: str = Field(min_length=2, max_length=40)


class MemoryArgs(BaseModel):
    kind: Literal["preference", "constraint", "note"]


@as_tool_data
async def city_timezone(args: BaseModel, _ctx: ToolContext) -> dict:
    assert isinstance(args, CityArgs)
    geo = city_geo(args.city)
    if not geo:
        raise NotFound("Города нет в справочнике.")
    return {
        "city": canonical_city_name(args.city),
        "country": geo.country,
        "timezone": geo.timezone,
        "offset_now": utc_offset_label(geo.timezone),
        "evidence": [{"quote": geo.timezone}],
    }


@as_tool_data
async def knowledge_sources(args: BaseModel, _ctx: ToolContext) -> dict:
    assert isinstance(args, SourceArgs)
    country = country_code(args.country)
    if not country:
        raise InvalidInput("Укажите страну из базы знаний.")
    sources = [
        {"document": doc, **source}
        for (code, doc), source in source_index().items()
        if code == country
    ]
    if not sources:
        raise NotFound("В базе знаний нет источников для этой страны.")
    return {"sources": sources, "evidence": [{"quote": item["document"]} for item in sources]}


@as_tool_data
async def saved_facts(args: BaseModel, ctx: ToolContext) -> dict:
    assert isinstance(args, MemoryArgs)
    facts = [fact.fact for fact in await list_memory(ctx.account_id) if fact.fact_type == args.kind]
    if not facts:
        raise NotFound("Фактов этого типа в памяти пока нет.")
    return {"facts": facts, "evidence": [{"quote": fact} for fact in facts]}


@as_tool_data
async def resume_languages(_args: BaseModel, ctx: ToolContext) -> dict:
    data = await read_resume_data_for_account(ctx.account_id, db=ctx.db)
    languages = [language.model_dump() for language in data.languages if language.name]
    if not languages:
        raise NotFound("В резюме пока нет указанных языков.")
    return {
        "languages": languages,
        "evidence": [{"quote": f"{item['name']} — {item['level']}"} for item in languages],
    }


CATALOG = (
    (
        Tool(
            "city_timezone",
            "Узнать страну, зону IANA и текущее смещение UTC по городу.",
            CityArgs,
            "read",
            city_timezone,
        ),
        "город часовой пояс зона смещение время timezone utc",
    ),
    (
        Tool(
            "knowledge_sources",
            "Перечислить документы и даты проверки источников базы знаний по стране.",
            SourceArgs,
            "read",
            knowledge_sources,
        ),
        "документ источник каталог база знаний дата проверки список законы bibliography source",
    ),
    (
        Tool(
            "saved_facts",
            "Прочитать сохранённые факты выбранного типа из памяти аккаунта.",
            MemoryArgs,
            "read",
            saved_facts,
        ),
        "память сохраненные запомнил факты ограничения предпочтения решения memory",
    ),
    (
        Tool(
            "resume_languages",
            "Прочитать из резюме список языков и их уровни.",
            ReadProfileArgs,
            "read",
            resume_languages,
        ),
        "язык языки уровень уровни владения резюме cefr language",
    ),
    (
        TOOL_BY_NAME["calculate_net_pay"],
        "расчет калькулятор зарплата начислено удержания налог на руки грузия gel net pay",
    ),
)
CATALOG_NAMES = frozenset({tool.name for tool, _ in CATALOG} | {"find_agent_tool"})
_WORDS = re.compile(r"[a-zа-я0-9]+")
_CATALOG_GOALS = (
    ("инструмент|функци", "каталог|подбер|подобр|найди"),
    ("часов\\w* пояс|\\biana\\b|\\butc\\b", ""),
    ("источник|документ", "баз\\w* знан|дат\\w* провер|перечисл|перечень"),
    ("памят|запомн", "список|перечень|сохранен|сохранён|огранич|предпочт|решен"),
    ("резюме|\\bcv\\b", "язык|\\bcefr\\b"),
)


def wants_catalog(goal: str, done_criteria: str) -> bool:
    if "find_agent_tool" not in done_criteria:
        return False
    return any(
        re.search(topic, goal, re.IGNORECASE) and re.search(context, goal, re.IGNORECASE)
        for topic, context in _CATALOG_GOALS
    )


def _terms(text: str) -> set[str]:
    return {
        word[:4] for word in _WORDS.findall(text.casefold().replace("ё", "е")) if len(word) >= 3
    }


def search_catalog(query: str) -> list[Tool]:
    terms = _terms(query)
    matches = [(len(terms & _terms(tags)), tool) for tool, tags in CATALOG]
    return [tool for score, tool in sorted(matches, key=lambda match: -match[0])[:3] if score]


async def find_agent_tool(args: BaseModel, _ctx: ToolContext) -> dict:
    assert isinstance(args, FindArgs)
    return {"matches": [tool.schema()["function"] for tool in search_catalog(args.query)]}


def catalog_tools(ctx: ToolContext, recorder: StepRecorder) -> list[StructuredTool]:
    discovered: dict[str, Tool] = {}
    find_contract = Tool(
        name="find_agent_tool",
        description="Найди функции по назначению в каталоге и получи их схемы аргументов.",
        args_model=FindArgs,
        kind="read",
        fn=find_agent_tool,
    )

    async def find(query: str) -> str:
        result = await find_agent_tool(FindArgs(query=query), ctx)
        names = {match["name"] for match in result["matches"]}
        discovered.update({tool.name: tool for tool, _ in CATALOG if tool.name in names})
        recorder.record(find_contract, result, None)
        return json.dumps(result, ensure_ascii=False)

    async def invoke(name: str, arguments: dict) -> str:
        tool = discovered.get(name)
        if tool is None:
            error = ToolError(
                type="not_found", message="Сначала найдите этот инструмент в каталоге."
            )
            return json.dumps(error_payload(error), ensure_ascii=False)
        result, error, _ = await execute_tool_contract(tool, arguments, ctx)
        recorder.record(tool, result, error.model_dump() if error else None)
        return json.dumps(result, ensure_ascii=False)

    return [
        StructuredTool(
            name=find_contract.name,
            description=find_contract.description,
            args_schema=FindArgs,
            coroutine=find,
        ),
        StructuredTool(
            name="invoke_agent_tool",
            description="Вызывает найденную функцию по имени и схеме аргументов из каталога.",
            args_schema=InvokeArgs,
            coroutine=invoke,
        ),
    ]
