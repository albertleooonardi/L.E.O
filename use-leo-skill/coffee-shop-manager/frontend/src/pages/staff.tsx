import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api, money, plural, time, useLive, type Order } from '../api'
import { OrderBuilder } from '../OrderBuilder'
import { Alert, Loading, Mug, Page, place } from '../ui'

/** Runs one action per order or drink at a time, then refreshes the list. */
function useAction(refresh: () => Promise<void>) {
  const [busy, setBusy] = useState<number[]>([])
  const [problem, setProblem] = useState('')
  const [problemId, setProblemId] = useState(0)
  const act = async (id: number, path: string) => {
    setBusy(b => [...b, id]); setProblem('')
    try { await api(path, undefined, 'POST') } catch (e) { setProblem((e as Error).message); setProblemId(id) }
    await refresh()
    setBusy(b => b.filter(x => x !== id))
  }
  return { busy, problem, problemId, act }
}

function OrderHead({ order }: { order: Order }) {
  return (
    <div className="flex items-baseline justify-between gap-3">
      <h3 className="text-xl">Order {order.id}<span className="block font-sans text-base font-semibold">{place(order)}{order.customer_name && `, ${order.customer_name}`}</span></h3>
      <span className="shrink-0 text-dim tabular-nums">{time(order.paid_at ?? order.created_at)}</span>
    </div>
  )
}

function countNames(o: Order): [string, number][] {
  const counts = new Map<string, number>()
  o.drinks.forEach(d => counts.set(d.name, (counts.get(d.name) ?? 0) + 1))
  return [...counts]
}

export function Cashier() {
  const { data, error, refresh } = useLive<Order[]>('/cashier/orders', 3000)
  const { busy, problem, act } = useAction(refresh)
  const columns = [
    { status: 'awaiting_payment', title: 'Take payment', empty: 'No orders are waiting to pay.' },
    { status: 'ready', title: 'Hand over and close', empty: 'No orders are ready yet.' },
    { status: 'paid', title: 'Being made', empty: 'The barista has nothing to make.' },
  ] as const
  return (
    <Page wide title="Orders" aside={<Link className="btn" to="/cashier/new">New walk-in order</Link>}>
      <div className="mb-4 empty:hidden"><Alert>{problem || error?.message}</Alert></div>
      {!data ? !error && <Loading /> : (
        <div className="grid items-start gap-x-6 gap-y-8 lg:grid-cols-3">
          {columns.map(({ status, title, empty }) => {
            const orders = data.filter(o => o.status === status)
            return (
              <section key={status} aria-label={title}>
                <h2 className="mb-3">{title} ({orders.length})</h2>
                {orders.length === 0 && <p className="text-dim">{empty}</p>}
                <ul className="space-y-3">{orders.map(o => (
                  <li key={o.id} className="sheet" aria-label={`Order ${o.id}`}>
                    <OrderHead order={o} />
                    <ul className="my-3">{countNames(o).map(([name, n]) => <li key={name}>{n} × {name}</li>)}</ul>
                    {status === 'awaiting_payment' && <button className="btn w-full" disabled={busy.includes(o.id)} onClick={() => act(o.id, `/cashier/orders/${o.id}/payment`)}>Record {money(o.total_cents)} payment</button>}
                    {status === 'ready' && <button className="btn w-full" disabled={busy.includes(o.id)} onClick={() => act(o.id, `/cashier/orders/${o.id}/close`)}>Close order</button>}
                    {status === 'paid' && <p className="font-semibold text-dim">{o.drinks.filter(d => d.ready_at).length} of {plural(o.drinks.length, 'drink')} ready</p>}
                  </li>))}</ul>
              </section>
            )
          })}
        </div>
      )}
    </Page>
  )
}

export function WalkIn() {
  const navigate = useNavigate()
  const [name, setName] = useState('')
  return (
    <Page title="New walk-in order" intro={<Link to="/cashier">Back to orders</Link>}>
      <OrderBuilder submitLabel="Create order" onSubmit={async items => {
        await api('/cashier/orders', { items, customer_name: name })
        navigate('/cashier')
      }}>
        <label className="block"><span className="mb-1 block font-semibold">Customer name (optional)</span>
          <input className="field" value={name} maxLength={60} autoComplete="off" onChange={e => setName(e.target.value)} /></label>
      </OrderBuilder>
    </Page>
  )
}

export function Barista() {
  const { data, error, refresh } = useLive<Order[]>('/barista/queue', 3000)
  const { busy, problem, problemId, act } = useAction(refresh)
  const left = data?.reduce((n, o) => n + o.drinks.filter(d => !d.ready_at).length, 0)
  return (
    <Page wide title={left ? `${plural(left, 'drink')} to make` : 'Drinks to make'} intro="Paid orders, oldest first.">
      <div className="mb-4 empty:hidden"><Alert>{error?.message}</Alert></div>
      {!data ? !error && <Loading /> : data.length === 0
        ? <p className="sheet">All caught up. New orders show here as soon as they're paid.</p>
        : <ul className="grid items-start gap-4 md:grid-cols-2 xl:grid-cols-3">{data.map(o => (
            <li key={o.id} className="sheet" aria-label={`Order ${o.id}`}>
              <OrderHead order={o} />
              <ul className="mt-3 divide-y divide-line border-t border-line">{o.drinks.map(d => (
                <li key={d.id} className="flex flex-wrap items-center gap-3 py-3">
                  <Mug full={!!d.ready_at} className="w-11 shrink-0" />
                  <span className="flex-1 font-display text-lg font-semibold">{d.name}</span>
                  {d.ready_at ? <span className="font-semibold text-leaf">Ready</span>
                    : <button className="btn" disabled={busy.includes(d.id)} onClick={() => act(d.id, `/barista/drinks/${d.id}/ready`)}>Mark ready</button>}
                  {problem && problemId === d.id && !d.ready_at && !error && <div className="w-full"><Alert>{problem}</Alert></div>}
                </li>))}</ul>
            </li>))}</ul>}
    </Page>
  )
}
