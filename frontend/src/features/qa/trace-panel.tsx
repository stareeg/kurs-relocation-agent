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
  countLabel,
  fragmentAddress,
  fragmentScorePct,
  pipelineOf,
  sourceLabel,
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

const TONE_NODE: Record<StepTone, string> = {
  neutral: "border-slate-200 bg-slate-50 text-slate-500",
  good: "border-status-good-line bg-status-good-soft text-status-good-fg",
  warn: "border-status-warn-line bg-status-warn-soft text-status-warn-fg",
  bad: "border-status-bad-line bg-status-bad-soft text-status-bad-fg",
  strong: "border-status-strong-line bg-status-strong-soft text-status-strong-fg",
  info: "border-status-info-line bg-status-info-soft text-status-info-fg",
}

/** Панель «Как искал»: свёрнутая — мини-схема пайплайна, раскрытая — схема, шаги и кандидаты. */
export function TracePanel({ answer }: { answer: QaAnswer }) {
  const stages = pipelineOf(answer.assistant, answer.retrieved.length, answer.refused)
  return (
    <details className="group rounded-lg border border-slate-200">
      <summary className="flex cursor-pointer list-none flex-wrap items-center gap-x-2 gap-y-1.5 px-3 py-2 [&::-webkit-details-marker]:hidden">
        <ChevronDown
          className="size-3.5 shrink-0 text-slate-400 transition-transform group-open:rotate-180"
          strokeWidth={2}
        />
        <span className="text-xs font-medium text-slate-600">Как искал</span>
        <PipelineStrip stages={stages} compact />
      </summary>
      <div className="flex flex-col gap-4 border-t border-slate-100 px-3 py-3">
        <PipelineStrip stages={stages} />
        <StepTimeline steps={answer.trace} />
        {answer.retrieved.length ? (
          <FragmentRanking hits={answer.retrieved} refused={answer.refused} />
        ) : null}
      </div>
    </details>
  )
}

function PipelineStrip({ stages, compact = false }: { stages: PipelineStage[]; compact?: boolean }) {
  if (compact) {
    return (
      <span className="flex min-w-0 flex-wrap items-center gap-1">
        {stages
          .filter((stage) => stage.id !== "question")
          .map((stage, index) => (
            <span key={stage.id} className="flex items-center gap-1">
              {index > 0 ? (
                <ChevronRight aria-hidden className="size-3 shrink-0 text-slate-300" strokeWidth={2} />
              ) : null}
              <span
                className={cn(
                  "whitespace-nowrap rounded-full bg-slate-100 px-2 py-0.5 text-xs",
                  stage.id === "answer" && stage.label === "Отказ"
                    ? "text-status-warn-fg"
                    : "text-slate-500",
                )}
              >
                {compactLabel(stage)}
              </span>
            </span>
          ))}
      </span>
    )
  }
  return (
    <div
      className="flex items-center gap-1 overflow-x-auto pb-1"
      aria-label="Схема поиска: стадии пайплайна"
    >
      {stages.map((stage, index) => (
        <span key={stage.id} className="flex shrink-0 items-center gap-1">
          {index > 0 ? (
            <ChevronRight aria-hidden className="size-3.5 shrink-0 text-slate-300" strokeWidth={2} />
          ) : null}
          <span className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5">
            <span className="flex items-baseline gap-1.5 whitespace-nowrap">
              <span className="text-xs font-medium text-slate-700">{stage.label}</span>
              {stage.count != null ? (
                <span className="tabular-nums text-xs text-slate-400">{stage.count}</span>
              ) : null}
            </span>
            {stage.rows?.map((row) => (
              <span key={row} className="block whitespace-nowrap text-xs tabular-nums text-slate-400">
                {row}
              </span>
            ))}
          </span>
        </span>
      ))}
    </div>
  )
}

function compactLabel(stage: PipelineStage): string {
  if (stage.id === "top") return countLabel(stage.count ?? 0, ["фрагмент", "фрагмента", "фрагментов"])
  return stage.rows ? "bm25 + эмбеддинги" : stage.label.toLowerCase()
}

function StepTimeline({ steps }: { steps: QaTraceStep[] }) {
  const searchCount = steps.filter((step) => step.step === "search").length
  const items = steps.map((step, index) => {
    const searchesBefore = steps
      .slice(0, index + 1)
      .filter((item) => item.step === "search").length
    const title =
      step.step === "search" && searchCount > 1 && searchesBefore > 1
        ? "Поиск — перезапрос"
        : stepLabel(step)
    return { step, title }
  })
  return (
    <div className="flex flex-col gap-2">
      <h4 className="text-xs font-medium text-slate-500">Шаги</h4>
      <ol className="flex flex-col">
        {items.map((item, index) => (
          <TimelineStep
            key={`${item.step.step}-${index}`}
            step={item.step}
            title={item.title}
            last={index === items.length - 1}
          />
        ))}
      </ol>
    </div>
  )
}

function TimelineStep({ step, title, last }: { step: QaTraceStep; title: string; last: boolean }) {
  const Icon = STEP_ICONS[step.step] ?? Search
  const tone = stepTone(step)
  return (
    <li className={cn("relative flex gap-2.5", !last && "pb-3")}>
      {!last ? (
        <span
          aria-hidden
          className="absolute bottom-0 left-[11px] top-7 w-px bg-slate-200"
        />
      ) : null}
      <span
        className={cn(
          "relative z-10 flex size-6 shrink-0 items-center justify-center rounded-full border",
          TONE_NODE[tone],
        )}
      >
        <Icon className="size-3.5" strokeWidth={2} />
      </span>
      <span className="min-w-0 flex-1 pt-0.5">
        <span className="block text-xs font-medium text-slate-700">{title}</span>
        <span className="mt-0.5 block break-words leading-relaxed text-xs text-slate-500">
          {step.detail}
        </span>
      </span>
    </li>
  )
}

function FragmentRanking({ hits, refused }: { hits: QaRetrieved[]; refused: boolean }) {
  const max = Math.max(...hits.map((hit) => hit.score))
  return (
    <div className="flex flex-col gap-2">
      <h4 className="text-xs font-medium text-slate-500">
        Кандидаты · {sourceLabel(hits[0]?.source ?? "")} ·{" "}
        {countLabel(hits.length, ["в промпт", "в промпт", "в промпт"])}
      </h4>
      <ol className="flex flex-col gap-1.5">
        {hits.map((hit, index) => (
          <FragmentRow
            key={hit.id}
            hit={hit}
            rank={index + 1}
            pct={fragmentScorePct(hit.score, max)}
            lead={index === 0}
            refused={refused}
          />
        ))}
      </ol>
    </div>
  )
}

function FragmentRow({
  hit,
  rank,
  pct,
  lead,
  refused,
}: {
  hit: QaRetrieved
  rank: number
  pct: number
  lead: boolean
  refused: boolean
}) {
  return (
    <li>
      <details className="group rounded-lg border border-slate-200 bg-white">
        <summary className="flex cursor-pointer list-none items-center gap-2.5 px-2.5 py-2 [&::-webkit-details-marker]:hidden">
          <span className="w-4 shrink-0 text-right tabular-nums text-xs text-slate-400">{rank}</span>
          <span className="min-w-0 flex-1">
            <span className="flex items-center justify-between gap-2">
              <span className="truncate text-xs font-medium text-slate-700">
                {fragmentAddress(hit)}
                {hit.title ? ` · ${hit.title}` : ""}
              </span>
              <span className="shrink-0 tabular-nums text-xs text-slate-500">
                {hit.score.toFixed(3)}
              </span>
            </span>
            <span className="mt-1.5 block h-1.5 overflow-hidden rounded-full bg-slate-100">
              <span
                className={cn(
                  "block h-1.5 rounded-full",
                  refused ? "bg-slate-300" : lead ? "bg-slate-600" : "bg-slate-400",
                )}
                style={{ width: `${pct}%` }}
              />
            </span>
          </span>
          <ChevronDown
            className="size-3.5 shrink-0 text-slate-300 transition-transform group-open:rotate-180"
            strokeWidth={2}
          />
        </summary>
        <p className="border-t border-slate-100 px-2.5 py-2 text-xs leading-relaxed text-slate-600">
          {hit.text}
        </p>
      </details>
    </li>
  )
}
