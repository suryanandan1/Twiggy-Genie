import { type ReactNode, useCallback, useMemo, useState } from 'react'

import { fetchProfile, updateProfile } from '../api/profile'
import { useResource } from '../hooks/useResource'
import type { Profile, ProfileUpdate } from '../types/account'
import { useAuth } from './auth'
import { ProfileContext } from './profile'

export default function ProfileProvider({ children }: { children: ReactNode }) {
  const { user } = useAuth()
  const { data, error, reload } = useResource(user ? 'profile' : null, fetchProfile)
  const [saved, setSaved] = useState<Profile | null>(null)

  const save = useCallback(async (changes: ProfileUpdate) => {
    const profile = await updateProfile(changes)
    setSaved(profile)
    return profile
  }, [])

  const value = useMemo(
    () => ({ profile: saved ?? data ?? null, error, reload, save }),
    [saved, data, error, reload, save],
  )
  return <ProfileContext value={value}>{children}</ProfileContext>
}
