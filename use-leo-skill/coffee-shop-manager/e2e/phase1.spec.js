import { devices, expect, test } from '@playwright/test'
import { evidence, fitsWidth, person, scan, Shop, signIn } from './shop.js'

const shop = new Shop(8791)
test.beforeAll(() => shop.start())
test.afterAll(() => shop.kill())
const { viewport, userAgent, deviceScaleFactor, isMobile, hasTouch } = devices['iPhone 13']
const phone = { viewport, userAgent, deviceScaleFactor, isMobile, hasTouch }

test('guest scans a printed table code, orders, and tracks', async ({ browser }) => {
  const manager = await person(browser, shop)
  await signIn(manager, 'manager')
  await manager.goto('/manager/tables')
  const url = await scan(manager.getByAltText('QR code for Table 3'))
  expect(url).toContain(`${shop.url}/t/`)
  await manager.screenshot({ path: evidence('table-codes.png') })

  const guest = await person(browser, shop, phone)
  await guest.goto(url)
  await expect(guest.getByRole('heading', { name: 'Table 3' })).toBeVisible()
  await guest.getByRole('button', { name: 'Add Latte', exact: true }).click()
  await guest.getByRole('button', { name: 'Add another Latte' }).click()
  await guest.getByRole('button', { name: 'Add Espresso', exact: true }).click()
  await guest.getByLabel('Your name (optional)').fill('Priya')
  await expect(guest.getByText('$12.50')).toBeVisible()
  expect(await fitsWidth(guest)).toBe(true)
  await guest.screenshot({ path: evidence('guest-menu-phone.png') })
  await guest.getByRole('button', { name: 'Place order' }).click()
  await expect(guest.getByRole('heading', { name: 'Pay at the counter' })).toBeVisible()
  await expect(guest).toHaveURL(/\/track\/[\w-]{43}$/)
  expect(await fitsWidth(guest)).toBe(true)
  await guest.screenshot({ path: evidence('guest-tracking-phone.png') })
  await guest.goto('/track/not-a-real-link')
  await expect(guest.getByRole('alert')).toContainText("can't find that order")
  expect([...manager.problems, ...guest.problems]).toEqual([])
})

test('guest becomes a member, orders pickup, and keeps history private', async ({ browser }) => {
  const join = async name => {
    const page = await person(browser, shop)
    await page.goto('/')
    await page.getByRole('link', { name: 'Become a member' }).click()
    await page.getByLabel('Name').fill(name)
    await page.getByLabel('Email').fill(`${name.toLowerCase()}@example.test`)
    await page.getByLabel('Password').fill('long-enough')
    await page.getByRole('button', { name: 'Create account' }).click()
    await expect(page.getByRole('heading', { name: 'Order for pickup' })).toBeVisible()
    return page
  }
  const ana = await join('Ana')
  await ana.getByRole('button', { name: 'Add Mocha', exact: true }).click()
  await ana.getByRole('button', { name: 'Place order' }).click()
  await expect(ana.getByRole('heading', { name: 'Pay at the counter' })).toBeVisible()
  const orderUrl = ana.url()
  await ana.getByRole('link', { name: 'Your orders' }).click()
  await expect(ana.getByRole('link', { name: /Order \d+/ })).toHaveCount(1)
  await ana.screenshot({ path: evidence('member-history.png') })

  const ben = await join('Ben')
  await ben.goto(orderUrl)
  await expect(ben.getByRole('alert')).toContainText("can't find that order")
  await ben.goto('/manager/tables')
  await expect(ben).toHaveURL(/\/pickup$/)
  expect([...ana.problems, ...ben.problems]).toEqual([])
})
