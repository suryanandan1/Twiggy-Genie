import type { ApiErrorBody } from '../types/api'

/**
 * Base URL of the backend. Set VITE_API_BASE_URL in frontend/.env.local
 * (see frontend/.env.example). Defaults to the local development backend.
 */
export const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000').replace(
  /\/+$/,
  '',
)

const DEFAULT_TIMEOUT_MS = 10_000

/** Every failed request becomes an ApiError, so callers handle one type. */
export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly requestId?: string
  readonly details?: unknown[]

  constructor(
    message: string,
    options: { status: number; code: string; requestId?: string; details?: unknown[] },
  ) {
    super(message)
    this.name = 'ApiError'
    this.status = options.status
    this.code = options.code
    this.requestId = options.requestId
    this.details = options.details
  }
}

export interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  body?: unknown
  /** Bearer token; added as the Authorization header when present. */
  token?: string
  /** Lets the caller cancel, e.g. when a component unmounts. */
  signal?: AbortSignal
  timeoutMs?: number
}

function isApiErrorBody(value: unknown): value is ApiErrorBody {
  if (typeof value !== 'object' || value === null || !('error' in value)) return false
  const error = (value as { error: unknown }).error
  return (
    typeof error === 'object' &&
    error !== null &&
    typeof (error as { code?: unknown }).code === 'string' &&
    typeof (error as { message?: unknown }).message === 'string'
  )
}

async function readJson(response: Response): Promise<unknown> {
  const text = await response.text()
  if (!text) return null
  try {
    return JSON.parse(text) as unknown
  } catch {
    return null
  }
}

/**
 * Send a request to the backend and return the parsed JSON body.
 *
 * Accepts `ok` statuses listed in `acceptStatuses` too (e.g. /ready answers
 * 503 with a useful body). Throws ApiError for anything else.
 */
export async function apiRequest<T>(
  path: string,
  options: RequestOptions & { acceptStatuses?: number[] } = {},
): Promise<T> {
  const { method = 'GET', body, token, signal, timeoutMs = DEFAULT_TIMEOUT_MS } = options

  const headers: Record<string, string> = { Accept: 'application/json' }
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  if (token) headers.Authorization = `Bearer ${token}`

  // Abort when the caller cancels OR when the timeout expires.
  const timeoutSignal = AbortSignal.timeout(timeoutMs)
  const combinedSignal = signal ? AbortSignal.any([signal, timeoutSignal]) : timeoutSignal

  let response: Response
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: combinedSignal,
    })
  } catch (cause) {
    if (signal?.aborted) throw cause // the caller cancelled on purpose
    const timedOut = timeoutSignal.aborted
    throw new ApiError(
      timedOut
        ? 'The server took too long to respond.'
        : 'Could not reach the server. Check your connection.',
      { status: 0, code: timedOut ? 'timeout' : 'network_error' },
    )
  }

  const data = await readJson(response)
  if (response.ok || options.acceptStatuses?.includes(response.status)) {
    return data as T
  }

  if (isApiErrorBody(data)) {
    throw new ApiError(data.error.message, {
      status: response.status,
      code: data.error.code,
      requestId: data.error.request_id,
      details: data.error.details,
    })
  }
  throw new ApiError(`Request failed with status ${response.status}.`, {
    status: response.status,
    code: 'http_error',
  })
}
