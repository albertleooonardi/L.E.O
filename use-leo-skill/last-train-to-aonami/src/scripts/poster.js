const poster = document.querySelector('.poster');
const sky = poster.querySelector('[data-sky]');
const sceneButtons = [...poster.querySelectorAll('[data-scene-button]')];
const motionButton = poster.querySelector('[data-motion-button]');
const reduced = matchMedia('(prefers-reduced-motion: reduce)');

for (const button of sceneButtons) {
  button.addEventListener('click', () => {
    poster.dataset.changed = '';                 // from now on, colours cross-fade
    poster.dataset.scene = button.dataset.sceneButton;
    sky.textContent = button.dataset.skyText;
    for (const b of sceneButtons) b.setAttribute('aria-pressed', String(b === button));
  });
}

function setPlaying(playing) {
  poster.dataset.motion = playing ? 'playing' : 'paused';
  motionButton.querySelector('[data-motion-label]').textContent = playing ? 'Pause' : 'Play';
  motionButton.querySelector('[data-icon="pause"]').toggleAttribute('hidden', !playing);
  motionButton.querySelector('[data-icon="play"]').toggleAttribute('hidden', playing);
}
motionButton.addEventListener('click', () => setPlaying(poster.dataset.motion !== 'playing'));
setPlaying(!reduced.matches);
reduced.addEventListener('change', () => { if (reduced.matches) setPlaying(false); });
