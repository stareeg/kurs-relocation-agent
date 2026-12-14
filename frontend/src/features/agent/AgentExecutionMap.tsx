import type { AgentEvent } from "@/api/agent"
import { cn } from "@/lib/utils"
import { toolLabel } from "./run-summary"

type Call = { id: number; label: string; error?: string; fallback: boolean }
type Step = {
  id: number
  index: unknown
  title: string
  done?: boolean
  error?: string
  calls: Call[]
  changedPlan?: string
}

function executionSteps(events: AgentEvent[]) {
  const steps: Step[] = []
  let step: Step | undefined
  let searchFailed = false
  let changedPlan: string | undefined
  for (const { id, type, payload: p } of events) {
    if (type === "step_started") {
      step = { id, index: p.index, title: String(p.title ?? "Шаг"), calls: [], changedPlan }
      steps.push(step)
      searchFailed = false
      changedPlan = undefined
    } else if (type === "plan_changed" && (p.action === "rebuild" || p.action === "rework")) {
      changedPlan = typeof p.reason === "string" && p.reason ? p.reason : "План пересмотрен"
    } else if (step && type === "tool_called" && (p.index == null || p.index === step.index)) {
      const tool = String(p.tool ?? "")
      const error =
        p.ok === false ? String(p.error || "Инструмент завершился с ошибкой") : undefined
      const fallback = searchFailed && tool === "read_work_terms" && !p.subagent
      step.calls.push({ id, label: toolLabel(tool), error, fallback })
      if (tool === "search_vacancies" && !p.subagent) {
        searchFailed =
          error != null && ["unavailable", "timeout", "busy"].includes(String(p.error_type))
      } else if (fallback) {
        searchFailed = false
      }
    } else if (step && type === "step_checked") {
      step.done = p.done === true
      if (p.done === false && typeof p.error === "string") step.error = p.error
    }
  }
  return steps
}

export function AgentExecutionMap({ events, active }: { events: AgentEvent[]; active: boolean }) {
  const steps = executionSteps(events)
  if (!steps.length) return null
  return (
    <details className="mt-2 border-t pt-2" open={active || undefined}>
      <summary className="cursor-pointer text-xs font-medium text-muted-foreground">
        Схема выполнения
      </summary>
      <ol aria-label="Шаги выполнения" className="ml-2 mt-2 grid gap-2 border-l pl-3">
        {steps.map((step, index) => {
          const current = active && index === steps.length - 1 && step.done == null
          const status = current
            ? "Текущий шаг"
            : step.done === true
              ? "Завершён"
              : step.done === false
                ? "Шаг не завершён"
                : "Без отметки о завершении"
          return (
            <li
              key={step.id}
              className="relative text-xs"
              aria-current={current ? "step" : undefined}
            >
              <span
                aria-hidden="true"
                className={cn(
                  "absolute top-1 -left-[17px] size-2 rounded-full border bg-card",
                  current && "border-primary bg-primary",
                  step.done === true && "border-status-strong-dot bg-status-strong-dot",
                  step.done === false && "border-status-bad-dot bg-status-bad-dot",
                )}
              />
              {step.changedPlan && (
                <p className="mb-1 text-muted-foreground">
                  ↳ После изменения плана · {step.changedPlan}
                </p>
              )}
              <p className="font-medium">
                {step.title} <span className="font-normal text-muted-foreground">· {status}</span>
              </p>
              {step.error && !step.calls.some((call) => call.error === step.error) && (
                <p className="text-status-bad-fg">{step.error}</p>
              )}
              {!!step.calls.length && (
                <ul className="mt-1 grid gap-0.5">
                  {step.calls.map((call) => (
                    <li
                      key={call.id}
                      className={call.error ? "text-status-bad-fg" : "text-muted-foreground"}
                    >
                      {call.fallback && (
                        <span className="font-medium text-foreground">↳ Запасной шаг · </span>
                      )}
                      {call.label}
                      {call.error ? ` · Сбой · ${call.error}` : ""}
                    </li>
                  ))}
                </ul>
              )}
            </li>
          )
        })}
      </ol>
    </details>
  )
}
