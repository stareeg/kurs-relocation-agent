"""PDF законов → фрагменты базы знаний (`core/domains/relocation/data/chunks.jsonl`).

    uv run python qa_bench/build_chunks.py --check      # сколько страниц и есть ли текст
    uv run python qa_bench/build_chunks.py              # собрать chunks.jsonl

Один фрагмент — статья закона (заголовки «Статья N.» / «Article N»), если в неё помещается
100–700 токенов; длинные статьи режутся по абзацам с перекрытием, хвосты короче 100 токенов
приклеиваются к предыдущему фрагменту. Закон без структуры — окнами по 400 токенов. У каждого
фрагмента есть адрес цитаты: документ, страницы, страна, тема.

Что не берём в базу — `SKIP`: устаревшие редакции (налоговый кодекс РК 2017 года против
действующей 2025-го) и сканы без текста.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.domains.relocation.chunks import CHUNKS_PATH, SOURCES_PATH  # noqa: E402

DATA = ROOT / "qa_bench" / "data"
SOURCES = DATA / "sources.csv"

SKIP: tuple[str, ...] = ("tax_code_2017.pdf",)
MIN_TOKENS = 100
MAX_TOKENS = 700
WINDOW_TOKENS = 400
OVERLAP_TOKENS = 80
CHARS_PER_TOKEN = {"ru": 3.2, "en": 4.2}
MIN_TEXT_CHARS = 200
TEXT_PAGE_RATIO = 0.9

_HEADING_RE = re.compile(
    r"^\s*(?:Статья|Стаття|Article|ARTICLE)\s+(\d+[\dA-Za-zа-яё\-\.]*)[\.\s:]", re.MULTILINE
)
_SENTENCE_RE = re.compile(r"(?<=[.;!?…])\s+(?=[А-ЯЁA-Z0-9«\"(])")
_PAGE_NO_RE = re.compile(r"^\s*(?:страница\s+)?\d{1,4}\s*(?:стр\.)?\s*$", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class Source:
    file: str
    country: str
    doc_title: str
    doc_type: str
    topic: str
    lang: str
    url: str
    pages: int
    fetched_at: str
    extraction_mode: str = "plain"


def load_sources() -> list[Source]:
    with SOURCES.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    sources = []
    for row in rows:
        if not row.get("file"):
            continue
        if Path(row["file"]).name in SKIP:
            continue
        fields = {k: (v or "").strip() for k, v in row.items()}
        fields["extraction_mode"] = fields.get("extraction_mode") or "plain"
        sources.append(Source(**fields))
    return sources


def tokens_of(text: str, lang: str) -> int:
    return round(len(text) / CHARS_PER_TOKEN.get(lang, 3.6))


def write_source_index() -> None:
    rows = [
        {"country": row.country, "doc": row.doc_title, "url": row.url, "fetched_at": row.fetched_at}
        for row in load_sources()
    ]
    SOURCES_PATH.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


CACHE = DATA / "cache"
"""Текст страниц по mtime PDF: pypdf читает корпус три минуты, пересборки частые."""


def extract_pages(path: Path, extraction_mode: str = "plain") -> list[str]:
    import pickle

    if path.suffix == ".txt" and extraction_mode == "plain":
        return [path.read_text(encoding="utf-8")]
    if extraction_mode not in ("plain", "layout"):
        raise ValueError(f"{path.name}: неизвестный режим извлечения {extraction_mode!r}")
    CACHE.mkdir(parents=True, exist_ok=True)
    cache_suffix = "" if extraction_mode == "plain" else f".{extraction_mode}"
    cache_file = CACHE / f"{path.stem}{cache_suffix}.pkl"
    stamp = path.stat().st_mtime_ns
    if cache_file.is_file():
        cached = pickle.loads(cache_file.read_bytes())
        if cached[0] == stamp:
            return cached[1]
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    pages = []
    for page in reader.pages:
        try:
            pages.append(page.extract_text(extraction_mode=extraction_mode) or "")
        except Exception:  # noqa: BLE001 — битая страница не должна ронять сборку
            pages.append("")
    cache_file.write_bytes(pickle.dumps((stamp, pages)))
    return pages


def clean_pages(pages: list[str]) -> list[str]:
    """Сжать whitespace и убрать повторяющиеся колонтитулы (строка есть на трети страниц)."""
    counts: Counter[str] = Counter()
    for text in pages:
        for line in text.splitlines():
            if line.strip():
                counts[line.strip()] += 1
    threshold = max(3, len(pages) // 3)
    boiler = {line for line, n in counts.items() if n >= threshold or _PAGE_NO_RE.match(line)}
    cleaned = []
    for text in pages:
        lines = [line for line in text.splitlines() if line.strip() and line.strip() not in boiler]
        cleaned.append("\n".join(lines))
    return cleaned


def units_with_pages(pages: list[str]) -> list[tuple[str, int]]:
    """Абзацы с номером страницы, где абзац начинается."""
    units: list[tuple[str, int]] = []
    for number, text in enumerate(pages, start=1):
        for paragraph in re.split(r"\n\s*\n|\n(?=\S)", text):
            paragraph = " ".join(paragraph.split())
            if paragraph:
                units.append((paragraph, number))
    return units


def split_by_articles(units: list[tuple[str, int]], start: int) -> list[list[tuple[str, int]]]:
    """Разрезать поток абзацев по заголовкам статей; оглавление до первой статьи — один кусок."""
    groups: list[list[tuple[str, int]]] = []
    current: list[tuple[str, int]] = []
    for unit in units:
        if _HEADING_RE.match(unit[0]) and current:
            groups.append(current)
            current = []
        current.append(unit)
    if current:
        groups.append(current)
    return [group for group in groups if len(group) >= 1][start:]


def windows(units: list[tuple[str, int]], lang: str) -> list[list[tuple[str, int]]]:
    """Окна по абзацам без структуры: цель WINDOW_TOKENS, перекрытие — последний абзац."""
    result: list[list[tuple[str, int]]] = []
    current: list[tuple[str, int]] = []
    size = 0
    for unit in units:
        unit_tokens = tokens_of(unit[0], lang)
        if current and size + unit_tokens > WINDOW_TOKENS + OVERLAP_TOKENS:
            result.append(current)
            tail = current[-1] if tokens_of(current[-1][0], lang) <= OVERLAP_TOKENS else None
            current = [tail] if tail else []
            size = tokens_of(tail[0], lang) if tail else 0
        current.append(unit)
        size += unit_tokens
    if current:
        result.append(current)
    return result


def _hard_split(sentence: str, lang: str) -> list[str]:
    """Предложение длиннее потолка (перечисление без точек) — резать по «;» или по словам."""
    limit = int(MAX_TOKENS * CHARS_PER_TOKEN.get(lang, 3.6))
    if len(sentence) <= limit:
        return [sentence]
    parts: list[str] = []
    current = ""
    for piece in re.split(r"(?<=[;:])\s+", sentence):
        if current and len(current) + len(piece) > limit:
            parts.append(current)
            current = ""
        current = f"{current} {piece}".strip()
    if current:
        parts.append(current)
    return parts or [sentence]


def split_long(group: list[tuple[str, int]], lang: str) -> list[list[tuple[str, int]]]:
    """Статью длиннее MAX_TOKENS резать по предложениям с перекрытием."""
    page = group[0][1]
    text = " ".join(unit[0] for unit in group)
    sentences = [
        part for sentence in _SENTENCE_RE.split(text) for part in _hard_split(sentence, lang)
    ]
    pieces: list[list[str]] = []
    current: list[str] = []
    size = 0
    for sentence in sentences:
        sentence_tokens = tokens_of(sentence, lang)
        if current and size + sentence_tokens > MAX_TOKENS:
            pieces.append(current)
            overlap = [s for s in current if tokens_of(s, lang) <= OVERLAP_TOKENS][-1:]
            current = overlap
            size = sum(tokens_of(s, lang) for s in current)
        current.append(sentence)
        size += sentence_tokens
    if current:
        pieces.append(current)
    return [[(" ".join(piece), page)] for piece in pieces]


def build_document(source: Source, pages: list[str]) -> list[dict]:
    units = units_with_pages(pages)
    groups = (
        split_by_articles(units, start=1) if any(_HEADING_RE.match(u[0]) for u in units) else []
    )
    if not groups:
        groups = windows(units, source.lang)
    chunks: list[dict] = []
    slug = Path(source.file).stem
    counter = 0
    for group in groups:
        text = " ".join(unit[0] for unit in group)
        if tokens_of(text, source.lang) > MAX_TOKENS:
            parts = split_long(group, source.lang)
        else:
            parts = [group]
        for part in parts:
            part_text = " ".join(unit[0] for unit in part)
            if not part_text.strip():
                continue
            if chunks and tokens_of(part_text, source.lang) < MIN_TOKENS:
                previous = chunks[-1]
                if previous["doc"] == source.doc_title:
                    previous["text"] = f"{previous['text']} {part_text}".strip()
                    previous["page_end"] = part[-1][1]
                    continue
            heading = _HEADING_RE.match(part[0][0])
            chunks.append(
                {
                    "id": f"{source.country}-{slug}-{counter:04d}",
                    "doc": source.doc_title,
                    "country": source.country,
                    "topic": source.topic,
                    "lang": source.lang,
                    "page_start": part[0][1],
                    "page_end": part[-1][1],
                    "title": heading.group(0).strip(" :.") if heading else "",
                    "text": part_text,
                }
            )
            counter += 1
    return chunks


def check(sources: list[Source]) -> int:
    total = 0
    bad = 0
    for source in sources:
        path = DATA / source.file
        pages = extract_pages(path, source.extraction_mode)
        text_pages = sum(1 for p in pages if len(p.strip()) >= MIN_TEXT_CHARS)
        ratio = text_pages / len(pages) if pages else 0.0
        flag = "ok" if ratio >= TEXT_PAGE_RATIO else "LOW TEXT"
        total += len(pages)
        bad += ratio < TEXT_PAGE_RATIO
        print(f"{flag:8} {source.country} {len(pages):4} стр. текст {ratio:5.0%}  {source.file}")
    print(f"итого страниц: {total}, документов с плохим текстом: {bad}")
    return 0 if bad == 0 else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="только проверить страницы и текст")
    args = parser.parse_args()
    sources = load_sources()
    if args.check:
        return check(sources)
    chunks: list[dict] = []
    for source in sources:
        pages = clean_pages(extract_pages(DATA / source.file, source.extraction_mode))
        built = build_document(source, pages)
        chunks.extend(built)
        print(f"{source.country} {len(built):4} фрагментов  {source.doc_title}")
    CHUNKS_PATH.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(CHUNKS_PATH, "wt", encoding="utf-8") as handle:
        for chunk in chunks:
            handle.write(json.dumps(chunk, ensure_ascii=False) + "\n")
    print(f"записано {len(chunks)} фрагментов → {CHUNKS_PATH.relative_to(ROOT)}")
    write_source_index()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
