import type { Profile, ProfileUpdate } from '../types/account'
import { apiRequest } from './client'

export function fetchProfile(signal?: AbortSignal): Promise<Profile> {
  return apiRequest('/api/profile', { signal })
}

export function updateProfile(changes: ProfileUpdate): Promise<Profile> {
  return apiRequest('/api/profile', { method: 'PATCH', body: changes })
}
