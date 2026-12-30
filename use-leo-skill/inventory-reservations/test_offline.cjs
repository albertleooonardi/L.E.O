// One browser goes offline, queues requests, reloads, and syncs.
// Needs Node and Playwright with Chromium. See README.md.
const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const { mkdtempSync, rmSync } = require('node:fs');
const { tmpdir } = require('node:os');
const { join } = require('node:path');
const { createInterface } = require('node:readline');
const { chromium } = require('playwright');

const shots = process.argv[2]; // Optional folder for screenshots.

async function main() {
  const folder = mkdtempSync(join(tmpdir(), 'inventory-'));
  const server = spawn('python3', [
    join(__dirname, 'server.py'), '--port', '0', '--db', join(folder, 'inventory.db'),
  ]);
  const hits = []; // The server's own request log.
  createInterface({ input: server.stderr }).on('line', (line) => hits.push(line));
  let browser;
  try {
    const url = await new Promise((resolve, reject) => {
      createInterface({ input: server.stdout }).once('line', (line) => resolve(line.split(' ').pop()));
      server.once('exit', () => reject(new Error(`Server exited: ${hits.join('\n')}`)));
    });
    // Asked from Node, so it works while the browser is offline.
    const serverStock = async () => (await (await fetch(`${url}/api/stock`)).json()).items[0].available;

    browser = await chromium.launch({ channel: process.env.BROWSER_CHANNEL });
    const context = await browser.newContext({ viewport: { width: 720, height: 900 } });
    const page = await context.newPage();
    const errors = [];
    page.on('pageerror', (error) => errors.push(error.message));

    const reserve = async (quantity) => {
      await page.getByLabel('Quantity').fill(String(quantity));
      await page.getByRole('button', { name: 'Reserve' }).click();
    };
    const statuses = () => page.locator('#requests .status').allTextContents();
    const stored = () => page.evaluate(() => Object.keys(localStorage)
      .filter((key) => key.startsWith('request:'))
      .map((key) => JSON.parse(localStorage.getItem(key)))
      .sort((a, b) => a.created_at - b.created_at));
    const shot = (name) => shots && page.screenshot({ path: join(shots, `${name}.png`), fullPage: true });

    // Online: stock is shown and the page is ready for offline use.
    await page.goto(url);
    await page.getByText('Connected', { exact: true }).waitFor();
    assert.equal(await page.locator('#stock dd').textContent(), '3');
    await page.evaluate(() => navigator.serviceWorker.ready);
    await page.waitForFunction(() => navigator.serviceWorker.controller);

    // Offline: 2 units should fit, 5 should not. Both must wait.
    await context.setOffline(true);
    await page.getByText('Offline.').waitFor();
    await page.waitForTimeout(300);
    const hitsBefore = hits.length;
    await reserve(2);
    await reserve(5);
    assert.deepEqual(await statuses(), ['Pending', 'Pending']);
    const queued = await stored();
    assert.deepEqual(queued.map((r) => [r.quantity, r.status]), [[2, 'pending'], [5, 'pending']]);
    assert.notEqual(queued[0].operation_id, queued[1].operation_id);

    // Reload while still offline, then outlast an automatic retry.
    await page.reload();
    await page.getByText('Offline.').waitFor();
    await page.waitForTimeout(6000);
    assert.deepEqual(await statuses(), ['Pending', 'Pending']);
    assert.deepEqual(await stored(), queued);
    assert.match(await page.locator('#stock-note').textContent(), /Last known stock/);
    // Chrome's own update check for the service worker ignores Playwright's
    // offline mode. Nothing else may reach the server.
    const leaked = hits.slice(hitsBefore).filter((line) => !line.includes('"GET /sw.js '));
    assert.deepEqual(leaked, [], 'the browser was not really offline');
    assert.equal(await serverStock(), 3);
    await shot('offline');

    // Back online, but the first reply is lost after the server has acted.
    const sent = [];
    await context.route('**/api/reservations', async (route) => {
      sent.push(route.request().postDataJSON());
      const response = await route.fetch();
      if (sent.length > 1) return route.fulfill({ response });
      assert.equal(response.status(), 200);
      await route.abort();
      assert.deepEqual(await statuses(), ['Pending', 'Pending']);
    });
    await context.setOffline(false);
    await page.locator('.accepted').waitFor({ timeout: 15000 });
    await page.locator('.rejected').waitFor({ timeout: 15000 });
    await page.getByText('Connected', { exact: true }).waitFor();

    const [first, second] = queued.map(({ sku, quantity, operation_id }) => ({ sku, quantity, operation_id }));
    assert.deepEqual(sent, [first, first, second], 'retries must reuse the original IDs');
    assert.deepEqual(await statuses(), ['Rejected', 'Accepted']); // Newest first.
    assert.equal(await serverStock(), 1);
    await page.waitForFunction(() => document.querySelector('#stock dd').textContent === '1');
    await shot('synced');

    // Results survive a reload and are not sent again.
    await page.reload();
    await page.getByText('Connected', { exact: true }).waitFor();
    assert.deepEqual(await statuses(), ['Rejected', 'Accepted']);
    assert.equal(sent.length, 3);
    assert.deepEqual(errors, []);
    console.log('PASS: offline, queue, reload, sync');
  } finally {
    await browser?.close();
    server.removeAllListeners('exit');
    server.kill();
    rmSync(folder, { recursive: true, force: true });
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
