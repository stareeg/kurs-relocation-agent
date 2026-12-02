/**
 * Подписи и подсказки раздела «База знаний»: как назвать шаг трассы и источник кандидата,
 * какие вопросы предложить и какие версии сравнивать по умолчанию.
 */
import type { QaRetrieved, QaTraceStep } from "@/api/qa"

export const DEFAULT_ASSISTANT = "a3"

/** «Сравнить версии»: модель без базы, поиск по словам, гибрид и самопроверка. */
export const COMPARE_SET = ["b0", "a1", "a3", "a4"]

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

export function stepLabel(step: QaTraceStep): string {
  return STEP_LABELS[step.step] ?? step.step
}

export function sourceLabel(source: string): string {
  return SOURCE_LABELS[source] ?? source
}

export function fragmentAddress(hit: QaRetrieved): string {
  const pages =
    hit.page_start === hit.page_end ? `${hit.page_start}` : `${hit.page_start}–${hit.page_end}`
  return `${hit.doc}, стр. ${pages}`
}

export function assistantName(id: string, names: Record<string, string>): string {
  return names[id] ?? id
}

export function formatLatency(ms: number): string {
  return ms >= 1000 ? `${(ms / 1000).toFixed(1)} с` : `${ms} мс`
}

export const TRACE_STEPS = Object.keys(STEP_LABELS)
