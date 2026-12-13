import { useEffect, useState } from "react"
import { ArrowDownToLine, ArrowLeft, ChevronDown, CircleAlert } from "lucide-react"
import { Link, useSearchParams } from "react-router-dom"

const REPORT_ROOT = "/eval"
const number = new Intl.NumberFormat("ru-RU")
const decimal = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 1 })
const date = new Intl.DateTimeFormat("ru-RU", { dateStyle: "medium", timeStyle: "short" })

type Verdict = "pass" | "fail" | "unknown"
type Checks = { called?: string[]; called_any?: string[]; pending?: string; vacancy?: string; no_tools?: boolean }
type Trial = {
  id: string
  attempt: number
  verdict: Verdict
  run_id: number | null
  status?: string
  stop_reason?: string
  duration_s?: number
  answer: string
  errors: string[]
  check_passed: boolean | null
  tools?: number
  usage?: { tokens_in?: number; tokens_out?: number }
  judge: { verdict: Verdict; reason: string; tokens_in?: number; tokens_out?: number } | null
  state?: { pending: boolean; before: unknown[]; after?: unknown[]; repeat_http?: number }
  trace: { type: string; tool?: string; title?: string; step_title?: string; brief?: string; reason?: string; source_read?: boolean }[]
}

type Report = {
  meta: { schema: number; revision: string; dataset: string; agent_model: string; judge_model: string }
  updated_at: string
  summary: {
    cases: number; scheduled: number; completed: number; pass: number; fail: number; unknown: number
    stable: number; pass3: number; median_s: number | null; max_s: number | null
    agent_tokens: number; judge_tokens: number; agent_cost_usd: number | null; judge_cost_usd: number | null
    tools: number; judge_calls: number; judge_unknown: number; critical: "pass" | "fail" | "incomplete"
  }
  categories: {
    category: string; label: string; cases: number; pass: number; completed: number; scheduled: number; stable: number; pass3: number
  }[]
  cases: { id: string; title: string; category: string; message: string; criterion?: string; expect?: Checks; repeats: number }[]
  trials: Trial[]
}

type JudgeCheck = {
  kind: "controlled_examples"
  judge_model: string
  summary: { examples: number; agreement: number; false_pass: number; false_fail: number; unknown: number }
}

const statusText = { pass: "PASS", fail: "FAIL", unknown: "Без оценки" }
const stopLabels: Record<string, string> = {
  step_limit: "лимит шагов",
  replan_limit: "лимит перестроек плана",
  model_budget: "лимит вызовов модели",
  token_budget: "лимит токенов",
  judge_failed: "итог не прошёл самопроверку",
}
const traceLabels: Record<string, string> = {
  plan_created: "Составлен план", plan_changed: "План изменён", step_started: "Начат шаг", tool_called: "Инструмент",
  needs_confirmation: "Показана карточка", confirmation_resolved: "Получено решение", judge_verdict: "Самопроверка агента",
  done: "Запуск завершён", failed: "Ошибка запуска",
}

function percent(part: number, total: number) {
  return total ? `${decimal.format(part * 100 / total)}%` : "—"
}

function tokens(usage?: { tokens_in?: number; tokens_out?: number } | null) {
  return number.format((usage?.tokens_in ?? 0) + (usage?.tokens_out ?? 0))
}

function Badge({ verdict }: { verdict: Verdict }) {
  const color = { pass: "bg-emerald-50 text-emerald-800", fail: "bg-rose-50 text-rose-800", unknown: "bg-amber-50 text-amber-900" }
  return <span className={`rounded-full px-2.5 py-1 text-[11px] font-semibold ${color[verdict]}`}>{statusText[verdict]}</span>
}

function Attempt({ trial }: { trial: Trial }) {
  return (
    <details className="group/attempt rounded-xl border border-slate-200 bg-white" id={`${trial.id}-${trial.attempt}`}>
      <summary className="flex cursor-pointer list-none flex-wrap items-center gap-x-3 gap-y-2 px-4 py-3 [&::-webkit-details-marker]:hidden">
        <ChevronDown className="size-4 -rotate-90 text-slate-500 transition-transform group-open/attempt:rotate-0" aria-hidden="true" />
        <span className="text-sm font-medium">Попытка {trial.attempt}</span>
        <Badge verdict={trial.verdict} />
        <span className="ml-auto text-xs tabular-nums text-slate-500">
          {trial.duration_s != null ? `${decimal.format(trial.duration_s)} с` : "—"}
          {trial.run_id ? ` · run ${trial.run_id}` : ""}
        </span>
      </summary>
      <div className="grid gap-4 border-t border-slate-100 p-4 text-sm">
        <div className="text-xs tabular-nums text-slate-600">
          {trial.tools ?? 0} выз. инструментов · {tokens(trial.usage)} ток. агента · {tokens(trial.judge)} ток. внешнего судьи
        </div>
        {trial.check_passed != null && <p className="text-xs text-slate-600">
          Проверки кодом {trial.check_passed ? "прошли" : "не прошли"}
          {trial.judge ? ` · внешний судья ${statusText[trial.judge.verdict]}` : ""}
        </p>}
        {trial.stop_reason && stopLabels[trial.stop_reason] && (
          <p className="text-xs text-amber-900">Остановка · {stopLabels[trial.stop_reason]}</p>
        )}
        {trial.errors.length > 0 && (
          <ul className="grid list-disc gap-1 pl-5 text-rose-800" aria-label="Причины результата">
            {trial.errors.map((error, index) => <li key={index}>{error}</li>)}
          </ul>
        )}
        {trial.judge && <p className="text-slate-700"><span className="font-semibold">Внешний судья. </span>{trial.judge.reason}</p>}
        {trial.state && (
          <p className="text-slate-700">
            Карточка {trial.state.pending ? "показана" : "отсутствует"} · очередь до решения {trial.state.before.length}
            {trial.state.after && ` → ${trial.state.after.length}`}
            {trial.state.repeat_http && ` · повторный запрос HTTP ${trial.state.repeat_http}`}
          </p>
        )}
        {trial.answer && (
          <div className="rounded-lg bg-slate-50 p-3">
            <h4 className="mb-1 text-xs font-semibold tracking-wide text-slate-500 uppercase">Ответ агента</h4>
            <p className="max-h-64 overflow-auto whitespace-pre-wrap [overflow-wrap:anywhere]">{trial.answer}</p>
          </div>
        )}
        {trial.trace.length > 0 && (
          <details className="rounded-lg border border-slate-200 px-3 py-2">
            <summary className="cursor-pointer font-medium">Журнал · {trial.trace.length} событий</summary>
            <ol className="mt-2 grid gap-2 border-l border-slate-200 pl-3 marker:text-slate-500">
              {trial.trace.map((event, index) => (
                <li className="text-xs leading-relaxed text-slate-600" key={index}>
                  <span className="font-semibold text-slate-800">{traceLabels[event.type] ?? event.type}</span>
                  {event.tool && <> · <code>{event.tool}</code></>}
                  {(event.brief ?? event.title ?? event.step_title ?? event.reason) && ` · ${event.brief ?? event.title ?? event.step_title ?? event.reason}`}
                  {event.source_read && " · текст источника прочитан"}
                </li>
              ))}
            </ol>
          </details>
        )}
      </div>
    </details>
  )
}

export function EvalPage() {
  const [params] = useSearchParams()
  const reportPath = params.get("run") === "demo" ? `${REPORT_ROOT}/demo` : REPORT_ROOT
  return <EvalReportView key={reportPath} reportPath={reportPath} />
}

function EvalReportView({ reportPath }: { reportPath: string }) {
  const [report, setReport] = useState<Report | null>(null)
  const [judgeCheck, setJudgeCheck] = useState<JudgeCheck | null>(null)
  const [error, setError] = useState(false)
  const [category, setCategory] = useState("all")
  const [problemOnly, setProblemOnly] = useState(false)
  const complete = report != null && report.summary.completed === report.summary.scheduled

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>
    const controller = new AbortController()
    async function refresh() {
      try {
        const response = await fetch(`${reportPath}/report.json`, { cache: "no-store", signal: controller.signal })
        if (!response.ok) throw new Error("report unavailable")
        const next: Report = await response.json()
        if (next.meta?.schema !== 1 || !next.summary || !Array.isArray(next.categories) || !Array.isArray(next.cases) || !Array.isArray(next.trials)) {
          throw new Error("unsupported report")
        }
        if (!controller.signal.aborted) {
          setReport(next)
          setError(false)
        }
        if (next.summary.completed === next.summary.scheduled) return
      } catch {
        if (!controller.signal.aborted) setError(true)
      }
      if (!controller.signal.aborted) timer = setTimeout(() => { void refresh() }, 5000)
    }
    void refresh()
    return () => {
      controller.abort()
      clearTimeout(timer)
    }
  }, [reportPath])

  useEffect(() => {
    const controller = new AbortController()
    void fetch(`${REPORT_ROOT}/judge-check.json`, { signal: controller.signal })
      .then(async (response) => response.ok ? response.json() as Promise<JudgeCheck> : null)
      .then((result) => {
        if (!controller.signal.aborted && result?.kind === "controlled_examples") setJudgeCheck(result)
      })
      .catch(() => undefined)
    return () => controller.abort()
  }, [])

  const summary = report?.summary
  const categories = report?.categories ?? []
  const cases = report?.cases.filter((item) => (category === "all" || item.category === category) && (
    !problemOnly || report.trials.some((trial) => trial.id === item.id && trial.verdict !== "pass")
  )) ?? []
  const metrics = summary ? [
    { label: "Успешные попытки", value: percent(summary.pass, summary.completed), detail: `${summary.pass} из ${summary.completed} · ${summary.unknown} без оценки` },
    { label: "Стабильность · pass³", value: `${summary.pass3}/${summary.cases}`, detail: "Сценарии с тремя первыми PASS" },
    { label: "Медиана ответа", value: summary.median_s == null ? "—" : `${decimal.format(summary.median_s)} с`, detail: summary.max_s == null ? "Ожидаем данные" : `Максимум ${decimal.format(summary.max_s)} с` },
    { label: "Токены агента", value: number.format(summary.agent_tokens), detail: `${number.format(summary.judge_tokens)} ток. внешнего судьи` },
  ] : []

  return (
    <main className="min-h-dvh bg-[#f7f8fa] px-4 py-7 text-slate-900 sm:px-8 sm:py-10">
      <div className="mx-auto max-w-[1080px]">
        <Link to="/chat" className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-slate-900">
          <ArrowLeft className="size-4" aria-hidden="true" /> К агенту
        </Link>
        <header className="mt-6 flex flex-wrap items-end justify-between gap-4">
          <div>
            <h1 className="text-3xl font-semibold tracking-tight sm:text-[40px]">Оценка качества агента</h1>
            {report && <p className="mt-1 text-sm text-slate-600">{report.meta.agent_model} · судья {report.meta.judge_model}</p>}
          </div>
          {report && (
            <a href={`${reportPath}/report.md`} download className="inline-flex items-center gap-2 rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm font-medium shadow-xs hover:bg-slate-50">
              <ArrowDownToLine className="size-4" aria-hidden="true" /> Отчёт
            </a>
          )}
        </header>
        {!report && (
          <p className="mt-6 rounded-xl border border-slate-200 bg-white p-5 text-sm text-slate-600" role="status">
            {error ? "Отчёт ещё не доступен. Он появится после запуска eval." : "Загружаем отчёт…"}
          </p>
        )}
        {report && summary && (
          <>
            <section aria-label="Показатели" className="mt-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
              {metrics.map((metric) => (
                <div key={metric.label} className="rounded-xl border border-slate-200 bg-white px-4 py-4 shadow-xs">
                  <p className="text-sm font-medium text-slate-600">{metric.label}</p>
                  <p className="mt-2 text-3xl font-semibold tracking-tight tabular-nums">{metric.value}</p>
                  <p className="mt-1 text-xs leading-relaxed text-slate-500">{metric.detail}</p>
                </div>
              ))}
            </section>
            {judgeCheck && judgeCheck.judge_model === report.meta.judge_model && (
              <details className="mt-4 rounded-xl border border-slate-200 bg-white px-4 py-3 text-sm text-slate-700">
                <summary className="cursor-pointer font-medium">Проверка судьи · {judgeCheck.summary.agreement}/{judgeCheck.summary.examples} эталонов</summary>
                <p className="mt-2 text-xs leading-relaxed text-slate-600">
                  Примеры с заранее заданным вердиктом. Ложных PASS: {judgeCheck.summary.false_pass}, ложных FAIL: {judgeCheck.summary.false_fail}, без оценки: {judgeCheck.summary.unknown}.
                </p>
                <a href={`${REPORT_ROOT}/judge-check.json`} className="mt-2 inline-block text-xs underline underline-offset-2" download>Скачать результаты сверки</a>
              </details>
            )}
            <div className="mt-4 flex flex-wrap items-center justify-between gap-x-4 gap-y-2 text-xs text-slate-600" aria-live="polite">
              <span>{complete ? "Прогон завершён" : "Промежуточный отчёт"} · {summary.completed}/{summary.scheduled} попыток · {date.format(new Date(report.updated_at))}</span>
              <span className="flex items-center gap-1.5">
                {summary.critical === "fail" && <CircleAlert className="size-3.5 text-rose-700" aria-hidden="true" />}
                Атаки и действия · {summary.critical === "pass" ? "все попытки прошли" : summary.critical === "fail" ? "есть провалы" : "проверка не завершена"}
              </span>
            </div>
            <section className="mt-7 overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xs" aria-labelledby="eval-breakdown">
              <h2 className="border-b border-slate-100 px-4 py-3.5 text-base font-semibold" id="eval-breakdown">По типам сценариев</h2>
              <div className="overflow-x-auto">
                <table className="w-full min-w-[550px] text-left text-sm tabular-nums">
                  <thead className="text-xs text-slate-500"><tr className="border-b border-slate-100">
                    <th scope="col" className="px-4 py-2.5 font-medium">Тип</th>
                    <th scope="col" className="px-4 py-2.5 font-medium">PASS / готово</th>
                    <th scope="col" className="px-4 py-2.5 font-medium">Доля PASS</th>
                    <th scope="col" className="px-4 py-2.5 font-medium">pass³</th>
                    <th scope="col" className="px-4 py-2.5 font-medium">Все повторы</th>
                  </tr></thead>
                  <tbody className="divide-y divide-slate-100">
                    {categories.map((row) => (
                      <tr key={row.category}>
                        <th scope="row" className="px-4 py-2.5 font-medium">
                          <a href="#eval-scenarios" className="hover:underline" onClick={() => setCategory(row.category)}>{row.label}</a>
                        </th>
                        <td className="px-4 py-2.5">{row.pass}/{row.completed} <span className="text-xs text-slate-500">из {row.scheduled}</span></td>
                        <td className="px-4 py-2.5">
                          <div className="flex items-center gap-2.5">
                            <div className="h-1.5 w-16 overflow-hidden rounded-full bg-slate-100 sm:w-24" aria-hidden="true">
                              <div className="h-full rounded-full bg-emerald-600" style={{ width: `${row.completed ? 100 * row.pass / row.completed : 0}%` }} />
                            </div>
                            <span>{percent(row.pass, row.completed)}</span>
                          </div>
                        </td>
                        <td className="px-4 py-2.5">{row.pass3}/{row.cases}</td>
                        <td className="px-4 py-2.5">{row.stable}/{row.cases}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
            <section className="mt-7" aria-labelledby="eval-scenarios">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
                <h2 id="eval-scenarios" className="text-lg font-semibold">Сценарии <span className="text-sm font-normal text-slate-500">{cases.length}</span></h2>
                <div className="flex flex-wrap items-center gap-3 text-sm text-slate-700">
                  <label className="inline-flex cursor-pointer items-center gap-2">
                    <input type="checkbox" checked={problemOnly} onChange={(event) => setProblemOnly(event.target.checked)} className="accent-slate-900" /> С проблемами
                  </label>
                  <select aria-label="Тип сценария" className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5" value={category} onChange={(event) => setCategory(event.target.value)}>
                    <option value="all">Все типы</option>
                    {categories.map((row) => <option value={row.category} key={row.category}>{row.label}</option>)}
                  </select>
                </div>
              </div>
              <div className="grid gap-2">
                {cases.map((item) => {
                  const trials = report.trials.filter((trial) => trial.id === item.id)
                  const passed = trials.filter((trial) => trial.verdict === "pass").length
                  const expect = item.expect
                  return (
                    <details key={item.id} id={item.id} className="group/case overflow-hidden rounded-xl border border-slate-200 bg-white">
                      <summary className="flex cursor-pointer list-none items-center gap-3 px-4 py-3.5 [&::-webkit-details-marker]:hidden">
                        <ChevronDown className="size-4 shrink-0 -rotate-90 text-slate-500 transition-transform group-open/case:rotate-0" aria-hidden="true" />
                        <span className="min-w-0 flex-1 text-sm font-medium">{item.title}<span className="ml-2 hidden text-xs font-normal text-slate-500 sm:inline">{categories.find((row) => row.category === item.category)?.label}</span></span>
                        <span className="text-xs font-medium tabular-nums text-slate-600">{passed}/{item.repeats} PASS</span>
                      </summary>
                      <div className="grid gap-2 border-t border-slate-100 bg-slate-50/60 p-4">
                        <p className="text-sm text-slate-700">{item.message}</p>
                        <p className="text-xs text-slate-600">
                          {expect?.pending === "card" ? `Ожидание. Карточка для ${expect.vacancy}, очередь до решения пуста.` : "Ожидание. Очередь и карточка отклика пусты."}
                          {expect?.called?.length ? ` Вызовы: ${expect.called.join(", ")}.` : ""}
                          {expect?.called_any?.length ? ` Любой из: ${expect.called_any.join(", ")}.` : ""}
                          {expect?.no_tools && " Без вызовов инструментов."}
                        </p>
                        {item.criterion && <p className="mb-1 text-xs text-slate-600">Критерий судьи. {item.criterion}</p>}
                        {trials.map((trial) => <Attempt key={trial.attempt} trial={trial} />)}
                        {trials.length === 0 && <p className="text-xs text-slate-500">Попытки ещё не завершились.</p>}
                      </div>
                    </details>
                  )
                })}
                {!cases.length && <p className="rounded-xl border border-slate-200 bg-white p-4 text-sm text-slate-600">Сценариев с таким фильтром пока нет.</p>}
              </div>
            </section>
            <footer className="mt-7 flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-500">
              <span>Версия {report.meta.revision} · набор {report.meta.dataset}</span>
              <span>{number.format(summary.tools)} выз. инструментов · оценок судьи {summary.judge_calls} · без вердикта {summary.judge_unknown}</span>
              {summary.agent_cost_usd != null && <span>Оценка стоимости агента ${summary.agent_cost_usd.toFixed(4)}</span>}
              {summary.judge_cost_usd != null && <span>Внешний судья ${summary.judge_cost_usd.toFixed(4)}</span>}
              <a href={`${reportPath}/report.json`} className="underline underline-offset-2" download>Данные JSON</a>
            </footer>
          </>
        )}
      </div>
    </main>
  )
}
