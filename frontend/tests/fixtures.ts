import type { Account, Profile } from '../src/types/account'
import type { ConfirmationRequest, ConversationDetail, SavedMessage } from '../src/types/agent'
import type { Cart } from '../src/types/cart'
import type { Dish, DishResult, Page, RestaurantResult } from '../src/types/catalog'
import type { Order, OrderPreview, OrderStatus } from '../src/types/order'

// Invented restaurants, dishes and people in the shape of the real API. The
// types come from src/, so a wrong field does not compile. That the real
// backend sends this shape is proved by the browser tests in e2e/.

export const account: Account = {
  id: 'user-1',
  account_type: 'registered',
  email: 'asha@example.com',
  name: 'Asha',
  created_at: '2026-12-01T08:00:00Z',
}

export function makeProfile(changes: Partial<Profile> = {}): Profile {
  return {
    name: 'Asha',
    diet: 'veg',
    allergens: ['peanut'],
    untracked_allergens: [],
    city: 'Pune',
    default_budget: 800,
    default_budget_paise: 80_000,
    delivery_address: {
      label: 'City reference point',
      line1: 'Pune (no street address given)',
      line2: null,
      pincode: null,
      city: 'Pune',
      lat: 18.52,
      lng: 73.86,
      location_source: 'city_reference',
    },
    updated_at: '2026-12-01T08:00:00Z',
    ...changes,
  }
}

const kitchen = {
  id: 'R901',
  name: 'Test Kitchen',
  cuisine: 'South Indian',
  city: 'Pune',
  rating: 4.5,
  price_band: 2,
  availability: {
    is_open: true,
    within_opening_hours: true,
    accepting_orders: true,
    status: 'open' as const,
    closes_at: '2026-12-23T23:00:00+05:30',
    opens_next_at: null,
  },
  delivery: { in_your_city: true, distance_km: 2.4, travel_minutes: 8 },
}

export function makeDish(changes: Partial<Dish> = {}): Dish {
  return {
    id: 'D901',
    restaurant_id: kitchen.id,
    name: 'Masala Dosa',
    base_name: 'Masala Dosa',
    variant: null,
    price: 100,
    price_paise: 10_000,
    veg_type: 'veg',
    jain_friendly: false,
    suitable_diets: ['veg', 'eggetarian', 'nonveg'],
    spice_level: 2,
    allergens: ['dairy'],
    allergen_status: 'declared',
    prep_minutes: 15,
    rating: 4.4,
    is_available: true,
    eta_minutes: 23,
    matches: null,
    reasons: null,
    ...changes,
  }
}

export function makeRestaurant(changes: Partial<RestaurantResult> = {}): RestaurantResult {
  return {
    ...kitchen,
    opening_hours: { opens: '10:00', closes: '23:00', overnight: false },
    listing_text: { description: 'Dosas all day.', suspicious_content_removed: false },
    dish_count: 2,
    matching_dish_count: 1,
    fastest_eta_minutes: 23,
    cheapest_matching_price: 100,
    matching_dishes: [makeDish()],
    ...changes,
  }
}

export function makeDishResult(changes: Partial<Dish> = {}): DishResult {
  return { ...makeDish(changes), restaurant: kitchen }
}

export function makePage<Item>(items: Item[], changes: Partial<Page<Item>> = {}): Page<Item> {
  return {
    total: items.length,
    limit: 12,
    offset: 0,
    next_offset: null,
    applied_filters: {
      city: 'Pune',
      city_source: 'profile',
      diet: 'veg',
      excluded_allergens: ['peanut'],
      unverifiable_allergens: [],
      max_price: 800,
      opening_hours_enforced: true,
      evaluated_at: '2026-12-23T13:00:00+05:30',
    },
    items,
    ...changes,
  }
}

/** A cart with this many Masala Dosas, ₹100 each. */
export function makeCart(quantity: number, changes: Partial<Cart> = {}): Cart {
  const subtotal = quantity * 100
  const taxes = subtotal * 0.05
  const deliveryFee = quantity ? 25 : 0
  const total = subtotal + taxes + deliveryFee
  return {
    id: 'cart-1',
    version: quantity + 1,
    restaurant: quantity ? kitchen : null,
    items: quantity
      ? [
          {
            id: 7,
            dish_id: 'D901',
            name: 'Masala Dosa',
            unit_price: 100,
            quantity,
            line_total: subtotal,
            veg_type: 'veg',
            jain_friendly: false,
            suitable_diets: ['veg'],
            spice_level: 2,
            allergens: ['dairy'],
            is_available: true,
            issues: [],
          },
        ]
      : [],
    line_count: quantity ? 1 : 0,
    item_count: quantity,
    pricing: {
      subtotal,
      taxes,
      delivery_fee: deliveryFee,
      total,
      total_paise: total * 100,
      fee_policy: { tax: 'GST 5%', delivery: 'By distance' },
    },
    budget: {
      limit: 800,
      source: 'profile_default_budget',
      remaining: 800 - total,
      within_budget: total <= 800,
      authorization_expires_at: null,
    },
    eta: quantity
      ? {
          prep_minutes: 15,
          travel_minutes: 8,
          distance_km: 2.4,
          eta_minutes: 23,
          estimated_delivery_at: '2026-12-23T13:23:00+05:30',
        }
      : null,
    requires_high_value_confirmation: total > 2000,
    issues: [],
    ready_for_checkout: quantity > 0,
    evaluated_at: '2026-12-23T13:00:00+05:30',
    ...changes,
  }
}

export function makePreview(cart: Cart, changes: Partial<OrderPreview> = {}): OrderPreview {
  const high = cart.pricing.total > 2000
  return {
    confirmation_id: 'tgc_first',
    stage: high ? 'high_value_pending' : 'standard',
    expires_at: '2026-12-23T13:05:00+05:30',
    expires_in_seconds: 300,
    requires_high_value_confirmation: high,
    high_value_threshold: 2000,
    cart,
    delivery_address: { text: '12 Lake Road', city: 'Pune', location_source: 'user_provided' },
    ...changes,
  }
}

const STEPS: { status: OrderStatus; label: string; at: string }[] = [
  { status: 'placed', label: 'Order placed', at: '13:00' },
  { status: 'accepted', label: 'Accepted by the restaurant', at: '13:01' },
  { status: 'preparing', label: 'Being prepared', at: '13:02' },
  { status: 'out_for_delivery', label: 'Out for delivery', at: '13:15' },
  { status: 'delivered', label: 'Delivered', at: '13:23' },
]
const at = (time: string) => `2026-12-23T${time}:00+05:30`

/** An order that has just reached this status. */
export function makeOrder(status: OrderStatus, changes: Partial<Order> = {}): Order {
  const cart = makeCart(2)
  const reached = STEPS.findIndex((step) => step.status === status)
  const current = STEPS[reached]
  const next = STEPS[reached + 1]
  const early = status === 'placed' || status === 'accepted'
  return {
    reference: 'TG-1A2B3C4D',
    status,
    status_label: current.label,
    is_terminal: status === 'delivered',
    restaurant: { id: 'R901', name: 'Test Kitchen' },
    items: cart.items.map((item) => ({ ...item, line_number: 1 })),
    item_count: 2,
    pricing: cart.pricing,
    is_high_value: false,
    delivery: {
      address_text: '12 Lake Road',
      city: 'Pune',
      distance_km: 2.4,
      prep_minutes: 15,
      travel_minutes: 8,
      eta_minutes: 23,
      estimated_delivery_at: at('13:23'),
    },
    placed_at: at('13:00'),
    delivered_at: status === 'delivered' ? at('13:23') : null,
    cancelled_at: null,
    cancellation_reason: null,
    can_cancel: early,
    cancellable_until: early ? at('13:02') : null,
    next_status: next ? { status: next.status, label: next.label, expected_at: at(next.at) } : null,
    timeline: STEPS.slice(0, reached + 1).map((step) => ({
      status: step.status,
      label: step.label,
      note: null,
      occurred_at: at(step.at),
    })),
    evaluated_at: at(current.at),
    ...changes,
  }
}

/** The agent's order card for a cart of `makeCart`. */
export function makeConfirmation(
  cart: Cart,
  changes: Partial<ConfirmationRequest> = {},
): ConfirmationRequest {
  return {
    step: 'order',
    preview_ref: 'preview-1',
    total: cart.pricing.total,
    requires_second_approval: cart.pricing.total > 2000,
    expires_at: at('13:05'),
    restaurant: 'Test Kitchen',
    items: cart.items.map(({ name, quantity, unit_price, line_total }) => ({
      name,
      quantity,
      unit_price,
      line_total,
    })),
    subtotal: cart.pricing.subtotal,
    taxes: cart.pricing.taxes,
    delivery_fee: cart.pricing.delivery_fee,
    eta_minutes: 23,
    estimated_delivery_at: at('13:23'),
    address: '12 Lake Road',
    ...changes,
  }
}

export type Saved = Pick<SavedMessage, 'role' | 'content'> & Partial<SavedMessage>

export function makeConversation(
  messages: Saved[],
  changes: Partial<ConversationDetail> = {},
): ConversationDetail {
  return {
    id: 'chat-1',
    title: messages[0]?.content ?? null,
    state: 'shopping',
    created_at: '2026-12-23T07:30:00Z',
    updated_at: '2026-12-23T07:31:00Z',
    request_limits: {},
    confirmation_request: null,
    messages: messages.map((message, index) => ({
      sequence: index + 1,
      tool_name: null,
      tool_payload: null,
      created_at: '2026-12-23T07:30:00Z',
      ...message,
    })),
    ...changes,
  }
}
