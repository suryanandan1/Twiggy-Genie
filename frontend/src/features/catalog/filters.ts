import type { SearchFilters } from '../../api/catalog'

/**
 * The search filters live in the page's address (?q=dosa&max_price=300), not
 * in component state. So a search can be reloaded, bookmarked and shared, and
 * the browser's Back button undoes a filter.
 */
export interface Filters {
  view: 'restaurants' | 'dishes'
  q: string
  city: string
  cuisine: string
  diet: string
  allergens: string[]
  minSpice: number
  maxSpice: number
  /** null means "any". */
  maxPrice: number | null
  minRating: number | null
  maxEta: number | null
  includeClosed: boolean
  sort: string
  page: number
}

export const MAX_SPICE = 5
export const PAGE_SIZE = { restaurants: 12, dishes: 20 }

export const SORTS = {
  restaurants: [
    { value: 'recommended', label: 'Recommended' },
    { value: 'rating', label: 'Rating' },
    { value: 'eta', label: 'Fastest delivery' },
    { value: 'price', label: 'Lowest price' },
  ],
  dishes: [
    { value: 'recommended', label: 'Recommended' },
    { value: 'rating', label: 'Rating' },
    { value: 'eta', label: 'Fastest delivery' },
    { value: 'price', label: 'Price: low to high' },
    { value: 'price_desc', label: 'Price: high to low' },
  ],
}

/** A number from the address, or null when it is missing or out of range. */
function numberIn(params: URLSearchParams, name: string, min: number, max: number): number | null {
  const text = params.get(name)
  const value = Number(text)
  return text && value >= min && value <= max ? value : null
}

/** Anyone can type anything into the address bar, so odd values fall back to "any". */
export function readFilters(params: URLSearchParams): Filters {
  const view = params.get('view') === 'dishes' ? 'dishes' : 'restaurants'
  const sort = params.get('sort') ?? ''
  const minSpice = Math.round(numberIn(params, 'min_spice', 0, MAX_SPICE) ?? 0)
  return {
    view,
    q: (params.get('q') ?? '').slice(0, 100),
    city: params.get('city') ?? '',
    cuisine: params.get('cuisine') ?? '',
    diet: params.get('diet') ?? '',
    allergens: (params.get('exclude_allergens') ?? '').split(',').filter(Boolean),
    minSpice,
    maxSpice: Math.max(
      minSpice,
      Math.round(numberIn(params, 'max_spice', 0, MAX_SPICE) ?? MAX_SPICE),
    ),
    maxPrice: numberIn(params, 'max_price', 1, 100_000),
    minRating: numberIn(params, 'min_rating', 0, 5),
    maxEta: numberIn(params, 'max_eta_minutes', 1, 600),
    includeClosed: params.get('include_closed') === 'true',
    sort: SORTS[view].some((option) => option.value === sort) ? sort : 'recommended',
    page: Math.round(numberIn(params, 'page', 1, 500) ?? 1),
  }
}

/** The filters as an address. Anything left at its default is not written. */
export function writeFilters(filters: Filters): URLSearchParams {
  const params = new URLSearchParams()
  const set = (name: string, value: string | number | null, unset: string | number | null = '') => {
    if (value !== null && value !== unset) params.set(name, String(value))
  }
  set('view', filters.view, 'restaurants')
  set('q', filters.q)
  set('city', filters.city)
  set('cuisine', filters.cuisine)
  set('diet', filters.diet)
  set('exclude_allergens', filters.allergens.join(','))
  set('min_spice', filters.minSpice, 0)
  set('max_spice', filters.maxSpice, MAX_SPICE)
  set('max_price', filters.maxPrice)
  set('min_rating', filters.minRating)
  set('max_eta_minutes', filters.maxEta)
  set('include_closed', filters.includeClosed ? 'true' : '')
  set('sort', filters.sort, 'recommended')
  set('page', filters.page, 1)
  return params
}

/** The filters as the API wants them. "Rating" means the thing being listed. */
export function toApiFilters(filters: Filters): SearchFilters {
  const limit = PAGE_SIZE[filters.view]
  return {
    q: filters.q,
    city: filters.city,
    cuisine: filters.cuisine,
    diet: filters.diet,
    exclude_allergens: filters.allergens,
    min_spice: filters.minSpice || undefined,
    max_spice: filters.maxSpice < MAX_SPICE ? filters.maxSpice : undefined,
    max_price: filters.maxPrice ?? undefined,
    max_eta_minutes: filters.maxEta ?? undefined,
    include_closed: filters.includeClosed,
    sort: filters.sort,
    limit,
    offset: (filters.page - 1) * limit || undefined,
    ...(filters.view === 'dishes'
      ? { min_dish_rating: filters.minRating ?? undefined }
      : { min_restaurant_rating: filters.minRating ?? undefined }),
  }
}

/** How many filters the user set in the panel (for the button on phones). */
export function countActive(filters: Filters): number {
  return [
    filters.diet,
    filters.allergens.length,
    filters.minSpice > 0 || filters.maxSpice < MAX_SPICE,
    filters.maxPrice,
    filters.minRating,
    filters.maxEta,
    filters.includeClosed,
  ].filter(Boolean).length
}

/** Everything in the panel back to "any"; the search words, city and cuisine stay. */
export const CLEARED: Partial<Filters> = {
  diet: '',
  allergens: [],
  minSpice: 0,
  maxSpice: MAX_SPICE,
  maxPrice: null,
  minRating: null,
  maxEta: null,
  includeClosed: false,
}
