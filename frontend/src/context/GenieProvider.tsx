import { type ReactNode, useEffect, useMemo, useState, useSyncExternalStore } from 'react'

import { createGenieStore } from '../features/genie/store'
import { useCart } from './cart'
import { GenieContext } from './genie'

export default function GenieProvider({ children }: { children: ReactNode }) {
  const { refresh } = useCart()
  const [store] = useState(() => createGenieStore(refresh))
  useEffect(() => store.connect(), [store])
  const state = useSyncExternalStore(store.subscribe, store.getState)
  const genie = useMemo(() => ({ ...store, ...state }), [store, state])
  return <GenieContext value={genie}>{children}</GenieContext>
}
