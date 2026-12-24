import type { AgentEvent, ApprovalInput, Conversation, ConversationDetail } from '../types/agent'
import { apiRequest, openRequest, queryString } from './client'
import { readSse, StreamInterruptedError } from './sse'

const BASE = '/api/agent/conversations'
// The server sends a keep-alive every 15 seconds, so a longer silence means
// that the connection is gone.
const IDLE_TIMEOUT_MS = 45_000

export function createConversation(): Promise<Conversation> {
  return apiRequest(BASE, { method: 'POST' })
}

export function fetchConversations(
  signal?: AbortSignal,
): Promise<{ conversations: Conversation[] }> {
  return apiRequest(`${BASE}${queryString({ limit: 30 })}`, { signal })
}

export function fetchConversation(id: string, signal?: AbortSignal): Promise<ConversationDetail> {
  return apiRequest(`${BASE}/${encodeURIComponent(id)}`, { signal })
}

export function deleteConversation(id: string): Promise<void> {
  return apiRequest(`${BASE}/${encodeURIComponent(id)}`, { method: 'DELETE' })
}

type OnEvent = (event: AgentEvent) => void

/** Say something. Resolves when the reply is complete; events arrive on the way. */
export function sendMessage(
  id: string,
  message: string,
  onEvent: OnEvent,
  signal: AbortSignal,
): Promise<void> {
  return streamTurn(`${BASE}/${encodeURIComponent(id)}/messages`, { message }, onEvent, signal)
}

/** The Confirm or "Not now" button under a preview. No AI is involved. */
export function sendApproval(
  id: string,
  input: ApprovalInput,
  onEvent: OnEvent,
  signal: AbortSignal,
): Promise<void> {
  return streamTurn(`${BASE}/${encodeURIComponent(id)}/confirmation`, input, onEvent, signal)
}

/**
 * Rejects with an ApiError if the server refuses the request, and with a
 * StreamInterruptedError if the stream ends before the final `done` event.
 * In the second case the server still finishes and saves the reply.
 */
async function streamTurn(
  path: string,
  body: unknown,
  onEvent: OnEvent,
  signal: AbortSignal,
): Promise<void> {
  const response = await openRequest(path, { method: 'POST', body, signal })
  if (!response.body) throw new StreamInterruptedError()
  for await (const { event, data } of readSse(response.body, IDLE_TIMEOUT_MS)) {
    const parsed = { type: event, data: JSON.parse(data) as unknown } as AgentEvent
    onEvent(parsed)
    if (parsed.type === 'done') return
  }
  throw new StreamInterruptedError()
}
