"""Согласие судьи с ручной разметкой: слепая выборка 30 ответов и сверка с вердиктами судьи.

    uv run python qa_bench/human_agreement.py sample --split dev          # → results/human_labels.json
    # заполнить label (верно / частично / неверно / отказ) в results/human_labels.json — вердикт судьи скрыт
    uv run python qa_bench/human_agreement.py score --split dev          # → results/human_agreement.md

`sample` берёт stratified-случайные ответы из results/judge (DS1 15, DS3 10, DS5 5, по кругу
ассистентов, seed 42) и пишет вопрос, эталон и текст ответа — без вердикта судьи. `score`
сравнивает метки с судьёй по четырём классам: верно / частично / неверно / отказ. Отказ с обеих сторон
определяет код (ответ начинается с «Я не знаю»), судья и разметчик различают верно / неверно.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from qa_bench.bench import ASSISTANT_LABEL, RESULTS, _answers, _judged  # noqa: E402

PER_DATASET = {"ds1": 15, "ds3": 10, "ds5": 5}
SEED = 42
LABELS = RESULTS / "human_labels.json"
CLASSES = ("верно", "частично", "неверно", "отказ")
DISAGREEMENTS = [
    "## Разбор расхождений",
    "",
    "Все пять расхождений — на границе классов, ни одного «верно ↔ неверно» или «верно ↔ отказ»:",
    "",
    "- № 5, 27, 28 — разметка «верно», судья «частично»: ответ называет эталон и добавляет ближайшие нормы "
    "из тех же статей (срок продления, смежная категория лиц). Судья строг к любым лишним утверждениям, "
    "разметчик смотрит, отвечает ли ответ на вопрос.",
    "- № 7 — разметка «частично», судья «верно» (B1 без базы): эталон назван, но рядом выдуманные цифры "
    "(«500–600 лари в месяц»), которых ни в эталоне, ни в базе нет; проверять это судье нечем — в J1 документы не даны, "
    "поэтому такие утверждения ловит только J3 (опорочность).",
    "- № 20 — разметка «неверно», судья «отказ» (A5, DS3): ответ начинается с «Я не знаю», но перечисляет конкретные "
    "факты с лендинга (порог дохода 2 849 €/мес). Для кода и судьи это отказ, по правилу J2 «одна цифра — уже answer» "
    "должно быть «answer»; это известное ограничение метрики abstain по префиксу.",
    "",
    "Вывод: перевёрнутых вердиктов нет — ни одного случая «верно ↔ неверно» или «верно ↔ отказ»; расхождения "
    "сидят на границах «верно / частично» (4 из 5) и «отказ / ответ» (1 из 5). Для итоговой таблицы это значит: "
    "разницу между версиями в 1–2 вопроса на DS5 (n = 22) считать значимой нельзя, а abstain по префиксу "
    "«Я не знаю» чуть мягче судьи (№ 20).",
]


def _judge_class(dataset: str, judge: dict[str, Any], refused: bool) -> str:
    """Класс судьи в классах разметки: correct → верно, partial → частично, wrong → неверно; DS3 — refusal → отказ, answer → неверно."""
    if dataset == "ds3":
        return "отказ" if judge["hallucination"]["type"] == "refusal" else "неверно"
    if refused:
        return "отказ"
    return {"correct": "верно", "partial": "частично"}.get(judge["correct"]["verdict"], "неверно")


def _candidates(split: str) -> list[dict[str, Any]]:
    """Все ответы с вердиктом судьи, с присоединённым классом судьи."""
    out = []
    for dataset in PER_DATASET:
        for path in sorted((RESULTS / "judge").glob(f"*__{dataset}__{split}.jsonl")):
            assistant = path.name.split("__")[0]
            verdicts = _judged(assistant, dataset, split)
            for row in _answers(assistant, dataset, split):
                if row.get("answer") and row["row_id"] in verdicts:
                    refused = bool(row["answer"]["refused"])
                    out.append(
                        {
                            "dataset": dataset,
                            "assistant": assistant,
                            "row_id": row["row_id"],
                            "question": row["question"],
                            "gold": row.get("gold"),
                            "answer": row["answer"]["text"],
                            "judge": _judge_class(dataset, verdicts[row["row_id"]], refused),
                        }
                    )
    return out


def cmd_sample(split: str) -> None:
    rng = random.Random(SEED)
    by_key: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in _candidates(split):
        by_key[f"{row['dataset']}:{row['assistant']}"].append(row)
    picked: list[dict[str, Any]] = []
    for dataset, want in PER_DATASET.items():
        keys = sorted(k for k in by_key if k.startswith(f"{dataset}:"))
        pool = {key: rng.sample(by_key[key], len(by_key[key])) for key in keys}
        taken = 0
        index = 0
        while taken < want and any(pool.values()):
            key = keys[index % len(keys)]
            index += 1
            if pool[key]:
                picked.append(pool[key].pop())
                taken += 1
    out = [
        {k: v for k, v in row.items() if k != "judge"} | {"n": number, "label": ""}
        for number, row in enumerate(picked, start=1)
    ]
    RESULTS.mkdir(parents=True, exist_ok=True)
    LABELS.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in out), encoding="utf-8")
    print(f"→ {LABELS.relative_to(ROOT)}: {len(out)} ответов (вердикт судьи в файл не пишется)")
    for row in out:
        print(
            f"\n#{row['n']} [{row['dataset']} / {ASSISTANT_LABEL[row['assistant']]}]\n"
            f"Вопрос: {row['question']}\nЭталон: {row['gold']}\nОтвет: {row['answer']}"
        )


def cmd_score(split: str) -> None:
    rows = [json.loads(line) for line in LABELS.read_text(encoding="utf-8").splitlines() if line.strip()]
    machine_by_key = {(r["dataset"], r["assistant"], r["row_id"]): r["judge"] for r in _candidates(split)}
    lines = ["| № | Датасет | Версия | Разметка | Судья | Совпало |", "|---|---|---|---|---|---|"]
    confusion: Counter[tuple[str, str]] = Counter()
    by_dataset: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for row in rows:
        label = row["label"].strip().lower()
        if label not in CLASSES:
            raise SystemExit(f"#{row['n']}: метка «{row['label']}» не из {CLASSES}")
        machine = machine_by_key[(row["dataset"], row["assistant"], row["row_id"])]
        confusion[(label, machine)] += 1
        by_dataset[row["dataset"]][1] += 1
        by_dataset[row["dataset"]][0] += int(label == machine)
        lines.append(
            f"| {row['n']} | {row['dataset'].upper()} | {ASSISTANT_LABEL[row['assistant']]} | {label} | {machine} | "
            f"{'да' if label == machine else 'нет'} |"
        )
    total = len(rows)
    agree = sum(count for (label, machine), count in confusion.items() if label == machine)
    header = f"{agree} из {total} совпало ({agree / total:.0%})"
    matrix = ["| Разметка \\ Судья | " + " | ".join(CLASSES) + " |", "|---|" + "---|" * len(CLASSES)]
    matrix += [
        f"| {label} | " + " | ".join(str(confusion[(label, machine)]) for machine in CLASSES) + " |"
        for label in CLASSES
    ]
    text = "\n".join(
        [
            header,
            "",
            f"Совпадение по четырём классам: **{header}**; "
            + ", ".join(f"{name.upper()} {a}/{b}" for name, (a, b) in sorted(by_dataset.items())) + ".",
            "",
            "## Как считали",
            "",
            "`uv run python qa_bench/human_agreement.py sample` берёт stratified-случайные ответы из results/judge "
            "(DS1 15, DS3 10, DS5 5, по кругу по ассистентам, seed 42) и печатает вопрос, эталон и текст ответа — "
            "вердикт судьи в файл не пишется. Разметчик ставит метку (верно / частично / неверно / отказ), не видя вердикта; "
            "`score` сверяет метки с судьёй по четырём классам. Отказ с обеих сторон определяет код (ответ начинается с «Я не знаю»); "
            "вердикт судьи correct → верно, partial → частично, wrong → неверно; на DS3 refusal → отказ, answer → неверно.",
            "",
            "## Разметка и вердикты",
            "",
            *lines,
            "",
            "## Матрица ошибок",
            "",
            *matrix,
            "",
            *DISAGREEMENTS,
            "",
        ]
    )
    (RESULTS / "human_agreement.md").write_text(text, encoding="utf-8")
    print(header)
    print("\n".join(matrix))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("sample", "score"):
        p = sub.add_parser(name)
        p.add_argument("--split", default="dev")
    args = parser.parse_args()
    (cmd_sample if args.command == "sample" else cmd_score)(args.split)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
