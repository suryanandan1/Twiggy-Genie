import { beforeEach, describe, expect, it, vi } from 'vitest'

import { account } from '../fixtures'
import { fakeBackend, refusal } from '../helpers'

const login = { access_token: 'token-1', token_type: 'bearer' as const, expires_in: 3600 }

/** The modules as after a page reload: only localStorage is left. */
async function reloadPage() {
  vi.resetModules()
  const session = await import('../../src/api/session')
  const client = await import('../../src/api/client')
  return { ...session, ...client }
}

beforeEach(() => localStorage.clear())

describe('the login session', () => {
  it('survives a reload and is sent with every request', async () => {
    const backend = fakeBackend({ 'GET /api/cart': {} })
    const before = await reloadPage()
    before.startSession({ ...login, user: account })

    const after = await reloadPage()
    await after.apiRequest('/api/cart')

    expect(after.getSessionSnapshot().session?.user.name).toBe('Asha')
    expect(backend.sent('GET /api/cart')[0].token).toBe('token-1')
  })

  it('is over when the token has expired', async () => {
    const before = await reloadPage()
    before.startSession({ ...login, expires_in: -1, user: account })

    const after = await reloadPage()
    expect(after.getSessionSnapshot()).toEqual({ session: null, ended: 'expired' })
  })

  it('ignores rubbish in the storage', async () => {
    for (const rubbish of ['{', '42', '{"token": 5}', '{"token": "x", "user": {}}']) {
      localStorage.setItem('twiggy.session', rubbish)
      expect((await reloadPage()).getToken()).toBeNull()
    }
  })

  it('ends when the server refuses its token', async () => {
    fakeBackend({ 'GET /api/cart': refusal(401, 'invalid_token', 'Log in again.') })
    const app = await reloadPage()
    app.startSession({ ...login, user: account })

    await expect(app.apiRequest('/api/cart')).rejects.toMatchObject({ status: 401 })

    expect(app.getSessionSnapshot()).toEqual({ session: null, ended: 'expired' })
    expect(localStorage.getItem('twiggy.session')).toBeNull()
  })

  it('is not ended by a late answer to the token before it', async () => {
    const app = await reloadPage()
    fakeBackend({
      'GET /api/cart': () => {
        // Meanwhile the user has logged in again.
        app.startSession({ ...login, access_token: 'token-2', user: account })
        return refusal(401, 'invalid_token', 'Log in again.')
      },
    })
    app.startSession({ ...login, user: account })

    await expect(app.apiRequest('/api/cart')).rejects.toMatchObject({ status: 401 })

    expect(app.getToken()).toBe('token-2')
  })

  it('follows a logout in another tab', async () => {
    const app = await reloadPage()
    app.startSession({ ...login, user: account })
    const listener = vi.fn()
    app.subscribeToSession(listener)

    localStorage.removeItem('twiggy.session')
    window.dispatchEvent(new StorageEvent('storage', { key: 'twiggy.session' }))

    expect(app.getToken()).toBeNull()
    expect(listener).toHaveBeenCalled()
  })
})
