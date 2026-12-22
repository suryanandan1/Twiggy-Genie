import { useCallback, useEffect, useState } from 'react'

import { ApiError } from '../api/client'
import { fetchHealth, fetchReadiness } from '../api/health'
import type { CheckStatus } from '../types/api'

export type BackendStatus =
  | { kind: 'checking' }
  | { kind: 'ready'; version: string; checkedAt: Date }
  | { kind: 'degraded'; version: string; checks: Record<string, CheckStatus>; checkedAt: Date }
  | { kind: 'offline'; message: string; checkedAt: Date }

/**
 * Asks the backend whether it is alive (/health) and able to serve requests
 * (/ready). Call `recheck()` to ask again.
 */
export function useBackendStatus(): { status: BackendStatus; recheck: () => void } {
  const [status, setStatus] = useState<BackendStatus>({ kind: 'checking' })
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    // Cancel the in-flight request if the component unmounts or re-checks.
    const controller = new AbortController()

    async function check(): Promise<void> {
      try {
        const [health, readiness] = await Promise.all([
          fetchHealth(controller.signal),
          fetchReadiness(controller.signal),
        ])
        const checkedAt = new Date()
        setStatus(
          readiness.status === 'ready'
            ? { kind: 'ready', version: health.version, checkedAt }
            : { kind: 'degraded', version: health.version, checks: readiness.checks, checkedAt },
        )
      } catch (error) {
        if (controller.signal.aborted) return
        setStatus({
          kind: 'offline',
          message: error instanceof ApiError ? error.message : 'Unexpected error.',
          checkedAt: new Date(),
        })
      }
    }

    void check()
    return () => controller.abort()
  }, [attempt])

  const recheck = useCallback(() => {
    setStatus({ kind: 'checking' })
    setAttempt((value) => value + 1)
  }, [])

  return { status, recheck }
}
