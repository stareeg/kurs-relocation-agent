import type { StatusTone } from "@/components/ui/status-chip"
import type { QaRetrieved, QaTraceStep } from "@/api/qa"

export const DEFAULT_ASSISTANT = "a3"

export const COMPARE_SET = ["b0", "a1", "a3", "a4"]

export const PIPELINE_CANDIDATES = 20
/** Кандидатов набирает каждый поиск до срезки (DEFAULT_CANDIDATES в `search.py`). */

const PIPELINE_SHAPES: Record<string, { mode: string; rerank: boolean; hyde: boolean; evaluate: boolean }> = {
  b0: { mode: "none", rerank: false, hyde: false, evaluate: false },
  b1: { mode: "none", rerank: false, hyde: false, evaluate: false },
  a1: { mode: "bm25", rerank: false, hyde: false, evaluate: false },
  a2: { mode: "dense", rerank: false, hyde: false, evaluate: false },
  a3: { mode: "hybrid", rerank: true, hyde: false, evaluate: false },
  a4: { mode: "hybrid", rerank: true, hyde: false, evaluate: true },
  a5: { mode: "hybrid", rerank: true, hyde: true, evaluate: false },
}

export type PipelineStage = {
  id: string
  label: string
  rows?: readonly string[]
  count?: number
}

export function pipelineOf(assistant: string, topCount: number, refused: boolean): PipelineStage[] {
  const shape = PIPELINE_SHAPES[assistant] ?? PIPELINE_SHAPES.a3
  const stages: PipelineStage[] = [{ id: "question", label: "Вопрос" }]
  if (shape.hyde) stages.push({ id: "hyde", label: "Гипотеза" })
  if (shape.mode === "none") {
    stages.push({ id: "model", label: "Модель без базы" })
  } else if (shape.mode === "bm25") {
    stages.push({ id: "search", label: "BM25", count: PIPELINE_CANDIDATES })
  } else if (shape.mode === "dense") {
    stages.push({ id: "search", label: "Эмбеддинги", count: PIPELINE_CANDIDATES })
  } else {
    stages.push({
      id: "search",
      label: "Каналы",
      rows: [`BM25 · ${PIPELINE_CANDIDATES}`, `эмбеддинги · ${PIPELINE_CANDIDATES}`],
    })
    stages.push({ id: "rrf", label: "RRF", count: PIPELINE_CANDIDATES })
  }
  if (shape.rerank) stages.push({ id: "rerank", label: "Реранк" })
  if (shape.evaluate) stages.push({ id: "evaluate", label: "Оценка" })
  if (shape.mode !== "none") stages.push({ id: "top", label: "В промпт", count: topCount })
  stages.push({ id: "answer", label: refused ? "Отказ" : "Ответ" })
  return stages
}

export const EXAMPLE_QUESTIONS = [
  "На какой срок иностранцу в Казахстане выдают разрешение на работу?",
  "Какой налоговый режим есть у индивидуального предпринимателя в Узбекистане?",
  "Какая ставка налога на доходы у ИП в Черногории?",
] as const

const STEP_LABELS: Record<string, string> = {
  search: "Поиск",
  evaluate: "Оценка релевантности",
  rewrite: "Переписывание запроса",
  refuse: "Отказ",
  self_check: "Проверка цитат",
  answer: "Ответ",
  citations: "Цитаты",
  hyde: "Гипотетический ответ",
  error: "Сбой",
}

const SOURCE_LABELS: Record<string, string> = {
  bm25: "BM25",
  dense: "эмбеддинги",
  hybrid: "слияние RRF",
  rerank: "реранк",
}

type PluralForms = readonly [one: string, few: string, many: string]

export function stepLabel(step: QaTraceStep): string {
  return STEP_LABELS[step.step] ?? step.step
}

export function sourceLabel(source: string): string {
  return SOURCE_LABELS[source] ?? source
}

export type StepTone = StatusTone | "neutral"

export function stepTone(step: QaTraceStep): StepTone {
  if (step.step === "evaluate") {
    if (step.detail.startsWith("irrelevant")) return "bad"
    if (step.detail.startsWith("partial")) return "warn"
    return "good"
  }
  if (step.step === "refuse") return "warn"
  if (step.step === "self_check") return "warn"
  if (step.step === "error") return "bad"
  if (step.step === "citations") {
    const match = step.detail.match(/из них в документах: (\d+)/)
    const total = step.detail.match(/^Цитат: (\d+)/)
    if (match && total) return Number(match[1]) >= Number(total[1]) ? "good" : "bad"
  }
  return "neutral"
}

export function fragmentScorePct(score: number, max: number): number {
  if (max <= 0) return 0
  return Math.max(3, Math.round((score / max) * 100))
}

export function pagesLabel(start: number, end: number): string {
  return start === end ? `${start}` : `${start}–${end}`
}

export function fragmentAddress(hit: QaRetrieved): string {
  return `${hit.doc}, стр. ${pagesLabel(hit.page_start, hit.page_end)}`
}

export function assistantName(id: string, names: Record<string, string>): string {
  return names[id] ?? id
}

export function formatLatency(ms: number): string {
  return ms >= 1000 ? `${(ms / 1000).toFixed(1)} с` : `${ms} мс`
}

export function formatNumber(value: number): string {
  return value.toLocaleString("ru-RU")
}

export function countLabel(count: number, forms: PluralForms): string {
  const n = Math.abs(count) % 100
  const last = n % 10
  const form =
    n > 10 && n < 20
      ? forms[2]
      : last === 1
        ? forms[0]
        : last >= 2 && last <= 4
          ? forms[1]
          : forms[2]
  return `${formatNumber(count)} ${form}`
}
