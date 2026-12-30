import { useCallback, useEffect, useRef, useState } from 'react'

export type Status = 'awaiting_payment' | 'paid' | 'ready' | 'closed'
export type User = {
  id: number; name: string; email: string
  role: 'manager' | 'staff' | 'member'; assignment: 'cashier' | 'barista' | null
}
export type MenuItem = { id: number; name: string; description: string; category: string; price_cents: number }
export type Drink = { id: number; name: string; price_cents: number; ready_at: string | null; made_by?: string | null }
export type Order = {
  id: number; kind: 'table' | 'pickup' | 'walk_in'; status: Status
  table_label: string | null; customer_name: string; total_cents: number
  created_at: string; paid_at: string | null; closed_at: string | null
  paid_to?: string | null; closed_by?: string | null; drinks: Drink[]
}
export type Ingredient = { id: number; name: string; unit: 'g' | 'ml'; quantity: number; low_at: number; low: boolean }
export type Stock = {
  ingredients: Ingredient[]; without_recipe: string[]
  activity: {
    id: number; name: string; unit: string; kind: 'opening' | 'received' | 'waste' | 'count'
    change: number; note: string; created_at: string; by: string | null
  }[]
}
export type Line = { menu_item_id: number; quantity: number }

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) { super(message); this.status = status }
}

export async function api<T>(path: string, body?: unknown, method = body === undefined ? 'GET' : 'POST'): Promise<T> {
  let res: Response
  try {
    res = await fetch(`/api${path}`, {
      method,
      headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new ApiError(0, "Can't reach the shop. Check your connection and try again.")
  }
  const data = res.status === 204 ? null : await res.json().catch(() => null)
  if (!res.ok) {
    const detail = data?.detail
    throw new ApiError(res.status, typeof detail === 'string' ? detail
      : res.status === 422 ? 'Some details need fixing. Check the form and try again.'
      : 'Something went wrong on our side. Try again.')
  }
  return data as T
}

/** Load a path and, with an interval, keep it fresh. Old data stays up if a refresh fails. */
export function useLive<T>(path: string, everyMs = 0) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<ApiError | null>(null)
  const latest = useRef(0)
  const refresh = useCallback(async () => {
    const request = ++latest.current
    try {
      const next = await api<T>(path)
      if (request === latest.current) { setData(next); setError(null) }
    } catch (e) {
      if (request === latest.current) setError(e as ApiError)
    }
  }, [path])
  useEffect(() => {
    setData(null)
    void refresh()
    const timer = everyMs ? setInterval(refresh, everyMs) : undefined
    return () => { latest.current++; clearInterval(timer) }
  }, [refresh, everyMs])
  return { data, error, refresh }
}

const usd = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' })
export const money = (cents: number) => usd.format(cents / 100)
export const time = (iso: string) =>
  new Date(iso).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })
export const dateTime = (iso: string) =>
  new Date(iso).toLocaleString([], { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })
export const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`
