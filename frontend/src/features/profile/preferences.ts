import type { Diet, Profile } from '../../types/account'
import { fieldErrors } from '../../utils/errors'
import { TRACKED_ALLERGENS } from '../../utils/food'

/** Food preferences as the form holds them. Sign-up and the profile page share it. */
export interface Preferences {
  diet: Diet | ''
  allergens: string[]
  /** Allergies that menus do not declare, as typed: "fish, sesame". */
  otherAllergens: string
  budget: string
}

export const NO_PREFERENCES: Preferences = {
  diet: '',
  allergens: [],
  otherAllergens: '',
  budget: '',
}

export function preferencesOf(profile: Profile): Preferences {
  return {
    diet: profile.diet ?? '',
    allergens: profile.allergens,
    otherAllergens: profile.untracked_allergens.join(', '),
    budget: profile.default_budget === null ? '' : String(profile.default_budget),
  }
}

/** The whole list for the API: the chosen ones first, then the typed words. */
export function allergenWords({ allergens, otherAllergens }: Preferences): string[] {
  const typed = otherAllergens
    .split(/[,;\n]/)
    .map((word) => word.trim())
    .filter(Boolean)
  return [...allergens, ...typed]
}

export function budgetValue({ budget }: Preferences): number | null {
  return budget === '' ? null : Number(budget)
}

/** The server names an unknown word by its position in the list; show the word itself. */
export function allergenError(error: unknown, preferences: Preferences): string | undefined {
  const message = Object.entries(fieldErrors(error)).find(([field]) =>
    field.startsWith('allergens'),
  )?.[1]
  const positions = /at position ([\d, ]+)/.exec(message ?? '')?.[1]
  if (!positions) return message
  const words = allergenWords(preferences)
  const unknown = positions.split(',').map((position) => `“${words[Number(position)]}”`)
  return `We do not know ${unknown.join(' or ')}. Please check the spelling, or choose from: ${TRACKED_ALLERGENS.join(', ').replaceAll('_', ' ')}.`
}
