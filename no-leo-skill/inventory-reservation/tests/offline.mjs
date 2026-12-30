// One browser goes offline, queues requests, reloads while offline, and syncs.
// Needs Google Chrome and playwright-core; see README.md.
import assert from "node:assert/strict";
import { join } from "node:path";
import { chromium, openClient, startApp, step } from "./harness.mjs";

const app = await startApp();
let browser;

try {
  browser = await chromium.launch({ channel: "chrome" });
  const client = await openClient(browser);
  const { context, page, pageErrors, sent, statuses, ids, reserve, waitForText } = client;
  const { serverStock } = app;
  const waitForStatuses = expected => page.waitForFunction(
    want => JSON.stringify([...document.querySelectorAll("#requests li")]
      .map(item => item.dataset.status)) === want, JSON.stringify(expected));

  await page.goto(app.url);
  await waitForText("#stock", "3 lamps available");
  await page.evaluate(() => navigator.serviceWorker.ready);
  if (process.env.SHOTS) await page.screenshot({ path: join(process.env.SHOTS, "online.png") });
  step("online page shows 3 available");

  await app.setNetwork(false, context);
  await reserve(2);
  await reserve(2);
  await waitForStatuses(["pending", "pending"]);
  await waitForText("#connection", "Offline");
  const queued = await ids();
  assert.equal(new Set(queued).size, 2);
  assert.equal(await serverStock(), 3);
  step("offline requests are queued as pending");

  await page.reload();
  await waitForText("#connection", "Offline");
  assert.deepEqual(await statuses(), ["pending", "pending"]);
  assert.deepEqual(await ids(), queued);
  await waitForText("#stock", "3 lamps available when last checked");
  assert.equal(await serverStock(), 3);
  if (process.env.SHOTS) await page.screenshot({ path: join(process.env.SHOTS, "offline.png") });
  step("offline reload keeps the queue and its operation IDs");

  // Lose the first reply after the server has acted on it: the hardest case for a retry.
  let release;
  const mayAnswer = new Promise(resolve => { release = resolve; });
  let attempts = 0;
  await context.route("**/api/reservations", async route => {
    attempts += 1;
    if (attempts > 1) await mayAnswer;
    const response = await route.fetch();
    if (attempts === 1) return route.abort("connectionreset");
    return route.fulfill({ response });
  });
  sent.length = 0;
  await app.setNetwork(true, context);
  while (attempts < 2) await page.waitForTimeout(50);
  assert.equal(await serverStock(), 1);
  assert.deepEqual(await statuses(), ["pending", "pending"]);
  step("a request stays pending when the server's reply is lost");

  release();
  // Listed newest first: the first request got 2 of 3 units, so the second is refused.
  await waitForStatuses(["rejected", "accepted"]);
  await waitForText("#stock", "1 lamp available");
  await waitForText("#connection", "Connected");
  assert.equal(await serverStock(), 1);
  const [second, first] = queued;
  assert.deepEqual(sent.map(request => request.operation_id), [first, first, second]);
  step("sync retries with the original IDs, oldest first, and reserves once");

  await page.reload();
  await waitForText("#stock", "1 lamp available");
  assert.deepEqual(await statuses(), ["rejected", "accepted"]);
  assert.equal(sent.length, 3);
  if (process.env.SHOTS) await page.screenshot({ path: join(process.env.SHOTS, "synced.png") });
  assert.deepEqual(pageErrors, []);
  step("results survive a reload and are not sent again");
  console.log("PASS");
} finally {
  await browser?.close();
  await app.stop();
}
