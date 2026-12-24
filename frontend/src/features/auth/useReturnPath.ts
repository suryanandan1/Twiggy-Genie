import { type Path, useLocation } from 'react-router'

/** Where to go after logging in: the page that asked for it, or the start page. */
export function useReturnPath(): Path | string {
  const state = useLocation().state as { from?: Path } | null
  return state?.from ?? '/'
}
