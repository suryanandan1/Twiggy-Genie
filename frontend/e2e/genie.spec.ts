import { expect, findDishes, logInNewUser, registerUser, rupees, test } from './support.ts'

// The model here is a stand-in that follows fixed rules (see
// backend/tests/e2e_server.py). Everything around it is the real thing: the
// event stream, the MCP tools, the cart, the approvals and the saved chats.

test('ordering in a conversation', async ({ page, isMobile }) => {
  const shopper = await logInNewUser(page, { default_budget: 1900 })
  const [dish, other] = await findDishes(shopper)
  const box = page.getByRole('textbox')
  const chat = page.getByRole('log')
  const say = async (text: string) => {
    await box.fill(text)
    await page.getByRole('button', { name: 'Send' }).click()
  }

  // Said on the home page, and carried into a chat.
  await page.goto('/')
  await say(`order two ${dish.name} from ${dish.restaurant.name}`)
  await expect(page).toHaveURL(/\/genie/)
  if (await page.getByRole('button', { name: 'Send' }).isEnabled()) {
    await page.getByRole('button', { name: 'Send' }).click()
  }
  await expect(chat).toContainText(`Your cart has 2 x ${dish.name}`)

  // What the genie did: closed at first, readable, and without secrets.
  const trace = chat.locator('details').first()
  await trace.getByText('Used 2 tools').click()
  await expect(trace).toContainText('search_restaurants')
  await expect(trace).toContainText('add_to_cart')
  await expect(trace).toContainText(`dish id: ${dish.id}`)

  await say('make it 3')
  await expect(chat).toContainText(`Your cart has 3 x ${dish.name}`)
  await say(`swap it for ${other.name}`)
  await expect(chat).toContainText(`Your cart has 3 x ${other.name}`)

  // The cart next to the chat (a drawer on the phone) shows the same.
  const { pricing } = await shopper.get('/api/cart')
  if (isMobile)
    await page
      .getByRole('main')
      .getByRole('button', { name: rupees(pricing.total) })
      .click()
  const cart = page.getByRole('region', { name: 'Your cart' })
  await expect(cart.getByRole('group', { name: `Quantity of ${other.name}` })).toContainText('3')
  await expect(cart).toContainText(rupees(pricing.total))
  if (isMobile) await page.getByRole('button', { name: 'Back to the chat' }).click()

  await say('check out')
  const card = page.getByRole('region', { name: 'Order preview' })
  await expect(card).toContainText(`3 × ${other.name}`)
  expect((await shopper.get('/api/orders')).orders).toEqual([])

  // Changed after all: the preview must not be ordered any more.
  if (!isMobile) {
    await cart.getByRole('button', { name: /^One less/ }).click()
    await expect(card).toContainText('Your cart changed after this preview')
    await expect(card.getByRole('button', { name: /^Place order/ })).toHaveCount(0)
    await say('check out')
    await expect(card).toContainText(`2 × ${other.name}`)
  }
  await card.getByRole('button', { name: /^Place order for/ }).click()
  await expect(page.getByText(/^Order TG-\w+ is placed$/)).toBeVisible()
  const { orders } = await shopper.get('/api/orders')
  expect(orders).toHaveLength(1)

  // The whole conversation is still there after a reload.
  await page.reload()
  await expect(chat).toContainText(`order two ${dish.name}`)
  await expect(
    page.getByRole('heading', { name: `Order ${orders[0].reference} is placed` }),
  ).toBeVisible()
  const shown = await page.locator('body').innerText()
  expect(shown).not.toContain(shopper.token)
  expect(shown).not.toMatch(/tgc_|eyJ/)

  await page.getByRole('link', { name: 'Track order' }).click()
  await expect(page.getByRole('heading', { name: `Order ${orders[0].reference}` })).toBeVisible()
})

test('two approvals above ₹2,000, also in the chat', async ({ page }) => {
  const shopper = await logInNewUser(page, { default_budget: null })
  const [dish] = await findDishes(shopper)
  await shopper.post('/api/cart/items', {
    dish_id: dish.id,
    quantity: Math.min(50, Math.ceil(2100 / dish.price)),
  })
  // Read everything the browser receives from the agent.
  const received: string[] = []
  await page.route(/\/api\/agent\/conversations\/./, async (route) => {
    const answer = await route.fetch()
    const body = await answer.text()
    received.push(body)
    await route.fulfill({ response: answer, body })
  })
  await page.goto('/genie')
  await page.getByRole('textbox').fill('check out')
  await page.getByRole('textbox').press('Enter')

  await page.getByRole('button', { name: 'Confirm, step 1 of 2' }).click()
  const order = page.getByRole('button', { name: /^Place order for/ })
  await expect(order).toBeDisabled()
  expect((await shopper.get('/api/orders')).orders).toEqual([])

  await page.getByRole('checkbox', { name: /^Yes, I want to order/ }).check()
  await order.click()
  await expect(page.getByText(/^Order TG-\w+ is placed$/)).toBeVisible()

  // The previews were in there, but never the ids that can place an order.
  expect(received.join()).toContain('event: confirmation_request')
  expect(received.join()).not.toContain('tgc_')
})

test('questions, trouble and a lost connection', async ({ page }) => {
  const shopper = await logInNewUser(page)
  await page.goto('/genie')
  const box = page.getByRole('textbox')
  const chat = page.getByRole('log')
  const idle = () => expect(chat).toHaveAttribute('aria-busy', 'false')
  await box.fill('something nice')
  await box.press('Enter')
  await expect(chat).toContainText('What are you in the mood for?')
  await expect(page.getByRole('button', { name: 'order one Rasmalai' })).toBeVisible()

  // The provider fails: the reason is shown, and trying again is one click.
  await idle()
  await box.fill('model down')
  await box.press('Enter')
  await expect(page.getByRole('button', { name: 'Try again' })).toBeVisible()

  // The network fails before the message gets out. It is not sent by itself.
  await page.route('**/messages', (route) => route.abort())
  await box.fill('hello')
  await box.press('Enter')
  await expect(chat).toContainText('Your message did not reach the genie.')
  await page.unroute('**/messages')
  await page.getByRole('button', { name: 'Try again' }).click()
  await expect(chat).toContainText('You said: hello')

  // The network fails during the answer. The reply arrives anyway, once.
  await idle()
  await page.route('**/messages', async (route) => {
    const answer = await route.fetch()
    const start = (await answer.text()).slice(0, 200)
    await route.fulfill({ response: answer, body: start })
  })
  await box.fill('are you there')
  await box.press('Enter')
  await expect(chat).toContainText('You said: are you there')
  await idle()
  const id = page.url().split('/').at(-1)
  const saved = await shopper.get(`/api/agent/conversations/${id}`)
  const said = saved.messages.filter(
    (message: { role: string; content: string }) => message.content === 'are you there',
  )
  expect(said).toHaveLength(1)
})

test('chats can be found again and deleted, and belong to one user', async ({ page, isMobile }) => {
  await logInNewUser(page)
  await page.goto('/genie')
  await page.getByRole('textbox').fill('hello')
  await page.getByRole('textbox').press('Enter')
  await expect(page.getByRole('log')).toContainText('You said: hello')
  const address = page.url()

  const stranger = await registerUser(page.request)
  const id = address.split('/').at(-1)
  expect((await stranger.ask(`/api/agent/conversations/${id}`)).status()).toBe(404)

  await page.getByRole('link', { name: 'New chat', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'What do you feel like eating?' })).toBeVisible()
  const openList = async () => {
    if (isMobile) await page.getByRole('button', { name: 'Chats' }).click()
  }
  await openList()
  await page.getByRole('link', { name: /^hello/ }).click()
  await expect(page).toHaveURL(address)
  await expect(page.getByRole('log')).toContainText('You said: hello')

  await openList()
  await page.getByRole('button', { name: 'Delete chat: hello' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Delete chat', exact: true }).click()
  await expect(page.getByText('Your chats are kept here.').filter({ visible: true })).toBeVisible()
  await page.goto(address)
  await expect(page.getByText('This chat does not exist')).toBeVisible()
})
