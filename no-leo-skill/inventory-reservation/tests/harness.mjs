// Shared by the browser tests: a server on a fresh database, a network that
// can really go down, and helpers for reading the page.
import { spawn } from "node:child_process";
import { mkdtempSync, rmSync } from "node:fs";
import { createRequire } from "node:module";
import { connect, createServer } from "node:net";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
export const { chromium } = require(process.env.PLAYWRIGHT_CORE || "playwright-core");
const root = fileURLToPath(new URL("..", import.meta.url));

export function step(text) {
  console.log("ok  " + text);
}

export async function startApp() {
  const folder = mkdtempSync(join(tmpdir(), "inventory-"));
  const database = join(folder, "test.db");
  let server;
  let serverPort;

  async function startServer() {
    server = spawn("python3", ["-u", "server.py", "--db", database, "--port", "0"],
      { cwd: root, stdio: ["ignore", "pipe", "inherit"] });
    const line = await new Promise((resolve, reject) => {
      server.stdout.once("data", data => resolve(String(data)));
      server.once("exit", () => reject(new Error("server did not start")));
    });
    serverPort = Number(line.match(/127\.0\.0\.1:(\d+)/)[1]);
  }

  async function killServer() {
    const exited = new Promise(resolve => server.once("exit", resolve));
    server.kill("SIGKILL");
    await exited;
  }

  // Browsers reach the server only through this gateway. Playwright's own
  // offline mode lifts for a moment while a page is torn down, which lets
  // requests out during a reload, so the outage is made real here as well.
  let networkUp = true;
  const sockets = new Set();
  const gateway = createServer(client => {
    if (!networkUp) return client.destroy();
    const upstream = connect(serverPort, "127.0.0.1");
    for (const [from, to] of [[client, upstream], [upstream, client]]) {
      sockets.add(from);
      from.on("error", () => {});
      from.on("close", () => { sockets.delete(from); to.destroy(); });
      from.pipe(to);
    }
  });

  await startServer();
  await new Promise(resolve => gateway.listen(0, "127.0.0.1", resolve));

  return {
    database,
    url: "http://127.0.0.1:" + gateway.address().port,
    // Skips the gateway, so it sees the real stock while browsers are offline.
    async serverStock() {
      const response = await fetch(`http://127.0.0.1:${serverPort}/api/stock/LAMP`);
      return (await response.json()).available;
    },
    async setNetwork(up, ...contexts) {
      networkUp = up;
      if (!up) sockets.forEach(socket => socket.destroy());
      // Also fires each browser's own offline and online events.
      await Promise.all(contexts.map(context => context.setOffline(!up)));
    },
    async restartServer() {
      await killServer();
      await startServer();
    },
    async stop() {
      gateway.close();
      sockets.forEach(socket => socket.destroy());
      if (server.exitCode === null && server.signalCode === null) await killServer();
      rmSync(folder, { recursive: true, force: true });
    },
  };
}

// Wraps one isolated browser context showing the app, and records what it sends and gets.
export async function openClient(browser, options) {
  const context = await browser.newContext(options);
  const page = await context.newPage();
  page.setDefaultTimeout(15000);
  const pageErrors = [];
  const sent = [];
  const answers = [];
  page.on("pageerror", error => pageErrors.push(error.message));
  page.on("request", request => {
    if (request.method() === "POST") sent.push(request.postDataJSON());
  });
  page.on("response", response => {
    if (response.request().method() === "POST") {
      answers.push(response.json().then(body => ({ status: response.status(), body })));
    }
  });
  const items = page.locator("#requests li");
  return {
    context, page, pageErrors, sent, answers,
    statuses: () => items.evaluateAll(all => all.map(item => item.dataset.status)),
    ids: () => items.evaluateAll(all => all.map(item => item.dataset.id)),
    waitForText: (selector, text) => page.locator(selector).filter({ hasText: text }).waitFor(),
    async reserve(quantity) {
      await page.fill("#quantity", String(quantity));
      await page.click("button[type=submit]");
    },
  };
}
