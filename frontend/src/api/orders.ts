import type { Order, OrderList, OrderPreview } from '../types/order'
import { apiRequest, queryString } from './client'

export function previewOrder(): Promise<OrderPreview> {
  return apiRequest('/api/orders/preview', { method: 'POST', body: {} })
}

/** The second approval, above ₹2,000. It must repeat the exact amount. */
export function confirmHighValue(confirmationId: string, total: number): Promise<unknown> {
  return apiRequest('/api/orders/confirm-high-value', {
    method: 'POST',
    body: { confirmation_id: confirmationId, total },
  })
}

export function placeOrder(confirmationId: string, key: string): Promise<Order> {
  return apiRequest('/api/orders', {
    method: 'POST',
    body: { confirmation_id: confirmationId },
    idempotencyKey: key,
  })
}

export function fetchOrders(
  page: { limit: number; offset: number },
  signal?: AbortSignal,
): Promise<OrderList> {
  return apiRequest(`/api/orders${queryString(page)}`, { signal })
}

export function fetchOrder(reference: string, signal?: AbortSignal): Promise<Order> {
  return apiRequest(`/api/orders/${encodeURIComponent(reference)}`, { signal })
}

export function cancelOrder(
  reference: string,
  reason: string | undefined,
  key: string,
): Promise<Order> {
  return apiRequest(`/api/orders/${encodeURIComponent(reference)}/cancel`, {
    method: 'POST',
    body: reason ? { reason } : {},
    idempotencyKey: key,
  })
}
