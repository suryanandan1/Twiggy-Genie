import { beforeEach, describe, expect, it, vi } from 'vitest'

import { createGenieStore, type GenieStore } from '../../src/features/genie/store'
import type { AgentEvent } from '../../src/types/agent'
import { makeCart, makeConfirmation, makeConversation, type Saved } from '../fixtures'
import { agentReply, agentStream, fakeBackend, noAnswer, refusal } from '../helpers'

const CREATE = 'POST /api/agent/conversations'
const READ = 'GET /api/agent/conversations/:id'
const SAY = 'POST /api/agent/conversations/:id/messages'
const PRESS = 'POST /api/agent/conversations/:id/confirmation'

const text = (delta: string): AgentEvent => ({ type: 'text', data: { delta } })
const refreshCart = vi.fn(() => Promise.resolve())

let genie: GenieStore
let logOut: () => void
beforeEach(() => {
  refreshCart.mockClear()
  genie = createGenieStore(refreshCart)
  logOut = genie.connect()
})

const chat = () => genie.getState().chats['chat-1']
const lastTurn = () => chat().turns.at(-1)
const idle = () => vi.waitFor(() => expect(chat()?.phase).toBe('idle'), { timeout: 5000 })

describe('a normal turn', () => {
  it('creates the conversation, streams the reply and takes over what the server saved', async () => {
    const backend = fakeBackend({
      [CREATE]: makeConversation([]),
      [SAY]: () => agentReply({ type: 'cart', data: {} }, text('Added.')),
      [READ]: makeConversation([], { request_limits: { max_total: 300 } }),
    })

    const id = await genie.start('two dosas, under 300')
    await idle()

    expect(id).toBe('chat-1')
    expect(backend.sent(SAY)).toMatchObject([
      { id: 'chat-1', body: { message: 'two dosas, under 300' } },
    ])
    expect(lastTurn()?.parts).toMatchObject([{ kind: 'text', text: 'Added.' }])
    expect(chat().limits).toEqual({ max_total: 300 })
    expect(refreshCart).toHaveBeenCalledTimes(2) // at the cart event, and at the end
  })

  it('lists a new chat by its name while the first reply is still running', async () => {
    const stream = agentStream()
    fakeBackend({
      [CREATE]: makeConversation([]),
      [SAY]: () => stream.response,
      [READ]: makeConversation([]),
    })
    await genie.start('hi')
    const { revision } = genie.getState()

    // The server names the chat when the message arrives: ask for the list again, once.
    stream.send(text('Hel'), text('lo'))
    await vi.waitFor(() => expect(lastTurn()?.parts).toMatchObject([{ text: 'Hello' }]))
    expect(chat().phase).toBe('answering')
    expect(genie.getState().revision).toBe(revision + 1)
  })

  it('sends one message at a time', async () => {
    const backend = fakeBackend({
      [CREATE]: makeConversation([]),
      [SAY]: () => agentReply(text('Hello.')),
      [READ]: makeConversation([]),
    })
    await genie.start('hi')
    await genie.send('chat-1', 'hi')
    await genie.send('chat-1', 'hi')
    await idle()
    expect(backend.sent(SAY)).toHaveLength(1)
  })
})

describe('when the connection breaks', () => {
  const question: Saved = { role: 'user', content: 'two dosas' }
  const reply: Saved = { role: 'assistant', content: 'Added two dosas.' }
  const justNow = () => ({ updated_at: new Date().toISOString() })

  it('waits for the saved reply and never sends the message again', async () => {
    vi.useFakeTimers()
    const stream = agentStream()
    let saved = [question]
    const backend = fakeBackend({
      [CREATE]: makeConversation([]),
      [SAY]: () => stream.response,
      [READ]: () => makeConversation(saved, justNow()),
    })
    await genie.start('two dosas')
    stream.send(text('Add'))
    await vi.advanceTimersByTimeAsync(10)
    stream.break()
    await vi.advanceTimersByTimeAsync(4000)
    expect(chat().phase).toBe('reconnecting')

    saved = [question, reply]
    await vi.advanceTimersByTimeAsync(4000)

    expect(chat().phase).toBe('idle')
    expect(lastTurn()?.parts).toMatchObject([{ kind: 'text', text: 'Added two dosas.' }])
    expect(backend.sent(SAY)).toHaveLength(1)
  })

  it('says so if the message never arrived, and repeats it only when asked to', async () => {
    const backend = fakeBackend({
      [CREATE]: makeConversation([]),
      [SAY]: noAnswer,
      [READ]: makeConversation([]),
    })
    await genie.start('two dosas')
    await idle()
    expect(lastTurn()?.problem).toEqual({
      message: 'Your message did not reach the genie.',
      canRetry: true,
    })
    expect(backend.sent(SAY)).toHaveLength(1)

    backend.answer(SAY, () => agentReply(text('Added two dosas.')))
    await genie.retry('chat-1')
    expect(chat().turns).toMatchObject([{ said: 'two dosas', problem: null }])
    expect(backend.sent(SAY)).toHaveLength(2)
  })

  it('gives up after the time a turn may take', async () => {
    vi.useFakeTimers()
    fakeBackend({
      [CREATE]: makeConversation([]),
      [SAY]: noAnswer,
      [READ]: noAnswer,
    })
    await genie.start('two dosas')
    await vi.advanceTimersByTimeAsync(190_000)
    expect(chat().phase).toBe('idle')
    expect(lastTurn()?.problem?.message).toMatch(/connection was lost/)
  })

  it('waits for an answer that was under way when the page was reloaded', async () => {
    vi.useFakeTimers({ now: Date.now() })
    let saved = [question]
    const backend = fakeBackend({ [READ]: () => makeConversation(saved, justNow()) })
    await genie.load('chat-1')
    expect(chat().phase).toBe('reconnecting')

    saved = [question, reply]
    await vi.advanceTimersByTimeAsync(4000)
    expect(chat().phase).toBe('idle')
    expect(backend.sent(SAY)).toHaveLength(0)
  })
})

it('explains a refused message and does not wait for a reply', async () => {
  fakeBackend({
    [CREATE]: makeConversation([]),
    [SAY]: refusal(409, 'conversation_busy', 'Still answering your last message.'),
  })
  await genie.start('hi')
  await idle()
  expect(lastTurn()?.problem).toEqual({
    message: 'Still answering your last message.',
    canRetry: true,
  })
})

describe('the buttons of the order card', () => {
  const small = makeConfirmation(makeCart(2))
  const second = makeConfirmation(makeCart(30), { step: 'high_value' })

  async function openWith(confirmation = small) {
    const backend = fakeBackend({
      [READ]: makeConversation([{ role: 'assistant', content: 'Shall I?' }], {
        confirmation_request: confirmation,
      }),
      [PRESS]: () => agentReply(text('Done.')),
    })
    await genie.load('chat-1')
    return backend
  }

  it('send exactly which preview, step and amount was approved', async () => {
    const backend = await openWith(second)
    await genie.answer('chat-1', 'approve')
    expect(backend.sent(PRESS)[0].body).toEqual({
      preview_ref: 'preview-1',
      decision: 'approve',
      step: 'high_value',
      total: 3175,
    })
  })

  it('count a double click once', async () => {
    const backend = await openWith()
    await Promise.all([genie.answer('chat-1', 'approve'), genie.answer('chat-1', 'approve')])
    expect(backend.sent(PRESS)).toHaveLength(1)
  })

  it('do nothing without a preview', async () => {
    const backend = await openWith()
    backend.answer(READ, makeConversation([]))
    await genie.answer('chat-1', 'decline') // now the server says that nothing waits
    await genie.answer('chat-1', 'approve')
    expect(backend.sent(PRESS).map((call) => call.body?.decision)).toEqual(['decline'])
  })
})

it('stops listening at logout', async () => {
  const stream = agentStream()
  fakeBackend({
    [CREATE]: makeConversation([]),
    [SAY]: () => stream.response,
  })
  await genie.start('hi')
  stream.send(text('Hel'))
  await vi.waitFor(() => expect(lastTurn()?.parts).toHaveLength(1))

  logOut()
  stream.break()
  await new Promise((resolve) => setTimeout(resolve, 20))
  expect(lastTurn()?.problem).toBeNull()
})
