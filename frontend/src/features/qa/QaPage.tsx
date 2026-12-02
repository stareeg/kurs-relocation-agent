import { useMemo, useState, type KeyboardEvent } from "react"
import { Link } from "react-router-dom"
import { ChevronDown, Loader2 } from "lucide-react"
import { MarkdownView } from "@/components/markdown-view"
import { Button } from "@/components/ui/button"
import { Textarea } from "@/components/ui/textarea"
import { cn } from "@/lib/utils"
import type { QaAnswer, QaAssistant, QaCitation, QaRetrieved, QaTraceStep } from "@/api/qa"
import {
  COMPARE_SET,
  DEFAULT_ASSISTANT,
  EXAMPLE_QUESTIONS,
  assistantName,
  formatLatency,
  fragmentAddress,
  sourceLabel,
  stepLabel,
} from "@/features/qa/qa-model"
import { useQaAsk, useQaAssistants } from "@/features/qa/use-qa"

const FALLBACK_ASSISTANTS: QaAssistant[] = [{ id: DEFAULT_ASSISTANT, name: "a3", description: "" }]

/** Раздел «База знаний»: вопрос по правилам стран → ответ версии ассистента с цитатами. */
export function QaPage() {
  const assistantsQuery = useQaAssistants()
  const { result, mode, busy, error, ask, compare } = useQaAsk()
  const [assistant, setAssistant] = useState(DEFAULT_ASSISTANT)
  const [question, setQuestion] = useState("")
  const assistants = assistantsQuery.data ?? FALLBACK_ASSISTANTS
  const names = useMemo(
    () => Object.fromEntries(assistants.map((a) => [a.id, a.name])),
    [assistants],
  )

  const ready = question.trim().length >= 2 && !busy

  function submit() {
    if (ready) ask({ question: question.trim(), assistant })
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault()
      submit()
    }
  }

  return (
    <div className="mx-auto flex w-full max-w-6xl flex-col gap-4 p-4 sm:p-6">
      <header className="flex flex-col gap-1">
        <h1 className="text-lg text-slate-900">База знаний по странам</h1>
        <p className="text-sm text-slate-500">
          Законы о визах и ВНЖ, налогах для ИП и B2B, банках и разрешениях на работу. Ассистент
          отвечает цитатами из законов и честно говорит «не знаю», когда ответа в базе нет. Агент с
          планом и судьёй — на экране{" "}
          <Link to="/chat" className="underline underline-offset-2">
            Агент
          </Link>
          .
        </p>
      </header>

      <div className="grid gap-4 lg:grid-cols-[300px_minmax(0,1fr)]">
        <aside className="flex flex-col gap-3">
          <section className="rounded-xl border border-slate-200 bg-white p-3">
            <h2 className="text-xs font-medium text-slate-500">Версия ассистента</h2>
            <div
              role="radiogroup"
              aria-label="Версия ассистента"
              className="mt-2 flex flex-col gap-1"
            >
              {assistants.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  role="radio"
                  aria-checked={item.id === assistant}
                  onClick={() => setAssistant(item.id)}
                  className={cn(
                    "flex flex-col items-start gap-0.5 rounded-lg border px-3 py-2 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                    item.id === assistant
                      ? "border-slate-400 bg-slate-50"
                      : "border-transparent hover:bg-slate-50",
                  )}
                >
                  <span className="text-sm text-slate-900">{item.name}</span>
                  {item.description ? (
                    <span className="text-xs text-slate-500">{item.description}</span>
                  ) : null}
                </button>
              ))}
            </div>
          </section>
          <p className="text-xs text-slate-500">
            «Сравнить версии» задаёт вопрос модели без базы, поиску по словам, гибридному поиску и
            самопроверке — так видно, где кончаются документы и начинается выдумка.
          </p>
        </aside>

        <main className="flex min-w-0 flex-col gap-4">
          <section className="flex flex-col gap-2 rounded-xl border border-slate-200 bg-white p-3">
            <Textarea
              value={question}
              onChange={(event) => setQuestion(event.target.value)}
              onKeyDown={onKeyDown}
              placeholder="Вопрос по правилам страны: виза, налог, разрешение на работу, банк…"
              rows={3}
              aria-label="Вопрос"
            />
            <div className="flex flex-wrap items-center gap-2">
              <Button size="sm" onClick={submit} disabled={!ready}>
                Спросить
              </Button>
              <Button
                size="sm"
                variant="outline"
                disabled={!ready}
                onClick={() => compare({ question: question.trim(), assistants: [...COMPARE_SET] })}
              >
                Сравнить версии
              </Button>
              {result ? (
                <span className="text-xs text-slate-500">
                  {result.usage.model_calls} вызовов модели,{" "}
                  {result.usage.tokens_in + result.usage.tokens_out} токенов
                </span>
              ) : null}
            </div>
            <div className="flex flex-wrap gap-1">
              {EXAMPLE_QUESTIONS.map((example) => (
                <button
                  key={example}
                  type="button"
                  onClick={() => setQuestion(example)}
                  className="rounded-full border border-slate-200 px-2.5 py-0.5 text-xs text-slate-600 transition-colors hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  {example}
                </button>
              ))}
            </div>
          </section>

          {error ? (
            <p className="rounded-lg bg-status-bad-soft px-3 py-2 text-sm text-status-bad-fg">
              {error.message}
            </p>
          ) : null}

          {busy ? (
            <section className="flex items-center gap-2 rounded-xl border border-slate-200 bg-white p-4 text-sm text-slate-500">
              <Loader2 className="size-4 animate-spin" strokeWidth={2} />
              Ищу в законах и думаю — обычно 10–40 секунд.
            </section>
          ) : null}

          {!busy && result
            ? result.answers.map((answer, index) => (
                <AnswerCard
                  key={`${answer.assistant}-${index}-${result.usage.model_calls}`}
                  answer={answer}
                  name={assistantName(answer.assistant, names)}
                  showMode={mode === "compare"}
                />
              ))
            : null}

          {!busy && !result && !error ? (
            <p className="text-sm text-slate-500">
              Выберите версию, задайте вопрос — ответ появится здесь с цитатами, страницами и ходом
              поиска.
            </p>
          ) : null}
        </main>
      </div>
    </div>
  )
}

function AnswerCard({
  answer,
  name,
  showMode,
}: {
  answer: QaAnswer
  name: string
  showMode: boolean
}) {
  const found = answer.citations.filter((c) => c.found).length
  const missing = answer.citations.length - found
  return (
    <section className="flex flex-col gap-3 rounded-xl border border-slate-200 bg-white p-4">
      <header className="flex flex-wrap items-center gap-2">
        <h2 className="text-sm font-medium text-slate-900">{name}</h2>
        <VerdictBadge refused={answer.refused} found={found} missing={missing} />
        <span className="text-xs text-slate-500">{formatLatency(answer.latency_ms)}</span>
        {showMode ? <span className="text-xs text-slate-400">сравнение версий</span> : null}
      </header>
      <MarkdownView markdown={answer.text} chat />
      {answer.citations.length ? (
        <ul className="flex flex-col gap-1.5">
          {answer.citations.map((citation, index) => (
            <CitationLine key={`${citation.quote}-${index}`} citation={citation} />
          ))}
        </ul>
      ) : null}
      {answer.trace.length ? (
        <details className="group rounded-lg border border-slate-200">
          <summary className="flex cursor-pointer list-none items-center gap-1 px-3 py-2 text-xs text-slate-600 [&::-webkit-details-marker]:hidden">
            <ChevronDown
              className="size-3.5 transition-transform group-open:rotate-180"
              strokeWidth={2}
            />
            Как искал: {answer.trace.length} шагов, фрагментов: {answer.retrieved.length}
          </summary>
          <div className="flex flex-col gap-3 border-t border-slate-100 px-3 py-2">
            <ol className="flex flex-col gap-1">
              {answer.trace.map((step, index) => (
                <TraceLine key={`${step.step}-${index}`} step={step} />
              ))}
            </ol>
            {answer.retrieved.length ? (
              <ul className="flex flex-col gap-1">
                {answer.retrieved.map((hit) => (
                  <FragmentLine key={hit.id} hit={hit} />
                ))}
              </ul>
            ) : null}
          </div>
        </details>
      ) : null}
    </section>
  )
}

function VerdictBadge({
  refused,
  found,
  missing,
}: {
  refused: boolean
  found: number
  missing: number
}) {
  const label = refused
    ? "не знает: в базе нет ответа"
    : found > 0
      ? `ответ с цитатами: ${found}`
      : "ответ без цитат"
  const tone = refused
    ? "bg-status-warn-soft text-status-warn-fg"
    : found > 0 && missing === 0
      ? "bg-status-good-soft text-status-good-fg"
      : "bg-status-bad-soft text-status-bad-fg"
  return <span className={cn("rounded-full px-2 py-0.5 text-xs", tone)}>{label}</span>
}

function CitationLine({ citation }: { citation: QaCitation }) {
  const pages =
    citation.page_start === citation.page_end
      ? `${citation.page_start}`
      : `${citation.page_start}–${citation.page_end}`
  return (
    <li
      className={cn(
        "flex flex-col gap-0.5 rounded-lg border px-3 py-2 text-xs",
        citation.found
          ? "border-slate-200 text-slate-700"
          : "border-status-bad-line bg-status-bad-soft text-status-bad-fg",
      )}
    >
      <span className="text-slate-500">
        {citation.found ? `${citation.doc}, стр. ${pages}` : "цитаты нет в документах"}
        {citation.title && citation.found ? ` — ${citation.title}` : ""}
      </span>
      <span>«{citation.quote}»</span>
    </li>
  )
}

function TraceLine({ step }: { step: QaTraceStep }) {
  return (
    <li className="flex gap-2 text-xs">
      <span className="w-44 shrink-0 text-slate-500">{stepLabel(step)}</span>
      <span className="min-w-0 break-words text-slate-700">{step.detail}</span>
    </li>
  )
}

function FragmentLine({ hit }: { hit: QaRetrieved }) {
  return (
    <li className="flex flex-wrap items-center gap-2 text-xs text-slate-600">
      <span className="tabular-nums text-slate-400">{hit.score.toFixed(3)}</span>
      <span className="rounded-full bg-slate-100 px-2 py-0.5 text-slate-600">
        {sourceLabel(hit.source)}
      </span>
      <span className="min-w-0 truncate">{fragmentAddress(hit)}</span>
    </li>
  )
}
