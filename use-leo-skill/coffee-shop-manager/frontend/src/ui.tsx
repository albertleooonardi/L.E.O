import { useEffect, type ReactNode } from 'react'
import type { Drink, Order, Status } from './api'

/** One mug is one drink. It fills with coffee when the drink is ready. */
export function Mug({ full, className = 'w-14' }: { full: boolean; className?: string }) {
  return (
    <svg viewBox="0 0 60 52" className={className} aria-hidden="true">
      <path d="M43 18h5a7 7 0 0 1 7 7v4a7 7 0 0 1-7 7h-5" fill="none" stroke="#1d3c8f" strokeWidth="4" />
      <path d="M6 6h38v32a9 9 0 0 1-9 9H15a9 9 0 0 1-9-9z" fill="#fff" />
      <svg x="6" y="6" width="38" height="41" viewBox="0 0 38 41">
        <g className="mug-coffee" style={{ transform: `translateY(${full ? 0 : 41}px)` }}>
          <path d="M0 6h38v26a9 9 0 0 1-9 9H9a9 9 0 0 1-9-9z" fill="#5a3018" />
        </g>
      </svg>
      <path d="M6 6h38v32a9 9 0 0 1-9 9H15a9 9 0 0 1-9-9z" fill="none" stroke="#1d3c8f" strokeWidth="2.5" />
      <path d="M4 6h42" stroke="#1d3c8f" strokeWidth="5" strokeLinecap="round" />
    </svg>
  )
}

export function Mugs({ drinks }: { drinks: Drink[] }) {
  return (
    <ul className="flex flex-wrap gap-x-5 gap-y-4">
      {drinks.map(d => (
        <li key={d.id} className="w-20 text-sm leading-tight">
          <Mug full={!!d.ready_at} />
          <span className="mt-1.5 block font-semibold">{d.name}</span>
          <span className={d.ready_at ? 'text-leaf font-semibold' : 'text-dim'}>{d.ready_at ? 'Ready' : 'Waiting'}</span>
        </li>
      ))}
    </ul>
  )
}

export const STATUS: Record<Status, string> = {
  awaiting_payment: 'Awaiting payment', paid: 'Paid', ready: 'Ready', closed: 'Closed',
}
const TONE: Record<Status, string> = {
  awaiting_payment: 'bg-butter text-ink', paid: 'bg-enamel text-white',
  ready: 'bg-leaf text-white', closed: 'bg-mist text-dim',
}
export const StatusTag = ({ status }: { status: Status }) => (
  <span className={`inline-block shrink-0 whitespace-nowrap rounded-full px-3 py-0.5 text-sm font-semibold ${TONE[status]}`}>{STATUS[status]}</span>
)

export const place = (o: Order) =>
  o.kind === 'table' ? o.table_label! : o.kind === 'pickup' ? 'Pickup' : 'Walk-in'

export const Alert = ({ children }: { children: ReactNode }) => children
  ? <p role="alert" className="rounded-md border-2 border-alarm bg-white px-4 py-3 font-semibold text-alarm">{children}</p>
  : null

export function Page({ title, intro, aside, wide, children }: {
  title: string; intro?: ReactNode; aside?: ReactNode; wide?: boolean; children?: ReactNode
}) {
  useEffect(() => { document.title = `${title} | Tin Cup` }, [title])
  return (
    <main className={`mx-auto w-full px-4 py-7 sm:px-6 ${wide ? 'max-w-7xl' : 'max-w-3xl'}`}>
      <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1>{title}</h1>
          {intro && <div className="mt-1.5 max-w-prose text-dim">{intro}</div>}
        </div>
        {aside}
      </div>
      {children}
    </main>
  )
}

export const Loading = () => <p className="text-dim" role="status">Loading…</p>
