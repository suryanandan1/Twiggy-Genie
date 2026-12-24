// Accounts and profiles (backend/app/schemas/auth.py and profile.py).

export type Diet = 'veg' | 'jain' | 'eggetarian' | 'nonveg'

export interface Account {
  id: string
  account_type: 'registered' | 'eval'
  email: string | null
  name: string | null
  created_at: string
}

export interface TokenResponse {
  access_token: string
  token_type: 'bearer'
  /** Seconds until the token expires. */
  expires_in: number
  user: Account
}

export interface LoginInput {
  email: string
  password: string
}

export interface RegisterInput {
  name: string
  email: string
  password: string
  diet?: Diet
  allergens?: string[]
  city?: string
  default_budget?: number
}

export interface Address {
  label: string
  line1: string
  line2: string | null
  pincode: string | null
  city: string
  lat: number
  lng: number
  /** city_reference: no exact location was given, so the city's centre is used. */
  location_source: 'user_provided' | 'city_reference'
}

export interface Profile {
  name: string | null
  /** null means "not set yet". It never means "eats everything". */
  diet: Diet | null
  allergens: string[]
  /** Real allergies the menu data cannot check. No dish is ever shown as safe for them. */
  untracked_allergens: string[]
  city: string | null
  default_budget: number | null
  default_budget_paise: number | null
  delivery_address: Address | null
  updated_at: string
}

export interface AddressInput {
  label?: string
  line1: string
  line2?: string | null
  pincode?: string | null
  lat?: number
  lng?: number
}

/** Send only what changes. `null` clears the budget or resets the address. */
export interface ProfileUpdate {
  name?: string
  diet?: Diet
  allergens?: string[]
  city?: string
  default_budget?: number | null
  address?: AddressInput | null
}
