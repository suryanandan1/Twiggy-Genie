import type { Cart, CartItem } from '../types/cart'
import { createRequiredContext } from './createRequiredContext'

export interface CartState {
  /** null while loading, and for visitors who are not logged in. */
  cart: Cart | null
  /** Set when the cart could not be loaded. */
  error: unknown
  /** A change is being saved: every cart button waits. */
  busy: boolean
  /** Read the cart again, e.g. after the genie changed it. */
  refresh: () => Promise<void>
  // Each change resolves to true when the server accepted it. When it refuses,
  // the provider tells the user why (or asks: raise the budget? new cart?).
  addDish: (dish: { id: string; name: string }, quantity?: number) => Promise<boolean>
  setQuantity: (item: CartItem, quantity: number) => Promise<boolean>
  replaceDish: (item: CartItem, dish: { id: string; name: string }) => Promise<boolean>
  removeItem: (item: CartItem) => Promise<boolean>
  clear: () => Promise<boolean>
  /** Ask the user to allow a higher total for this cart. `reason`: the server's message. */
  askForBudget: (reason: string) => void
  /** Back to the profile's budget for this cart. */
  revokeBudget: () => Promise<boolean>
}

export const [CartContext, useCart] = createRequiredContext<CartState>('useCart')
