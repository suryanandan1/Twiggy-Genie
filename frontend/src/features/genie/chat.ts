import type {
  AgentEvent,
  ConfirmationRequest,
  ConversationDetail,
  PlacedOrder,
  RequestLimits,
  SavedMessage,
} from '../../types/agent'

// What one conversation looks like on screen, and how the agent's events
// change it. Only pure functions: the same input always gives the same result,
// which makes them easy to test. Sending and receiving is in store.ts.

/** One MCP tool call, as shown under "What the genie did". */
export interface ToolStep {
  id: string
  tool: string
  label: string
  arguments: Record<string, unknown>
  /** null while it is running. */
  ok: boolean | null
  summary: string
}

export type Part =
  /** `preview`: the written version of the order card. */
  | { kind: 'text'; text: string; preview: boolean }
  | { kind: 'tools'; steps: ToolStep[] }
  /** `order` is null for an order from an earlier visit. */
  | { kind: 'order'; reference: string; order: PlacedOrder | null }

/** What the user said, and everything the genie did in reply. */
export interface Turn {
  said: string
  parts: Part[]
  problem: { message: string; canRetry: boolean } | null
}

export interface Chat {
  turns: Turn[]
  /** reconnecting: the stream broke; the reply is being fetched another way. */
  phase: 'idle' | 'answering' | 'reconnecting'
  /** The preview waiting for the user's decision. */
  confirmation: ConfirmationRequest | null
  /** Answers offered with the genie's last question. */
  options: string[]
  limits: RequestLimits
}

export const EMPTY_CHAT: Chat = {
  turns: [],
  phase: 'idle',
  confirmation: null,
  options: [],
  limits: {},
}

// How the backend saves a press on the buttons of the order card.
export const PRESSED = { approve: '[Pressed Confirm]', decline: '[Pressed Cancel]' }

export function isButtonPress(said: string): boolean {
  return said === PRESSED.approve || said === PRESSED.decline
}

export function beginTurn(chat: Chat, said: string): Chat {
  // A message that failed without any reply makes room for the new one. The
  // server may never have saved it, and the store compares the number of turns
  // with the server's to find out whether a message arrived.
  const kept = chat.turns.filter((turn) => !(turn.problem && turn.parts.length === 0))
  return {
    ...chat,
    turns: [...kept, { said, parts: [], problem: null }],
    phase: 'answering',
    options: [],
  }
}

/** The reply is complete. `saved` is the server's own version, if it could be read. */
export function endTurn(chat: Chat, saved: ConversationDetail | null): Chat {
  return {
    ...chat,
    phase: 'idle',
    ...(saved && { limits: saved.request_limits, confirmation: saved.confirmation_request }),
  }
}

export function failTurn(chat: Chat, message: string): Chat {
  return { ...reportProblem(chat, message, true), phase: 'idle' }
}

/**
 * Only typed messages can be said again. A button press is an approval, not a
 * sentence: the order card stays on screen, so the user presses it once more.
 */
function reportProblem(chat: Chat, message: string, retryable: boolean): Chat {
  const turns = changeLast(chat.turns, (turn) => ({
    ...turn,
    problem: { message, canRetry: retryable && !isButtonPress(turn.said) },
  }))
  return { ...chat, turns }
}

export function applyEvent(chat: Chat, event: AgentEvent): Chat {
  const inLastTurn = (change: (turn: Turn) => Turn): Chat => ({
    ...chat,
    turns: changeLast(chat.turns, change),
  })
  switch (event.type) {
    case 'text':
      return inLastTurn((turn) => ({ ...turn, parts: addText(turn.parts, event.data.delta) }))
    case 'tool_call':
      return inLastTurn((turn) => ({
        ...turn,
        parts: addStep(turn.parts, { ...event.data, ok: null, summary: '' }),
      }))
    case 'tool_result':
      return inLastTurn((turn) => ({ ...turn, parts: finishStep(turn.parts, event.data) }))
    case 'clarification':
      return { ...chat, options: event.data.options }
    case 'confirmation_request': {
      const preview: Part = { kind: 'text', text: '', preview: event.data.step === 'order' }
      return {
        ...inLastTurn((turn) => ({ ...turn, parts: [...turn.parts, preview] })),
        confirmation: event.data,
      }
    }
    case 'confirmation_reset':
      return { ...chat, confirmation: null }
    case 'order': {
      const order: Part = { kind: 'order', reference: event.data.reference, order: event.data }
      return {
        ...inLastTurn((turn) => ({ ...turn, parts: [...turn.parts, order] })),
        confirmation: null,
      }
    }
    case 'error':
      return reportProblem(chat, event.data.message, event.data.retryable)
    default:
      // status, cart (the store reloads the cart), done, and any event that a
      // newer server may add.
      return chat
  }
}

function changeLast<Item>(items: Item[], change: (item: Item) => Item): Item[] {
  const last = items.at(-1)
  return last === undefined ? items : [...items.slice(0, -1), change(last)]
}

function addText(parts: Part[], delta: string): Part[] {
  const last = parts.at(-1)
  if (last?.kind !== 'text') {
    return [...parts, { kind: 'text', text: delta.trimStart(), preview: false }]
  }
  const text = last.text === '' ? delta.trimStart() : last.text + delta
  return [...parts.slice(0, -1), { ...last, text }]
}

function addStep(parts: Part[], step: ToolStep): Part[] {
  const last = parts.at(-1)
  if (last?.kind !== 'tools') return [...parts, { kind: 'tools', steps: [step] }]
  return [...parts.slice(0, -1), { ...last, steps: [...last.steps, step] }]
}

function finishStep(parts: Part[], result: { id: string; ok: boolean; summary: string }): Part[] {
  return parts.map((part) =>
    part.kind === 'tools'
      ? {
          ...part,
          steps: part.steps.map((step) =>
            step.id === result.id ? { ...step, ok: result.ok, summary: result.summary } : step,
          ),
        }
      : part,
  )
}

// The server gives up on a turn after this time, so an older one is over.
const LONGEST_TURN_MS = 180_000

/** Rebuild the chat from the saved conversation. */
export function chatFrom(detail: ConversationDetail, now = Date.now()): Chat {
  const turns: Turn[] = []
  for (const message of detail.messages) {
    if (message.role === 'user') {
      turns.push({ said: message.content, parts: [], problem: null })
    } else {
      const turn = turns.at(-1)
      if (turn) turn.parts = [...turn.parts, ...savedParts(message)]
    }
  }
  const chat: Chat = {
    turns,
    phase: 'idle',
    confirmation: detail.confirmation_request,
    options: [],
    limits: detail.request_limits,
  }
  // The user's message is saved at once and the reply when it is complete, so
  // a message without a reply is still being answered, or its answer was lost.
  if (detail.messages.at(-1)?.role !== 'user') return chat
  if (now - Date.parse(detail.updated_at) < LONGEST_TURN_MS) {
    return { ...chat, phase: 'reconnecting' }
  }
  return failTurn(chat, 'This message never got an answer.')
}

function savedParts(message: SavedMessage): Part[] {
  const payload = message.tool_payload ?? {}
  if (message.role === 'assistant') {
    const preview = payload.kind === 'confirmation_request' && payload.step === 'order'
    return message.content ? [{ kind: 'text', text: message.content, preview }] : []
  }
  const tool = message.tool_name ?? 'tool'
  const step: ToolStep = {
    id: `saved-${message.sequence}`,
    tool,
    label: sentence(tool),
    arguments: (payload.arguments as Record<string, unknown> | undefined) ?? {},
    ok: payload.ok !== false,
    summary: message.content,
  }
  // Saved as "TG-1A2B3C4D: Order placed".
  const reference = /^(TG-\w+):/.exec(message.content)?.[1]
  return tool === 'place_order' && step.ok && reference
    ? [
        { kind: 'tools', steps: [step] },
        { kind: 'order', reference, order: null },
      ]
    : [{ kind: 'tools', steps: [step] }]
}

/** "set_request_limits" -> "Set request limits" */
function sentence(tool: string): string {
  const words = tool.replaceAll('_', ' ')
  return words.charAt(0).toUpperCase() + words.slice(1)
}
