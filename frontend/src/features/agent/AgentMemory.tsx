import { useState, type FormEvent } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { Bookmark, Plus, Trash2 } from "lucide-react"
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
const label = { preference: "Предпочтение", constraint: "Ограничение", note: "Решение" }
const memoryKey = ["agent-memory"] as const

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
        {error && (
          <p role="alert" className="text-sm text-destructive">
            {error.message}
          </p>
        )}
      </DialogContent>
    </Dialog>
  )
}
