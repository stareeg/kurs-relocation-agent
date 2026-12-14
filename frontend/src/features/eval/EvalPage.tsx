import { useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { ArrowDownToLine, ArrowLeft, Plus, Square } from "lucide-react"
import { Link, useSearchParams } from "react-router-dom"
import { Button } from "@/components/ui/button"
import { Progress } from "@/components/ui/progress"
import { useAuthStatusQuery } from "@/features/auth/use-auth-status"
import { EvalReport } from "./EvalReport"
import { EvalRunDialog } from "./EvalRunDialog"
import type { TrialView } from "./EvalTrial"
import {
  cancelRun,
  date,
  fetchHistory,
  fetchReport,
  fetchRun,
  runLabels,
  type SavedRun,
} from "./model"

const reports: Record<string, { root: string; label: string }> = {
  current: { root: "/eval/current", label: "После исправлений" },
  baseline: { root: "/eval", label: "Первый прогон" },
  demo: { root: "/eval/demo", label: "Демо-прогон" },
}
const historyKey = ["course-eval", "history"] as const
const savedKey = (id: number) => ["course-eval", "saved", id] as const

function downloadRun(saved: SavedRun) {
  const url = URL.createObjectURL(
    new Blob([JSON.stringify(saved.report, null, 2)], { type: "application/json" }),
  )
  const link = document.createElement("a")
  link.href = url
  link.download = `eval-${saved.id}.json`
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export function EvalPage() {
  const [params, setParams] = useSearchParams()
  const auth = useAuthStatusQuery()
  const admin = auth.data?.authed === true && auth.data?.is_admin === true
  const requested = params.get("run") ?? "current"
  const savedId =
    /^\d+$/.test(requested) && Number.isSafeInteger(Number(requested)) ? Number(requested) : null
  const published = Object.hasOwn(reports, requested) ? reports[requested] : reports.current
  const [newRun, setNewRun] = useState(false)
  const queryClient = useQueryClient()
  const history = useQuery({
    queryKey: historyKey,
    queryFn: ({ signal }) => fetchHistory(signal),
    enabled: admin,
    refetchInterval: (query) =>
      query.state.data?.some((row) => row.status === "running") ? 4000 : false,
  })
  const saved = useQuery({
    queryKey: savedKey(savedId ?? 0),
    queryFn: ({ signal }) => fetchRun(savedId ?? 0, signal),
    enabled: savedId != null && admin,
    refetchInterval: (query) => (query.state.data?.status === "running" ? 2000 : false),
    retry: false,
  })
  const staticReport = useQuery({
    queryKey: ["course-eval", published.root],
    queryFn: ({ signal }) => fetchReport(published.root, signal),
    enabled: savedId == null,
    refetchInterval: requested === "demo" ? 5000 : false,
    retry: false,
  })
  const active = history.data?.find((row) => row.status === "running")
  const report = savedId == null ? staticReport.data : admin ? saved.data?.report : undefined
  const error = savedId == null ? staticReport.error : admin ? saved.error : null
  const cancel = useMutation({
    mutationFn: cancelRun,
    onSuccess: (run) => {
      queryClient.setQueryData(savedKey(run.id), run)
      void queryClient.invalidateQueries({ queryKey: historyKey })
    },
  })

  function selectRun(value: string) {
    setParams(value === "current" ? {} : { run: value })
  }

  function selectCase(id: string, attempt?: number, view?: TrialView) {
    const next = new URLSearchParams(params)
    next.set("case", id)
    if (attempt != null) next.set("attempt", String(attempt))
    else next.delete("attempt")
    if (view) next.set("view", view)
    else next.delete("view")
    setParams(next, { replace: true, preventScrollReset: true })
  }

  function started(run: SavedRun) {
    queryClient.setQueryData(savedKey(run.id), run)
    void queryClient.invalidateQueries({ queryKey: historyKey })
    setNewRun(false)
    selectRun(String(run.id))
  }

  const latest = history.data ?? []
  const progress = savedId != null && admin ? saved.data : null
  const summary = report?.summary
  const attempt = Number(params.get("attempt")) || 0
  const requestedView = params.get("view")
  const view =
    requestedView === "trace" || requestedView === "checks" || requestedView === "answer"
      ? requestedView
      : null

  return (
    <main className="min-h-dvh bg-[#f5f7f3] px-3 py-5 text-foreground sm:px-7 sm:py-8">
      <div className="mx-auto grid max-w-6xl gap-3 sm:gap-4">
        <header className="grid grid-cols-[minmax(0,1fr)_auto] items-end gap-x-2 gap-y-1">
          <Link
            to="/chat"
            className="col-start-1 row-start-1 inline-flex w-fit items-center gap-1.5 self-center text-sm text-muted-foreground hover:text-emerald-900"
          >
            <ArrowLeft className="size-4" aria-hidden="true" /> Диалоги агента
          </Link>
          <h1 className="col-span-2 col-start-1 row-start-2 text-[1.75rem] leading-tight font-semibold tracking-tight sm:col-span-1 sm:text-[2.4rem]">
            Оценка качества
          </h1>
          {admin ? (
            <Button
              className="col-start-2 row-start-1 justify-self-end bg-[#1d5e4d] text-white hover:bg-[#164b3d] sm:row-start-2"
              onClick={() => setNewRun(true)}
            >
              <Plus aria-hidden="true" /> Новый прогон
            </Button>
          ) : (
            auth.data &&
            !auth.data.authed && (
              <Button
                asChild
                size="sm"
                variant="ghost"
                className="col-start-2 row-start-1 justify-self-end px-2 text-emerald-900 sm:row-start-2"
              >
                <Link to="/settings">Войти для запуска</Link>
              </Button>
            )
          )}
        </header>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex min-w-0 flex-wrap items-center gap-2.5">
            <label htmlFor="eval-report" className="sr-only text-sm font-medium sm:not-sr-only">
              Отчёт
            </label>
            <select
              id="eval-report"
              className="h-9 min-w-0 max-w-[min(53vw,30rem)] rounded-lg border border-[#dce5dc] bg-white px-2.5 text-sm focus-visible:outline-2 focus-visible:outline-ring sm:max-w-[min(65vw,30rem)]"
              value={
                savedId == null
                  ? requested === "baseline" || requested === "demo"
                    ? requested
                    : "current"
                  : requested
              }
              onChange={(e) => selectRun(e.target.value)}
            >
              <optgroup label="Контрольные прогоны">
                <option value="current">{reports.current.label}</option>
                <option value="baseline">{reports.baseline.label}</option>
                {requested === "demo" && <option value="demo">{reports.demo.label}</option>}
              </optgroup>
              {admin && latest.length > 0 && (
                <optgroup label="Мои прогоны">
                  {latest.map((row) => (
                    <option key={row.id} value={row.id}>
                      {row.title} · {date.format(new Date(row.started_at))} ·{" "}
                      {runLabels[row.status]}
                    </option>
                  ))}
                </optgroup>
              )}
              {savedId != null && !latest.some((row) => row.id === savedId) && (
                <option value={requested}>{progress?.title ?? `Прогон №${savedId}`}</option>
              )}
            </select>
            {admin && active && active.id !== savedId && (
              <Button variant="ghost" size="sm" onClick={() => selectRun(String(active.id))}>
                К активному прогону
              </Button>
            )}
          </div>
          {report &&
            (savedId == null ? (
              <Button asChild size="sm" variant="ghost" className="px-2 text-emerald-900">
                <a href={`${published.root}/report.md`} download={`eval-${requested}.md`}>
                  <ArrowDownToLine aria-hidden="true" /> Скачать отчёт
                </a>
              </Button>
            ) : (
              progress && (
                <Button
                  size="sm"
                  variant="ghost"
                  className="px-2 text-emerald-900"
                  onClick={() => downloadRun(progress)}
                >
                  <ArrowDownToLine aria-hidden="true" /> Скачать JSON
                </Button>
              )
            ))}
        </div>
        {admin && history.isError && (
          <p className="text-sm text-destructive" role="alert">
            История прогонов недоступна. {history.error.message}
          </p>
        )}
        {progress && summary && progress.status !== "completed" && (
          <section
            aria-label="Состояние прогона"
            className="flex flex-wrap items-center gap-3 rounded-xl border bg-white p-3"
          >
            <div className="min-w-36 flex-1">
              <p className="truncate text-sm font-semibold">{progress.title}</p>
              <p className="text-xs text-muted-foreground" aria-live="polite">
                {runLabels[progress.status]} · {summary.completed}/{summary.scheduled} попыток
              </p>
            </div>
            {progress.status === "running" && (
              <>
                <Progress
                  className="h-2 w-24 sm:w-40"
                  aria-label="Готовность прогона"
                  value={summary.scheduled ? (100 * summary.completed) / summary.scheduled : 0}
                />
                <Button
                  variant="outline"
                  size="sm"
                  disabled={cancel.isPending}
                  onClick={() => cancel.mutate(progress.id)}
                >
                  <Square aria-hidden="true" /> Остановить
                </Button>
                {cancel.isError && (
                  <p className="basis-full text-xs text-destructive" role="alert">
                    {cancel.error.message}
                  </p>
                )}
              </>
            )}
          </section>
        )}
        {report ? (
          <EvalReport
            key={savedId ?? published.root}
            report={report}
            caseId={params.get("case")}
            attempt={attempt}
            view={view}
            onSelect={selectCase}
            canDownloadDataset={admin && savedId != null}
          />
        ) : (
          <p
            className="rounded-xl border bg-white p-4 text-sm text-muted-foreground"
            role={error ? "alert" : "status"}
          >
            {savedId != null && auth.data && !admin
              ? "Прогон доступен автору после входа."
              : (error?.message ?? "Загружаем отчёт…")}
          </p>
        )}
      </div>
      {admin && (
        <EvalRunDialog open={newRun} onClose={() => setNewRun(false)} onStarted={started} />
      )}
    </main>
  )
}
