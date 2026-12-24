import type { Account, TokenResponse } from '../types/account'

/**
 * Who is logged in. A small store outside React, because two very different
 * parts need it: the API client (adds the token to requests) and the
 * components (through AuthProvider).
 *
 * The token is saved in localStorage so that a reload or a second tab stays
 * logged in. What that means for security: docs/DECISIONS.md, D-063.
 */
export interface Session {
  token: string
  /** Milliseconds since 1970, from the server's `expires_in`. */
  expiresAt: number
  user: Account
}

/** Why there is no session: the login page explains an expired one. */
export type EndReason = 'expired' | 'logged_out'

export interface SessionSnapshot {
  session: Session | null
  ended: EndReason | null
}

const STORAGE_KEY = 'twiggy.session'
const listeners = new Set<() => void>()
let snapshot: SessionSnapshot = load()

function load(): SessionSnapshot {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? 'null') as Session | null
    if (typeof saved?.token !== 'string' || typeof saved.user?.id !== 'string') {
      return { session: null, ended: null }
    }
    if (saved.expiresAt <= Date.now()) return { session: null, ended: 'expired' }
    return { session: saved, ended: null }
  } catch {
    return { session: null, ended: null } // storage blocked, or not our JSON
  }
}

function publish(next: SessionSnapshot): void {
  snapshot = next
  for (const listener of listeners) listener()
}

export function getSessionSnapshot(): SessionSnapshot {
  return snapshot
}

export function getToken(): string | null {
  return snapshot.session?.token ?? null
}

export function startSession(response: TokenResponse): void {
  const session: Session = {
    token: response.access_token,
    expiresAt: Date.now() + response.expires_in * 1000,
    user: response.user,
  }
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(session))
  } catch {
    // Storage is blocked: the session then lives only until the page is closed.
  }
  publish({ session, ended: null })
}

export function endSession(reason: EndReason): void {
  try {
    localStorage.removeItem(STORAGE_KEY)
  } catch {
    // Nothing was saved, so there is nothing to remove.
  }
  publish({ session: null, ended: reason })
}

/** For React's useSyncExternalStore. Also follows logins and logouts in other tabs. */
export function subscribeToSession(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

window.addEventListener('storage', (event) => {
  // key is null when the whole storage was cleared.
  if (event.key !== STORAGE_KEY && event.key !== null) return
  const next = load()
  publish(next.session ? next : { session: null, ended: next.ended ?? 'logged_out' })
})
