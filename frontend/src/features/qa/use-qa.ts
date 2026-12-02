import { useState } from "react"
import { useMutation, useQuery } from "@tanstack/react-query"
import { askQa, compareQa, fetchQaAssistants, type QaAnswerResponse } from "@/api/qa"

const KEY = ["qa", "assistants"] as const

/** Версии ассистента для селектора: список статичный, обновляется редко. */
export function useQaAssistants() {
  return useQuery({ queryKey: KEY, queryFn: fetchQaAssistants, staleTime: 60_000 })
}

export type QaMode = "single" | "compare"

/** Один вопрос на экране: ответ одной версии или сравнение нескольких. */
export function useQaAsk() {
  const [result, setResult] = useState<QaAnswerResponse | null>(null)
  const [mode, setMode] = useState<QaMode | null>(null)
  const ask = useMutation({
    mutationFn: (req: { question: string; assistant: string }) =>
      askQa(req.question, req.assistant),
    onSuccess: (data) => {
      setResult(data)
      setMode("single")
    },
  })
  const compare = useMutation({
    mutationFn: (req: { question: string; assistants: string[] }) =>
      compareQa(req.question, req.assistants),
    onSuccess: (data) => {
      setResult(data)
      setMode("compare")
    },
  })
  const failure = ask.error ?? compare.error
  return {
    result,
    mode,
    busy: ask.isPending || compare.isPending,
    error: failure
      ? { message: failure instanceof Error ? failure.message : "Не удалось получить ответ" }
      : null,
    ask: ask.mutate,
    compare: compare.mutate,
  }
}
