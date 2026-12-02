"""Ручная проверка поиска по базе: 10 вопросов × (BM25, dense, hybrid+rerank).

    OPENROUTER_API_KEY=... uv run python qa_bench/probe_search.py

Критерий готовности K-1: на 10 ручных вопросах нужный фрагмент в top-5 у 8 и больше.
Печатает топ-3 каждого режима, чтобы видно было, где слова, а где смысл работают лучше.
"""

from __future__ import annotations

import asyncio
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.domains.relocation.search import KnowledgeBase  # noqa: E402
from qa_bench.emb import load_openrouter_key  # noqa: E402

QUESTIONS = [
    "На какой срок выдаётся разрешение на работу иностранцу в Казахстане?",
    "Какой режим налогообложения применяется к индивидуальным предпринимателям в Казахстане?",
    "В какой валюте можно открывать счета в банках Казахстана?",
    "Какие налоги платит индивидуальный предприниматель в Узбекистане?",
    "Как получить разрешение на работу иностранному гражданину в Узбекистане?",
    "Какая ставка корпоративного налога в ОАЭ?",
    "Как возместить НДС в ОАЭ?",
    "Какая ставка налога на доходы ИП в Черногории?",
    "Сколько стоит аренда квартиры в Белграде?",
    "Как получить цифровую номадскую визу в Испании?",
]


def fmt(hit) -> str:
    fragment = hit.fragment
    return f"[{hit.score:.3f} {hit.source}] {fragment.doc[:38]} {fragment.title} стр.{fragment.page_start}"


async def main() -> None:
    os.environ.setdefault("OPENROUTER_API_KEY", load_openrouter_key())
    from core.platform.llm.embeddings import embed_texts, rerank_scores

    started = time.monotonic()
    kb = KnowledgeBase.load()
    print(f"база: {len(kb)} фрагментов, загрузка {time.monotonic() - started:.1f} с\n")
    for question in QUESTIONS:
        print(f"?\n{question}")
        for mode in ("bm25", "dense", "hybrid"):
            t0 = time.monotonic()
            hits = await kb.search(
                question,
                mode=mode,
                top_k=3,
                embedder=embed_texts,
                reranker=rerank_scores if mode == "hybrid" else None,
            )
            print(f"  {mode:6} {(time.monotonic() - t0) * 1000:5.0f} мс  " + " | ".join(fmt(h) for h in hits))
        print()


if __name__ == "__main__":
    asyncio.run(main())
