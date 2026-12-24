import { createRequiredContext } from './createRequiredContext'

export interface NoticeOptions {
  severity?: 'success' | 'info' | 'warning' | 'error'
  /** One link, e.g. {label: "View cart", to: "/cart"}. */
  action?: { label: string; to: string }
}

export type Notify = (message: string, options?: NoticeOptions) => void

export const [NotificationContext, useNotify] = createRequiredContext<Notify>('useNotify')
