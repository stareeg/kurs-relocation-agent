import { useMemo, useRef, useState } from "react"
import { useMutation, useQuery } from "@tanstack/react-query"
import { askQa, compareQa, fetchQaAssistants, type QaAnswerResponse } from "@/api/qa"

const KEY = ["qa", "assistants"] as const

export function useQaAssistants() {
  return useQuery({ queryKey: KEY, queryFn: fetchQaAssistants, staleTime: 60_000 })
}

export type QaMode = "single" | "compare"

type QaRequest =
  | { kind: "single"; question: string; assistant: string }
  | { kind: "compare"; question: string; assistants: string[] }

export function useQaAsk() {
  const [result, setResult] = useState<QaAnswerResponse | null>(null)
  const [resultId, setResultId] = useState(0)
  const [mode, setMode] = useState<QaMode | null>(null)
  const lastRequest = useRef<QaRequest | null>(null)
  const mutation = useMutation({
    mutationFn: (req: QaRequest) =>
      req.kind === "single"
        ? askQa(req.question, req.assistant)
        : compareQa(req.question, req.assistants),
    onSuccess: (data) => {
      setResult(data)
      setResultId((id) => id + 1)
    },
  })
  const failure = mutation.error
  const error = useMemo(
    () =>
      failure
        ? { message: failure instanceof Error ? failure.message : "Не удалось получить ответ" }
        : null,
    [failure],
  )

  function send(req: QaRequest) {
    lastRequest.current = req
    setMode(req.kind)
    mutation.mutate(req)
  }

  return {
    result,
    resultId,
    mode,
    busy: mutation.isPending,
    error,
    ask: (req: { question: string; assistant: string }) => send({ kind: "single", ...req }),
    compare: (req: { question: string; assistants: string[] }) => send({ kind: "compare", ...req }),
    retry: () => {
      if (lastRequest.current) mutation.mutate(lastRequest.current)
    },
  }
}
