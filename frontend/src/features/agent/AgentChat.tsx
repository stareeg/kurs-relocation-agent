import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import { ArrowDown, ArrowUpRight, Copy, Menu, Send } from "lucide-react"
import { Link } from "react-router-dom"
import { toast } from "sonner"
import { ApiError } from "@/api/client"
import { cn } from "@/lib/utils"
import { linkify } from "@/components/chat/linkify"
import { Button } from "@/components/ui/button"
import { Textarea } from "@/components/ui/textarea"
import { Sheet, SheetContent, SheetTitle } from "@/components/ui/sheet"
import { ConfirmDialog } from "@/components/ui/confirm-dialog"
import { SegmentedControl } from "@/components/ui/segmented-control"
import { MarkdownView } from "@/components/markdown-view"
import { useMediaQuery } from "@/lib/use-media-query"
import { appendAgentChatMessage, createAgentChat, type AgentConfirmMode } from "@/api/agent"
import type { Job } from "@/api/jobs"
import { JobDetailDrawer } from "@/features/jobs/JobDetailDrawer"
import { useJobs } from "@/features/jobs/use-jobs"
import { useResumeData } from "@/features/resume/use-resume"
import { useAgentSessionsContext } from "./agent-sessions-context"
import { AgentRunCard } from "./AgentRunCard"
import { AgentMemory } from "./AgentMemory"
import { AgentSessionList } from "./AgentSessionList"
import { AgentWorkPanel } from "./AgentWorkPanel"
import type { VacancyRef } from "./run-summary"
import { useAgentConversation, type AgentChatMessage } from "./use-agent-conversation"
import { useAgentRuns, type RunView } from "./use-agent-runs"
import { useAgentSettings } from "./use-agent-settings"

const MIGRATED_KEY = "copilot.agent-chat.migrated-v2"
/** С этой ширины панель стоит колонкой справа, уже — открывается шторкой. */
const WIDE_QUERY = "(min-width: 1024px)"

// Режим подтверждения действий (OQ-8) у поля ввода — как переключатель автономности в COWORK.
const CONFIRM_OPTIONS = [
  { value: "ask", label: "Спрашивать", title: "Отклик уходит в очередь только после вашего «да»" },
  {
    value: "auto",
    label: "Автоматически",
    title: "Агент ставит отклик в очередь без вопроса; действует на новые запуски",
  },
] as const satisfies readonly { value: AgentConfirmMode; label: string; title: string }[]

const EXAMPLE_GOALS = [
  [
    "Найти удалёнку для Python-разработчика",
    "Найди в моей базе удалённые вакансии Python-разработчика с оплатой в валюте. Покажи лучшую, вилку и ссылку.",
  ],
  [
    "Проверить B2B и страну работы",
    "Проверь, позволяет ли самая высокооплачиваемая удалённая вакансия в моей базе работать по B2B и из каких стран. Приведи цитату и ссылку.",
  ],
  [
    "Посчитать, сколько останется из 3 000 GEL",
    "Сколько я получу на руки из 3 000 GEL в месяц по трудовому договору в Грузии? Я иностранец без грузинского ПМЖ, льгот нет. Покажи удержания и официальные источники.",
  ],
]

function fmtTime(ms: number): string {
  const d = new Date(ms)
  const p = (n: number) => String(n).padStart(2, "0")
  const today = new Date()
  const sameDay =
    d.getFullYear() === today.getFullYear() &&
    d.getMonth() === today.getMonth() &&
    d.getDate() === today.getDate()
  const hm = `${p(d.getHours())}:${p(d.getMinutes())}`
  return sameDay ? hm : `${p(d.getDate())}.${p(d.getMonth() + 1)} ${hm}`
}

function copyText(text: string) {
  navigator.clipboard.writeText(text).then(
    () => toast.success("Скопировано"),
    () => toast.error("Не удалось скопировать"),
  )
}

function UserMessage({ body, time }: { body: string; time?: string }) {
  return (
    <div className="flex flex-col items-end">
      <div className="max-w-[75%] rounded-2xl rounded-br-md bg-slate-100 px-4 py-2.5">
        <p className="whitespace-pre-wrap break-words text-base leading-relaxed text-foreground">
          {linkify(body)}
        </p>
      </div>
      {time ? (
        <span className="mt-1 text-xs text-muted-foreground tabular-nums">{time}</span>
      ) : null}
    </div>
  )
}

/** Реплика модели из старого режима «Чат» в истории диалога. */
function AssistantMessage({ body, time, error }: { body: string; time?: string; error?: boolean }) {
  return (
    <div className="group">
      <div className={cn(error && "rounded-lg bg-status-bad-soft px-3 py-2 text-status-bad-fg")}>
        <MarkdownView markdown={body} chat />
      </div>
      <div className="mt-1.5 flex items-center gap-2 text-xs text-muted-foreground">
        {time ? <span className="tabular-nums">{time}</span> : null}
        <button
          type="button"
          className="flex items-center gap-1 opacity-0 transition-opacity hover:text-foreground focus-visible:opacity-100 group-hover:opacity-100"
          onClick={() => copyText(body)}
        >
          <Copy className="size-3.5" strokeWidth={2} />
          Копировать
        </button>
      </div>
    </div>
  )
}

type ThreadItem =
  | { kind: "message"; at: number; message: AgentChatMessage }
  | { kind: "run"; at: number; view: RunView }

export function AgentChat() {
  const sessions = useAgentSessionsContext()
  const refreshSessions = sessions.refresh
  const onUserPersisted = useCallback(() => void refreshSessions(), [refreshSessions])
  const conv = useAgentConversation(sessions.activeId, onUserPersisted)
  const runs = useAgentRuns(sessions.activeId)
  const jobsQuery = useJobs()
  const jobs = jobsQuery.data
  const [openJob, setOpenJob] = useState<Job | null>(null)
  const [openQuote, setOpenQuote] = useState<string | null>(null)
  const confirm = useAgentSettings()
  const [askAuto, setAskAuto] = useState(false)
  const resumeQuery = useResumeData()
  // Пустые состояния с действием (U-0): агенту не с чем работать без резюме и вакансий.
  const resume = resumeQuery.data
  const resumeEmpty =
    resume != null &&
    !(resume.experience?.length ?? 0) &&
    !(resume.key_skills?.length ?? 0) &&
    !resume.about?.trim()
  const jobsEmpty = jobsQuery.isSuccess && (jobs ?? []).filter(Boolean).length === 0
  const [sessionsOpen, setSessionsOpen] = useState(false)

  // ------------------------------------------------------------- панель «Ход работы»
  const wide = useMediaQuery(WIDE_QUERY, true)
  const [panelOpen, setPanelOpen] = useState(false)
  const [sheetOpen, setSheetOpen] = useState(false)
  // Запуск в панели: выбранный кликом по карточке, иначе последний в диалоге.
  const [selectedRunId, setSelectedRunId] = useState<number | null>(null)
  const [prevSessionId, setPrevSessionId] = useState(sessions.activeId)
  if (prevSessionId !== sessions.activeId) {
    // Другой диалог — панель снова показывает его последний запуск (сброс во время рендера).
    setPrevSessionId(sessions.activeId)
    setSelectedRunId(null)
    setPanelOpen(false)
    setSheetOpen(false)
  }
  const runList = runs.runs
  const selectedIdx =
    selectedRunId != null ? runList.findIndex((r) => r.run.id === selectedRunId) : -1
  const panelIdx = selectedIdx >= 0 ? selectedIdx : runList.length - 1
  const panelRun = panelIdx >= 0 ? runList[panelIdx] : null
  const panelShown = wide ? panelOpen && panelRun != null : sheetOpen

  function showWork(runId: number) {
    const next = !panelShown || panelRun?.run.id !== runId
    setSelectedRunId(runId)
    if (wide) setPanelOpen(next)
    else setSheetOpen(next)
  }

  // Вакансии аккаунта по id: название вместо id в карточке подтверждения, список и балл
  // в панели; клик открывает дровер вакансии прямо поверх экрана агента.
  const vacancies = useMemo(() => {
    const map = new Map<string, VacancyRef>()
    for (const job of jobs ?? []) {
      if (job?.vacancy_id && job.title) {
        map.set(job.vacancy_id, {
          title: job.title,
          company: job.company ?? null,
          score: job.overall_score ?? null,
          text: job.vacancy_text ?? null,
        })
      }
    }
    return map
  }, [jobs])

  function openVacancy(vacancyId: string, quote?: string) {
    const job = (jobs ?? []).find((j) => j?.vacancy_id === vacancyId)
    if (!job) {
      toast.error("Вакансии нет в базе аккаунта")
      return
    }
    setSheetOpen(false)
    setOpenQuote(quote ?? null)
    setOpenJob(job)
  }

  const [text, setText] = useState("")
  const composerRef = useRef<HTMLDivElement>(null)

  // Разовый перенос старого localStorage-диалога в серверную сессию (A-3): один раз,
  // только если серверных сессий ещё нет и локальная история непуста.
  useEffect(() => {
    if (sessions.loading || sessions.sessions.length > 0) return
    let migrated: boolean
    try {
      migrated = localStorage.getItem(MIGRATED_KEY) === "1"
    } catch {
      migrated = false
    }
    if (migrated) return
    let legacy: AgentChatMessage[]
    try {
      const raw = localStorage.getItem("copilot.agent-chat.messages")
      legacy = raw ? (JSON.parse(raw) as AgentChatMessage[]).slice(-40) : []
    } catch {
      legacy = []
    }
    try {
      localStorage.setItem(MIGRATED_KEY, "1")
    } catch {
      /* ignore */
    }
    if (legacy.length === 0) return
    void (async () => {
      try {
        const session = await createAgentChat("Диалог из этого браузера")
        for (const m of legacy) {
          if (!m.content.trim()) continue
          await appendAgentChatMessage(session.id, m.role, m.content.trim())
        }
        sessions.setActiveId((active) => active ?? session.id)
        await sessions.refresh()
        toast.success("Старая история чата перенесена на сервер")
      } catch {
        /* нет PG — история останется локальной копией */
      }
    })()
  }, [sessions])

  const hasMessages = conv.messages.length > 0 || runList.length > 0

  const thread = useMemo<ThreadItem[]>(() => {
    const items: ThreadItem[] = [
      ...conv.messages.map((m) => ({ kind: "message", at: m.createdAt, message: m }) as ThreadItem),
      ...runList.map((r) => ({ kind: "run", at: r.createdAtMs, view: r }) as ThreadItem),
    ]
    return items.sort((a, b) => a.at - b.at)
  }, [conv.messages, runList])

  // Цель запуска уже видна репликой пользователя — в карточке запуска её не дублируем.
  const userTexts = useMemo(
    () => new Set(conv.messages.filter((m) => m.role === "user").map((m) => m.content.trim())),
    [conv.messages],
  )

  // ---------------------------------------------------------------- автоскролл
  const scrollRef = useRef<HTMLDivElement | null>(null)
  const contentRef = useRef<HTMLDivElement | null>(null)
  const pinned = useRef(true)
  const [showDown, setShowDown] = useState(false)

  const scrollToBottom = useCallback((smooth = false) => {
    const el = scrollRef.current
    if (!el) return
    el.scrollTo({ top: el.scrollHeight, behavior: smooth ? "smooth" : "auto" })
  }, [])

  useEffect(() => {
    const content = contentRef.current
    if (!content) return
    const ro = new ResizeObserver(() => {
      if (pinned.current) scrollToBottom()
    })
    ro.observe(content)
    return () => ro.disconnect()
  }, [scrollToBottom])

  // Смена диалога — снова прилипаем к низу.
  useEffect(() => {
    pinned.current = true
    // eslint-disable-next-line react-hooks/set-state-in-effect -- сброс UI-флага при смене внешнего источника (диалог)
    setShowDown(false)
    scrollToBottom()
  }, [sessions.activeId, scrollToBottom])

  function onScroll() {
    const el = scrollRef.current
    if (!el) return
    const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 80
    pinned.current = atBottom
    setShowDown(!atBottom)
  }

  const busy = runs.hasActive
  const canSend = !busy && text.trim().length > 0

  function send() {
    const goal = text.trim()
    if (!canSend) return
    setText("")
    pinned.current = true
    void sendAgentRun(goal)
  }

  async function stopRun(runId: number) {
    try {
      await runs.cancel(runId)
    } catch (err) {
      toast.error("Не удалось остановить запуск")
      throw err
    }
  }

  function retryRun(goal: string) {
    if (runs.hasActive) return
    pinned.current = true
    void sendAgentRun(goal)
  }

  /** Цель → фоновый запуск (бэкенд сам пишет события в БД и SSE); панель — на новый запуск. */
  async function sendAgentRun(goal: string) {
    const sid = sessions.activeId ?? (await sessions.create())?.id ?? null
    if (sid == null) {
      toast.error("Не удалось создать диалог — проверьте доступ к серверу")
      return
    }
    setSelectedRunId(null)
    await conv.persistUser(goal, sid)
    const ok = await runs.start(goal, sid)
    if (!ok) toast.error("Запуск не стартовал — проверьте доступ к серверу")
  }

  function pickExample(goal: string) {
    setText(goal)
    requestAnimationFrame(() => composerRef.current?.querySelector("textarea")?.focus())
  }

  const title = sessions.sessions.find((x) => x.id === sessions.activeId)?.title ?? "Новый диалог"

  const panel = (onClose?: () => void) => (
    <AgentWorkPanel
      key={panelRun?.run.id}
      view={panelRun}
      runIndex={panelIdx + 1}
      runCount={runList.length}
      vacancies={vacancies}
      onOpenVacancy={openVacancy}
      onClose={onClose}
    />
  )

  return (
    <div className="flex min-h-0 flex-1 bg-background">
      <div className="relative flex min-h-0 min-w-0 flex-1 flex-col">
        <div className="flex h-10 shrink-0 items-center gap-2 border-b border-border px-4">
          <Button
            size="sm"
            variant="ghost"
            className="-ml-2 gap-1.5 md:hidden"
            onClick={() => setSessionsOpen(true)}
          >
            <Menu className="size-4" strokeWidth={2} />
            Диалоги
          </Button>
          <span
            className="min-w-0 flex-1 truncate text-sm font-medium text-foreground"
            title={title}
          >
            {title}
          </span>
          <AgentMemory />
        </div>

        <div ref={scrollRef} onScroll={onScroll} className="min-h-0 flex-1 overflow-y-auto">
          <div ref={contentRef} className="mx-auto w-full max-w-4xl px-4 py-6 sm:px-6">
            {hasMessages ? (
              <div className="space-y-6">
                {thread.map((item) =>
                  item.kind === "message" ? (
                    item.message.role === "user" ? (
                      <UserMessage
                        key={item.message.id}
                        body={item.message.content}
                        time={fmtTime(item.message.createdAt)}
                      />
                    ) : (
                      <AssistantMessage
                        key={item.message.id}
                        body={item.message.content}
                        time={fmtTime(item.message.createdAt)}
                        error={item.message.error}
                      />
                    )
                  ) : (
                    <AgentRunCard
                      key={`run-${item.view.run.id}`}
                      view={item.view}
                      showGoal={!userTexts.has(item.view.run.goal.trim())}
                      selected={panelShown && panelRun?.run.id === item.view.run.id}
                      vacancies={vacancies}
                      onShowWork={showWork}
                      onOpenVacancy={openVacancy}
                      onRetry={retryRun}
                      retryDisabled={runs.hasActive}
                      onStop={stopRun}
                      onApprove={(runId, approved, actionId, edits) => {
                        pinned.current = true
                        return runs
                          .approve(runId, approved, actionId, edits)
                          .catch((err: unknown) => {
                            toast.error(
                              err instanceof ApiError && err.message
                                ? err.message
                                : "Не удалось передать решение",
                            )
                            throw err
                          })
                      }}
                    />
                  ),
                )}
              </div>
            ) : (
              <div className="mx-auto flex min-h-[44vh] max-w-2xl flex-col justify-center py-8">
                <h1 className="text-2xl font-semibold tracking-tight text-foreground sm:text-3xl">
                  Валютная удалёнка
                </h1>
                {resumeEmpty || jobsEmpty ? (
                  <div className="mt-6 rounded-lg border border-status-warn-line bg-status-warn-soft p-4">
                    <ul className="space-y-2 text-sm text-foreground">
                      {resumeEmpty ? (
                        <li className="flex flex-wrap items-center justify-between gap-2">
                          <span>Для подбора по профилю добавьте резюме.</span>
                          <Button asChild size="sm" variant="outline">
                            <Link to="/resume">Заполнить резюме</Link>
                          </Button>
                        </li>
                      ) : null}
                      {jobsEmpty ? (
                        <li className="flex flex-wrap items-center justify-between gap-2">
                          <span>Для подбора добавьте вакансии.</span>
                          <Button asChild size="sm" variant="outline">
                            <Link to="/jobs">Добавить вакансии</Link>
                          </Button>
                        </li>
                      ) : null}
                    </ul>
                  </div>
                ) : null}
                <div className="mt-5 flex flex-wrap gap-2" aria-label="Примеры запросов">
                  {EXAMPLE_GOALS.map(([label, goal]) => (
                    <button
                      key={label}
                      type="button"
                      className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-card px-3 py-2 text-left text-sm text-foreground transition-colors hover:border-emerald-500 hover:bg-emerald-50 focus-visible:outline-2 focus-visible:outline-emerald-700"
                      onClick={() => pickExample(goal)}
                    >
                      {label}
                      <ArrowUpRight className="size-3.5 text-muted-foreground" aria-hidden="true" />
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>

        {showDown ? (
          <Button
            size="sm"
            variant="outline"
            className="absolute bottom-32 left-1/2 -translate-x-1/2 gap-1.5 rounded-full bg-card shadow-md"
            onClick={() => {
              pinned.current = true
              setShowDown(false)
              scrollToBottom(true)
            }}
          >
            <ArrowDown className="size-4" strokeWidth={2} />
            Вниз
          </Button>
        ) : null}

        <div className="shrink-0 bg-background">
          <div className="mx-auto w-full max-w-4xl px-4 pb-5 pt-2 sm:px-6">
            <div
              ref={composerRef}
              className="space-y-2 rounded-2xl border border-border bg-card p-3 shadow-sm transition-colors focus-within:border-slate-300"
            >
              <Textarea
                value={text}
                onChange={(e) => setText(e.target.value)}
                aria-label="Запрос агенту"
                placeholder="Например, сравни зарплаты в двух вакансиях"
                className="max-h-48 min-h-12 resize-none border-0 bg-transparent p-1 text-base shadow-none focus-visible:ring-0 md:text-base"
                autoFocus
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                    e.preventDefault()
                    send()
                  }
                }}
              />
              <div className="flex items-center gap-3">
                <div className="flex min-w-0 items-center gap-2">
                  {confirm.approvalRequired ? (
                    <span className="text-xs text-muted-foreground">
                      Отклик после подтверждения
                    </span>
                  ) : (
                    <SegmentedControl
                      size="sm"
                      ariaLabel="Подтверждение отклика"
                      options={CONFIRM_OPTIONS}
                      value={confirm.mode}
                      onChange={(next) => {
                        if (next === confirm.mode) return
                        if (next === "auto") setAskAuto(true)
                        else confirm.setMode("ask")
                      }}
                    />
                  )}
                </div>
                <div className="flex-1" />
                <Button
                  size="icon"
                  type="button"
                  className="size-8"
                  aria-label="Отправить"
                  disabled={!canSend}
                  onClick={send}
                >
                  <Send className="size-4" strokeWidth={2} />
                </Button>
              </div>
            </div>
          </div>
        </div>
      </div>

      {wide && panelShown ? (
        <aside
          aria-label="Ход работы"
          className="flex w-88 shrink-0 flex-col border-l border-border bg-card"
        >
          {panel(() => setPanelOpen(false))}
        </aside>
      ) : null}

      {!wide ? (
        <Sheet open={sheetOpen} onOpenChange={setSheetOpen}>
          <SheetContent className="max-w-[24rem]" aria-describedby={undefined}>
            <SheetTitle className="sr-only">Ход работы</SheetTitle>
            {panel()}
          </SheetContent>
        </Sheet>
      ) : null}

      {sessionsOpen ? (
        <div className="fixed inset-0 z-40 flex md:hidden">
          <div className="flex h-full w-64 flex-col bg-card p-2 shadow-xl">
            <div className="px-2 pb-2 pt-1 text-xs font-medium uppercase tracking-wider text-muted-foreground">
              Диалоги
            </div>
            <AgentSessionList
              className="min-h-0 flex-1 overflow-y-auto"
              sessions={sessions}
              activeId={sessions.activeId}
              newActive={sessions.activeId == null}
              onSelect={(id) => {
                sessions.setActiveId(id)
                setSessionsOpen(false)
              }}
              onCreate={() => {
                sessions.setActiveId(null)
                setSessionsOpen(false)
              }}
              onDelete={(id) => void sessions.remove(id)}
            />
          </div>
          <button
            type="button"
            aria-label="Закрыть список диалогов"
            className="flex-1 bg-black/30"
            onClick={() => setSessionsOpen(false)}
          />
        </div>
      ) : null}

      <JobDetailDrawer
        job={openJob}
        quote={openQuote}
        onOpenChange={(open) => {
          if (!open) setOpenJob(null)
        }}
      />

      <ConfirmDialog
        open={askAuto}
        onOpenChange={setAskAuto}
        title="Подтверждать отклики автоматически?"
        description="Агент будет ставить отклики в очередь автооткликов без вашего «да». Режим действует на новые запуски; вернуть «Спрашивать» можно в любой момент."
        confirmLabel="Включить"
        onConfirm={() => confirm.setMode("auto")}
      />
    </div>
  )
}
