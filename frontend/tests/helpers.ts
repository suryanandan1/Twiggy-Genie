import { expect, onTestFinished, vi } from 'vitest'

import type { AgentEvent } from '../src/types/agent'

/** Build a real fetch Response holding a JSON body. */
export function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

/** A refusal in the backend's error format. */
export function refusal(status: number, code: string, message: string, details?: unknown[]) {
  return jsonResponse({ error: { code, message, details, request_id: 'req-1' } }, status)
}

/** Replace the global fetch with a mock for the current test. */
export function mockFetch(implementation: (url: string, init?: RequestInit) => Promise<Response>) {
  const fetchMock = vi.fn(implementation)
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

/** One request that the app sent. */
export interface Call {
  route: string
  /** What stood in the place of ":id". */
  id: string
  query: Record<string, string>
  body: Record<string, unknown> | undefined
  token: string | undefined
  idempotencyKey: string | undefined
}

/**
 * A stand-in for the server: answers by "METHOD /path", where ":id" matches
 * anything. An answer is a body, a Response, or a function `(call: Call) => …`
 * that makes one of them. A request without an answer fails the test, so a page
 * can never ask for something that nobody noticed.
 */
export function fakeBackend(answers: Record<string, unknown>) {
  const calls: Call[] = []
  const unexpected: string[] = []
  const routes = { ...answers }

  mockFetch(async (address, init) => {
    const url = new URL(address)
    const headers = new Headers(init?.headers)
    const method = init?.method ?? 'GET'
    let id = ''
    const route = Object.keys(routes).find((candidate) => {
      const pattern = candidate.replace(':id', '([^/]+)')
      const match = new RegExp(`^${pattern}$`).exec(`${method} ${url.pathname}`)
      if (match) id = match[1] ?? ''
      return match !== null
    })
    if (route === undefined) {
      unexpected.push(`${method} ${url.pathname}`)
      return refusal(500, 'internal_error', 'No answer in this test')
    }
    const call: Call = {
      route,
      id,
      query: Object.fromEntries(url.searchParams),
      body: init?.body ? JSON.parse(String(init.body)) : undefined,
      token: headers.get('Authorization')?.replace('Bearer ', ''),
      idempotencyKey: headers.get('Idempotency-Key') ?? undefined,
    }
    calls.push(call)
    const answer = routes[route]
    const result: unknown = await (typeof answer === 'function'
      ? (answer as (call: Call) => unknown)(call)
      : answer)
    // A Response can be read once, so a fixed one is copied for each request.
    return result instanceof Response ? result.clone() : jsonResponse(result)
  })
  onTestFinished(() => expect(unexpected, 'requests nobody expected').toEqual([]))

  return {
    /** Every request to this route, in order. */
    sent: (route: string) => calls.filter((call) => call.route === route),
    /** Change or add an answer in the middle of a test. */
    answer: (route: string, answer: unknown) => {
      routes[route] = answer
    },
  }
}

/** The connection breaks before an answer arrives. */
export function noAnswer(): never {
  throw new TypeError('Failed to fetch')
}

function encode({ type, data }: AgentEvent): string {
  return `event: ${type}\ndata: ${JSON.stringify(data)}\n\n`
}

/** The agent's reply as an event stream that is under the test's control. */
export function agentStream() {
  const encoder = new TextEncoder()
  let controller!: ReadableStreamDefaultController<Uint8Array>
  const body = new ReadableStream<Uint8Array>({
    start: (created) => {
      controller = created
    },
  })
  return {
    response: new Response(body, { headers: { 'Content-Type': 'text/event-stream' } }),
    send: (...events: AgentEvent[]) => {
      for (const event of events) controller.enqueue(encoder.encode(encode(event)))
    },
    /** The network connection is lost. */
    break: () => controller.error(new TypeError('network error')),
  }
}

/** A complete reply, sent at once. */
export function agentReply(...events: AgentEvent[]): Response {
  const usage = { model_calls: 1, tool_calls: 0, latency_ms: 5 }
  const done: AgentEvent = { type: 'done', data: { state: 'shopping', usage } }
  return new Response([...events, done].map(encode).join(''), {
    headers: { 'Content-Type': 'text/event-stream' },
  })
}
