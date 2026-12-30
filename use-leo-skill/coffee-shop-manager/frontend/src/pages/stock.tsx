import { useState, type FormEvent } from 'react'
import { api, dateTime, useLive, type Ingredient, type Stock } from '../api'
import { Alert, Loading, Page } from '../ui'

const count = new Intl.NumberFormat('en-US')
export const signed = new Intl.NumberFormat('en-US', { signDisplay: 'exceptZero' })
export const amount = (n: number, unit: string) => `${count.format(n)} ${unit}`
const change = (n: number, unit: string) => `${signed.format(n)} ${unit}`

const LABEL = { opening: 'Opening stock', received: 'Received', waste: 'Waste', count: 'Counted' }

export function Levels({ items }: { items: Ingredient[] }) {
  return (
    <ul className="grid gap-4 sm:grid-cols-2">{items.map(i => (
      <li key={i.id} className={`sheet ${i.low ? 'ring-2 ring-inset ring-alarm' : ''}`} aria-label={i.name}>
        <div className="flex items-center justify-between gap-3">
          <h3 className="text-lg">{i.name}</h3>
          {i.low && <span className="rounded-full bg-alarm px-3 py-0.5 text-sm font-semibold text-white">Low</span>}
        </div>
        <p className="font-display text-3xl font-semibold tabular-nums">{amount(i.quantity, i.unit)}</p>
        <p className="text-dim">Low at {amount(i.low_at, i.unit)} or less</p>
      </li>))}</ul>
  )
}

export function StockActivity({ stock }: { stock: Stock }) {
  return (
    <section className="sheet" aria-label="Latest stock changes">
      <h2 className="mb-2">Latest stock changes</h2>
      <ul className="divide-y divide-line">{stock.activity.map(a => (
        <li key={a.id} className="flex justify-between gap-4 py-2">
          <div><span className="font-semibold">{LABEL[a.kind]}, {a.name.toLowerCase()}</span>{a.note && <span className="wrap-anywhere">: {a.note}</span>}
            <span className="block text-dim">{dateTime(a.created_at)}{a.by && ` by ${a.by}`}</span></div>
          <span className="shrink-0 tabular-nums">{change(a.change, a.unit)}</span>
        </li>))}</ul>
    </section>
  )
}

export function NoRecipe({ names }: { names: string[] }) {
  return names.length === 0 ? null
    : <p className="text-dim">These drinks have no recipe yet, so making them doesn't change stock: {names.join(', ')}.</p>
}

const KINDS = [
  { kind: 'received', title: 'Received', label: 'Amount received', button: 'Add to stock' },
  { kind: 'waste', title: 'Waste', label: 'Amount wasted', button: 'Record waste' },
  { kind: 'count', title: 'Count', label: 'Amount counted on the shelf', button: 'Set stock to this count' },
] as const

// crypto.randomUUID needs HTTPS, and a phone on the shop's network may use plain HTTP.
const newId = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), b => b.toString(16).padStart(2, '0')).join('')

export function BaristaStock() {
  const { data, error, refresh } = useLive<Stock>('/barista/stock', 5000)
  const [entry, setEntry] = useState({ id: newId(), kind: 'received' as typeof KINDS[number]['kind'], ingredient: 0, amount: '', note: '' })
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const [saved, setSaved] = useState('')
  // Any edit makes it a new entry. Resending an unchanged one keeps its ID, so it can't count twice.
  const edit = (part: Partial<typeof entry>) => { setEntry(e => ({ ...e, ...part, id: newId() })); setSaved(''); setProblem('') }
  const chosen = data?.ingredients.find(i => i.id === entry.ingredient) ?? data?.ingredients[0]
  const kind = KINDS.find(k => k.kind === entry.kind)!
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (!chosen) return
    setBusy(true); setProblem(''); setSaved('')
    try {
      const next = await api<Stock>('/barista/stock', {
        request_id: entry.id, ingredient_id: chosen.id, kind: entry.kind, amount: Number(entry.amount), note: entry.note,
      })
      const now = next.ingredients.find(i => i.id === chosen.id)!
      edit({ amount: '', note: '' })
      setSaved(`Saved. ${now.name} is now at ${amount(now.quantity, now.unit)}.`)
    } catch (err) { setProblem((err as Error).message) }
    await refresh()
    setBusy(false)
  }
  return (
    <Page wide title="Stock" intro="Finished drinks use up stock on their own. Record everything else here.">
      <div className="mb-4 empty:hidden"><Alert>{error?.message}</Alert></div>
      {!data || !chosen ? !error && <Loading /> : (
        <div className="grid items-start gap-4 lg:grid-cols-2">
          <div className="space-y-4"><Levels items={data.ingredients} /><NoRecipe names={data.without_recipe} /></div>
          <form className="sheet space-y-4 lg:row-span-2" onSubmit={submit} aria-label="Record a stock change">
            <h2>Record a stock change</h2>
            <fieldset className="grid grid-cols-3 gap-2"><legend className="sr-only">Kind of change</legend>
              {KINDS.map(k => (
                <label key={k.kind} className="flex min-h-11 cursor-pointer items-center justify-center rounded-md border-2 border-line px-2 font-semibold has-checked:border-enamel has-checked:bg-enamel has-checked:text-white has-focus-visible:outline-3 has-focus-visible:outline-offset-2 has-focus-visible:outline-enamel">
                  <input type="radio" name="kind" className="sr-only" checked={entry.kind === k.kind} onChange={() => edit({ kind: k.kind })} />{k.title}
                </label>))}
            </fieldset>
            <label className="block"><span className="mb-1 block font-semibold">Ingredient</span>
              <select className="field" value={chosen.id} onChange={e => edit({ ingredient: Number(e.target.value) })}>
                {data.ingredients.map(i => <option key={i.id} value={i.id}>{i.name}</option>)}
              </select></label>
            <label className="block"><span className="mb-1 block font-semibold">{kind.label} ({chosen.unit})</span>
              <input className="field" type="number" inputMode="numeric" required step={1} min={entry.kind === 'count' ? 0 : 1} max={1000000}
                value={entry.amount} onChange={e => edit({ amount: e.target.value })} /></label>
            <label className="block"><span className="mb-1 block font-semibold">Note (optional)</span>
              <input className="field" maxLength={120} autoComplete="off" value={entry.note} onChange={e => edit({ note: e.target.value })} /></label>
            <Alert>{problem}</Alert>
            <p role="status" className="font-semibold text-leaf empty:hidden">{saved}</p>
            <button className="btn w-full" disabled={busy}>{kind.button}</button>
          </form>
          <StockActivity stock={data} />
        </div>
      )}
    </Page>
  )
}
