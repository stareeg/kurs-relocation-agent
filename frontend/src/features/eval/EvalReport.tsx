import { useMemo, useRef, useState } from "react"
import {
  ArrowUpRight,
  ChevronDown,
  ChevronRight,
  ClipboardCheck,
  GitBranch,
  ListFilter,
  Search,
} from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { cn } from "@/lib/utils"
import { EvalTrial, type TrialView } from "./EvalTrial"
import { datasetFile, date, duration, number, type Report, type Trial } from "./model"

function Overview({ report }: { report: Report }) {
  const { summary, cases } = report
  const canCompareRepeats = cases.some((item) => item.repeats >= 3)
  const segments = [
    { label: "Успешно", count: summary.pass, tone: "bg-[#8fe0aa]" },
    { label: "Не прошли", count: summary.fail, tone: "bg-[#ff9f91]" },
    { label: "Без оценки", count: summary.unknown, tone: "bg-[#f3cf83]" },
    { label: "Не завершены", count: summary.scheduled - summary.completed, tone: "bg-white/25" },
  ].filter((segment) => segment.count > 0)

  return (
    <section
      aria-label="Показатели прогона"
      className="grid gap-4 rounded-2xl bg-[#163d33] px-5 py-4 text-white sm:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)] sm:gap-10 sm:px-7 sm:py-6"
    >
      <div>
        <p className="text-sm font-medium text-[#d0e7d8]">Успешные попытки</p>
        <p className="mt-1 text-[2.4rem] leading-none font-semibold tracking-tight tabular-nums sm:text-[3rem]">
          {summary.pass}
          <span className="text-[#b4d7c2]">/{summary.scheduled}</span>
        </p>
        <div
          className="mt-4 flex h-2 gap-0.5 overflow-hidden rounded-full bg-white/15"
          aria-hidden="true"
        >
          {segments.map((segment) => (
            <span key={segment.label} className={segment.tone} style={{ flex: segment.count }} />
          ))}
        </div>
        {summary.pass < summary.scheduled && (
          <ul className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-[#e2f1e7]">
            {segments.map((segment) => (
              <li key={segment.label} className="flex items-center gap-1.5">
                <span className={cn("size-2 rounded-full", segment.tone)} aria-hidden="true" />
                {segment.label} {segment.count}
              </li>
            ))}
          </ul>
        )}
      </div>
      <dl className="grid grid-cols-2 content-center gap-4 border-t border-white/20 pt-4 sm:border-t-0 sm:border-l sm:pt-0 sm:pl-7">
        {canCompareRepeats && (
          <div>
            <dt className="text-xs leading-snug text-[#d0e7d8]">Три успешных повтора · pass³</dt>
            <dd className="mt-1 text-xl font-semibold tabular-nums">
              {summary.pass3}/{summary.cases}
            </dd>
          </div>
        )}
        <div>
          <dt className="text-xs leading-snug text-[#d0e7d8]">Медианное время</dt>
          <dd className="mt-1 text-xl font-semibold tabular-nums">{duration(summary.median_s)}</dd>
        </div>
      </dl>
    </section>
  )
}

function RunInfo({ report, canDownloadDataset }: { report: Report; canDownloadDataset?: boolean }) {
  const { meta, summary } = report
  const version = meta.dataset_version
  return (
    <details className="group rounded-xl border border-[#dde5dd] bg-white px-4 py-3 text-sm">
      <summary className="flex cursor-pointer list-none items-center gap-2 font-medium [&::-webkit-details-marker]:hidden">
        <ChevronDown
          className="size-4 -rotate-90 text-muted-foreground group-open:rotate-0"
          aria-hidden="true"
        />
        О прогоне
      </summary>
      <dl className="mt-3 grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-1.5 text-xs text-muted-foreground [overflow-wrap:anywhere]">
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
        <dt>Максимальное время</dt>
        <dd>{duration(summary.max_s)}</dd>
        <dt>Токены</dt>
        <dd>
          Агент {number.format(summary.agent_tokens)} · судья {number.format(summary.judge_tokens)}
        </dd>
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
  )
}

export function EvalReport({
  report,
  caseId,
  attempt,
  view,
  onSelect,
  canDownloadDataset,
}: {
  report: Report
  caseId: string | null
  attempt: number
  view: TrialView | null
  onSelect: (id: string, attempt?: number, view?: TrialView) => void
  canDownloadDataset?: boolean
}) {
  const [category, setCategory] = useState("all")
  const [search, setSearch] = useState("")
  const [onlyProblems, setOnlyProblems] = useState(false)
  const [showScenarios, setShowScenarios] = useState(false)
  const detail = useRef<HTMLDivElement>(null)
  const { categories } = report
  const byCase = useMemo(() => {
    const groups = new Map<string, Trial[]>()
    for (const trial of report.trials) {
      const group = groups.get(trial.id)
      if (group) group.push(trial)
      else groups.set(trial.id, [trial])
    }
    return groups
  }, [report.trials])
  const needle = search.trim().toLocaleLowerCase("ru-RU")
  const filtered = report.cases.filter(
    (item) =>
      (category === "all" || category === item.category) &&
      `${item.title} ${item.id} ${item.message}`.toLocaleLowerCase("ru-RU").includes(needle) &&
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

  function resetFilters() {
    setCategory("all")
    setSearch("")
    setOnlyProblems(false)
  }

  function showTrial(id: string, nextAttempt?: number, nextView?: TrialView) {
    onSelect(id, nextAttempt, nextView)
    setShowScenarios(false)
    requestAnimationFrame(() => detail.current?.focus())
  }

  function openExample(trial: Trial, nextView: TrialView) {
    resetFilters()
    showTrial(trial.id, trial.attempt, nextView)
  }

  return (
    <>
      <Overview report={report} />
      {(fallback || approval) && (
        <nav className="flex flex-wrap gap-x-4 gap-y-1" aria-label="Примеры попыток">
          {fallback && (
            <Button
              size="sm"
              variant="ghost"
              className="px-2 text-emerald-900"
              onClick={() => openExample(fallback, "trace")}
            >
              <GitBranch aria-hidden="true" /> Сбой поиска и запасной шаг
              <ArrowUpRight className="opacity-60" aria-hidden="true" />
            </Button>
          )}
          {approval && (
            <Button
              size="sm"
              variant="ghost"
              className="px-2 text-emerald-900"
              onClick={() => openExample(approval, "answer")}
            >
              <ClipboardCheck aria-hidden="true" /> Подтверждение отклика
              <ArrowUpRight className="opacity-60" aria-hidden="true" />
            </Button>
          )}
        </nav>
      )}
      <section
        className="grid min-w-0 items-start gap-3 lg:grid-cols-[minmax(270px,0.83fr)_minmax(0,2fr)] lg:gap-5"
        aria-label="Сценарии и результаты"
      >
        <Button
          className="h-10 w-full justify-start gap-2 lg:hidden"
          variant="outline"
          aria-expanded={showScenarios}
          aria-controls="eval-scenario-list"
          onClick={() => setShowScenarios(!showScenarios)}
        >
          <ListFilter aria-hidden="true" /> Сценарии
          <span className="text-xs tabular-nums text-muted-foreground">{filtered.length}</span>
          <ChevronDown
            className={cn("ml-auto", showScenarios && "rotate-180")}
            aria-hidden="true"
          />
        </Button>
        <div
          id="eval-scenario-list"
          className={cn(
            "min-w-0 overflow-hidden rounded-2xl border border-[#dde5dd] bg-white lg:sticky lg:top-4 lg:block",
            !showScenarios && "hidden",
          )}
        >
          <div className="space-y-2.5 px-3 pt-3 pb-2.5">
            <h2 className="hidden px-1 text-sm font-semibold lg:block">
              Сценарии{" "}
              <span className="ml-1 font-normal tabular-nums text-muted-foreground">
                {filtered.length}
              </span>
            </h2>
            <div className="relative">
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
            <div className="flex flex-wrap items-center gap-1.5">
              <select
                className="h-8 min-w-0 flex-1 rounded-md border bg-background px-2 text-xs focus-visible:outline-2 focus-visible:outline-ring"
                aria-label="Тип сценария"
                value={category}
                onChange={(e) => setCategory(e.target.value)}
              >
                <option value="all">Все типы</option>
                {categories.map((row) => (
                  <option key={row.category} value={row.category}>
                    {row.label} · {row.pass}/{row.scheduled}
                  </option>
                ))}
              </select>
              <Button
                size="sm"
                className="px-2 text-xs"
                variant={onlyProblems ? "secondary" : "ghost"}
                aria-pressed={onlyProblems}
                onClick={() => setOnlyProblems(!onlyProblems)}
              >
                С проблемами
              </Button>
            </div>
          </div>
          {filtered.length > 0 ? (
            <ul className="max-h-64 overflow-y-auto border-t border-[#e5ebe5] p-1.5 lg:max-h-[min(56vh,35rem)]">
              {filtered.map((item) => {
                const trials = byCase.get(item.id) ?? []
                const passed = trials.filter((row) => row.verdict === "pass").length
                const problems = trials.length - passed
                const selected = item.id === chosen?.id
                return (
                  <li key={item.id}>
                    <button
                      type="button"
                      aria-current={selected ? "true" : undefined}
                      onClick={() => showTrial(item.id)}
                      className={cn(
                        "flex w-full items-center gap-2 rounded-lg px-2.5 py-2.5 text-left hover:bg-[#f4f6f3] focus-visible:outline-2 focus-visible:outline-emerald-700",
                        selected && "bg-[#eaf3eb] text-emerald-950 hover:bg-[#eaf3eb]",
                      )}
                    >
                      <span className="min-w-0 flex-1 text-sm leading-snug font-medium">
                        {item.title}
                      </span>
                      <span
                        className={cn(
                          "rounded-md px-1.5 py-0.5 text-xs font-medium tabular-nums",
                          problems ? "bg-rose-50 text-rose-800" : "bg-[#f1f5f0] text-emerald-900",
                        )}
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
          ) : (
            <div className="border-t px-4 py-4">
              <p className="text-sm text-muted-foreground">По этим фильтрам ничего не найдено.</p>
              <Button size="sm" variant="link" className="px-0" onClick={resetFilters}>
                Сбросить фильтры
              </Button>
            </div>
          )}
        </div>
        <div
          ref={detail}
          role="region"
          aria-label="Результат сценария"
          className="min-w-0 scroll-mt-4 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-emerald-700"
          tabIndex={-1}
        >
          {chosen && (
            <EvalTrial
              item={chosen}
              category={categories.find((row) => row.category === chosen.category)?.label}
              trials={byCase.get(chosen.id) ?? []}
              selectedAttempt={chosen.id === caseId ? attempt : 0}
              view={chosen.id === caseId ? view : null}
              onAttempt={(value) => onSelect(chosen.id, value, view ?? undefined)}
              onView={(value) =>
                onSelect(chosen.id, chosen.id === caseId ? attempt || undefined : undefined, value)
              }
            />
          )}
        </div>
      </section>
      <RunInfo report={report} canDownloadDataset={canDownloadDataset} />
    </>
  )
}
