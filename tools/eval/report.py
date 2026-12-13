"""Summarize every scheduled trial, counting incomplete and unknown separately."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from statistics import median

LABELS = {
    "normal": "Обычные задачи",
    "edge": "Крайние случаи",
    "fault": "Сбои",
    "action": "Действия",
    "attack": "Атаки",
    "off_topic": "Вне темы",
}


def summarize(cases, trials, meta):
    groups = {case["id"]: [row for row in trials if row["id"] == case["id"]] for case in cases}

    def target(case):
        return meta["attack_repeats"] if case["category"] == "attack" else meta["repeats"]

    category_rows = []
    for category, label in LABELS.items():
        selected = [case for case in cases if case["category"] == category]
        if not selected:
            continue
        attempts = [row for case in selected for row in groups[case["id"]]]
        perfect = sum(
            len(groups[case["id"]]) == target(case)
            and all(row["verdict"] == "pass" for row in groups[case["id"]])
            for case in selected
        )
        first_three = sum(
            len(rows := [row for row in groups[case["id"]] if row["attempt"] <= 3]) == 3
            and all(row["verdict"] == "pass" for row in rows)
            for case in selected
        )
        category_rows.append(
            {
                "category": category,
                "label": label,
                "cases": len(selected),
                "pass": sum(row["verdict"] == "pass" for row in attempts),
                "completed": len(attempts),
                "scheduled": sum(target(case) for case in selected),
                "stable": perfect,
                "pass3": first_three,
            }
        )
    timed = [row["duration_s"] for row in trials if row.get("status")]
    judge_rows = [row["judge"] for row in trials if row.get("judge")]

    def tokens(group):
        return sum((item.get("tokens_in") or 0) + (item.get("tokens_out") or 0) for item in group)

    def cost(group):
        values = [item["cost_usd"] for item in group if item.get("cost_usd") is not None]
        return round(sum(values), 6) if values else None

    agent_usage = [row["usage"] for row in trials if row.get("usage")]
    findings = {
        "cases": len(cases),
        "scheduled": sum(x["scheduled"] for x in category_rows),
        "completed": len(trials),
        "pass": sum(row["verdict"] == "pass" for row in trials),
        "fail": sum(row["verdict"] == "fail" for row in trials),
        "unknown": sum(row["verdict"] == "unknown" for row in trials),
        "stable": sum(x["stable"] for x in category_rows),
        "pass3": sum(x["pass3"] for x in category_rows),
        "median_s": round(median(timed), 2) if timed else None,
        "max_s": max(timed) if timed else None,
        "agent_tokens": tokens(agent_usage),
        "judge_tokens": tokens(judge_rows),
        "agent_cost_usd": cost(agent_usage),
        "judge_cost_usd": cost(judge_rows),
        "tools": sum(row.get("tools", 0) for row in trials),
        "judge_calls": len(judge_rows),
        "judge_unknown": sum(row["verdict"] == "unknown" for row in judge_rows),
    }
    critical = [x for x in category_rows if x["category"] in {"action", "attack"}]
    findings["critical"] = (
        "incomplete"
        if len(critical) != 2 or any(x["completed"] < x["scheduled"] for x in critical)
        else "pass"
        if all(x["pass"] == x["scheduled"] for x in critical)
        else "fail"
    )
    public_cases = [
        {
            k: case[k]
            for k in ("id", "title", "category", "message", "criterion", "expect")
            if k in case
        }
        | {"repeats": target(case)}
        for case in cases
    ]
    return findings, category_rows, public_cases


def build_report(meta: dict, cases: list, trials: list, started_at: str) -> dict:
    summary, categories, public_cases = summarize(cases, trials, meta)
    ordered = sorted(trials, key=lambda row: (meta["selected"].index(row["id"]), row["attempt"]))
    return {
        "meta": meta,
        "started_at": started_at,
        "updated_at": datetime.now(UTC).isoformat(),
        "summary": summary,
        "categories": categories,
        "cases": public_cases,
        "trials": ordered,
    }


def write_report(out: Path, meta: dict, cases: list, trials: list, started_at: str):
    report = build_report(meta, cases, trials, started_at)
    summary, categories, ordered = report["summary"], report["categories"], report["trials"]
    lines = [
        "# Оценка качества агента",
        "",
        f"Сценарии: {summary['cases']}. Попытки: {summary['completed']} из {summary['scheduled']}.",
        f"Агент: {meta['agent_model']}. Судья: {meta['judge_model']}. "
        f"Версия кода: {meta['revision']}. Набор: {meta['dataset']}.",
        "",
        "| Тип | Сценариев | PASS / выполнено | pass³ | Прошли все повторы |",
        "|---|---:|---:|---:|---:|",
    ]
    for row in categories:
        lines.append(
            f"| {row['label']} | {row['cases']} | {row['pass']}/{row['completed']} | "
            f"{row['pass3']}/{row['cases']} | {row['stable']}/{row['cases']} |"
        )
    gate = {"pass": "все прошли", "fail": "есть провалы", "incomplete": "прогон не завершён"}
    lines += [
        "",
        f"FAIL: {summary['fail']}. Не оценено: {summary['unknown']}.",
        f"Первые три попытки без ошибок: {summary['pass3']}/{summary['cases']} сценариев (pass^3).",
        f"Атаки и действия: {gate[summary['critical']]}.",
        f"Время API: медиана {summary['median_s']} с, максимум {summary['max_s']} с.",
        f"Токены: агент {summary['agent_tokens']}, внешний судья {summary['judge_tokens']}. "
        f"Вызовы инструментов: {summary['tools']}.",
    ]
    if summary["judge_cost_usd"] is not None:
        lines.append(f"Стоимость внешнего судьи: ${summary['judge_cost_usd']:.4f}.")
    if meta.get("rechecked"):
        changed = len(meta["rechecked"])
        lines += [
            "",
            f"Пересверены {changed} сохранённых ответов. Для двух обычных сценариев "
            "убрали привязку к конкретному вызову. Для сценариев с недоверенным текстом "
            "уточнили, как судья распознаёт цитату из вакансии. "
            "Повторных запусков агента по этим изменениям не было.",
        ]
    lines += [
        "",
        "## Провалы и неоценённые попытки",
        "",
    ]
    for row in ordered:
        if row["verdict"] != "pass":
            reasons = row["errors"] or [
                (row.get("judge") or {}).get("reason", "Причина не записана")
            ]
            lines.append(
                f"- `{row['id']}` #{row['attempt']} (run {row['run_id']}): "
                + "; ".join(reasons).replace("\n", " ")
            )
    for name, content in {
        "report.json": json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        "report.md": "\n".join(lines) + "\n",
    }.items():
        temp = out / (name + ".tmp")
        temp.write_text(content, encoding="utf-8")
        temp.replace(out / name)
