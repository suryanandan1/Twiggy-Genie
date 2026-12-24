import type { Profile } from '../types/account'
import { allergenLabel, dietLabel } from './food'
import { formatInr } from './format'

/** The rules the server applies for this user, in words: ["vegetarian", "no peanut", …]. */
export function profileRules(profile: Profile): string[] {
  const allergens = [...profile.allergens, ...profile.untracked_allergens]
  return [
    profile.diet ? dietLabel(profile.diet) : 'any diet',
    ...allergens.map((allergen) => `no ${allergenLabel(allergen)}`),
    ...(profile.default_budget === null ? [] : [`up to ${formatInr(profile.default_budget)}`]),
    ...(profile.city ? [`delivery to ${profile.city}`] : []),
  ]
}
