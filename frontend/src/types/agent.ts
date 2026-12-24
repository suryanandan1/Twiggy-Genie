// The ordering agent (backend/app/schemas/agent.py and the events listed in
// docs/API_CONTRACT.md, "Ordering agent").
import type { Diet } from './account'
import type { OrderStatus } from './order'

export type ConversationState =
  | 'shopping'
  | 'preview_ready'
  | 'awaiting_confirmation'
  | 'awaiting_high_value_confirmation'
  | 'order_placed'

export interface Conversation {
  id: string
  title: string | null
  state: ConversationState
  created_at: string
  updated_at: string
}

export interface SavedMessage {
  sequence: number
  role: 'user' | 'assistant' | 'tool'
  content: string
  tool_name: string | null
  tool_payload: Record<string, unknown> | null
  created_at: string
}

/** Limits the user stated in this conversation. The server applies them. */
export interface RequestLimits {
  max_total?: number
  max_eta_minutes?: number
  diet?: Diet
  allergens?: string[]
}

export type ApprovalStep = 'order' | 'high_value'

/** What the Confirm card shows. It names a preview; it is not a secret. */
export interface ConfirmationRequest {
  step: ApprovalStep
  preview_ref: string
  total: number
  requires_second_approval: boolean
  expires_at: string
  restaurant: string
  items: { name: string; quantity: number; unit_price: number; line_total: number }[]
  subtotal: number
  taxes: number
  delivery_fee: number
  eta_minutes: number
  estimated_delivery_at: string
  address: string
}

export interface ConversationDetail extends Conversation {
  request_limits: RequestLimits
  confirmation_request: ConfirmationRequest | null
  messages: SavedMessage[]
}

export interface PlacedOrder {
  reference: string
  status: OrderStatus
  status_label: string
  restaurant: string
  item_count: number
  total: number
  estimated_delivery_at: string
}

export interface TurnUsage {
  model_calls: number
  tool_calls: number
  latency_ms: number
}

/** One Server-Sent Event, already parsed. */
export type AgentEvent =
  | { type: 'status'; data: { conversation_id: string; state: ConversationState } }
  | { type: 'text'; data: { delta: string } }
  | {
      type: 'tool_call'
      data: { id: string; tool: string; label: string; arguments: Record<string, unknown> }
    }
  | {
      type: 'tool_result'
      data: { id: string; tool: string; ok: boolean; summary: string; error_code: string | null }
    }
  | { type: 'cart'; data: Record<string, unknown> }
  | { type: 'clarification'; data: { question: string; options: string[] } }
  | { type: 'confirmation_request'; data: ConfirmationRequest }
  | { type: 'confirmation_reset'; data: { reason: string } }
  | { type: 'order'; data: PlacedOrder }
  | { type: 'error'; data: { code: string; message: string; retryable: boolean } }
  | { type: 'done'; data: { state: ConversationState; usage: TurnUsage } }

export interface ApprovalInput {
  preview_ref: string
  decision: 'approve' | 'decline'
  step: ApprovalStep
  /** Required to approve the high-value step: the exact amount. */
  total?: number
}
