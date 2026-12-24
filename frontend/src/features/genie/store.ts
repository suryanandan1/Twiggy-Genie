import * as agentApi from '../../api/agent'
import { ApiError } from '../../api/client'
import type { AgentEvent } from '../../types/agent'
import { errorCode, errorMessage } from '../../utils/errors'
import {
  applyEvent,
  beginTurn,
  type Chat,
  chatFrom,
  EMPTY_CHAT,
  endTurn,
  failTurn,
  PRESSED,
} from './chat'

export interface GenieState {
  chats: Readonly<Record<string, Chat>>
  /** Goes up whenever the list of conversations may have changed. */
  revision: number
}

type Stream = (onEvent: (event: AgentEvent) => void, signal: AbortSignal) => Promise<void>

const POLL_MS = 3000
const GIVE_UP_MS = 180_000 // the server's own limit for one turn

export type GenieStore = ReturnType<typeof createGenieStore>

/**
 * All chats of the logged-in user. It lives outside the chat page, so a reply
 * keeps arriving while the user looks at a menu.
 *
 * Nothing here decides anything about food or orders. It sends what the user
 * says to the backend's agent and records what comes back.
 */
export function createGenieStore(refreshCart: () => Promise<void>) {
  let state: GenieState = { chats: {}, revision: 0 }
  let connection = new AbortController()
  const listeners = new Set<() => void>()

  function publish(next: Partial<GenieState>) {
    state = { ...state, ...next }
    for (const listener of listeners) listener()
  }
  function setChat(id: string, chat: Chat) {
    publish({ chats: { ...state.chats, [id]: chat } })
  }
  function change(id: string, update: (chat: Chat) => Chat) {
    const chat = state.chats[id]
    if (chat) setChat(id, update(chat)) // it may have been deleted meanwhile
  }

  /** One turn: what the user said, the reply as it streams in, and any trouble. */
  async function runTurn(id: string, said: string, stream: Stream): Promise<void> {
    if (state.chats[id]?.phase !== 'idle') return // one at a time; also stops double clicks
    const { signal } = connection
    let hasTitle = state.chats[id].turns.length > 0
    change(id, (chat) => beginTurn(chat, said))
    try {
      await stream((event) => {
        change(id, (chat) => applyEvent(chat, event))
        if (event.type === 'cart') void refreshCart()
        if (!hasTitle) {
          // The first message has arrived, and the server names the chat after it.
          hasTitle = true
          publish({ revision: state.revision + 1 })
        }
      }, signal)
      const [detail] = await Promise.all([
        agentApi.fetchConversation(id, signal).catch(() => null),
        refreshCart(),
      ])
      change(id, (chat) => endTurn(chat, detail))
      publish({ revision: state.revision + 1 })
    } catch (cause) {
      if (signal.aborted) return
      // Our backend refused the message, e.g. too many in a minute.
      const refused = cause instanceof ApiError && cause.status !== 0 && cause.code !== 'http_error'
      if (refused) change(id, (chat) => failTurn(chat, errorMessage(cause)))
      else await reconnect(id)
    }
  }

  /**
   * The stream broke. The server finishes the turn anyway and saves the reply,
   * so ask for the saved conversation until the reply is there. The message is
   * never sent a second time on its own: it might order something twice.
   */
  async function reconnect(id: string): Promise<void> {
    const { signal } = connection
    const started = Date.now()
    change(id, (chat) => ({ ...chat, phase: 'reconnecting' }))
    while (!signal.aborted) {
      const detail = await agentApi.fetchConversation(id, signal).catch(() => null)
      const current = state.chats[id]
      if (!current || signal.aborted) return
      if (detail) {
        const saved = chatFrom(detail)
        if (saved.turns.length < current.turns.length) {
          return change(id, (chat) => failTurn(chat, 'Your message did not reach the genie.'))
        }
        if (saved.phase === 'idle') {
          setChat(id, saved)
          publish({ revision: state.revision + 1 })
          return refreshCart()
        }
      }
      if (Date.now() - started > GIVE_UP_MS) {
        return change(id, (chat) =>
          failTurn(chat, 'The connection was lost and the reply did not arrive.'),
        )
      }
      await new Promise((resolve) => setTimeout(resolve, POLL_MS))
    }
  }

  const send = (id: string, message: string) =>
    runTurn(id, message, (onEvent, signal) => agentApi.sendMessage(id, message, onEvent, signal))

  return {
    getState: () => state,
    subscribe(listener: () => void) {
      listeners.add(listener)
      return () => void listeners.delete(listener)
    },
    /** Call when the app starts; the result closes every stream (e.g. at logout). */
    connect() {
      connection = new AbortController()
      return () => connection.abort()
    },

    /** Show a saved conversation. Does nothing if it is already here. */
    async load(id: string): Promise<void> {
      if (state.chats[id]) return
      const chat = chatFrom(await agentApi.fetchConversation(id))
      if (state.chats[id]) return
      setChat(id, chat)
      // The page was reloaded in the middle of an answer.
      if (chat.phase === 'reconnecting') void reconnect(id)
    },

    /** Begin a conversation. Resolves to its id as soon as it exists. */
    async start(message: string): Promise<string> {
      const { id } = await agentApi.createConversation()
      setChat(id, EMPTY_CHAT)
      publish({ revision: state.revision + 1 })
      void send(id, message)
      return id
    },

    send,

    /** Say the last message again after it failed. Always the user's own click. */
    async retry(id: string): Promise<void> {
      const last = state.chats[id]?.turns.at(-1)
      if (last?.problem?.canRetry) await send(id, last.said)
    },

    /** The buttons under an order preview. No AI is involved. */
    async answer(id: string, decision: 'approve' | 'decline'): Promise<void> {
      const asked = state.chats[id]?.confirmation
      if (!asked) return
      const { preview_ref, step, total } = asked
      await runTurn(id, PRESSED[decision], (onEvent, signal) =>
        // `step` and `total` say exactly what was approved: a repeated first
        // click can never count as the second approval.
        agentApi.sendApproval(id, { preview_ref, decision, step, total }, onEvent, signal),
      )
    },

    async remove(id: string): Promise<void> {
      await agentApi.deleteConversation(id).catch((cause: unknown) => {
        if (errorCode(cause) !== 'conversation_not_found') throw cause // gone already is fine
      })
      const chats = { ...state.chats }
      delete chats[id]
      publish({ chats, revision: state.revision + 1 })
    },
  }
}
