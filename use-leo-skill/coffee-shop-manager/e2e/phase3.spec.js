import { devices, expect, test } from '@playwright/test'
import { evidence, fitsWidth, person, scan, Shop, signIn } from './shop.js'

const shop = new Shop(8793)
test.beforeAll(() => shop.start())
test.afterAll(() => shop.kill())
const { viewport, userAgent, deviceScaleFactor, isMobile, hasTouch } = devices['iPhone 13']
const phone = { viewport, userAgent, deviceScaleFactor, isMobile, hasTouch }

test('guest latte waits for milk, then becomes ready and shows on the dashboard', async ({ browser }) => {
  const [manager, cashier, barista, shelf] = await Promise.all([1, 2, 3, 4].map(() => person(browser, shop)))
  const guest = await person(browser, shop, phone)
  await Promise.all([signIn(manager, 'manager'), signIn(cashier, 'cashier'), signIn(barista, 'barista'), signIn(shelf, 'barista')])

  // The guest orders from the table code.
  await manager.goto('/manager/tables')
  await guest.goto(await scan(manager.getByAltText('QR code for Table 1')))
  await guest.getByRole('button', { name: 'Add Latte', exact: true }).click()
  await guest.getByLabel('Your name (optional)').fill('Priya')
  await guest.screenshot({ path: evidence('flow-1-guest-orders.png') })
  await guest.getByRole('button', { name: 'Place order' }).click()
  await expect(guest.getByRole('heading', { name: 'Pay at the counter' })).toBeVisible()
  await guest.screenshot({ path: evidence('flow-2-guest-awaiting-payment.png') })
  await expect(cashier.getByRole('listitem', { name: 'Order 1' })).toContainText('Table 1, Priya')
  await cashier.screenshot({ path: evidence('flow-3-cashier-takes-payment.png') })
  await cashier.getByRole('button', { name: 'Record $4.75 payment' }).click()

  // A count finds too little milk for one latte.
  const milk = page => page.getByRole('listitem', { name: 'Milk' })
  const beans = page => page.getByRole('listitem', { name: 'Beans' })
  await shelf.getByRole('link', { name: 'Stock' }).click()
  await shelf.getByText('Count', { exact: true }).click()
  await shelf.getByLabel('Ingredient').selectOption('Milk')
  await shelf.getByLabel('Amount counted on the shelf (ml)').fill('150')
  await shelf.getByRole('button', { name: 'Set stock to this count' }).click()
  await expect(shelf.getByRole('status')).toHaveText('Saved. Milk is now at 150 ml.')
  await expect(milk(shelf)).toContainText('Low')

  // The attempt is refused beside the drink, which stays open, and neither level moves.
  await barista.getByRole('button', { name: 'Mark ready' }).click()
  await expect(barista.getByRole('alert')).toContainText('200 ml of milk (150 ml left)')
  await expect(barista.getByRole('button', { name: 'Mark ready' })).toBeEnabled()
  await barista.screenshot({ path: evidence('flow-4-barista-short-of-milk.png') })
  await expect(guest.getByRole('heading', { name: 'Making your drinks' })).toBeVisible()
  await guest.screenshot({ path: evidence('flow-5-guest-being-made.png') })
  await shelf.reload()
  await expect(milk(shelf)).toContainText('150 ml')
  await expect(beans(shelf)).toContainText('2,000 g')

  // The delivery's response is lost on the way back. Sending it again must not count twice.
  await shelf.getByLabel('Ingredient').selectOption('Milk')
  await shelf.getByLabel('Amount received (ml)').fill('1000')
  await shelf.getByLabel('Note (optional)').fill('Morning delivery')
  await shelf.route('**/api/barista/stock', async route => {
    if (route.request().method() !== 'POST') return route.fallback()
    await route.fetch()
    await route.abort()
  })
  await shelf.getByRole('button', { name: 'Add to stock' }).click()
  await expect(shelf.getByRole('alert')).toContainText("Can't reach the shop")
  await shelf.unroute('**/api/barista/stock')
  await shelf.getByRole('button', { name: 'Add to stock' }).click()
  await expect(shelf.getByRole('status')).toHaveText('Saved. Milk is now at 1,150 ml.')
  await shelf.screenshot({ path: evidence('barista-stock.png'), fullPage: true })

  // Ready, once.
  await barista.getByRole('button', { name: 'Mark ready' }).click()
  await expect(barista.getByText('All caught up')).toBeVisible()
  await expect(guest.getByRole('heading', { name: 'Your order is ready' })).toBeVisible()
  await guest.waitForTimeout(800) // let the mug finish filling
  await guest.screenshot({ path: evidence('flow-6-guest-ready.png') })
  await cashier.getByRole('button', { name: 'Close order' }).click()

  // 1,150 - 200 = 950 ml, which is below the 1,000 ml mark.
  await manager.goto('/manager')
  await expect(manager.getByRole('link', { name: 'Low stock: Milk' })).toBeVisible()
  await expect(milk(manager)).toContainText('950 ml')
  await expect(beans(manager)).toContainText('1,982 g')
  const used = manager.getByRole('region', { name: 'Stock used and received' })
  await expect(used.getByRole('row', { name: /Beans \(g\) -18 0 0 0/ })).toBeVisible()
  await expect(used.getByRole('row', { name: /Milk \(ml\) -200 0 \+1,000 -4,850/ })).toBeVisible()
  await expect(manager.getByRole('region', { name: 'Drinks made by barista' }).getByRole('row', { name: /Bo Lindqvist 1/ })).toBeVisible()
  await expect(manager.getByRole('button', { name: '1 Closed' })).toBeVisible()
  await manager.screenshot({ path: evidence('manager-inventory.png'), fullPage: true })

  for (const [page, name] of [[manager, 'manager'], [shelf, 'stock'], [barista, 'barista']]) {
    await page.setViewportSize(viewport)
    expect(await fitsWidth(page), `${name} fits a phone`).toBe(true)
  }
  // Every report card lines up, so no table is pushing its card wider.
  const widths = await manager.locator('section.sheet').evaluateAll(all => all.map(e => Math.round(e.getBoundingClientRect().width)))
  expect(new Set(widths).size).toBe(1)
  await manager.screenshot({ path: evidence('manager-inventory-phone.png'), fullPage: true })
  await shelf.screenshot({ path: evidence('barista-stock-phone.png'), fullPage: true })
  for (const p of [manager, cashier, barista, shelf, guest]) expect(p.problems).toEqual([])
})
