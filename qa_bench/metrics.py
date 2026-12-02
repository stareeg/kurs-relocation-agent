"""Метрики бенча: формулы из лекции 04 (Recall@k, MRR@k, nDCG@k) и семинара (EM, word-F1).

Чистые функции без состояния: на входе строки и списки id, на выходе числа. LLM-судья живёт в
`judge.py`, здесь только то, что считается кодом.
"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence

_PUNCT_RE = re.compile(r"[^\w\sё-]", re.UNICODE)


def norm_text(text: str) -> str:
    """lower, без пунктуации, whitespace сжат — как на семинаре."""
    lowered = _PUNCT_RE.sub(" ", text.lower().replace("ё", "е"))
    return " ".join(lowered.split())


def exact_match(predicted: str, gold: str) -> float:
    return float(norm_text(predicted) == norm_text(gold))


def gold_in_answer(predicted: str, gold: str) -> float:
    """Золотой ответ целиком встречается в ответе (число/срок внутри предложения)."""
    return float(norm_text(gold) in norm_text(predicted))


def word_f1(predicted: str, gold: str) -> float:
    pred = norm_text(predicted).split()
    ref = norm_text(gold).split()
    if not pred or not ref:
        return float(pred == ref)
    common: dict[str, int] = {}
    for word in pred:
        common[word] = common.get(word, 0) + 1
    overlap = 0
    for word in ref:
        if common.get(word, 0) > 0:
            overlap += 1
            common[word] -= 1
    if overlap == 0:
        return 0.0
    precision = overlap / len(pred)
    recall = overlap / len(ref)
    return 2 * precision * recall / (precision + recall)


def _hits(ranked: Sequence[str], gold: set[str]) -> list[int]:
    return [index + 1 for index, item in enumerate(ranked) if item in gold]


def recall_at_k(ranked: Sequence[str], gold: set[str], k: int) -> float:
    if not gold:
        return 0.0
    return len({item for item in ranked[:k] if item in gold}) / len(gold)


def mrr_at_k(ranked: Sequence[str], gold: set[str], k: int) -> float:
    first = next((position for position in _hits(ranked, gold) if position <= k), None)
    return 1.0 / first if first else 0.0


def ndcg_at_k(ranked: Sequence[str], gold: set[str], k: int) -> float:
    dcg = sum(1.0 / math.log2(position + 1) for position in _hits(ranked, gold) if position <= k)
    ideal = sum(1.0 / math.log2(index + 2) for index in range(min(len(gold), k)))
    return dcg / ideal if ideal else 0.0


def mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def citation_precision(citations: Sequence[dict]) -> float:
    """Доля цитат «ёлочкой», найденных подстрокой в выданных фрагментах (проверка кодом)."""
    found = [c for c in citations if c.get("found")]
    return len(found) / len(citations) if citations else 1.0


def retrieval_block(ranked: Sequence[str], gold: set[str], ks: Sequence[int] = (1, 3, 5, 10)) -> dict[str, float]:
    result: dict[str, float] = {}
    for k in ks:
        result[f"recall@{k}"] = recall_at_k(ranked, gold, k)
        result[f"mrr@{k}"] = mrr_at_k(ranked, gold, k)
        result[f"ndcg@{k}"] = ndcg_at_k(ranked, gold, k)
    return result
