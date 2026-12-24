import { type APIRequestContext, expect, type Page, test as base } from '@playwright/test'
import { randomUUID } from 'node:crypto'

export const API = 'http://localhost:8020'
export const PASSWORD = 'correct-horse-battery'

/**
 * Like Playwright's own `test`, but any error in the browser's console fails
 * it: a crash, or something that the content security policy blocked.
 */
export const test = base.extend({
  page: async ({ page }, runTest) => {
    const problems: string[] = []
    page.on('pageerror', (error) => problems.push(error.message))
    page.on('console', (message) => {
      // The browser also logs every refused request. Some tests cause those.
      if (message.type() === 'error' && !message.text().startsWith('Failed to load resource')) {
        problems.push(message.text())
      }
    })
    await runTest(page)
    expect(problems, 'errors in the browser console').toEqual([])
  },
})
export { expect }

export const newEmail = () => `e2e-${randomUUID()}@example.com`

const PROFILE = { city: 'Bengaluru', diet: 'veg', allergens: ['peanut'], default_budget: 1500 }

/** A new account, made through the real API. */
export async function registerUser(request: APIRequestContext, profile: object = {}) {
  const response = await request.post(`${API}/api/auth/register`, {
    data: { name: 'Asha', email: newEmail(), password: PASSWORD, ...PROFILE, ...profile },
  })
  expect(response.status(), await response.text()).toBe(201)
  const { access_token: token, expires_in, user } = await response.json()
  const headers = { Authorization: `Bearer ${token}` }
  const ask = (path: string) => request.get(`${API}${path}`, { headers })
  /** The time of day (IST) for this user only: other tests run at the same time. */
  const setClock = async (at: string) => {
    expect((await request.post(`${API}/_test/clock?at=${at}`, { headers })).ok()).toBe(true)
  }
  await setClock('13:00')
  return {
    email: user.email as string,
    token: token as string,
    session: JSON.stringify({ token, expiresAt: Date.now() + expires_in * 1000, user }),
    ask,
    setClock,
    /** What the server says, to compare with the screen. */
    get: async (path: string) => {
      const answer = await ask(path)
      expect(answer.ok(), await answer.text()).toBe(true)
      return answer.json()
    },
    post: (path: string, data: object = {}) => request.post(`${API}${path}`, { headers, data }),
  }
}
export type Shopper = Awaited<ReturnType<typeof registerUser>>

/** A new user whose session is already in the browser, as the login page saves it. */
export async function logInNewUser(page: Page, profile: object = {}): Promise<Shopper> {
  const shopper = await registerUser(page.request, profile)
  // Only once: a later logout or a new login in the test must stay as it is.
  await page.goto('/login')
  await page.evaluate((value) => localStorage.setItem('twiggy.session', value), shopper.session)
  return shopper
}

interface FoundDish {
  id: string
  name: string
  price: number
  restaurant_id: string
  restaurant: { name: string }
}

/** Two different dishes of one open restaurant that suit this user, cheapest first. */
export async function findDishes(shopper: Shopper): Promise<[FoundDish, FoundDish]> {
  const { items } = (await shopper.get('/api/dishes?limit=100&sort=price')) as {
    items: FoundDish[]
  }
  for (const first of items) {
    const second = items.find(
      (dish) => dish.restaurant_id === first.restaurant_id && !dish.name.startsWith(first.name),
    )
    if (second && !first.name.startsWith(second.name)) return [first, second]
  }
  throw new Error('no restaurant with two suitable dishes')
}

/** The phone layout has its navigation at the bottom. */
export async function openFromMainNavigation(page: Page, name: string): Promise<void> {
  await page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name }).click()
}

export const rupees = (amount: number) =>
  `₹${amount.toLocaleString('en-IN', {
    minimumFractionDigits: Number.isInteger(amount) ? 0 : 2,
  })}`
