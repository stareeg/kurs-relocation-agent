"""Тюнинг «размер фрагмента»: статьи > ~400 токенов порезать пополам — DS2-dev, retrieval.

Гипотеза для проверки числами: мельче фрагмент — точнее попадание эмбеддинга (меньше «смазан»
соседними статьями), но короче контекст для цитаты. Эксперимент режет фрагменты длиннее
`SPLIT_TOKENS` на ~равные части по границам предложений с перекрытием ~80 токенов, строит
альтернативный индекс (эмбеддинги новых частей — bge-m3, старые переиспользуются) и гоняет
тот же гибрид + реранк по DS2-dev, что и основной прогон бенча. Gold — id исходной статьи:
ranked id дочерних частей отображаются обратно родителю, метрики считаются тем же кодом
(`bench.retrieval_summary`), запись — `results/retrieval/hybrid_rerank__split__dev.jsonl`.

    source qa_bench/qa_env.sh && uv run python qa_bench/chunk_experiment.py
"""

from __future__ import annotations

import asyncio
import os
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.domains.relocation.chunks import Fragment, load_chunks  # noqa: E402
from core.domains.relocation.search import DEFAULT_CANDIDATES, KnowledgeBase  # noqa: E402
from core.domains.relocation.vectors import VectorIndex  # noqa: E402
from qa_bench.bench import RESULTS, load_dataset, retrieval_summary  # noqa: E402
from qa_bench.emb import load_openrouter_key  # noqa: E402

SPLIT_TOKENS = 400
PART_TARGET_TOKENS = 350
OVERLAP_TOKENS = 80
CHARS_PER_TOKEN = {"ru": 3.2, "en": 4.2}
_SENTENCE_RE = re.compile(r"(?<=[.;!?…])\s+")

_VARIANT_OUT = RESULTS / "retrieval" / "hybrid_rerank__split__dev.jsonl"


def _tokens(text: str, lang: str) -> int:
    return round(len(text) / CHARS_PER_TOKEN.get(lang, 3.6))


def split_fragment(fragment: Fragment) -> list[Fragment]:
    """Разрезать длинный фрагмент на ~равные части по предложениям с перекрытием."""
    sentences = [s for s in _SENTENCE_RE.split(fragment.text) if s.strip()]
    if not sentences:
        return [fragment]
    total = _tokens(fragment.text, fragment.lang)
    parts_count = max(2, -(-total // PART_TARGET_TOKENS))
    per = max(1, round(len(sentences) / parts_count))
    groups = [sentences[i : i + per] for i in range(0, len(sentences), per)]
    out: list[Fragment] = []
    for index, part in enumerate(groups):
        text = " ".join(part)
        if index > 0:
            # Перекрытие: хвост предыдущей части до ~80 токенов.
            tail: list[str] = []
            taken = 0
            for sentence in reversed(groups[index - 1]):
                need = _tokens(sentence, fragment.lang)
                if taken + need > OVERLAP_TOKENS and tail:
                    break
                tail.insert(0, sentence)
                taken += need
            text = " ".join([*tail, *part])
        out.append(
            Fragment(
                **{
                    **fragment.as_dict(),
                    "id": f"{fragment.id}-{chr(ord('a') + index)}",
                    "text": text,
                }
            )
        )
    return out


async def build_alt_index() -> tuple[list[Fragment], VectorIndex, dict[str, str]]:
    """Альтернативная база: порезанные фрагменты + индекс (старые векторы переиспользуем)."""
    fragments = load_chunks()
    current = VectorIndex.load()
    vector_by_id = {chunk_id: list(row) for chunk_id, row in zip(current.ids, current.rows)}

    alt: list[Fragment] = []
    child_of: dict[str, str] = {}
    fresh: list[Fragment] = []
    for fragment in fragments:
        if _tokens(fragment.text, fragment.lang) <= SPLIT_TOKENS:
            alt.append(fragment)
            continue
        for child in split_fragment(fragment):
            alt.append(child)
            child_of[child.id] = fragment.id
            fresh.append(child)
    print(
        f"порезано фрагментов: {sum(1 for f in alt if f.id in child_of)} частей из "
        f"{len(child_of.values()) and len(set(child_of.values()))} статей; всего {len(alt)}"
    )

    from core.platform.llm.embeddings import embed_texts

    batch = 64
    new_vectors: dict[str, list[float]] = {}
    for start in range(0, len(fresh), batch):
        rows = await embed_texts([f.text for f in fresh[start : start + batch]])
        for fragment, row in zip(fresh[start : start + batch], rows, strict=True):
            new_vectors[fragment.id] = row
        print(f"эмбеддинги: {min(start + batch, len(fresh))}/{len(fresh)}", flush=True)

    ids: list[str] = []
    rows: list[list[float]] = []
    for fragment in alt:
        ids.append(fragment.id)
        if fragment.id in new_vectors:
            rows.append(new_vectors[fragment.id])
        elif fragment.id in vector_by_id:
            rows.append(vector_by_id[fragment.id])
        else:  # часть статьи: вектора нет — не должно случаться, все части свежие
            raise SystemExit(f"нет вектора для {fragment.id}")
    return alt, VectorIndex(ids, rows), child_of


async def main() -> int:
    os.environ.setdefault("OPENROUTER_API_KEY", load_openrouter_key())
    from core.platform.llm.embeddings import embed_texts, rerank_scores
    from qa_bench.bench import _gather

    alt, vectors, child_of = await build_alt_index()
    kb = KnowledgeBase(alt, vectors)
    rows = load_dataset("ds2", "dev")
    print(f"DS2 dev: {len(rows)} запросов")

    async def worker(row: dict[str, Any]) -> dict[str, Any]:
        hits = await kb.search(
            row["query"],
            mode="hybrid",
            top_k=10,
            embedder=embed_texts,
            reranker=rerank_scores,
            candidates=DEFAULT_CANDIDATES,
        )
        # Дочерние части отображаем на родителя (gold — исходная статья); две части одной
        # статьи в топ-10 — дубликат после отображения, оставляем первую.
        ranked: list[str] = []
        for hit in hits:
            parent = child_of.get(hit.fragment.id, hit.fragment.id)
            if parent not in ranked:
                ranked.append(parent)
        return {
            "row_id": row["id"],
            "variant": row["variant"],
            "query_lang": row["query_lang"],
            "src_lang": row["src_lang"],
            "gold": row["chunk_id"],
            "ranked": ranked,
            "scores": [round(hit.score, 4) for hit in hits],
        }

    records = await _gather(rows, worker, _VARIANT_OUT)
    summary = retrieval_summary(records)
    print("split: " + " | ".join(f"{k}={v:.3f}" for k, v in summary["all"].items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
