// Previews and orders (backend/app/schemas/order.py).
import type { Cart, Pricing } from './cart'
import type { VegType } from './catalog'

export type OrderStatus =
  'placed' | 'accepted' | 'preparing' | 'out_for_delivery' | 'delivered' | 'cancelled'

export interface OrderPreview {
  /** Works once, for exactly this order. Kept in memory only, never stored. */
  confirmation_id: string
  stage: 'standard' | 'high_value_pending' | 'high_value_confirmed'
  expires_at: string
  expires_in_seconds: number
  requires_high_value_confirmation: boolean
  high_value_threshold: number
  cart: Cart
  delivery_address: { text: string; city: string; location_source: string }
}

export interface OrderItem {
  line_number: number
  dish_id: string
  name: string
  unit_price: number
  quantity: number
  line_total: number
  veg_type: VegType | null
  allergens: string[] | null
}

export interface OrderEvent {
  status: OrderStatus
  label: string
  note: string | null
  occurred_at: string
}

export interface Order {
  reference: string
  status: OrderStatus
  status_label: string
  is_terminal: boolean
  restaurant: { id: string; name: string }
  items: OrderItem[]
  item_count: number
  pricing: Pricing
  is_high_value: boolean
  delivery: {
    address_text: string
    city: string
    distance_km: number
    prep_minutes: number
    travel_minutes: number
    eta_minutes: number
    estimated_delivery_at: string
  }
  placed_at: string
  delivered_at: string | null
  cancelled_at: string | null
  cancellation_reason: string | null
  can_cancel: boolean
  cancellable_until: string | null
  next_status: { status: OrderStatus; label: string; expected_at: string } | null
  timeline: OrderEvent[]
  evaluated_at: string
}

export interface OrderSummary {
  reference: string
  status: OrderStatus
  status_label: string
  restaurant: { id: string; name: string }
  item_count: number
  total: number
  placed_at: string
  estimated_delivery_at: string
}

export interface OrderList {
  orders: OrderSummary[]
  next_offset: number | null
}
