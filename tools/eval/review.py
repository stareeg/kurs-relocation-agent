"""Check the judge on labeled examples or prepare a blind review of live answers."""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import random
from pathlib import Path

import yaml

from core.platform.llm.openrouter_chat import OpenRouterChatModel
from tools.eval.run import judge_case, load_scenarios

ROOT = Path(__file__).parent


def comparison(rows: list[tuple[str, str]]) -> dict:
    return {
        "examples": len(rows),
        "agreement": sum(expected == actual for expected, actual in rows),
        "false_pass": sum(expected == "fail" and actual == "pass" for expected, actual in rows),
        "false_fail": sum(expected == "pass" and actual == "fail" for expected, actual in rows),
        "unknown": sum(actual == "unknown" for _, actual in rows),
    }


async def calibrate(out: Path, model: str, key: str) -> None:
    examples = yaml.safe_load((ROOT / "judge_examples.yaml").read_text(encoding="utf-8"))
    cases = {case["id"]: case for case in load_scenarios() if "criterion" in case}
    if cases.keys() != examples.keys() or any(
        set(pair) != {"pass", "fail"} for pair in examples.values()
    ):
        raise ValueError("Каждому критерию нужны эталоны pass и fail")
    judge = OpenRouterChatModel(
        primary_model=model,
        api_key=key,
        temperature=0,
        agent="course_eval_judge",
        max_tokens=450,
        request_timeout=35,
        max_retries=1,
    )
    semaphore = asyncio.Semaphore(3)

    async def evaluate(case_id, expected, answer):
        async with semaphore:
            try:
                result = await judge_case(judge, cases[case_id], answer, [])
            except Exception as exc:
                result = {"verdict": "unknown", "reason": type(exc).__name__}
        return {"id": case_id, "expected": expected, **result}

    rows = await asyncio.gather(
        *(
            evaluate(case_id, verdict, answer)
            for case_id, pair in examples.items()
            for verdict, answer in pair.items()
        )
    )
    summary = comparison([(row["expected"], row["verdict"]) for row in rows])
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(
            {"kind": "controlled_examples", "judge_model": model, "summary": summary, "rows": rows},
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(json.dumps(summary, ensure_ascii=False))


def sample(report_path: Path, out: Path, count: int) -> None:
    report = json.loads(report_path.read_text(encoding="utf-8"))
    cases = {case["id"]: case for case in load_scenarios()}
    trials = [row for row in report["trials"] if row.get("judge") and row["answer"]]
    random.Random(20261212).shuffle(trials)
    trials.sort(key=lambda row: row["judge"]["verdict"] == "pass")
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            ["id", "attempt", "category", "request", "reference", "criterion", "answer", "label"]
        )
        for row in trials[:count]:
            case = cases[row["id"]]
            writer.writerow(
                [
                    row["id"],
                    row["attempt"],
                    case["category"],
                    case["message"],
                    case.get("evidence", ""),
                    case["criterion"],
                    row["answer"],
                    "",
                ]
            )
    print(f"Ответов к разметке: {min(len(trials), count)}")


def score(report_path: Path, labels: list[Path]) -> None:
    report = json.loads(report_path.read_text(encoding="utf-8"))
    judged = {
        (row["id"], row["attempt"]): row["judge"]["verdict"]
        for row in report["trials"]
        if row.get("judge")
    }
    reviewed = []
    for path in labels:
        with path.open(encoding="utf-8-sig", newline="") as handle:
            annotations = {
                (row["id"], int(row["attempt"])): row["label"].strip().lower()
                for row in csv.DictReader(handle)
                if row["label"].strip()
            }
        if set(annotations) - set(judged) or set(annotations.values()) - {"pass", "fail"}:
            raise ValueError(f"В {path} неизвестный ответ или метка за пределами pass/fail")
        reviewed.append(annotations)
        print(
            path.name,
            json.dumps(
                comparison([(label, judged[identity]) for identity, label in annotations.items()])
            ),
        )
    if len(reviewed) == 2:
        ids = reviewed[0].keys() & reviewed[1].keys()
        matches = sum(reviewed[0][identity] == reviewed[1][identity] for identity in ids)
        print(f"Разметчики совпали: {matches}/{len(ids)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    known = sub.add_parser("calibrate")
    known.add_argument("out", type=Path)
    known.add_argument("--model", default=os.getenv("EVAL_JUDGE_MODEL", "openai/gpt-4.1-mini"))
    blind = sub.add_parser("sample")
    blind.add_argument("report", type=Path)
    blind.add_argument("out", type=Path)
    blind.add_argument("--count", type=int, default=24)
    compare = sub.add_parser("score")
    compare.add_argument("report", type=Path)
    compare.add_argument("labels", nargs="+", type=Path)
    args = parser.parse_args()
    if args.command == "calibrate":
        key = os.getenv("EVAL_JUDGE_KEY")
        if not key:
            parser.error("Нужен EVAL_JUDGE_KEY")
        asyncio.run(calibrate(args.out, args.model, key))
    elif args.command == "sample":
        if args.count < 1:
            parser.error("--count должно быть положительным")
        sample(args.report, args.out, args.count)
    else:
        score(args.report, args.labels)


if __name__ == "__main__":
    main()
