import { useState, type CSSProperties } from "react"
import { cn } from "@/lib/utils"
import type { QaAnswer, QaRetrieved } from "@/api/qa"
import {
  fragmentAddress,
  fragmentScorePct,
  funnelOf,
  type FunnelStep,
} from "@/features/qa/qa-model"

/**
 * Retrieval на виду: воронка сужается сверху вниз, ниже — ранжированный список.
 * #1 подсвечен — это фрагмент, на котором держится ответ.
 */
export function TracePanel({ answer }: { answer: QaAnswer }) {
  const hits = answer.retrieved
  const steps = funnelOf(answer.assistant, hits.length, answer.refused)
  if (!hits.length && !steps.length) return null

  return (
    <div className="flex flex-col gap-3" aria-label="Как искали">
      {steps.length ? <Funnel steps={steps} /> : null}
      {hits.length ? <RankedHits hits={hits} refused={answer.refused} /> : null}
    </div>
  )
}

/** Воронка: каждая ступень уже предыдущей — видно, как отсев идёт к ответу. */
function Funnel({ steps }: { steps: FunnelStep[] }) {
  return (
    <div className="flex flex-col items-center gap-1" aria-label="Воронка поиска">
      {steps.map((step, index) => (
        <div key={step.id} className="flex w-full flex-col items-center gap-1">
          {index > 0 ? (
            <span aria-hidden className="h-2 w-px bg-slate-200" />
          ) : null}
          {step.split ? (
            <div className="flex w-full justify-center gap-2" style={{ width: `${step.width}%` }}>
              {step.split.map((channel) => (
                <FunnelShelf
                  key={channel.label}
                  label={channel.label}
                  count={channel.count}
                  className="flex-1"
                />
              ))}
            </div>
          ) : (
            <FunnelShelf
              label={step.label}
              count={step.count}
              tone={step.tone}
              style={{ width: `${step.width}%` }}
            />
          )}
        </div>
      ))}
    </div>
  )
}

function FunnelShelf({
  label,
  count,
  tone = "neutral",
  className,
  style,
}: {
  label: string
  count?: number
  tone?: FunnelStep["tone"]
  className?: string
  style?: CSSProperties
}) {
  return (
    <div
      className={cn(
        "flex h-7 items-center justify-center gap-1.5 rounded-md px-2 text-xs tabular-nums",
        tone === "end-good" && "bg-status-good-soft font-medium text-status-good-fg",
        tone === "end-warn" && "bg-status-warn-soft font-medium text-status-warn-fg",
        tone === "check" && "bg-status-info-soft text-status-info-fg",
        tone === "neutral" && "bg-slate-100 text-slate-600",
        className,
      )}
      style={style}
      title={count != null ? `${label}: ${count}` : label}
    >
      <span>{label}</span>
      {count != null ? <span className="opacity-70">{count}</span> : null}
    </div>
  )
}

function RankedHits({ hits, refused }: { hits: QaRetrieved[]; refused: boolean }) {
  const [open, setOpen] = useState<number | null>(0)
  const max = Math.max(...hits.map((hit) => hit.score), 1e-9)

  return (
    <ol className="flex flex-col gap-1" aria-label="Ранжирование">
      {hits.map((hit, index) => {
        const lead = index === 0
        const expanded = open === index
        return (
          <li key={hit.id}>
            <button
              type="button"
              aria-expanded={expanded}
              onClick={() => setOpen(expanded ? null : index)}
              className={cn(
                "flex w-full items-center gap-2.5 rounded-lg px-2 py-1.5 text-left transition-colors",
                expanded && "bg-slate-50",
                lead && !refused && "ring-1 ring-status-good-line",
              )}
            >
              <span
                className={cn(
                  "flex size-5 shrink-0 items-center justify-center rounded-full text-[10px] font-medium tabular-nums",
                  lead && !refused
                    ? "bg-status-good-soft text-status-good-fg"
                    : refused
                      ? "bg-slate-100 text-slate-400"
                      : "bg-slate-100 text-slate-500",
                )}
              >
                {index + 1}
              </span>
              <span className="min-w-0 flex-1">
                <span className="flex items-baseline justify-between gap-2">
                  <span
                    className={cn(
                      "truncate text-xs",
                      lead && !refused ? "font-medium text-slate-800" : "text-slate-600",
                    )}
                  >
                    {fragmentAddress(hit)}
                    {hit.title ? ` · ${hit.title}` : ""}
                  </span>
                  <span className="shrink-0 tabular-nums text-[10px] text-slate-400">
                    {hit.score.toFixed(2)}
                  </span>
                </span>
                <span className="mt-1 block h-1 overflow-hidden rounded-full bg-slate-100">
                  <span
                    className={cn(
                      "block h-1 rounded-full transition-[width]",
                      refused
                        ? "bg-slate-300"
                        : lead
                          ? "bg-status-good-dot"
                          : "bg-slate-400",
                    )}
                    style={{ width: `${fragmentScorePct(hit.score, max)}%` }}
                  />
                </span>
              </span>
            </button>
            {expanded ? (
              <p className="motion-fade px-2 pb-2 pl-9 text-xs leading-relaxed text-slate-500">
                {hit.text}
              </p>
            ) : null}
          </li>
        )
      })}
    </ol>
  )
}
