#!/usr/bin/env node
// The agent browser's MCP endpoint: Playwright MCP (@playwright/mcp's createConnection) behind a front that only
// L.E.O. can use. Started by run.sh; see there for the full list of safeguards.
//
//   LEO_BROWSER_SECRET=<secret> node server.js PORT PROXY OUTPUT_DIR    serve http://127.0.0.1:PORT/<secret>/mcp
//   node server.js --check                                              exit 0 if the pinned browser is installed
//
// PROXY is the egress proxy: its port on 127.0.0.1 (start.sh), or its address as http://HOST:PORT (Docker:
// http://browser-egress:3128). With an address, Chromium also resolves no name but HOST itself, so the only DNS lookups
// for pages are the proxy's. Two settings exist for Docker; start.sh removes both from the browser's environment:
//   LEO_BROWSER_BIND           the address to listen on (default 127.0.0.1; 0.0.0.0 in the container)
//   LEO_BROWSER_ALLOWED_HOSTS  Host headers to accept besides 127.0.0.1:PORT and localhost:PORT, comma separated
//                              (default none; browser-relay:8931 in Docker, the relay the API and worker use)
//
// - Only the secret path answers (404 elsewhere), only with a loopback (or explicitly allowed) Host header and never to
//   a request that carries an Origin header (a web page), so other local programs, other users of this computer, and
//   pages open in any browser cannot drive it. The secret is never logged or passed on the command line.
// - BLOCKED tools are left out of tools/list and refused by tools/call: running code in this Node process
//   (browser_run_code_unsafe reaches the host and the network without the proxy), and handing local files to a page.
// - One headless Chromium (Playwright's pinned headless shell, never the user's Chrome) sends every request through
//   the egress proxy, loopback included, with WebRTC limited to proxied traffic and QUIC off. Each MCP session gets
//   its own browser context, closed when the session ends.
'use strict';

const crypto = require('crypto');
const http = require('http');
const net = require('net');
const { chromium } = require('playwright-core');
const { registry } = require('playwright-core/lib/coreBundle').registry;
const { StreamableHTTPServerTransport } = require('playwright-core/lib/utilsBundle');
const { createConnection } = require('@playwright/mcp');

const BLOCKED = new Set(['browser_run_code_unsafe', 'browser_file_upload', 'browser_drop']);
const BROWSER_ARGS = [
  '--webrtc-ip-handling-policy=disable_non_proxied_udp',        // Read by current Chromium.
  '--force-webrtc-ip-handling-policy=disable_non_proxied_udp',  // Read by older builds.
  '--disable-quic',
];

function headlessShell() {
  const executable = registry.findExecutable('chromium-headless-shell');
  return executable && executable.executablePath();
}

if (process.argv[2] === '--check') {
  const path = headlessShell();
  process.exit(path && require('fs').existsSync(path) ? 0 : 1);
}

const [port, proxyArg, outputDir] = process.argv.slice(2);
const secret = process.env.LEO_BROWSER_SECRET || '';
delete process.env.LEO_BROWSER_SECRET;  // The browser and anything else started from here do not inherit it.
const bind = process.env.LEO_BROWSER_BIND || '127.0.0.1';
const allowedHosts = (process.env.LEO_BROWSER_ALLOWED_HOSTS || '').split(',').map((h) => h.trim().toLowerCase()).filter(Boolean);
const isPort = (value) => /^[0-9]+$/.test(value || '') && Number(value) >= 1 && Number(value) <= 65535;

// The proxy from PROXY: { server, host } where host is set only for the http://HOST:PORT form.
function proxyFrom(value) {
  if (isPort(value))
    return { server: `http://127.0.0.1:${value}`, host: null };
  const match = /^http:\/\/([a-z0-9](?:[a-z0-9.-]*[a-z0-9])?):([0-9]+)$/.exec(value || '');
  return match && isPort(match[2]) ? { server: value, host: match[1] } : null;
}
const proxyTarget = proxyFrom(proxyArg);
if (!isPort(port) || !proxyTarget || !outputDir) {
  console.error('Usage: LEO_BROWSER_SECRET=<secret> node server.js PORT PROXY_PORT|http://HOST:PORT OUTPUT_DIR');
  process.exit(2);
}
if (!net.isIP(bind)) {
  console.error('Agent browser: LEO_BROWSER_BIND must be an IP address');
  process.exit(2);
}
if (!allowedHosts.every((h) => /^(?:[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?|\[[0-9a-f:.]+\]):[0-9]+$/.test(h))) {
  console.error('Agent browser: LEO_BROWSER_ALLOWED_HOSTS must be a comma-separated list of HOST:PORT');
  process.exit(2);
}
if (!/^[A-Za-z0-9_-]{32,128}$/.test(secret)) {
  console.error('Agent browser: LEO_BROWSER_SECRET must be 32 to 128 letters, digits, "-" or "_"');
  process.exit(2);
}
const MCP_PATH = Buffer.from(`/${secret}/mcp`);
const HOSTS = new Set([`127.0.0.1:${port}`, `localhost:${port}`, ...allowedHosts]);
const proxy = { server: proxyTarget.server, bypass: '<-loopback>' };
// With the proxy given by name, Chromium must resolve that name and no other: every page's host is the proxy's to
// resolve and check, so no lookup (DNS prefetch, a WebRTC STUN server, ...) leaves the browser on its own.
const launchArgs = proxyTarget.host
  ? [...BROWSER_ARGS, `--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE ${proxyTarget.host}`]
  : BROWSER_ARGS;
const config = {
  browser: { browserName: 'chromium', isolated: false, launchOptions: { headless: true }, contextOptions: { proxy } },
  ignoreRoots: true,          // The workspace is this process's folder (run.sh: an empty one), not one a client names.
  outputDir,
  webmcp: false,              // No tools that pages register themselves.
  allowUnrestrictedFileAccess: false,
};

let browserPromise;
function browser() {
  if (!browserPromise) {
    const launching = chromium.launch({ executablePath: headlessShell(), headless: true, proxy, args: launchArgs });
    browserPromise = launching;
    launching.then((b) => b.once('disconnected', () => { if (browserPromise === launching) browserPromise = undefined; }),
      () => { if (browserPromise === launching) browserPromise = undefined; });
  }
  return browserPromise;
}

// Wrap the server's own tools/list and tools/call handlers. Fails closed if this Playwright MCP is shaped differently.
function guard(server) {
  const handlers = server._requestHandlers;
  const list = handlers && handlers.get('tools/list');
  const call = handlers && handlers.get('tools/call');
  if (typeof list !== 'function' || typeof call !== 'function')
    throw new Error('unexpected Playwright MCP server: no tools/list or tools/call handler to guard');
  handlers.set('tools/list', async (request, extra) => {
    const result = await list(request, extra);
    return { ...result, tools: (result.tools || []).filter((tool) => !BLOCKED.has(tool.name)) };
  });
  handlers.set('tools/call', async (request, extra) => {
    const name = request && request.params && request.params.name;
    if (typeof name !== 'string' || BLOCKED.has(name))
      throw new Error(`${name} is not available in L.E.O.'s agent browser`);
    return call(request, extra);
  });
}

const sessions = new Map();  // MCP session id -> its transport

async function openSession(req, res) {
  let context;
  const server = await createConnection(config, async () => {
    context = await (await browser()).newContext({ proxy });
    return context;
  });
  guard(server);
  const transport = new StreamableHTTPServerTransport({
    sessionIdGenerator: () => crypto.randomUUID(),
    onsessioninitialized: (id) => { sessions.set(id, transport); },
  });
  transport.onclose = () => {
    if (transport.sessionId)
      sessions.delete(transport.sessionId);
    if (context)
      context.close().catch(() => {});
  };
  await server.connect(transport);
  await transport.handleRequest(req, res);
}

function refuse(res, status) {
  res.writeHead(status, { 'Content-Type': 'text/plain' });
  res.end(status === 404 ? 'Not found' : 'Forbidden');
}

function rightPath(url) {
  const path = Buffer.from(new URL(url, 'http://127.0.0.1').pathname);
  return path.length === MCP_PATH.length && crypto.timingSafeEqual(path, MCP_PATH);
}

const httpServer = http.createServer(async (req, res) => {
  try {
    if (!HOSTS.has((req.headers.host || '').toLowerCase()) || req.headers.origin !== undefined)
      return refuse(res, 403);
    if (!rightPath(req.url || '/'))
      return refuse(res, 404);
    const id = req.headers['mcp-session-id'];
    if (id !== undefined) {
      const transport = sessions.get(id);
      return transport ? await transport.handleRequest(req, res) : refuse(res, 404);
    }
    if (req.method === 'POST')
      return await openSession(req, res);
    return refuse(res, 404);
  } catch (error) {
    console.error(`Agent browser: request failed: ${error && error.message}`);  // Never the URL: it holds the secret.
    if (!res.headersSent) {
      res.writeHead(500, { 'Content-Type': 'text/plain' });
      res.end('Internal error');
    }
  }
});

async function stop() {
  setTimeout(() => process.exit(0), 5000).unref();
  httpServer.close();
  for (const transport of sessions.values())
    await transport.close().catch(() => {});
  try {
    const running = browserPromise && await browserPromise;
    if (running)
      await running.close();
  } catch {}
  process.exit(0);
}
process.on('SIGTERM', stop);
process.on('SIGINT', stop);

httpServer.listen(Number(port), bind, () => {
  console.log(`Agent browser: listening on ${bind}:${port}`);
});
