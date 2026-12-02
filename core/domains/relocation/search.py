"""Поиск по базе знаний: BM25, плотный, гибрид (RRF) и реранк.

Одна точка для трёх потребителей: инструмента агента `search_country_facts`, раздела
«База знаний» (`/api/qa`) и бенчмарка (`qa_bench/`) — бенч меряет тот же код, что работает
на стенде.

Режимы поиска (`mode`): `bm25` — только слова, `dense` — только эмбеддинги, `hybrid` — обе
выдачи, слитые Reciprocal Rank Fusion. Поверх любого режима можно включить реранк: он
переставляет кандидатов по релевантности, оценки кандидатов становятся оценками реранкера.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from core.domains.relocation.bm25 import BM25Index, tokenize
from core.domains.relocation.chunks import CHUNKS_PATH, Fragment, load_chunks
from core.domains.relocation.vectors import META_PATH, VECTORS_PATH, Embedder, Reranker, VectorIndex
from core.kernel.errors import InvalidInput, NotFound

MODES = ("bm25", "dense", "hybrid")
RRF_K = 60
"""Константа сглаживания RRF: вклад позиции i — 1 / (RRF_K + i), стандартный выбор."""
DEFAULT_CANDIDATES = 20
"""Сколько кандидатов набирает каждый поиск перед реранком и срезкой до top_k."""

COUNTRY_ALIASES: dict[str, str] = {
    "ae": "ae",
    "uae": "ae",
    "u.a.e": "ae",
    "оаэ": "ae",
    "am": "am",
    "ам": "am",
    "arm": "am",
    "armenia": "am",
    "армения": "am",
    "ge": "ge",
    "georgia": "ge",
    "грузия": "ge",
    "kz": "kz",
    "kazakhstan": "kz",
    "казахстан": "kz",
    "rs": "rs",
    "serbia": "rs",
    "сербия": "rs",
    "uz": "uz",
    "uzbekistan": "uz",
    "узбекистан": "uz",
}
"""Как человек или модель называет страну → код в `chunks.jsonl`."""


def country_code(name: str | None) -> str | None:
    """Нормализовать название страны; неизвестная — ошибка ввода, а не «по всем странам»."""
    if not name or not name.strip():
        return None
    key = name.strip().lower().rstrip(".")
    code = COUNTRY_ALIASES.get(key)
    if code is None:
        known = ", ".join(sorted(set(COUNTRY_ALIASES.values())))
        raise InvalidInput(f"Не знаю страну «{name.strip()}». В базе: {known}.")
    return code


@dataclass(frozen=True, slots=True)
class Hit:
    """Найденный фрагмент с оценкой и тем, откуда он пришёл."""

    fragment: Fragment
    score: float
    source: str

    def as_dict(self) -> dict[str, Any]:
        return {
            **self.fragment.as_dict(),
            "score": round(self.score, 4),
            "source": self.source,
        }


class KnowledgeBase:
    """Фрагменты + индексы. BM25 строится по фрагментам при загрузке, векторы — из файлов."""

    def __init__(self, fragments: list[Fragment], vectors: VectorIndex | None = None) -> None:
        self.fragments = fragments
        self.by_id = {fragment.id: index for index, fragment in enumerate(fragments)}
        self.bm25 = BM25Index(
            [tokenize(fragment.text + " " + fragment.title) for fragment in fragments]
        )
        self.vectors = vectors
        # Строка векторного индекса → номер фрагмента: порядок мог разойтись с chunks.jsonl.
        self._row_to_fragment: list[int] = []
        if vectors is not None:
            missing = [row_id for row_id in vectors.ids if row_id not in self.by_id]
            if missing:
                raise ValueError(
                    f"индекс эмбеддингов не соответствует chunks.jsonl: нет id {missing[:3]}"
                )
            self._row_to_fragment = [self.by_id[row_id] for row_id in vectors.ids]
        self._country_rows: dict[str, set[int]] = {}
        for index, fragment in enumerate(fragments):
            if fragment.country:
                self._country_rows.setdefault(fragment.country, set()).add(index)

    @classmethod
    def load(
        cls,
        *,
        chunks_path: Path | None = None,
        vectors_path: Path | None = None,
        meta_path: Path | None = None,
    ) -> KnowledgeBase:
        source = chunks_path or CHUNKS_PATH
        if not source.is_file():
            raise NotFound(f"База знаний не собрана: нет файла {source.name}")
        vectors: VectorIndex | None = None
        if (vectors_path or VECTORS_PATH).is_file() and (meta_path or META_PATH).is_file():
            vectors = VectorIndex.load(vectors_path, meta_path)
        return cls(load_chunks(source), vectors)

    def __len__(self) -> int:
        return len(self.fragments)

    def _allowed(self, country: str | None) -> set[int] | None:
        if country is None:
            return None
        return self._country_rows.get(country, set())

    def _bm25_hits(self, query: str, limit: int, allowed: set[int] | None) -> list[Hit]:
        return [
            Hit(self.fragments[index], score, "bm25")
            for index, score in self.bm25.search(query, top_k=limit, allowed=allowed)
        ]

    async def _dense_hits(
        self,
        query: str,
        limit: int,
        allowed: set[int] | None,
        embedder: Embedder | None,
    ) -> list[Hit]:
        if self.vectors is None:
            raise NotFound("Плотный поиск недоступен: индекс эмбеддингов не собран")
        if embedder is None:
            raise NotFound("Плотный поиск недоступен: нет провайдера эмбеддингов")
        vector = (await embedder([query]))[0]
        allowed_rows = (
            None
            if allowed is None
            else {row for row, frag in enumerate(self._row_to_fragment) if frag in allowed}
        )
        # Скан векторов — чистый CPU (сотни миллисекунд на 5 тыс. фрагментов): в поток, чтобы
        # не останавливать event loop API.
        rows = await asyncio.to_thread(
            self.vectors.search, vector, top_k=limit, allowed=allowed_rows
        )
        return [
            Hit(self.fragments[self._row_to_fragment[row]], score, "dense") for row, score in rows
        ]

    async def search(
        self,
        query: str,
        *,
        mode: str = "hybrid",
        top_k: int = 5,
        country: str | None = None,
        embedder: Embedder | None = None,
        reranker: Reranker | None = None,
        candidates: int = DEFAULT_CANDIDATES,
        rerank_query: str | None = None,
    ) -> list[Hit]:
        """Найти `top_k` фрагментов по вопросу.

        `country` — код или название страны (`country_code`); `embedder` нужен для режимов с
        плотным поиском, `reranker` — необязательная перестановка кандидатов. `rerank_query` —
        вопрос человека, когда сам запрос не он (HyDE ищет по гипотетическому ответу).
        """
        if mode not in MODES:
            raise InvalidInput(f"Неизвестный режим поиска «{mode}». Известные: {', '.join(MODES)}.")
        if not query.strip():
            raise InvalidInput("Запрос пустой: задайте вопрос или ключевые слова.")
        code = country_code(country)
        allowed = self._allowed(code)

        lexical: list[Hit] = []
        semantic: list[Hit] = []
        if mode in ("bm25", "hybrid"):
            lexical = self._bm25_hits(query, candidates, allowed)
        if mode in ("dense", "hybrid"):
            semantic = await self._dense_hits(query, candidates, allowed, embedder)
        if mode == "bm25":
            hits = lexical
        elif mode == "dense":
            hits = semantic
        else:
            hits = _rrf(lexical, semantic)

        if reranker is not None and hits:
            scores = await reranker(rerank_query or query, [hit.fragment.text for hit in hits])
            hits = sorted(
                (
                    Hit(hit.fragment, float(score), "rerank")
                    for hit, score in zip(hits, scores, strict=True)
                ),
                key=lambda hit: -hit.score,
            )
        return hits[:top_k]


def _rrf(lexical: list[Hit], semantic: list[Hit]) -> list[Hit]:
    """Слить две выдачи: оценка фрагмента — сумма 1 / (RRF_K + позиция) по обеим выдачам."""
    fused: dict[str, float] = {}
    for ranking in (lexical, semantic):
        for position, hit in enumerate(ranking):
            fused[hit.fragment.id] = fused.get(hit.fragment.id, 0.0) + 1.0 / (RRF_K + position + 1)
    order = sorted(fused.items(), key=lambda item: (-item[1], item[0]))
    by_id = {hit.fragment.id: hit.fragment for hit in lexical + semantic}
    return [Hit(by_id[fragment_id], score, "hybrid") for fragment_id, score in order]


_default: KnowledgeBase | None = None
_lock: asyncio.Lock | None = None


def get_kb() -> KnowledgeBase:
    """База знаний процесса, уже загруженная; нет — загрузить синхронно (скрипты, тесты)."""
    global _default
    if _default is None:
        _default = KnowledgeBase.load()
    return _default


async def aget_kb() -> KnowledgeBase:
    """То же для API и агента: загрузка и индекс BM25 (~4 с) — в потоке, один раз на процесс."""
    global _default, _lock
    if _default is not None:
        return _default
    if _lock is None:
        _lock = asyncio.Lock()
    async with _lock:
        if _default is None:
            _default = await asyncio.to_thread(KnowledgeBase.load)
    return _default


def reset_kb() -> None:
    """Сбросить кэш (тесты и пересборка индекса в том же процессе)."""
    global _default
    _default = None


__all__ = [
    "COUNTRY_ALIASES",
    "DEFAULT_CANDIDATES",
    "Hit",
    "KnowledgeBase",
    "MODES",
    "RRF_K",
    "aget_kb",
    "country_code",
    "get_kb",
    "reset_kb",
]
