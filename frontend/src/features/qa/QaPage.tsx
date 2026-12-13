import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react"
import { Link } from "react-router-dom"
import { CircleAlert, GitCompareArrows, Loader2, MessageSquare, Search } from "lucide-react"
import { MarkdownView } from "@/components/markdown-view"
import { Button } from "@/components/ui/button"
import { ErrorState } from "@/components/ui/empty-state"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Skeleton, SkeletonRow } from "@/components/ui/skeleton"
import { Textarea } from "@/components/ui/textarea"
import { cn } from "@/lib/utils"
import type { QaAnswer, QaAssistant, QaCitation } from "@/api/qa"
import {
  COMPARE_SET,
  DEFAULT_ASSISTANT,
  EXAMPLE_QUESTIONS,
  assistantName,
  formatLatency,
  pagesLabel,
} from "@/features/qa/qa-model"
import { TracePanel } from "@/features/qa/trace-panel"
import { useQaAsk, useQaAssistants } from "@/features/qa/use-qa"

const FALLBACK_ASSISTANTS: QaAssistant[] = [
  { id: DEFAULT_ASSISTANT, name: DEFAULT_ASSISTANT, description: "" },
]

const EDGE = {
  good: "border-l-status-good-dot",
  warn: "border-l-status-warn-dot",
  bad: "border-l-status-bad-dot",
  mute: "border-l-slate-200",
} as const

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
        <div
          className={cn(
            "mx-auto flex w-full flex-col gap-5 p-4 sm:p-6",
            mode === "compare" ? "max-w-6xl" : "max-w-3xl",
          )}
        >
          <header className="flex items-center justify-between gap-3">
            <h1 className="text-xl font-semibold text-slate-900">База знаний</h1>
            <Button asChild variant="ghost" size="sm">
              <Link to="/chat">
                <MessageSquare />
                Агент
              </Link>
            </Button>
          </header>

          <div
            ref={composerRef}
            className="lg:sticky lg:top-0 lg:z-10 lg:-mx-2 lg:rounded-2xl lg:bg-slate-50 lg:p-2"
          >
            <section className="flex flex-col gap-2 rounded-xl border border-slate-200 bg-white p-3 shadow-sm">
              <Textarea
                ref={textareaRef}
                value={question}
                onChange={(event) => setQuestion(event.target.value)}
                onKeyDown={onKeyDown}
                placeholder="Вопрос по визе, налогу, разрешению…"
                rows={2}
                maxHeight={140}
                aria-label="Вопрос"
              />
              <div className="flex flex-wrap items-center gap-2">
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
                    aria-label="Сравнить"
                    title="Сравнить версии"
                  >
                    <GitCompareArrows />
                  </Button>
                </div>
              </div>
            </section>
          </div>

          {!result && !busy ? (
            <div className="flex flex-col gap-1.5">
              {EXAMPLE_QUESTIONS.map((example) => (
                <button
                  key={example}
                  type="button"
                  onClick={() => {
                    setQuestion(example)
                    textareaRef.current?.focus()
                  }}
                  className="rounded-lg px-2 py-1.5 text-left text-sm text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  {example}
                </button>
              ))}
            </div>
          ) : null}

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
              <div className={cn("grid gap-3", mode === "compare" && "items-start xl:grid-cols-2")}>
                {result.answers.map((answer) => (
                  <AnswerCard
                    key={`${resultId}-${answer.assistant}`}
                    answer={answer}
                    name={assistantName(answer.assistant, names)}
                    showName={mode === "compare" || result.answers.length > 1}
                  />
                ))}
              </div>
            ) : null}
          </section>
        </div>
      </div>
    </div>
  )
}

function LoadingCards({ count }: { count: number }) {
  return (
    <div role="status" aria-live="polite" className="flex flex-col gap-3">
      <div className="flex items-center gap-2 text-sm text-slate-500">
        <Loader2 className="size-4 shrink-0 animate-spin" strokeWidth={2} />
        {count > 1 ? "Сравниваю…" : "Ищу…"}
      </div>
      <div aria-hidden className={cn("grid gap-3", count > 1 && "xl:grid-cols-2")}>
        {Array.from({ length: count }, (_, index) => (
          <div
            key={index}
            className="flex flex-col gap-3 rounded-xl border border-slate-200 border-l-4 border-l-slate-200 bg-white p-4"
          >
            <SkeletonRow lines={3} />
            <Skeleton className="mx-auto h-7 w-3/4" />
            <Skeleton className="mx-auto h-7 w-1/2" />
          </div>
        ))}
      </div>
    </div>
  )
}

function AnswerCard({
  answer,
  name,
  showName,
}: {
  answer: QaAnswer
  name: string
  showName: boolean
}) {
  const found = answer.citations.filter((c) => c.found)
  const edge = answer.refused
    ? "warn"
    : found.length
      ? "good"
      : answer.citations.length
        ? "bad"
        : "mute"
  const primary = found[0] ?? answer.citations[0]

  return (
    <article
      className={cn(
        "motion-rise flex min-w-0 flex-col gap-4 rounded-xl border border-slate-200 border-l-4 bg-white p-4 shadow-sm",
        EDGE[edge],
      )}
    >
      {(showName || answer.latency_ms > 0) && (
        <header className="flex items-baseline justify-between gap-2">
          {showName ? <h3 className="text-sm font-semibold text-slate-900">{name}</h3> : <span />}
          <span className="text-xs tabular-nums text-slate-400">
            {formatLatency(answer.latency_ms)}
          </span>
        </header>
      )}

      <div className="text-[15px] leading-relaxed text-slate-900">
        <MarkdownView markdown={answer.text} chat />
      </div>

      {answer.refused && !primary ? (
        <p className="rounded-lg bg-status-warn-soft px-3 py-2 text-sm text-status-warn-fg">
          в базе нет ответа
        </p>
      ) : null}

      {primary ? <CitationFocus citation={primary} /> : null}

      {answer.retrieved.length || answer.assistant.startsWith("a") ? (
        <TracePanel answer={answer} />
      ) : null}
    </article>
  )
}

function CitationFocus({ citation }: { citation: QaCitation }) {
  return (
    <figure
      className={cn(
        "rounded-lg px-3 py-2.5",
        citation.found ? "bg-status-good-soft" : "bg-status-bad-soft",
      )}
    >
      <blockquote
        className={cn(
          "text-sm leading-relaxed",
          citation.found ? "text-slate-800" : "text-status-bad-fg",
        )}
      >
        «{citation.quote}»
      </blockquote>
      <figcaption
        className={cn(
          "mt-1 text-xs",
          citation.found ? "text-status-good-fg" : "text-status-bad-fg",
        )}
      >
        {citation.doc}, стр. {pagesLabel(citation.page_start, citation.page_end)}
        {citation.title ? ` · ${citation.title}` : ""}
        {citation.source_url?.startsWith("https://") && (
          <>
            {" · "}
            <a
              href={citation.source_url}
              target="_blank"
              rel="noreferrer"
              className="font-medium underline underline-offset-2"
            >
              Открыть источник
            </a>
            {citation.source_fetched_at &&
              ` · загружен ${citation.source_fetched_at.split("-").reverse().join(".")}`}
          </>
        )}
      </figcaption>
    </figure>
  )
}
