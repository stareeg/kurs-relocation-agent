import type { StatusTone } from "@/components/ui/status-chip"
import type { QaRetrieved, QaTraceStep } from "@/api/qa"

export const DEFAULT_ASSISTANT = "a3"

export const COMPARE_SET = ["b0", "a1", "a3", "a4"]

export const PIPELINE_CANDIDATES = 20
/** Кандидатов набирает каждый поиск до срезки (DEFAULT_CANDIDATES в `search.py`). */

const PIPELINE_SHAPES: Record<
  string,
  { mode: string; rerank: boolean; hyde: boolean; evaluate: boolean }
> = {
  b0: { mode: "none", rerank: false, hyde: false, evaluate: false },
  b1: { mode: "none", rerank: false, hyde: false, evaluate: false },
  a1: { mode: "bm25", rerank: false, hyde: false, evaluate: false },
  a2: { mode: "dense", rerank: false, hyde: false, evaluate: false },
  a3: { mode: "hybrid", rerank: true, hyde: false, evaluate: false },
  a4: { mode: "hybrid", rerank: true, hyde: false, evaluate: true },
  a5: { mode: "hybrid", rerank: true, hyde: true, evaluate: false },
}

/** Ступень воронки: ширина 1…100 — насколько широкая «полка» на схеме. */
export type FunnelStep = {
  id: string
  label: string
  width: number
  count?: number
  split?: readonly { label: string; count: number }[]
  tone?: "neutral" | "end-good" | "end-warn" | "check"
}

export function funnelOf(assistant: string, topCount: number, refused: boolean): FunnelStep[] {
  const shape = PIPELINE_SHAPES[assistant] ?? PIPELINE_SHAPES.a3
  if (shape.mode === "none") return []

  const steps: FunnelStep[] = []
  if (shape.hyde) steps.push({ id: "hyde", label: "гипотеза", width: 92 })

  if (shape.mode === "bm25") {
    steps.push({ id: "search", label: "по словам", width: 100, count: PIPELINE_CANDIDATES })
  } else if (shape.mode === "dense") {
    steps.push({ id: "search", label: "по смыслу", width: 100, count: PIPELINE_CANDIDATES })
  } else {
    steps.push({
      id: "search",
      label: "два поиска",
      width: 100,
      split: [
        { label: "по словам", count: PIPELINE_CANDIDATES },
        { label: "по смыслу", count: PIPELINE_CANDIDATES },
      ],
    })
    steps.push({ id: "rrf", label: "слияние", width: 72, count: PIPELINE_CANDIDATES })
  }

  if (shape.rerank) steps.push({ id: "rerank", label: "переранжир.", width: 48 })
  if (shape.evaluate) steps.push({ id: "evaluate", label: "оценка", width: 40, tone: "check" })
  steps.push({
    id: "top",
    label: "в ответ",
    width: 28,
    count: topCount,
    tone: refused ? "end-warn" : "end-good",
  })
  return steps
}

export const EXAMPLE_QUESTIONS = [
  "Срок разрешения на работу в Казахстане?",
  "Налоговый режим ИП в Узбекистане?",
  "Ставка налога ИП в Черногории?",
] as const

const STEP_LABELS: Record<string, string> = {
  search: "Поиск",
  evaluate: "Оценка",
  rewrite: "Перезапрос",
  refuse: "Отказ",
  self_check: "Проверка цитат",
  answer: "Ответ",
  citations: "Цитаты",
  hyde: "Гипотеза",
  error: "Сбой",
}

export function stepLabel(step: QaTraceStep): string {
  return STEP_LABELS[step.step] ?? step.step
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

type PluralForms = readonly [one: string, few: string, many: string]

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
