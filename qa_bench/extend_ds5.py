"""Добрать DS5 до ≥40 вопросов: новые пары «соседей», только новые строки, test-split.

Перегенерировать весь датасет нельзя: готовые ответы и вердикты судьи привязаны к row_id.
Скрипт берёт свежие пары фрагментов (другой seed), генерирует вопросы тем же промптом
`qa_gen_compare` (OpenRouter Gemini, как в make_datasets.py), отсеивает повторы и
дописывает строки с продолжением id; новым строкам — split=test, чтобы не трогать dev.

    source qa_bench/qa_env.sh && uv run python qa_bench/extend_ds5.py [--add 12]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.domains.relocation.vectors import VectorIndex  # noqa: E402
from qa_bench.emb import load_openrouter_key  # noqa: E402
from qa_bench.make_datasets import (  # noqa: E402
    COUNTRY_RU,
    _COMPARE_FEATURE,
    _COMPARE_SYSTEM,
    _bad_question,
    _gather_limited,
    _norm,
    _read,
    _run,
    _usable_chunks,
)
from qa_bench.make_datasets import Compare  # noqa: E402

DATA = ROOT / "qa_bench" / "datasets" / "ds5_compare.jsonl"
SEED = 20261207
MIN_ADD = 9
"""Сколько минимум добавить: 31 + 9 = 40. `--add` больше — столько и добавим (если найдётся)."""


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--add", type=int, default=12, help="сколько строк добавить")
    args = parser.parse_args()

    os.environ.setdefault("OPENROUTER_API_KEY", load_openrouter_key())

    existing = _read("ds5_compare")
    seen = {_norm(row["question"]) for row in existing}
    next_id = len(existing)
    print(f"DS5 сейчас: {len(existing)} вопросов ({next_id} id)")

    usable = [c for c in _usable_chunks() if len(c.text) <= 2500]
    by_id = {c.id: c for c in usable}
    index = VectorIndex.load()
    row_of = {chunk_id: row for row, chunk_id in enumerate(index.ids)}
    rng = random.Random(SEED)
    seeds = [c for c in usable if c.topic in ("tax", "labour", "residence", "money")]
    rng.shuffle(seeds)
    pairs: list[tuple[Any, Any]] = []
    for seed in seeds:
        if len(pairs) >= max(args.add * 3, 30):
            break
        row = row_of.get(seed.id)
        if row is None:
            continue
        vector = index.rows[row]
        best = None
        for other_row, other_id in enumerate(index.ids):
            other = by_id.get(other_id)
            if other is None or other.country == seed.country or other.topic != seed.topic:
                continue
            score = sum(a * b for a, b in zip(vector, index.rows[other_row], strict=True))
            if best is None or score > best[0]:
                best = (score, other)
        if best and best[0] >= 0.45:
            pairs.append((seed, best[1]))
    print(f"пар-кандидатов: {len(pairs)}")

    async def gen(pair: tuple[Any, Any]) -> Compare | None:
        a, b = pair
        return await _run(
            _COMPARE_FEATURE,
            system=_COMPARE_SYSTEM,
            user=f"Фрагмент A ({COUNTRY_RU.get(a.country, a.country)}, {a.doc}):\n{a.text}\n\n"
            f"Фрагмент B ({COUNTRY_RU.get(b.country, b.country)}, {b.doc}):\n{b.text}",
            schema=Compare,
        )

    results = await _gather_limited(pairs, gen)
    added = 0
    with DATA.open("a", encoding="utf-8") as handle:
        for (a, b), item in zip(pairs, results, strict=True):
            if added >= args.add:
                break
            if item is None or not item.question.strip() or _bad_question(item.question):
                continue
            if _norm(item.question) in seen:
                continue
            seen.add(_norm(item.question))
            handle.write(
                json.dumps(
                    {
                        "id": f"ds5-{next_id + added:04d}",
                        "question": item.question.strip(),
                        "answer": item.answer.strip(),
                        "chunk_ids": [a.id, b.id],
                        "countries": [a.country, b.country],
                        "topic": a.topic,
                        "split": "test",
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
            added += 1
    print(f"добавлено: {added} → всего {len(existing) + added}")
    if added < MIN_ADD:
        print("! меньше минимума: подними --add или поменяй SEED")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
