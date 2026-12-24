import type { Profile } from '../../types/account'
import type { RequestLimits } from '../../types/agent'
import type { DishResult } from '../../types/catalog'
import { allergenLabel, dietLabel } from '../../utils/food'
import { formatInr } from '../../utils/format'

/**
 * Things to say to the genie. `dishes` come from a search that the server has
 * already limited to the user's city, diet, allergies and budget, so nothing
 * is suggested that could not be ordered.
 */
export function suggestionsFor(profile: Profile | null, dishes: DishResult[]): string[] {
  const picks: DishResult[] = []
  for (const dish of dishes) {
    const alike = picks.some(
      (pick) => pick.base_name === dish.base_name || pick.restaurant_id === dish.restaurant_id,
    )
    if (!alike && picks.length < 2) picks.push(dish)
  }
  const cheap = formatInr(Math.min(profile?.default_budget ?? 300, 300))
  const meal = profile?.diet ? `${dietLabel(profile.diet).toLowerCase()} meal` : 'meal'
  return [
    ...picks.map((dish) => `Order one ${dish.name} from ${dish.restaurant.name}`),
    `Something spicy under ${cheap}`,
    `A ${meal} for two that arrives within 45 minutes`,
  ]
}

/** The limits the user gave in this chat, in words. */
export function limitWords(limits: RequestLimits): string[] {
  return [
    ...(limits.max_total ? [`up to ${formatInr(limits.max_total)} in total`] : []),
    ...(limits.max_eta_minutes ? [`within ${limits.max_eta_minutes} min`] : []),
    ...(limits.diet ? [dietLabel(limits.diet).toLowerCase()] : []),
    ...(limits.allergens ?? []).map((allergen) => `no ${allergenLabel(allergen)}`),
  ]
}
