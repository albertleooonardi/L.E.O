import { createEarth } from './scene.js';

const $ = (id) => document.getElementById(id);
const canvas = $('earth'), controls = $('controls'), fallback = $('fallback');
const rotation = $('rotation'), clouds = $('clouds'), sun = $('sun');
const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');

const isOn = (button) => button.getAttribute('aria-checked') === 'true';
const setSwitch = (button, on) => button.setAttribute('aria-checked', String(on));

function showFallback(message) {
  if (message) $('fallback-text').textContent = message;
  $('loading').hidden = true; controls.hidden = true; fallback.hidden = false;
}
$('reload').addEventListener('click', () => location.reload());
setSwitch(rotation, !reducedMotion.matches);

try {
  const earth = await createEarth(canvas, {
    reducedMotion, dock: controls,
    onContextLost: () => showFallback('The browser stopped the 3D view, often because graphics memory ran out. Reload the page to start it again.'),
    onContextRestored: () => { fallback.hidden = true; controls.hidden = false; },
  });

  rotation.addEventListener('click', () => { const on = !isOn(rotation); setSwitch(rotation, on); earth.setRotation(on); });
  clouds.addEventListener('click', () => { const on = !isOn(clouds); setSwitch(clouds, on); earth.setClouds(on); });
  reducedMotion.addEventListener('change', () => { if (reducedMotion.matches) { setSwitch(rotation, false); earth.setRotation(false); } });

  const applySun = () => { $('sun-value').textContent = `${sun.value}°`; sun.setAttribute('aria-valuetext', `${sun.value} degrees`); earth.setSun(Number(sun.value)); };
  sun.addEventListener('input', applySun);
  applySun();                                       // browsers may restore an earlier value on reload
  $('reset').addEventListener('click', earth.resetView);

  const keys = {
    ArrowLeft: [-0.12, 0, 1], ArrowRight: [0.12, 0, 1], ArrowUp: [0, -0.1, 1], ArrowDown: [0, 0.1, 1],
    '+': [0, 0, 0.9], '=': [0, 0, 0.9], '-': [0, 0, 1.11], _: [0, 0, 1.11],
  };
  canvas.addEventListener('keydown', (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey || !keys[e.key]) return;
    e.preventDefault(); earth.nudge(...keys[e.key]);
  });

  $('loading').hidden = true;
  canvas.dataset.ready = '';
  window.earthlight = earth;
} catch (error) {
  console.warn('Earthlight could not start:', error);
  const webgl = !!canvas.getContext('webgl2');
  showFallback(webgl ? "The planet's images didn't load. Check your connection and try again." : '');
}
