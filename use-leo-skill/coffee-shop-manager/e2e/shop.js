// Starts the real server on a fresh database, and reads QR codes the way a phone does.
import { spawn } from 'node:child_process'
import { mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { expect } from '@playwright/test'
import jsQR from 'jsqr'
import { PNG } from 'pngjs'

const root = resolve(import.meta.dirname, '..')
export const evidence = name => join(root, 'evidence', name)

export class Shop {
  constructor(port) {
    this.url = `http://127.0.0.1:${port}`
    this.port = port
    this.db = join(mkdtempSync(join(tmpdir(), 'tincup-')), 'shop.db')
  }
  async start() {
    this.process = spawn(join(root, '.venv/bin/python'),
      ['-m', 'uvicorn', 'shop.main:app', '--port', String(this.port), '--log-level', 'warning'],
      { cwd: join(root, 'backend'), env: { ...process.env, COFFEE_DB: this.db }, stdio: 'inherit' })
    let exited = false
    this.process.once('exit', () => { exited = true })
    for (let i = 0; i < 100; i++) {
      if (exited) throw new Error('server exited during startup')
      try { if ((await fetch(`${this.url}/api/menu`)).ok) return } catch { /* not up yet */ }
      await new Promise(r => setTimeout(r, 100))
    }
    throw new Error('server did not start')
  }
  async kill() {
    const gone = new Promise(r => this.process.once('exit', r))
    this.process.kill('SIGKILL')
    await gone
  }
}

/** A separate browser profile per person, with page errors collected. */
export async function person(browser, shop, options = {}) {
  const context = await browser.newContext({ baseURL: shop.url, ...options })
  const page = await context.newPage()
  page.problems = []
  page.on('pageerror', e => page.problems.push(e.message))
  return page
}

export async function signIn(page, who) {
  await page.goto('/sign-in')
  await page.getByLabel('Email').fill(`${who}@tincup.test`)
  await page.getByLabel('Password').fill('tincup-demo')
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Sign out' })).toBeVisible()
}

export async function scan(image) {
  const png = PNG.sync.read(await image.screenshot())
  const code = jsQR(new Uint8ClampedArray(png.data), png.width, png.height)
  expect(code, 'QR code should decode').not.toBeNull()
  return code.data
}

export const fitsWidth = page => page.evaluate(() =>
  document.documentElement.scrollWidth <= document.documentElement.clientWidth)
