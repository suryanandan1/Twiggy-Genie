import type { Cart } from '../types/cart'
import { apiRequest } from './client'

// Every change returns the whole cart, re-checked by the server. The key makes
// a retry safe: the server applies the same key only once (D-046).

export function fetchCart(signal?: AbortSignal): Promise<Cart> {
  return apiRequest('/api/cart', { signal })
}

export function addItem(dishId: string, quantity: number, key: string): Promise<Cart> {
  return apiRequest('/api/cart/items', {
    method: 'POST',
    body: { dish_id: dishId, quantity },
    idempotencyKey: key,
  })
}

/** Set a quantity, or replace the dish (atomically: refused means unchanged). */
export function updateItem(
  itemId: number,
  change: { quantity: number } | { dish_id: string; quantity?: number },
  key: string,
): Promise<Cart> {
  return apiRequest(`/api/cart/items/${itemId}`, {
    method: 'PATCH',
    body: change,
    idempotencyKey: key,
  })
}

export function removeItem(itemId: number, key: string): Promise<Cart> {
  return apiRequest(`/api/cart/items/${itemId}`, { method: 'DELETE', idempotencyKey: key })
}

export function clearCart(key: string): Promise<Cart> {
  return apiRequest('/api/cart', { method: 'DELETE', idempotencyKey: key })
}

/** Only after the user agreed to this amount: it replaces the budget for this cart (D-053). */
export function authorizeBudget(maxTotal: number, key: string): Promise<Cart> {
  return apiRequest('/api/cart/budget-authorization', {
    method: 'PUT',
    body: { max_total: maxTotal },
    idempotencyKey: key,
  })
}

export function revokeBudget(key: string): Promise<Cart> {
  return apiRequest('/api/cart/budget-authorization', { method: 'DELETE', idempotencyKey: key })
}
