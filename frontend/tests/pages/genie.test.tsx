import { screen, waitFor, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import type { AgentEvent } from '../../src/types/agent'
import {
  makeCart,
  makeConfirmation,
  makeConversation,
  makeDishResult,
  makePage,
  makeProfile,
} from '../fixtures'
import { agentReply, agentStream, type Call, fakeBackend, refusal } from '../helpers'
import { BASICS, renderApp } from '../renderApp'

const CHATS = '/api/agent/conversations'
const CART = 'GET /api/cart'
const LIST = `GET ${CHATS}`
const CREATE = `POST ${CHATS}`
const READ = `GET ${CHATS}/:id`
const DELETE = `DELETE ${CHATS}/:id`
const SAY = `POST ${CHATS}/:id/messages`
const PRESS = `POST ${CHATS}/:id/confirmation`

const saved = makeConversation([{ role: 'user', content: 'two dosas please' }])
const BACKEND = {
  ...BASICS,
  'GET /api/dishes': makePage([makeDishResult()]),
  [LIST]: { conversations: [saved] },
  [CREATE]: makeConversation([]),
}
const text = (delta: string): AgentEvent => ({ type: 'text', data: { delta } })
const composer = () => screen.getByRole('textbox')

describe('a new chat', () => {
  it('suggests things that fit the profile and can really be ordered', async () => {
    const backend = fakeBackend({
      ...BACKEND,
      [SAY]: () => agentReply(text('Added one.')),
      [READ]: saved,
    })
    const { user, path } = renderApp('/genie')

    expect(
      await screen.findByText(/Your rules: Vegetarian, no peanut, up to ₹800/),
    ).toBeInTheDocument()
    expect(await screen.findByRole('button', { name: 'Something spicy under ₹300' })).toBeEnabled()
    await user.click(
      screen.getByRole('button', { name: 'Order one Masala Dosa from Test Kitchen' }),
    )

    expect(await screen.findByText('Added one.')).toBeInTheDocument()
    expect(path()).toBe('/genie/chat-1')
    expect(backend.sent(SAY)[0].body).toEqual({
      message: 'Order one Masala Dosa from Test Kitchen',
    })
  })

  it('still works when the profile cannot be loaded', async () => {
    fakeBackend({
      ...BACKEND,
      'GET /api/profile': refusal(500, 'internal_error', 'Something went wrong on our side.'),
    })
    renderApp('/genie')
    expect(await screen.findByText('Something went wrong on our side.')).toBeInTheDocument()
    expect(composer()).toBeEnabled()
  })

  it('keeps the words when the chat cannot be started', async () => {
    const backend = fakeBackend({
      ...BACKEND,
      [CREATE]: refusal(500, 'internal_error', 'Something went wrong on our side.'),
      [READ]: saved,
      [SAY]: () => agentReply(text('Here I am.')),
    })
    const { user } = renderApp('/genie')
    await user.type(await screen.findByRole('textbox'), 'two dosas please{Enter}')
    expect(await screen.findByText('Something went wrong on our side.')).toBeInTheDocument()
    expect(composer()).toHaveValue('two dosas please')

    backend.answer(CREATE, makeConversation([]))
    await user.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByText('Here I am.')).toBeInTheDocument()
  })
})

describe('an answer', () => {
  it('appears piece by piece, with every tool the genie used', async () => {
    const stream = agentStream()
    const backend = fakeBackend({
      ...BACKEND,
      [READ]: makeConversation([], { request_limits: { max_total: 300, allergens: ['soy'] } }),
      [SAY]: () => stream.response,
    })
    const { user } = renderApp('/genie/chat-1')
    await user.type(await screen.findByRole('textbox'), 'two dosas under 300, no soy{Enter}')
    expect(await screen.findByText('The genie is working…')).toBeInTheDocument()

    stream.send({
      type: 'tool_call',
      data: {
        id: '1',
        tool: 'add_to_cart',
        label: 'Adding to your cart',
        // Never sent by the server. If it ever were, it must not be shown.
        arguments: { dish_id: 'D901', quantity: 2, confirmation_id: 'tgc_secret' },
      },
    })
    const trace = await screen.findByText('Adding to your cart…')
    backend.answer(CART, makeCart(2))
    stream.send(
      {
        type: 'tool_result',
        data: {
          id: '1',
          tool: 'add_to_cart',
          ok: true,
          summary: '2 items in the cart, ₹235.00',
          error_code: null,
        },
      },
      { type: 'cart', data: {} },
      text('Two **Masala'),
    )
    // The cart panel follows at once, while the genie is still talking.
    const cart = await screen.findByRole('region', { name: 'Your cart' })
    await waitFor(() => expect(cart).toHaveTextContent('Total₹235'))
    expect(screen.getByRole('log')).toHaveAttribute('aria-busy', 'true')
    stream.send(text(' Dosas** <b>added</b>.'), {
      type: 'done',
      data: { state: 'shopping', usage: { model_calls: 2, tool_calls: 1, latency_ms: 900 } },
    })

    // Bold is formatted. HTML stays text.
    expect((await screen.findByText('Masala Dosas')).tagName).toBe('STRONG')
    expect(screen.getByRole('log')).toHaveTextContent('Two Masala Dosas <b>added</b>.')

    await user.click(trace)
    const steps = screen.getByRole('log').querySelector('details')
    expect(steps).toHaveAttribute('open')
    expect(steps).toHaveTextContent('Used 1 tool')
    expect(steps).toHaveTextContent('add_to_cart')
    expect(steps).toHaveTextContent('dish id: D901')
    expect(steps).toHaveTextContent('2 items in the cart, ₹235.00')
    expect(document.body).not.toHaveTextContent('tgc_secret')

    // The limits of this conversation, as the server understood them.
    expect(await screen.findByText('up to ₹300 in total')).toBeInTheDocument()
    expect(screen.getByText('no soy')).toBeInTheDocument()
  })

  it('may be a question with choices to press', async () => {
    const question: AgentEvent = {
      type: 'clarification',
      data: { question: 'How spicy?', options: ['Mild', 'Hot'] },
    }
    const backend = fakeBackend({
      ...BACKEND,
      [READ]: makeConversation([]),
      [SAY]: ({ body }: Call) =>
        body?.message === 'Hot' ? agentReply(text('Hot it is.')) : agentReply(text('?'), question),
    })
    const { user } = renderApp('/genie/chat-1')
    await user.type(await screen.findByRole('textbox'), 'a curry{Enter}')
    await user.click(await screen.findByRole('button', { name: 'Hot' }))

    expect(await screen.findByText('Hot it is.')).toBeInTheDocument()
    expect(backend.sent(SAY).map((call) => call.body?.message)).toEqual(['a curry', 'Hot'])
    expect(screen.queryByRole('button', { name: 'Mild' })).not.toBeInTheDocument()
  })

  it('that fails can be asked for again', async () => {
    let attempt = 0
    const failure: AgentEvent = {
      type: 'error',
      data: { code: 'llm_unavailable', message: 'The AI service is busy.', retryable: true },
    }
    fakeBackend({
      ...BACKEND,
      [READ]: makeConversation([]),
      [SAY]: () =>
        ++attempt === 1
          ? agentReply(failure, text('The AI service is busy.'))
          : agentReply(text('Hello!')),
    })
    const { user } = renderApp('/genie/chat-1')
    await user.type(await screen.findByRole('textbox'), 'hi{Enter}')
    await user.click(await screen.findByRole('button', { name: 'Try again' }))
    expect(await screen.findByText('Hello!')).toBeInTheDocument()
  })
})

describe('the order card', () => {
  const placed: AgentEvent = {
    type: 'order',
    data: {
      reference: 'TG-1A2B3C4D',
      status: 'placed',
      status_label: 'Order placed',
      restaurant: 'Test Kitchen',
      item_count: 30,
      total: 3175,
      estimated_delivery_at: '2026-12-23T13:23:00+05:30',
    },
  }

  it('asks twice above ₹2,000, and then links to the order', async () => {
    const cart = makeCart(30)
    const first = makeConfirmation(cart)
    const second = makeConfirmation(cart, { step: 'high_value' })
    const waiting = (request: typeof first | null) =>
      makeConversation([{ role: 'assistant', content: 'Shall I order?' }], {
        confirmation_request: request,
      })
    const backend = fakeBackend({ ...BACKEND, [CART]: cart, [READ]: waiting(first) })
    backend.answer(PRESS, ({ body }: Call) => {
      if (body?.step === 'order') {
        backend.answer(READ, waiting(second))
        return agentReply(
          { type: 'confirmation_request', data: second },
          text('Once more, please.'),
        )
      }
      backend.answer(READ, waiting(null))
      return agentReply(placed, text('Done!'))
    })
    const { user } = renderApp('/genie/chat-1')

    const card = await screen.findByRole('region', { name: 'Order preview' })
    expect(card).toHaveTextContent('30 × Masala Dosa')
    await user.click(within(card).getByRole('button', { name: 'Confirm, step 1 of 2' }))

    const button = await screen.findByRole('button', { name: 'Place order for ₹3,175' })
    await waitFor(() => expect(button).toBeDisabled())
    expect(backend.sent(PRESS)).toHaveLength(1)
    await user.click(screen.getByRole('checkbox', { name: /₹3,175/ }))
    await user.click(screen.getByRole('button', { name: 'Place order for ₹3,175' }))

    expect(await screen.findByText('Order TG-1A2B3C4D is placed')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Track order' })).toHaveAttribute(
      'href',
      '/orders/TG-1A2B3C4D',
    )
    expect(backend.sent(PRESS).map((call) => call.body)).toEqual([
      { preview_ref: 'preview-1', decision: 'approve', step: 'order', total: 3175 },
      { preview_ref: 'preview-1', decision: 'approve', step: 'high_value', total: 3175 },
    ])
  })

  it('cannot be confirmed once the cart is different', async () => {
    fakeBackend({
      ...BACKEND,
      [CART]: makeCart(3),
      [READ]: makeConversation([{ role: 'assistant', content: 'Shall I order?' }], {
        confirmation_request: makeConfirmation(makeCart(2)),
      }),
    })
    renderApp('/genie/chat-1')
    expect(await screen.findByText(/Your cart changed after this preview/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Place order/ })).not.toBeInTheDocument()
  })
})

describe('earlier chats', () => {
  it('are listed, open where they ended, and can be deleted', async () => {
    const history = makeConversation([
      { role: 'user', content: 'two dosas please' },
      { role: 'assistant', content: 'Which restaurant?' },
    ])
    const backend = fakeBackend({ ...BACKEND, [READ]: history, [DELETE]: {} })
    const { user, path } = renderApp('/genie')
    // At the width of this pretend screen (1024 px) the list is in a drawer.
    await user.click(await screen.findByRole('button', { name: 'Chats' }))
    await user.click(await screen.findByRole('link', { name: /two dosas please/ }))
    expect(await screen.findByText('Which restaurant?')).toBeInTheDocument()

    await user.click(await screen.findByRole('button', { name: 'Chats' }))
    await user.click(await screen.findByRole('button', { name: 'Delete chat: two dosas please' }))
    expect(backend.sent(DELETE)).toHaveLength(0)
    backend.answer(LIST, { conversations: [] })
    await user.click(await screen.findByRole('button', { name: 'Delete chat' }))

    await waitFor(() => expect(path()).toBe('/genie'))
    await waitFor(() => expect(backend.sent(DELETE)[0]?.id).toBe('chat-1'))
    // Once in the drawer, once in the column of wide screens.
    expect(await screen.findAllByText('Your chats are kept here.')).toHaveLength(2)
  })

  it('of somebody else do not exist', async () => {
    fakeBackend({
      ...BACKEND,
      [READ]: refusal(404, 'conversation_not_found', 'You have no conversation with this id.'),
    })
    renderApp('/genie/chat-9')
    expect(await screen.findByText('This chat does not exist')).toBeInTheDocument()
  })
})

it('brings the words typed on the home page along', async () => {
  fakeBackend({ ...BACKEND, 'GET /api/profile': makeProfile() })
  renderApp('/genie?ask=idli%20please')
  expect(await screen.findByRole('textbox')).toHaveValue('idli please')
})
