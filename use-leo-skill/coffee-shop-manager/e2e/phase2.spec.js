import { devices, expect, test } from '@playwright/test'
import { evidence, fitsWidth, person, scan, Shop, signIn } from './shop.js'

const shop = new Shop(8792)
test.beforeAll(() => shop.start())
test.afterAll(() => shop.kill())
const { viewport, userAgent, deviceScaleFactor, isMobile, hasTouch } = devices['iPhone 13']
const phone = { viewport, userAgent, deviceScaleFactor, isMobile, hasTouch }

test('one guest QR order, from placement through payment, preparation, and closure', async ({ browser }) => {
  const manager = await person(browser, shop)
  const cashier = await person(browser, shop)
  const barista = await person(browser, shop)
  const guest = await person(browser, shop, phone)
  await Promise.all([signIn(manager, 'manager'), signIn(cashier, 'cashier'), signIn(barista, 'barista')])
  await expect(barista.getByText('All caught up')).toBeVisible()

  // Placement, from the code itself.
  await manager.getByRole('link', { name: 'Table codes' }).click()
  const url = await scan(manager.getByAltText('QR code for Table 2'))
  await guest.goto(url)
  await guest.getByRole('button', { name: 'Add Latte', exact: true }).click()
  await guest.getByRole('button', { name: 'Add Espresso', exact: true }).click()
  await guest.getByLabel('Your name (optional)').fill('Priya')
  await guest.getByRole('button', { name: 'Place order' }).click()
  await expect(guest.getByText('Awaiting payment')).toBeVisible()

  // Payment.
  const card = cashier.getByRole('listitem', { name: 'Order 1' })
  await expect(card).toContainText('Table 2, Priya')
  await expect(barista.getByText('All caught up')).toBeVisible()
  await cashier.screenshot({ path: evidence('cashier.png') })
  await card.getByRole('button', { name: 'Record $7.75 payment' }).click()
  await expect(cashier.getByRole('region', { name: 'Being made' })).toContainText('0 of 2 drinks ready')
  await expect(guest.getByRole('heading', { name: 'Making your drinks' })).toBeVisible()

  // Preparation, one drink at a time, with a server restart in the middle.
  await expect(barista.getByRole('heading', { name: '2 drinks to make' })).toBeVisible()
  await barista.getByRole('button', { name: 'Mark ready' }).first().click()
  await expect(guest.getByText('1 of 2 drinks ready.')).toBeVisible()
  await barista.waitForTimeout(800) // let the mug finish filling
  await barista.screenshot({ path: evidence('barista.png') })
  await guest.screenshot({ path: evidence('guest-one-ready-phone.png') })
  await shop.kill()
  await expect(barista.getByRole('alert')).toContainText("Can't reach the shop")
  await shop.start()
  await expect(barista.getByRole('alert')).toHaveCount(0)
  await barista.getByRole('button', { name: 'Mark ready' }).click()
  await expect(barista.getByText('All caught up')).toBeVisible()
  await expect(guest.getByRole('heading', { name: 'Your order is ready' })).toBeVisible()
  await guest.waitForTimeout(800)
  await guest.screenshot({ path: evidence('guest-ready-phone.png') })

  // Closure.
  await cashier.getByRole('button', { name: 'Close order' }).click()
  await expect(cashier.getByText('No orders are ready yet.')).toBeVisible()
  await expect(guest.getByRole('heading', { name: 'Order complete' })).toBeVisible()

  // The manager sees one sale and the right credit.
  await manager.getByRole('link', { name: 'Dashboard' }).click()
  await expect(manager.getByText(/\$7\.75 from 1 paid order,/)).toBeVisible()
  await expect(manager.getByRole('button', { name: '1 Closed' })).toBeVisible()
  await expect(manager.getByRole('region', { name: 'Payments by cashier' }).getByRole('row', { name: /Cass Okoro 1 \$7\.75/ })).toBeVisible()
  await expect(manager.getByRole('region', { name: 'Drinks made by barista' }).getByRole('row', { name: /Bo Lindqvist 2/ })).toBeVisible()
  const log = manager.getByRole('listitem', { name: 'Order 1' })
  await expect(log).toContainText('taken by Cass Okoro')
  await expect(log).toContainText('2 of 2 drinks made by Bo Lindqvist')
  await expect(manager.getByRole('listitem', { name: 'Beans' })).toContainText('1,982 g')
  await expect(manager.getByRole('listitem', { name: 'Milk' })).toContainText('4,800 ml')
  await manager.screenshot({ path: evidence('manager.png'), fullPage: true })

  // Staff screens on a phone.
  for (const [page, name] of [[manager, 'manager'], [cashier, 'cashier'], [barista, 'barista']]) {
    await page.setViewportSize(viewport)
    expect(await fitsWidth(page), `${name} fits a phone`).toBe(true)
  }
  await manager.screenshot({ path: evidence('manager-phone.png'), fullPage: true })
  for (const p of [manager, cashier, barista, guest]) expect(p.problems).toEqual([])
})

test('cashier creates a walk-in order', async ({ browser }) => {
  const cashier = await person(browser, shop)
  await signIn(cashier, 'cashier')
  await cashier.getByRole('link', { name: 'New walk-in order' }).click()
  await cashier.getByRole('button', { name: 'Add Mocha', exact: true }).click()
  await cashier.getByLabel('Customer name (optional)').fill('Lee')
  await cashier.getByRole('button', { name: 'Create order' }).click()
  await expect(cashier.getByRole('region', { name: 'Take payment' })).toContainText('Walk-in, Lee')
  expect(cashier.problems).toEqual([])
})
