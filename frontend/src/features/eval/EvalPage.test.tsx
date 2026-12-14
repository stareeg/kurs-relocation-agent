// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { MemoryRouter, useLocation } from "react-router-dom"
import baseline from "../../../public/eval/report.json"
import current from "../../../public/eval/current/report.json"
import { EvalPage } from "./EvalPage"

function Location() {
  const { search } = useLocation()
  return <output aria-label="Адрес">{search}</output>
}

function showPage(url = "/eval") {
  return render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <MemoryRouter initialEntries={[url]}>
        <EvalPage />
        <Location />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

beforeEach(() => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      return Response.json(
        url.endsWith("/auth/status")
          ? { authed: false }
          : url.includes("/current/")
            ? current
            : baseline,
      )
    }),
  )
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it("открывает сохранённую ссылку на попытку и сохраняет её при смене вкладки", async () => {
  showPage("/eval?run=baseline&case=normal_terms&attempt=2")
  const article = await screen.findByRole("article", { name: "Форма договора" })
  const attempt = within(article).getByRole("button", { name: /^Попытка 2/ })
  expect(attempt.getAttribute("aria-pressed")).toBe("true")
  fireEvent.mouseDown(within(article).getByRole("tab", { name: "Журнал" }), { button: 0 })
  expect(await within(article).findByRole("tabpanel", { name: "Журнал" })).toBeTruthy()
  expect(screen.getByLabelText("Адрес").textContent).toBe(
    "?run=baseline&case=normal_terms&attempt=2&view=trace",
  )
})

it("переходит из отфильтрованного списка сразу к журналу резервного чтения", async () => {
  showPage()
  const filter = await screen.findByRole("button", { name: "С проблемами" })
  fireEvent.click(filter)
  expect(screen.getByText("По этим фильтрам ничего не найдено.")).toBeTruthy()
  fireEvent.click(screen.getByRole("button", { name: "Сбой поиска и запасной шаг" }))
  expect(filter.getAttribute("aria-pressed")).toBe("false")
  const trace = await screen.findByRole("tabpanel", { name: "Журнал" })
  expect(within(trace).getAllByText("Сбой инструмента").length).toBeGreaterThan(0)
  expect(within(trace).getByText("read_work_terms")).toBeTruthy()
})
