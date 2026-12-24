import type { Profile, ProfileUpdate } from '../types/account'
import { createRequiredContext } from './createRequiredContext'

export interface ProfileState {
  /** null while loading, and for visitors who are not logged in. */
  profile: Profile | null
  error: unknown
  reload: () => void
  /** Saves the changes and returns the profile as the server stored it. */
  save: (changes: ProfileUpdate) => Promise<Profile>
}

export const [ProfileContext, useProfile] = createRequiredContext<ProfileState>('useProfile')
