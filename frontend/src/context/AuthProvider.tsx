import { type ReactNode, useEffect, useMemo, useSyncExternalStore } from 'react'

import * as authApi from '../api/auth'
import { endSession, getSessionSnapshot, startSession, subscribeToSession } from '../api/session'
import { type Auth, AuthContext } from './auth'

/** Gives components the session kept in api/session.ts, and the ways to change it. */
export default function AuthProvider({ children }: { children: ReactNode }) {
  const { session, ended } = useSyncExternalStore(subscribeToSession, getSessionSnapshot)

  // The server refuses an expired token anyway. This says so at the right
  // moment instead of at the next click.
  useEffect(() => {
    if (!session) return
    const timer = setTimeout(() => endSession('expired'), session.expiresAt - Date.now())
    return () => clearTimeout(timer)
  }, [session])

  const auth = useMemo<Auth>(
    () => ({
      user: session?.user ?? null,
      ended,
      login: async (input) => startSession(await authApi.login(input)),
      register: async (input) => startSession(await authApi.register(input)),
      logout: async () => {
        try {
          await authApi.logout()
        } catch {
          // Expired already, or the server is unreachable: this device forgets the token anyway.
        }
        endSession('logged_out')
      },
    }),
    [session, ended],
  )
  return <AuthContext value={auth}>{children}</AuthContext>
}
