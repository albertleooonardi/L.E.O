// Two offline clients each queue 2 of 3 units, then sync. One must win.
// The accepted operation is replayed before and after a server restart.
// Needs Node and Playwright with Chromium. See README.md.
const assert = require('node:assert/strict');
const { execFileSync, spawn } = require('node:child_process');
const { once } = require('node:events');
const { mkdirSync, mkdtempSync, rmSync } = require('node:fs');
const { tmpdir } = require('node:os');
const { join } = require('node:path');
const { createInterface } = require('node:readline');
const { chromium } = require('playwright');

const shots = process.argv[2]; // Optional folder for screenshots.

async function startServer(db, port = 0) {
  const child = spawn('python3', [join(__dirname, 'server.py'), '--port', String(port), '--db', db]);
  const hits = []; // The server's own request log.
  createInterface({ input: child.stderr }).on('line', (line) => hits.push(line));
  const exited = once(child, 'exit');
  const line = await Promise.race([
    once(createInterface({ input: child.stdout }), 'line').then(([text]) => text),
    exited.then(() => { throw new Error(`Server exited: ${hits.join('\n')}`); }),
  ]);
  return {
    pid: child.pid,
    url: line.split(' ').pop(),
    hits,
    stop: () => { child.kill(); return exited; },
  };
}

async function openClient(browser, name, url) {
  const context = await browser.newContext({ viewport: { width: 560, height: 640 } });
  const page = await context.newPage();
  const client = { name, context, page, answers: [], errors: [] };
  page.on('pageerror', (error) => client.errors.push(error.message));
  page.on('response', async (response) => {
    if (!response.url().endsWith('/api/reservations')) return;
    client.answers.push({
      sent: response.request().postData(),
      status: response.status(),
      body: await response.text(),
    });
  });
  await page.goto(url);
  await page.getByText('Connected', { exact: true }).waitFor();
  assert.equal(await page.locator('#stock dd').textContent(), '3');
  await page.evaluate(() => navigator.serviceWorker.ready);
  await page.waitForFunction(() => navigator.serviceWorker.controller);
  return client;
}

const statuses = ({ page }) => page.locator('#requests .status').allTextContents();
const stored = ({ page }) => page.evaluate(() => Object.keys(localStorage)
  .filter((key) => key.startsWith('request:'))
  .map((key) => JSON.parse(localStorage.getItem(key))));
const stockShown = ({ page }, value) => page.waitForFunction(
  (text) => document.querySelector('#stock dd')?.textContent === text, String(value));

/** Save both clients side by side in one image. */
async function pairedShot(browser, clients, file, title) {
  if (!shots) return;
  mkdirSync(shots, { recursive: true });
  const columns = await Promise.all(clients.map(async ({ name, page }) => {
    const image = (await page.screenshot()).toString('base64');
    return `<figure><figcaption>${name}</figcaption><img src="data:image/png;base64,${image}"></figure>`;
  }));
  const page = await browser.newPage({ viewport: { width: 1184, height: 760 } });
  await page.setContent(`<style>
    body { margin: 20px; font: 600 16px system-ui; background: #e8e8e8 }
    h1 { margin: 0 0 12px; font-size: 20px }
    div { display: flex; gap: 24px } figure { margin: 0 } figcaption { margin-bottom: 6px }
    img { display: block; width: 560px }
  </style><h1>${title}</h1><div>${columns.join('')}</div>`);
  await page.screenshot({ path: join(shots, file) });
  await page.close();
}

async function main() {
  const folder = mkdtempSync(join(tmpdir(), 'inventory-'));
  const db = join(folder, 'inventory.db');
  let server;
  let browser;
  try {
    server = await startServer(db);
    const { url } = server;
    // Asked from Node, so it works while the browsers are offline.
    const serverStock = async () => (await (await fetch(`${url}/api/stock`)).json()).items;
    assert.deepEqual(await serverStock(), [{ sku: 'LAMP', available: 3 }]);

    browser = await chromium.launch({ channel: process.env.BROWSER_CHANNEL });
    const clients = await Promise.all(['Client A', 'Client B'].map((name) => openClient(browser, name, url)));
    const [a, b] = clients;

    // Both go offline and queue 2 units.
    for (const { context, page } of clients) {
      await context.setOffline(true);
      await page.getByText('Offline.').waitFor();
    }
    await a.page.waitForTimeout(300);
    const hitsBefore = server.hits.length;
    for (const { page } of clients) {
      await page.getByLabel('Quantity').fill('2');
      await page.getByRole('button', { name: 'Reserve' }).click();
    }
    const queued = await Promise.all(clients.map(stored));
    for (const queue of queued) {
      assert.deepEqual(queue.map((r) => [r.sku, r.quantity, r.status]), [['LAMP', 2, 'pending']]);
    }
    assert.notEqual(queued[0][0].operation_id, queued[1][0].operation_id);

    // Reload A while offline, then outlast an automatic retry in both.
    await a.page.reload();
    await a.page.getByText('Offline.').waitFor();
    await a.page.waitForTimeout(6000);
    assert.deepEqual(await Promise.all(clients.map(stored)), queued);
    for (const client of clients) assert.deepEqual(await statuses(client), ['Pending']);
    // Chrome's own update check for the service worker ignores Playwright's
    // offline mode. Nothing else may reach the server.
    const leaked = server.hits.slice(hitsBefore).filter((line) => !line.includes('"GET /sw.js '));
    assert.deepEqual(leaked, [], 'a browser was not really offline');
    assert.deepEqual(await serverStock(), [{ sku: 'LAMP', available: 3 }]);
    await pairedShot(browser, clients, 'two-clients-offline.png', 'Both offline (A was reloaded)');

    // Reconnect both together. Either may win.
    await Promise.all(clients.map(({ context }) => context.setOffline(false)));
    await Promise.all(clients.map(async (client) => {
      await client.page.locator('.accepted, .rejected').waitFor({ timeout: 15000 });
      await client.page.getByText('Connected', { exact: true }).waitFor();
      await stockShown(client, 1);
    }));
    const outcomes = await Promise.all(clients.map(statuses));
    assert.deepEqual([...outcomes].sort(), [['Accepted'], ['Rejected']]);
    assert.deepEqual(await serverStock(), [{ sku: 'LAMP', available: 1 }]);
    const winner = clients[outcomes.findIndex(([status]) => status === 'Accepted')];
    const loser = winner === a ? b : a;
    clients.forEach((client, index) => {
      assert.equal(client.answers.length, 1);
      assert.equal(JSON.parse(client.answers[0].sent).operation_id, queued[index][0].operation_id);
    });
    assert.equal(loser.answers[0].status, 409);
    assert.equal(JSON.parse(loser.answers[0].body).error.code, 'insufficient_stock');
    const original = winner.answers[0];
    assert.equal(original.status, 200);
    await pairedShot(browser, clients, 'two-clients-synced.png', 'Both reconnected');

    // Send the accepted request again, byte for byte, from the same client.
    const replay = async (label) => {
      const answer = await winner.page.evaluate(async (body) => {
        const response = await fetch('/api/reservations', {
          method: 'POST', headers: { 'Content-Type': 'application/json' }, body,
        });
        return {
          status: response.status,
          body: await response.text(),
          replayed: response.headers.get('Idempotent-Replayed'),
        };
      }, original.sent);
      assert.deepEqual(answer, { status: 200, body: original.body, replayed: 'true' }, label);
      assert.deepEqual(await serverStock(), [{ sku: 'LAMP', available: 1 }], label);
    };
    await replay('before restart');

    const oldPid = server.pid;
    await server.stop();
    server = await startServer(db, new URL(url).port);
    assert.notEqual(server.pid, oldPid);
    assert.equal(server.url, url);
    await replay('after restart');

    // The pages agree after the restart, and only one reservation was saved.
    for (const client of clients) {
      await client.page.reload();
      await client.page.getByText('Connected', { exact: true }).waitFor();
      await stockShown(client, 1);
    }
    assert.deepEqual(await Promise.all(clients.map(statuses)), outcomes);
    const rows = execFileSync('python3', ['-c',
      'import json, sqlite3, sys; db = sqlite3.connect(sys.argv[1]);'
      + ' print(json.dumps(db.execute("SELECT operation_id, quantity FROM operations").fetchall()))', db]);
    assert.deepEqual(JSON.parse(rows), [[JSON.parse(original.sent).operation_id, 2]]);
    for (const { errors } of clients) assert.deepEqual(errors, []);

    console.log(`PASS: ${winner.name} accepted, ${loser.name} rejected, stock 1`);
    console.log(`Original and both replays: ${original.body}`);
  } finally {
    await browser?.close();
    await server?.stop();
    rmSync(folder, { recursive: true, force: true });
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
