// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react"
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

const QUESTION = "Срок разрешения на работу в Казахстане?"

const ASSISTANTS = [
  { id: "b0", name: "LLM без базы", description: "" },
  { id: "a1", name: "BM25", description: "" },
  { id: "a3", name: "Гибрид + реранк", description: "" },
  { id: "a4", name: "Самопроверка", description: "" },
]

function makeAnswer(assistant: string, text: string, overrides: Partial<QaAnswer> = {}): QaAnswer {
  return {
    assistant,
    question: QUESTION,
    text,
    citations: [],
    retrieved: [],
    trace: [{ step: "answer", detail: "Ответ" }],
    refused: false,
    latency_ms: 8462,
    ...overrides,
  }
}

const SINGLE: QaAnswerResponse = {
  answers: [
    makeAnswer(
      "a3",
      "Разрешение выдаётся на срок «от одного до двенадцати месяцев».",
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
        retrieved: [
          {
            id: "kz_0041",
            doc: "О миграции населения",
            country: "kz",
            topic: "migration",
            lang: "ru",
            page_start: 36,
            page_end: 36,
            title: "Статья 43-2",
            text: "Разрешение трудовому иммигранту выдаётся на срок от одного до двенадцати месяцев.",
            score: 0.772,
            source: "rerank",
          },
          {
            id: "kz_0052",
            doc: "О миграции населения",
            country: "kz",
            topic: "migration",
            lang: "ru",
            page_start: 38,
            page_end: 38,
            title: "Статья 45",
            text: "Разрешение может быть продлено…",
            score: 0.31,
            source: "rerank",
          },
        ],
        trace: [
          { step: "search", detail: "hybrid" },
          { step: "answer", detail: "ok" },
        ],
      },
    ),
  ],
  usage: { tokens_in: 2963, tokens_out: 140, model_calls: 1 },
}

const COMPARE: QaAnswerResponse = {
  answers: [
    makeAnswer("b0", "Я не знаю.", { refused: true }),
    makeAnswer("a1", "Я не знаю.", { refused: true }),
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

  it("контент в собственном скролле", async () => {
    renderPage()
    const title = await screen.findByRole("heading", { level: 1, name: "База знаний" })
    const scroller = document.getElementById("screen-start-qa")
    expect(scroller?.contains(title)).toBe(true)
    expect(scroller?.className).toMatch(/overflow-y-auto/)
  })

  it("пример подставляет вопрос", async () => {
    renderPage()
    fireEvent.click(await screen.findByRole("button", { name: EXAMPLE_QUESTIONS[0] }))
    expect(questionInput().value).toBe(EXAMPLE_QUESTIONS[0])
  })

  it("Enter — ответ с зелёной цитатой и воронкой поиска", async () => {
    vi.mocked(askQa).mockResolvedValue(SINGLE)
    renderPage()
    await screen.findByText("Гибрид + реранк")
    fireEvent.change(questionInput(), { target: { value: `  ${QUESTION}  ` } })
    expect(fireEvent.keyDown(questionInput(), { key: "Enter" })).toBe(false)
    await waitFor(() => expect(askQa).toHaveBeenCalledWith(QUESTION, "a3"))

    expect(screen.getByText(/Разрешение выдаётся на срок/)).toBeTruthy()
    const cite = screen.getByText("«от одного до двенадцати месяцев»").closest("figure")
    expect(cite?.className).toMatch(/status-good/)
    expect(cite?.textContent).toMatch(/О миграции населения/)

    const retrieval = screen.getByLabelText("Как искали")
    expect(within(retrieval).getByLabelText("Воронка поиска")).toBeTruthy()
    expect(within(retrieval).getByText("по словам")).toBeTruthy()
    expect(within(retrieval).getByText("по смыслу")).toBeTruthy()
    expect(within(retrieval).getByText("слияние")).toBeTruthy()
    expect(within(retrieval).getByText("переранжир.")).toBeTruthy()
    expect(within(retrieval).getByText("в ответ")).toBeTruthy()

    const ranked = within(retrieval).getByLabelText("Ранжирование")
    expect(within(ranked).getByText("0.77")).toBeTruthy()
    expect(within(ranked).getByText("0.31")).toBeTruthy()
    expect(
      within(ranked).getByText(/Разрешение трудовому иммигранту выдаётся на срок/),
    ).toBeTruthy()

    const bars = ranked.querySelectorAll<HTMLElement>("button span[style]")
    expect(bars[0]?.style.width).toBe("100%")
    expect(bars[1]?.style.width).toBe("40%")
  })

  it("Shift+Enter не отправляет", async () => {
    renderPage()
    await screen.findByText("Гибрид + реранк")
    fireEvent.change(questionInput(), { target: { value: QUESTION } })
    expect(fireEvent.keyDown(questionInput(), { key: "Enter", shiftKey: true })).toBe(true)
    expect(askQa).not.toHaveBeenCalled()
  })

  it("пока идёт поиск — статус и кнопки выключены", async () => {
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
    expect((await screen.findByRole("status")).textContent).toContain("Ищу")
    expect((screen.getByRole("button", { name: "Спросить" }) as HTMLButtonElement).disabled).toBe(
      true,
    )
    resolve(SINGLE)
    expect(await screen.findByText(/Разрешение выдаётся на срок/)).toBeTruthy()
  })

  it("сравнение — карточки версий", async () => {
    vi.mocked(compareQa).mockResolvedValue(COMPARE)
    renderPage()
    await screen.findByText("Гибрид + реранк")
    fireEvent.change(questionInput(), { target: { value: QUESTION } })
    fireEvent.click(screen.getByRole("button", { name: "Сравнить" }))
    await waitFor(() => expect(compareQa).toHaveBeenCalledWith(QUESTION, [...COMPARE_SET]))
    for (const name of ["LLM без базы", "BM25", "Гибрид + реранк", "Самопроверка"]) {
      expect(await screen.findByRole("heading", { level: 3, name })).toBeTruthy()
    }
    expect(screen.getAllByRole("article")).toHaveLength(4)
    expect(screen.getAllByText("в базе нет ответа")).toHaveLength(2)
  })

  it("ошибка — повторить", async () => {
    vi.mocked(askQa)
      .mockRejectedValueOnce(new Error("Поиск временно недоступен"))
      .mockResolvedValueOnce(SINGLE)
    renderPage()
    await screen.findByText("Гибрид + реранк")
    fireEvent.change(questionInput(), { target: { value: QUESTION } })
    fireEvent.click(screen.getByRole("button", { name: "Спросить" }))
    expect(await screen.findByText("Поиск временно недоступен")).toBeTruthy()
    fireEvent.click(screen.getByRole("button", { name: "Повторить" }))
    await waitFor(() => expect(askQa).toHaveBeenCalledTimes(2))
    expect(await screen.findByText(/Разрешение выдаётся на срок/)).toBeTruthy()
  })

  it("клик по кандидату переключает превью", async () => {
    vi.mocked(askQa).mockResolvedValue(SINGLE)
    renderPage()
    await screen.findByText("Гибрид + реранк")
    fireEvent.change(questionInput(), { target: { value: QUESTION } })
    fireEvent.click(screen.getByRole("button", { name: "Спросить" }))
    const ranked = await screen.findByLabelText("Ранжирование")
    const buttons = within(ranked).getAllByRole("button")
    fireEvent.click(buttons[1]!)
    expect(within(ranked).getByText(/Разрешение может быть продлено/)).toBeTruthy()
  })

  it("отказ — жёлтый край и серое ранжирование", async () => {
    vi.mocked(askQa).mockResolvedValue({
      answers: [
        makeAnswer("a4", "Я не знаю.", {
          refused: true,
          retrieved: [
            {
              id: "uz_0091",
              doc: "Налоговый кодекс",
              country: "uz",
              topic: "tax",
              lang: "ru",
              page_start: 12,
              page_end: 12,
              title: "",
              text: "Общие положения.",
              score: 0.04,
              source: "rerank",
            },
          ],
          trace: [{ step: "refuse", detail: "отказ" }],
        }),
      ],
      usage: { tokens_in: 100, tokens_out: 20, model_calls: 1 },
    })
    renderPage()
    await screen.findByText("Гибрид + реранк")
    fireEvent.change(questionInput(), { target: { value: QUESTION } })
    fireEvent.click(screen.getByRole("button", { name: "Спросить" }))
    expect(await screen.findByText("в базе нет ответа")).toBeTruthy()
    const article = screen.getByRole("article")
    expect(article.className).toMatch(/status-warn/)
    expect(within(screen.getByLabelText("Ранжирование")).getByText("0.04")).toBeTruthy()
    expect(within(screen.getByLabelText("Воронка поиска")).getByText("в ответ")).toBeTruthy()
  })
})
