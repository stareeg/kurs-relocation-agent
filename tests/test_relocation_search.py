"""База знаний по странам (K-1): поиск без сети — BM25, векторы, гибрид, реранк и версии QA.

Фрагменты — короткие «статьи» про визы и налоги на русском и английском; эмбеддинги —
детерминированный мешок слов из теста (одна функция для фрагментов и запросов), поэтому
dense-поиск проверяется без провайдера. Версии ассистентов идут через `FakeLlm`.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import struct
from pathlib import Path
from typing import Any

import pytest

from core.domains.relocation import qa, search
from core.domains.relocation.bm25 import BM25Index, stem, tokenize
from core.domains.relocation.chunks import CHUNKS_PATH, Fragment, load_chunks
from core.domains.relocation.search import KnowledgeBase, country_code
from core.domains.relocation.vectors import META_PATH, VECTORS_PATH, VectorIndex
from core.kernel.errors import InvalidInput, NotFound
from tests.fakes import FakeLlm, use_fake_llm

DIM = 64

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
        (
            "Разрешение на работу иностранцу выдаётся на срок до одного года и может быть "
            "продлено не более чем на один год."
        ),
    ),
    Fragment(
        "kz-2",
        "Налоговый кодекс РК",
        "kz",
        "tax",
        "ru",
        300,
        301,
        "Статья 684",
        (
            "Индивидуальный предприниматель применяет специальный налоговый режим на основе "
            "упрощённой декларации с доходом не более 50 миллионов тенге."
        ),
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
        (
            "A work permit is valid for a period not exceeding two years and may be "
            "renewed for a similar period."
        ),
    ),
    Fragment(
        "ae-2",
        "Federal Decree-Law No. 47 of 2022",
        "ae",
        "tax",
        "en",
        22,
        23,
        "Article 3",
        ("Corporate tax is imposed on taxable income at the rate of 9 per cent."),
    ),
    Fragment(
        "rs-1",
        "Law on Foreigners",
        "rs",
        "residence",
        "en",
        40,
        41,
        "Article 45",
        ("A temporary residence permit is issued for a period of up to three years."),
    ),
    Fragment(
        "kz-3",
        "Трудовой кодекс РК",
        "kz",
        "labour",
        "ru",
        90,
        90,
        "Статья 121",
        ("Отпуск работника составляет не менее двадц четырёх календарных дней."),
    ),
]


def bag_of_words(text: str) -> list[float]:
    """Детерминированный «эмбеддинг»: мешок слов в 64 измерения (hash слова → индекс)."""
    vector = [0.0] * DIM
    for token in tokenize(text):
        index = int(hashlib.sha256(token.encode()).hexdigest(), 16) % DIM
        vector[index] += 1.0
    return vector


async def fake_embedder(texts: Any) -> list[list[float]]:
    return [bag_of_words(text) for text in texts]


async def fake_reranker(query: str, documents: list[str]) -> list[float]:
    """Реранкер-заглушка: 1 — документ разделяет со словами запроса, иначе 0.1."""
    query_tokens = set(tokenize(query))
    return [1.0 if query_tokens & set(tokenize(doc)) else 0.1 for doc in documents]


@pytest.fixture
def kb(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> KnowledgeBase:
    chunks = tmp_path / "chunks.jsonl.gz"
    with gzip.open(chunks, "wt", encoding="utf-8") as handle:
        handle.write("\n".join(json.dumps(f.as_dict(), ensure_ascii=False) for f in FRAGMENTS) + "\n")
    vectors = tmp_path / "embeddings.f16.gz"
    with gzip.open(vectors, "wb") as handle:
        handle.write(b"".join(struct.pack(f"<{DIM}e", *bag_of_words(f.text)) for f in FRAGMENTS))
    meta = tmp_path / "embeddings.json"
    meta.write_text(json.dumps({"model": "test", "dim": DIM, "ids": [f.id for f in FRAGMENTS]}))
    monkeypatch.setattr(search, "CHUNKS_PATH", chunks)
    monkeypatch.setattr(search, "VECTORS_PATH", vectors)
    monkeypatch.setattr(search, "META_PATH", meta)
    return KnowledgeBase.load(chunks_path=chunks, vectors_path=vectors, meta_path=meta)


# ------------------------------------------------------------------- нормализация и BM25


def test_stem_unites_russian_forms_and_english_plurals() -> None:
    assert stem("налога") == stem("налоги") == stem("налог")
    assert stem("трудового") == stem("трудовые") == "трудов"
    assert stem("permits") == stem("permit") == "permit"
    assert stem("статья") == stem("статье") == stem("статьям")


def test_tokenize_drops_stopwords_and_digits_kept() -> None:
    tokens = tokenize("Разрешение на работу по закону №33 от 2021 года")
    assert "на" not in tokens and "по" not in tokens
    assert "33" in tokens and "разрешен" in tokens


def test_bm25_ranks_relevant_document_first_and_filters() -> None:
    index = BM25Index([tokenize(f.text) for f in FRAGMENTS])
    hits = index.search("разрешение на работу иностранцу срок", top_k=3)
    assert hits[0][0] == 0
    assert index.search("разрешение на работу", top_k=5, allowed={3, 4}) == []


def test_country_code_accepts_names_and_rejects_unknown() -> None:
    assert country_code("Казахстан") == "kz"
    assert country_code(" UAE ") == "ae"
    assert country_code(None) is None
    with pytest.raises(InvalidInput):
        country_code("Атлантида")


# ------------------------------------------------------------------- поиск по базе


async def test_bm25_mode_finds_russian_article(kb: KnowledgeBase) -> None:
    hits = await kb.search("срок разрешения на работу иностранцу", mode="bm25", top_k=2)
    assert hits[0].fragment.id == "kz-1"
    assert hits[0].source == "bm25"
    assert all(hit.fragment.country == "kz" for hit in hits)


async def test_dense_mode_uses_embedder_and_country_filter(kb: KnowledgeBase) -> None:
    seen: list[list[str]] = []

    async def spy(texts: list[str]) -> list[list[float]]:
        seen.append(list(texts))
        return [bag_of_words(text) for text in texts]

    hits = await kb.search("work permit renewal period", mode="dense", top_k=1, embedder=spy)
    assert seen == [["work permit renewal period"]]
    assert hits[0].fragment.id == "ae-1"
    hits = await kb.search(
        "temporary residence permit", mode="dense", top_k=3, embedder=fake_embedder, country="rs"
    )
    assert [hit.fragment.id for hit in hits] == ["rs-1"]


async def test_dense_without_embedder_is_not_found(kb: KnowledgeBase) -> None:
    with pytest.raises(NotFound):
        await kb.search("work permit", mode="dense", top_k=3)


async def test_hybrid_fuses_both_and_rerank_reorders(kb: KnowledgeBase) -> None:
    hits = await kb.search(
        "налог индивидуального предпринимателя", mode="hybrid", top_k=3, embedder=fake_embedder
    )
    assert {hit.source for hit in hits} <= {"hybrid", "bm25", "dense"}
    assert hits[0].fragment.id == "kz-2"
    reranked = await kb.search(
        "налог индивидуального предпринимателя",
        mode="hybrid",
        top_k=3,
        embedder=fake_embedder,
        reranker=fake_reranker,
    )
    assert reranked[0].source == "rerank"
    assert reranked[0].fragment.id == "kz-2"
    assert reranked[0].score >= reranked[-1].score


async def test_empty_query_and_unknown_mode_rejected(kb: KnowledgeBase) -> None:
    with pytest.raises(InvalidInput):
        await kb.search("   ", mode="bm25", top_k=3)
    with pytest.raises(InvalidInput):
        await kb.search("вопрос", mode="magic", top_k=3)


def test_load_without_chunks_is_not_found(tmp_path: Path) -> None:
    with pytest.raises(NotFound):
        KnowledgeBase.load(
            chunks_path=tmp_path / "missing.jsonl",
            vectors_path=tmp_path / "v.f16",
            meta_path=tmp_path / "m.json",
        )


def test_vector_index_rejects_inconsistent_files(tmp_path: Path) -> None:
    meta = tmp_path / "m.json"
    meta.write_text(json.dumps({"model": "test", "dim": 2, "ids": ["a"]}))
    vectors = tmp_path / "v.f16.gz"
    with gzip.open(vectors, "wb") as handle:
        handle.write(struct.pack("<3e", 1.0, 0.0, 0.5))
    with pytest.raises(ValueError):
        VectorIndex.load(vectors, meta)


# ------------------------------------------------------------------- версии ассистентов


def test_refusal_and_citations(kb: KnowledgeBase, monkeypatch: pytest.MonkeyPatch) -> None:
    assert qa.is_refusal("Я не знаю: в документах нет ответа.")
    assert not qa.is_refusal("Разрешение выдаётся на год.")
    hits = kb.bm25.search("срок разрешения на работу", top_k=1)
    found = search.Hit(kb.fragments[hits[0][0]], 1.0, "bm25")
    monkeypatch.setattr(qa, "source_index", lambda: {
        (found.fragment.country, found.fragment.doc): {
            "url": "https://example.com/law.pdf", "fetched_at": "2026-12-02",
        },
    })
    text = "Разрешение на год: «выдаётся на срок до одного года». Чужая: «такой цитаты нет нигде»."
    citations = qa._citations(text, [found])
    assert [c.found for c in citations] == [True, False]
    assert citations[0].doc == "Трудовой кодекс РК" and citations[0].page_start == 12
    assert citations[0].source_url == "https://example.com/law.pdf"
    assert citations[0].source_fetched_at == "2026-12-02"
    assert citations[1].source_url is None


async def test_baseline_answers_without_kb(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    llm = FakeLlm(text="Я не знаю точную ставку.")
    use_fake_llm(monkeypatch, llm)

    async def no_kb() -> KnowledgeBase:
        pytest.fail("бейзлайн не должен читать базу")

    monkeypatch.setattr(qa, "aget_kb", no_kb)
    answer = await qa.answer("Какая ставка налога в Черногории?", "b0")
    assert answer.refused and answer.retrieved == []
    assert llm.features == ["kb_no_rag"]
    assert llm.calls[0]["tier_override"] is None


async def test_bm25_assistant_answers_with_citations(
    kb: KnowledgeBase, monkeypatch: pytest.MonkeyPatch
) -> None:
    def reply(feature: str, **kwargs: Any) -> str:
        assert feature == "kb_answer"
        assert "Трудовой кодекс РК, стр. 12" in kwargs["user"]
        return "На год «выдаётся на срок до одного года»."

    use_fake_llm(monkeypatch, FakeLlm(on_complete=reply))
    answer = await qa.answer("На какой срок выдают разрешение на работу иностранцу?", "a1", kb=kb)
    assert answer.citations[0].found and answer.citations[0].page_start == 12
    assert not answer.refused and answer.trace[0].step == "search"
    assert [c["id"] for c in answer.retrieved][0] == "kz-1"


async def test_self_check_reruns_on_invented_quote(
    kb: KnowledgeBase, monkeypatch: pytest.MonkeyPatch
) -> None:
    texts = [
        "В ответе есть выдуманная цитата «этой цитаты нет ни в одном документе».",
        "Проверено.",
    ]
    use_fake_llm(monkeypatch, FakeLlm(texts=texts))
    answer = await qa.answer("На какой срок выдают разрешение на работу?", "a1", kb=kb)
    assert answer.text == "Проверено."
    assert any(step.step == "self_check" for step in answer.trace)


async def test_crag_refuses_when_nothing_relevant(
    kb: KnowledgeBase, monkeypatch: pytest.MonkeyPatch
) -> None:
    def verdict(feature: str, *, schema: type, **kwargs: Any) -> Any:
        return schema(verdict="irrelevant", reason="не о том")

    use_fake_llm(monkeypatch, FakeLlm(result=None, on_structured=verdict, text="налог ставка"))
    answer = await qa.answer(
        "Сколько стоит недвижимость в Алматы?",
        "a4",
        kb=kb,
        embedder=fake_embedder,
        reranker=fake_reranker,
    )
    assert answer.refused
    steps = [step.step for step in answer.trace]
    assert "evaluate" in steps and "rewrite" in steps


async def test_hyde_searches_by_hypothesis(
    kb: KnowledgeBase, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[dict[str, Any]] = []

    def reply(feature: str, **kwargs: Any) -> str:
        calls.append({"feature": feature, **kwargs})
        if feature == "kb_hypothesis":
            return "A work permit is valid and may be renewed."
        return "Two years."

    async def neutral_reranker(query: str, documents: list[str]) -> list[float]:
        return [0.5] * len(documents)

    use_fake_llm(monkeypatch, FakeLlm(on_complete=reply))
    answer = await qa.answer(
        "На сколько лет дают разрешение на работу в ОАЭ?",
        "a5",
        kb=kb,
        embedder=fake_embedder,
        reranker=neutral_reranker,
    )
    assert answer.retrieved[0]["id"] == "ae-1"
    assert calls[0]["feature"] == "kb_hypothesis"
    assert "A work permit is valid" in answer.trace[0].detail


async def test_unknown_assistant_and_empty_question(kb: KnowledgeBase) -> None:
    with pytest.raises(ValueError):
        await qa.answer("Вопрос", "zzz", kb=kb)
    with pytest.raises(ValueError):
        await qa.answer("  ", "a1", kb=kb)


def test_assistant_catalog_covers_plan() -> None:
    assert set(qa.ASSISTANTS) == {"b0", "b1", "a1", "a2", "a3", "a4", "a5"}
    assert qa.ASSISTANTS["b1"].tier_override == "reserve"
    assert {opt["id"] for opt in qa.assistant_options()} == set(qa.ASSISTANTS)


# ------------------------------------------------------------------- реальная база (K-1)


SMOKE_QUESTIONS = [
    (
        "На какой срок выдаётся разрешение трудовому иммигранту в Казахстане?",
        "kz",
        "kz-migration_law-0079",
    ),
    ("Какой срок разрешения на работу иностранца в Казахстане?", "kz", "kz-migration_law-0079"),
    (
        "В какой валюте можно открывать счета в банках Казахстана?",
        "kz",
        "kz-currency_regulation_law-0018",
    ),
    ("Какая ставка налога на доходы физических лиц в Армении?", "am", "am-tax_code-0349"),
    ("На сколько дней отпуск работника в Узбекистане?", "uz", "uz-labour_code-0230"),
    (
        "Какие налоги платит индивидуальный предприниматель в Узбекистане?",
        "uz",
        "uz-tax_code-0634",
    ),
]
"""Критерий готовности K-1 из PLAN.md: ручные вопросы → нужная статья в top-5 (BM25, без сети)."""


@pytest.mark.skipif(not CHUNKS_PATH.is_file(), reason="база знаний не собрана")
async def test_real_knowledge_base_answers_hand_questions() -> None:
    kb = KnowledgeBase.load()
    assert len(kb) > 1000, "база знаний пустая или неполная"
    hits = 0
    for question, country, expected in SMOKE_QUESTIONS:
        found = await kb.search(question, mode="bm25", top_k=5, country=country)
        if expected in {hit.fragment.id for hit in found}:
            hits += 1
    assert hits >= 5, f"нужная статья в top-5 только у {hits} из {len(SMOKE_QUESTIONS)} вопросов"


@pytest.mark.skipif(not CHUNKS_PATH.is_file(), reason="база знаний не собрана")
def test_real_knowledge_base_fragments_have_addresses() -> None:
    chunks = load_chunks()
    assert all(fragment.doc and fragment.page_start > 0 for fragment in chunks)
    assert {fragment.country for fragment in chunks} >= {"kz", "uz", "am", "ae", "ge"}
    assert len({fragment.id for fragment in chunks}) == len(chunks)


@pytest.mark.skipif(not CHUNKS_PATH.is_file(), reason="база знаний не собрана")
def test_vector_index_matches_chunks() -> None:
    if not VECTORS_PATH.is_file() or not META_PATH.is_file():
        pytest.skip("индекс эмбеддингов не собран")
    index = VectorIndex.load()
    ids = {fragment.id for fragment in load_chunks()}
    assert set(index.ids) == ids
