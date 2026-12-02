"""Плотный поиск по базе знаний: косинус между эмбеддингом запроса и эмбеддингами фрагментов.

Эмбеддинги фрагментов считаются один раз (`qa_bench/build_index.py`, модель — OpenRouter
`MODEL_EMBEDDING`, по умолчанию `baai/bge-m3`) и лежат рядом с `chunks.jsonl`: float16
little-endian в `embeddings.f16.gz` и порядок id в `embeddings.json`. Без numpy: числа читаются
в `array`, векторы нормированы, так что похожесть — скалярное произведение (`math.sumprod`).

Саму модель запроса домен не знает: `Embedder` и `Reranker` — протоколы, реализацию
(OpenRouter) подставляет слой приложения.
"""

from __future__ import annotations

import gzip
import heapq
import json
import math
import struct
from array import array
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Protocol

from core.domains.relocation.chunks import DATA_DIR

VECTORS_PATH = DATA_DIR / "embeddings.f16.gz"
META_PATH = DATA_DIR / "embeddings.json"


class Embedder(Protocol):
    """Эмбеддинги текстов: порядок ответа совпадает с порядком входа."""

    async def __call__(self, texts: Sequence[str]) -> list[list[float]]: ...


class Reranker(Protocol):
    """Оценки релевантности документов запросу (0–1), по одному на документ."""

    async def __call__(self, query: str, documents: Sequence[str]) -> list[float]: ...


def normalize(vector: Sequence[float]) -> list[float]:
    norm = math.sqrt(math.sumprod(vector, vector))
    if norm <= 0.0:
        return list(vector)
    return [value / norm for value in vector]


def _dot(left: array, right: array) -> float:
    return math.sumprod(left, right)


class VectorIndex:
    """Нормированные векторы фрагментов (float32 в памяти); `ids[i]` — id строки `i`."""

    def __init__(self, ids: list[str], rows: list[list[float]]) -> None:
        if len(ids) != len(rows):
            raise ValueError(f"индекс эмбеддингов битый: {len(ids)} id против {len(rows)} векторов")
        self.ids = ids
        self.rows = [array("f", normalize(row)) for row in rows]

    @classmethod
    def load(
        cls,
        vectors_path: Path | None = None,
        meta_path: Path | None = None,
    ) -> VectorIndex:
        meta: dict[str, Any] = json.loads((meta_path or META_PATH).read_text(encoding="utf-8"))
        dim = int(meta["dim"])
        ids = [str(item) for item in meta["ids"]]
        with gzip.open(vectors_path or VECTORS_PATH, "rb") as handle:
            raw = handle.read()
        if len(raw) != len(ids) * dim * 2:
            raise ValueError(f"индекс эмбеддингов битый: {len(raw)} байт против {len(ids)}×{dim}×2")
        # float16 на диске (вдвое легче float32 в git), float32 в памяти; `array` не умеет
        # half — читаем строку за строкой через struct.
        rows = [
            list(struct.unpack_from(f"<{dim}e", raw, offset * 2))
            for offset in range(0, len(ids) * dim, dim)
        ]
        return cls(ids, rows)

    def search(
        self,
        query_vector: Sequence[float],
        *,
        top_k: int,
        allowed: set[int] | None = None,
    ) -> list[tuple[int, float]]:
        """Топ-k строк индекса по косинусу; возвращаются позиции в `self.ids`."""
        needle = array("f", normalize(query_vector))
        candidates = (
            (row_id, _dot(row, needle))
            for row_id, row in enumerate(self.rows)
            if allowed is None or row_id in allowed
        )
        best = heapq.nsmallest(top_k, candidates, key=lambda item: (-item[1], item[0]))
        return [(row_id, max(score, 0.0)) for row_id, score in best]


__all__ = ["META_PATH", "VECTORS_PATH", "Embedder", "Reranker", "VectorIndex", "normalize"]
