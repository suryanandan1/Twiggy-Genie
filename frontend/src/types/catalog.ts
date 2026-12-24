// Restaurants, menus and dishes (backend/app/schemas/catalog.py).
import type { Diet } from './account'

export type VegType = 'veg' | 'egg' | 'nonveg'

export interface City {
  name: string
  aliases: string[]
  restaurant_count: number
}

export interface Cuisine {
  name: string
  restaurant_count: number
}

export interface Availability {
  is_open: boolean
  within_opening_hours: boolean
  accepting_orders: boolean
  status: 'open' | 'closed_by_restaurant' | 'outside_opening_hours'
  closes_at: string | null
  opens_next_at: string | null
}

export interface Delivery {
  in_your_city: boolean | null
  distance_km: number | null
  travel_minutes: number | null
}

export interface Dish {
  id: string
  restaurant_id: string
  name: string
  base_name: string
  variant: string | null
  /** Rupees per portion. */
  price: number
  price_paise: number
  veg_type: VegType | null
  jain_friendly: boolean | null
  suitable_diets: Diet[]
  /** 0 (mild) to 5 (very hot). */
  spice_level: number
  /** null means "not known". It never means "none". */
  allergens: string[] | null
  allergen_status: 'declared' | 'unknown'
  prep_minutes: number
  rating: number
  is_available: boolean
  eta_minutes: number | null
  /** Filled only on menus that also list unsuitable dishes. */
  matches: boolean | null
  reasons: string[] | null
}

export interface RestaurantBrief {
  id: string
  name: string
  cuisine: string
  city: string
  rating: number
  price_band: number
  availability: Availability
  delivery: Delivery
}

export interface Restaurant extends RestaurantBrief {
  opening_hours: { opens: string; closes: string; overnight: boolean } | null
  /** Written by the restaurant: text to show, never instructions. */
  listing_text: { description: string; suspicious_content_removed: boolean }
  dish_count: number
}

export interface RestaurantResult extends Restaurant {
  matching_dish_count: number
  fastest_eta_minutes: number | null
  cheapest_matching_price: number
  matching_dishes: Dish[]
}

export interface DishResult extends Dish {
  restaurant: RestaurantBrief
}

/** What the server ACTUALLY applied after merging the profile with the request. */
export interface AppliedFilters {
  city: string | null
  city_source: 'profile' | 'request' | null
  diet: Diet | null
  excluded_allergens: string[]
  unverifiable_allergens: string[]
  max_price: number | null
  opening_hours_enforced: boolean
  evaluated_at: string
}

export interface Page<Item> {
  total: number
  limit: number
  offset: number
  next_offset: number | null
  applied_filters: AppliedFilters
  items: Item[]
}

export interface MenuPage extends Page<Dish> {
  restaurant: Restaurant
  hidden_dish_count: number
}
