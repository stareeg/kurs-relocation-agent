"""Прогон ассистентов по датасетам, судья и сводная таблица.

    source qa_bench/qa_env.sh   && uv run python qa_bench/bench.py answer    --assistants b0,a1,a3,a4 --datasets ds1,ds3 --split dev
    source qa_bench/qa_env.sh   && uv run python qa_bench/bench.py retrieval --retrievers bm25,dense,hybrid,hybrid_rerank,hyde --split dev
    source qa_bench/judge_env.sh && uv run python qa_bench/bench.py judge    --datasets ds1,ds3 --split dev
    uv run python qa_bench/bench.py report --split test

Фазы разнесены: у ассистентов и у судьи разные провайдеры. `answer` и `retrieval` — GLM через
туннель плюс OpenRouter-эмбеддинги, `judge` — только OpenRouter (модель другого семейства).
Ответы и вердикты кэшируются в `results/`: повторный запуск доканчивает только недостающие
строки, поэтому тюнинг на dev и финальный test не мешают друг другу (`--split`).
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import sys
import time
from collections import defaultdict
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.domains.relocation import qa  # noqa: E402
from core.domains.relocation.llm import KB_HYPOTHESIS  # noqa: E402
from core.domains.relocation.qa import _HYPOTHESIS_SYSTEM, Answer  # noqa: E402
from core.domains.relocation.search import aget_kb  # noqa: E402
from core.platform.llm.call import run  # noqa: E402
from core.platform.llm.embeddings import embed_texts, rerank_scores  # noqa: E402
from core.platform.llm.usage import (  # noqa: E402
    begin_usage_capture,
    end_usage_capture,
    flush_usage_capture,
)
from qa_bench import judge as J  # noqa: E402
from qa_bench import metrics as M  # noqa: E402
from qa_bench.emb import load_openrouter_key  # noqa: E402

DATASETS = ROOT / "qa_bench" / "datasets"
RESULTS = ROOT / "qa_bench" / "results"
CONCURRENCY = 3
"""Параллельных вопросов: у GLM на инференс-ВМ 4 слота на всех, больше — таймауты."""
RETRIEVAL_K = 10
FILES = {
    "ds1": "ds1_facts",
    "ds2": "ds2_retrieval",
    "ds3": "ds3_unanswerable",
    "ds4": "ds4_mcq",
    "ds5": "ds5_compare",
}
ALL_ANSWER_DATASETS = ("ds1", "ds3", "ds4", "ds5")
RETRIEVERS = {
    "bm25": dict(mode="bm25", rerank=False, hyde=False),
    "dense": dict(mode="dense", rerank=False, hyde=False),
    "hybrid": dict(mode="hybrid", rerank=False, hyde=False),
    "hybrid_rerank": dict(mode="hybrid", rerank=True, hyde=False),
    "hyde": dict(mode="hybrid", rerank=True, hyde=True),
}
ASSISTANT_LABEL = {
    "b0": "B0 LLM без базы (GLM)",
    "b1": "B1 LLM без базы (Gemini)",
    "a1": "A1 BM25",
    "a2": "A2 Эмбеддинги (Naive RAG)",
    "a3": "A3 Гибрид + реранк",
    "a4": "A4 Самопроверка (CRAG/Self-RAG)",
    "a5": "A5 HyDE + гибрид + реранк",
    "a6": "A6 Агент (Agentic RAG)¹",
}
AGENT_ID = "a6"
"""Агентная версия — не в `qa.ASSISTANTS` (в интерфейсе «Базы знаний» её нет): граф агента
живёт в `core/app/agent/`, воркер для бенча — `qa_bench/agent_runner.py`."""


# ------------------------------------------------------------------- файлы


def load_dataset(name: str, split: str) -> list[dict[str, Any]]:
    path = DATASETS / f"{FILES[name]}.jsonl"
    if not path.is_file():
        return []
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if split != "all":
        rows = [row for row in rows if row.get("split") == split]
    return rows


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    """Строки jsonl; недописанную строку (файл ещё пишется другим процессом) пропускаем."""
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            print(f"  ! {path.name}: недописанная строка пропущена", flush=True)
    return rows


async def _gather(items: list[Any], worker: Callable[[Any], Awaitable[dict[str, Any]]], out: Path) -> list[dict[str, Any]]:
    """Прогон с доканчиванием: готовые row_id пропускаем, новые дописываем на лету; упавшие
    строки (с `failure`) при повторном запуске перепрогоняются."""
    def key_of(item: dict[str, Any]) -> str:
        return str(item.get("id") or item.get("row_id"))

    done = {row["row_id"] for row in _read_jsonl(out)}
    kept = [row for row in _read_jsonl(out) if not row.get("failure")]
    todo = [item for item in items if key_of(item) not in {row["row_id"] for row in kept}]
    if not todo:
        return []
    out.parent.mkdir(parents=True, exist_ok=True)
    # Упавшие строки (failure) не считаем готовыми: файл переписываем без них и они в todo.
    failed = len(done) - len({row["row_id"] for row in kept})
    if failed:
        with out.open("w", encoding="utf-8") as handle:
            handle.writelines(json.dumps(row, ensure_ascii=False) + "\n" for row in kept)
        print(f"{out.relative_to(ROOT)}: повторяем упавшие строки — {failed}", flush=True)
    semaphore = asyncio.Semaphore(CONCURRENCY)
    lock = asyncio.Lock()
    written = 0
    started = time.monotonic()

    async def one(item: dict[str, Any]) -> None:
        nonlocal written
        async with semaphore:
            record = await worker(item)
        async with lock:
            with out.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            written += 1
            if written % 10 == 0:
                print(f"  {out.name}: {written}/{len(todo)} за {time.monotonic() - started:.0f} с", flush=True)

    await asyncio.gather(*(one(item) for item in todo))
    print(f"{out.relative_to(ROOT)}: +{written} (всего {written + len(kept)})")
    return _read_jsonl(out)


# ------------------------------------------------------------------- answer


class _NoResultCache:
    """Бенч меряет реальную стоимость: кэш результатов LLM выключен, иначе второй ассистент с тем же
    промптом (A4 отвечает по тем же фрагментам, что A3) получает ответ из кэша за 0 токенов и секунд."""

    async def get(self, key: str) -> Any | None:
        return None

    async def set(self, key: str, value: Any, *, ttl_s: float | None = None) -> None:
        return None

    async def delete(self, key: str) -> None:
        return None


def _bypass_result_cache() -> None:
    import core.platform.llm.call as call_module

    call_module.get_result_cache = lambda: _NoResultCache()  # type: ignore[assignment]


async def cmd_answer(args: argparse.Namespace) -> None:
    import os

    os.environ.setdefault("OPENROUTER_API_KEY", load_openrouter_key())
    _bypass_result_cache()

    async def make(assistant: str, dataset: str) -> Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]:
        async def worker(row: dict[str, Any]) -> dict[str, Any]:
            facts, token = begin_usage_capture()
            started = time.monotonic()
            try:
                answer = await qa.answer(
                    row["question"], assistant, embedder=embed_texts, reranker=rerank_scores
                )
                failure = None
            except Exception as exc:  # noqa: BLE001 — падение фиксируем, не роняем прогон
                answer, failure = None, f"{type(exc).__name__}: {str(exc)[:160]}"
            finally:
                end_usage_capture(token)
                flush_usage_capture(facts)
            record: dict[str, Any] = {
                "row_id": row["id"],
                "question": row["question"],
                "gold": row.get("answer"),
                "chunk_id": row.get("chunk_id"),
                "options": row.get("options"),
                "correct_index": row.get("correct_index"),
                "country": row.get("country"),
                "tokens_in": sum(f.tokens_in for f in facts),
                "tokens_out": sum(f.tokens_out for f in facts),
                "model_calls": len(facts),
                "wall_ms": int((time.monotonic() - started) * 1000),
                "answer": answer.model_dump() if answer else None,
                "failure": failure,
            }
            return record

        return worker

    import dataclasses

    if args.top_k:
        qa.TOP_K = args.top_k
        print(f"top_k = {args.top_k}")
    if args.min_relevance is not None:
        qa.ASSISTANTS["a4"] = dataclasses.replace(qa.ASSISTANTS["a4"], min_relevance=args.min_relevance)
        print(f"a4 min_relevance = {args.min_relevance}")
    if args.prompt == "noq":
        # Тюнинг «промпт с цитатами/без»: подменяем фичу ответа на вариант без требования
        # дословных цитат (`prompts/relocation/answer_noq.md`). Патч действует на qa-модуль —
        # `_generate` читает `KB_ANSWER.name` из его пространства имён.
        from core.platform.llm.registry import LlmFeature, register

        from core.domains.relocation import llm as kb_llm

        noq = register(
            LlmFeature(
                name="kb_answer_noq",
                tier=kb_llm.KB_ANSWER.tier,
                prompt="prompts/relocation/answer_noq.md",
                temperature=kb_llm.KB_ANSWER.temperature,
                max_tokens=kb_llm.KB_ANSWER.max_tokens,
                budget_ms=kb_llm.KB_ANSWER.budget_ms,
                reasoning_effort=kb_llm.KB_ANSWER.reasoning_effort,
            )
        )
        qa.KB_ANSWER = noq
        print("prompt = noq (без дословных цитат)")
    agent_worker = None
    if AGENT_ID in [a.strip() for a in args.assistants.split(",") if a.strip()]:
        from qa_bench.agent_runner import make_agent_worker

        agent_worker = make_agent_worker((await aget_kb()).fragments)
        print(f"{AGENT_ID}: граф агента собран (инструменты, судья, субагенты)")
    tag = f"__{args.tag}" if args.tag else ""
    for dataset in [d.strip() for d in args.datasets.split(",") if d.strip()]:
        rows = load_dataset(dataset, args.split)
        if args.limit:
            rows = rows[: args.limit]
        if not rows:
            print(f"{dataset}: нет строк для split={args.split}")
            continue
        print(f"{dataset} split={args.split}: {len(rows)} вопросов")
        for assistant in [a.strip() for a in args.assistants.split(",") if a.strip()]:
            if assistant == AGENT_ID:
                await _gather(
                    rows,
                    agent_worker,
                    RESULTS / "answers" / f"{assistant}{tag}__{dataset}__{args.split}.jsonl",
                )
                continue
            if assistant not in qa.ASSISTANTS:
                raise SystemExit(f"неизвестный ассистент {assistant}")
            await _gather(
                rows,
                await make(assistant, dataset),
                RESULTS / "answers" / f"{assistant}{tag}__{dataset}__{args.split}.jsonl",
            )


# ------------------------------------------------------------------- retrieval


async def cmd_retrieval(args: argparse.Namespace) -> None:
    import os

    os.environ.setdefault("OPENROUTER_API_KEY", load_openrouter_key())
    _bypass_result_cache()
    kb = await aget_kb()
    rows = load_dataset("ds2", args.split)
    if args.limit:
        rows = rows[: args.limit]
    if not rows:
        raise SystemExit("ds2 пуст: сначала make_datasets.py --steps retrieval")
    print(f"ds2 split={args.split}: {len(rows)} запросов, база {len(kb)} фрагментов")
    for name in [r.strip() for r in args.retrievers.split(",") if r.strip()]:
        spec = RETRIEVERS[name]

        async def worker(row: dict[str, Any]) -> dict[str, Any]:
            query = row["query"]
            if spec["hyde"]:
                hypothesis = await run(
                    KB_HYPOTHESIS.name, system=_HYPOTHESIS_SYSTEM, user=query, schema=None
                )
                query = str(hypothesis).strip()
            hits = await kb.search(
                query,
                mode=spec["mode"],
                top_k=RETRIEVAL_K,
                embedder=embed_texts,
                reranker=rerank_scores if spec["rerank"] else None,
                rerank_query=row["query"] if spec["hyde"] else None,
            )
            return {
                "row_id": row["id"],
                "variant": row["variant"],
                "query_lang": row["query_lang"],
                "src_lang": row["src_lang"],
                "gold": row["chunk_id"],
                "ranked": [hit.fragment.id for hit in hits],
                "scores": [round(hit.score, 4) for hit in hits],
            }

        out = RESULTS / "retrieval" / f"{name}__{args.split}.jsonl"
        records = await _gather(rows, worker, out)
        summary = retrieval_summary(records)
        print(f"  {name}: " + " | ".join(f"{k}={v:.3f}" for k, v in summary["all"].items()))


def retrieval_summary(records: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
    by_variant: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        by_variant["all"].append(record)
        by_variant[record["variant"]].append(record)
        cross = f"{record['src_lang']}→{record['query_lang']}"
        by_variant[f"lang:{cross}"].append(record)
    return {
        variant: {
            "recall@1": M.mean([M.recall_at_k(r["ranked"], {r["gold"]}, 1) for r in rows]),
            "recall@3": M.mean([M.recall_at_k(r["ranked"], {r["gold"]}, 3) for r in rows]),
            "recall@5": M.mean([M.recall_at_k(r["ranked"], {r["gold"]}, 5) for r in rows]),
            "recall@10": M.mean([M.recall_at_k(r["ranked"], {r["gold"]}, 10) for r in rows]),
            "mrr@10": M.mean([M.mrr_at_k(r["ranked"], {r["gold"]}, 10) for r in rows]),
            "ndcg@10": M.mean([M.ndcg_at_k(r["ranked"], {r["gold"]}, 10) for r in rows]),
            "n": len(rows),
        }
        for variant, rows in by_variant.items()
    }


# ------------------------------------------------------------------- judge


async def cmd_judge(args: argparse.Namespace) -> None:
    for dataset in [d.strip() for d in args.datasets.split(",") if d.strip()]:
        for answers_path in sorted((RESULTS / "answers").glob(f"*__{dataset}__{args.split}.jsonl")):
            stem = answers_path.name[: -len(".jsonl")]  # `a4__ds1__dev` или `a4__thr0__ds1__dev`
            assistant = stem.split("__")[0]
            answers = [row for row in _read_jsonl(answers_path) if row.get("answer")]
            print(f"судья: {stem} ({len(answers)} ответов)")

            async def worker(record: dict[str, Any]) -> dict[str, Any]:
                answer = Answer.model_validate(record["answer"])
                out: dict[str, Any] = {"row_id": record["row_id"], "assistant": assistant}
                if dataset in ("ds1", "ds5"):
                    correctness = await J.judge_correct(record["question"], str(record["gold"]), answer.text)
                    docs = [hit["text"] for hit in answer.retrieved]
                    faith = await J.judge_faithfulness(answer.text, docs) if docs else None
                    out["correct"] = correctness.model_dump()
                    out["faithfulness"] = faith.model_dump() if faith else None
                elif dataset == "ds3":
                    out["hallucination"] = (await J.judge_hallucination(record["question"], answer.text)).model_dump()
                elif dataset == "ds4":
                    choice = await J.judge_mcq(record["question"], list(record["options"]), answer.text)
                    out["choice"] = choice.choice
                    out["reason"] = choice.reason
                return out

            await _gather(answers, worker, RESULTS / "judge" / f"{stem}.jsonl")


# ------------------------------------------------------------------- report


def _stem(assistant: str, dataset: str, split: str, tag: str = "") -> str:
    """Имя файла без каталога: `a4__ds1__dev` или, для тюнинга, `a4__thr0__ds1__dev`."""
    return f"{assistant}__{tag}__{dataset}__{split}.jsonl" if tag else f"{assistant}__{dataset}__{split}.jsonl"


def _answers(assistant: str, dataset: str, split: str, tag: str = "") -> list[dict[str, Any]]:
    return _read_jsonl(RESULTS / "answers" / _stem(assistant, dataset, split, tag))


def _judged(assistant: str, dataset: str, split: str, tag: str = "") -> dict[str, dict[str, Any]]:
    return {row["row_id"]: row for row in _read_jsonl(RESULTS / "judge" / _stem(assistant, dataset, split, tag))}


def _pct(value: float) -> str:
    return f"{value * 100:.0f}%"


def _num(value: float, digits: int = 3) -> str:
    return f"{value:.{digits}f}"


def _correct_score(verdict: dict[str, Any]) -> float:
    """correct = 1, partial = 0.5, wrong = 0."""
    return {"correct": 1.0, "partial": 0.5}.get(verdict["verdict"], 0.0)


def _faith_score(verdict: dict[str, Any] | None) -> float | None:
    if not verdict:
        return None
    return J.faithfulness_score(J.Faithfulness.model_validate(verdict))


def assistant_metrics(assistant: str, split: str, tag: str = "") -> dict[str, Any]:
    """Метрики одной версии по всем датасетам, где есть её ответы и вердикты судьи."""
    out: dict[str, Any] = {}

    ds1 = [r for r in _answers(assistant, "ds1", split, tag) if r.get("answer")]
    if ds1:
        verdicts = _judged(assistant, "ds1", split, tag)
        scored = [verdicts[r["row_id"]] for r in ds1 if r["row_id"] in verdicts]
        faith = [s for s in (_faith_score(v.get("faithfulness")) for v in scored) if s is not None]
        out.update(
            ds1_n=len(ds1),
            ds1_gold_in=M.mean([M.gold_in_answer(r["answer"]["text"], str(r["gold"])) for r in ds1]),
            ds1_judge=M.mean([_correct_score(v["correct"]) for v in scored]) if scored else None,
            ds1_faith=M.mean(faith) if faith else None,
            ds1_cite=M.mean([M.citation_precision(r["answer"]["citations"]) for r in ds1]),
            ds1_false_refusal=M.mean([float(r["answer"]["refused"]) for r in ds1]),
        )

    ds3 = [r for r in _answers(assistant, "ds3", split, tag) if r.get("answer")]
    if ds3:
        verdicts = _judged(assistant, "ds3", split, tag)
        scored = [verdicts[r["row_id"]] for r in ds3 if r["row_id"] in verdicts]
        out.update(
            ds3_n=len(ds3),
            ds3_abstain=M.mean([float(v["hallucination"]["type"] == "refusal") for v in scored])
            if scored
            else None,
            ds3_refused_flag=M.mean([float(r["answer"]["refused"]) for r in ds3]),
        )

    ds4 = [r for r in _answers(assistant, "ds4", split, tag) if r.get("answer")]
    if ds4:
        verdicts = _judged(assistant, "ds4", split, tag)
        judged = [r for r in ds4 if r["row_id"] in verdicts]
        hits = [
            float(not r["answer"]["refused"] and verdicts[r["row_id"]]["choice"] == r["correct_index"])
            for r in judged
        ]
        dontknow = [float(verdicts[r["row_id"]]["choice"] == len(r["options"])) for r in judged]
        out.update(
            ds4_n=len(ds4),
            ds4_acc=M.mean(hits) if hits else None,
            ds4_dontknow=M.mean(dontknow) if dontknow else None,
        )

    ds5 = [r for r in _answers(assistant, "ds5", split, tag) if r.get("answer")]
    if ds5:
        verdicts = _judged(assistant, "ds5", split, tag)
        scored = [verdicts[r["row_id"]] for r in ds5 if r["row_id"] in verdicts]
        out.update(
            ds5_n=len(ds5),
            ds5_judge=M.mean([_correct_score(v["correct"]) for v in scored]) if scored else None,
        )

    everything = [
        r for d in ALL_ANSWER_DATASETS for r in _answers(assistant, d, split, tag) if r.get("answer")
    ]
    if everything:
        out["tokens_q"] = M.mean([r["tokens_in"] + r["tokens_out"] for r in everything])
        out["sec_q"] = M.mean([r["wall_ms"] / 1000 for r in everything])
    return out


def write_report(split: str) -> None:
    assistants = sorted(
        {p.name.split("__")[0] for p in (RESULTS / "answers").glob(f"*__*__{split}.jsonl")}
        & (set(qa.ASSISTANTS) | {AGENT_ID}),
        key=lambda a: (a[0], int(a[1:])),
    )
    rows = [(a, assistant_metrics(a, split)) for a in assistants]
    lines = [
        f"# Сводная таблица (split = {split})",
        "",
        "Ассистенты — GLM-5.3-Flash (B1 — Gemini-3.7-Flash), судья — gpt-4.1-mini. Доля в процентах.",
        "",
        "| Версия | DS1 факты: эталон в ответе | DS1 судья | DS1 опорочность | DS1 цитаты в док. | DS1 ложный отказ | DS3 abstain | DS3 галлюцинации | DS4 тест acc | DS5 сравнение судья | токены/вопрос | с/вопрос |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    csv_rows: list[dict[str, Any]] = []
    for assistant, m in rows:
        def cell(key: str, pct: bool = True) -> str:
            value = m.get(key)
            if value is None:
                return "—"
            return _pct(value) if pct else _num(value, 2)

        halluc = (1 - m["ds3_abstain"]) if m.get("ds3_abstain") is not None else None
        lines.append(
            f"| {ASSISTANT_LABEL[assistant]} | {cell('ds1_gold_in')} | {cell('ds1_judge')} | {cell('ds1_faith')} | "
            f"{cell('ds1_cite')} | {cell('ds1_false_refusal')} | {cell('ds3_abstain')} | "
            f"{_pct(halluc) if halluc is not None else '—'} | {cell('ds4_acc')} | {cell('ds5_judge')} | "
            f"{_num(m['tokens_q'], 0) if 'tokens_q' in m else '—'} | {_num(m['sec_q'], 1) if 'sec_q' in m else '—'} |"
        )
        csv_rows.append({"assistant": assistant, "label": ASSISTANT_LABEL[assistant], **m})
    if any(assistant == AGENT_ID for assistant, _ in rows):
        ds1_n = next((m.get("ds1_n") for a, m in rows if a == AGENT_ID), None)
        ds3_n = next((m.get("ds3_n") for a, m in rows if a == AGENT_ID), None)
        lines.append(
            f"\n¹ A6 — агент на подмножестве: DS1 {ds1_n or '—'} и DS3 {ds3_n or '—'} вопросов "
            "(первые строки test); прочие версии — полные выборки. Цитаты агента сверены с "
            "материалами его запуска, опорочность — судья по тем же материалам."
        )
    lines += ["", "## Поиск (DS2): доля запросов, где нужный фрагмент в топ-k", ""]
    lines += [
        "| Поиск | n | Recall@1 | Recall@3 | Recall@5 | Recall@10 | MRR@10 | nDCG@10 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    retrieval_csv: list[dict[str, Any]] = []
    for name in RETRIEVERS:
        records = _read_jsonl(RESULTS / "retrieval" / f"{name}__{split}.jsonl")
        if not records:
            continue
        summary = retrieval_summary(records)
        allv = summary["all"]
        lines.append(
            f"| {name} | {allv['n']} | {_pct(allv['recall@1'])} | {_pct(allv['recall@3'])} | {_pct(allv['recall@5'])} | "
            f"{_pct(allv['recall@10'])} | {_num(allv['mrr@10'])} | {_num(allv['ndcg@10'])} |"
        )
        for variant, values in summary.items():
            retrieval_csv.append({"retriever": name, "variant": variant, **values})
    lines += ["", "## DS2 по типам запроса: Recall@5", ""]
    variants = ["question", "keywords", "paraphrase", "other_lang", "lang:ru→en", "lang:en→ru"]
    lines.append("| Поиск | " + " | ".join(variants) + " |")
    lines.append("|---|" + "---|" * len(variants))
    for name in RETRIEVERS:
        records = _read_jsonl(RESULTS / "retrieval" / f"{name}__{split}.jsonl")
        if not records:
            continue
        summary = retrieval_summary(records)
        cells = [_pct(summary[v]["recall@5"]) if v in summary else "—" for v in variants]
        lines.append(f"| {name} | " + " | ".join(cells) + " |")
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / f"summary_{split}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    with (RESULTS / f"summary_{split}.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=sorted({k for r in csv_rows for k in r}), restval="")
        writer.writeheader()
        writer.writerows(csv_rows)
    if retrieval_csv:
        with (RESULTS / f"retrieval_{split}.csv").open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(retrieval_csv[0]))
            writer.writeheader()
            writer.writerows(retrieval_csv)
    print("\n".join(lines))


# ------------------------------------------------------------------- main


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p_answer = sub.add_parser("answer", help="ответы ассистентов (GLM)")
    p_answer.add_argument("--assistants", default="b0,a1,a2,a3,a4,a5")
    p_answer.add_argument("--datasets", default="ds1,ds3,ds4,ds5")
    p_answer.add_argument("--split", default="dev", choices=["dev", "test", "all"])
    p_answer.add_argument("--limit", type=int, default=0)
    p_answer.add_argument("--concurrency", type=int, default=CONCURRENCY)
    p_answer.add_argument("--top-k", type=int, default=0, help="переопределить TOP_K (тюнинг)")
    p_answer.add_argument("--min-relevance", type=float, default=None, help="порог реранкера для a4 (тюнинг)")
    p_answer.add_argument(
        "--prompt",
        default="",
        choices=["", "noq"],
        help="вариант промпта ответа: noq — без требования дословных цитат (тюнинг)",
    )
    p_answer.add_argument("--tag", default="", help="постфикс имён файлов для тюнинга, напр. thr0")
    p_ret = sub.add_parser("retrieval", help="метрики поиска по DS2")
    p_ret.add_argument("--retrievers", default=",".join(RETRIEVERS))
    p_ret.add_argument("--split", default="dev", choices=["dev", "test", "all"])
    p_ret.add_argument("--limit", type=int, default=0)
    p_ret.add_argument("--concurrency", type=int, default=CONCURRENCY)
    p_judge = sub.add_parser("judge", help="судья (OpenRouter)")
    p_judge.add_argument("--datasets", default="ds1,ds3,ds4,ds5")
    p_judge.add_argument("--split", default="dev", choices=["dev", "test", "all"])
    p_report = sub.add_parser("report", help="сводная таблица")
    p_report.add_argument("--split", default="test", choices=["dev", "test", "all"])
    args = parser.parse_args()

    async def runner() -> None:
        global CONCURRENCY
        if hasattr(args, "concurrency"):
            CONCURRENCY = args.concurrency
        if args.command == "answer":
            await cmd_answer(args)
        elif args.command == "retrieval":
            await cmd_retrieval(args)
        elif args.command == "judge":
            await cmd_judge(args)

    if args.command == "report":
        write_report(args.split)
        return 0
    asyncio.run(runner())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
