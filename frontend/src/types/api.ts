// Shapes shared by every endpoint. Keep these in sync with backend/app/schemas.

/** One problem with one input, e.g. {field: "body.email", message: "…"}. */
export interface FieldErrorDetail {
  field: string
  message: string
  type: string
}

export interface ApiErrorBody {
  error: {
    code: string
    message: string
    details?: unknown[]
    request_id?: string
  }
}

export interface HealthResponse {
  status: 'ok'
  service: string
  version: string
}

export type CheckStatus = 'ok' | 'unavailable'

export interface ReadinessResponse {
  status: 'ready' | 'not_ready'
  checks: Record<string, CheckStatus>
}
