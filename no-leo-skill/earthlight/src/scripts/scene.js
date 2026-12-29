import {
  AdditiveBlending, BackSide, BufferGeometry, Float32BufferAttribute, Group, MathUtils, Mesh, PerspectiveCamera,
  Points, RepeatWrapping, Scene, ShaderMaterial, SphereGeometry, Spherical, SRGBColorSpace, TextureLoader, Vector3, WebGLRenderer,
} from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { SETTINGS as S } from './settings.js';
import { airShader, cloudShader, earthShader, starShader } from './shaders.js';

const rad = MathUtils.degToRad;
const base = import.meta.env.BASE_URL.replace(/\/?$/, '/');

function makeStars() {
  let seed = 7;                                       // same sky on every visit
  const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const position = [], size = [], tint = [], v = new Vector3();
  for (let i = 0; i < S.starCount; i++) {
    v.setFromSphericalCoords(60, Math.acos(rnd() * 2 - 1), rnd() * Math.PI * 2);
    const bright = 0.3 + 0.7 * rnd() ** 4, warm = rnd();
    position.push(v.x, v.y, v.z); size.push(1.9 + 1.7 * rnd() ** 4);
    tint.push(bright * (0.85 + 0.15 * warm), bright * 0.93, bright * (1.05 - 0.2 * warm));
  }
  const geometry = new BufferGeometry();
  geometry.setAttribute('position', new Float32BufferAttribute(position, 3));
  geometry.setAttribute('size', new Float32BufferAttribute(size, 1));
  geometry.setAttribute('tint', new Float32BufferAttribute(tint, 3));
  return new Points(geometry, new ShaderMaterial({ ...starShader, uniforms: { pixelRatio: { value: 1 } }, blending: AdditiveBlending, depthWrite: false, transparent: true }));
}

/** Throws if WebGL is unavailable; the returned promise rejects if a texture fails. */
export async function createEarth(canvas, { reducedMotion, dock, onContextLost, onContextRestored }) {
  const renderer = new WebGLRenderer({ canvas, antialias: true, powerPreference: 'high-performance' });
  renderer.setClearColor(0x04070f);
  const loader = new TextureLoader();
  const load = async (file, color) => {
    const t = await loader.loadAsync(`${base}textures/${file}`);
    if (color) t.colorSpace = SRGBColorSpace;
    t.wrapS = RepeatWrapping; t.anisotropy = Math.min(8, renderer.capabilities.getMaxAnisotropy());
    return t;
  };
  const [dayMap, nightMap, cloudMap] = await Promise.all([load('earth-day.jpg', true), load('earth-night.jpg', true), load('clouds.jpg', false)]);

  const scene = new Scene(), camera = new PerspectiveCamera(32, 1, 0.05, 200);
  const sunDir = { value: new Vector3() }, cloudShift = { value: 0 }, cloudAmount = { value: 1 };
  const globe = new Group(), sphere = new SphereGeometry(1, 128, 96);
  const earth = new Mesh(sphere, new ShaderMaterial({ ...earthShader, uniforms: { dayMap: { value: dayMap }, nightMap: { value: nightMap }, cloudMap: { value: cloudMap }, sunDir, cloudShift, cloudAmount } }));
  const clouds = new Mesh(sphere, new ShaderMaterial({ ...cloudShader, uniforms: { cloudMap: { value: cloudMap }, sunDir }, transparent: true, depthWrite: false }));
  clouds.scale.setScalar(1.008);
  const air = new Mesh(new SphereGeometry(1.25, 96, 64), new ShaderMaterial({ ...airShader, uniforms: { sunDir }, side: BackSide, blending: AdditiveBlending, transparent: true, depthWrite: false }));
  const stars = makeStars();
  globe.add(earth, clouds);
  globe.rotation.y = -Math.PI / 2 - rad(S.startLongitude);
  scene.add(stars, globe, air);

  const orbit = new OrbitControls(camera, canvas);
  Object.assign(orbit, { enablePan: false, enableDamping: true, dampingFactor: 0.07, rotateSpeed: 0.55, zoomSpeed: 0.7, minDistance: S.minDistance });

  // ---- camera ----
  let home = 5, tween = null, moved = false;
  const homeView = () => new Spherical(home, Math.PI / 2 - rad(S.startLatitude), 0);
  function place(view) { camera.position.setFromSpherical(view); orbit.update(); }
  function stopTween() { tween = null; }
  orbit.addEventListener('start', stopTween);
  canvas.addEventListener('wheel', stopTween, { passive: true });

  function settle() {                                 // drop any leftover drag momentum
    orbit.enableDamping = false; orbit.update(); orbit.enableDamping = true;
  }
  function resetView() {
    settle();
    const from = new Spherical().setFromVector3(camera.position), to = homeView();
    if (reducedMotion.matches) { place(to); return; }
    tween = { from, to, t: 0 };
  }
  function nudge(theta, phi, zoom) {                  // keyboard orbit and zoom
    stopTween();
    const v = new Spherical().setFromVector3(camera.position);
    v.theta += theta; v.phi = MathUtils.clamp(v.phi + phi, 0.05, Math.PI - 0.05);
    v.radius = MathUtils.clamp(v.radius * zoom, orbit.minDistance, orbit.maxDistance);
    place(v);
  }

  function resize() {
    const w = canvas.clientWidth, h = canvas.clientHeight;
    if (!w || !h) return;
    const ratio = Math.min(window.devicePixelRatio || 1, S.maxPixelRatio), dockHeight = dock.offsetHeight;
    renderer.setPixelRatio(ratio); renderer.setSize(w, h, false);
    stars.material.uniforms.pixelRatio.value = ratio;
    camera.aspect = w / h;
    camera.setViewOffset(w, h, 0, dockHeight * 0.42, w, h);   // centre the planet above the controls
    // Distance at which the disc fills the free space, whichever side is shorter.
    const disc = Math.min((h - dockHeight) * S.fill, w * 0.88) / h;
    const next = 1 / Math.sin(Math.atan(disc * Math.tan(rad(camera.fov / 2))));
    const keep = moved ? camera.position.length() / home : 1;
    home = next; orbit.maxDistance = home * S.maxZoomOut;
    if (tween) tween.to.radius = home;
    if (!moved) { place(homeView()); moved = true; } else { camera.position.setLength(MathUtils.clamp(home * keep, orbit.minDistance, orbit.maxDistance)); orbit.update(); }
    dirty = true;
  }

  // ---- state and loop ----
  const state = { rotating: !reducedMotion.matches, clouds: true };
  let last = 0, dirty = true, shownRatio = 0;
  orbit.addEventListener('change', () => { dirty = true; });
  function frame(now) {
    const dt = Math.min((now - last) / 1000, 0.1); last = now;
    if (shownRatio !== window.devicePixelRatio) { shownRatio = window.devicePixelRatio; resize(); }
    if (tween) {
      tween.t = Math.min(1, tween.t + dt / 0.9);
      const k = 1 - (1 - tween.t) ** 3, { from, to } = tween, turn = MathUtils.euclideanModulo(to.theta - from.theta + Math.PI, Math.PI * 2) - Math.PI;
      const done = tween.t === 1;
      place(new Spherical(MathUtils.lerp(from.radius, to.radius, k), MathUtils.lerp(from.phi, to.phi, k), from.theta + turn * k));
      if (done) tween = null;
    }
    orbit.update();
    if (state.rotating) { globe.rotation.y += rad(S.rotationSpeed) * dt; dirty = true; }
    // Clouds keep drifting when rotation is off, except for people who asked for less motion.
    if (state.clouds && (state.rotating || !reducedMotion.matches)) {
      clouds.rotation.y += rad(S.cloudDrift) * dt; cloudShift.value = clouds.rotation.y / (Math.PI * 2); dirty = true;
    }
    if (dirty) { renderer.render(scene, camera); dirty = false; }
  }
  canvas.addEventListener('webglcontextlost', (e) => { e.preventDefault(); renderer.setAnimationLoop(null); onContextLost(); });
  canvas.addEventListener('webglcontextrestored', () => { dirty = true; renderer.setAnimationLoop(frame); onContextRestored(); });
  new ResizeObserver(resize).observe(canvas);

  const api = {
    setRotation(on) { state.rotating = on; },
    setClouds(on) { state.clouds = on; clouds.visible = on; cloudAmount.value = on ? 1 : 0; dirty = true; },
    setSun(degrees) { sunDir.value.setFromSphericalCoords(1, Math.PI / 2 - rad(S.sunTilt), rad(degrees)); dirty = true; },
    resetView, nudge,
    // Read-only numbers, used by the checks described in the README.
    inspect: () => ({ camera: camera.position.toArray(), home, globe: globe.rotation.y, clouds: clouds.rotation.y, cloudsVisible: clouds.visible, sun: sunDir.value.toArray(), pixelRatio: renderer.getPixelRatio(), frames: renderer.info.render.frame }),
  };
  api.setSun(S.sunAngle);
  resize();
  renderer.setAnimationLoop(frame);
  return api;
}
