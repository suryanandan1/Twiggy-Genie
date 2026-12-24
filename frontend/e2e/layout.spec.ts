import AxeBuilder from '@axe-core/playwright'
import type { Page } from '@playwright/test'
import { readdirSync, readFileSync } from 'node:fs'

import { expect, findDishes, logInNewUser, test } from './support.ts'

// Once transitions have ended. A cancelled animation counts as ended too.
const settled = (page: Page) =>
  page.evaluate(async () => {
    await Promise.allSettled(document.getAnimations().map((animation) => animation.finished))
  })

/** Problems found by the automatic accessibility checks, including contrast. */
async function audit(page: Page, onlyRules?: string[]): Promise<string[]> {
  const axe = new AxeBuilder({ page })
  if (onlyRules) axe.withRules(onlyRules)
  const { violations } = await axe.analyze()
  return violations.flatMap(({ id, nodes }) =>
    nodes.map((node) => `${id}: ${node.html.slice(0, 200)} ${node.failureSummary}`),
  )
}

/** A page fits the screen and is accessible in both themes. */
async function check(page: Page, address: string): Promise<void> {
  await page.emulateMedia({ colorScheme: 'light' })
  await page.goto(address)
  await expect(page.getByRole('main').getByRole('heading').first()).toBeVisible()
  await expect(page.locator('.MuiSkeleton-root:visible')).toHaveCount(0)
  await settled(page)
  // `soft`: go on after a problem, to report those of all pages together.
  const { scrollWidth, clientWidth } = await page.evaluate(() => document.documentElement)
  expect.soft(scrollWidth, `${address} is wider than the screen`).toBe(clientWidth)
  expect.soft(await audit(page), `${address}, light`).toEqual([])

  await page.emulateMedia({ colorScheme: 'dark' })
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
  await settled(page)
  // Only the colours are different now.
  const colours = await audit(page, ['color-contrast', 'link-in-text-block'])
  expect.soft(colours, `${address}, dark`).toEqual([])
}

test('every page fits and is accessible', async ({ page }) => {
  test.slow()
  for (const address of ['/', '/login', '/register', '/restaurants', '/no-such-page']) {
    await check(page, address)
  }

  const shopper = await logInNewUser(page)
  const [dish] = await findDishes(shopper)
  const add = () => shopper.post('/api/cart/items', { dish_id: dish.id, quantity: 1 })
  await add()
  const preview = await (await shopper.post('/api/orders/preview')).json()
  const placed = await shopper.post('/api/orders', { confirmation_id: preview.confirmation_id })
  const { reference } = await placed.json()
  await add()
  const chat = await (await shopper.post('/api/agent/conversations')).json()
  await shopper.post(`/api/agent/conversations/${chat.id}/messages`, { message: 'check out' })

  for (const address of [
    '/',
    '/restaurants',
    '/restaurants?view=dishes',
    `/restaurants/${dish.restaurant_id}`,
    '/restaurants/R999',
    '/genie',
    `/genie/${chat.id}`,
    '/cart',
    '/checkout',
    '/orders',
    `/orders/${reference}`,
    '/orders/TG-ZZZZZZZZ',
    '/profile',
    '/profile/address',
  ]) {
    await check(page, address)
  }
})

test('fits a tablet', async ({ page, isMobile }) => {
  test.skip(isMobile, 'one browser is enough')
  await page.setViewportSize({ width: 820, height: 1100 })
  await logInNewUser(page)
  for (const address of ['/', '/restaurants', '/cart', '/genie', '/profile']) {
    await check(page, address)
  }
})

test('the theme can be switched and is remembered', async ({ page }) => {
  await page.emulateMedia({ colorScheme: 'light' })
  await page.goto('/')
  const background = () => page.evaluate(() => getComputedStyle(document.body).backgroundColor)
  const light = await background()
  await page.getByRole('button', { name: 'Switch to dark theme' }).click()
  await expect.poll(background).not.toBe(light)
  const dark = await background()
  await page.reload()
  await expect(page.getByRole('button', { name: 'Switch to light theme' })).toBeVisible()
  expect(await background()).toBe(dark)
})

test('the published files contain no key, and forbid foreign scripts', () => {
  test.skip(test.info().project.name !== 'desktop', 'the same files for every screen')
  const folder = 'node_modules/.cache/e2e-dist'
  const files = readdirSync(folder, { recursive: true, encoding: 'utf8' }).filter((name) =>
    /\.(js|css|html)$/.test(name),
  )
  expect(files.length).toBeGreaterThan(5)
  for (const name of files) {
    expect(readFileSync(`${folder}/${name}`, 'utf8'), name).not.toMatch(/gsk_\w|GROQ|api\.groq/i)
  }
  const html = readFileSync(`${folder}/index.html`, 'utf8')
  expect(html).toContain('Content-Security-Policy')
  expect(html).not.toContain('unsafe-eval')
})
