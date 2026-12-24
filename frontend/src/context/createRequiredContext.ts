import { createContext, use } from 'react'

/**
 * A React context plus the hook that reads it. The hook throws a clear error
 * when the provider is missing, so components never deal with `null`.
 */
export function createRequiredContext<Value>(name: string) {
  const Context = createContext<Value | null>(null)
  function useRequiredContext(): Value {
    const value = use(Context)
    if (value === null) throw new Error(`${name} is used outside of its provider`)
    return value
  }
  return [Context, useRequiredContext] as const
}
