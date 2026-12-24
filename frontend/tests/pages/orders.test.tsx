import { screen, waitFor, within } from '@testing-library/react'
import { act } from 'react'
import { describe, expect, it, vi } from 'vitest'

import { makeCart, makeOrder, makePreview } from '../fixtures'
import { type Call, fakeBackend, noAnswer, refusal } from '../helpers'
import { BASICS, renderApp } from '../renderApp'

const PREVIEW = 'POST /api/orders/preview'
const SECOND = 'POST /api/orders/confirm-high-value'
const PLACE = 'POST /api/orders'
const ORDER = 'GET /api/orders/:id'
const CANCEL = 'POST /api/orders/:id/cancel'

const placed = makeOrder('placed')

describe('checkout', () => {
  it('orders only when the button is pressed, and only once', async () => {
    const backend = fakeBackend({
      ...BASICS,
      [PREVIEW]: makePreview(makeCart(2)),
      [PLACE]: () => new Promise((resolve) => setTimeout(() => resolve(placed), 50)),
      [ORDER]: placed,
    })
    const { user, path } = renderApp('/checkout')
    const preview = await screen.findByRole('region', { name: 'Order preview' })
    expect(preview).toHaveTextContent('2 × Masala Dosa')
    expect(preview).toHaveTextContent('Total₹235')
    expect(preview).toHaveTextContent('12 Lake Road')
    expect(backend.sent(PLACE)).toHaveLength(0)

    await user.dblClick(screen.getByRole('button', { name: 'Place order for ₹235' }))

    expect(await screen.findByRole('heading', { name: 'Order TG-1A2B3C4D' })).toBeInTheDocument()
    expect(path()).toBe('/orders/TG-1A2B3C4D')
    expect(backend.sent(PLACE)).toHaveLength(1)
    expect(backend.sent(PLACE)[0]).toMatchObject({ body: { confirmation_id: 'tgc_first' } })
    expect(backend.sent(PLACE)[0].idempotencyKey).toBeTruthy()
    expect(backend.sent(SECOND)).toHaveLength(0)
  })

  it('needs a second, separate approval of the exact amount above ₹2,000', async () => {
    const backend = fakeBackend({
      ...BASICS,
      [PREVIEW]: makePreview(makeCart(30)),
      [SECOND]: {},
      [PLACE]: placed,
      [ORDER]: placed,
    })
    const { user } = renderApp('/checkout')

    // Not even a double click on the first button gets through both steps.
    await user.dblClick(await screen.findByRole('button', { name: 'Confirm, step 1 of 2' }))
    const button = await screen.findByRole('button', { name: 'Place order for ₹3,175' })
    expect(button).toBeDisabled()
    expect(backend.sent(SECOND)).toHaveLength(0)
    expect(backend.sent(PLACE)).toHaveLength(0)

    await user.click(screen.getByRole('checkbox', { name: 'Yes, I want to order for ₹3,175' }))
    await user.click(button)

    expect(await screen.findByRole('heading', { name: 'Order TG-1A2B3C4D' })).toBeInTheDocument()
    expect(backend.sent(SECOND)[0].body).toEqual({ confirmation_id: 'tgc_first', total: 3175 })
    expect(backend.sent(PLACE)).toHaveLength(1)
  })

  it.each([
    ['confirmation_expired', 'This confirmation has expired.'],
    ['confirmation_invalidated', 'This confirmation is no longer valid.'],
    ['cart_changed', 'Your cart changed after the preview.'],
  ])('asks for a new look when the server says %s', async (code, message) => {
    let round = 0
    const backend = fakeBackend({
      ...BASICS,
      [PREVIEW]: () =>
        ++round === 1
          ? makePreview(makeCart(2))
          : makePreview(makeCart(3), { confirmation_id: 'tgc_second' }),
      [PLACE]: ({ body }: Call) =>
        body?.confirmation_id === 'tgc_second' ? placed : refusal(409, code, message),
      [ORDER]: placed,
    })
    const { user } = renderApp('/checkout')
    await user.click(await screen.findByRole('button', { name: 'Place order for ₹235' }))
    expect(await screen.findByText(message)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Place order/ })).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Check the order again' }))
    await user.click(await screen.findByRole('button', { name: 'Place order for ₹340' }))
    expect(await screen.findByRole('heading', { name: 'Order TG-1A2B3C4D' })).toBeInTheDocument()
    expect(backend.sent(PLACE).map((call) => call.body?.confirmation_id)).toEqual([
      'tgc_first',
      'tgc_second',
    ])
  })

  it('takes the button away when the preview runs out of time', async () => {
    fakeBackend({ ...BASICS, [PREVIEW]: makePreview(makeCart(2), { expires_in_seconds: 1 }) })
    renderApp('/checkout')
    await screen.findByRole('button', { name: /^Place order/ })
    expect(await screen.findByText(/This preview has expired/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Place order/ })).not.toBeInTheDocument()
  })

  it('can be repeated safely when the answer gets lost', async () => {
    const backend = fakeBackend({
      ...BASICS,
      [PREVIEW]: makePreview(makeCart(2)),
      [PLACE]: noAnswer,
      [ORDER]: placed,
    })
    const { user } = renderApp('/checkout')
    await user.click(await screen.findByRole('button', { name: /^Place order/ }))
    expect(await screen.findByText(/do not know if your order was placed/)).toBeInTheDocument()

    backend.answer(PLACE, placed)
    await user.click(screen.getByRole('button', { name: /^Place order/ }))
    expect(await screen.findByRole('heading', { name: 'Order TG-1A2B3C4D' })).toBeInTheDocument()
    const [first, second] = backend.sent(PLACE)
    expect(second.idempotencyKey).toBe(first.idempotencyKey) // the same order, not a second one
  })

  it('says what is missing when there is nothing to order', async () => {
    fakeBackend({ ...BASICS, [PREVIEW]: refusal(409, 'cart_empty', 'Your cart is empty.') })
    renderApp('/checkout')
    expect(await screen.findByText('Your cart is empty')).toBeInTheDocument()
  })
})

describe('tracking', () => {
  const steps = () =>
    within(screen.getByRole('list', { name: 'Order progress' })).getAllByRole('listitem')

  it('shows all five steps, with the times recorded by the server', async () => {
    fakeBackend({ ...BASICS, [ORDER]: makeOrder('preparing') })
    renderApp('/orders/TG-1A2B3C4D')
    expect(await screen.findByText('Arriving in about 21 min')).toBeInTheDocument()

    expect(steps().map((step) => step.textContent)).toEqual([
      'Order placed13:00 IST',
      'Accepted by the restaurant13:01 IST',
      'Being prepared13:02 IST',
      'Out for deliveryabout 13:15 IST',
      'Deliveredabout 13:23 IST',
    ])
    expect(steps()[2]).toHaveAttribute('aria-current', 'step')
    expect(screen.queryByRole('button', { name: 'Cancel order' })).not.toBeInTheDocument()
  })

  it('follows the order until it is delivered, then stops asking', async () => {
    vi.useFakeTimers()
    const backend = fakeBackend({ ...BASICS, [ORDER]: makeOrder('out_for_delivery') })
    renderApp('/orders/TG-1A2B3C4D')
    const pass = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms))
    await pass(500)
    expect(screen.getByRole('status')).toHaveTextContent('Arriving in about 8 min')

    backend.answer(ORDER, makeOrder('delivered'))
    await pass(10_000)
    expect(screen.getByRole('status')).toHaveTextContent('Delivered at 13:23 IST')

    const asked = backend.sent(ORDER).length
    await pass(60_000)
    expect(backend.sent(ORDER)).toHaveLength(asked)
  })

  it('cancels after a second question, and then shows only what happened', async () => {
    const cancelled = makeOrder('accepted', {
      status: 'cancelled',
      status_label: 'Cancelled',
      is_terminal: true,
      can_cancel: false,
      cancellation_reason: 'Wrong address',
      next_status: null,
      timeline: [
        ...makeOrder('accepted').timeline,
        {
          status: 'cancelled',
          label: 'Cancelled',
          note: null,
          occurred_at: '2026-12-23T13:01:30+05:30',
        },
      ],
    })
    const backend = fakeBackend({ ...BASICS, [ORDER]: makeOrder('accepted') })
    backend.answer(CANCEL, () => {
      backend.answer(ORDER, cancelled)
      return cancelled
    })
    const { user } = renderApp('/orders/TG-1A2B3C4D')
    await user.click(await screen.findByRole('button', { name: 'Cancel order' }))
    const dialog = await screen.findByRole('dialog', { name: 'Cancel this order?' })
    expect(backend.sent(CANCEL)).toHaveLength(0)

    await user.type(within(dialog).getByLabelText('Reason (optional)'), 'Wrong address')
    await user.click(within(dialog).getByRole('button', { name: 'Cancel order' }))

    expect(await screen.findByText('Cancelled: Wrong address')).toBeInTheDocument()
    expect(backend.sent(CANCEL)[0]).toMatchObject({
      id: 'TG-1A2B3C4D',
      body: { reason: 'Wrong address' },
    })
    await waitFor(() => expect(steps()).toHaveLength(3))
    expect(steps()[2]).toHaveTextContent('Cancelled')
  })

  it('says so when the kitchen was faster', async () => {
    const backend = fakeBackend({
      ...BASICS,
      [ORDER]: makeOrder('accepted'),
      [CANCEL]: refusal(409, 'order_not_cancellable', 'It is already being prepared.'),
    })
    const { user } = renderApp('/orders/TG-1A2B3C4D')
    await user.click(await screen.findByRole('button', { name: 'Cancel order' }))
    backend.answer(ORDER, makeOrder('preparing'))
    const dialog = await screen.findByRole('dialog')
    await user.click(within(dialog).getByRole('button', { name: 'Cancel order' }))

    expect(await screen.findByText('It is already being prepared.')).toBeInTheDocument()
    await waitFor(() => expect(steps()[2]).toHaveAttribute('aria-current', 'step'))
  })

  it('does not know orders of other people', async () => {
    fakeBackend({ ...BASICS, [ORDER]: refusal(404, 'order_not_found', 'No such order.') })
    renderApp('/orders/TG-FFFFFFFF')
    expect(await screen.findByText('You have no such order')).toBeInTheDocument()
  })
})

it('lists earlier orders page by page', async () => {
  const summary = (reference: string) => ({
    reference,
    status: 'delivered',
    status_label: 'Delivered',
    restaurant: { id: 'R901', name: 'Test Kitchen' },
    item_count: 2,
    total: 235,
    placed_at: '2026-12-22T13:00:00+05:30',
    estimated_delivery_at: '2026-12-22T13:23:00+05:30',
  })
  const backend = fakeBackend({
    ...BASICS,
    'GET /api/orders': ({ query }: Call) =>
      query.offset === '10'
        ? { orders: [summary('TG-OLD00000')], next_offset: null }
        : { orders: [summary('TG-NEW00000')], next_offset: 10 },
  })
  const { user } = renderApp('/orders')
  expect(await screen.findByText(/TG-NEW00000/)).toBeInTheDocument()
  await user.click(screen.getByRole('link', { name: 'Older' }))
  expect(await screen.findByText(/TG-OLD00000/)).toBeInTheDocument()
  expect(backend.sent('GET /api/orders').at(-1)?.query.offset).toBe('10')
})
