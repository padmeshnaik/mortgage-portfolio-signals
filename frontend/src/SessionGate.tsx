import { useEffect, useState, type ReactNode } from 'react'
import { useQuery, useMutation } from '@tanstack/react-query'
import { LogOut } from 'lucide-react'
import { currentRole, readSession, signOut } from './api'

export function StartupStatus() {
  const [slow, setSlow] = useState(false)
  useEffect(() => {
    const timer = setTimeout(() => setSlow(true), 4000)
    return () => clearTimeout(timer)
  }, [])
  return (
    <section className="mx-auto my-16 max-w-lg rounded-xl border border-slate-200 bg-white p-6 text-slate-900 shadow-sm">
      <div className="mb-4 flex items-center gap-3 font-semibold">
        <img src="/mortgage-portfolio-signals.svg" width="30" height="30" alt="" />
        Mortgage Portfolio Signals
      </div>
      <p role="status" aria-live="polite" className="text-sm leading-6 text-slate-700">
        {slow
          ? 'Starting the synthetic demo. After a period of inactivity this can take about a minute. This page will update automatically.'
          : 'Loading the synthetic workspace…'}
      </p>
      <div aria-hidden="true" className="mt-5 space-y-3 motion-safe:animate-pulse">
        <div className="h-2 w-2/3 rounded bg-slate-200" />
        <div className="h-2 rounded bg-slate-100" />
        <div className="h-2 w-4/5 rounded bg-slate-100" />
      </div>
    </section>
  )
}

export function SessionGate({ children }: { children: ReactNode }) {
  const session = useQuery({
    queryKey: ['session'],
    queryFn: ({ signal }) => readSession(signal),
    staleTime: (query) => (query.state.data?.private === false ? Infinity : 0),
    retry: false,
    refetchInterval: (query) => (query.state.data?.private ? 60000 : false),
  })
  if (session.isPending) return <StartupStatus />
  if (session.error)
    return (
      <div className="panel notice m-8" role="alert">
        The workspace is temporarily unavailable. Please try again.
        <button className="text-link" onClick={() => session.refetch()}>
          Retry
        </button>
      </div>
    )
  if (session.data.private && !session.data.role)
    return (
      <div className="grid min-h-screen place-items-center p-6">
        <section className="panel max-w-md p-8">
          <h1>Mortgage Portfolio Signals</h1>
          <p className="subtitle my-5">
            Sign in with your organization to access your private workspace.
          </p>
          <a className="action" href="/api/auth/login">
            Sign in
          </a>
        </section>
      </div>
    )
  return children
}
export function SessionControls() {
  const logout = useMutation({ mutationFn: signOut, retry: false })
  const role = currentRole()
  if (!role) return null
  return (
    <>
      <p className="overline">Private · {role}</p>
      <button disabled={logout.isPending} onClick={() => logout.mutate()}>
        <LogOut />
        Sign out
      </button>
      {logout.error && <p role="alert">Sign out failed. Please retry.</p>}
    </>
  )
}
