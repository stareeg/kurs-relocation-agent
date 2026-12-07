import { useState } from "react"
import {
  ChevronDown,
  ChevronRight,
  CircleSlash,
  FileText,
  Gauge,
  MessageSquare,
  PenLine,
  Quote,
  Search,
  ShieldAlert,
  TriangleAlert,
  type LucideIcon,
} from "lucide-react"
import { cn } from "@/lib/utils"
import type { QaAnswer, QaRetrieved, QaTraceStep } from "@/api/qa"
import {
  fragmentAddress,
  fragmentScorePct,
  pipelineOf,
  stepLabel,
  stepTone,
  type PipelineStage,
  type StepTone,
} from "@/features/qa/qa-model"

const STEP_ICONS: Record<string, LucideIcon> = {
  hyde: FileText,
  search: Search,
  evaluate: Gauge,
  rewrite: PenLine,
  refuse: CircleSlash,
  self_check: ShieldAlert,
  answer: MessageSquare,
  citations: Quote,
  error: TriangleAlert,
}

const TONE_DOT: Record<StepTone, string> = {
  neutral: "bg-slate-300",
  good: "bg-status-good-dot",
  warn: "bg-status-warn-dot",
  bad: "bg-status-bad-dot",
  strong: "bg-status-strong-dot",
  info: "bg-status-info-dot",
}

const TONE_RING: Record<StepTone, string> = {
  neutral: "border-slate-200 bg-slate-50 text-slate-500",
  good: "border-status-good-line bg-status-good-soft text-status-good-fg",
  warn: "border-status-warn-line bg-status-warn-soft text-status-warn-fg",
  bad: "border-status-bad-line bg-status-bad-soft text-status-bad-fg",
  strong: "border-status-strong-line bg-status-strong-soft text-status-strong-fg",
  info: "border-status-info-line bg-status-info-soft text-status-info-fg",
}

/** Панель хода поиска: свёрнутая — воронка и топ баллов, раскрытая — шаги и кандидаты с превью. */
export function TracePanel({ answer }: { answer: QaAnswer }) {
  const stages = pipelineOf(answer.assistant, answer.retrieved.length, answer.refused)
  const hasHits = answer.retrieved.length > 0
  return (
    <details
      className="group motion-fade rounded-lg border border-slate-200 bg-slate-50/40 open:bg-white"
      aria-label="Ход поиска"
    >
      <summary className="flex cursor-pointer list-none flex-col gap-2.5 px-3 py-2.5 [&::-webkit-details-marker]:hidden">
        <span className="flex items-center gap-2">
          <ChevronDown
            className="size-3.5 shrink-0 text-slate-400 transition-transform group-open:rotate-180"
            strokeWidth={2}
          />
          <span className="text-xs font-medium text-slate-600">Ход поиска</span>
          <span className="min-w-0 flex-1 overflow-hidden">
            <Funnel stages={stages} compact />
          </span>
        </span>
        {hasHits ? <ScoreSpark hits={answer.retrieved} refused={answer.refused} /> : null}
      </summary>
      <div className="flex flex-col gap-3 border-t border-slate-100 px-3 py-3">
        <Funnel stages={stages} />
        {answer.trace.length ? <StepStrip steps={answer.trace} /> : null}
        {hasHits ? (
          <FragmentBoard hits={answer.retrieved} refused={answer.refused} />
        ) : null}
      </div>
    </details>
  )
}

/** Воронка стадий: ширина блока отражает сужение выдачи. */
function Funnel({ stages, compact = false }: { stages: PipelineStage[]; compact?: boolean }) {
  const widths = stageWidths(stages)
  if (compact) {
    return (
      <span className="flex items-center gap-0.5" aria-label="Воронка">
        {stages
          .filter((stage) => stage.id !== "question")
          .map((stage, index) => (
            <span key={stage.id} className="flex items-center gap-0.5">
              {index > 0 ? (
                <ChevronRight
                  aria-hidden
                  className="size-3 shrink-0 text-slate-300"
                  strokeWidth={2}
                />
              ) : null}
              <span
                className={cn(
                  "h-5 rounded-md px-1.5 text-center text-[10px] leading-5 tabular-nums",
                  stageToneClass(stage),
                )}
                style={{ minWidth: `${Math.max(28, widths[stage.id] ?? 28)}px` }}
                title={stageTitle(stage)}
              >
                {compactStageLabel(stage)}
              </span>
            </span>
          ))}
      </span>
    )
  }
  return (
    <div className="flex flex-col gap-1.5" aria-label="Схема поиска: стадии пайплайна">
      <div className="flex items-stretch gap-1 overflow-x-auto pb-0.5">
        {stages.map((stage, index) => (
          <span key={stage.id} className="flex shrink-0 items-center gap-1">
            {index > 0 ? (
              <ChevronRight
                aria-hidden
                className="size-3.5 shrink-0 text-slate-300"
                strokeWidth={2}
              />
            ) : null}
            <span
              className={cn(
                "flex flex-col justify-center rounded-lg border px-2.5 py-1.5",
                stageToneClass(stage, true),
              )}
              style={{ minWidth: `${Math.max(56, widths[stage.id] ?? 56)}px` }}
            >
              <span className="whitespace-nowrap text-xs font-medium text-slate-700">
                {stage.label}
              </span>
              {stage.count != null ? (
                <span className="tabular-nums text-xs text-slate-400">{stage.count}</span>
              ) : null}
              {stage.rows?.map((row) => (
                <span
                  key={row}
                  className="block whitespace-nowrap text-xs tabular-nums text-slate-400"
                >
                  {row}
                </span>
              ))}
            </span>
          </span>
        ))}
      </div>
      <div className="flex h-1.5 overflow-hidden rounded-full bg-slate-100" aria-hidden>
        {stages
          .filter((stage) => stage.id !== "question")
          .map((stage) => (
            <span
              key={stage.id}
              className={cn("h-full first:rounded-l-full last:rounded-r-full", funnelFill(stage))}
              style={{ flexGrow: Math.max(1, stage.count ?? (stage.id === "answer" ? 1 : 8)) }}
            />
          ))}
      </div>
    </div>
  )
}

function stageWidths(stages: PipelineStage[]): Record<string, number> {
  const max = Math.max(1, ...stages.map((stage) => stage.count ?? 0))
  const out: Record<string, number> = {}
  for (const stage of stages) {
    if (stage.count != null) out[stage.id] = 28 + Math.round((stage.count / max) * 56)
    else if (stage.rows) out[stage.id] = 72
    else if (stage.id === "answer" || stage.id === "model") out[stage.id] = 44
    else out[stage.id] = 52
  }
  return out
}

function stageToneClass(stage: PipelineStage, bordered = false): string {
  if (stage.id === "answer" && stage.label === "Отказ") {
    return bordered
      ? "border-status-warn-line bg-status-warn-soft"
      : "bg-status-warn-soft text-status-warn-fg"
  }
  if (stage.id === "answer") {
    return bordered
      ? "border-status-good-line bg-status-good-soft"
      : "bg-status-good-soft text-status-good-fg"
  }
  if (stage.id === "top") {
    return bordered ? "border-slate-300 bg-white" : "bg-slate-200/80 text-slate-600"
  }
  return bordered ? "border-slate-200 bg-white" : "bg-slate-100 text-slate-500"
}

function funnelFill(stage: PipelineStage): string {
  if (stage.id === "answer" && stage.label === "Отказ") return "bg-status-warn-dot"
  if (stage.id === "answer") return "bg-status-good-dot"
  if (stage.id === "top" || stage.id === "rerank") return "bg-slate-500"
  if (stage.id === "rrf" || stage.id === "search") return "bg-slate-400"
  return "bg-slate-300"
}

function compactStageLabel(stage: PipelineStage): string {
  if (stage.count != null) return String(stage.count)
  if (stage.rows) return "×2"
  if (stage.id === "answer" && stage.label === "Отказ") return "∅"
  if (stage.id === "answer") return "✓"
  if (stage.id === "model") return "LLM"
  if (stage.id === "hyde") return "H"
  if (stage.id === "evaluate") return "?"
  if (stage.id === "rerank") return "R"
  if (stage.id === "rrf") return "∪"
  return stage.label.slice(0, 1)
}

function stageTitle(stage: PipelineStage): string {
  if (stage.count != null) return `${stage.label}: ${stage.count}`
  if (stage.rows) return `${stage.label}: ${stage.rows.join(", ")}`
  return stage.label
}

/** Мини-бары топ-кандидатов в свёрнутой панели — сразу видно, кто «победил». */
function ScoreSpark({ hits, refused }: { hits: QaRetrieved[]; refused: boolean }) {
  const max = Math.max(...hits.map((hit) => hit.score), 1e-9)
  return (
    <ol className="flex flex-col gap-1" aria-label="Топ кандидатов">
      {hits.slice(0, 3).map((hit, index) => (
        <li key={hit.id} className="flex items-center gap-2">
          <span className="w-3 shrink-0 text-right tabular-nums text-[10px] text-slate-400">
            {index + 1}
          </span>
          <span className="h-1.5 min-w-0 flex-1 overflow-hidden rounded-full bg-slate-200/80">
            <span
              className={cn(
                "block h-1.5 rounded-full",
                refused ? "bg-slate-300" : index === 0 ? "bg-slate-600" : "bg-slate-400",
              )}
              style={{ width: `${fragmentScorePct(hit.score, max)}%` }}
            />
          </span>
          <span className="w-10 shrink-0 text-right tabular-nums text-[10px] text-slate-500">
            {hit.score.toFixed(2)}
          </span>
          <span className="min-w-0 flex-1 truncate text-[10px] text-slate-500">
            {fragmentAddress(hit)}
          </span>
        </li>
      ))}
    </ol>
  )
}

function StepStrip({ steps }: { steps: QaTraceStep[] }) {
  const searchCount = steps.filter((step) => step.step === "search").length
  return (
    <ol className="flex flex-wrap items-start gap-1.5" aria-label="Шаги">
      {steps.map((step, index) => {
        const searchesBefore = steps
          .slice(0, index + 1)
          .filter((item) => item.step === "search").length
        const title =
          step.step === "search" && searchCount > 1 && searchesBefore > 1
            ? "Поиск — перезапрос"
            : stepLabel(step)
        const Icon = STEP_ICONS[step.step] ?? Search
        const tone = stepTone(step)
        return (
          <li
            key={`${step.step}-${index}`}
            className={cn(
              "flex max-w-full items-start gap-1.5 rounded-lg border px-2 py-1.5",
              TONE_RING[tone],
            )}
            title={step.detail}
          >
            <span
              className={cn("mt-1 size-1.5 shrink-0 rounded-full", TONE_DOT[tone])}
              aria-hidden
            />
            <Icon className="mt-0.5 size-3.5 shrink-0" strokeWidth={2} />
            <span className="min-w-0">
              <span className="block text-xs font-medium leading-tight">{title}</span>
              <span className="mt-0.5 block break-words text-[10px] leading-snug opacity-80">
                {shortDetail(step)}
              </span>
            </span>
          </li>
        )
      })}
    </ol>
  )
}

function shortDetail(step: QaTraceStep): string {
  const text = step.detail.trim()
  if (text.length <= 96) return text
  return `${text.slice(0, 93)}…`
}

/** Кандидаты: клик выбирает строку, текст фрагмента — в общей панели превью, без вложенных details. */
function FragmentBoard({ hits, refused }: { hits: QaRetrieved[]; refused: boolean }) {
  const [selected, setSelected] = useState(0)
  const max = Math.max(...hits.map((hit) => hit.score), 1e-9)
  const hit = hits[selected] ?? hits[0]
  return (
    <div className="grid gap-2 sm:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
      <ol className="flex flex-col gap-1" aria-label="Кандидаты">
        {hits.map((item, index) => {
          const active = index === selected
          return (
            <li key={item.id}>
              <button
                type="button"
                onClick={() => setSelected(index)}
                aria-pressed={active}
                className={cn(
                  "flex w-full items-center gap-2 rounded-lg border px-2 py-1.5 text-left transition-colors",
                  active
                    ? "border-slate-300 bg-white shadow-sm"
                    : "border-transparent bg-slate-50/80 hover:border-slate-200 hover:bg-white",
                )}
              >
                <span className="w-4 shrink-0 text-right tabular-nums text-xs text-slate-400">
                  {index + 1}
                </span>
                <span className="min-w-0 flex-1">
                  <span className="flex items-center justify-between gap-2">
                    <span className="truncate text-xs font-medium text-slate-700">
                      {fragmentAddress(item)}
                      {item.title ? ` · ${item.title}` : ""}
                    </span>
                    <span className="shrink-0 tabular-nums text-xs text-slate-500">
                      {item.score.toFixed(3)}
                    </span>
                  </span>
                  <span className="mt-1 block h-1.5 overflow-hidden rounded-full bg-slate-100">
                    <span
                      className={cn(
                        "block h-1.5 rounded-full",
                        refused ? "bg-slate-300" : index === 0 ? "bg-slate-600" : "bg-slate-400",
                      )}
                      style={{ width: `${fragmentScorePct(item.score, max)}%` }}
                    />
                  </span>
                </span>
              </button>
            </li>
          )
        })}
      </ol>
      <div className="rounded-lg border border-slate-200 bg-white px-3 py-2.5">
        <p className="text-xs font-medium text-slate-600">
          {fragmentAddress(hit)}
          {hit.title ? ` · ${hit.title}` : ""}
        </p>
        <p className="mt-1.5 text-xs leading-relaxed text-slate-600">{hit.text}</p>
      </div>
    </div>
  )
}
