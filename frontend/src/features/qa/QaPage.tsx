import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react"
import { Link } from "react-router-dom"
import {
  BookOpen,
  Check,
  ChevronDown,
  CircleAlert,
  GitCompareArrows,
  Loader2,
  MessageSquare,
  Search,
  TriangleAlert,
} from "lucide-react"
import { MarkdownView } from "@/components/markdown-view"
import { Button } from "@/components/ui/button"
import { EmptyState, ErrorState } from "@/components/ui/empty-state"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Skeleton, SkeletonRow } from "@/components/ui/skeleton"
import { StatusChip, type StatusTone } from "@/components/ui/status-chip"
import { Textarea } from "@/components/ui/textarea"
import { cn } from "@/lib/utils"
import type { QaAnswer, QaAssistant, QaCitation, QaRetrieved, QaTraceStep } from "@/api/qa"
import {
  COMPARE_SET,
  DEFAULT_ASSISTANT,
  EXAMPLE_QUESTIONS,
  assistantName,
  countLabel,
  formatLatency,
  fragmentAddress,
  pagesLabel,
  sourceLabel,
  stepLabel,
} from "@/features/qa/qa-model"
import { useQaAsk, useQaAssistants } from "@/features/qa/use-qa"

const FALLBACK_ASSISTANTS: QaAssistant[] = [
  { id: DEFAULT_ASSISTANT, name: DEFAULT_ASSISTANT, description: "" },
]

const EXAMPLE_CLASS =
  "rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-left text-xs text-slate-600 transition-colors hover:border-slate-300 hover:bg-slate-100 hover:text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring sm:rounded-full"

function isWideScreen(): boolean {
  return typeof window.matchMedia === "function" && window.matchMedia("(min-width: 1024px)").matches
}

export function QaPage() {
  const assistantsQuery = useQaAssistants()
  const { result, resultId, mode, busy, error, ask, compare, retry } = useQaAsk()
  const [assistant, setAssistant] = useState(DEFAULT_ASSISTANT)
  const [question, setQuestion] = useState("")
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const composerRef = useRef<HTMLDivElement>(null)
  const resultsRef = useRef<HTMLElement>(null)

  const assistants = assistantsQuery.data ?? FALLBACK_ASSISTANTS
  const names = useMemo(
    () => Object.fromEntries(assistants.map((item) => [item.id, item.name])),
    [assistants],
  )
  const description = assistants.find((item) => item.id === assistant)?.description ?? ""
  const trimmedQuestion = question.trim()
  const ready = trimmedQuestion.length >= 2 && !busy

  function submit() {
    if (ready) ask({ question: trimmedQuestion, assistant })
  }

  function submitCompare() {
    if (ready) compare({ question: trimmedQuestion, assistants: [...COMPARE_SET] })
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault()
      submit()
    }
  }

  function pickExample(example: string) {
    setQuestion(example)
    textareaRef.current?.focus()
  }

  useEffect(() => {
    if (!busy && !result && !error) return
    const results = resultsRef.current
    if (!results) return
    const sticky = isWideScreen() ? (composerRef.current?.offsetHeight ?? 0) : 0
    results.style.scrollMarginTop = `${sticky + 12}px`
    results.scrollIntoView({ behavior: "smooth", block: "start" })
  }, [busy, result, error])

  return (
    <div className="flex min-h-0 min-w-0 flex-1 flex-col overflow-x-hidden">
      <div
        id="screen-start-qa"
        className="min-w-0 flex-1 overflow-y-auto overflow-x-hidden overscroll-contain"
      >
        <div className="mx-auto flex w-full max-w-6xl flex-col gap-4 p-4 sm:p-6">
          <header className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0 flex-1 basis-80 space-y-1">
              <h1 className="text-xl font-semibold text-slate-900">База знаний по странам</h1>
              <p className="max-w-2xl text-sm leading-relaxed text-slate-500">
                Законы о визах и ВНЖ, налогах для ИП и B2B, банках и разрешениях на работу.
                Ассистент отвечает цитатами из законов и честно говорит «не знаю», когда ответа в
                базе нет.
              </p>
            </div>
            <Button asChild variant="outline" size="sm">
              <Link to="/chat" title="Многошаговая задача с планом и проверкой — в разделе «Агент»">
                <MessageSquare />
                Спросить агента
              </Link>
            </Button>
          </header>

          <div
            ref={composerRef}
            className="lg:sticky lg:top-0 lg:z-10 lg:-mx-2 lg:rounded-2xl lg:bg-slate-50 lg:p-2"
          >
            <section className="flex flex-col gap-3 rounded-xl border border-slate-200 bg-white p-3 shadow-sm">
              <Textarea
                ref={textareaRef}
                value={question}
                onChange={(event) => setQuestion(event.target.value)}
                onKeyDown={onKeyDown}
                placeholder="Вопрос по правилам страны: виза, налог, разрешение на работу, банк…"
                rows={2}
                maxHeight={160}
                aria-label="Вопрос"
              />
              <div className="flex flex-wrap items-center gap-2">
                <div className="flex items-center gap-1.5">
                  <span className="text-xs text-slate-500">Версия</span>
                  <Select value={assistant} onValueChange={setAssistant} disabled={busy}>
                    <SelectTrigger aria-label="Версия ассистента">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {assistants.map((item) => (
                        <SelectItem key={item.id} value={item.id}>
                          {item.name}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
                <div className="ml-auto flex items-center gap-2">
                  <Button size="sm" onClick={submit} disabled={!ready}>
                    <Search />
                    Спросить
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={!ready}
                    onClick={submitCompare}
                    title={`Тот же вопрос ${countLabel(COMPARE_SET.length, ["версии", "версиям", "версиям"])} сразу — видно, где кончаются документы и начинается выдумка`}
                  >
                    <GitCompareArrows />
                    Сравнить версии
                  </Button>
                </div>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 text-xs text-slate-500">
                <p className="min-w-0">{description}</p>
                <p className="shrink-0 max-sm:hidden">
                  Enter — спросить · Shift + Enter — новая строка
                </p>
              </div>
            </section>
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            <span className="mr-0.5 text-xs text-slate-500">Примеры</span>
            {EXAMPLE_QUESTIONS.map((example) => (
              <button
                key={example}
                type="button"
                onClick={() => pickExample(example)}
                className={EXAMPLE_CLASS}
              >
                {example}
              </button>
            ))}
          </div>

          <section
            ref={resultsRef}
            aria-label="Ответ"
            aria-live="polite"
            className="flex flex-col gap-3"
          >
            {busy ? <LoadingCards count={mode === "compare" ? COMPARE_SET.length : 1} /> : null}
            {!busy && error ? (
              <ErrorState
                compact
                icon={CircleAlert}
                title="Не удалось получить ответ"
                note={error.message}
                action={{ label: "Повторить", onClick: retry }}
              />
            ) : null}
            {!busy && result ? (
              <>
                <div className="flex flex-col gap-1">
                  <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
                    <h2 className="min-w-0 flex-1 basis-80 text-base font-medium leading-snug text-slate-900">
                      {result.answers[0]?.question}
                    </h2>
                    <span className="shrink-0 text-xs tabular-nums text-slate-400">
                      {countLabel(result.usage.model_calls, ["вызов", "вызова", "вызовов"])} модели
                      ·{" "}
                      {countLabel(result.usage.tokens_in + result.usage.tokens_out, [
                        "токен",
                        "токена",
                        "токенов",
                      ])}
                    </span>
                  </div>
                  {mode === "compare" ? (
                    <p className="text-xs leading-relaxed text-slate-500">
                      Сравнение версий:{" "}
                      {result.answers.map((a) => assistantName(a.assistant, names)).join(", ")}
                    </p>
                  ) : null}
                </div>
                <div
                  className={cn("grid gap-4", mode === "compare" && "items-start xl:grid-cols-2")}
                >
                  {result.answers.map((answer) => (
                    <AnswerCard
                      key={`${resultId}-${answer.assistant}`}
                      answer={answer}
                      name={assistantName(answer.assistant, names)}
                    />
                  ))}
                </div>
              </>
            ) : null}
          </section>

          {!busy && !result && !error ? (
            <div className="flex min-h-72 flex-col">
              <EmptyState
                icon={BookOpen}
                title="Здесь появится ответ"
                note="Задайте вопрос по правилам страны — ассистент ответит цитатами из законов, со страницами и ходом поиска."
              />
            </div>
          ) : null}
        </div>
      </div>
    </div>
  )
}

function LoadingCards({ count }: { count: number }) {
  return (
    <div role="status" aria-live="polite" className="flex flex-col gap-3">
      <div className="flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-4 py-3 text-sm text-slate-600 shadow-sm">
        <Loader2 className="size-4 shrink-0 animate-spin" strokeWidth={2} />
        {count > 1
          ? `Спрашиваю ${countLabel(count, ["версию", "версии", "версий"])} — обычно до минуты…`
          : "Ищу в законах и думаю — обычно 10–40 секунд…"}
      </div>
      <div aria-hidden className={cn("grid gap-4", count > 1 && "xl:grid-cols-2")}>
        {Array.from({ length: count }, (_, index) => (
          <div
            key={index}
            className="flex flex-col gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
          >
            <Skeleton className="h-5 w-40" />
            <SkeletonRow lines={4} />
            <Skeleton className="h-14 w-full" />
          </div>
        ))}
      </div>
    </div>
  )
}

function verdictOf(
  refused: boolean,
  found: number,
  missing: number,
): {
  label: string
  tone: StatusTone
} {
  if (refused) return { label: "не знает: в базе нет ответа", tone: "warn" }
  if (found > 0)
    return { label: `ответ с цитатами: ${found}`, tone: missing === 0 ? "good" : "bad" }
  return { label: "ответ без цитат", tone: "bad" }
}

function AnswerCard({ answer, name }: { answer: QaAnswer; name: string }) {
  const found = answer.citations.filter((citation) => citation.found).length
  const verdict = verdictOf(answer.refused, found, answer.citations.length - found)
  return (
    <article className="flex min-w-0 flex-col gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <header className="flex flex-wrap items-center gap-2">
        <h3 className="text-sm font-semibold text-slate-900">{name}</h3>
        <StatusChip tone={verdict.tone}>{verdict.label}</StatusChip>
        <span className="ml-auto shrink-0 text-xs tabular-nums text-slate-400">
          {formatLatency(answer.latency_ms)}
        </span>
      </header>
      <MarkdownView markdown={answer.text} chat />
      {answer.citations.length ? (
        <div className="flex flex-col gap-2 border-t border-slate-100 pt-3">
          <h4 className="text-xs font-medium text-slate-500">
            Цитаты из документов · {answer.citations.length}
          </h4>
          <ul className="flex flex-col gap-2">
            {answer.citations.map((citation, index) => (
              <CitationLine key={`${citation.quote}-${index}`} citation={citation} />
            ))}
          </ul>
        </div>
      ) : null}
      {answer.trace.length ? <TraceDetails answer={answer} /> : null}
    </article>
  )
}

function CitationLine({ citation }: { citation: QaCitation }) {
  return (
    <li
      className={cn(
        "flex gap-2.5 rounded-lg border px-3 py-2 text-xs",
        citation.found
          ? "border-slate-200 bg-slate-50/70"
          : "border-status-bad-line bg-status-bad-soft",
      )}
    >
      <span
        className={cn("mt-0.5 shrink-0", citation.found ? "text-slate-400" : "text-status-bad-fg")}
      >
        {citation.found ? (
          <Check className="size-3.5" strokeWidth={2.5} />
        ) : (
          <TriangleAlert className="size-3.5" strokeWidth={2} />
        )}
      </span>
      <span className="flex min-w-0 flex-col gap-0.5">
        <span className="font-medium break-words text-slate-700">
          {citation.doc}, стр. {pagesLabel(citation.page_start, citation.page_end)}
          {citation.title ? ` · ${citation.title}` : ""}
        </span>
        <span className="break-words leading-relaxed text-slate-600">«{citation.quote}»</span>
        {!citation.found ? (
          <span className="font-medium text-status-bad-fg">Цитаты нет в документах</span>
        ) : null}
      </span>
    </li>
  )
}

function TraceDetails({ answer }: { answer: QaAnswer }) {
  return (
    <details className="group rounded-lg border border-slate-200">
      <summary className="flex cursor-pointer list-none items-center gap-1.5 px-3 py-2 text-xs font-medium text-slate-600 [&::-webkit-details-marker]:hidden">
        <ChevronDown
          className="size-3.5 shrink-0 transition-transform group-open:rotate-180"
          strokeWidth={2}
        />
        Как искал ответ
        <span className="font-normal text-slate-400">
          {countLabel(answer.trace.length, ["шаг", "шага", "шагов"])} · фрагментов:{" "}
          {answer.retrieved.length}
        </span>
      </summary>
      <div className="flex flex-col gap-3 border-t border-slate-100 px-3 py-3">
        <ol className="flex flex-col gap-1.5">
          {answer.trace.map((step, index) => (
            <TraceLine key={`${step.step}-${index}`} step={step} />
          ))}
        </ol>
        {answer.retrieved.length ? (
          <div className="flex flex-col gap-1.5">
            <h4 className="text-xs font-medium text-slate-500">Найденные фрагменты</h4>
            <ul className="flex flex-col gap-2">
              {answer.retrieved.map((hit) => (
                <FragmentLine key={hit.id} hit={hit} />
              ))}
            </ul>
          </div>
        ) : null}
      </div>
    </details>
  )
}

function TraceLine({ step }: { step: QaTraceStep }) {
  return (
    <li className="flex gap-2 text-xs">
      <span className="w-36 shrink-0 text-slate-500">{stepLabel(step)}</span>
      <span className="min-w-0 break-words leading-relaxed text-slate-700">{step.detail}</span>
    </li>
  )
}

function FragmentLine({ hit }: { hit: QaRetrieved }) {
  return (
    <li className="flex flex-col gap-0.5 text-xs text-slate-600">
      <span className="flex flex-wrap items-center gap-1.5">
        <span className="tabular-nums text-slate-400">{hit.score.toFixed(3)}</span>
        <span className="rounded-full bg-slate-100 px-2 py-0.5 text-slate-600">
          {sourceLabel(hit.source)}
        </span>
        <span className="min-w-0 break-words">{fragmentAddress(hit)}</span>
      </span>
      <span className="line-clamp-2 leading-relaxed text-slate-500">{hit.text}</span>
    </li>
  )
}
