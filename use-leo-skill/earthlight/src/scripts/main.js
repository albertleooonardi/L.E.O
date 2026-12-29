import { settings } from './settings.js';

const $ = (name) => document.querySelector(`[data-${name}]`);
const canvas = $('canvas'), panel = $('panel'), header = $('header'), message = $('message');
const slider = $('sun'), sunOutput = $('sun-output'), rotation = $('rotation'), clouds = $('clouds'), reset = $('reset');
const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)').matches;

function fail(title, text) {
  $('message-title').textContent = title;
  $('message-text').textContent = text;
  message.hidden = false;
  canvas.hidden = true;
  panel.hidden = true;
  $('loading').hidden = true;
  $('hint').hidden = true;
}

// Look for WebGL on a spare canvas first, so an unsupported browser gets a message, not console errors.
function hasWebGL() {
  try { return !!document.createElement('canvas').getContext('webgl2'); } catch { return false; }
}

const describe = (deg) => (deg === 0 ? 'Behind you' : Math.abs(deg) === 180 ? 'Behind Earth' : `${Math.abs(deg)}° ${deg < 0 ? 'left' : 'right'}`);
const isOn = (button) => button.getAttribute('aria-checked') === 'true';
const setOn = (button, on) => button.setAttribute('aria-checked', String(on));

function connect(globe) {
  const updateSun = () => {
    const deg = Number(slider.value), text = describe(deg);
    globe.setSun(deg);
    sunOutput.textContent = text;
    slider.setAttribute('aria-valuetext', text);
  };
  slider.addEventListener('input', updateSun);
  updateSun();
  rotation.addEventListener('click', () => { setOn(rotation, !isOn(rotation)); globe.setRotating(isOn(rotation)); });
  clouds.addEventListener('click', () => { setOn(clouds, !isOn(clouds)); globe.setClouds(isOn(clouds)); });
  reset.addEventListener('click', () => globe.resetView());

  const keys = {
    ArrowLeft: [-6, 0], ArrowRight: [6, 0], ArrowUp: [0, -6], ArrowDown: [0, 6],
    '+': [0, 0, 1 / 1.12], '=': [0, 0, 1 / 1.12], '-': [0, 0, 1.12], _: [0, 0, 1.12],
  };
  canvas.addEventListener('keydown', (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey || !keys[e.key]) return;
    e.preventDefault();
    globe.nudge(...keys[e.key]);
  });
}

async function start() {
  slider.value = settings.sunAngle;
  setOn(rotation, !reducedMotion);
  if (!hasWebGL()) {
    fail('This browser can’t show the 3D Earth', 'Earthlight needs WebGL 2. Turn on hardware acceleration in your browser settings, or open this page in a current version of Chrome, Edge, Firefox or Safari.');
    return;
  }
  canvas.addEventListener('webglcontextlost', () => fail('The 3D view stopped', 'The graphics driver was reset. Reload the page to bring Earth back.'));
  const freeArea = () => ({ top: innerWidth < 768 ? header.getBoundingClientRect().bottom : 16, bottom: panel.getBoundingClientRect().top });
  try {
    const { createGlobe } = await import('./globe.js');
    const globe = await createGlobe(canvas, { freeArea, reducedMotion });
    connect(globe);
    $('loading').hidden = true;
    canvas.dataset.ready = '';
    if (location.hash === '#inspect') window.earthlight = globe;
  } catch (error) {
    console.error(error);
    fail('Earth didn’t load', 'Part of the page is missing or the 3D view couldn’t start. Check your connection, then reload the page.');
  }
}
start();
