import type { Diet } from '../types/account'
import type { VegType } from '../types/catalog'

/** The four diets, strictest first: each one also allows what the ones above it allow. */
export const DIETS: { value: Diet; label: string; description: string }[] = [
  { value: 'jain', label: 'Jain', description: 'Only dishes marked Jain-friendly' },
  { value: 'veg', label: 'Vegetarian', description: 'No meat, fish or egg' },
  { value: 'eggetarian', label: 'Eggetarian', description: 'Vegetarian, plus egg' },
  { value: 'nonveg', label: 'Non-vegetarian', description: 'Everything on the menu' },
]

export function dietLabel(diet: string): string {
  return DIETS.find((option) => option.value === diet)?.label ?? diet
}

/** Diets a search may ask for: a request can never loosen the saved profile. */
export function dietsAllowedBy(profileDiet: Diet | null | undefined): typeof DIETS {
  const last = DIETS.findIndex((option) => option.value === profileDiet)
  return last === -1 ? DIETS : DIETS.slice(0, last + 1)
}

/** The allergens the menus declare. Any other word goes to the backend as typed. */
export const TRACKED_ALLERGENS = [
  'dairy',
  'egg',
  'gluten',
  'peanut',
  'shellfish',
  'soy',
  'tree_nut',
] as const

/** "tree_nut" -> "tree nut" */
export function allergenLabel(allergen: string): string {
  return allergen.replaceAll('_', ' ')
}

export const VEG_TYPE_LABELS: Record<VegType, string> = {
  veg: 'Veg',
  egg: 'Contains egg',
  nonveg: 'Non-veg',
}

const REASONS: Record<string, string> = {
  unavailable: 'Not available right now',
  diet: 'Does not fit your diet',
  veg_type: 'Not the type you picked',
  allergens_unknown: 'Allergens not declared',
  price: 'Above your price limit',
  spice_too_low: 'Milder than you asked for',
  spice_too_high: 'Spicier than you asked for',
  dish_rating: 'Rated lower than you asked for',
  eta: 'Takes longer than you asked for',
  eta_unknown: 'Delivery time unknown',
  name: 'Does not match your search',
}

/** Why a dish does not suit the user, from the backend's reason code. */
export function reasonText(reason: string): string {
  const [kind, allergen] = reason.split(':')
  if (kind === 'allergen') return `Contains ${allergenLabel(allergen)}`
  if (kind === 'allergen_unverifiable') return `Cannot be checked for ${allergenLabel(allergen)}`
  return REASONS[reason] ?? 'Does not match your filters'
}
