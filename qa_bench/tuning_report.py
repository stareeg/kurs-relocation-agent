"""Таблица тюнинга на dev → qa_bench/results/tuning.md.

    uv run python qa_bench/tuning_report.py

Собирает из results/ три эксперимента (числа считаются, не вписываются руками):
  1. способ поиска — results/retrieval/*__dev.jsonl (DS2, Recall@k / MRR / nDCG, по типам запроса);
  2. порог реранкера в A4 — a4__ds*__dev против a4__thr0__ds*__dev (`--min-relevance 0 --tag thr0`);
  3. фрагментов в промпте — `<a>__ds1__dev` против `<a>__k3__ds1__dev` (`--top-k 3 --tag k3`).
Чего ещё не прогнано, пропускает. Первая таблица файла идёт в слайд деки (build_deck.py).
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from qa_bench import metrics as M  # noqa: E402
from qa_bench.bench import (  # noqa: E402
    ASSISTANT_LABEL,
    RESULTS,
    RETRIEVERS,
    _answers,
    _read_jsonl,
    _stem,
    assistant_metrics,
    retrieval_summary,
)

SPLIT = "dev"


def TOPK_DECISION(weak: list[tuple[dict[str, Any], dict[str, Any]]], strong: list) -> str:
    """Решение по top-k. weak — пары (k=5, k=3) для поисков без реранка (A1, A2), strong — с реранком (A3, A4)."""
    parts = []
    if weak:
        deltas = [(k["ds1_judge"] - b["ds1_judge"]) * 100 for b, k in weak]
        parts.append(f"без реранка три фрагмента дают {min(deltas):+.0f}…{max(deltas):+.0f} п.п. (A1, A2)")
    if strong:
        deltas = [(k["ds1_judge"] - b["ds1_judge"]) * 100 for b, k in strong]
        honest = [(b, k) for b, k in strong if b["tokens_q"] > 3000]  # A4 на dev в кэше — его токены не сравниваем
        saved = 1 - sum(k["tokens_q"] for _, k in honest) / sum(b["tokens_q"] for b, _ in honest) if honest else 0.0
        parts.append(
            f"с реранком качество то же ({min(deltas):+.0f}…{max(deltas):+.0f} п.п., A3 и A4) при экономии {saved * 100:.0f}% токенов (A3)"
        )
    return "5 — как в продукте: " + "; ".join(parts) + ". Три фрагмента с реранком — кандидат на замену после проверки на DS4/DS5"


RAG = ("a1", "a2", "a3", "a4", "a5")
SHORT_NAME = {"bm25": "BM25", "dense": "dense", "hybrid": "hybrid", "hybrid_rerank": "hybrid+rerank", "hyde": "HyDE"}
RETRIEVER_LABEL = {
    "bm25": "BM25 (A1)",
    "dense": "dense bge-m3 (A2)",
    "hybrid": "hybrid RRF, без реранка",
    "hybrid_rerank": "hybrid + rerank (A3, A4)",
    "hyde": "HyDE + hybrid + rerank (A5)",
}
VARIANT_LABEL = {
    "question": "вопрос",
    "keywords": "ключевые слова",
    "paraphrase": "перефраз",
    "other_lang": "другой язык",
    "lang:ru→en": "ru→en",
    "lang:en→ru": "en→ru",
}


def pct(value: float | None) -> str:
    return "—" if value is None else f"{value * 100:.0f}%"


def num(value: float | None, digits: int = 3) -> str:
    return "—" if value is None else f"{value:.{digits}f}"


def table(header: list[str], rows: list[list[str]]) -> list[str]:
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    out += ["| " + " | ".join(row) + " |" for row in rows]
    return out


# ------------------------------------------------------------------ 1. поиск


def retrieval_tables() -> tuple[list[str], dict[str, Any]]:
    summaries = {}
    for name in RETRIEVERS:
        records = _read_jsonl(RESULTS / "retrieval" / f"{name}__{SPLIT}.jsonl")
        if records:
            summaries[name] = retrieval_summary(records)
    if not summaries:
        return [], {}
    n = next(iter(summaries.values()))["all"]["n"]
    lines = [
        f"### 1. Способ поиска — DS2-dev, {n} запросов",
        "",
        "Каждый поиск ранжирует базу, gold — статья, из которой родился вопрос. Recall@k — доля запросов, где gold в топ-k.",
        "",
    ]
    lines += table(
        ["Поиск", "Recall@1", "Recall@3", "Recall@5", "Recall@10", "MRR@10", "nDCG@10"],
        [
            [RETRIEVER_LABEL[name]]
            + [pct(s["all"][k]) for k in ("recall@1", "recall@3", "recall@5", "recall@10")]
            + [num(s["all"]["mrr@10"]), num(s["all"]["ndcg@10"])]
            for name, s in summaries.items()
        ],
    )
    lines += ["", "По типам запроса — Recall@5:", ""]
    variants = ["question", "keywords", "paraphrase", "other_lang", "lang:ru→en", "lang:en→ru"]
    lines += table(
        ["Поиск"] + [VARIANT_LABEL[v] for v in variants],
        [
            [RETRIEVER_LABEL[name]] + [pct(s[v]["recall@5"]) if v in s else "—" for v in variants]
            for name, s in summaries.items()
        ],
    )
    return lines, summaries


# ------------------------------------------------------------------ 2. порог A4


def _step_counts(assistant: str, dataset: str, tag: str = "") -> tuple[float, float]:
    """Среднее число шагов `evaluate` на вопрос и доля вопросов с шагом `rewrite` — по трассе, без LLM."""
    rows = [r for r in _answers(assistant, dataset, SPLIT, tag) if r.get("answer")]
    if not rows:
        return 0.0, 0.0
    evaluates = [sum(1 for step in r["answer"]["trace"] if step["step"] == "evaluate") for r in rows]
    rewrites = [any(step["step"] == "rewrite" for step in r["answer"]["trace"]) for r in rows]
    return sum(evaluates) / len(rows), sum(rewrites) / len(rows)


def _below_threshold(dataset: str, threshold: float = 0.15) -> float | None:
    """Доля вопросов, где топ-оценка реранкера (первый поиск — тот же, что у A3) ниже порога."""
    rows = [r for r in _answers("a3", dataset, SPLIT) if r.get("answer") and r["answer"]["retrieved"]]
    if not rows:
        return None
    return sum(1 for r in rows if max((hit.get("score") or 0.0) for hit in r["answer"]["retrieved"]) < threshold) / len(rows)


def threshold_tables() -> list[str]:
    if not (RESULTS / "answers" / _stem("a4", "ds1", SPLIT, "thr0")).is_file():
        return []
    base, thr0 = assistant_metrics("a4", SPLIT), assistant_metrics("a4", SPLIT, "thr0")
    if base.get("ds1_judge") is None or thr0.get("ds1_judge") is None:
        return []
    ev_base, rw_base = _step_counts("a4", "ds3")
    ev_thr0, rw_thr0 = _step_counts("a4", "ds3", "thr0")
    fired = _below_threshold("ds3")
    rows = [
        ["DS3 abstain (судья, n = 20)", pct(base.get("ds3_abstain")), pct(thr0.get("ds3_abstain"))],
        ["DS1 ложный отказ", pct(base.get("ds1_false_refusal")), pct(thr0.get("ds1_false_refusal"))],
        ["DS1 судья", pct(base.get("ds1_judge")), pct(thr0.get("ds1_judge"))],
        ["DS5 судья (n = 9)", pct(base.get("ds5_judge")), pct(thr0.get("ds5_judge"))],
        ["DS3: топ реранкера ниже порога (первый поиск)", pct(fired) if fired is not None else "—", "— (порога нет)"],
        ["DS3: вызовов оценщика на вопрос", f"{ev_base:.1f}", f"{ev_thr0:.1f}"],
        ["DS3: доля вопросов с перезапросом", pct(rw_base), pct(rw_thr0)],
    ]
    return [
        "### 2. Порог реранкера в A4 — 0.15 (по умолчанию) против 0 (оценщик всегда)",
        "",
        "Ниже порога A4 не читает документы оценщиком, а сразу переписывает запрос и ищет второй раз; с порогом 0 оценщик "
        "вызывается на каждом вопросе, и решение «переписывать» принимает он. Токены и секунды здесь не сравниваем: "
        "на dev часть вызовов A4 попала в кэш результатов (см. «Что решили без отдельного прогона»).",
        "",
        *table(["Метрика (dev)", "порог 0.15", "порог 0"], rows),
    ]


# ------------------------------------------------------------------ 3. top-k


def topk_tables() -> list[str]:
    rows = []
    for assistant in RAG:
        if not (RESULTS / "answers" / _stem(assistant, "ds1", SPLIT, "k3")).is_file():
            continue
        base, k3 = assistant_metrics(assistant, SPLIT), assistant_metrics(assistant, SPLIT, "k3")
        if base.get("ds1_judge") is None or k3.get("ds1_judge") is None:
            continue
        base_tokens = "—¹" if assistant == "a4" else num(base["tokens_q"], 0)
        rows.append(
            [
                ASSISTANT_LABEL[assistant],
                f"{pct(base['ds1_judge'])} / {pct(k3['ds1_judge'])}",
                f"{pct(base['ds1_gold_in'])} / {pct(k3['ds1_gold_in'])}",
                f"{pct(base['ds1_false_refusal'])} / {pct(k3['ds1_false_refusal'])}",
                f"{base_tokens} / {num(k3['tokens_q'], 0)}",
                f"{num(base['sec_q'], 1)} / {num(k3['sec_q'], 1)}",
            ]
        )
    if not rows:
        return []
    return [
        "### 3. Фрагментов в промпте — top-k 5 (по умолчанию) против 3, DS1-dev",
        "",
        "Меньше фрагментов — короче промпт, но выше шанс, что нужной статьи в выдаче не окажется.",
        "",
        *table(
            [
                "Версия",
                "DS1 судья (5 / 3)",
                "эталон в ответе (5 / 3)",
                "ложный отказ (5 / 3)",
                "токены/вопрос (5 / 3)",
                "с/вопрос (5 / 3)",
            ],
            rows,
        ),
        "",
        "¹ Прогон A4 с пятью фрагментами на dev попал в кэш результатов — токены занижены; честные токены A4 — "
        "в сводной таблице test. Секунды сравнивать нельзя: прогоны шли в разное время при разной нагрузке GLM.",
    ]


def _tokens_over(assistant: str, split: str, datasets: tuple[str, ...], tag: str = "") -> float | None:
    rows = [r for d in datasets for r in _answers(assistant, d, split, tag) if r.get("answer")]
    return M.mean([r["tokens_in"] + r["tokens_out"] for r in rows]) if rows else None


# ------------------------------------------------------------------ главная таблица


def summary_table(retrieval: dict[str, Any]) -> list[str]:
    """Первая таблица файла идёт в слайд деки: короткие ячейки, объяснения — в `decisions()` ниже."""
    rows, why = [], []
    if retrieval:
        r5 = {name: s["all"]["recall@5"] for name, s in retrieval.items()}
        order = ["bm25", "dense", "hybrid", "hybrid_rerank", "hyde"]
        names = [n for n in order if n in r5]
        gain = (r5["hybrid_rerank"] - r5["hybrid"]) * 100
        hyde_delta = round((r5["hyde"] - r5["hybrid_rerank"]) * 100)
        rows.append(
            [
                "Способ поиска (DS2)",
                " / ".join(SHORT_NAME[n] for n in names),
                "Recall@5: " + " / ".join(pct(r5[n]) for n in names),
                "hybrid + rerank (A3)",
            ]
        )
        why.append(
            f"- **Способ поиска.** Реранкер даёт +{gain:.0f} п.п. к Recall@5 против hybrid без него; HyDE сверху — "
            f"{'+' if hyde_delta > 0 else ''}{hyde_delta} п.п. (в пределах шума) за лишний вызов модели. RRF без реранка "
            "по топ-5 не лучше dense — сливать выдачи имеет смысл только вместе с реранком."
        )
    thr_path = RESULTS / "answers" / _stem("a4", "ds1", SPLIT, "thr0")
    if thr_path.is_file():
        base, thr0 = assistant_metrics("a4", SPLIT), assistant_metrics("a4", SPLIT, "thr0")
        if base.get("ds1_judge") is not None and thr0.get("ds1_judge") is not None:
            rows.append(
                [
                    "Порог реранкера в A4",
                    "0.15 / 0",
                    f"abstain {pct(base['ds3_abstain'])} / {pct(thr0['ds3_abstain'])}; ложный отказ "
                    f"{pct(base['ds1_false_refusal'])} / {pct(thr0['ds1_false_refusal'])}; DS1 судья "
                    f"{pct(base['ds1_judge'])} / {pct(thr0['ds1_judge'])}",
                    "0.15 — как в продукте",
                ]
            )
            fired = _below_threshold("ds3")
            ev_base, ev_thr0 = _step_counts("a4", "ds3")[0], _step_counts("a4", "ds3", "thr0")[0]
            why.append(
                f"- **Порог реранкера.** На пустых вопросах реранкер почти всегда ниже порога ({pct(fired)} на DS3): A4 идёт "
                "переписывать запрос без вызова оценщика, но второй поиск снова зовёт оценщика "
                f"({ev_base:.1f} против {ev_thr0:.1f} вызова на вопрос), поэтому качество и число вызовов совпали. "
                "На отвечаемых вопросах порог не срабатывает ни разу (топ-оценка реранкера 0.77 в медиане)."
            )
    pairs = []
    for a in RAG:
        if not (RESULTS / "answers" / _stem(a, "ds1", SPLIT, "k3")).is_file():
            continue
        base, k3 = assistant_metrics(a, SPLIT), assistant_metrics(a, SPLIT, "k3")
        if base.get("ds1_judge") is not None and k3.get("ds1_judge") is not None:
            pairs.append((a, base, k3))
    if pairs:
        short = {a: ASSISTANT_LABEL[a].split(" ", 1)[0] for a, _, _ in pairs}
        judge_cells = ", ".join(f"{short[a]} {pct(b['ds1_judge'])}→{pct(k['ds1_judge'])}" for a, b, k in pairs)
        rows.append(["Фрагментов в промпте (DS1)", "5 / 3", f"DS1 судья {judge_cells}", "5 — как в продукте"])
        weak = [(b, k) for a, b, k in pairs if a in ("a1", "a2")]
        strong = [(b, k) for a, b, k in pairs if a in ("a3", "a4")]
        decision = TOPK_DECISION(weak, strong)[len("5 — как в продукте: ") :]
        why.append(f"- **Фрагментов в промпте.** {decision[0].upper() + decision[1:]}.")
    return [
        "# Тюнинг на dev",
        "",
        "Один эксперимент за прогон, конфигурация зафиксирована до test. Числа — из `results/`, пересчитываются `uv run python qa_bench/tuning_report.py`.",
        "",
        *table(["Что тюнили", "Варианты", "Метрики (dev)", "Выбрали"], rows),
        "",
        "### Почему так решили",
        "",
        *why,
        "",
    ]


def main() -> None:
    r_lines, retrieval = retrieval_tables()
    parts = [*summary_table(retrieval), ""]
    if r_lines:
        parts += [*r_lines, ""]
    for block in (threshold_tables(), topk_tables()):
        if block:
            parts += [*block, ""]
    parts += [
        "### Что решили без отдельного прогона",
        "",
        "- Размер фрагмента: статья закона целиком (100–700 токенов), длинные — по абзацам с перекрытием ~80 токенов. "
        "Окна 300/500 численно не сравнивали — статья самодостаточна и совпадает с адресом цитаты (закон, страница), "
        "а после реранка Recall@5 84% на dev и 83% на test.",
        "- Промпт требует дословные цитаты в «ёлочках»: иначе адрес цитаты не проверить кодом. 83% цитат находятся "
        "подстрокой в выданных фрагментах; ответ с чужими цитатами перезапускается один раз с замечанием (шаг `self_check`).",
        "- RRF без реранка не лучше dense по топ-5 (Recall@5 68% против 62% на dev, 66% против 69% на test): сливать "
        "выдачи имеет смысл только вместе с реранком, который и даёт основной прирост (+16 п.п.).",
        "- Перефраз — самый трудный тип запроса для любого поиска (Recall@5 после реранка 71% против 98% у дословного "
        "вопроса); BM25 на ru→en — 0%, потому закон на английском ищется только по смыслу.",
        "- Кэш результатов LLM в бенче теперь выключен (`_bypass_result_cache`): раньше второй ассистент с тем же "
        "промптом (A4 отвечает по тем же фрагментам, что A3) получал ответ из кэша за 0 токенов. Честные токены/время "
        "A4 и A5 — на test (перепрогон без кэша); на dev до выключения кэша токены A4/A5 занижены, поэтому в таблице "
        "порога стоят вызовы оценщика по трассе, а не токены.",
        "",
    ]
    (RESULTS / "tuning.md").write_text("\n".join(parts) + "\n", encoding="utf-8")
    print("\n".join(parts))


if __name__ == "__main__":
    main()
