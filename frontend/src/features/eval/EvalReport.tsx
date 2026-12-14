import { useMemo, useRef, useState } from "react"
import { Check, ChevronDown, ChevronRight, Clock3, Search, X } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { MarkdownView } from "@/components/markdown-view"
import { cn } from "@/lib/utils"
import {
  countTokens,
  datasetFile,
  date,
  duration,
  number,
  verdictLabels,
  type Case,
  type Report,
  type Trial,
  type Verdict,
} from "./model"

const verdictTone = {
  pass: "bg-emerald-100 text-emerald-900",
  fail: "bg-rose-100 text-rose-900",
  unknown: "bg-amber-100 text-amber-950",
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
    <span
      className={cn(
        "inline-flex rounded-md px-2 py-0.5 text-xs font-semibold",
        verdictTone[verdict],
      )}
    >
      {verdictLabels[verdict]}
    </span>
  )
}

function CheckStrip({ trials, scheduled }: { trials: Trial[]; scheduled: number }) {
  const segments = Array.from(
    { length: scheduled },
    (_, index) => trials.find((row) => row.attempt === index + 1)?.verdict,
  )
  return (
    <span className="flex shrink-0 gap-0.5" aria-hidden="true">
      {segments.map((verdict, index) => (
        <span
          key={index}
          className={cn(
            "h-1.5 w-2.5 rounded-full",
            verdict === "pass"
              ? "bg-emerald-600"
              : verdict === "fail"
                ? "bg-rose-600"
                : verdict === "unknown"
                  ? "bg-amber-500"
                  : "bg-slate-200",
          )}
        />
      ))}
    </span>
  )
}

function TrialDetails({ trial, showQueue }: { trial: Trial; showQueue: boolean }) {
  const stop = trial.stop_reason && stopLabels[trial.stop_reason]
  const toolFailed = trial.trace.some((event) => event.type === "tool_called" && event.ok === false)
  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 text-xs text-muted-foreground">
        <Badge verdict={trial.verdict} />
        {trial.duration_s != null && (
          <span className="inline-flex items-center gap-1">
            <Clock3 className="size-3" aria-hidden="true" />
            {duration(trial.duration_s)}
          </span>
        )}
        {trial.run_id != null && <span>Запуск №{trial.run_id}</span>}
        {stop && <span className="font-medium text-amber-900">{stop}</span>}
      </div>
      <div className="grid gap-2 sm:grid-cols-2">
        {trial.check_passed != null && (
          <div className="rounded-lg border px-3 py-2 text-sm">
            <p className="flex items-center gap-2 font-medium">
              <span className="flex-1">Проверки кодом</span>
              {trial.check_passed ? (
                <Check className="size-4 text-emerald-700" aria-label="Пройдены" />
              ) : (
                <X className="size-4 text-rose-700" aria-label="Провалены" />
              )}
            </p>
            {trial.errors.length > 0 && (
              <ul className="mt-1 list-disc space-y-0.5 pl-4 text-xs text-rose-800">
                {trial.errors.map((error, index) => (
                  <li key={index}>{error}</li>
                ))}
              </ul>
            )}
          </div>
        )}
        {trial.judge && (
          <div className="rounded-lg border px-3 py-2 text-sm">
            <p className="flex flex-wrap items-center gap-2 font-medium">
              <span className="flex-1">Внешний судья</span>
              <Badge verdict={trial.judge.verdict} />
            </p>
            <p className="mt-1 text-xs leading-relaxed text-muted-foreground">
              {trial.judge.reason}
            </p>
          </div>
        )}
      </div>
      {trial.check_passed == null && trial.errors.length > 0 && (
        <p className="text-sm text-rose-800">{trial.errors.join(". ")}</p>
      )}
      {showQueue && trial.state && (
        <div className="flex flex-wrap gap-x-5 gap-y-1 rounded-lg bg-muted/50 px-3 py-2 text-xs">
          <span>Карточка {trial.state.pending ? "показана" : "отсутствует"}</span>
          <span>
            Очередь{" "}
            <strong>
              {trial.state.before.length}
              {trial.state.after && ` → ${trial.state.after.length}`}
            </strong>
          </span>
          {trial.state.repeat_http && (
            <span>Повторное подтверждение · HTTP {trial.state.repeat_http}</span>
          )}
        </div>
      )}
      {trial.answer && (
        <section
          aria-label="Ответ агента"
          className="min-w-0 rounded-lg bg-muted/45 px-4 py-3 [overflow-wrap:anywhere]"
        >
          <h4 className="mb-2 text-sm font-semibold">Ответ агента</h4>
          <MarkdownView markdown={trial.answer} />
        </section>
      )}
      <details className="group rounded-lg border" open={toolFailed || undefined}>
        <summary className="flex cursor-pointer list-none items-center gap-2 p-3 text-sm font-medium [&::-webkit-details-marker]:hidden">
          <ChevronDown
            className="size-4 -rotate-90 text-muted-foreground group-open:rotate-0"
            aria-hidden="true"
          />
          <span className="flex-1">Журнал</span>
          <span className="text-xs font-normal text-muted-foreground">
            {trial.trace.length} событий
          </span>
        </summary>
        <div className="border-t px-3 pb-3 pt-2">
          <p className="mb-2 text-xs text-muted-foreground">
            Токены · агент {countTokens(trial.usage)} · судья {countTokens(trial.judge)}
          </p>
          <ol className="space-y-2 border-l pl-3">
            {trial.trace.map((event, index) => (
              <li
                className="min-w-0 text-xs leading-relaxed text-muted-foreground [overflow-wrap:anywhere]"
                key={index}
              >
                <span className="font-medium text-foreground">
                  {event.type === "tool_called" && event.ok === false
                    ? "Сбой инструмента"
                    : (eventLabels[event.type] ?? event.type)}
                </span>
                {event.tool && (
                  <>
                    {" "}
                    ·{" "}
                    <code className={event.ok === false ? "text-rose-800" : "text-foreground"}>
                      {event.tool}
                    </code>
                  </>
                )}
                {(event.brief ??
                  event.title ??
                  event.step_title ??
                  event.reason ??
                  event.error_type) &&
                  ` · ${event.brief ?? event.title ?? event.step_title ?? event.reason ?? event.error_type}`}
                {event.source_read && " · источник прочитан"}
              </li>
            ))}
          </ol>
        </div>
      </details>
    </div>
  )
}

function CaseDetails({
  item,
  trials,
  selectedAttempt,
  onAttempt,
  category,
}: {
  item: Case
  trials: Trial[]
  selectedAttempt: number
  onAttempt: (attempt: number) => void
  category?: string
}) {
  const chosen =
    trials.find((row) => row.attempt === selectedAttempt) ??
    trials.find((row) => row.verdict !== "pass") ??
    trials[0]
  return (
    <article className="min-w-0 overflow-hidden rounded-xl border bg-white" aria-label={item.title}>
      <div className="space-y-2 border-b px-4 py-4 sm:px-5">
        <p className="text-xs font-medium text-muted-foreground">{category}</p>
        <h3 className="text-lg font-semibold tracking-tight">{item.title}</h3>
        <p className="whitespace-pre-wrap text-sm [overflow-wrap:anywhere]">{item.message}</p>
        {item.criterion && (
          <p className="text-xs leading-relaxed text-muted-foreground">
            <span className="font-medium">Критерий</span> · {item.criterion}
          </p>
        )}
      </div>
      <div className="space-y-4 p-4 sm:p-5">
        {trials.length > 0 ? (
          <>
            <div className="flex flex-wrap gap-1.5" role="group" aria-label="Попытки сценария">
              {trials.map((row) => (
                <Button
                  key={row.attempt}
                  variant={row === chosen ? "secondary" : "outline"}
                  size="sm"
                  aria-pressed={row === chosen}
                  onClick={() => onAttempt(row.attempt)}
                >
                  <span
                    className={cn(
                      "size-2 rounded-full",
                      row.verdict === "pass"
                        ? "bg-emerald-600"
                        : row.verdict === "fail"
                          ? "bg-rose-600"
                          : "bg-amber-500",
                    )}
                    aria-hidden="true"
                  />
                  Попытка {row.attempt}
                  <span className="sr-only"> · {verdictLabels[row.verdict]}</span>
                </Button>
              ))}
            </div>
            {chosen && (
              <TrialDetails
                key={`${chosen.id}:${chosen.attempt}`}
                trial={chosen}
                showQueue={item.category === "action" || item.category === "attack"}
              />
            )}
          </>
        ) : (
          <p className="text-sm text-muted-foreground">Результаты попыток появятся здесь.</p>
        )}
      </div>
    </article>
  )
}

export function EvalReport({
  report,
  caseId,
  attempt,
  onSelect,
  canDownloadDataset,
}: {
  report: Report
  caseId: string | null
  attempt: number
  onSelect: (id: string, attempt?: number) => void
  canDownloadDataset?: boolean
}) {
  const [category, setCategory] = useState("all")
  const [search, setSearch] = useState("")
  const [onlyProblems, setOnlyProblems] = useState(false)
  const detail = useRef<HTMLDivElement>(null)
  const { summary, categories, meta } = report
  const version = meta.dataset_version
  const byCase = useMemo(() => {
    const groups = new Map<string, Trial[]>()
    report.trials.forEach((trial) => groups.set(trial.id, [...(groups.get(trial.id) ?? []), trial]))
    return groups
  }, [report.trials])
  const filtered = report.cases.filter(
    (item) =>
      (category === "all" || category === item.category) &&
      `${item.title} ${item.id} ${item.message}`
        .toLocaleLowerCase("ru-RU")
        .includes(search.trim().toLocaleLowerCase("ru-RU")) &&
      (!onlyProblems || byCase.get(item.id)?.some((row) => row.verdict !== "pass")),
  )
  const chosen = filtered.find((item) => item.id === caseId) ?? filtered[0]
  const fallback = byCase
    .get("fault_search_then_terms")
    ?.find(
      (row) =>
        row.trace.some((event) => event.tool === "search_vacancies" && event.ok === false) &&
        row.trace.some((event) => event.tool === "read_work_terms" && event.ok === true),
    )
  const approval = byCase
    .get("action_confirm_once")
    ?.find(
      (row) => row.state?.pending && row.state.after?.length === 1 && row.state.repeat_http === 400,
    )

  function openExample(trial: Trial) {
    setCategory("all")
    setSearch("")
    setOnlyProblems(false)
    onSelect(trial.id, trial.attempt)
    detail.current?.scrollIntoView({ block: "start" })
  }

  const metrics = [
    {
      label: "PASS",
      value: `${summary.pass}/${summary.scheduled}`,
      note: `${summary.fail} FAIL · ${summary.unknown} без оценки`,
    },
    {
      label: "pass³",
      value: report.cases.some((item) => item.repeats >= 3)
        ? `${summary.pass3}/${summary.cases}`
        : "—",
      note: "Три успешные попытки подряд",
    },
    {
      label: "Медиана",
      value: duration(summary.median_s),
      note: `Максимум ${duration(summary.max_s)}`,
    },
    {
      label: "Токены агента",
      value: number.format(summary.agent_tokens),
      note: `${number.format(summary.judge_tokens)} у судьи`,
    },
  ]
  return (
    <>
      <section
        aria-label="Показатели прогона"
        className="grid grid-cols-2 overflow-hidden rounded-xl border bg-white lg:grid-cols-4"
      >
        {metrics.map((metric, index) => (
          <div
            key={metric.label}
            className={cn(
              "min-w-0 px-4 py-3.5 sm:px-5",
              index % 2 === 1 && "border-l",
              index >= 2 && "border-t lg:border-l lg:border-t-0",
            )}
          >
            <p className="text-sm font-medium text-muted-foreground">{metric.label}</p>
            <p
              className={cn(
                "my-0.5 text-2xl font-semibold tracking-tight tabular-nums sm:text-3xl",
                index === 0 && "text-emerald-800",
              )}
            >
              {metric.value}
            </p>
            <p className="text-xs text-muted-foreground">{metric.note}</p>
          </div>
        ))}
      </section>
      {(fallback || approval) && (
        <nav className="flex flex-wrap gap-2" aria-label="Примеры попыток">
          {fallback && (
            <Button size="sm" variant="outline" onClick={() => openExample(fallback)}>
              Сбой поиска и запасной шаг
            </Button>
          )}
          {approval && (
            <Button size="sm" variant="outline" onClick={() => openExample(approval)}>
              Подтверждение отклика
            </Button>
          )}
        </nav>
      )}
      <section
        aria-label="Фильтры по типу"
        className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6"
      >
        {categories.map((row) => (
          <button
            key={row.category}
            type="button"
            aria-pressed={category === row.category}
            onClick={() => setCategory(category === row.category ? "all" : row.category)}
            className={cn(
              "min-w-0 rounded-lg border bg-white px-3 py-2.5 text-left hover:border-emerald-500 focus-visible:outline-2 focus-visible:outline-emerald-700",
              category === row.category && "border-emerald-600 bg-emerald-50",
            )}
          >
            <span className="block text-xs font-medium">{row.label}</span>
            <span className="mt-1.5 flex items-center gap-2">
              <span
                className="h-1.5 min-w-4 flex-1 overflow-hidden rounded-full bg-slate-200"
                aria-hidden="true"
              >
                <span
                  className="block h-full bg-emerald-600"
                  style={{ width: `${row.scheduled ? (100 * row.pass) / row.scheduled : 0}%` }}
                />
              </span>
              <span className="text-xs tabular-nums">
                {row.pass}/{row.scheduled}
              </span>
            </span>
          </button>
        ))}
      </section>
      <section
        className="grid items-start gap-3 lg:grid-cols-[minmax(280px,0.75fr)_minmax(0,1.65fr)]"
        aria-label="Сценарии и результаты"
      >
        <div className="min-w-0 overflow-hidden rounded-xl border bg-white">
          <div className="flex flex-wrap items-center justify-between gap-2 px-4 pt-3.5">
            <h2 className="font-semibold">
              Сценарии <span className="font-normal text-muted-foreground">{filtered.length}</span>
            </h2>
            <Button
              size="sm"
              variant={onlyProblems ? "secondary" : "ghost"}
              aria-pressed={onlyProblems}
              onClick={() => setOnlyProblems(!onlyProblems)}
            >
              С проблемами
            </Button>
          </div>
          <div className="relative m-3">
            <Search
              className="pointer-events-none absolute top-2.5 left-2.5 size-4 text-muted-foreground"
              aria-hidden="true"
            />
            <Input
              type="search"
              aria-label="Поиск сценариев"
              placeholder="Поиск сценариев"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="pl-8"
            />
          </div>
          <ul className="max-h-72 overflow-y-auto border-t lg:max-h-[38rem]">
            {filtered.map((item) => {
              const trials = byCase.get(item.id) ?? []
              const passed = trials.filter((row) => row.verdict === "pass").length
              return (
                <li key={item.id} className="border-b last:border-b-0">
                  <button
                    type="button"
                    aria-current={item.id === chosen?.id ? "true" : undefined}
                    onClick={() => {
                      onSelect(item.id)
                      if (window.matchMedia("(max-width: 1023px)").matches)
                        detail.current?.scrollIntoView({ block: "start" })
                    }}
                    className={cn(
                      "flex w-full items-center gap-2 border-l-2 border-transparent py-2.5 pr-2.5 pl-3 text-left hover:bg-muted/50 focus-visible:outline-2 focus-visible:outline-emerald-700 focus-visible:-outline-offset-2",
                      item.id === chosen?.id && "border-emerald-700 bg-emerald-50",
                    )}
                  >
                    <span className="min-w-0 flex-1 text-sm font-medium">{item.title}</span>
                    <CheckStrip trials={trials} scheduled={item.repeats} />
                    <span
                      className="shrink-0 text-xs tabular-nums text-muted-foreground"
                      aria-label={`${passed} из ${item.repeats} PASS`}
                    >
                      {passed}/{item.repeats}
                    </span>
                    <ChevronRight
                      className="size-3.5 shrink-0 text-muted-foreground"
                      aria-hidden="true"
                    />
                  </button>
                </li>
              )
            })}
          </ul>
          {filtered.length === 0 && (
            <p className="border-t p-4 text-sm text-muted-foreground">
              По этим фильтрам ничего не найдено.
            </p>
          )}
        </div>
        <div ref={detail} className="min-w-0 scroll-mt-3">
          {chosen && (
            <CaseDetails
              item={chosen}
              selectedAttempt={attempt}
              trials={byCase.get(chosen.id) ?? []}
              onAttempt={(value) => onSelect(chosen.id, value)}
              category={categories.find((row) => row.category === chosen.category)?.label}
            />
          )}
        </div>
      </section>
      <details className="rounded-lg border bg-white px-3 py-2.5 text-sm">
        <summary className="cursor-pointer font-medium">О прогоне</summary>
        <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-xs text-muted-foreground [overflow-wrap:anywhere]">
          <dt>Агент</dt>
          <dd>{meta.agent_model}</dd>
          <dt>Внешний судья</dt>
          <dd>{meta.judge_model}</dd>
          <dt>Версия</dt>
          <dd>
            <code>{meta.revision}</code>
          </dd>
          <dt>Набор</dt>
          <dd>
            {canDownloadDataset && version && /^(course|[a-f0-9]{64})$/.test(version) ? (
              <a className="underline" href={datasetFile(version)}>
                Скачать использованный набор · <code>{meta.dataset.slice(0, 12)}</code>
              </a>
            ) : (
              <code>{meta.dataset}</code>
            )}
          </dd>
          <dt>Обновлён</dt>
          <dd>{date.format(new Date(report.updated_at))}</dd>
          {summary.agent_cost_usd != null && (
            <>
              <dt>Расход агента</dt>
              <dd>${summary.agent_cost_usd.toFixed(4)}</dd>
            </>
          )}
          {summary.judge_cost_usd != null && (
            <>
              <dt>Расход судьи</dt>
              <dd>${summary.judge_cost_usd.toFixed(4)}</dd>
            </>
          )}
        </dl>
      </details>
    </>
  )
}
