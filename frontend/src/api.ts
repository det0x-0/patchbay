import { useCallback, useEffect, useState } from 'react'

export type Call = {
  number?: number; tool: string; source: string; why?: string; inputs: Record<string, unknown>
  state?: 'running' | 'done' | 'failed'; ok?: boolean; error?: string; data?: unknown; url?: string; ms?: number; at?: string
}
export type Statement = { text: string; sources: number[]; numbers: { text: string; found: boolean }[] }
export type Run = {
  id: number; question: string; state: 'running' | 'done' | 'failed'; stage: string; created_at: string; model: string; calls: Call[]
  answer: { statements: Statement[]; removed: number; missing: string; not_covered: string } | null
}
export type RunItem = Pick<Run, 'id' | 'question' | 'state' | 'created_at'>
export type Connector = {
  key: string; name: string; category: string; title: string; purpose: string; limits: string; site: string; example: Record<string, unknown>
}
export type About = { date: string; total: number; without_key: number; categories: { name: string; count: number }[] }
export type Status = { ai: { ready: boolean; code: string; message: string; model: string }; catalogue: About; connectors: number }
export type Entry = {
  id: string; name: string; url: string; about: string; category: string; auth: 'none' | 'key' | 'oauth'; https: boolean
  cors: 'yes' | 'no' | 'unknown'; connector: string | null; check: { state: 'up' | 'down' | 'unclear'; code: number | null; message: string; at: string } | null
}
export type Found = { first_version: string; gap: string; considered: number; picks: (Entry & { role: string })[] }
export type Country = { code: string; name: string; currency: string; capital: string }
export type Snapshot = { country: Country; date: string; parts: Record<string, Call> }

const DOWN = 'The Patchbay backend does not answer. Is its window still open?'

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  let response: Response
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new Error(DOWN)
  }
  if (response.status === 204) return undefined as T
  const data = await response.json().catch(() => null)
  if (!response.ok) throw new Error(data?.error?.message ?? DOWN)
  return data as T
}

export const api = {
  get: <T>(path: string) => request<T>('GET', path),
  post: <T>(path: string, body?: unknown) => request<T>('POST', path, body),
  remove: (path: string) => request<void>('DELETE', path),
}

/** Loads an address and keeps the last good value while it loads again. */
export function useLoad<T>(path: string | null) {
  const [state, setState] = useState<{ path: string | null; data: T | null; error: string }>({ path: null, data: null, error: '' })
  const [turn, setTurn] = useState(0)
  useEffect(() => {
    if (!path) return
    let current = true
    api.get<T>(path).then(
      (data) => current && setState({ path, data, error: '' }),
      (error: Error) => current && setState({ path, data: null, error: error.message }),
    )
    return () => {
      current = false
    }
  }, [path, turn])
  const reload = useCallback(() => setTurn((t) => t + 1), [])
  return { data: state.data, error: state.error, loading: path !== null && state.path !== path, reload }
}

const big = new Intl.NumberFormat('en', { notation: 'compact', compactDisplay: 'long', maximumFractionDigits: 1 })
const plain = new Intl.NumberFormat('en', { maximumFractionDigits: 2 })
export const amount = (n: number) => (Math.abs(n) >= 1e6 ? big.format(n) : plain.format(n))
export const day = (iso: string) => new Date(`${iso.slice(0, 10)}T12:00:00`).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })
