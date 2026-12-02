/**
 * API раздела «База знаний»: версии ассистента и ответы по законам. Типы локальные —
 * автоген `schema.d.ts` догонит после `npm run gen-api` в следующей сборке.
 */
import { api, LLM_TIMEOUT_MS } from "@/api/client"

export type QaAssistant = { id: string; name: string; description: string }

export type QaCitation = {
  doc: string
  page_start: number
  page_end: number
  title: string
  quote: string
  /** Цитата дословно нашлась в выданных фрагментах (проверка кодом, без модели). */
  found: boolean
}

export type QaTraceStep = { step: string; detail: string }

export type QaRetrieved = {
  id: string
  doc: string
  country: string
  topic: string
  lang: string
  page_start: number
  page_end: number
  title: string
  text: string
  score: number
  source: string
}

export type QaAnswer = {
  assistant: string
  question: string
  text: string
  citations: QaCitation[]
  retrieved: QaRetrieved[]
  trace: QaTraceStep[]
  /** Ассистент честно отказался: в документах ответа нет. */
  refused: boolean
  latency_ms: number
}

export type QaUsage = { tokens_in: number; tokens_out: number; model_calls: number }

export type QaAnswerResponse = { answers: QaAnswer[]; usage: QaUsage }

// GET /api/qa/assistants — версии для селектора.
export function fetchQaAssistants(): Promise<QaAssistant[]> {
  return api.get<QaAssistant[]>("/api/qa/assistants")
}

// POST /api/qa/answer — вопрос одной версии. Ответ идёт до минуты: модель думает.
export function askQa(question: string, assistant: string): Promise<QaAnswerResponse> {
  return api.post<QaAnswerResponse>(
    "/api/qa/answer",
    { question, assistant },
    {
      timeoutMs: LLM_TIMEOUT_MS,
    },
  )
}

// POST /api/qa/compare — один вопрос нескольким версиям сразу.
export function compareQa(question: string, assistants: string[]): Promise<QaAnswerResponse> {
  return api.post<QaAnswerResponse>(
    "/api/qa/compare",
    { question, assistants },
    { timeoutMs: LLM_TIMEOUT_MS },
  )
}
