"""Инструмент агента `search_country_facts` (K-1) на фиксированной базе знаний.

База — три короткие «статьи», провайдер эмбеддингов подменён, поэтому тесты живут в CI без
сети. Проверяем контракт результата: фрагменты с адресом цитаты, ключ `evidence` для судьи,
ошибки как данные и запасной поиск по словам при сбое эмбеддингов.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import struct
from collections.abc import Sequence
from pathlib import Path

import pytest

from core.app.agent.contracts import ToolContext
from core.app.agent.toolkit import execute_tool
from core.app.agent.tools import TOOLS, StepRecorder, tool_brief
from core.domains.relocation.bm25 import tokenize
from core.domains.relocation.chunks import Fragment
from core.domains.relocation.search import KnowledgeBase
from tests.test_agent_tools import call

DIM = 32

FRAGMENTS = [
    Fragment(
        "kz-1",
        "Трудовой кодекс РК",
        "kz",
        "labour",
        "ru",
        12,
        12,
        "Статья 26",
        "Разрешение на работу иностранцу выдаётся на срок до одного года.",
    ),
    Fragment(
        "kz-2",
        "Налоговый кодекс РК",
        "kz",
        "tax",
        "ru",
        300,
        300,
        "Статья 684",
        "Индивидуальный предприниматель применяет упрощённую декларацию.",
    ),
    Fragment(
        "ae-1",
        "Federal Decree-Law No. 33 of 2021",
        "ae",
        "labour",
        "en",
        14,
        15,
        "Article 8",
        "A work permit is valid for a period not exceeding two years.",
    ),
]


def _bag(text: str) -> list[float]:
    vector = [0.0] * DIM
    for token in tokenize(text):
        vector[int(hashlib.sha256(token.encode()).hexdigest(), 16) % DIM] += 1.0
    return vector


@pytest.fixture
def kb(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> KnowledgeBase:
    chunks = tmp_path / "chunks.jsonl.gz"
    with gzip.open(chunks, "wt", encoding="utf-8") as handle:
        handle.write("\n".join(json.dumps(f.as_dict(), ensure_ascii=False) for f in FRAGMENTS) + "\n")
    vectors = tmp_path / "embeddings.f16.gz"
    with gzip.open(vectors, "wb") as handle:
        handle.write(b"".join(struct.pack(f"<{DIM}e", *_bag(f.text)) for f in FRAGMENTS))
    meta = tmp_path / "embeddings.json"
    meta.write_text(json.dumps({"model": "test", "dim": DIM, "ids": [f.id for f in FRAGMENTS]}))

    async def embed(texts: Sequence[str]) -> list[list[float]]:
        return [_bag(text) for text in texts]

    async def rerank(query: str, documents: Sequence[str]) -> list[float]:
        return [0.5] * len(documents)

    base = KnowledgeBase.load(chunks_path=chunks, vectors_path=vectors, meta_path=meta)
    monkeypatch.setattr("core.app.agent.tools.aget_kb", _async(base))
    monkeypatch.setattr("core.app.agent.tools.embed_texts", embed)
    monkeypatch.setattr("core.app.agent.tools.rerank_scores", rerank)
    return base


def ctx() -> ToolContext:
    return ToolContext(account_id=1)


def _async(base: KnowledgeBase):
    """Асинхронная заглушка `aget_kb`: база уже загружена."""

    async def get() -> KnowledgeBase:
        return base

    return get


def _raise(loader):
    """Асинхронная заглушка `aget_kb`: загрузка падает ошибкой домена."""

    async def get() -> KnowledgeBase:
        return loader()

    return get


def kb_tool():
    return next(t for t in TOOLS if t.name == "search_country_facts")


def test_tool_is_in_catalog_and_named_in_vacancy_search() -> None:
    tool = kb_tool()
    assert tool.kind == "read" and tool.requires_confirmation is False
    assert tool.schema()["function"]["parameters"]["additionalProperties"] is False
    assert "search_country_facts" in next(
        t.description for t in TOOLS if t.name == "search_vacancies"
    )


async def test_returns_fragments_with_address_and_evidence(kb: KnowledgeBase) -> None:
    result, error, _ = await execute_tool(
        call(
            "search_country_facts",
            {"query": "срок разрешения на работу иностранцу", "country": "Казахстан"},
        ),
        ctx(),
    )
    assert error is None
    assert result["total"] >= 1 and result["mode"] == "hybrid"
    first = result["fragments"][0]
    assert first["doc"] == "Трудовой кодекс РК" and first["page_start"] == 12
    assert first["country"] == "kz" and "Разрешение на работу" in first["text"]
    assert [e["quote"] for e in result["evidence"]] == [f["text"] for f in result["fragments"]]
    assert "найдено" in tool_brief("search_country_facts", result)


async def test_recorder_harvests_evidence_and_no_vacancies(kb: KnowledgeBase) -> None:
    result, error, _ = await execute_tool(
        call(
            "search_country_facts",
            {"query": "упрощённая декларация индивидуального предпринимателя"},
        ),
        ctx(),
    )
    assert error is None
    recorder = StepRecorder("step-1", 0)
    recorder.record(kb_tool(), result, None)
    assert any("упрощённую декларацию" in quote for quote in recorder.evidence_quotes)
    assert recorder.vacancies == []
    assert recorder.summaries[0].startswith("search_country_facts:")


async def test_nothing_found_gives_hint_not_error(kb: KnowledgeBase) -> None:
    result, error, _ = await execute_tool(
        call("search_country_facts", {"query": "погодные условия в горах", "country": "RS"}),
        ctx(),
    )
    assert error is None
    assert result["total"] == 0 and result["fragments"] == [] and result["evidence"] == []
    assert "Переформулируй" in result["hint"]
    assert tool_brief("search_country_facts", result) == "в базе знаний ничего не найдено"


async def test_unknown_country_is_validation_error(kb: KnowledgeBase) -> None:
    result, error, _ = await execute_tool(
        call("search_country_facts", {"query": "разрешение на работу", "country": "Атлантида"}),
        ctx(),
    )
    assert error is not None and error.type == "validation"
    assert result["error"]["type"] == "validation"


async def test_embedding_failure_falls_back_to_words(
    kb: KnowledgeBase, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken(texts: Sequence[str]) -> list[list[float]]:
        raise RuntimeError("OpenRouter недоступен")

    monkeypatch.setattr("core.app.agent.tools.embed_texts", broken)
    result, error, _ = await execute_tool(
        call("search_country_facts", {"query": "срок разрешения на работу иностранцу"}),
        ctx(),
    )
    assert error is None
    assert result["mode"] == "bm25" and result["fragments"][0]["id"] == "kz-1"


async def test_missing_base_is_not_found(monkeypatch: pytest.MonkeyPatch) -> None:
    from core.kernel.errors import NotFound

    def missing() -> KnowledgeBase:
        raise NotFound("База знаний не собрана")

    monkeypatch.setattr("core.app.agent.tools.aget_kb", _raise(missing))
    result, error, _ = await execute_tool(
        call("search_country_facts", {"query": "разрешение на работу"}), ctx()
    )
    assert error is not None and error.type == "not_found"
    assert "База знаний не собрана" in error.message
