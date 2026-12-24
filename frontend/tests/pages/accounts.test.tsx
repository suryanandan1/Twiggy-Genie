import { screen, within } from '@testing-library/react'
import type { UserEvent } from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import { getToken } from '../../src/api/session'
import { account, makeProfile } from '../fixtures'
import { fakeBackend, noAnswer, refusal } from '../helpers'
import { BASICS, renderApp } from '../renderApp'

const CITIES = { items: [{ name: 'Pune', aliases: [], restaurant_count: 20 }] }
const LOGGED_IN = {
  access_token: 'token-9',
  token_type: 'bearer',
  expires_in: 3600,
  user: account,
}
const NO_ORDERS = { orders: [], next_offset: null }
const HOME_PAGE = {
  'GET /api/orders': NO_ORDERS,
  'GET /api/cuisines': { items: [] },
  'GET /health': { status: 'ok', service: 'twiggy-genie-backend', version: '1' },
  'GET /ready': { status: 'ready', checks: {} },
}

describe('logging in', () => {
  it('is asked for by private pages, which then open', async () => {
    const backend = fakeBackend({
      ...BASICS,
      'POST /api/auth/login': LOGGED_IN,
      'GET /api/orders': NO_ORDERS,
    })
    const { user, path } = renderApp('/orders', { visitor: true })
    expect(await screen.findByRole('heading', { name: 'Log in' })).toBeInTheDocument()

    await user.type(screen.getByLabelText(/Email/), ' asha@example.com')
    await user.type(screen.getByLabelText(/^Password/), 'my secret words')
    await user.click(within(screen.getByRole('main')).getByRole('button', { name: 'Log in' }))

    expect(await screen.findByText('No orders yet')).toBeInTheDocument()
    expect(path()).toBe('/orders')
    expect(backend.sent('POST /api/auth/login')[0].body).toEqual({
      email: 'asha@example.com',
      password: 'my secret words',
    })
    expect(backend.sent('GET /api/orders')[0].token).toBe('token-9')
  })

  it('explains a wrong password and stays where it is', async () => {
    fakeBackend({
      'POST /api/auth/login': refusal(401, 'invalid_credentials', 'Wrong email or password.'),
    })
    const { user } = renderApp('/login', { visitor: true })
    await user.type(await screen.findByLabelText(/Email/), 'asha@example.com')
    await user.type(screen.getByLabelText(/^Password/), 'wrong{Enter}')

    expect(await screen.findByText('Wrong email or password.')).toBeInTheDocument()
    expect(getToken()).toBeNull()
  })

  it('tells how long to wait after too many attempts', async () => {
    const limited = refusal(429, 'rate_limited', 'Too many requests.')
    limited.headers.set('Retry-After', '840')
    fakeBackend({ 'POST /api/auth/login': limited })
    const { user } = renderApp('/login', { visitor: true })
    await user.type(await screen.findByLabelText(/Email/), 'asha@example.com')
    await user.type(screen.getByLabelText(/^Password/), 'wrong{Enter}')

    expect(
      await screen.findByText('Too many attempts. Try again in 14 minutes.'),
    ).toBeInTheDocument()
  })
})

describe('an expired login', () => {
  it('leads to the login page, which says why', async () => {
    fakeBackend({
      'GET /api/profile': refusal(401, 'invalid_token', 'Log in again.'),
      'GET /api/cart': refusal(401, 'invalid_token', 'Log in again.'),
      'GET /api/orders': refusal(401, 'invalid_token', 'Log in again.'),
    })
    renderApp('/orders')
    expect(
      await screen.findByText('Your session has ended. Log in again to carry on.'),
    ).toBeInTheDocument()
    expect(localStorage.getItem('twiggy.session')).toBeNull()
  })
})

describe('logging out', () => {
  it.each([
    ['revokes the token on the server', () => ({})],
    ['forgets it here even if the server cannot be reached', noAnswer],
  ])('%s', async (_name, answer) => {
    const backend = fakeBackend({
      ...BASICS,
      ...HOME_PAGE,
      'POST /api/auth/logout': answer,
    })
    const { user } = renderApp('/orders')
    await user.click(await screen.findByRole('button', { name: 'Account' }))
    await user.click(await screen.findByRole('menuitem', { name: 'Log out' }))

    expect(await screen.findByText('You are logged out')).toBeInTheDocument()
    expect(backend.sent('POST /api/auth/logout')[0].token).toBe('token-1')
    expect(getToken()).toBeNull()
    expect(localStorage.getItem('twiggy.session')).toBeNull()
  })
})

describe('signing up', () => {
  it('sends the account with the food rules, and leaves out what was not filled in', async () => {
    const backend = fakeBackend({
      ...BASICS,
      ...HOME_PAGE,
      'GET /api/cities': CITIES,
      'POST /api/auth/register': LOGGED_IN,
    })
    const { user, path } = renderApp('/register', { visitor: true })
    await user.type(await screen.findByLabelText(/^Name/), 'Asha')
    await user.type(screen.getByLabelText(/^Email/), 'asha@example.com')
    await user.type(screen.getByLabelText(/^Password/), 'my secret words')
    await chooseCity(user, 'Pune')
    await user.click(screen.getByRole('radio', { name: /^Jain/ }))
    await user.click(screen.getByRole('button', { name: 'peanut' }))
    await user.type(screen.getByLabelText(/^Other allergies/), 'milk, sesame ,')
    await user.click(screen.getByRole('button', { name: 'Create account' }))

    expect(await screen.findByText('Order food by just asking.')).toBeInTheDocument()
    expect(path()).toBe('/')
    expect(backend.sent('POST /api/auth/register')[0].body).toEqual({
      name: 'Asha',
      email: 'asha@example.com',
      password: 'my secret words',
      city: 'Pune',
      diet: 'jain',
      allergens: ['peanut', 'milk', 'sesame'],
    })
  })

  it('shows what the server objects to, next to the field', async () => {
    fakeBackend({
      'GET /api/cities': CITIES,
      'POST /api/auth/register': refusal(422, 'validation_error', 'Check your input.', [
        { field: 'body.password', message: 'Value error, is too common', type: 'value_error' },
      ]),
    })
    const { user } = renderApp('/register', { visitor: true })
    await user.type(await screen.findByLabelText(/^Name/), 'Asha')
    await user.type(screen.getByLabelText(/^Email/), 'asha@example.com')
    await user.type(screen.getByLabelText(/^Password/), 'password1')
    await chooseCity(user, 'Pune')
    await user.click(screen.getByRole('button', { name: 'Create account' }))

    const password = screen.getByLabelText(/^Password/)
    await expectDescription(password, 'This is too common')
    expect(password).toBeInvalid()
    expect(getToken()).toBeNull()
  })
})

describe('the profile', () => {
  it('shows and saves all food rules, and can remove the budget', async () => {
    const saved = makeProfile({ diet: 'eggetarian', allergens: ['peanut', 'soy'] })
    const backend = fakeBackend({ ...BASICS, 'PATCH /api/profile': saved })
    const { user } = renderApp('/profile')

    expect(await screen.findByRole('radio', { name: /^Vegetarian/ })).toBeChecked()
    expect(screen.getAllByRole('radio')).toHaveLength(4)
    expect(screen.getByRole('button', { name: 'peanut' })).toHaveAttribute('aria-pressed', 'true')

    await user.click(screen.getByRole('radio', { name: /^Eggetarian/ }))
    await user.click(screen.getByRole('button', { name: 'soy' }))
    await user.clear(screen.getByLabelText('Budget per order'))
    await user.click(screen.getByRole('button', { name: 'Save profile' }))

    expect(await screen.findByText('Profile saved')).toBeInTheDocument()
    expect(backend.sent('PATCH /api/profile')[0].body).toEqual({
      name: 'Asha',
      diet: 'eggetarian',
      allergens: ['peanut', 'soy'],
      default_budget: null,
    })
    expect(backend.sent('GET /api/cart')).toHaveLength(2) // the new rules may not fit the cart
  })

  it('warns that an allergy which no menu declares hides every dish', async () => {
    fakeBackend({
      ...BASICS,
      'GET /api/profile': makeProfile({ untracked_allergens: ['sesame'] }),
    })
    renderApp('/profile')
    expect(await screen.findByText(/No menu says whether a dish contains sesame/)).toBeVisible()
  })
})

describe('the delivery address', () => {
  it('shows a refused PIN code next to the field, then saves', async () => {
    const backend = fakeBackend({
      ...BASICS,
      'GET /api/cities': CITIES,
      'PATCH /api/profile': refusal(422, 'validation_error', 'Check your input.', [
        { field: 'body.address.pincode', message: 'Value error, must have 6 digits' },
      ]),
    })
    const { user, path } = renderApp('/profile/address')
    await user.type(await screen.findByLabelText(/^House, street/), '12 Lake Road')
    await user.type(screen.getByLabelText('PIN code'), '4110')
    await user.click(screen.getByRole('button', { name: 'Save address' }))
    await expectDescription(screen.getByLabelText('PIN code'), 'This must have 6 digits')

    backend.answer('PATCH /api/profile', makeProfile())
    await user.type(screen.getByLabelText('PIN code'), '01')
    await user.click(screen.getByRole('button', { name: 'Save address' }))

    expect(await screen.findByText('Delivery address saved')).toBeInTheDocument()
    expect(path()).toBe('/profile')
    expect(backend.sent('PATCH /api/profile')[1].body).toEqual({
      city: 'Pune',
      address: { label: 'Home', line1: '12 Lake Road', line2: null, pincode: '411001' },
    })
  })
})

async function chooseCity(user: UserEvent, city: string) {
  await user.click(screen.getByRole('combobox', { name: /^Delivery city/ }))
  await user.click(await screen.findByRole('option', { name: city }))
}

/** The text that a screen reader reads with the field. */
async function expectDescription(field: HTMLElement, text: string) {
  await screen.findByText(text)
  expect(field).toHaveAccessibleDescription(text)
}
