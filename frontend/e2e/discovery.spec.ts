import { expect, findDishes, logInNewUser, openFromMainNavigation, test } from './support.ts'

test('searching, filtering and reading a menu', async ({ page, isMobile }) => {
  const shopper = await logInNewUser(page)
  await page.goto('/')
  await openFromMainNavigation(page, 'Restaurants')
  await expect(page.getByText(/^\d+ restaurants$/)).toBeVisible()
  await expect(page.getByText(/Always applied: Vegetarian, no peanut/)).toBeVisible()

  // Filters: a drawer on the phone, a column on wide screens.
  if (isMobile) await page.getByRole('button', { name: 'Filters' }).click()
  await page.getByRole('button', { name: 'dairy' }).click()
  await page
    .getByRole('group', { name: 'Rating' })
    .getByRole('button', { name: '4+', exact: true })
    .click()
  if (isMobile) await page.getByRole('button', { name: /^Show/ }).click()
  await expect(page).toHaveURL(/exclude_allergens=dairy&min_rating=4/)

  const expected = await shopper.get(
    '/api/restaurants?exclude_allergens=dairy&min_restaurant_rating=4',
  )
  await expect(page.getByText(`${expected.total} restaurants`)).toBeVisible()
  const cards = page.getByRole('main').getByRole('link', { name: expected.items[0].name })
  await expect(cards.first()).toBeVisible()

  // Back undoes the last filter.
  await page.goBack()
  await expect(page).not.toHaveURL(/min_rating/)

  // Dishes of all restaurants, by name.
  await page.getByRole('tab', { name: 'Dishes' }).click()
  const [dish] = await findDishes(shopper)
  await page.getByRole('searchbox').fill(dish.name)
  await page.getByRole('searchbox').press('Enter')
  await page.getByRole('link', { name: dish.restaurant.name, exact: true }).first().click()

  await expect(page.getByRole('heading', { name: dish.restaurant.name })).toBeVisible()
  const menu = await shopper.get(`/api/restaurants/${dish.restaurant_id}/menu?limit=100`)
  const dishes = page.getByRole('region', { name: 'Menu' }).getByRole('listitem')
  await expect(dishes).toHaveCount(menu.total)
  await page.getByRole('switch').click()
  await expect(dishes).toHaveCount(menu.total + menu.hidden_dish_count)
  await expect(page.getByText(/Contains peanut|Does not fit your diet/).first()).toBeVisible()
})

test('at night only closed restaurants are left, and they cannot be ordered from', async ({
  page,
}) => {
  const shopper = await logInNewUser(page)
  await shopper.setClock('04:00')
  await page.goto('/restaurants')
  await expect(page.getByText('Nothing open matches right now')).toBeVisible()

  await page.getByRole('button', { name: 'Include closed restaurants' }).click()
  await expect(page.getByText(/Closed.*10:00 IST/).first()).toBeVisible()
  await page.getByRole('main').getByRole('heading', { level: 2 }).first().click()
  await expect(page.getByRole('heading', { name: 'Menu' })).toBeVisible()
  await expect(page.getByText('Closed now').first()).toBeVisible()
  await expect(page.getByRole('button', { name: /^Add / })).toHaveCount(0)
})

test('visitors can look around and are asked to log in to order', async ({ page }) => {
  await page.goto('/restaurants')
  await page.getByRole('main').getByRole('heading', { level: 2 }).first().click()
  await page.getByRole('link', { name: 'Log in to add' }).first().click()
  await expect(page.getByRole('heading', { name: 'Log in' })).toBeVisible()
})
