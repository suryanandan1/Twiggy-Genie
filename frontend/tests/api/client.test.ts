import { describe, expect, it } from 'vitest'

import { API_BASE_URL, ApiError, apiRequest } from '../../src/api/client'
import { jsonResponse, mockFetch } from '../helpers'

describe('apiRequest', () => {
  it('returns the parsed JSON body on success', async () => {
    mockFetch(async () => jsonResponse({ status: 'ok' }))

    await expect(apiRequest('/health')).resolves.toEqual({ status: 'ok' })
  })

  it('sends the bearer token and a JSON body', async () => {
    const fetchMock = mockFetch(async () => jsonResponse({ created: true }, 201))

    await apiRequest('/api/things', { method: 'POST', body: { name: 'dosa' }, token: 'abc' })

    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe(`${API_BASE_URL}/api/things`)
    expect(init?.method).toBe('POST')
    expect(init?.body).toBe(JSON.stringify({ name: 'dosa' }))
    expect(init?.headers).toMatchObject({
      Authorization: 'Bearer abc',
      'Content-Type': 'application/json',
    })
  })

  it('turns the backend error format into an ApiError', async () => {
    mockFetch(async () =>
      jsonResponse(
        { error: { code: 'restaurant_closed', message: 'Closed now.', request_id: 'req-1' } },
        409,
      ),
    )

    const error = await apiRequest('/api/x').catch((caught: unknown) => caught)

    expect(error).toBeInstanceOf(ApiError)
    expect(error).toMatchObject({
      status: 409,
      code: 'restaurant_closed',
      message: 'Closed now.',
      requestId: 'req-1',
    })
  })

  it('returns the body for explicitly accepted error statuses', async () => {
    mockFetch(async () => jsonResponse({ status: 'not_ready' }, 503))

    await expect(apiRequest('/ready', { acceptStatuses: [503] })).resolves.toEqual({
      status: 'not_ready',
    })
  })

  it('reports a network failure as network_error', async () => {
    mockFetch(async () => {
      throw new TypeError('Failed to fetch')
    })

    await expect(apiRequest('/health')).rejects.toMatchObject({ code: 'network_error', status: 0 })
  })

  it('reports a slow server as timeout', async () => {
    mockFetch(
      (_url, init) =>
        new Promise((_resolve, reject) => {
          init?.signal?.addEventListener('abort', () => reject(new DOMException('', 'AbortError')))
        }),
    )

    await expect(apiRequest('/health', { timeoutMs: 20 })).rejects.toMatchObject({
      code: 'timeout',
    })
  })

  it('handles error responses that are not JSON', async () => {
    mockFetch(async () => new Response('<html>Bad gateway</html>', { status: 502 }))

    await expect(apiRequest('/health')).rejects.toMatchObject({ code: 'http_error', status: 502 })
  })
})
