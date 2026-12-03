// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { MemoryRouter } from "react-router-dom"
import { QaPage } from "./QaPage"
import { COMPARE_SET, EXAMPLE_QUESTIONS } from "./qa-model"
import { askQa, compareQa, fetchQaAssistants, type QaAnswer, type QaAnswerResponse } from "@/api/qa"

vi.mock("@/api/qa", () => ({
  fetchQaAssistants: vi.fn(),
  askQa: vi.fn(),
  compareQa: vi.fn(),
}))

const QUESTION = "На какой срок иностранцу в Казахстане выдают разрешение на работу?"

const ASSISTANTS = [
  { id: "b0", name: "LLM без базы", description: "Вопрос → ответ, без документов" },
  { id: "a1", name: "BM25", description: "Поиск по словам → ответ" },
  {
    id: "a3",
    name: "Гибрид + реранк",
    description: "BM25 и эмбеддинги, слияние, реранкер → ответ",
  },
  {
    id: "a4",
    name: "Самопроверка",
    description: "Гибрид + реранк, оценщик релевантности, проверка цитат",
  },
]

function makeAnswer(assistant: string, text: string, overrides: Partial<QaAnswer> = {}): QaAnswer {
  return {
    assistant,
    question: QUESTION,
    text,
    citations: [],
    retrieved: [],
    trace: [{ step: "answer", detail: "Ответ по документам с цитатами" }],
    refused: false,
    latency_ms: 8462,
    ...overrides,
  }
}

const SINGLE: QaAnswerResponse = {
  answers: [
    makeAnswer(
      "a3",
      "Разрешение выдаётся на срок «от одного до двенадцати месяцев» [О миграции населения, стр. 36].",
      {
        citations: [
          {
            doc: "О миграции населения",
            page_start: 36,
            page_end: 36,
            title: "Статья 43-2",
            quote: "от одного до двенадцати месяцев",
            found: true,
          },
        ],
      },
    ),
  ],
  usage: { tokens_in: 2963, tokens_out: 140, model_calls: 1 },
}

const COMPARE: QaAnswerResponse = {
  answers: [
    makeAnswer("b0", "Я не знаю точных сроков.", { refused: true }),
    makeAnswer("a1", "Я не знаю: в документах нет прямого ответа.", { refused: true }),
    makeAnswer("a3", "Ответ гибрида."),
    makeAnswer("a4", "Ответ самопроверки."),
  ],
  usage: { tokens_in: 7216, tokens_out: 792, model_calls: 4 },
}

function renderPage() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <div className="flex h-dvh flex-col overflow-hidden">
          <QaPage />
        </div>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

function questionInput(): HTMLTextAreaElement {
  return screen.getByLabelText("Вопрос") as HTMLTextAreaElement
}

describe("QaPage", () => {
  beforeEach(() => {
    Element.prototype.scrollIntoView = vi.fn()
    vi.mocked(fetchQaAssistants).mockResolvedValue(ASSISTANTS)
  })

  afterEach(() => {
    cleanup()
    vi.clearAllMocks()
  })

  it("контент страницы крутится в собственном скролл-контейнере внутри оболочки без скролла", async () => {
    renderPage()
    const title = await screen.findByRole("heading", { level: 1, name: "База знаний по странам" })
    const scroller = document.getElementById("screen-start-qa")
    expect(scroller).not.toBeNull()
    expect(scroller?.contains(title)).toBe(true)
    expect(scroller?.className).toMatch(/overflow-y-auto/)
    expect(scroller?.parentElement?.className).toMatch(/min-h-0/)
    expect(scroller?.parentElement?.className).toMatch(/flex-1/)
  })

  it("клик по примеру подставляет вопрос в поле", async () => {
    renderPage()
    fireEvent.click(await screen.findByRole("button", { name: EXAMPLE_QUESTIONS[0] }))
    expect(questionInput().value).toBe(EXAMPLE_QUESTIONS[0])
  })

  it("Enter отправляет вопрос выбранной версии, ответ появляется с цитатой и подкатывает под поле", async () => {
    vi.mocked(askQa).mockResolvedValue(SINGLE)
    renderPage()
    await screen.findByText("Гибрид + реранк")
    fireEvent.change(questionInput(), { target: { value: `  ${QUESTION}  ` } })
    const notPrevented = fireEvent.keyDown(questionInput(), { key: "Enter" })
    expect(notPrevented).toBe(false)
    await waitFor(() => expect(askQa).toHaveBeenCalledWith(QUESTION, "a3"))
    expect(await screen.findByRole("heading", { level: 2, name: QUESTION })).toBeTruthy()
    expect(screen.getByText(/Разрешение выдаётся на срок/)).toBeTruthy()
    expect(screen.getByText("О миграции населения, стр. 36 · Статья 43-2")).toBeTruthy()
    expect(screen.getByText("«от одного до двенадцати месяцев»")).toBeTruthy()
    expect(screen.getByText("ответ с цитатами: 1")).toBeTruthy()
    expect(
      screen.getByText(
        (_, element) =>
          element?.tagName === "SPAN" &&
          element.textContent?.replace(/\s+/g, " ") === "1 вызов модели · 3 103 токена",
      ),
    ).toBeTruthy()
    const results = screen.getByRole("region", { name: "Ответ" })
    expect(Element.prototype.scrollIntoView).toHaveBeenCalledWith({
      behavior: "smooth",
      block: "start",
    })
    expect(results.style.scrollMarginTop).toBe("12px")
  })

  it("Shift+Enter не отправляет вопрос", async () => {
    renderPage()
    await screen.findByText("Гибрид + реранк")
    fireEvent.change(questionInput(), { target: { value: QUESTION } })
    const notPrevented = fireEvent.keyDown(questionInput(), { key: "Enter", shiftKey: true })
    expect(notPrevented).toBe(true)
    expect(askQa).not.toHaveBeenCalled()
  })

  it("пока идёт ответ — показывает статус и держит кнопки выключенными", async () => {
    let resolve!: (value: QaAnswerResponse) => void
    vi.mocked(askQa).mockReturnValue(
      new Promise<QaAnswerResponse>((done) => {
        resolve = done
      }),
    )
    renderPage()
    await screen.findByText("Гибрид + реранк")
    fireEvent.change(questionInput(), { target: { value: QUESTION } })
    fireEvent.click(screen.getByRole("button", { name: "Спросить" }))
    expect((await screen.findByRole("status")).textContent).toContain("Ищу в законах и думаю")
    expect((screen.getByRole("button", { name: "Спросить" }) as HTMLButtonElement).disabled).toBe(
      true,
    )
    expect(screen.queryByRole("region", { name: "Ответ" })?.childElementCount).toBeGreaterThan(0)
    resolve(SINGLE)
    expect(await screen.findByRole("heading", { level: 2, name: QUESTION })).toBeTruthy()
    expect(screen.queryByRole("status")).toBeNull()
    expect((screen.getByRole("button", { name: "Спросить" }) as HTMLButtonElement).disabled).toBe(
      false,
    )
  })

  it("«Сравнить версии» шлёт вопрос всем версиям набора и рисует карточку на каждую", async () => {
    vi.mocked(compareQa).mockResolvedValue(COMPARE)
    renderPage()
    await screen.findByText("Гибрид + реранк")
    fireEvent.change(questionInput(), { target: { value: QUESTION } })
    fireEvent.click(screen.getByRole("button", { name: "Сравнить версии" }))
    await waitFor(() => expect(compareQa).toHaveBeenCalledWith(QUESTION, [...COMPARE_SET]))
    for (const name of ["LLM без базы", "BM25", "Гибрид + реранк", "Самопроверка"]) {
      expect(await screen.findByRole("heading", { level: 3, name })).toBeTruthy()
    }
    expect(screen.getAllByRole("article")).toHaveLength(4)
    expect(screen.getAllByText("не знает: в базе нет ответа")).toHaveLength(2)
    expect(screen.getByText(/Сравнение версий: LLM без базы, BM25/)).toBeTruthy()
  })

  it("после ошибки предлагает повторить тот же запрос", async () => {
    vi.mocked(askQa)
      .mockRejectedValueOnce(new Error("Поиск по базе знаний временно недоступен"))
      .mockResolvedValueOnce(SINGLE)
    renderPage()
    await screen.findByText("Гибрид + реранк")
    fireEvent.change(questionInput(), { target: { value: QUESTION } })
    fireEvent.click(screen.getByRole("button", { name: "Спросить" }))
    expect(await screen.findByText("Поиск по базе знаний временно недоступен")).toBeTruthy()
    const scrollsBeforeTyping = vi.mocked(Element.prototype.scrollIntoView).mock.calls.length
    fireEvent.change(questionInput(), { target: { value: `${QUESTION} И ещё?` } })
    expect(vi.mocked(Element.prototype.scrollIntoView).mock.calls.length).toBe(scrollsBeforeTyping)
    fireEvent.click(screen.getByRole("button", { name: "Повторить" }))
    await waitFor(() => expect(askQa).toHaveBeenCalledTimes(2))
    expect(await screen.findByRole("heading", { level: 2, name: QUESTION })).toBeTruthy()
    expect(screen.queryByText("Поиск по базе знаний временно недоступен")).toBeNull()
  })
})
