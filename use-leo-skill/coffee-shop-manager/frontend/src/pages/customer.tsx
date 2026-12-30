import { useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { api, dateTime, money, plural, useLive, type MenuItem, type Order, type User } from '../api'
import { OrderBuilder } from '../OrderBuilder'
import { HOME, jobOf, useSession } from '../session'
import { Alert, Loading, Mug, Mugs, Page, place, StatusTag } from '../ui'

export function Welcome() {
  const { user } = useSession()
  const { data: menu } = useLive<MenuItem[]>('/menu')
  return (
    <Page title="Coffee, brought to your table" intro="Scan the code on your table to order. You don't need an account.">
      <div className="sheet mb-7 flex items-center gap-5">
        <Mug full className="w-20 shrink-0" />
        <div>
          <h2>Not here yet?</h2>
          <p className="mb-3 text-dim">Members can order ahead and pick up at the counter.</p>
          <div className="flex flex-wrap gap-3">
            {user
              ? <Link className="btn" to={HOME[jobOf(user)]}>{user.role === 'member' ? 'Order for pickup' : 'Go to your screen'}</Link>
              : <><Link className="btn" to="/join">Become a member</Link><Link className="btn btn-quiet" to="/sign-in">Sign in</Link></>}
          </div>
        </div>
      </div>
      <h2 className="mb-2">Menu</h2>
      <ul className="sheet grid gap-x-10 sm:grid-cols-2">
        {menu?.map(m => <li key={m.id} className="flex justify-between py-1.5"><span>{m.name}</span><span className="tabular-nums">{money(m.price_cents)}</span></li>)}
      </ul>
    </Page>
  )
}

export function TableOrder() {
  const { token } = useParams()
  const navigate = useNavigate()
  const { user } = useSession()
  const [name, setName] = useState('')
  const { data: table, error } = useLive<{ label: string }>(`/tables/${token}`)
  if (error) return <Page title="We can't open this table"><Alert>{error.message}</Alert></Page>
  if (!table) return <Page title="Your table"><Loading /></Page>
  return (
    <Page title={table.label} intro="Choose your drinks, then pay at the counter. We'll bring them to you.">
      <OrderBuilder submitLabel="Place order" onSubmit={async items => {
        const { tracking_token } = await api<{ tracking_token: string }>('/table-orders', { table_token: token, customer_name: name, items })
        navigate(`/track/${tracking_token}`)
      }}>
        {user?.role !== 'member' && (
          <label className="block"><span className="mb-1 block font-semibold">Your name (optional)</span>
            <input className="field" value={name} maxLength={60} autoComplete="given-name" onChange={e => setName(e.target.value)} /></label>
        )}
      </OrderBuilder>
    </Page>
  )
}

export function Pickup() {
  const navigate = useNavigate()
  return (
    <Page title="Order for pickup" intro="Pay at the counter when you arrive. We start making your drinks once you've paid.">
      <OrderBuilder submitLabel="Place order" onSubmit={async items => {
        const order = await api<Order>('/pickup-orders', { items })
        navigate(`/orders/${order.id}`)
      }} />
    </Page>
  )
}

function nextStep(o: Order): [string, string] {
  const made = o.drinks.filter(d => d.ready_at).length
  switch (o.status) {
    case 'awaiting_payment': return ['Pay at the counter', `Tell the cashier it's order ${o.id}. We start making your drinks once you've paid.`]
    case 'paid': return ['Making your drinks', `${made} of ${plural(o.drinks.length, 'drink')} ready.`]
    case 'ready': return ['Your order is ready', o.kind === 'table' ? `Coming to ${o.table_label}.` : 'Pick it up at the counter.']
    case 'closed': return ['Order complete', 'Thanks for coming by.']
  }
}

function OrderProgress({ order }: { order: Order }) {
  const [headline, detail] = nextStep(order)
  return (
    <div className="sheet">
      <div className="mb-6 flex flex-wrap items-start justify-between gap-3" aria-live="polite">
        <div><h2 className="text-2xl!">{headline}</h2><p className="text-dim">{detail}</p></div>
        <StatusTag status={order.status} />
      </div>
      <Mugs drinks={order.drinks} />
      <dl className="mt-6 grid gap-x-10 gap-y-1 border-t border-line pt-4 sm:grid-cols-2">
        {[['Total', money(order.total_cents)], ['Placed', dateTime(order.created_at)], ['For', place(order)],
          ['Paid', order.paid_at ? dateTime(order.paid_at) : 'Not yet']].map(([k, v]) =>
          <div key={k} className="flex justify-between"><dt className="text-dim">{k}</dt><dd className="font-semibold tabular-nums">{v}</dd></div>)}
      </dl>
    </div>
  )
}

function LiveOrder({ path }: { path: string }) {
  const { data: order, error } = useLive<Order>(path, 3000)
  if (error && (!order || error.status)) return <Page title="We can't open this order"><Alert>{error.message}</Alert></Page>
  if (!order) return <Page title="Your order"><Loading /></Page>
  return (
    <Page title={`Order ${order.id}`} intro="This page updates by itself.">
      {error && <div className="mb-4"><Alert>{error.message}</Alert></div>}
      <OrderProgress order={order} />
    </Page>
  )
}

export function Track() {
  const { token } = useParams()
  const { user } = useSession()
  return (
    <>
      <LiveOrder path={`/track/${token}`} />
      {!user && <p className="mx-auto max-w-3xl px-4 pb-8 text-dim sm:px-6">
        Keep this link to come back to your order. Anyone with the link can see it. <Link to="/join">Become a member</Link> to order ahead next time.
      </p>}
    </>
  )
}

export const MyOrder = () => <LiveOrder path={`/my/orders/${useParams().id}`} />

export function MyOrders() {
  const { data: orders, error } = useLive<Order[]>('/my/orders', 5000)
  return (
    <Page title="Your orders" aside={<Link className="btn" to="/pickup">Order for pickup</Link>}>
      {error && <div className="mb-4"><Alert>{error.message}</Alert></div>}
      {!orders ? !error && <Loading /> : orders.length === 0
        ? <p className="sheet">No orders yet. Your pickup orders will show here.</p>
        : <ul className="space-y-3">{orders.map(o => (
            <li key={o.id}><Link to={`/orders/${o.id}`} className="sheet flex flex-wrap items-center justify-between gap-3 no-underline hover:bg-white/60">
              <span><strong className="font-display text-lg">Order {o.id}</strong>
                <span className="block text-dim">{dateTime(o.created_at)}, {plural(o.drinks.length, 'drink')}, {money(o.total_cents)}</span></span>
              <StatusTag status={o.status} />
            </Link></li>))}</ul>}
    </Page>
  )
}

function AccountForm({ join }: { join: boolean }) {
  const { user, setUser } = useSession()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const [problem, setProblem] = useState('')
  const [busy, setBusy] = useState(false)
  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    setBusy(true); setProblem('')
    try {
      const signedIn = await api<User>(join ? '/auth/register' : '/auth/sign-in', Object.fromEntries(new FormData(e.currentTarget)))
      const next = params.get('next')
      setUser(signedIn)
      // Only follow paths inside this app.
      navigate(next && /^\/[^/\\]/.test(next) ? next : HOME[jobOf(signedIn)], { replace: true })
    } catch (err) { setProblem((err as Error).message); setBusy(false) }
  }
  return (
    <Page title={join ? 'Become a member' : 'Sign in'} intro={join ? 'Order ahead for pickup and see your past orders.' : 'For members and staff.'}>
      <form className="sheet max-w-md space-y-4" onSubmit={submit}>
        <Alert>{problem}</Alert>
        {user && !busy && <p>You're signed in as {user.name}. Continuing switches accounts.</p>}
        {join && <label className="block"><span className="mb-1 block font-semibold">Name</span><input className="field" name="name" required maxLength={60} autoComplete="name" /></label>}
        <label className="block"><span className="mb-1 block font-semibold">Email</span><input className="field" name="email" type="email" required autoComplete="email" /></label>
        <label className="block"><span className="mb-1 block font-semibold">Password</span>
          <input className="field" name="password" type="password" required minLength={join ? 8 : undefined} maxLength={128} autoComplete={join ? 'new-password' : 'current-password'} />
          {join && <span className="mt-1 block text-sm text-dim">At least 8 characters.</span>}</label>
        <button className="btn w-full" disabled={busy}>{join ? 'Create account' : 'Sign in'}</button>
        <p>{join ? <>Already a member? <Link to="/sign-in">Sign in</Link></> : <>New here? <Link to="/join">Become a member</Link></>}</p>
      </form>
    </Page>
  )
}
export const Join = () => <AccountForm key="join" join />
export const SignIn = () => <AccountForm key="sign-in" join={false} />
