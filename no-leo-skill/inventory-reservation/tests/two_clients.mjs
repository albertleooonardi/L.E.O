// Two isolated browsers each queue 2 of the 3 lamps while offline, then reconnect.
// One must win. Its operation is then replayed before and after a server restart.
// Needs Google Chrome and playwright-core; see README.md.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { chromium, openClient, startApp, step } from "./harness.mjs";

const app = await startApp();
let browser;

// Reads the database file itself, not what the server says about it.
function databaseContents() {
  const script = "import json, sqlite3, sys; db = sqlite3.connect(sys.argv[1]); print(json.dumps({"
    + "'stock': db.execute('SELECT sku, available FROM stock').fetchall(),"
    + "'operations': db.execute('SELECT operation_id, sku, quantity FROM operations').fetchall()}))";
  return JSON.parse(execFileSync("python3", ["-c", script, app.database], { encoding: "utf8" }));
}

// With SHOTS set to a folder, saves both clients side by side as one picture.
async function capture(clients, name, title) {
  if (!process.env.SHOTS) return;
  mkdirSync(process.env.SHOTS, { recursive: true });
  const pictures = await Promise.all(clients.map(({ page }) => page.screenshot()));
  const sheet = await browser.newPage({ viewport: { width: 1320, height: 660 } });
  await sheet.setContent(`<style>
      body { margin: 0; padding: 24px; font: 20px "Avenir Next", sans-serif; background: #fff; }
      h1 { margin: 0 0 16px; font-size: 24px; }
      div { display: flex; gap: 24px; } figure { margin: 0; flex: 1; }
      img { width: 100%; border: 1px solid #888; margin-top: 8px; }
    </style><h1>${title}</h1><div>` + pictures.map((picture, n) => `<figure>Client ${"AB"[n]}
      <img src="data:image/png;base64,${picture.toString("base64")}"></figure>`).join("") + "</div>");
  await sheet.screenshot({ path: join(process.env.SHOTS, name), fullPage: true });
  await sheet.close();
}

try {
  assert.deepEqual(databaseContents(), { stock: [["LAMP", 3]], operations: [] });
  step("fresh database holds exactly 3 LAMP and no operations");

  browser = await chromium.launch({ channel: "chrome" });
  const size = { viewport: { width: 760, height: 640 } };
  const a = await openClient(browser, size);
  const b = await openClient(browser, size);
  const clients = [a, b];
  for (const client of clients) {
    await client.page.goto(app.url);
    await client.waitForText("#stock", "3 lamps available");
    await client.page.evaluate(() => navigator.serviceWorker.ready);
  }

  await app.setNetwork(false, a.context, b.context);
  for (const client of clients) {
    await client.reserve(2);
    await client.waitForText("#connection", "Offline");
    assert.deepEqual(await client.statuses(), ["pending"]);
  }
  const [[idA], [idB]] = [await a.ids(), await b.ids()];
  assert.notEqual(idA, idB);
  step("both clients are offline, each with its own pending request for 2 lamps");

  await a.page.reload();
  await a.waitForText("#connection", "Offline");
  assert.deepEqual([await a.ids(), await a.statuses()], [[idA], ["pending"]]);
  assert.deepEqual(databaseContents(), { stock: [["LAMP", 3]], operations: [] });
  await capture(clients, "1-offline-queue.png",
    "Offline: both requests are waiting. Client A has been reloaded.");
  step("client A's queue survives an offline reload; the server has seen nothing");

  a.sent.length = b.sent.length = 0;
  await app.setNetwork(true, a.context, b.context);
  for (const client of clients) {
    await client.page.locator("#requests li:not([data-status=pending])").waitFor();
    // Both pages must also catch up with the final stock.
    await client.waitForText("#stock", "1 lamp available");
    await client.waitForText("#connection", "Connected");
  }
  const outcome = [(await a.statuses())[0], (await b.statuses())[0]];
  assert.deepEqual([...outcome].sort(), ["accepted", "rejected"]);
  const winner = clients[outcome.indexOf("accepted")];
  const loser = clients[outcome.indexOf("rejected")];
  await loser.waitForText("#requests li", "Not enough lamps were left.");
  const winnerId = winner === a ? idA : idB;
  for (const [client, id] of [[a, idA], [b, idB]]) {
    assert.deepEqual([...new Set(client.sent.map(request => request.operation_id))], [id]);
  }
  assert.equal((await loser.answers[0]).body.error, "insufficient_stock");
  assert.equal(await app.serverStock(), 1);
  const settled = { stock: [["LAMP", 1]], operations: [[winnerId, "LAMP", 2]] };
  assert.deepEqual(databaseContents(), settled);
  await capture(clients, "2-accepted-and-rejected.png",
    "Reconnected: one request accepted, one rejected, 1 lamp left.");
  step(`client ${winner === a ? "A" : "B"} is accepted, the other is rejected, stock is 1`);

  const original = await winner.answers[0];
  assert.deepEqual(original, { status: 201,
    body: { operation_id: winnerId, sku: "LAMP", quantity: 2, available: 1 } });
  // Sends exactly what the page sent, from the same browser.
  const replay = () => winner.page.evaluate(async request => {
    const response = await fetch("/api/reservations", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request),
    });
    return { status: response.status, body: await response.json() };
  }, winner.sent[0]);

  assert.deepEqual(await replay(), original);
  assert.deepEqual(databaseContents(), settled);
  step("replay returns the original result; stock is still 1");

  await app.restartServer();
  assert.equal(await app.serverStock(), 1);
  assert.deepEqual(await replay(), original);
  assert.equal(await app.serverStock(), 1);
  assert.deepEqual(databaseContents(), settled);
  step("replay after a server restart returns the original result; stock is still 1");

  for (const [n, client] of clients.entries()) {
    await client.page.reload();
    await client.waitForText("#stock", "1 lamp available");
    assert.deepEqual(await client.statuses(), [outcome[n]]);
    assert.deepEqual(client.pageErrors, []);
  }
  step("both pages show the same outcome after the restart");
  console.log("PASS");
} finally {
  await browser?.close();
  await app.stop();
}
