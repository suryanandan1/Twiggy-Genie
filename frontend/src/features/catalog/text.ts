import type { Availability, RestaurantBrief } from '../../types/catalog'
import { allergenLabel } from '../../utils/food'
import { formatIstTime } from '../../utils/format'

export function availabilityText(availability: Availability): string {
  if (availability.accepting_orders) {
    return availability.closes_at
      ? `Open until ${formatIstTime(availability.closes_at)}`
      : 'Open now'
  }
  if (availability.status === 'closed_by_restaurant') return 'Not taking orders'
  return availability.opens_next_at
    ? `Closed, opens at ${formatIstTime(availability.opens_next_at)}`
    : 'Closed now'
}

/** "Contains dairy, gluten". Unknown is said clearly: it is never shown as "none". */
export function allergenText(allergens: string[] | null): string {
  if (allergens === null) return 'Allergens not declared'
  if (allergens.length === 0) return 'No declared allergens'
  return `Contains ${allergens.map(allergenLabel).join(', ')}`
}

/** "South Indian · ₹₹₹ · 2.1 km" */
export function restaurantFacts(restaurant: RestaurantBrief): string {
  const { distance_km: distance } = restaurant.delivery
  return [
    restaurant.cuisine,
    '₹'.repeat(restaurant.price_band),
    distance === null ? restaurant.city : `${distance.toFixed(1)} km`,
  ].join(' · ')
}
