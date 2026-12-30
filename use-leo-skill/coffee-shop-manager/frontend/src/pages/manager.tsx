import QRCode from 'qrcode'
import { useEffect, useState } from 'react'
import { dateTime, money, plural, useLive, type Order, type Status, type Stock } from '../api'
import { Levels, NoRecipe, signed, StockActivity } from './stock'
import { Alert, Loading, Page, place, STATUS, StatusTag } from '../ui'

type Table = { id: number; label: string; qr_token: string }

function TableCode({ table }: { table: Table }) {
  const url = `${location.origin}/t/${table.qr_token}`
  const [src, setSrc] = useState('')
  useEffect(() => { void QRCode.toDataURL(url, { width: 480, margin: 2, color: { dark: '#14213d' } }).then(setSrc) }, [url])
  return (
    <li className="sheet break-inside-avoid text-center">
      <h2 className="text-2xl!">{table.label}</h2>
      {src && <img src={src} alt={`QR code for ${table.label}`} className="mx-auto w-full max-w-60" />}
      <p>Scan to order</p>
      <a className="no-print" href={url}>Open {table.label} ordering page</a>
    </li>
  )
}

export function Tables() {
  const { data, error } = useLive<Table[]>('/manager/tables')
  return (
    <Page wide title="Table codes" intro={<span className="no-print">Print these and put one on each table. Codes point to {location.origin}, so open this page at the address customers will use.</span>}
      aside={<button className="btn no-print" onClick={() => print()}>Print codes</button>}>
      <Alert>{error?.message}</Alert>
      {data ? <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">{data.map(t => <TableCode key={t.id} table={t} />)}</ul> : !error && <Loading />}
    </Page>
  )
}

type Dashboard = {
  from: string; to: string; progress: Record<Status, number>
  sales: { orders: number; cents: number }
  by_day: { day: string; orders: number; cents: number }[]
  by_item: { name: string; drinks: number; cents: number }[]
  by_cashier: { name: string; payments: number; cents: number; last_at: string }[]
  by_barista: { name: string; drinks: number; last_at: string }[]
  by_ingredient: { name: string; unit: string; received: number; drink: number; waste: number; count: number }[]
  stock: Stock
}

// Date-only strings are calendar days, so build them in local time.
const dayName = (day: string) => new Date(`${day}T00:00`).toLocaleDateString([], { weekday: 'short', month: 'short', day: 'numeric' })

function Report({ title, heads, rows, empty }: { title: string; heads: string[]; rows: (string | number)[][]; empty: string }) {
  return (
    <section className="sheet min-w-0 overflow-x-auto" aria-label={title}>
      <h2 className="mb-2">{title}</h2>
      {rows.length === 0 ? <p className="text-dim">{empty}</p> : (
        <table className="w-full">
          <thead><tr>{heads.map((h, i) => <th key={h} scope="col" className={`pb-1 font-normal text-dim ${i ? 'pl-3 text-right' : 'text-left'}`}>{h}</th>)}</tr></thead>
          <tbody>{rows.map(r => <tr key={r[0]} className="border-t border-line">{r.map((c, i) =>
            i ? <td key={i} className="py-2 pl-3 text-right tabular-nums">{c}</td> : <th key={i} scope="row" className="py-2 text-left font-semibold">{c}</th>)}</tr>)}</tbody>
        </table>)}
    </section>
  )
}

function Activity({ order: o }: { order: Order }) {
  const made = new Map<string, number>()
  o.drinks.forEach(d => { if (d.made_by) made.set(d.made_by, (made.get(d.made_by) ?? 0) + 1) })
  return (
    <ul>
      <li>Placed {dateTime(o.created_at)}</li>
      {o.paid_at && <li>Paid {dateTime(o.paid_at)}, taken by {o.paid_to}</li>}
      {[...made].map(([name, n]) => <li key={name}>{n} of {plural(o.drinks.length, 'drink')} made by {name}</li>)}
      {o.closed_at && <li>Closed {dateTime(o.closed_at)} by {o.closed_by}</li>}
    </ul>
  )
}

function OrderLog({ status }: { status: Status | null }) {
  const [limit, setLimit] = useState(5)
  const { data, error } = useLive<{ orders: Order[]; more: boolean }>(`/manager/orders?limit=${limit}${status ? `&status=${status}` : ''}`, 5000)
  if (error && !data) return <Alert>{error.message}</Alert>
  if (!data) return <Loading />
  if (data.orders.length === 0) return <p className="sheet">{status ? `No orders are ${STATUS[status].toLowerCase()}.` : 'No orders yet.'}</p>
  return (
    <>
      <ul className="sheet divide-y divide-line py-0! sm:py-0!">{data.orders.map(o => (
        <li key={o.id} aria-label={`Order ${o.id}`} className="grid gap-x-6 gap-y-2 py-4 md:grid-cols-[11rem_1fr_1.4fr_auto]">
          <div><h3 className="text-lg">Order {o.id}</h3><p className="text-dim">{place(o)}{o.customer_name && `, ${o.customer_name}`}</p></div>
          <p>{o.drinks.map(d => d.name).join(', ')}</p>
          <Activity order={o} />
          <div className="flex items-center gap-3 md:flex-col md:items-end md:gap-1"><strong className="tabular-nums">{money(o.total_cents)}</strong><StatusTag status={o.status} /></div>
        </li>))}</ul>
      {data.more && limit < 1000 && <button className="btn btn-quiet mt-4" onClick={() => setLimit(l => Math.min(1000, l + 25))}>Show older orders</button>}
    </>
  )
}

export function ManagerHome() {
  const [range, setRange] = useState({ from: '', to: '' })
  const [status, setStatus] = useState<Status | null>(null)
  const query = new URLSearchParams(Object.entries(range).filter(([, v]) => v)).toString()
  const { data: d, error } = useLive<Dashboard>(`/manager/dashboard${query && `?${query}`}`, 5000)
  const low = d?.stock.ingredients.filter(i => i.low) ?? []
  return (
    <Page wide title="Dashboard" aside={low.length > 0 && <a href="#stock" className="rounded-md bg-alarm px-4 py-2.5 font-semibold text-white">Low stock: {low.map(i => i.name).join(', ')}</a>}>
      <div className="mb-4 empty:hidden"><Alert>{error?.message}</Alert></div>
      <section aria-label="Orders" className="mb-10">
        <div className="mb-4 grid grid-cols-2 overflow-hidden rounded-lg bg-white md:grid-cols-4">
          {(Object.keys(STATUS) as Status[]).map(s => (
            <button key={s} aria-pressed={status === s} onClick={() => setStatus(status === s ? null : s)}
              className={`p-4 text-left sm:p-5 ${status === s ? 'bg-enamel text-white' : 'hover:bg-line/40'}`}>
              <span className="block font-display text-3xl font-semibold tabular-nums">{d ? d.progress[s] : '–'}</span>{STATUS[s]}
            </button>))}
        </div>
        <OrderLog key={status} status={status} />
      </section>
      {d && <section id="stock" aria-label="Stock" className="mb-10">
        <h2 className="mb-4 text-2xl!">Stock</h2>
        <div className="grid items-start gap-4 lg:grid-cols-2">
          <div className="space-y-4"><Levels items={d.stock.ingredients} /><NoRecipe names={d.stock.without_recipe} /></div>
          <StockActivity stock={d.stock} />
        </div>
      </section>}
      <section aria-label="Sales and staff">
        <div className="mb-4 flex flex-wrap items-end justify-between gap-4">
          <div><h2 className="text-2xl!">Sales and staff</h2>
            {d && <p>{money(d.sales.cents)} from {plural(d.sales.orders, 'paid order')}, {dayName(d.from)} to {dayName(d.to)}</p>}</div>
          <div className="flex gap-3">
            {(['from', 'to'] as const).map(k => <label key={k}><span className="mb-1 block font-semibold">{k === 'from' ? 'From' : 'To'}</span>
              <input type="date" className="field" value={range[k] || d?.[k] || ''} onChange={e => setRange({ from: range.from || d?.from || '', to: range.to || d?.to || '', [k]: e.target.value })} /></label>)}
          </div>
        </div>
        {d ? <div className="grid items-start gap-4 lg:grid-cols-2">
          <Report title="Sales by day" heads={['Day', 'Orders', 'Sales']} empty="No payments in these dates." rows={d.by_day.map(r => [dayName(r.day), r.orders, money(r.cents)])} />
          <Report title="Sales by drink" heads={['Drink', 'Sold', 'Sales']} empty="No payments in these dates." rows={d.by_item.map(r => [r.name, r.drinks, money(r.cents)])} />
          <Report title="Payments by cashier" heads={['Cashier', 'Payments', 'Taken', 'Latest']} empty="No payments in these dates." rows={d.by_cashier.map(r => [r.name, r.payments, money(r.cents), dateTime(r.last_at)])} />
          <Report title="Drinks made by barista" heads={['Barista', 'Drinks', 'Latest']} empty="No drinks were finished in these dates." rows={d.by_barista.map(r => [r.name, r.drinks, dateTime(r.last_at)])} />
          <div className="min-w-0 lg:col-span-2"><Report title="Stock used and received" heads={['Ingredient', 'Drinks', 'Waste', 'Received', 'Counts']} empty="No stock changes in these dates."
            rows={d.by_ingredient.map(r => [`${r.name} (${r.unit})`, ...[r.drink, r.waste, r.received, r.count].map(n => signed.format(n))])} /></div>
        </div> : !error && <Loading />}
      </section>
    </Page>
  )
}
