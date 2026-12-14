import { useState, type FormEvent } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { Bookmark, Link2, Plus, Trash2, Unlink2 } from "lucide-react"
import { apiFetch } from "@/api/client"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog"
import { Textarea } from "@/components/ui/textarea"

type Kind = "preference" | "constraint" | "note"
type Fact = { id: number; fact: string; fact_type: Kind }
type FactLink = { left_id: number; right_id: number }
const label = { preference: "Предпочтение", constraint: "Ограничение", note: "Решение" }
const memoryKey = ["agent-memory"] as const
const linksKey = [...memoryKey, "links"] as const

function MemoryLinks({ facts }: { facts: Fact[] }) {
  const qc = useQueryClient()
  const [from, setFrom] = useState(0)
  const [to, setTo] = useState(0)
  const query = useQuery({
    queryKey: linksKey,
    queryFn: () => apiFetch<FactLink[]>("/api/agent/memory/links"),
  })
  const link = useMutation({
    mutationFn: () =>
      apiFetch<FactLink>("/api/agent/memory/links", {
        method: "POST",
        body: JSON.stringify({ from_id: from, to_id: to }),
      }),
    onSuccess: () => {
      setFrom(0)
      setTo(0)
      void qc.invalidateQueries({ queryKey: linksKey })
    },
  })
  const unlink = useMutation({
    mutationFn: (pair: FactLink) =>
      apiFetch(`/api/agent/memory/links/${pair.left_id}/${pair.right_id}`, { method: "DELETE" }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: linksKey }),
  })
  const byId = new Map(facts.map((fact) => [fact.id, fact]))
  const shown = (query.data ?? []).flatMap((pair) => {
    const left = byId.get(pair.left_id)
    const right = byId.get(pair.right_id)
    return left && right ? [{ pair, left, right }] : []
  })
  const error = query.error ?? link.error ?? unlink.error
  const selectClass = "min-w-0 rounded-md border bg-background px-2 py-1.5 text-sm"

  return (
    <section className="grid gap-2 border-t pt-3" aria-label="Связи между фактами">
      <h3 className="text-sm font-medium">Связи между фактами</h3>
      {query.isLoading && (
        <p className="text-xs text-muted-foreground" role="status">
          Загрузка…
        </p>
      )}
      {query.data && !shown.length && (
        <p className="text-xs text-muted-foreground">Связей пока нет.</p>
      )}
      {!!shown.length && (
        <ul className="max-h-56 divide-y overflow-auto rounded-lg border">
          {shown.map(({ pair, left, right }) => (
            <li
              key={`${left.id}:${right.id}`}
              className="grid grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)_auto] items-center gap-2 p-2 text-sm"
            >
              {[left, right].map((fact, index) => (
                <div
                  key={fact.id}
                  className={index === 0 ? "col-start-1 row-start-1" : "col-start-3 row-start-1"}
                >
                  <p className="text-xs text-muted-foreground">{label[fact.fact_type]}</p>
                  <p className="[overflow-wrap:anywhere]">{fact.fact}</p>
                </div>
              ))}
              <Link2
                className="col-start-2 row-start-1 size-4 text-muted-foreground"
                aria-label="Связано с"
              />
              <Button
                type="button"
                size="icon"
                variant="ghost"
                className="col-start-4 row-start-1 size-8"
                aria-label={`Удалить связь между ${left.fact} и ${right.fact}`}
                disabled={unlink.isPending}
                onClick={() => unlink.mutate(pair)}
              >
                <Unlink2 className="size-4" aria-hidden="true" />
              </Button>
            </li>
          ))}
        </ul>
      )}
      {facts.length > 1 && (
        <form
          className="grid gap-2"
          onSubmit={(event) => {
            event.preventDefault()
            if (byId.has(from) && byId.has(to) && from !== to && !link.isPending) link.mutate()
          }}
        >
          <div className="grid gap-2 sm:grid-cols-2">
            <select
              className={selectClass}
              aria-label="Первый факт"
              value={from}
              onChange={(event) => setFrom(Number(event.target.value))}
            >
              <option value={0}>Первый факт</option>
              {facts.map((item) => (
                <option key={item.id} value={item.id} disabled={item.id === to}>
                  {item.fact}
                </option>
              ))}
            </select>
            <select
              className={selectClass}
              aria-label="Второй факт"
              value={to}
              onChange={(event) => setTo(Number(event.target.value))}
            >
              <option value={0}>Второй факт</option>
              {facts.map((item) => (
                <option key={item.id} value={item.id} disabled={item.id === from}>
                  {item.fact}
                </option>
              ))}
            </select>
          </div>
          <Button
            type="submit"
            size="sm"
            variant="outline"
            className="justify-self-end"
            disabled={!byId.has(from) || !byId.has(to) || from === to || link.isPending}
          >
            <Link2 aria-hidden="true" /> Связать факты
          </Button>
        </form>
      )}
      {error && (
        <p role="alert" className="text-sm text-destructive">
          {error.message}
        </p>
      )}
    </section>
  )
}

export function AgentMemory() {
  const [open, setOpen] = useState(false)
  const [fact, setFact] = useState("")
  const [kind, setKind] = useState<Kind>("preference")
  const qc = useQueryClient()
  const query = useQuery({
    queryKey: memoryKey,
    queryFn: () => apiFetch<Fact[]>("/api/agent/memory"),
    enabled: open,
    staleTime: 0,
  })
  const save = useMutation({
    mutationFn: () =>
      apiFetch<Fact>("/api/agent/memory", { method: "POST", body: JSON.stringify({ fact, kind }) }),
    onSuccess: () => {
      setFact("")
      void qc.invalidateQueries({ queryKey: memoryKey })
    },
  })
  const remove = useMutation({
    mutationFn: (id: number) => apiFetch(`/api/agent/memory/${id}`, { method: "DELETE" }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: memoryKey }),
  })
  const error = query.error ?? save.error ?? remove.error

  function submit(e: FormEvent) {
    e.preventDefault()
    if (fact.trim() && !save.isPending) save.mutate()
  }

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button size="sm" variant="ghost" className="-mr-1 text-muted-foreground">
          <Bookmark className="size-4" aria-hidden="true" /> Память
        </Button>
      </DialogTrigger>
      <DialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Память агента</DialogTitle>
          <DialogDescription>Сохранённые факты учитываются в новых диалогах.</DialogDescription>
        </DialogHeader>
        {query.isLoading && (
          <p className="text-sm text-muted-foreground" role="status">
            Загрузка…
          </p>
        )}
        {query.data?.length === 0 && (
          <p className="text-sm text-muted-foreground">Фактов пока нет.</p>
        )}
        {query.data && query.data.length > 0 && (
          <ul className="max-h-64 divide-y overflow-auto rounded-lg border">
            {query.data.map((item) => (
              <li className="flex items-start gap-2 p-3" key={item.id}>
                <div className="min-w-0 flex-1">
                  <p className="text-xs text-muted-foreground">{label[item.fact_type] ?? "Факт"}</p>
                  <p className="mt-0.5 text-sm [overflow-wrap:anywhere]">{item.fact}</p>
                </div>
                <Button
                  type="button"
                  size="icon"
                  variant="ghost"
                  className="size-8"
                  aria-label={"Удалить: " + item.fact}
                  disabled={remove.isPending}
                  onClick={() => remove.mutate(item.id)}
                >
                  <Trash2 className="size-4" aria-hidden="true" />
                </Button>
              </li>
            ))}
          </ul>
        )}
        <form className="grid gap-3" onSubmit={submit}>
          <label className="grid gap-1.5 text-sm font-medium">
            Новый факт
            <Textarea
              maxLength={280}
              rows={2}
              value={fact}
              onChange={(e) => setFact(e.target.value)}
              placeholder="Рассматриваю только удалённую работу по B2B."
              required
            />
          </label>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <select
              aria-label="Тип факта"
              className="h-9 rounded-md border bg-background px-2.5 text-sm"
              value={kind}
              onChange={(e) => setKind(e.target.value as Kind)}
            >
              {Object.entries(label).map(([id, title]) => (
                <option key={id} value={id}>
                  {title}
                </option>
              ))}
            </select>
            <Button type="submit" disabled={!fact.trim() || save.isPending}>
              <Plus aria-hidden="true" /> Сохранить
            </Button>
          </div>
        </form>
        {open && query.data && <MemoryLinks facts={query.data} />}
        {error && (
          <p role="alert" className="text-sm text-destructive">
            {error.message}
          </p>
        )}
      </DialogContent>
    </Dialog>
  )
}
