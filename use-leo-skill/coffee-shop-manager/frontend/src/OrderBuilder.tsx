import { useState, type ReactNode } from 'react'
import { money, plural, useLive, type Line, type MenuItem } from './api'
import { Alert, Loading } from './ui'

/** Menu with quantity steppers and an order bar. Table, pickup, and walk-in orders all use it. */
export function OrderBuilder({ submitLabel, onSubmit, children }: {
  submitLabel: string; onSubmit: (items: Line[]) => Promise<void>; children?: ReactNode
}) {
  const { data: menu, error } = useLive<MenuItem[]>('/menu')
  const [counts, setCounts] = useState<Record<number, number>>({})
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  if (error) return <Alert>{error.message}</Alert>
  if (!menu) return <Loading />

  const lines = menu.filter(m => counts[m.id]).map(m => ({ menu_item_id: m.id, quantity: counts[m.id] }))
  const drinks = lines.reduce((n, l) => n + l.quantity, 0)
  const total = menu.reduce((n, m) => n + m.price_cents * (counts[m.id] ?? 0), 0)
  const change = (id: number, by: number) =>
    setCounts(c => ({ ...c, [id]: Math.min(20, Math.max(0, (c[id] ?? 0) + by)) }))
  const submit = async () => {
    setBusy(true); setProblem('')
    try { await onSubmit(lines); setCounts({}) } catch (e) { setProblem((e as Error).message) }
    setBusy(false)
  }

  return (
    <>
      <div className="space-y-7">
        {[...new Set(menu.map(m => m.category))].map(category => (
          <section key={category} aria-label={category}>
            <h2 className="mb-2">{category}</h2>
            <ul className="sheet divide-y divide-line py-1! sm:py-1!">
              {menu.filter(m => m.category === category).map(m => {
                const n = counts[m.id] ?? 0
                return (
                  <li key={m.id} className="flex items-center gap-4 py-3.5">
                    <div className="min-w-0 flex-1">
                      <h3 className="text-lg leading-snug">{m.name}</h3>
                      <p className="text-dim leading-snug">{m.description}</p>
                      <p className="mt-0.5 font-semibold tabular-nums">{money(m.price_cents)}</p>
                    </div>
                    {n === 0
                      ? <button className="btn btn-quiet" onClick={() => change(m.id, 1)} aria-label={`Add ${m.name}`}>Add</button>
                      : <div className="flex items-center rounded-full bg-enamel text-white">
                          <button className="size-11 rounded-full text-xl" onClick={() => change(m.id, -1)} aria-label={`Remove one ${m.name}`}>−</button>
                          <span className="w-5 text-center font-semibold tabular-nums" aria-live="polite">{n}</span>
                          <button className="size-11 rounded-full text-xl disabled:opacity-40" disabled={n === 20} onClick={() => change(m.id, 1)} aria-label={`Add another ${m.name}`}>+</button>
                        </div>}
                  </li>
                )
              })}
            </ul>
          </section>
        ))}
      </div>
      <div className="sticky bottom-0 z-10 -mx-4 mt-6 border-t-4 border-enamel bg-white p-4 sm:mx-0 sm:rounded-b-lg">
        {problem && <div className="mb-3"><Alert>{problem}</Alert></div>}
        {drinks > 0 && children && <div className="mb-3">{children}</div>}
        <div className="flex items-center justify-between gap-4">
          <p className="leading-tight" aria-live="polite">
            {drinks ? <><span className="block font-display text-2xl font-semibold tabular-nums">{money(total)}</span>{plural(drinks, 'drink')}</> : 'Add a drink to start.'}
          </p>
          <button className="btn" disabled={!drinks || busy} onClick={submit}>{busy ? 'Sending…' : submitLabel}</button>
        </div>
      </div>
    </>
  )
}
