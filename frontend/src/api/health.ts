import type { HealthResponse, ReadinessResponse } from '../types/api'
import { apiRequest } from './client'

export function fetchHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return apiRequest<HealthResponse>('/health', { signal })
}

/** /ready answers 503 with a normal body when the database is down. */
export function fetchReadiness(signal?: AbortSignal): Promise<ReadinessResponse> {
  return apiRequest<ReadinessResponse>('/ready', { signal, acceptStatuses: [503] })
}
