import type { LoginInput, RegisterInput, TokenResponse } from '../types/account'
import { apiRequest } from './client'

// token: null, because a leftover token must not decide what happens to a new login.
export function register(input: RegisterInput): Promise<TokenResponse> {
  return apiRequest('/api/auth/register', { method: 'POST', body: input, token: null })
}

export function login(input: LoginInput): Promise<TokenResponse> {
  return apiRequest('/api/auth/login', { method: 'POST', body: input, token: null })
}

/** Ends every session of this user, on all devices. */
export function logout(): Promise<void> {
  return apiRequest('/api/auth/logout', { method: 'POST' })
}
