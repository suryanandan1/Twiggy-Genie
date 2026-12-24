import type {
  City,
  Cuisine,
  DishResult,
  MenuPage,
  Page,
  RestaurantResult,
  VegType,
} from '../types/catalog'
import { apiRequest, queryString } from './client'

/** Filters the server checks against ONE dish at a time. Names are the API's own. */
export interface DishFilters {
  q?: string
  diet?: string
  veg_type?: VegType
  max_price?: number
  min_dish_rating?: number
  min_spice?: number
  max_spice?: number
  exclude_allergens?: string[]
  max_eta_minutes?: number
  sort?: string
  limit?: number
  offset?: number
}

export interface SearchFilters extends DishFilters {
  city?: string
  cuisine?: string
  min_restaurant_rating?: number
  include_closed?: boolean
}

export function fetchCities(signal?: AbortSignal): Promise<{ items: City[] }> {
  return apiRequest('/api/cities', { signal })
}

export function fetchCuisines(
  city: string | undefined,
  signal?: AbortSignal,
): Promise<{ items: Cuisine[] }> {
  return apiRequest(`/api/cuisines${queryString({ city })}`, { signal })
}

export function searchRestaurants(
  filters: SearchFilters,
  signal?: AbortSignal,
): Promise<Page<RestaurantResult>> {
  return apiRequest(`/api/restaurants${queryString({ ...filters })}`, { signal })
}

export function searchDishes(
  filters: SearchFilters,
  signal?: AbortSignal,
): Promise<Page<DishResult>> {
  return apiRequest(`/api/dishes${queryString({ ...filters })}`, { signal })
}

export function fetchMenu(
  restaurantId: string,
  filters: DishFilters & { include_unsuitable?: boolean; include_unavailable?: boolean },
  signal?: AbortSignal,
): Promise<MenuPage> {
  const id = encodeURIComponent(restaurantId)
  return apiRequest(`/api/restaurants/${id}/menu${queryString({ ...filters })}`, { signal })
}
