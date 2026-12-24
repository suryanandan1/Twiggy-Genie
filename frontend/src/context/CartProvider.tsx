import Typography from '@mui/material/Typography'
import { type ReactNode, useCallback, useEffect, useMemo, useRef, useState } from 'react'

import * as cartApi from '../api/cart'
import ConfirmDialog from '../components/ConfirmDialog'
import BudgetDialog from '../features/cart/BudgetDialog'
import type { Cart } from '../types/cart'
import { errorCode, errorMessage } from '../utils/errors'
import { useAuth } from './auth'
import { CartContext, type CartState } from './cart'
import { useNotify } from './notifications'

/** One change to the cart. `key` lets the server recognise a retry. */
type CartChange = (key: string) => Promise<Cart>

/** A refusal the user can solve with one decision; then the change is tried again. */
interface Question {
  about: 'budget' | 'other_restaurant'
  message: string
  /** The refused change, to be tried again. */
  change?: CartChange
  success?: string
}

const WORTH_ONE_RETRY = new Set(['network_error', 'timeout', 'cart_conflict'])

/**
 * The one copy of the cart in the browser. The server owns the cart: every
 * change is sent there and the cart it returns is what the user sees.
 */
export default function CartProvider({ children }: { children: ReactNode }) {
  const { user } = useAuth()
  const notify = useNotify()
  const [cart, setCart] = useState<Cart | null>(null)
  const [error, setError] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)
  const [question, setQuestion] = useState<Question | null>(null)
  const changing = useRef(false)
  const lastStarted = useRef(0)
  const lastShown = useRef(0)

  /** Show a cart, unless a request that started later has already answered. */
  const show = useCallback((ticket: number, next: Cart) => {
    if (ticket < lastShown.current) return
    lastShown.current = ticket
    setCart(next)
    setError(null)
  }, [])

  const refresh = useCallback(() => {
    const ticket = ++lastStarted.current
    return cartApi.fetchCart().then((next) => show(ticket, next), setError)
  }, [show])

  // Load the cart after login, and again whenever the user comes back to this
  // tab: another tab or an AI client may have changed it.
  useEffect(() => {
    if (!user) return
    void refresh()
    const onReturn = () => {
      if (document.visibilityState === 'visible' && !changing.current) void refresh()
    }
    document.addEventListener('visibilitychange', onReturn)
    return () => document.removeEventListener('visibilitychange', onReturn)
  }, [user, refresh])

  /**
   * Save one change at a time. A second click while the first is being saved
   * does nothing. Returns null for such a click.
   */
  const save = useCallback(
    async (change: CartChange): Promise<Cart | null> => {
      if (changing.current) return null
      changing.current = true // set at once; `busy` only reaches the buttons with the next render
      setBusy(true)
      const ticket = ++lastStarted.current
      const key = crypto.randomUUID()
      try {
        const next = await change(key).catch((cause: unknown) => {
          // The answer may have been lost after the server applied the change.
          // The same key makes the retry safe: it is never applied twice.
          if (WORTH_ONE_RETRY.has(errorCode(cause) ?? '')) return change(key)
          throw cause
        })
        show(ticket, next)
        return next
      } finally {
        changing.current = false
        setBusy(false)
      }
    },
    [show],
  )

  /** Save a change, and explain or ask when the server refuses it. */
  const attempt = useCallback(
    async (change: CartChange, success?: string): Promise<boolean> => {
      try {
        const next = await save(change)
        if (next && success) {
          notify(success, { action: { label: 'View cart', to: '/cart' } })
        }
        return next !== null
      } catch (cause) {
        const code = errorCode(cause)
        const message = errorMessage(cause)
        if (code === 'budget_exceeded') {
          setQuestion({ about: 'budget', message, change, success })
        } else if (code === 'cart_has_other_restaurant') {
          setQuestion({ about: 'other_restaurant', message, change, success })
        } else {
          notify(message, {
            severity: 'error',
            action:
              code === 'delivery_address_required'
                ? { label: 'Set address', to: '/profile/address' }
                : undefined,
          })
          void refresh() // what is on screen may be out of date
        }
        return false
      }
    },
    [save, notify, refresh],
  )

  const state = useMemo<CartState>(
    () => ({
      cart,
      error,
      busy,
      refresh,
      addDish: (dish, quantity = 1) =>
        attempt((key) => cartApi.addItem(dish.id, quantity, key), `Added ${dish.name}`),
      setQuantity: (item, quantity) =>
        attempt((key) => cartApi.updateItem(item.id, { quantity }, key)),
      replaceDish: (item, dish) =>
        attempt((key) => cartApi.updateItem(item.id, { dish_id: dish.id }, key)),
      removeItem: (item) => attempt((key) => cartApi.removeItem(item.id, key)),
      clear: () => attempt((key) => cartApi.clearCart(key)),
      askForBudget: (reason) => setQuestion({ about: 'budget', message: reason }),
      revokeBudget: () => attempt((key) => cartApi.revokeBudget(key)),
    }),
    [cart, error, busy, refresh, attempt],
  )

  /** The user solved the question: do `first`, then try the refused change again. */
  async function solve(asked: Question, first: CartChange) {
    const solved = await attempt(first)
    setQuestion(null)
    if (solved && asked.change) await attempt(asked.change, asked.success)
  }

  return (
    <CartContext value={state}>
      {children}
      {question?.about === 'budget' ? (
        <BudgetDialog
          // A second refusal names another total: start again with that one.
          key={question.message}
          message={question.message}
          busy={busy}
          onCancel={() => setQuestion(null)}
          onAllow={(maxTotal) =>
            void solve(question, (key) => cartApi.authorizeBudget(maxTotal, key))
          }
        />
      ) : null}
      {question?.about === 'other_restaurant' ? (
        <ConfirmDialog
          title="Start a new cart?"
          confirmLabel="Empty cart and add this"
          cancelLabel="Keep my cart"
          busy={busy}
          onCancel={() => setQuestion(null)}
          onConfirm={() => void solve(question, cartApi.clearCart)}
        >
          <Typography>
            Your cart has dishes from {cart?.restaurant?.name ?? 'another restaurant'}. One order
            comes from one restaurant, so adding this dish means emptying the cart first.
          </Typography>
        </ConfirmDialog>
      ) : null}
    </CartContext>
  )
}
