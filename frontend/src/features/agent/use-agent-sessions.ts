import { useCallback, useEffect, useMemo, useState } from "react"
import {
  createAgentChat,
  deleteAgentChat,
  listAgentChats,
  renameAgentChat,
  type AgentChatSession,
} from "@/api/agent"

// Сессии главного чата (A-3): серверные диалоги вместо localStorage-треда.
// Активная сессия помнится в localStorage — на перезагрузке вкладка открывает тот же диалог.
// Хук держит провайдер `AgentSessionsProvider` (U-5): меню и экран читают одно состояние.

const ACTIVE_SESSION_KEY = "copilot.agent-chat.session"

function loadActiveId(): number | null {
  try {
    const raw = localStorage.getItem(ACTIVE_SESSION_KEY)
    const id = raw ? Number(raw) : NaN
    return Number.isFinite(id) && id > 0 ? id : null
  } catch {
    return null
  }
}

function saveActiveId(id: number | null) {
  try {
    if (id == null) localStorage.removeItem(ACTIVE_SESSION_KEY)
    else localStorage.setItem(ACTIVE_SESSION_KEY, String(id))
  } catch {
    /* ignore */
  }
}

export function useAgentSessions() {
  const [sessions, setSessions] = useState<AgentChatSession[]>([])
  // undefined — ещё выбираем первый диалог, null — пользователь открыл новый.
  const [selection, setActiveId] = useState<number | null | undefined>(
    () => loadActiveId() ?? undefined,
  )
  const activeId = selection ?? null
  const [loading, setLoading] = useState(true)

  const refresh = useCallback(async (): Promise<AgentChatSession[]> => {
    try {
      const items = await listAgentChats()
      setSessions(items)
      setActiveId((cur) => {
        if (cur === null || items.some((s) => s.id === cur)) return cur
        return items[0]?.id ?? null
      })
      return items
    } catch {
      return []
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- первичная загрузка списка с сервера (внешняя система)
    void refresh()
  }, [refresh])

  useEffect(() => saveActiveId(activeId), [activeId])

  const create = useCallback(async (): Promise<AgentChatSession | null> => {
    try {
      const session = await createAgentChat()
      setSessions((cur) => [session, ...cur])
      setActiveId(session.id)
      return session
    } catch {
      return null
    }
  }, [])

  const remove = useCallback(async (id: number): Promise<boolean> => {
    try {
      await deleteAgentChat(id)
      setSessions((cur) => cur.filter((s) => s.id !== id))
      setActiveId((cur) => (cur === id ? null : cur))
      return true
    } catch {
      return false
    }
  }, [])

  const rename = useCallback(async (id: number, title: string): Promise<boolean> => {
    const clean = title.trim().slice(0, 120)
    if (!clean) return false
    try {
      const updated = await renameAgentChat(id, clean)
      setSessions((cur) =>
        cur.map((s) => (s.id === id ? { ...s, title: updated.title ?? clean } : s)),
      )
      return true
    } catch {
      return false
    }
  }, [])

  // Значение контекста меню и экрана (U-5): новый объект — только когда что-то поменялось,
  // иначе экран агента перерисовывался бы на каждый рендер оболочки.
  return useMemo(
    () => ({ sessions, activeId, setActiveId, loading, refresh, create, remove, rename }),
    [sessions, activeId, loading, refresh, create, remove, rename],
  )
}

export type AgentSessions = ReturnType<typeof useAgentSessions>
