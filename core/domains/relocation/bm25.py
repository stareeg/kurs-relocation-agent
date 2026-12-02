"""BM25 без зависимостей: лексический поиск по фрагментам базы знаний.

Чистый Python (stdlib) — в образе `api` нет numpy, а лимит памяти 1 ГБ. На полутора тысячах
фрагментов индекс строится за долю секунды и занимает единицы мегабайт.

Нормализация словоформ: лёгкое отсечение русских окончаний и английского множественного числа
(без стеммера «налог», «налога» и «налоги» — три разных слова, и запрос находил бы треть
фрагментов). Окончания срезаются консервативно: от корня должно остаться не меньше трёх букв.
"""

from __future__ import annotations

import math
import re
from array import array
from collections.abc import Sequence

_TOKEN_RE = re.compile(r"[а-яёa-z0-9]+")

_STOPWORDS_TEXT = """
и в во не что он на я с со как а то все она так его но да ты к у же вы за бы по
только ее ещё еще мне было вот от меня нет о из ему теперь когда даже ну вдруг
ли если уже или ни быть был него до вас вам ведь там потом себя ничего ей может
они тут где есть надо ней для мы тебя их чем та само этот этого эта эти
который которая которое которых также более менее должен должна должны
the and of to in is are was were be been for with on at by from as that this
these those it its or an a not no into under shall must may which who whom whose
their there here any all each such other than then so if but about after
before between during through over out up down off further once
"""
STOPWORDS = frozenset(_STOPWORDS_TEXT.split())
"""Служебные слова ru/en: встречаются почти в каждом фрагменте и только шумят в запросе."""

_RU_ENDINGS: tuple[str, ...] = (
    "иями",
    "ями",
    "ами",
    "еми",
    "иях",
    "ими",
    "ыми",
    "ого",
    "его",
    "ому",
    "ему",
    "ях",
    "ах",
    "ам",
    "ям",
    "ем",
    "ов",
    "ев",
    "ей",
    "ой",
    "ый",
    "ий",
    "ая",
    "яя",
    "ое",
    "ее",
    "ые",
    "ие",
    "ую",
    "юю",
    "ом",
    "им",
    "ым",
    "ых",
    "их",
    "ся",
    "сь",
    "а",
    "я",
    "о",
    "е",
    "ы",
    "и",
    "у",
    "ю",
    "ь",
    "й",
)
_MIN_STEM = 3


def stem(word: str) -> str:
    """Консервативная нормализация словоформы (ru + en множественное число)."""
    if word.isascii():
        if len(word) > 4 and word.endswith("ies"):
            return word[:-3] + "y"
        if len(word) > 4 and word.endswith("sses"):
            return word[:-2]
        if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
            return word[:-1]
        return word
    if len(word) > 5 and word.endswith("ся"):
        return word[:-2]
    for ending in _RU_ENDINGS:
        if word.endswith(ending) and len(word) - len(ending) >= _MIN_STEM:
            return word[: -len(ending)]
    return word


def tokenize(text: str) -> list[str]:
    """Слова запроса или фрагмента: lowercase, без служебных, в нормальной форме."""
    return [
        stem(token)
        for token in _TOKEN_RE.findall(text.lower())
        if token not in STOPWORDS and len(token) > 1
    ]


class BM25Index:
    """Okapi BM25 (k1=1.5, b=0.75), IDF как в Lucene — не отрицательный."""

    def __init__(
        self,
        documents: Sequence[Sequence[str]],
        *,
        k1: float = 1.5,
        b: float = 0.75,
    ) -> None:
        self.k1 = k1
        self.b = b
        self.doc_len: array = array("i", (len(doc) for doc in documents))
        total = len(documents)
        self.avgdl = (sum(self.doc_len) / total) if total else 0.0
        self.total = total
        # postings: слово → [документ, частота, документ, частота, …]
        self._postings: dict[str, array] = {}
        for doc_id, doc in enumerate(documents):
            counts: dict[str, int] = {}
            for token in doc:
                counts[token] = counts.get(token, 0) + 1
            for token, tf in counts.items():
                row = self._postings.setdefault(token, array("i"))
                row.append(doc_id)
                row.append(tf)

    def idf(self, token: str) -> float:
        row = self._postings.get(token)
        df = (len(row) // 2) if row else 0
        return math.log(1.0 + (self.total - df + 0.5) / (df + 0.5))

    def scores(self, query: str, *, boost: dict[str, float] | None = None) -> dict[int, float]:
        """Оценки релевантности BM25 по словам запроса; возвращаются только ненулевые документы."""
        result: dict[int, float] = {}
        seen: set[str] = set()
        for raw in _TOKEN_RE.findall(query.lower()):
            if raw in STOPWORDS or len(raw) < 2:
                continue
            token = stem(raw)
            if token in seen:
                continue
            seen.add(token)
            row = self._postings.get(token)
            if row is None:
                continue
            weight = self.idf(token) * ((boost or {}).get(raw, 1.0))
            for pos in range(0, len(row), 2):
                doc_id = row[pos]
                tf = row[pos + 1]
                norm = 1.0 - self.b + self.b * (self.doc_len[doc_id] / self.avgdl)
                result[doc_id] = result.get(doc_id, 0.0) + weight * (
                    tf * (self.k1 + 1.0) / (tf + self.k1 * norm)
                )
        return result

    def search(
        self,
        query: str,
        *,
        top_k: int,
        allowed: set[int] | None = None,
        boost: dict[str, float] | None = None,
    ) -> list[tuple[int, float]]:
        """Топ-docов запроса; `allowed` — ограничение по странам, если оно задано."""
        scores = self.scores(query, boost=boost)
        if allowed is not None:
            scores = {doc_id: score for doc_id, score in scores.items() if doc_id in allowed}
        ranked = sorted(scores.items(), key=lambda item: (-item[1], item[0]))
        return ranked[:top_k]


__all__ = ["BM25Index", "STOPWORDS", "stem", "tokenize"]
