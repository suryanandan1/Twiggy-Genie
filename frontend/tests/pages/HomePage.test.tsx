import { screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { makeCart, makeOrder, makeProfile } from '../fixtures'
import { fakeBackend, jsonResponse, noAnswer } from '../helpers'
import { renderApp } from '../renderApp'

const HEALTH = { status: 'ok', service: 'twiggy-genie-backend', version: '0.1.0' }
const READY = { status: 'ready', checks: { database: 'ok' } }
const ANSWERS = {
  'GET /health': HEALTH,
  'GET /ready': READY,
  'GET /api/cuisines': { items: [{ name: 'South Indian', restaurant_count: 3 }] },
}

describe('HomePage', () => {
  it('shows the headline and a ready backend', async () => {
    fakeBackend(ANSWERS)

    renderApp('/', { visitor: true })

    expect(screen.getByRole('heading', { name: 'Order food by just asking.' })).toBeInTheDocument()
    expect(await screen.findByText('Backend ready')).toBeInTheDocument()
    expect(screen.getByText(/Version 0\.1\.0/)).toBeInTheDocument()
  })

  it('shows the INR high-value limit', () => {
    fakeBackend(ANSWERS)
    renderApp('/', { visitor: true })
    expect(screen.getByText(/Orders above ₹2,000 need an extra/)).toBeInTheDocument()
  })

  it('reports an unavailable database when /ready answers 503', async () => {
    const notReady = { status: 'not_ready', checks: { database: 'unavailable' } }
    fakeBackend({ ...ANSWERS, 'GET /ready': jsonResponse(notReady, 503) })

    renderApp('/', { visitor: true })

    expect(await screen.findByText('Database unavailable')).toBeInTheDocument()
  })

  it('reports an offline backend and recovers on "Check again"', async () => {
    const backend = fakeBackend({
      'GET /health': noAnswer,
      'GET /ready': noAnswer,
      'GET /api/cuisines': noAnswer,
    })

    const { user } = renderApp('/', { visitor: true })
    expect(await screen.findByText('Backend offline')).toBeInTheDocument()

    backend.answer('GET /health', HEALTH)
    backend.answer('GET /ready', READY)
    await user.click(screen.getByRole('button', { name: /Check again/ }))

    expect(await screen.findByText('Backend ready')).toBeInTheDocument()
    expect(backend.sent('GET /health')).toHaveLength(2)
  })

  it("has one bowl per cuisine of the user's city, and the order on its way", async () => {
    const { reference, status, status_label, restaurant, item_count, placed_at } =
      makeOrder('preparing')
    const backend = fakeBackend({
      ...ANSWERS,
      'GET /api/profile': makeProfile(),
      'GET /api/cart': makeCart(0),
      'GET /api/orders': {
        orders: [
          {
            reference,
            status,
            status_label,
            restaurant,
            item_count,
            total: 235,
            placed_at,
            estimated_delivery_at: '2026-12-23T13:23:00+05:30',
          },
        ],
        next_offset: null,
      },
    })

    renderApp('/')

    expect(await screen.findByRole('link', { name: 'South Indian' })).toHaveAttribute(
      'href',
      '/restaurants?cuisine=South%20Indian',
    )
    const orderLinks = await screen.findAllByRole('link', { name: /track/i })
    expect(orderLinks[0]).toHaveAttribute('href', `/orders/${reference}`)
    expect(backend.sent('GET /api/cuisines').at(-1)?.query).toEqual({ city: 'Pune' })
  })
})

describe('routing', () => {
  it('shows a not-found page with a link home for unknown URLs', async () => {
    fakeBackend({})

    renderApp('/does-not-exist', { visitor: true })

    expect(await screen.findByRole('heading', { name: 'Page not found' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Back to home' })).toHaveAttribute('href', '/')
  })
})
