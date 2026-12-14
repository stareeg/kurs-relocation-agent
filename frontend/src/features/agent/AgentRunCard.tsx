import { useState } from "react"
import { ChevronRight, Loader2, RotateCcw, Square } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Progress } from "@/components/ui/progress"
import { MarkdownView, type QuoteAction } from "@/components/markdown-view"
import type { AgentApprovalEdits } from "@/api/agent"
import { cn } from "@/lib/utils"
import type { RunView } from "./use-agent-runs"
import { ConfirmCard } from "./run-parts"
import {
  STATUS,
  TERMINAL,
  currentActivity,
  findQuoteVacancy,
  planProgress,
  runVacancies,
  summarize,
  type VacancyRef,
} from "./run-summary"
import { useSteadyActivity } from "./use-steady-activity"

function resultText(answer: string, completed: boolean) {
  const result = answer
    .replace(/^Данные уже есть, сравнение без новых вызовов\.[ \t]*\r?\n+/i, "")
    .replace(/^Шаг s\d+ выполнен[.:][ \t\r\n]*/i, "")
  if (!result.trim()) return answer
  const text = result === answer ? result : result.charAt(0).toUpperCase() + result.slice(1)
  // В старых успешных ответах после текста модели хранится сводка шагов.
  return completed
    ? text
        .replace(/\n\nЧто удалось:\r?\n- [\s\S]*$/, "")
        .replace(
          /^(Поиск (?:по|в) базе[^\r\n]*(?:недоступен|не сработал)[^\r\n]*(?:чтени|прочитал|по номеру|по id)[^\r\n]*)\r?\n(?:[ \t]*\r?\n)*([\s\S]+)/i,
          (_, note: string, findings: string) =>
            `${findings.trimEnd()}\n\n${note.replace(/:$/, ".")}`,
        )
    : text.replace(/\n\nЧто удалось:\r?\n(?=- )/, "\n\nЗавершённые шаги:\n")
}

export function AgentRunCard({
  view,
  showGoal = false,
  selected = false,
  vacancies,
  onShowWork,
  onApprove,
  onOpenVacancy,
  onRetry,
  retryDisabled = false,
  onStop,
}: {
  view: RunView
  showGoal?: boolean
  /** Этот запуск сейчас открыт в панели. */
  selected?: boolean
  vacancies?: Map<string, VacancyRef>
  onShowWork?: (runId: number) => void
  onApprove?: (
    runId: number,
    approved: boolean,
    actionId: string,
    edits?: AgentApprovalEdits,
  ) => void | Promise<void>
  /** Открыть карточку вакансии; `quote` — подсветить цитату в её тексте. */
  onOpenVacancy?: (vacancyId: string, quote?: string) => void
  onRetry?: (goal: string) => void
  retryDisabled?: boolean
  /** «Стоп» (A-9) у идущего запуска и у ждущего подтверждения. */
  onStop?: (runId: number) => Promise<void> | void
}) {
  const status = view.status
  const terminal = TERMINAL.includes(status)
  const working = status === "running" || status === "queued"
  const waiting = status === "waiting_approval" && view.card != null
  const summary = summarize(view.events)
  const progress = planProgress(view.plan, summary.currentStepId, !terminal)
  const activity = useSteadyActivity(
    working ? currentActivity(view.events, vacancies) : null,
    working,
    view.run.id,
  )
  const [stopping, setStopping] = useState(false)
  function stop() {
    if (!onStop || stopping) return
    setStopping(true)
    void Promise.resolve(onStop(view.run.id)).catch(() => setStopping(false))
  }

  const stepLine = progress.total > 0 ? `Шаг ${progress.current} из ${progress.total}` : null
  const doing = activity ?? (stepLine ? progress.currentTitle : null)
  const answer = view.answer ? resultText(view.answer, view.run.stop_reason === "answered") : null

  // Цитаты «…» в ответе ведут к месту в тексте вакансии (как цитаты оценки в «Вакансиях»):
  // ищем сначала среди вакансий запуска, потом по всей базе аккаунта.
  const preferred = answer ? runVacancies(view, summary, vacancies).map((v) => v.id) : []
  const quoteAction: QuoteAction | undefined =
    answer && onOpenVacancy && vacancies
      ? (quote) => {
          const vid = findQuoteVacancy(quote, vacancies, preferred)
          return vid ? () => onOpenVacancy(vid, quote) : null
        }
      : undefined

  return (
    <article className="space-y-3" aria-label="Ответ агента">
      {showGoal ? (
        <p className="whitespace-pre-wrap break-words text-base text-muted-foreground">
          {view.run.goal}
        </p>
      ) : null}

      {answer ? <MarkdownView markdown={answer} chat quoteAction={quoteAction} /> : null}

      {waiting ? (
        <ConfirmCard
          view={view}
          onApprove={onApprove}
          vacancies={vacancies}
          onOpenVacancy={onOpenVacancy}
        />
      ) : null}

      {!answer && view.error ? (
        <p role="alert" className="break-words text-sm text-status-bad-fg">
          {view.error}
        </p>
      ) : null}

      {working || (status === "waiting_approval" && !waiting) ? (
        <div className="space-y-2 rounded-lg bg-muted/50 px-3 py-2.5">
          <div className="flex items-start gap-2">
            <Loader2
              className="mt-0.5 size-4 shrink-0 animate-spin text-muted-foreground motion-reduce:animate-none"
              aria-hidden="true"
            />
            <p className="min-w-0 flex-1 text-sm font-medium" role="status">
              {working ? (
                <>
                  {stepLine ?? (status === "queued" ? "В очереди" : "Составляю план")}
                  {doing ? (
                    <span className="font-normal text-muted-foreground"> · {doing}</span>
                  ) : null}
                </>
              ) : (
                STATUS.waiting_approval.label
              )}
            </p>
          </div>
          {progress.total > 0 ? (
            <Progress value={progress.pct} aria-label="Прогресс плана" className="h-1" />
          ) : null}
        </div>
      ) : null}

      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        {!terminal && onStop ? (
          <Button size="sm" variant="outline" disabled={stopping} onClick={stop}>
            {stopping ? (
              <Loader2 className="animate-spin" aria-hidden="true" />
            ) : (
              <Square aria-hidden="true" />
            )}
            {stopping ? "Останавливаю…" : "Стоп"}
          </Button>
        ) : null}
        {onShowWork ? (
          <Button
            size="sm"
            variant={selected ? "secondary" : "ghost"}
            className={cn("px-2", !selected && "text-muted-foreground")}
            aria-expanded={selected}
            onClick={() => onShowWork(view.run.id)}
          >
            Ход работы <ChevronRight aria-hidden="true" />
          </Button>
        ) : null}
        {terminal && onRetry ? (
          <Button
            size="sm"
            variant="ghost"
            className="px-2 text-muted-foreground"
            disabled={retryDisabled}
            onClick={() => onRetry(view.run.goal)}
          >
            <RotateCcw aria-hidden="true" /> Повторить
          </Button>
        ) : null}
      </div>
    </article>
  )
}
