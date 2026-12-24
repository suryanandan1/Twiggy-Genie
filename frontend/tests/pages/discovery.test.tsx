import { screen, waitFor, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { makeDish, makeDishResult, makePage, makeRestaurant } from '../fixtures'
import { fakeBackend } from '../helpers'
import { BASICS, renderApp } from '../renderApp'

const LIST = 'GET /api/restaurants'
const DISHES = 'GET /api/dishes'
const MENU = 'GET /api/restaurants/:id/menu'
const CUISINES = {
  items: [
    { name: 'Chinese', restaurant_count: 4 },
    { name: 'South Indian', restaurant_count: 3 },
  ],
}
const closed = makeRestaurant({
  id: 'R902',
  name: 'Sleepy Cafe',
  availability: {
    is_open: true,
    within_opening_hours: false,
    accepting_orders: false,
    status: 'outside_opening_hours',
    closes_at: null,
    opens_next_at: '2026-12-24T10:00:00+05:30',
  },
})

describe('finding restaurants', () => {
  it('shows what the server found, with availability', async () => {
    fakeBackend({
      ...BASICS,
      'GET /api/cuisines': CUISINES,
      [LIST]: makePage([makeRestaurant(), closed]),
    })
    renderApp('/restaurants?include_closed=true')

    expect(await screen.findByText('2 restaurants')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Test Kitchen' })).toHaveAttribute(
      'href',
      '/restaurants/R901',
    )
    expect(screen.getByText('Open until 23:00 IST')).toBeInTheDocument()
    expect(screen.getByText(/Closed.*10:00 IST/)).toBeInTheDocument()
  })

  it('keeps the filters in the address, and sends them to the server', async () => {
    const backend = fakeBackend({
      ...BASICS,
      'GET /api/cuisines': CUISINES,
      [LIST]: makePage([makeRestaurant()], { total: 30, next_offset: 12 }),
    })
    const { user, path } = renderApp(
      '/restaurants?q=dosa&max_price=300&min_spice=3&exclude_allergens=dairy&min_rating=4&max_eta_minutes=30&page=2',
    )
    await screen.findByText('30 restaurants')
    expect(backend.sent(LIST).at(-1)?.query).toEqual({
      q: 'dosa',
      max_price: '300',
      min_spice: '3',
      exclude_allergens: 'dairy',
      min_restaurant_rating: '4',
      max_eta_minutes: '30',
      sort: 'recommended',
      limit: '12',
      offset: '12',
    })

    // Another cuisine starts again on the first page.
    await user.click(screen.getByRole('button', { name: 'Chinese' }))
    await waitFor(() => expect(path()).toContain('cuisine=Chinese'))
    expect(path()).not.toContain('page=')
    await waitFor(() =>
      expect(backend.sent(LIST).at(-1)?.query).toMatchObject({ cuisine: 'Chinese' }),
    )
    expect(backend.sent(LIST).at(-1)?.query).not.toHaveProperty('offset')
  })

  it('goes through the pages', async () => {
    const backend = fakeBackend({
      ...BASICS,
      'GET /api/cuisines': CUISINES,
      [LIST]: makePage([makeRestaurant()], { total: 30, next_offset: 12 }),
    })
    const { user, path } = renderApp('/restaurants')
    const pages = await screen.findByRole('navigation', { name: /pag/i })
    await user.click(within(pages).getByRole('button', { name: /3/ }))
    await waitFor(() => expect(path()).toContain('page=3'))
    await waitFor(() => expect(backend.sent(LIST).at(-1)?.query.offset).toBe('24'))
  })

  it('offers a way out when nothing matches', async () => {
    const backend = fakeBackend({
      ...BASICS,
      'GET /api/cuisines': CUISINES,
      [LIST]: makePage([]),
    })
    const { user, path } = renderApp('/restaurants?q=xyzzy')

    await user.click(await screen.findByRole('button', { name: 'Include closed restaurants' }))
    await waitFor(() =>
      expect(backend.sent(LIST).at(-1)?.query).toMatchObject({ include_closed: 'true' }),
    )
    await user.click(await screen.findByRole('button', { name: 'Clear search and filters' }))
    await waitFor(() => expect(path()).toBe('/restaurants'))
  })

  it('shows where to type when the search is empty', async () => {
    fakeBackend({
      ...BASICS,
      'GET /api/cuisines': CUISINES,
      [LIST]: makePage([makeRestaurant()]),
    })
    const { user } = renderApp('/restaurants')
    await user.click(await screen.findByRole('button', { name: 'Search' }))
    expect(screen.getByRole('searchbox')).toHaveFocus()
  })

  it('searches dishes across restaurants', async () => {
    const backend = fakeBackend({
      ...BASICS,
      'GET /api/cuisines': CUISINES,
      [LIST]: makePage([makeRestaurant()]),
      [DISHES]: makePage([makeDishResult()]),
    })
    const { user } = renderApp('/restaurants')
    await user.click(await screen.findByRole('tab', { name: 'Dishes' }))
    await user.type(screen.getByRole('searchbox'), 'dosa{Enter}')

    expect(await screen.findByRole('button', { name: 'Add Masala Dosa' })).toBeEnabled()
    await waitFor(() => expect(backend.sent(DISHES).at(-1)?.query).toMatchObject({ q: 'dosa' }))
  })
})

describe('a menu', () => {
  const menu = {
    ...makePage([makeDish()]),
    restaurant: makeRestaurant({
      listing_text: {
        description: '<img src=x onerror=alert(1)> Tasty',
        suspicious_content_removed: true,
      },
    }),
    hidden_dish_count: 1,
  }

  it('hides unsuitable dishes, and shows them with the reason but without "Add"', async () => {
    const satay = makeDish({
      id: 'D902',
      name: 'Peanut Satay',
      matches: false,
      reasons: ['allergen:peanut', 'diet'],
    })
    fakeBackend({
      ...BASICS,
      [MENU]: ({ query }: { query: Record<string, string> }) =>
        query.include_unsuitable
          ? { ...menu, items: [makeDish({ matches: true, reasons: [] }), satay] }
          : menu,
    })
    const { user } = renderApp('/restaurants/R901')
    expect(await screen.findByRole('button', { name: 'Add Masala Dosa' })).toBeInTheDocument()
    expect(screen.queryByText('Peanut Satay')).not.toBeInTheDocument()

    await user.click(screen.getByRole('switch', { name: 'Show 1 hidden dish and why' }))

    expect(await screen.findByText('Contains peanut · Does not fit your diet')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Add Peanut Satay' })).not.toBeInTheDocument()
  })

  it('shows the words of the restaurant as text, never as HTML', async () => {
    fakeBackend({ ...BASICS, [MENU]: menu })
    renderApp('/restaurants/R901')
    expect(await screen.findByText(/<img src=x onerror=alert\(1\)> Tasty/)).toBeInTheDocument()
    expect(document.querySelector('img')).toBeNull()
  })

  it('invites visitors to log in, and brings them back', async () => {
    fakeBackend({ [MENU]: menu })
    const { user } = renderApp('/restaurants/R901', { visitor: true })
    await user.click(await screen.findByRole('link', { name: 'Log in to add' }))
    expect(await screen.findByRole('heading', { name: 'Log in' })).toBeInTheDocument()
  })
})
