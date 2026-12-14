// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import type { AgentEvent, AgentRun } from "@/api/agent"
import { AgentRunCard } from "./AgentRunCard"
import type { RunView } from "./use-agent-runs"
import type { VacancyRef } from "./run-summary"

afterEach(cleanup)

function ev(id: number, type: string, payload: Record<string, unknown>): AgentEvent {
  return { id, type, payload, node: null, duration_ms: null, created_at: null }
}

function makeView(over: Partial<RunView>): RunView {
  const run: AgentRun = {
    id: 1,
    goal: "Проверь условия вакансии no-such-job",
    status: "done",
    session_id: 3,
    stop_reason: "answered",
    answer: null,
    error: null,
    created_at: "2026-11-16T10:00:00Z",
    updated_at: "2026-11-16T10:00:42Z",
  }
  return {
    run,
    createdAtMs: Date.parse(run.created_at!),
    status: "done",
    answer: null,
    error: null,
    card: null,
    plan: null,
    note: null,
    planChanges: [],
    pendingRebuildReason: null,
    events: [],
    live: false,
    ...over,
  }
}

const vacancies = new Map([
  ["demo-101", { title: "Senior LLM Engineer", company: "Northwind Labs", score: 74 }],
  ["demo-102", { title: "Python Developer", company: "Kestrel Analytics", score: 61 }],
])

describe("AgentRunCard", () => {
  it("показывает текущий шаг и позволяет остановить запуск", () => {
    const onStop = vi.fn()
    const view = makeView({
      status: "running",
      live: true,
      plan: [
        { id: "s1", title: "Найти вакансии", status: "done" },
        { id: "s2", title: "Проверить условия", status: "pending" },
        { id: "s3", title: "Оценить", status: "pending" },
      ],
      events: [
        ev(1, "step_started", { index: 1, step_id: "s1", title: "Найти вакансии" }),
        ev(2, "step_started", { index: 2, step_id: "s2", title: "Проверить условия" }),
        ev(3, "tool_called", {
          step_id: "s2",
          tool: "read_work_terms",
          ok: true,
          summary: 'read_work_terms: {"vacancy_id": "demo-102"}',
        }),
      ],
    })
    render(<AgentRunCard view={view} vacancies={vacancies} onShowWork={vi.fn()} onStop={onStop} />)
    expect(screen.getByText("Шаг 2 из 3")).toBeTruthy()
    expect(screen.getByText(/читает условия Kestrel Analytics/)).toBeTruthy()
    expect(screen.getByRole("progressbar")).toBeTruthy()
    expect(screen.queryByText("Найти вакансии")).toBeNull()
    fireEvent.click(screen.getByRole("button", { name: "Стоп" }))
    expect(onStop).toHaveBeenCalledWith(1)
  })

  it("показывает результат сохранённого запуска и открывает его ход работы", () => {
    const onShowWork = vi.fn()
    const onRetry = vi.fn()
    const view = makeView({
      plan: [{ id: "s1", title: "Прочитать условия вакансии", status: "done" }],
      answer:
        "Шаг s1 выполнен. Вакансии нет, нашёл замену `demo-101`.\n\nЧто удалось:\n- Прочитал условия",
      events: [
        ev(1, "step_started", { index: 1, step_id: "s1", title: "Прочитать условия вакансии" }),
        ev(2, "tool_called", {
          tool: "read_work_terms",
          ok: false,
          summary: "read_work_terms: ошибка",
          error: "вакансия no-such-job не найдена",
        }),
        ev(3, "tool_called", { tool: "search_vacancies", ok: true, summary: "найдено 3" }),
        ev(4, "judge_verdict", { level: "final", verdict: "pass" }),
      ],
    })
    render(<AgentRunCard view={view} onShowWork={onShowWork} onRetry={onRetry} />)
    expect(screen.getByText(/Вакансии нет, нашёл замену/)).toBeTruthy()
    expect(screen.queryByText(/Шаг s1 выполнен/)).toBeNull()
    expect(screen.queryByText(/Что удалось/)).toBeNull()
    expect(screen.queryByText(/вакансия no-such-job не найдена/)).toBeNull()
    fireEvent.click(screen.getByRole("button", { name: "Ход работы" }))
    expect(onShowWork).toHaveBeenCalledWith(1)
    fireEvent.click(screen.getByRole("button", { name: "Повторить" }))
    expect(onRetry).toHaveBeenCalledWith("Проверь условия вакансии no-such-job")
  })

  it.each([
    "Поиск по базе недоступен, поэтому условия прочитал по номеру dz2-101.",
    "Поиск по базе временно недоступен, поэтому условия взял по номеру dz2-101 — вакансия найдена:",
  ])("показывает найденные условия перед заметкой о сбое поиска: %s", (intro) => {
    const view = makeView({
      answer: `${intro}\n\nУсловия: B2B, «Удалённая работа из любой страны».`,
    })
    render(<AgentRunCard view={view} />)
    const paragraphs = screen.getByRole("article", { name: "Ответ агента" }).querySelectorAll("p")
    expect(paragraphs[0]?.textContent).toContain("Условия: B2B")
    expect(paragraphs[1]?.textContent).toContain("Поиск по базе")
    expect(paragraphs[1]?.textContent).toContain("dz2-101")
  })

  it("карточка подтверждения: название вакансии, решение уходит один раз", () => {
    const onApprove = vi.fn()
    const onOpen = vi.fn()
    const view = makeView({
      status: "waiting_approval",
      live: true,
      plan: [{ id: "s1", title: "Поставить отклик", status: "pending" }],
      card: {
        action: "queue_application",
        action_id: "a_91",
        expires_at: "2099-01-01T12:00:00+00:00",
        params: { vacancy_id: "demo-101", cover_note: "Здравствуйте! Мне интересна вакансия…" },
      },
    })
    render(
      <AgentRunCard
        view={view}
        vacancies={vacancies}
        onApprove={onApprove}
        onOpenVacancy={onOpen}
      />,
    )
    expect(screen.getByText("Поставить отклик в очередь автооткликов")).toBeTruthy()
    expect(screen.getByText(/Подтвердить до/)).toBeTruthy()
    expect(screen.getByText("Сообщение работодателю")).toBeTruthy()
    fireEvent.click(screen.getByRole("button", { name: "Senior LLM Engineer · Northwind Labs" }))
    expect(onOpen).toHaveBeenCalledWith("demo-101")
    fireEvent.click(screen.getByRole("button", { name: "Да, выполнить" }))
    fireEvent.click(screen.getByRole("button", { name: "Да, выполнить" }))
    expect(onApprove).toHaveBeenCalledTimes(1)
    expect(onApprove).toHaveBeenCalledWith(1, true, "a_91", undefined)
  })

  it("упавший запуск: текст ошибки и «Повторить»", () => {
    const onRetry = vi.fn()
    const view = makeView({
      status: "failed",
      error: "сбой модели",
      run: { ...makeView({}).run, stop_reason: "model_error" },
    })
    render(<AgentRunCard view={view} onRetry={onRetry} />)
    expect(screen.getAllByText(/сбой модели/).length).toBeGreaterThan(0)
    fireEvent.click(screen.getByRole("button", { name: /Повторить/ }))
    expect(onRetry).toHaveBeenCalledTimes(1)
  })
})

describe("AgentRunCard — U-1: правка письма, автоподтверждение, цитаты", () => {
  const card = {
    action: "queue_application",
    action_id: "a_91",
    params: {
      vacancy_id: "demo-101",
      cover_note: "Здравствуйте! Пять лет пишу backend на Python и агентов.",
    },
  }

  it("«Изменить текст»: правка в пределах 40–600 знаков уходит вместе с «да»", () => {
    const onApprove = vi.fn()
    const view = makeView({ status: "waiting_approval", live: true, card })
    render(<AgentRunCard view={view} vacancies={vacancies} onApprove={onApprove} />)
    fireEvent.click(screen.getByRole("button", { name: "Изменить текст" }))
    const box = screen.getByLabelText("Сообщение работодателю") as HTMLTextAreaElement
    expect(box.value).toBe(card.params.cover_note)
    fireEvent.change(box, { target: { value: "Коротко" } })
    expect(screen.getByText(/не короче 40/)).toBeTruthy()
    expect(
      (screen.getByRole("button", { name: /Да, с этим текстом/ }) as HTMLButtonElement).disabled,
    ).toBe(true)
    const edited = "Здравствуйте! Текст поправлен вручную: опыт с LLM-агентами и Postgres."
    fireEvent.change(box, { target: { value: edited } })
    fireEvent.click(screen.getByRole("button", { name: /Да, с этим текстом/ }))
    expect(onApprove).toHaveBeenCalledWith(1, true, "a_91", { cover_note: edited })
  })

  it("«Вернуть текст агента» отменяет правку; «Отклонить» уходит без правки", () => {
    const onApprove = vi.fn()
    const view = makeView({ status: "waiting_approval", live: true, card })
    render(<AgentRunCard view={view} vacancies={vacancies} onApprove={onApprove} />)
    fireEvent.click(screen.getByRole("button", { name: "Изменить текст" }))
    fireEvent.change(screen.getByLabelText("Сообщение работодателю"), {
      target: { value: "Совсем другой текст письма, длиннее сорока знаков точно." },
    })
    fireEvent.click(screen.getByRole("button", { name: "Вернуть текст агента" }))
    expect(screen.getByText(card.params.cover_note)).toBeTruthy()
    fireEvent.click(screen.getByRole("button", { name: "Отклонить" }))
    expect(onApprove).toHaveBeenCalledWith(1, false, "a_91", undefined)
  })

  it("цитата из ответа кликается и открывает вакансию, где она стоит", () => {
    const onOpen = vi.fn()
    const withText = new Map<string, VacancyRef>([
      ...vacancies,
      [
        "demo-101",
        {
          title: "Senior LLM Engineer",
          company: "Northwind Labs",
          score: 74,
          text: "Формат: Удалённо   из любой точки мира. Найм через EOR.",
        },
      ],
    ])
    const view = makeView({
      answer: "Подходит: «удалённо из любой точки мира». Не нашлось: «офис в Берлине обязателен».",
    })
    render(<AgentRunCard view={view} vacancies={withText} onOpenVacancy={onOpen} />)
    fireEvent.click(screen.getByRole("button", { name: "«удалённо из любой точки мира»" }))
    expect(onOpen).toHaveBeenCalledWith("demo-101", "удалённо из любой точки мира")
    // Цитаты, которой нет ни в одном тексте, — просто текст.
    expect(screen.queryByRole("button", { name: /офис в Берлине/ })).toBeNull()
    expect(screen.getByText(/офис в Берлине обязателен/)).toBeTruthy()
  })
})

describe("AgentRunCard — A-9: «Стоп»", () => {
  it("у живого запуска «Стоп» уходит один раз; у завершённого кнопки нет", () => {
    const onStop = vi.fn(() => new Promise<void>(() => {}))
    const live = makeView({ status: "running", live: true })
    const { unmount } = render(<AgentRunCard view={live} onStop={onStop} />)
    const stop = screen.getByRole("button", { name: "Стоп" })
    fireEvent.click(stop)
    fireEvent.click(stop)
    expect(onStop).toHaveBeenCalledTimes(1)
    expect(onStop).toHaveBeenCalledWith(1)
    unmount()
    render(<AgentRunCard view={makeView({})} onStop={onStop} />)
    expect(screen.queryByRole("button", { name: "Стоп" })).toBeNull()
  })

  it("остановленный запуск: частичный итог и «Повторить»", () => {
    const onRetry = vi.fn()
    const view = makeView({
      status: "cancelled",
      answer: "Не удалось закончить цель: запуск остановлен человеком кнопкой «Стоп».",
      run: { ...makeView({}).run, status: "cancelled", stop_reason: "cancelled" },
      events: [ev(1, "cancelled", { stop_reason: "cancelled" })],
    })
    render(<AgentRunCard view={view} onRetry={onRetry} />)
    expect(screen.getByText(/запуск остановлен человеком/)).toBeTruthy()
    fireEvent.click(screen.getByRole("button", { name: /Повторить/ }))
    expect(onRetry).toHaveBeenCalledTimes(1)
  })
})
