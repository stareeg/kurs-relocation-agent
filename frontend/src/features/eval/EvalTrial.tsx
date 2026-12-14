import { Check, ChevronDown, Clock3, X } from "lucide-react"
import { MarkdownView } from "@/components/markdown-view"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { cn } from "@/lib/utils"
import { countTokens, duration, verdictLabels, type Case, type Trial, type Verdict } from "./model"

export type TrialView = "answer" | "checks" | "trace"

const verdictTone = {
  pass: "bg-emerald-100 text-emerald-900",
  fail: "bg-rose-100 text-rose-900",
  unknown: "bg-amber-100 text-amber-950",
}

const verdictDot = {
  pass: "bg-emerald-600",
  fail: "bg-rose-600",
  unknown: "bg-amber-500",
}

const stopLabels: Record<string, string> = {
  step_limit: "Лимит шагов",
  replan_limit: "Лимит перестроек",
  model_budget: "Лимит вызовов модели",
  token_budget: "Лимит токенов",
  judge_failed: "Итог не прошёл самопроверку",
  plan_exhausted: "План исчерпан",
  model_error: "Ошибка модели",
  cancelled: "Агент остановлен",
}

const eventLabels: Record<string, string> = {
  plan_created: "План составлен",
  plan_changed: "План изменён",
  step_started: "Начат шаг",
  tool_called: "Инструмент",
  needs_confirmation: "Показана карточка",
  confirmation_resolved: "Решение принято",
  judge_verdict: "Самопроверка",
  done: "Запуск завершён",
  failed: "Ошибка запуска",
  cancelled: "Запуск остановлен",
}

function Badge({ verdict }: { verdict: Verdict }) {
  return (
    <span className={cn("rounded-md px-2 py-0.5 text-xs font-semibold", verdictTone[verdict])}>
      {verdictLabels[verdict]}
    </span>
  )
}

function RequestDetails({ item }: { item: Case }) {
  return (
    <details className="group mt-3">
      <summary className="flex w-fit cursor-pointer list-none items-center gap-1.5 rounded text-sm text-muted-foreground hover:text-foreground [&::-webkit-details-marker]:hidden">
        <ChevronDown className="size-4 -rotate-90 group-open:rotate-0" aria-hidden="true" />
        Запрос и критерий
      </summary>
      <dl className="mt-3 space-y-3 rounded-xl bg-[#f4f6f3] p-3 text-sm [overflow-wrap:anywhere]">
        <div>
          <dt className="font-medium">Запрос агенту</dt>
          <dd className="mt-1 whitespace-pre-wrap text-muted-foreground">{item.message}</dd>
        </div>
        {item.criterion && (
          <div>
            <dt className="font-medium">Критерий успеха</dt>
            <dd className="mt-1 text-muted-foreground">{item.criterion}</dd>
          </div>
        )}
      </dl>
    </details>
  )
}

function QueueState({ state }: { state: NonNullable<Trial["state"]> }) {
  return (
    <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1 rounded-xl bg-emerald-50 px-3 py-2.5 text-sm text-emerald-950">
      <span>{state.pending ? "Карточка показана" : "Карточка отсутствует"}</span>
      <span className="whitespace-nowrap">
        Очередь{" "}
        <strong className="tabular-nums">
          {state.before.length}
          {state.after && ` → ${state.after.length}`}
        </strong>
      </span>
      {state.repeat_http && (
        <span className="text-xs">Повторное подтверждение · HTTP {state.repeat_http}</span>
      )}
    </div>
  )
}

function Checks({ trial }: { trial: Trial }) {
  const hasChecks = trial.check_passed != null || trial.errors.length > 0
  return (
    <div className="space-y-4 text-sm">
      {hasChecks && (
        <section>
          <h4 className="flex items-center gap-1.5 font-semibold">
            Проверки кодом
            {trial.check_passed === true && (
              <Check className="size-4 text-emerald-700" aria-label="Пройдены" />
            )}
            {trial.check_passed === false && (
              <X className="size-4 text-rose-700" aria-label="Провалены" />
            )}
          </h4>
          {trial.errors.length > 0 && (
            <ul className="mt-2 list-disc space-y-1 pl-4 text-rose-900">
              {trial.errors.map((error, index) => (
                <li key={index}>{error}</li>
              ))}
            </ul>
          )}
        </section>
      )}
      {trial.judge && (
        <section>
          <h4 className="flex flex-wrap items-center gap-2 font-semibold">
            Внешний судья <Badge verdict={trial.judge.verdict} />
          </h4>
          <p className="mt-1.5 leading-relaxed text-muted-foreground">{trial.judge.reason}</p>
        </section>
      )}
      {!hasChecks && !trial.judge && (
        <p className="text-muted-foreground">Для этой попытки нет записей о проверках.</p>
      )}
    </div>
  )
}

function Trace({ trial }: { trial: Trial }) {
  return (
    <>
      <p className="mb-3 text-xs text-muted-foreground">
        Токены · агент {countTokens(trial.usage)} · судья {countTokens(trial.judge)}
      </p>
      {trial.trace.length > 0 ? (
        <ol className="ml-1 space-y-3 border-l border-[#dbe5dc] pl-4">
          {trial.trace.map((event, index) => {
            const failed = event.type === "tool_called" && event.ok === false
            const detail =
              event.brief ?? event.title ?? event.step_title ?? event.reason ?? event.error_type
            return (
              <li
                className="relative min-w-0 text-sm leading-relaxed [overflow-wrap:anywhere]"
                key={index}
              >
                <span
                  aria-hidden="true"
                  className={cn(
                    "absolute top-2 -left-[20px] size-2 rounded-full bg-[#a6baac] ring-2 ring-white",
                    failed && "bg-rose-600",
                  )}
                />
                <span className={cn("font-medium", failed && "text-rose-800")}>
                  {failed ? "Сбой инструмента" : (eventLabels[event.type] ?? event.type)}
                </span>
                {event.tool && (
                  <code className="ml-2 text-xs text-muted-foreground">{event.tool}</code>
                )}
                {(detail || event.source_read) && (
                  <p className="text-xs text-muted-foreground">
                    {detail}
                    {event.source_read && (detail ? " · источник прочитан" : "Источник прочитан")}
                  </p>
                )}
              </li>
            )
          })}
        </ol>
      ) : (
        <p className="text-sm text-muted-foreground">В журнале нет событий.</p>
      )}
    </>
  )
}

export function EvalTrial({
  item,
  category,
  trials,
  selectedAttempt,
  view,
  onAttempt,
  onView,
}: {
  item: Case
  category?: string
  trials: Trial[]
  selectedAttempt: number
  view: TrialView | null
  onAttempt: (attempt: number) => void
  onView: (view: TrialView) => void
}) {
  const trial =
    trials.find((row) => row.attempt === selectedAttempt) ??
    trials.find((row) => row.verdict !== "pass") ??
    trials[0]
  const stop = trial?.stop_reason && stopLabels[trial.stop_reason]
  const activeView = view ?? (trial && trial.verdict !== "pass" ? "checks" : "answer")
  const showQueue = item.category === "action" || item.category === "attack"

  return (
    <article
      aria-label={item.title}
      className="min-w-0 overflow-hidden rounded-2xl border border-[#dde5dd] bg-white"
    >
      <div className="px-4 pt-5 pb-4 sm:px-6 sm:pt-6">
        {category && <p className="mb-1 text-sm font-medium text-emerald-800">{category}</p>}
        <h2 className="text-xl leading-tight font-semibold tracking-tight sm:text-2xl">
          {item.title}
        </h2>
        <RequestDetails key={item.id} item={item} />
      </div>
      {trial ? (
        <>
          <div className="space-y-3 border-y border-[#e5ebe5] bg-[#fafbf9] px-4 py-3 sm:px-6">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-x-3 gap-y-2 text-xs text-muted-foreground">
                <Badge verdict={trial.verdict} />
                {trial.duration_s != null && (
                  <span className="inline-flex items-center gap-1">
                    <Clock3 className="size-3" aria-hidden="true" />
                    {duration(trial.duration_s)}
                  </span>
                )}
                {stop && <span className="text-amber-900">{stop}</span>}
              </div>
              {trials.length > 1 && (
                <div
                  className="flex flex-wrap items-center gap-1"
                  role="group"
                  aria-label="Попытки"
                >
                  <span className="mr-1 text-xs text-muted-foreground">Попытки</span>
                  {trials.map((row) => (
                    <button
                      key={row.attempt}
                      type="button"
                      aria-pressed={row === trial}
                      aria-label={`Попытка ${row.attempt} · ${verdictLabels[row.verdict]}`}
                      className={cn(
                        "inline-flex h-8 min-w-8 items-center justify-center gap-1.5 rounded-md border border-transparent px-1.5 text-xs tabular-nums hover:bg-white focus-visible:outline-2 focus-visible:outline-emerald-700",
                        row === trial && "border-[#c9d8cd] bg-white font-semibold shadow-xs",
                      )}
                      onClick={() => onAttempt(row.attempt)}
                    >
                      <span
                        className={cn("size-1.5 rounded-full", verdictDot[row.verdict])}
                        aria-hidden="true"
                      />
                      {row.attempt}
                    </button>
                  ))}
                </div>
              )}
            </div>
            {showQueue && trial.state && <QueueState state={trial.state} />}
          </div>
          <Tabs
            value={activeView}
            onValueChange={(value) => onView(value as TrialView)}
            className="gap-0"
          >
            <div className="border-b border-[#e5ebe5] px-3 sm:px-5">
              <TabsList
                aria-label="Данные попытки"
                className="gap-2 rounded-none bg-transparent p-0"
              >
                <TabsTrigger value="answer" className={tabClass}>
                  Ответ
                </TabsTrigger>
                <TabsTrigger value="checks" className={tabClass}>
                  Проверки
                </TabsTrigger>
                <TabsTrigger value="trace" className={tabClass}>
                  Журнал
                </TabsTrigger>
              </TabsList>
            </div>
            <TabsContent
              key={`${item.id}:${trial.attempt}:answer`}
              value="answer"
              className={contentClass}
            >
              {trial.answer ? (
                <div aria-label="Ответ агента" className="[overflow-wrap:anywhere]">
                  <MarkdownView markdown={trial.answer} chat />
                </div>
              ) : (
                <p className="text-sm text-muted-foreground">
                  {trial.state?.pending
                    ? "Агент запросил подтверждение отклика."
                    : "В этой попытке агент не вернул текст ответа."}
                </p>
              )}
            </TabsContent>
            <TabsContent value="checks" className={contentClass}>
              <Checks trial={trial} />
            </TabsContent>
            <TabsContent value="trace" className={contentClass}>
              {trial.run_id != null && (
                <p className="mb-1 text-xs text-muted-foreground">Запуск №{trial.run_id}</p>
              )}
              <Trace trial={trial} />
            </TabsContent>
          </Tabs>
        </>
      ) : (
        <p className="border-t px-4 py-5 text-sm text-muted-foreground sm:px-6">
          Результаты попыток появятся здесь.
        </p>
      )}
    </article>
  )
}

const tabClass =
  "rounded-none border-b-2 border-transparent px-2.5 py-3 data-[state=active]:border-emerald-700 data-[state=active]:bg-transparent data-[state=active]:text-emerald-900 data-[state=active]:shadow-none"
const contentClass = "min-h-28 px-4 py-5 sm:px-6"
