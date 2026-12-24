// The cart (backend/app/schemas/cart.py). Every number comes from the server.
import type { Diet } from './account'
import type { RestaurantBrief, VegType } from './catalog'

export interface CartIssue {
  code: string
  message: string
  item_id: number | null
  dish_id: string | null
}

export interface CartItem {
  id: number
  dish_id: string
  name: string
  unit_price: number
  quantity: number
  line_total: number
  veg_type: VegType | null
  jain_friendly: boolean | null
  suitable_diets: Diet[]
  spice_level: number
  allergens: string[] | null
  is_available: boolean
  /** Codes of this line's problems, if any. */
  issues: string[]
}

export interface Pricing {
  subtotal: number
  taxes: number
  delivery_fee: number
  total: number
  total_paise: number
}

export interface CartBudget {
  limit: number | null
  source: 'profile_default_budget' | 'order_budget_authorization' | null
  remaining: number | null
  within_budget: boolean | null
  authorization_expires_at: string | null
}

export interface CartEta {
  prep_minutes: number
  travel_minutes: number
  distance_km: number
  eta_minutes: number
  estimated_delivery_at: string
}

export interface Cart {
  id: string
  /** Goes up by 1 on every change. */
  version: number
  restaurant: RestaurantBrief | null
  items: CartItem[]
  line_count: number
  item_count: number
  pricing: Pricing & { fee_policy: { tax: string; delivery: string } }
  budget: CartBudget
  eta: CartEta | null
  requires_high_value_confirmation: boolean
  issues: CartIssue[]
  ready_for_checkout: boolean
  evaluated_at: string
}
