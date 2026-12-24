import { useRef, useState } from 'react'

/**
 * Run an action for a form or button: one at a time (a double click does
 * nothing), with `busy` for the button and `error` for the message.
 */
export function useSubmit<Args extends unknown[]>(action: (...args: Args) => Promise<unknown>) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const running = useRef(false)

  async function submit(...args: Args): Promise<void> {
    if (running.current) return
    running.current = true
    setBusy(true)
    setError(null)
    try {
      await action(...args)
    } catch (cause) {
      setError(cause)
    } finally {
      running.current = false
      setBusy(false)
    }
  }
  return { busy, error, submit }
}
