import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import { api, type User } from './api'
import { Alert, Page } from './ui'

type Session = { user: User | null; setUser: (u: User | null) => void }
const Context = createContext<Session>({ user: null, setUser: () => {} })
export const useSession = () => useContext(Context)

export function SessionProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [state, setState] = useState<'loading' | 'ready' | string>('loading')
  useEffect(() => {
    api<User | null>('/me').then(u => { setUser(u); setState('ready') }, e => setState(e.message))
  }, [])
  if (state === 'loading') return null
  if (state !== 'ready') return <Page title="Tin Cup"><Alert>{state}</Alert></Page>
  return <Context.Provider value={{ user, setUser }}>{children}</Context.Provider>
}

export type Job = 'manager' | 'cashier' | 'barista' | 'member'
export const jobOf = (u: User): Job => u.role === 'staff' ? u.assignment! : u.role
export const HOME: Record<Job, string> = {
  manager: '/manager', cashier: '/cashier', barista: '/barista', member: '/pickup',
}

/** Sends people to the right screen. The server makes the actual access decision. */
export function Only({ job, children }: { job: Job; children: ReactNode }) {
  const { user } = useSession()
  const { pathname } = useLocation()
  if (!user) return <Navigate to={`/sign-in?next=${encodeURIComponent(pathname)}`} replace />
  if (jobOf(user) !== job) return <Navigate to={HOME[jobOf(user)]} replace />
  return children
}
