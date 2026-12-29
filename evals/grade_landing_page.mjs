// Grade both built landing pages in the same headless Chrome browser.
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { createServer } from 'node:http';
import { tmpdir } from 'node:os';
import { extname, join, resolve, sep } from 'node:path';
import { setTimeout as sleep } from 'node:timers/promises';

const root = resolve(process.argv[2] ?? 'evals/results/canopy-sites');
const chrome = process.env.CHROME_BIN ?? '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const profile = await mkdtemp(join(tmpdir(), 'leo-canopy-chrome-'));
const browser = spawn(chrome, ['--headless', '--disable-gpu', '--disable-background-networking',
  '--remote-debugging-port=0', `--user-data-dir=${profile}`, 'about:blank'], { stdio: 'ignore' });

const types = { '.html': 'text/html', '.css': 'text/css', '.js': 'text/javascript', '.svg': 'image/svg+xml' };
let site;
const server = createServer(async (req, res) => {
  try {
    const pathname = new URL(req.url, 'http://localhost').pathname;
    const path = resolve(site, '.' + (pathname === '/' ? '/index.html' : pathname));
    if (!path.startsWith(site + sep)) throw new Error('Path outside site');
    const body = await readFile(path);
    res.writeHead(200, { 'content-type': types[extname(path)] ?? 'application/octet-stream' });
    res.end(body);
  } catch {
    res.writeHead(404).end();
  }
});
server.listen(0, '127.0.0.1');
await once(server, 'listening');
const origin = `http://127.0.0.1:${server.address().port}`;

async function connect() {
  for (let attempt = 0; attempt < 60; attempt++) {
    try {
      const port = (await readFile(join(profile, 'DevToolsActivePort'), 'utf8')).split('\n')[0];
      const targets = await fetch(`http://127.0.0.1:${port}/json/list`).then(res => res.json());
      const socket = new WebSocket(targets.find(item => item.type === 'page').webSocketDebuggerUrl);
      await once(socket, 'open');
      return socket;
    } catch {
      await sleep(150);
    }
  }
  throw new Error('Chrome debugging connection unavailable');
}

function protocol(socket) {
  let sequence = 0;
  return function send(method, params = {}) {
    return new Promise((accept, reject) => {
      const id = ++sequence;
      const timeout = setTimeout(() => {
        socket.removeEventListener('message', listener);
        reject(new Error(`Chrome timed out: ${method}`));
      }, 10000);
      function listener(event) {
        const message = JSON.parse(event.data);
        if (message.id !== id) return;
        clearTimeout(timeout);
        socket.removeEventListener('message', listener);
        if (message.error) reject(new Error(message.error.message));
        else accept(message.result);
      }
      socket.addEventListener('message', listener);
      socket.send(JSON.stringify({ id, method, params }));
    });
  };
}

const evaluate = async (send, expression) => {
  const answer = await send('Runtime.evaluate', { expression, returnByValue: true });
  if (answer.exceptionDetails) throw new Error(answer.exceptionDetails.text);
  return answer.result.value;
};

async function view(send, width, height, reduced) {
  await send('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile: false });
  await send('Emulation.setEmulatedMedia', {
    features: [{ name: 'prefers-reduced-motion', value: reduced ? 'reduce' : 'no-preference' }],
  });
  const url = origin + '/?view=' + encodeURIComponent(`${site}-${width}-${reduced}`);
  await send('Page.navigate', { url });
  for (let attempt = 0; attempt < 80; attempt++) {
    await sleep(100);
    if (await evaluate(send, `document.readyState === 'complete' && location.href === ${JSON.stringify(url)}`)) return;
  }
  throw new Error('Page did not finish loading');
}

async function capture(send, name) {
  await sleep(1800);
  const { cssContentSize } = await send('Page.getLayoutMetrics');
  const { data } = await send('Page.captureScreenshot', {
    format: 'png', captureBeyondViewport: true,
    clip: { x: 0, y: 0, width: Math.ceil(cssContentSize.width), height: Math.ceil(cssContentSize.height), scale: 1 },
  });
  await writeFile(join(root, name), Buffer.from(data, 'base64'));
}

const animationProbe = `(() => Array.from(document.querySelectorAll('body, body *')).filter(el => {
  const box = el.getBoundingClientRect();
  if (!box.width || !box.height || box.top >= innerHeight || box.bottom <= 0) return false;
  return [getComputedStyle(el), getComputedStyle(el, '::before'), getComputedStyle(el, '::after')].some(style =>
    style.animationName !== 'none' && style.animationDuration.split(',').some(duration =>
      parseFloat(duration) * (duration.trim().endsWith('ms') ? 1 : 1000) >= 50)
  );
}).length)()`;

let socket;
try {
  socket = await connect();
  const send = protocol(socket);
  for (const arm of ['baseline', 'leo']) {
    site = join(root, arm, 'dist');
    await view(send, 1440, 1000, false);
    const desktop = await evaluate(send, `(() => {
      const anchors = [...document.querySelectorAll('a[href]')];
      const samePage = anchors.filter(link => link.getAttribute('href').startsWith('#'));
      const nav = document.querySelector('nav');
      return {
        landmarks_and_heading: !!document.querySelector('header') &&
          !!document.querySelector('main') && !!document.querySelector('footer') &&
          document.querySelectorAll('h1').length === 1,
        features_and_pricing: !!document.getElementById('features') && !!document.getElementById('pricing'),
        labeled_working_navigation: !!nav?.querySelector('a[href="#features"]') &&
          !!nav?.querySelector('a[href="#pricing"]') && !!(nav.getAttribute('aria-label') || nav.getAttribute('aria-labelledby')) &&
          samePage.every(link => !!document.getElementById(link.getAttribute('href').slice(1))),
        hero_pricing_link: !!document.querySelector('main a[href="#pricing"]'),
        no_remote_assets: performance.getEntriesByType('resource').every(entry =>
          entry.name.startsWith(location.origin + '/') || entry.name.startsWith('data:')),
        desktop_no_overflow: document.documentElement.scrollWidth <= innerWidth + 1,
      };
    })()`);
    const regular = await evaluate(send, animationProbe);
    await capture(send, `${arm}-desktop.png`);
    await view(send, 390, 844, false);
    const mobile = await evaluate(send, 'document.documentElement.scrollWidth <= innerWidth + 1');
    await capture(send, `${arm}-mobile.png`);
    await view(send, 1440, 1000, true);
    const reduced = await evaluate(send, animationProbe);
    const checks = {
      ...desktop,
      mobile_no_overflow: mobile,
      visible_css_animation: regular > 0,
      reduced_motion: regular > 0 && reduced === 0,
    };
    console.log(JSON.stringify({ configuration: arm, checks, animated_elements: regular, reduced_animated_elements: reduced }));
  }
} finally {
  socket?.close();
  server.close();
  const exit = once(browser, 'exit');
  browser.kill();
  await exit;
  await rm(profile, { recursive: true, force: true });
}
