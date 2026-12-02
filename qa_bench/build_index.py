"""Эмбеддинги фрагментов → `core/domains/relocation/data/embeddings.f16.gz` (+ `embeddings.json`).

    OPENROUTER_API_KEY=... uv run python qa_bench/build_index.py

Модель та же, что отвечает за эмбеддинг запроса в продукте (`MODEL_EMBEDDING`, по умолчанию
`baai/bge-m3`): индекс и запрос обязаны жить в одном пространстве. Пересобирай индекс после
каждого изменения `chunks.jsonl`. Расход — доли цента (bge-m3: $0.01 за миллион токенов).
"""

from __future__ import annotations

import asyncio
import gzip
import json
import os
import struct
import sys
import time
from collections.abc import Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.domains.relocation.chunks import CHUNKS_PATH, Fragment, load_chunks  # noqa: E402
from core.domains.relocation.vectors import META_PATH, VECTORS_PATH  # noqa: E402
from qa_bench.emb import load_openrouter_key  # noqa: E402

BATCH = 64
CONCURRENCY = 4


async def embed_all(chunks: Sequence[Fragment], model: str) -> list[list[float]]:
    """Эмбеддинги всех фрагментов в их порядке; четыре запроса параллельно."""
    from core.platform.llm.embeddings import embed_texts

    semaphore = asyncio.Semaphore(CONCURRENCY)
    vectors: list[list[float] | None] = [None] * len(chunks)

    async def run(start: int) -> None:
        batch = chunks[start : start + BATCH]
        async with semaphore:
            rows = await embed_texts([chunk.text for chunk in batch], model=model)
        for offset, row in enumerate(rows):
            vectors[start + offset] = row

    await asyncio.gather(*(run(start) for start in range(0, len(chunks), BATCH)))
    missing = [chunk.id for chunk, row in zip(chunks, vectors, strict=True) if row is None]
    if missing:
        raise SystemExit(f"без эмбеддингов осталось {len(missing)} фрагментов, первый {missing[0]}")
    return [row for row in vectors if row is not None]


async def main() -> int:
    os.environ.setdefault("OPENROUTER_API_KEY", load_openrouter_key())
    from core.config import get_settings
    from core.platform.llm.embeddings import EMBED_BATCH

    if not CHUNKS_PATH.is_file():
        raise SystemExit(f"нет {CHUNKS_PATH.name}: сначала qa_bench/build_chunks.py")
    chunks = load_chunks()
    model = get_settings().model_embedding
    print(f"{len(chunks)} фрагментов, {EMBED_BATCH} строк в запросе, модель {model}")
    started = time.monotonic()
    vectors = await embed_all(chunks, model)
    dim = len(vectors[0])
    with gzip.open(VECTORS_PATH, "wb") as handle:
        handle.write(b"".join(struct.pack(f"<{dim}e", *row) for row in vectors))
    META_PATH.write_text(
        json.dumps({"model": model, "dim": dim, "count": len(chunks), "ids": [c.id for c in chunks]}),
        encoding="utf-8",
    )
    print(
        f"{len(chunks)} векторов × {dim} за {time.monotonic() - started:.0f} с → "
        f"{VECTORS_PATH.relative_to(ROOT)} ({VECTORS_PATH.stat().st_size / 1e6:.1f} МБ)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
