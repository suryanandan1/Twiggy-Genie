/**
 * Runs `action` once per key: asking again with the same key returns the same
 * promise. For actions that must not run twice, even when React (in
 * development) runs an effect twice.
 */
export function singleFlight<Result>(action: () => Promise<Result>) {
  let last: { key: string; result: Promise<Result> } | null = null
  return (key: string): Promise<Result> => {
    if (last?.key !== key) last = { key, result: action() }
    return last.result
  }
}
