const root = document.documentElement;
const motionButton = document.getElementById('motion');
const label = document.getElementById('motion-label');
const icon = document.getElementById('motion-icon');
const caption = document.getElementById('caption');
const sceneButtons = [...document.querySelectorAll('[data-scene-button]')];
const reduced = matchMedia('(prefers-reduced-motion: reduce)');

const icons = { playing: 'M2 1H6V15H2ZM10 1H14V15H10Z', paused: 'M3 1L14 8L3 15Z' };

function setMotion(state) {
  root.dataset.motion = state;
  label.textContent = state === 'playing' ? 'Pause' : 'Play';
  icon.setAttribute('d', icons[state]);
}

function setScene(button) {
  root.dataset.scene = button.dataset.sceneButton;
  caption.textContent = button.dataset.caption;
  for (const b of sceneButtons) b.setAttribute('aria-pressed', String(b === button));
}

setMotion(reduced.matches ? 'paused' : 'playing');
reduced.addEventListener('change', () => { if (reduced.matches) setMotion('paused'); });
motionButton.addEventListener('click', () => setMotion(root.dataset.motion === 'playing' ? 'paused' : 'playing'));
for (const b of sceneButtons) b.addEventListener('click', () => setScene(b));
