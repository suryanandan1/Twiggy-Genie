import { describe, expect, it } from 'vitest'

import {
  applyEvent,
  beginTurn,
  type Chat,
  chatFrom,
  EMPTY_CHAT,
  endTurn,
  failTurn,
  PRESSED,
} from '../../src/features/genie/chat'
import type { AgentEvent } from '../../src/types/agent'
import { makeCart, makeConfirmation, makeConversation } from '../fixtures'

const text = (delta: string): AgentEvent => ({ type: 'text', data: { delta } })
const started = (id: string, tool = 'get_menu'): AgentEvent => ({
  type: 'tool_call',
  data: { id, tool, label: `Label of ${tool}`, arguments: { restaurant_id: 'R901' } },
})
const finished = (id: string, ok = true): AgentEvent => ({
  type: 'tool_result',
  data: { id, tool: 'get_menu', ok, summary: ok ? '5 dishes' : 'No such dish', error_code: null },
})
const failed = (retryable: boolean): AgentEvent => ({
  type: 'error',
  data: { code: 'llm_timeout', message: 'That took too long.', retryable },
})
const card: AgentEvent = { type: 'confirmation_request', data: makeConfirmation(makeCart(2)) }

function after(chat: Chat, ...events: AgentEvent[]): Chat {
  return events.reduce(applyEvent, chat)
}
const asked = beginTurn(EMPTY_CHAT, 'two dosas please')
const partsOf = (chat: Chat) => chat.turns.at(-1)?.parts

describe('a reply that streams in', () => {
  it('grows one text from many pieces', () => {
    const chat = after(asked, text('\n Here'), text(' you'), text(' go.'))
    expect(partsOf(chat)).toEqual([{ kind: 'text', text: 'Here you go.', preview: false }])
  })

  it('shows tools as running, then with their result, in the order things happened', () => {
    const running = after(asked, started('1'))
    expect(partsOf(running)).toMatchObject([{ kind: 'tools', steps: [{ ok: null }] }])

    const chat = after(running, finished('1'), started('2'), finished('2', false), text('Sorry.'))
    expect(partsOf(chat)).toMatchObject([
      {
        kind: 'tools',
        steps: [
          { id: '1', ok: true, summary: '5 dishes' },
          { id: '2', ok: false, summary: 'No such dish' },
        ],
      },
      { kind: 'text', text: 'Sorry.' },
    ])
  })

  it('keeps the order card until it is answered, replaced or withdrawn', () => {
    const waiting = after(asked, card, text('2 × Masala Dosa, ₹235. Shall I order?'))
    expect(waiting.confirmation?.preview_ref).toBe('preview-1')
    // The same preview in words is marked, so it is not shown twice.
    expect(partsOf(waiting)).toMatchObject([{ kind: 'text', preview: true }])

    const reset: AgentEvent = { type: 'confirmation_reset', data: { reason: 'cart_changed' } }
    expect(after(waiting, reset).confirmation).toBeNull()
  })

  it('ignores an event it does not know', () => {
    const news = { type: 'weather', data: {} } as unknown as AgentEvent
    expect(after(asked, news)).toEqual(asked)
  })
})

describe('trouble', () => {
  it('offers to say a typed message again, if the server says that may help', () => {
    expect(after(asked, failed(true)).turns[0].problem).toEqual({
      message: 'That took too long.',
      canRetry: true,
    })
    expect(after(asked, failed(false)).turns[0].problem?.canRetry).toBe(false)
  })

  it('never offers to repeat a button press as a message', () => {
    const pressed = beginTurn(EMPTY_CHAT, PRESSED.approve)
    expect(after(pressed, failed(true)).turns[0].problem?.canRetry).toBe(false)
    expect(failTurn(pressed, 'Too many attempts.').turns[0].problem?.canRetry).toBe(false)
  })

  it('makes room for the next try only if there was no reply at all', () => {
    const lost = failTurn(asked, 'Did not arrive.')
    expect(beginTurn(lost, 'again').turns.map((turn) => turn.said)).toEqual(['again'])

    const partly = failTurn(after(asked, text('Well,')), 'Broke off.')
    expect(beginTurn(partly, 'again').turns).toHaveLength(2)
  })
})

describe('a saved conversation', () => {
  const minutesLater = (minutes: number) => Date.parse('2026-12-23T07:31:00Z') + minutes * 60_000

  it('looks like it did live', () => {
    const detail = makeConversation(
      [
        { role: 'user', content: 'order it' },
        {
          role: 'tool',
          content: '1 item in the cart, ₹130.00',
          tool_name: 'add_to_cart',
          tool_payload: { ok: true, arguments: { dish_id: 'D901' }, error_code: null },
        },
        {
          role: 'assistant',
          content: '1 × Masala Dosa. Shall I order?',
          tool_payload: { kind: 'confirmation_request', step: 'order', total: 130 },
        },
        { role: 'user', content: PRESSED.approve },
        {
          role: 'tool',
          content: 'TG-1A2B3C4D: Order placed',
          tool_name: 'place_order',
          tool_payload: { ok: true, arguments: {}, error_code: null },
        },
        { role: 'assistant', content: 'Done!' },
      ],
      { request_limits: { max_total: 300 } },
    )

    const chat = chatFrom(detail, minutesLater(60))

    expect(chat).toMatchObject({ phase: 'idle', limits: { max_total: 300 } })
    expect(chat.turns[0].parts).toMatchObject([
      {
        kind: 'tools',
        steps: [{ label: 'Add to cart', arguments: { dish_id: 'D901' }, ok: true }],
      },
      { kind: 'text', preview: true },
    ])
    expect(chat.turns[1].parts).toMatchObject([
      { kind: 'tools' },
      { kind: 'order', reference: 'TG-1A2B3C4D', order: null },
      { kind: 'text', text: 'Done!' },
    ])
  })

  it('knows that a recent message is still being answered, and an old one never will be', () => {
    const detail = makeConversation([{ role: 'user', content: 'hello?' }])
    expect(chatFrom(detail, minutesLater(1)).phase).toBe('reconnecting')

    const old = chatFrom(detail, minutesLater(10))
    expect(old.phase).toBe('idle')
    expect(old.turns[0].problem).toMatchObject({ canRetry: true })
  })

  it('has the last word about limits and the order card when a turn ends', () => {
    const saved = makeConversation([], { request_limits: { diet: 'jain' } })
    const chat = endTurn(after(asked, card), saved)
    expect(chat).toMatchObject({ phase: 'idle', limits: { diet: 'jain' }, confirmation: null })
    expect(endTurn(after(asked, card), null).confirmation).not.toBeNull()
  })
})
