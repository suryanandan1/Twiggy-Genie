import { screen, waitFor, within } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import { makeCart, makeDish, makePage, makeRestaurant } from '../fixtures'
import { type Call, fakeBackend, noAnswer, refusal } from '../helpers'
import { BASICS, renderApp } from '../renderApp'

const CART = 'GET /api/cart'
const ADD = 'POST /api/cart/items'
const CHANGE = 'PATCH /api/cart/items/:id'
const REMOVE = 'DELETE /api/cart/items/:id'
const EMPTY = 'DELETE /api/cart'
const ALLOW = 'PUT /api/cart/budget-authorization'

const MENU = {
  'GET /api/restaurants/:id/menu': {
    ...makePage([makeDish(), makeDish({ id: 'D903', name: 'Medu Vada', base_name: 'Medu Vada' })]),
    restaurant: makeRestaurant(),
    hidden_dish_count: 0,
  },
}
const overBudget = refusal(
  409,
  'budget_exceeded',
  'The total would be ₹865.00, above your budget of ₹800.00. To spend more, set max_total.',
)

describe('the cart page', () => {
  it('shows quantities, prices, fees, the total and the delivery time from the server', async () => {
    fakeBackend({ ...BASICS, [CART]: makeCart(2) })
    renderApp('/cart')
    const cart = await screen.findByRole('region', { name: 'Your order so far' })
    expect(cart).toHaveTextContent('Masala Dosa')
    expect(cart).toHaveTextContent('₹100 each')
    expect(cart).toHaveTextContent('Food₹200')
    expect(cart).toHaveTextContent('GST₹10')
    expect(cart).toHaveTextContent('Delivery₹25')
    expect(cart).toHaveTextContent('Total₹235')
    expect(cart).toHaveTextContent('23 min, about 13:23 IST')
  })

  it('saves a double click on "+" once', async () => {
    const backend = fakeBackend({
      ...BASICS,
      [CART]: makeCart(1),
      [CHANGE]: () => new Promise((resolve) => setTimeout(() => resolve(makeCart(2)), 50)),
    })
    const { user } = renderApp('/cart')
    await user.dblClick(await screen.findByRole('button', { name: 'One more Masala Dosa' }))

    const quantity = screen.getByRole('group', { name: 'Quantity of Masala Dosa' })
    await waitFor(() => expect(quantity).toHaveTextContent('2'))
    expect(backend.sent(CHANGE)).toMatchObject([{ id: '7', body: { quantity: 2 } }])
  })

  it('repeats a change whose answer got lost, with the same key', async () => {
    let attempt = 0
    const backend = fakeBackend({
      ...BASICS,
      [CART]: makeCart(1),
      [CHANGE]: () => (++attempt === 1 ? noAnswer() : makeCart(2)),
    })
    const { user } = renderApp('/cart')
    await user.click(await screen.findByRole('button', { name: 'One more Masala Dosa' }))

    await waitFor(() => expect(backend.sent(CHANGE)).toHaveLength(2))
    const [first, second] = backend.sent(CHANGE)
    expect(first.idempotencyKey).toMatch(/^[\w-]{36}$/)
    expect(second.idempotencyKey).toBe(first.idempotencyKey)
  })

  it('removes the last portion, and replaces a dish in one step', async () => {
    const vada = makeCart(1)
    vada.items[0].name = 'Medu Vada'
    const backend = fakeBackend({
      ...BASICS,
      ...MENU,
      [CART]: makeCart(1),
      [CHANGE]: vada,
      [REMOVE]: makeCart(0),
    })
    const { user } = renderApp('/cart')
    await user.click(await screen.findByRole('button', { name: 'Replace Masala Dosa' }))
    const dialog = await screen.findByRole('dialog')
    await user.click(await within(dialog).findByRole('button', { name: /Medu Vada/ }))
    await waitFor(() => expect(backend.sent(CHANGE)[0]?.body).toEqual({ dish_id: 'D903' }))

    await user.click(await screen.findByRole('button', { name: 'Remove Medu Vada' }))
    expect(await screen.findByRole('region', { name: 'Nothing here yet' })).toBeInTheDocument()
    expect(backend.sent(REMOVE)[0].id).toBe('7')
  })

  it('shows why a cart cannot be ordered, and blocks the way to the checkout', async () => {
    const message = 'Masala Dosa contains dairy, which you are allergic to.'
    const issue = { code: 'allergen_not_allowed', message, item_id: 7, dish_id: 'D901' }
    fakeBackend({
      ...BASICS,
      [CART]: makeCart(1, { issues: [issue], ready_for_checkout: false }),
    })
    renderApp('/cart')
    expect(await screen.findByText(message)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Review order' })).toHaveAttribute(
      'aria-disabled',
      'true',
    )
  })

  it('is loaded again when the user comes back to the tab', async () => {
    const backend = fakeBackend({ ...BASICS, [CART]: makeCart(1) })
    renderApp('/cart')
    await screen.findByText('Masala Dosa')

    backend.answer(CART, makeCart(3)) // meanwhile, an AI client added two
    document.dispatchEvent(new Event('visibilitychange'))
    await waitFor(() =>
      expect(screen.getByRole('group', { name: /^Quantity/ })).toHaveTextContent('3'),
    )
  })
})

describe('a dish above the budget', () => {
  async function addDish(backend: ReturnType<typeof fakeBackend>) {
    const { user } = renderApp('/restaurants/R901')
    await user.click(await screen.findByRole('button', { name: 'Add Masala Dosa' }))
    const dialog = await screen.findByRole('dialog', { name: 'This goes above your budget' })
    expect(dialog).toHaveTextContent('The total would be ₹865.00, above your budget of ₹800.00.')
    expect(dialog).not.toHaveTextContent('max_total') // a hint for programs, not for people
    expect(backend.sent(ALLOW)).toHaveLength(0) // never raised without a decision
    return { user, dialog }
  }

  it('is added after the user approves an amount for this one order', async () => {
    let allowed = false
    const backend = fakeBackend({
      ...BASICS,
      ...MENU,
      [ALLOW]: ({ body }: Call) => {
        allowed = true
        return makeCart(0, { budget: { ...makeCart(0).budget, limit: Number(body?.max_total) } })
      },
      [ADD]: () => (allowed ? makeCart(1) : overBudget),
    })
    const { user, dialog } = await addDish(backend)
    await user.click(within(dialog).getByRole('button', { name: 'Allow up to ₹900' }))

    expect(await screen.findByText('Added Masala Dosa')).toBeInTheDocument()
    expect(backend.sent(ALLOW)[0].body).toEqual({ max_total: 900 })
    expect(backend.sent(ADD)).toHaveLength(2)
  })

  it('stays out when the user keeps the budget', async () => {
    const backend = fakeBackend({ ...BASICS, ...MENU, [ADD]: overBudget })
    const { user, dialog } = await addDish(backend)
    await user.click(within(dialog).getByRole('button', { name: 'Keep my budget' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(backend.sent(ADD)).toHaveLength(1)
  })
})

describe('a dish from another restaurant', () => {
  const otherRestaurant = refusal(409, 'cart_has_other_restaurant', 'One restaurant per cart.')

  it('empties the cart only after a clear yes', async () => {
    let emptied = false
    const calls = vi.fn()
    const backend = fakeBackend({
      ...BASICS,
      ...MENU,
      [CART]: makeCart(2, { items: [{ ...makeCart(2).items[0], dish_id: 'D555' }] }),
      [EMPTY]: () => {
        calls('empty')
        emptied = true
        return makeCart(0)
      },
      [ADD]: () => {
        calls('add')
        return emptied ? makeCart(1) : otherRestaurant
      },
    })
    const { user } = renderApp('/restaurants/R901')
    const add = await screen.findByRole('button', { name: 'Add Masala Dosa' })

    await user.click(add)
    await user.click(await screen.findByRole('button', { name: 'Keep my cart' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(backend.sent(EMPTY)).toHaveLength(0)

    await user.click(add)
    await user.click(await screen.findByRole('button', { name: 'Empty cart and add this' }))
    expect(await screen.findByText('Added Masala Dosa')).toBeInTheDocument()
    expect(calls.mock.calls.flat()).toEqual(['add', 'add', 'empty', 'add'])
  })
})

it('explains any other refusal and shows the cart as the server has it', async () => {
  const backend = fakeBackend({
    ...BASICS,
    ...MENU,
    [ADD]: refusal(409, 'restaurant_closed', 'Test Kitchen is closed. It opens at 10:00 IST.'),
  })
  const { user } = renderApp('/restaurants/R901')
  await user.click(await screen.findByRole('button', { name: 'Add Masala Dosa' }))
  expect(await screen.findByText(/Test Kitchen is closed/)).toBeInTheDocument()
  await waitFor(() => expect(backend.sent(CART)).toHaveLength(2))
})
