import {
  expect,
  findDishes,
  logInNewUser,
  openFromMainNavigation,
  rupees,
  test,
} from './support.ts'

test('from a menu to the front door', async ({ page, isMobile }) => {
  const shopper = await logInNewUser(page)
  const [dish, other] = await findDishes(shopper)

  await page.goto(`/restaurants/${dish.restaurant_id}`)
  await page.getByRole('button', { name: `Add ${dish.name}`, exact: true }).click()
  await expect(page.getByText(`Added ${dish.name}`)).toBeVisible()
  // The button turns into − 1 +. Two quick clicks are one change.
  const quantity = page.getByRole('main').getByRole('group', { name: `Quantity of ${dish.name}` })
  await quantity
    .first()
    .getByRole('button', { name: /^One more/ })
    .dblclick()
  await expect(quantity.first()).toContainText('2')

  if (isMobile) await openFromMainNavigation(page, 'Cart')
  else await page.getByRole('banner').getByRole('link', { name: /Cart$/ }).click()
  await page.getByRole('button', { name: `Replace ${dish.name}` }).click()
  await page.getByRole('dialog').getByRole('button', { name: other.name }).first().click()
  const cart = page.getByRole('region', { name: 'Your order so far' })
  await expect(cart.getByRole('heading', { name: other.name })).toBeVisible()

  // The amounts on screen are the server's.
  const { pricing, item_count: portions } = await shopper.get('/api/cart')
  expect(portions).toBe(2)
  for (const amount of [pricing.subtotal, pricing.taxes, pricing.delivery_fee, pricing.total]) {
    await expect(cart.getByText(rupees(amount), { exact: true }).first()).toBeVisible()
  }

  await cart.getByRole('link', { name: 'Review order' }).click()
  await expect(page.getByRole('region', { name: 'Order preview' })).toContainText(
    `2 × ${other.name}`,
  )
  await page.getByRole('button', { name: `Place order for ${rupees(pricing.total)}` }).click()

  await expect(page.getByRole('heading', { name: /^Order TG-/ })).toBeVisible()
  const steps = page.getByRole('list', { name: 'Order progress' }).getByRole('listitem')
  await expect(steps).toHaveText([
    /Order placed13:0\d IST/,
    /Accepted by the restaurantabout 13:0\d IST/,
    /Being prepared/,
    /Out for delivery/,
    /Deliveredabout 1[34]:\d\d IST/,
  ])
  await expect(page.getByRole('button', { name: 'Cancel order' })).toBeVisible()

  // Time passes on the server; the page follows by itself.
  const current = steps.and(page.locator('[aria-current=step]'))
  await shopper.setClock('13:04')
  await expect(current).toContainText('Being prepared', { timeout: 15_000 })
  await expect(page.getByRole('button', { name: 'Cancel order' })).toHaveCount(0)
  await shopper.setClock('15:00')
  await expect(current).toContainText('Delivered', { timeout: 15_000 })
  await expect(page.getByText(/^Delivered at 1[34]:\d\d IST$/)).toBeVisible()

  await openFromMainNavigation(page, 'Orders')
  await expect(page.getByRole('main').getByRole('link')).toHaveCount(1)
  await expect(page.getByRole('main').getByRole('link')).toContainText('Delivered')
  expect((await shopper.get('/api/cart')).item_count).toBe(0)
})

test('a budget is a hard limit until the user allows more for one order', async ({ page }) => {
  const shopper = await logInNewUser(page, { default_budget: 400 })
  const [dish] = await findDishes(shopper)
  await page.goto(`/restaurants/${dish.restaurant_id}`)
  const main = page.getByRole('main')
  await main.getByRole('button', { name: `Add ${dish.name}`, exact: true }).click()
  const more = main.getByRole('button', { name: `One more ${dish.name}` }).first()
  const dialog = page.getByRole('dialog', { name: 'This goes above your budget' })
  while (!(await dialog.isVisible())) {
    await expect(more.or(dialog)).toBeEnabled()
    if (await dialog.isVisible()) break
    const before = await shopper.get('/api/cart')
    await more.click()
    await expect
      .poll(async () => (await dialog.isVisible()) || (await shopper.get('/api/cart')).version)
      .not.toBe(before.version)
  }
  const refused = await shopper.get('/api/cart')
  expect(refused.pricing.total).toBeLessThanOrEqual(400)

  await dialog.getByRole('button', { name: /^Allow up to/ }).click()
  await expect(dialog).toBeHidden()
  await expect
    .poll(async () => (await shopper.get('/api/cart')).item_count)
    .toBe(refused.item_count + 1)
  const allowed = await shopper.get('/api/cart')
  expect(allowed.budget.source).toBe('order_budget_authorization')
  expect((await shopper.get('/api/profile')).default_budget).toBe(400) // the profile is unchanged
})

test('above ₹2,000 one approval is not enough, and an old preview orders nothing', async ({
  page,
}) => {
  const shopper = await logInNewUser(page, { default_budget: null })
  const [dish] = await findDishes(shopper)
  await shopper.post('/api/cart/items', {
    dish_id: dish.id,
    quantity: Math.min(50, Math.ceil(2100 / dish.price)),
  })
  await page.goto('/checkout')
  await page.getByRole('button', { name: 'Confirm, step 1 of 2' }).dblclick()
  const order = page.getByRole('button', { name: /^Place order for/ })
  await expect(order).toBeDisabled()
  expect((await shopper.get('/api/orders')).orders).toEqual([])

  // The user goes for a coffee. The preview is valid for five minutes.
  await shopper.setClock('13:10')
  await page.getByRole('checkbox', { name: /^Yes, I want to order/ }).check()
  await order.click()
  await expect(page.getByRole('main').getByRole('alert')).toContainText(/expired/i)
  expect((await shopper.get('/api/orders')).orders).toEqual([])

  await page.getByRole('button', { name: 'Check the order again' }).click()
  await page.getByRole('button', { name: 'Confirm, step 1 of 2' }).click()
  await page.getByRole('checkbox', { name: /^Yes, I want to order/ }).check()
  await order.click()
  await expect(page.getByRole('heading', { name: /^Order TG-/ })).toBeVisible()
  expect((await shopper.get('/api/orders')).orders).toHaveLength(1)
})

test('an order can be cancelled until cooking starts', async ({ page }) => {
  const shopper = await logInNewUser(page)
  const [dish] = await findDishes(shopper)
  await shopper.post('/api/cart/items', { dish_id: dish.id, quantity: 1 })
  await page.goto('/checkout')
  await page.getByRole('button', { name: /^Place order for/ }).click()

  await page.getByRole('button', { name: 'Cancel order' }).click()
  const dialog = page.getByRole('dialog', { name: 'Cancel this order?' })
  await dialog.getByLabel('Reason (optional)').fill('Ordered by mistake')
  await dialog.getByRole('button', { name: 'Cancel order' }).click()

  await expect(page.getByText('Cancelled: Ordered by mistake')).toBeVisible()
  const steps = page.getByRole('list', { name: 'Order progress' }).getByRole('listitem')
  await expect(steps).toHaveCount(2)
  await expect(steps.last()).toContainText('Cancelled')
  expect((await shopper.get('/api/orders')).orders[0].status).toBe('cancelled')
})
