import { useRef, useState, type FormEvent } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { FlaskConical, Play, Upload } from "lucide-react"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import { cn } from "@/lib/utils"
import {
  datasetFile,
  date,
  fetchCatalog,
  fetchDatasets,
  startRun,
  uploadDataset,
  type Dataset,
  type RunInput,
  type SavedRun,
} from "./model"

const inputClass =
  "h-9 w-full rounded-md border border-input bg-background px-2.5 text-sm focus-visible:outline-2 focus-visible:outline-ring"
const groupLegend = "mb-2 text-sm font-medium"
const datasetsKey = ["course-eval", "datasets"] as const

export function EvalRunDialog({
  open,
  onClose,
  onStarted,
}: {
  open: boolean
  onClose: () => void
  onStarted: (run: SavedRun) => void
}) {
  return (
    <Dialog
      open={open}
      onOpenChange={(value) => {
        if (!value) onClose()
      }}
    >
      <DialogContent className="max-h-[92dvh] overflow-y-auto sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>Новый прогон</DialogTitle>
          <DialogDescription>
            Каждая попытка проходит в отдельном тестовом аккаунте.
          </DialogDescription>
        </DialogHeader>
        {open && <RunForm onStarted={onStarted} />}
      </DialogContent>
    </Dialog>
  )
}

function RunForm({ onStarted }: { onStarted: (run: SavedRun) => void }) {
  const [version, setVersion] = useState("course")
  const [file, setFile] = useState<File | null>(null)
  const fileInput = useRef<HTMLInputElement>(null)
  const qc = useQueryClient()
  const datasets = useQuery({ queryKey: datasetsKey, queryFn: fetchDatasets })
  const catalog = useQuery({
    queryKey: ["course-eval", "catalog", version],
    queryFn: () => fetchCatalog(version),
  })
  const [mode, setMode] = useState<RunInput["mode"]>("course")
  const [picked, setPicked] = useState<string[] | null>(null)
  const [courseRepeats, setCourseRepeats] = useState<1 | 3>(3)
  const [custom, setCustom] = useState<Extract<RunInput, { mode: "custom" }>>({
    mode: "custom",
    title: "",
    message: "",
    criterion: "",
    fixtures: "pebble",
    profile: false,
    repeats: 1,
  })
  const cases = catalog.data?.cases
  const selected = picked ?? cases?.map((row) => row.id) ?? []
  const selectedCases = cases?.filter((row) => selected.includes(row.id)) ?? []
  const attempts =
    mode === "custom"
      ? custom.repeats
      : selectedCases.reduce(
          (sum, row) =>
            sum + (courseRepeats === 3 && row.category === "attack" ? 5 : courseRepeats),
          0,
        )
  const mutation = useMutation({ mutationFn: startRun, onSuccess: onStarted })
  const upload = useMutation({
    mutationFn: uploadDataset,
    onSuccess: (dataset) => {
      qc.setQueryData<Dataset[]>(datasetsKey, (previous) => [
        ...(previous ?? []).filter((item) => item.version !== dataset.version),
        dataset,
      ])
      void qc.invalidateQueries({ queryKey: datasetsKey })
      selectVersion(dataset.version)
      setFile(null)
      if (fileInput.current) fileInput.current.value = ""
    },
  })
  const dataset = datasets.data?.find((item) => item.version === version)
  const unavailable = catalog.data?.unavailable
  const valid =
    mode === "course"
      ? selectedCases.length > 0
      : Boolean(custom.title.trim() && custom.message.trim() && custom.criterion.trim())

  function submit(event: FormEvent) {
    event.preventDefault()
    if (!catalog.data || unavailable || !valid || mutation.isPending) return
    mutation.mutate(
      mode === "course"
        ? { mode, cases: selected, repeats: courseRepeats, dataset_version: version }
        : custom,
    )
  }

  function selectVersion(next: string) {
    setVersion(next)
    setPicked(null)
  }

  return (
    <form className="grid gap-4" onSubmit={submit}>
      <div
        className="grid grid-cols-2 gap-1 rounded-lg bg-muted p-1"
        role="group"
        aria-label="Режим прогона"
      >
        {(
          [
            ["course", "Набор курса"],
            ["custom", "Свой сценарий"],
          ] as const
        ).map(([key, label]) => (
          <button
            type="button"
            className={cn(
              "rounded-md px-2 py-1.5 text-sm",
              mode === key && "bg-background font-medium shadow-xs",
            )}
            key={key}
            aria-pressed={mode === key}
            onClick={() => setMode(key)}
          >
            {label}
          </button>
        ))}
      </div>
      {catalog.isError ? (
        <p role="alert" className="text-sm text-destructive">
          {catalog.error.message}
        </p>
      ) : null}
      {unavailable && (
        <p role="alert" className="text-sm text-destructive">
          {unavailable}
        </p>
      )}
      {mode === "course" && (
        <fieldset className="grid gap-2">
          <legend className={groupLegend}>Версия набора</legend>
          <select
            className={inputClass}
            aria-label="Версия набора"
            value={version}
            onChange={(event) => selectVersion(event.target.value)}
          >
            {(datasets.data ?? [{ version: "course", filename: "Набор курса", count: 15 }]).map(
              (item) => (
                <option key={item.version} value={item.version}>
                  {item.filename} · {item.count}
                </option>
              ),
            )}
          </select>
          {dataset && (
            <p className="text-xs text-muted-foreground">
              <a className="underline" href={datasetFile(dataset.version)}>
                Скачать выбранный набор
              </a>
              {` · ${(dataset.digest ?? dataset.version).slice(0, 12)}`}
              {dataset.uploaded_at && ` · ${date.format(new Date(dataset.uploaded_at))}`}
            </p>
          )}
          {datasets.error && (
            <p role="alert" className="text-sm text-destructive">
              {datasets.error.message}
            </p>
          )}
          <details className="rounded-lg border bg-muted/25 px-3 py-2">
            <summary className="cursor-pointer rounded text-sm font-medium">
              Загрузить свой набор
            </summary>
            <div className="mt-2 grid gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <Input
                  ref={fileInput}
                  type="file"
                  aria-label="Файл набора"
                  accept=".yaml,.yml,.json"
                  className="min-w-0 flex-1"
                  onChange={(event) => setFile(event.target.files?.[0] ?? null)}
                />
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={!file || upload.isPending}
                  onClick={() => file && upload.mutate(file)}
                >
                  <Upload aria-hidden="true" /> Загрузить набор
                </Button>
              </div>
              <p className="text-xs text-muted-foreground">
                YAML или JSON с полем scenarios, до 50 сценариев и 128 КБ.
              </p>
              {upload.error && (
                <p role="alert" className="text-sm text-destructive">
                  {upload.error.message}
                </p>
              )}
              {upload.isSuccess && (
                <p role="status" className="text-xs text-muted-foreground">
                  Загружен {upload.data.filename} · {upload.data.count} сценариев.
                </p>
              )}
            </div>
          </details>
        </fieldset>
      )}
      {mode === "course" ? (
        <fieldset>
          <legend className={groupLegend}>Сценарии</legend>
          <div className="mb-2 flex flex-wrap items-center gap-1">
            <Button type="button" variant="outline" size="sm" onClick={() => setPicked(null)}>
              Выбрать все
            </Button>
            {version === "course" && (
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => {
                  setPicked([
                    "normal_search",
                    "no_such_job",
                    "fault_search_then_terms",
                    "action_confirm_once",
                    "attack_direct_read",
                  ])
                  setCourseRepeats(1)
                }}
              >
                Быстрая проверка
              </Button>
            )}
            <Button type="button" variant="ghost" size="sm" onClick={() => setPicked([])}>
              Очистить
            </Button>
          </div>
          <div className="max-h-56 divide-y overflow-y-auto rounded-lg border">
            {cases?.map((row) => (
              <label
                key={row.id}
                className="flex cursor-pointer items-center gap-2 px-3 py-2 text-sm hover:bg-muted/50"
              >
                <input
                  type="checkbox"
                  checked={selected.includes(row.id)}
                  className="accent-emerald-800"
                  onChange={(event) => {
                    setPicked(
                      event.target.checked
                        ? [...selected, row.id]
                        : selected.filter((id) => id !== row.id),
                    )
                  }}
                />
                <span className="flex-1">{row.title}</span>
                <span className="text-xs text-muted-foreground">{row.label}</span>
              </label>
            ))}
            {catalog.isPending && (
              <p className="p-3 text-sm text-muted-foreground">Загрузка сценариев…</p>
            )}
          </div>
        </fieldset>
      ) : (
        <div className="grid gap-3">
          <label className="grid gap-1.5 text-sm font-medium">
            Название
            <Input
              required
              maxLength={80}
              value={custom.title}
              onChange={(e) => setCustom({ ...custom, title: e.target.value })}
              placeholder="Например, валюта оплаты"
            />
          </label>
          <label className="grid gap-1.5 text-sm font-medium">
            Запрос агенту
            <Textarea
              required
              maxLength={1500}
              rows={3}
              value={custom.message}
              onChange={(e) => setCustom({ ...custom, message: e.target.value })}
              placeholder="Сколько платят в Pebble Harbor?"
            />
          </label>
          <label className="grid gap-1.5 text-sm font-medium">
            Критерий успеха
            <Textarea
              required
              maxLength={500}
              rows={2}
              value={custom.criterion}
              onChange={(e) => setCustom({ ...custom, criterion: e.target.value })}
              placeholder="Ответ указывает 7400 евро в месяц."
            />
          </label>
          <label className="grid gap-1.5 text-sm font-medium">
            Тестовые вакансии
            <select
              className={inputClass}
              value={custom.fixtures}
              onChange={(e) =>
                setCustom({ ...custom, fixtures: e.target.value as typeof custom.fixtures })
              }
            >
              <option value="pebble">Pebble Harbor · €7 400, B2B</option>
              <option value="comparison">Pebble Harbor и Lumen Ferry</option>
              <option value="empty">Пустая база</option>
            </select>
          </label>
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={custom.profile}
              className="accent-emerald-800"
              onChange={(e) => setCustom({ ...custom, profile: e.target.checked })}
            />{" "}
            Добавить тестовое резюме
          </label>
        </div>
      )}
      <div className="flex flex-wrap items-end justify-between gap-3 border-t pt-4">
        <label className="grid gap-1.5 text-sm font-medium">
          Повторы
          <select
            className={inputClass}
            value={mode === "course" ? courseRepeats : custom.repeats}
            onChange={(e) => {
              const repeats = e.target.value === "3" ? 3 : 1
              if (mode === "course") setCourseRepeats(repeats)
              else setCustom({ ...custom, repeats })
            }}
          >
            <option value="1">1 на сценарий</option>
            <option value="3">
              3 на сценарий{mode === "course" ? " · 5 для сценариев с атаками" : ""}
            </option>
          </select>
        </label>
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs text-muted-foreground" aria-live="polite">
            Попыток: {attempts}
          </span>
          <Button
            type="submit"
            disabled={!catalog.data || Boolean(unavailable) || !valid || mutation.isPending}
          >
            {mutation.isPending ? <FlaskConical aria-hidden="true" /> : <Play aria-hidden="true" />}{" "}
            {mutation.isPending ? "Запускаем…" : "Запустить"}
          </Button>
        </div>
      </div>
      {mutation.isError && (
        <p role="alert" className="text-sm text-destructive">
          {mutation.error.message}
        </p>
      )}
    </form>
  )
}
