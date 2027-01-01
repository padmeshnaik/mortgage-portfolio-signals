import type { ReactNode } from 'react'
import { useQuery, useMutation } from '@tanstack/react-query'
import { LogOut } from 'lucide-react'
import { currentRole, readSession, signOut } from './api'

export function SessionGate({ children }: { children: ReactNode }) {
  const session = useQuery({
    queryKey: ['session'],
    queryFn: readSession,
    staleTime: 0,
    retry: false,
    refetchInterval: (query) => (query.state.data?.private ? 60000 : false),
  })
  if (session.isPending)
    return (
      <p className="p-8" role="status">
        Checking access to Mortgage Portfolio Signals…
      </p>
    )
  if (session.error)
    return (
      <div className="panel notice m-8" role="alert">
        Mortgage Portfolio Signals access check failed.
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
