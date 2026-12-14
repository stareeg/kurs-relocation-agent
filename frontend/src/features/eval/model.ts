import { api, apiFetch } from "@/api/client"

export type Verdict = "pass" | "fail" | "unknown"
export type Usage = { tokens_in?: number; tokens_out?: number; cost_usd?: number | null }
export type Trial = {
  id: string
  attempt: number
  verdict: Verdict
  run_id: number | null
  stop_reason?: string
  duration_s?: number
  answer: string
  errors: string[]
  check_passed: boolean | null
  usage?: Usage
  judge: ({ verdict: Verdict; reason: string } & Usage) | null
  state?: { pending: boolean; before: unknown[]; after?: unknown[]; repeat_http?: number }
  trace: {
    type: string
    tool?: string
    title?: string
    step_title?: string
    brief?: string
    reason?: string
    ok?: boolean
    error_type?: string
    source_read?: boolean
  }[]
}

export type Category = {
  category: string
  label: string
  cases: number
  pass: number
  completed: number
  scheduled: number
  pass3: number
}

export type Case = {
  id: string
  title: string
  category: string
  message: string
  criterion?: string
  expect?: {
    called?: string[]
    called_any?: string[]
    pending?: string
    vacancy?: string
    no_tools?: boolean
  }
  repeats: number
}

export type Summary = {
  cases: number
  scheduled: number
  completed: number
  pass: number
  fail: number
  unknown: number
  pass3: number
  median_s: number | null
  max_s: number | null
  agent_tokens: number
  judge_tokens: number
  agent_cost_usd: number | null
  judge_cost_usd: number | null
}

export type Report = {
  meta: {
    schema: number
    revision: string
    dataset: string
    dataset_version?: string | null
    agent_model: string
    judge_model: string
  }
  updated_at: string
  summary: Summary
  categories: Category[]
  cases: Case[]
  trials: Trial[]
}

export type RunStatus = "running" | "completed" | "cancelled" | "failed"
export type SavedRun = { id: number; title: string; status: RunStatus; report: Report }
export type HistoryItem = Pick<SavedRun, "id" | "title" | "status"> & {
  started_at: string
  summary: Summary
}
export type Catalog = {
  cases: { id: string; title: string; category: string; label: string }[]
  unavailable: string | null
}
export type Dataset = {
  version: string
  filename: string
  count: number
  digest?: string
  uploaded_at?: string
}
export type RunInput =
  | { mode: "course"; cases: string[]; repeats: 1 | 3; dataset_version: string }
  | {
      mode: "custom"
      title: string
      message: string
      criterion: string
      fixtures: "empty" | "pebble" | "comparison"
      profile: boolean
      repeats: 1 | 3
    }

export const verdictLabels = { pass: "PASS", fail: "FAIL", unknown: "Без оценки" }
export const runLabels = {
  running: "Выполняется",
  completed: "Завершён",
  cancelled: "Остановлен",
  failed: "Прерван сервером",
}
export const number = new Intl.NumberFormat("ru-RU")
export const date = new Intl.DateTimeFormat("ru-RU", { dateStyle: "medium", timeStyle: "short" })
const decimal = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 1 })

export function duration(value?: number | null) {
  return value == null ? "—" : `${decimal.format(value)} с`
}

export function countTokens(usage: Usage | null | undefined) {
  return usage ? number.format((usage.tokens_in ?? 0) + (usage.tokens_out ?? 0)) : "—"
}

export function fetchCatalog(version: string) {
  return apiFetch<Catalog>(`/api/eval/catalog?version=${encodeURIComponent(version)}`)
}

export function fetchDatasets() {
  return apiFetch<Dataset[]>("/api/eval/datasets")
}

export function uploadDataset(file: File) {
  const form = new FormData()
  form.append("file", file)
  return api.upload<Dataset>("/api/eval/datasets", form)
}

export function datasetFile(version: string) {
  return `/api/eval/datasets/${encodeURIComponent(version)}/file`
}

export function fetchHistory(signal: AbortSignal) {
  return apiFetch<HistoryItem[]>("/api/eval/runs", { signal })
}

export function fetchRun(id: number, signal: AbortSignal) {
  return apiFetch<SavedRun>(`/api/eval/runs/${id}`, { signal })
}

export function startRun(input: RunInput) {
  return apiFetch<SavedRun>("/api/eval/runs", { method: "POST", body: JSON.stringify(input) })
}

export function cancelRun(id: number) {
  return apiFetch<SavedRun>(`/api/eval/runs/${id}/cancel`, { method: "POST" })
}

export async function fetchReport(root: string, signal: AbortSignal) {
  const response = await fetch(`${root}/report.json`, { cache: "no-store", signal })
  if (!response.ok) throw new Error("Отчёт ещё недоступен.")
  const data = (await response.json()) as Report
  if (data.meta?.schema !== 1 || !data.summary || !Array.isArray(data.trials)) {
    throw new Error("Формат отчёта не поддерживается.")
  }
  return data
}
