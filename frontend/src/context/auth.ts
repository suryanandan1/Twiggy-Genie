import type { EndReason } from '../api/session'
import type { Account, LoginInput, RegisterInput } from '../types/account'
import { createRequiredContext } from './createRequiredContext'

export interface Auth {
  /** null: nobody is logged in. */
  user: Account | null
  /** Why the last session ended, if one did. */
  ended: EndReason | null
  login: (input: LoginInput) => Promise<void>
  register: (input: RegisterInput) => Promise<void>
  logout: () => Promise<void>
}

export const [AuthContext, useAuth] = createRequiredContext<Auth>('useAuth')
