import { useCallback, useEffect, useEffectEvent, useState } from 'react'

export interface Resource<Data> {
  data: Data | undefined
  /** Set when the last attempt failed. `data` may still hold an earlier answer. */
  error: unknown
  loading: boolean
  /** Ask again. The current data stays on screen meanwhile. */
  reload: () => void
}

interface Answer<Data> {
  key: string
  attempt: number
  data?: Data
  error?: unknown
}

/**
 * Load something from the server when a component appears, and again when
 * `key` changes. `key` describes the request, e.g. "menu:R001:sort=price";
 * null means "nothing to load".
 *
 * An answer to an earlier key is dropped, so a slow old request can never
 * overwrite a newer one. With `keepPrevious`, the old data stays visible while
 * the new data loads (for filters, where an empty flash would be annoying).
 */
export function useResource<Data>(
  key: string | null,
  load: (signal: AbortSignal) => Promise<Data>,
  { keepPrevious = false } = {},
): Resource<Data> {
  const [attempt, setAttempt] = useState(0)
  const [answer, setAnswer] = useState<Answer<Data> | null>(null)
  const start = useEffectEvent(load)

  useEffect(() => {
    if (key === null) return
    const controller = new AbortController()
    start(controller.signal).then(
      (data) => {
        if (!controller.signal.aborted) setAnswer({ key, attempt, data })
      },
      (error: unknown) => {
        if (controller.signal.aborted) return
        setAnswer((last) => ({
          key,
          attempt,
          data: last?.key === key ? last.data : undefined,
          error,
        }))
      },
    )
    return () => controller.abort()
  }, [key, attempt])

  const reload = useCallback(() => setAttempt((value) => value + 1), [])
  const answered = answer?.key === key && answer.attempt === attempt
  return {
    data: answer && key !== null && (answer.key === key || keepPrevious) ? answer.data : undefined,
    error: answered ? (answer.error ?? null) : null,
    loading: key !== null && !answered,
    reload,
  }
}
