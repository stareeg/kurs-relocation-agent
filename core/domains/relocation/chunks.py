"""Фрагменты базы знаний: строки `data/chunks.jsonl.gz` в памяти.

Один фрагмент — статья закона (или окно текста, если закон без структуры) с адресом цитаты:
документ, страницы, страна, тема. Файл собирает `qa_bench/build_chunks.py` и коммитит вместе
с кодом: в образ он попадает через `COPY core/ core/` (deploy/Dockerfile).
"""

from __future__ import annotations

import gzip
import json
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parent / "data"
CHUNKS_PATH = DATA_DIR / "chunks.jsonl.gz"
SOURCES_PATH = DATA_DIR / "sources.json"
"""Фрагменты в gzip: 7 тысяч статей — 5 МБ в архиве против 17 МБ текстом (репозиторий публичный)."""


@dataclass(frozen=True, slots=True)
class Fragment:
    """Фрагмент знаний с адресом: `doc` + страницы — то, что показываем человеку у цитаты."""

    id: str
    doc: str
    country: str
    topic: str
    lang: str
    page_start: int
    page_end: int
    title: str
    text: str

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def iter_chunks(path: Path | None = None) -> Iterator[Fragment]:
    """Читать `chunks.jsonl` построчно; битая строка — ошибка (индекс собран тем же кодом)."""
    source = path or CHUNKS_PATH
    with gzip.open(source, "rt", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            yield Fragment(
                id=str(row["id"]),
                doc=str(row["doc"]),
                country=str(row.get("country") or ""),
                topic=str(row.get("topic") or ""),
                lang=str(row.get("lang") or ""),
                page_start=int(row.get("page_start") or 0),
                page_end=int(row.get("page_end") or 0),
                title=str(row.get("title") or ""),
                text=str(row["text"]),
            )


def load_chunks(path: Path | None = None) -> list[Fragment]:
    return list(iter_chunks(path))


@lru_cache(maxsize=1)
def source_index() -> dict[tuple[str, str], dict[str, str]]:
    if not SOURCES_PATH.is_file():
        return {}
    rows = json.loads(SOURCES_PATH.read_text(encoding="utf-8"))
    return {
        (row["country"], row["doc"]): {"url": row["url"], "fetched_at": row["fetched_at"]}
        for row in rows
        if row["url"].startswith("https://")
    }


__all__ = ["CHUNKS_PATH", "DATA_DIR", "Fragment", "iter_chunks", "load_chunks"]
