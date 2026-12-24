import type { ApiErrorBody } from '../types/api'
import { endSession, getToken } from './session'

/**
 * Base URL of the backend. Set VITE_API_BASE_URL in frontend/.env.local
 * (see frontend/.env.example). Defaults to the local development backend.
 */
export const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000').replace(
  /\/+$/,
  '',
)

const DEFAULT_TIMEOUT_MS = 15_000

/** Every failed request becomes an ApiError, so callers handle one type. */
export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly requestId?: string
  readonly details?: unknown[]
  /** How long to wait after a 429, when the server says so. */
  readonly retryAfterSeconds?: number

  constructor(
    message: string,
    options: {
      status: number
      code: string
      requestId?: string
      details?: unknown[]
      retryAfterSeconds?: number
    },
  ) {
    super(message)
    this.name = 'ApiError'
    this.status = options.status
    this.code = options.code
    this.requestId = options.requestId
    this.details = options.details
    this.retryAfterSeconds = options.retryAfterSeconds
  }
}

export interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  body?: unknown
  /** Bearer token. Default: the logged-in user's. `null` sends none. */
  token?: string | null
  /** Lets the server recognise a retry of the same change and apply it once. */
  idempotencyKey?: string
  /** Lets the caller cancel, e.g. when a component unmounts. */
  signal?: AbortSignal
  timeoutMs?: number
  /** Error statuses whose body is a normal answer (e.g. /ready answers 503). */
  acceptStatuses?: number[]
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

function networkError(): ApiError {
  return new ApiError('Could not reach the server. Check your connection.', {
    status: 0,
    code: 'network_error',
  })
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
 * Send a request and return the raw response. Throws an ApiError when the
 * server cannot be reached or refuses. Used directly only for streams;
 * everything else goes through `apiRequest`.
 */
export async function openRequest(path: string, options: RequestOptions = {}): Promise<Response> {
  const { method = 'GET', body, idempotencyKey, signal } = options
  const token = options.token === undefined ? getToken() : options.token

  const headers: Record<string, string> = { Accept: 'application/json' }
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  if (token) headers.Authorization = `Bearer ${token}`
  if (idempotencyKey) headers['Idempotency-Key'] = idempotencyKey

  let response: Response
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      signal,
    })
  } catch (cause) {
    if (signal?.aborted) throw cause // the caller cancelled, or its timeout expired
    throw networkError()
  }
  if (response.ok || options.acceptStatuses?.includes(response.status)) return response

  const data = await readJson(response)
  // The server refused the token this session uses: expired, or logged out on
  // another device. (A wrong password is also a 401, but carries no token.)
  if (response.status === 401 && token && token === getToken()) endSession('expired')

  const retryAfter = Number(response.headers.get('Retry-After'))
  const known = isApiErrorBody(data) ? data.error : null
  throw new ApiError(known?.message ?? `Request failed with status ${response.status}.`, {
    status: response.status,
    code: known?.code ?? 'http_error',
    requestId: known?.request_id,
    details: known?.details,
    retryAfterSeconds: retryAfter > 0 ? retryAfter : undefined,
  })
}

/** Send a request and return the parsed JSON body (null when there is none). */
export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { signal, timeoutMs = DEFAULT_TIMEOUT_MS } = options

  // Abort when the caller cancels OR when the timeout expires.
  const timeoutSignal = AbortSignal.timeout(timeoutMs)
  const combined = signal ? AbortSignal.any([signal, timeoutSignal]) : timeoutSignal
  try {
    const response = await openRequest(path, { ...options, signal: combined })
    return (await readJson(response)) as T
  } catch (cause) {
    if (cause instanceof ApiError || signal?.aborted) throw cause
    if (!timeoutSignal.aborted) throw networkError() // the connection broke halfway
    throw new ApiError('The server took too long to respond.', { status: 0, code: 'timeout' })
  }
}

/** `{city: 'Pune', q: undefined}` -> `?city=Pune`. Empty values are left out. */
export function queryString(
  params: Record<string, string | number | boolean | string[] | null | undefined>,
): string {
  const query = new URLSearchParams()
  for (const [name, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === '' || value === false) continue
    if (Array.isArray(value) && value.length === 0) continue
    query.set(name, String(value)) // arrays become "peanut,dairy", which the API accepts
  }
  const text = query.toString()
  return text ? `?${text}` : ''
}
