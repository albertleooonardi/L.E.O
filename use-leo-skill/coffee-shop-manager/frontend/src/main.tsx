import '@fontsource-variable/atkinson-hyperlegible-next'
import '@fontsource-variable/gabarito'
import './index.css'
import { StrictMode, type ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Link, NavLink, Route, Routes, useNavigate } from 'react-router-dom'
import { api } from './api'
import { Join, MyOrder, MyOrders, Pickup, SignIn, TableOrder, Track, Welcome } from './pages/customer'
import { ManagerHome, Tables } from './pages/manager'
import { Barista, Cashier, WalkIn } from './pages/staff'
import { BaristaStock } from './pages/stock'
import { jobOf, Only, SessionProvider, useSession, type Job } from './session'
import { Page } from './ui'

const NAV: Record<Job, [string, string][]> = {
  member: [['/pickup', 'Order'], ['/orders', 'Your orders']],
  cashier: [['/cashier', 'Orders'], ['/cashier/new', 'New walk-in']],
  barista: [['/barista', 'Drinks'], ['/barista/stock', 'Stock']],
  manager: [['/manager', 'Dashboard'], ['/manager/tables', 'Table codes']],
}

function Header() {
  const { user, setUser } = useSession()
  const navigate = useNavigate()
  const signOut = async () => {
    try { await api('/auth/sign-out', undefined, 'POST') } catch { return }
    setUser(null); navigate('/')
  }
  return (
    <header className="no-print bg-enamel text-white">
      <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-x-6 gap-y-1 px-4 py-2.5 sm:px-6">
        <Link to="/" className="font-display text-2xl font-bold no-underline">Tin Cup</Link>
        <nav className="flex gap-5">
          {user && NAV[jobOf(user)].map(([to, label]) => (
            <NavLink key={to} to={to} end className={({ isActive }) => `py-2 ${isActive ? 'font-semibold underline decoration-2' : 'no-underline hover:underline'}`}>{label}</NavLink>
          ))}
        </nav>
        <div className="ml-auto flex items-center gap-4">
          {user ? <><span className="max-sm:hidden">{user.name}</span><button className="min-h-11 underline underline-offset-3" onClick={signOut}>Sign out</button></>
            : <Link to="/sign-in" className="py-2.5">Sign in</Link>}
        </div>
      </div>
    </header>
  )
}

const only = (job: Job, page: ReactNode) => <Only job={job}>{page}</Only>

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <SessionProvider>
        <Header />
        <Routes>
          <Route path="/" element={<Welcome />} />
          <Route path="/t/:token" element={<TableOrder />} />
          <Route path="/track/:token" element={<Track />} />
          <Route path="/join" element={<Join />} />
          <Route path="/sign-in" element={<SignIn />} />
          <Route path="/pickup" element={only('member', <Pickup />)} />
          <Route path="/orders" element={only('member', <MyOrders />)} />
          <Route path="/orders/:id" element={only('member', <MyOrder />)} />
          <Route path="/cashier" element={only('cashier', <Cashier />)} />
          <Route path="/cashier/new" element={only('cashier', <WalkIn />)} />
          <Route path="/barista" element={only('barista', <Barista />)} />
          <Route path="/barista/stock" element={only('barista', <BaristaStock />)} />
          <Route path="/manager" element={only('manager', <ManagerHome />)} />
          <Route path="/manager/tables" element={only('manager', <Tables />)} />
          <Route path="*" element={<Page title="Page not found" intro={<Link to="/">Go to the start page</Link>} />} />
        </Routes>
      </SessionProvider>
    </BrowserRouter>
  </StrictMode>,
)
