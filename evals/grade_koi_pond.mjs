// Capture two real canvas animations and browser interaction evidence.
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { createServer } from 'node:http';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { setTimeout as sleep } from 'node:timers/promises';

const folder = resolve(process.argv[2] ?? 'evals/results/koi-ponds');
const chrome = process.env.CHROME_BIN ?? '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const profile = await mkdtemp(join(tmpdir(), 'leo-koi-chrome-'));
const browser = spawn(chrome, [
  '--headless', '--disable-gpu', '--disable-background-networking', '--mute-audio',
  '--disable-background-timer-throttling', '--disable-renderer-backgrounding',
  '--remote-debugging-port=0', `--user-data-dir=${profile}`, 'about:blank',
], { stdio: 'ignore' });
const browserExit = once(browser, 'exit');
const page = `<!doctype html><html><head><meta charset="utf-8"><title>Koi pond comparison</title>
<style>
body{margin:0;background:#081b21;color:#e6f0eb;font:15px system-ui}
main{display:flex;gap:12px} section{min-width:0} h2{margin:6px 0} iframe{display:block;border:0;width:640px;height:460px}
</style></head><body><main>
<section><h2>Plain Codex</h2><iframe src="/baseline/"></iframe></section>
<section><h2>Lean L.E.O.</h2><iframe src="/leo/"></iframe></section>
</main></body></html>`;
const server = createServer(async (req, res) => {
  try {
    const url = new URL(req.url, 'http://localhost');
    const path = url.pathname;
    if (path === '/favicon.ico') return res.writeHead(204).end();
    const arm = { '/baseline/': 'baseline', '/leo/': 'leo' }[path];
    const content = arm ? await readFile(join(folder, arm, 'index.html')) : path === '/'
      ? url.searchParams.get('narrow') === 'true' ? page.replace('width:640px;height:460px', 'width:390px;height:680px') : page
      : null;
    if (!content) return res.writeHead(404).end();
    res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' }).end(content);
  } catch {
    res.writeHead(500).end();
  }
});
server.listen(0, '127.0.0.1');
await once(server, 'listening');
const origin = `http://127.0.0.1:${server.address().port}`;

async function connect() {
  for (let retry = 0; retry < 60; retry++) {
    try {
      const port = (await readFile(join(profile, 'DevToolsActivePort'), 'utf8')).split('\n')[0];
      const targets = await fetch(`http://127.0.0.1:${port}/json/list`).then(res => res.json());
      const socket = new WebSocket(targets.find(target => target.type === 'page').webSocketDebuggerUrl);
      await once(socket, 'open');
      return socket;
    } catch {
      await sleep(150);
    }
  }
  throw new Error('Chrome debugging endpoint unavailable');
}

function protocol(socket, errors, requests) {
  let sequence = 0;
  const pending = new Map();
  socket.addEventListener('message', event => {
    const message = JSON.parse(event.data);
    if (message.method === 'Runtime.exceptionThrown') errors.push(message.params.exceptionDetails.text);
    if (message.method === 'Runtime.consoleAPICalled' && message.params.type === 'error') {
      errors.push(message.params.args.map(arg => arg.value ?? arg.description).join(' '));
    }
    if (message.method === 'Network.requestWillBeSent') requests.add(message.params.request.url);
    const command = pending.get(message.id);
    if (!command) return;
    pending.delete(message.id);
    clearTimeout(command.timer);
    if (message.error) command.reject(new Error(message.error.message));
    else command.accept(message.result);
  });
  return (method, params = {}) => new Promise((accept, reject) => {
    const id = ++sequence;
    const timer = setTimeout(() => {
      pending.delete(id);
      reject(new Error(`Chrome timed out: ${method}`));
    }, 75000);
    pending.set(id, { accept, reject, timer });
    socket.send(JSON.stringify({ id, method, params }));
  });
}

async function evaluate(send, expression) {
  const answer = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
  if (answer.exceptionDetails) throw new Error(answer.exceptionDetails.exception?.description ?? answer.exceptionDetails.text);
  return answer.result.value;
}

async function load(send, reduced, narrow = false) {
  await send('Emulation.setEmulatedMedia', {
    features: [{ name: 'prefers-reduced-motion', value: reduced ? 'reduce' : 'no-preference' }],
  });
  const url = origin + '/?motion=' + reduced + '&narrow=' + narrow;
  await send('Page.navigate', { url });
  for (let attempt = 0; attempt < 60; attempt++) {
    await sleep(200);
    if (await evaluate(send, `location.href === ${JSON.stringify(url)} &&
        document.readyState === 'complete' &&
        [...document.querySelectorAll('iframe')].length === 2 &&
        [...document.querySelectorAll('iframe')].every(frame => !!frame.contentDocument.querySelector('canvas'))`)) return;
  }
  throw new Error('One or both generated canvases did not load');
}

const helpers = `{
  const frames = [...document.querySelectorAll('iframe')];
  const canvases = () => frames.map(frame => frame.contentDocument.querySelector('canvas'));
  const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
  const state = () => frames.map(frame => frame.contentWindow.eval(\`(() => {
    const school = typeof koi !== 'undefined' ? koi : typeof fish !== 'undefined' ? fish : [];
    return { paused: typeof paused === 'boolean' ? paused : null,
      food: typeof food !== 'undefined' ? food.length : null,
      rings: typeof ripples !== 'undefined' ? ripples.length : typeof rings !== 'undefined' ? rings.length : null,
      school: school.map(item => ({x: item.x, y: item.y, spine: item.spine?.length,
        bend: item.spine?.slice(2).some((point, index) => {
          const a = item.spine[index], b = item.spine[index + 1];
          return Math.abs((b.x - a.x) * (point.y - b.y) - (b.y - a.y) * (point.x - b.x)) > 0.05;
        }), fright: item.fright ?? item.scare ?? null })) };
  })()\`));
  const key = value => frames.forEach(frame => {
    const event = new frame.contentWindow.KeyboardEvent('keydown', {
      key: value, code: value === ' ' ? 'Space' : value === 'f' ? 'KeyF' : '', bubbles: true
    });
    frame.contentDocument.body.dispatchEvent(event);
  });
  const signature = () => canvases().map(canvas => {
    const probe = document.createElement('canvas');
    probe.width = 96; probe.height = 64;
    const context = probe.getContext('2d', { willReadFrequently: true });
    context.drawImage(canvas, 0, 0, probe.width, probe.height);
    const bytes = context.getImageData(0, 0, probe.width, probe.height).data;
    let hash = 2166136261;
    for (let index = 0; index < bytes.length; index++) hash = Math.imul(hash ^ bytes[index], 16777619);
    return hash >>> 0;
  });
`;

async function saveFrames(send, suffix) {
  const data = await evaluate(send, `[...document.querySelectorAll('iframe')].map(
    frame => frame.contentDocument.querySelector('canvas').toDataURL('image/png').split(',')[1]
  )`);
  for (const [index, arm] of ['baseline', 'leo'].entries()) {
    await writeFile(join(folder, `${arm}-${suffix}.png`), Buffer.from(data[index], 'base64'));
  }
}

let socket;
try {
  socket = await connect();
  const errors = [];
  const requests = new Set();
  const send = protocol(socket, errors, requests);
  await send('Runtime.enable');
  await send('Network.enable');
  await send('Emulation.setDeviceMetricsOverride', {
    width: 1320, height: 680, deviceScaleFactor: 2, mobile: false,
  });
  await load(send, false);
  const initial = await evaluate(send, `(() => ${helpers}
    return frames.map(frame => {
      const canvas = frame.contentDocument.querySelector('canvas');
      return { css_width: canvas.clientWidth, css_height: canvas.clientHeight,
        pixels_wide: canvas.width, pixels_high: canvas.height,
        device_pixel_ratio: frame.contentWindow.devicePixelRatio };
    });
  })()`);
  await saveFrames(send, 'desktop-start');

  // Sample the running ponds for a full minute, and record the first 16 seconds.
  const observation = await evaluate(send, `(async () => ${helpers}
    const output = document.createElement('canvas');
    output.width = 1300; output.height = 544;
    const ctx = output.getContext('2d');
    const data = [];
    const preferred = 'video/webm;codecs=vp9';
    const recorder = new MediaRecorder(output.captureStream(24), {
      mimeType: MediaRecorder.isTypeSupported(preferred) ? preferred : 'video/webm',
      videoBitsPerSecond: 2700000,
    });
    const stopped = new Promise(resolve => recorder.onstop = resolve);
    recorder.ondataavailable = event => { if (event.data.size) data.push(event.data); };
    let active = true;
    const start = performance.now();
    function compose() {
      ctx.fillStyle = '#081b21'; ctx.fillRect(0, 0, output.width, output.height);
      ctx.fillStyle = '#edf7f0'; ctx.font = 'bold 16px monospace';
      ctx.fillText('PLAIN CODEX', 6, 25);
      ctx.fillText('LEAN L.E.O.', 654, 25);
      canvases().forEach((canvas, index) => ctx.drawImage(canvas, 6 + index * 648, 42, 640, 460));
      ctx.fillStyle = '#aac6bf'; ctx.font = '14px monospace';
      ctx.fillText(performance.now() - start < 6000
        ? 'ASCII KOI POND  /  MATCHED CODEX BRIEF'
        : 'FOOD DROPPED IN BOTH PONDS  /  WATCH THE NEARBY KOI', 6, 526);
      if (active) requestAnimationFrame(compose);
    }
    compose();
    recorder.start(400);
    const elapsed = [];
    const samples = [];
    const fishSamples = [];
    const fullCanvasPaints = [0, 0];
    canvases().forEach((canvas, index) => {
      const context = canvas.getContext('2d');
      for (const method of ['fillRect', 'clearRect']) {
        const original = context[method].bind(context);
        context[method] = (x, y, width, height) => {
          if (x === 0 && y === 0 && width >= canvas.clientWidth - 1 && height >= canvas.clientHeight - 1) {
            fullCanvasPaints[index]++;
          }
          return original(x, y, width, height);
        };
      }
    });
    for (let index = 0; index <= 30; index++) {
      const target = start + index * 2000;
      await pause(Math.max(0, target - performance.now()));
      if (index === 3) key('f');
      samples.push(signature());
      fishSamples.push(state());
      elapsed.push(Math.round(performance.now() - start));
      if (index === 5) window.comparisonPoster = output.toDataURL('image/png').split(',')[1];
      if (index === 8) {
        active = false;
        recorder.stop();
      }
    }
    await stopped;
    const blob = new Blob(data, { type: recorder.mimeType });
    window.recordedComparison = await new Promise(resolve => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result.split(',')[1]);
      reader.readAsDataURL(blob);
    });
    return { elapsed, samples, fishSamples, fullCanvasPaints,
      unique: [0, 1].map(index => new Set(samples.map(sample => sample[index])).size) };
  })()`);
  const video = await evaluate(send, 'window.recordedComparison');
  await writeFile(join(folder, 'koi-side-by-side.webm'), Buffer.from(video, 'base64'));
  const poster = await evaluate(send, 'window.comparisonPoster');
  await writeFile(join(folder, 'koi-side-by-side.png'), Buffer.from(poster, 'base64'));
  await saveFrames(send, 'desktop-late');
  const controls = await evaluate(send, `(async () => ${helpers}
    key(' ');
    await pause(250);
    const paused = signature();
    await pause(450);
    const stayed = signature();
    key(' ');
    await pause(350);
    const resumed = signature();
    const priorCount = state();
    key('+');
    const increased = state();
    key('-');
    const decreased = state();
    const beforeFood = state();
    key('f');
    const keyboardFood = state();
    frames.forEach(frame => {
      const canvas = frame.contentDocument.querySelector('canvas');
      const x = Math.round(canvas.clientWidth * 0.42);
      const y = Math.round(canvas.clientHeight * 0.58);
      const options = { bubbles: true, clientX: x, clientY: y, pointerType: 'mouse' };
      for (const name of ['pointermove', 'pointerdown', 'pointerup']) {
        canvas.dispatchEvent(new frame.contentWindow.PointerEvent(name, options));
      }
      canvas.dispatchEvent(new frame.contentWindow.MouseEvent('click', options));
    });
    const pointerFood = state();
    const beforeScare = state();
    const sweep = offset => frames.forEach((frame, index) => {
      const target = beforeScare[index].school[0];
      if (!target) return;
      const canvas = frame.contentDocument.querySelector('canvas');
      canvas.dispatchEvent(new frame.contentWindow.PointerEvent('pointermove', {
        bubbles: true, clientX: target.x + offset, clientY: target.y,
        movementX: 115, pointerType: 'mouse',
      }));
    });
    sweep(-120);
    await pause(24);
    sweep(0);
    const afterScare = state();
    await pause(400);
    const after = signature();
    return [0, 1].map(index => ({ stable_when_paused: paused[index] === stayed[index],
      changed_after_resume: stayed[index] !== resumed[index],
      changed_after_input_batch: resumed[index] !== after[index],
      count_up_and_down: increased[index].school.length === priorCount[index].school.length + 1 &&
        decreased[index].school.length === priorCount[index].school.length,
      keyboard_food_added: keyboardFood[index].food > beforeFood[index].food,
      pointer_food_added: pointerFood[index].food > keyboardFood[index].food,
      fright_increased: afterScare[index].school.some((item, fishIndex) =>
        item.fright > beforeScare[index].school[fishIndex]?.fright),
    }));
  })()`);
  const mobile = await evaluate(send, `(async () => ${helpers}
    frames.forEach(frame => { frame.style.width = '390px'; frame.style.height = '680px'; });
    await pause(700);
    return canvases().map((canvas, index) => ({ css_width: canvas.clientWidth, css_height: canvas.clientHeight,
      pixels_wide: canvas.width, pixels_high: canvas.height, koi_count: state()[index].school.length }));
  })()`);
  await load(send, false, true);
  const narrowStartup = await evaluate(send, `(() => ${helpers}
    return state().map(pond => pond.school.length);
  })()`);
  await saveFrames(send, 'narrow');
  await load(send, true);
  const reduced = await evaluate(send, `(async () => ${helpers}
    await pause(350);
    const first = signature();
    await pause(600);
    const second = signature();
    key(' ');
    await pause(450);
    const third = signature();
    return [0, 1].map(index => ({ starts_still: first[index] === second[index],
      plays_on_space: second[index] !== third[index] }));
  })()`);
  console.log(JSON.stringify({
    arms: ['baseline', 'leo'], initial, observation, controls, mobile, narrow_startup_koi: narrowStartup, reduced,
    errors, remote_requests: [...requests].filter(url => !url.startsWith(origin + '/')),
  }));
} finally {
  socket?.close();
  server.close();
  browser.kill();
  await browserExit;
  await rm(profile, { recursive: true, force: true });
}
