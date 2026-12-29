import {
  AdditiveBlending, BackSide, BufferAttribute, BufferGeometry, Color, Group, MathUtils, Mesh, PerspectiveCamera, Points,
  RepeatWrapping, Scene, ShaderMaterial, SphereGeometry, Spherical, SRGBColorSpace, TextureLoader, Vector3, WebGLRenderer,
} from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import dayUrl from '../assets/earth-day.jpg?url';
import nightUrl from '../assets/earth-night.jpg?url';
import cloudsUrl from '../assets/earth-clouds.jpg?url';
import { settings } from './settings.js';
import { airFragment, airVertex, cloudFragment, earthFragment, globeVertex, starFragment, starVertex } from './shaders.js';

const rad = MathUtils.degToRad;

/** Builds the scene in `canvas`. `freeArea()` returns the part of the page the planet may use, in CSS pixels. */
export async function createGlobe(canvas, { freeArea, reducedMotion }) {
  const renderer = new WebGLRenderer({ canvas, antialias: true, powerPreference: 'high-performance' });
  const scene = new Scene();
  const camera = new PerspectiveCamera(32, 1, 0.1, 200);
  const state = { rotating: !reducedMotion, clouds: true };

  // Textures
  const loader = new TextureLoader();
  const [day, night, clouds] = await Promise.all([dayUrl, nightUrl, cloudsUrl].map((url) => loader.loadAsync(url)));
  for (const map of [day, night, clouds]) { map.wrapS = RepeatWrapping; map.anisotropy = Math.min(8, renderer.capabilities.getMaxAnisotropy()); }
  day.colorSpace = night.colorSpace = SRGBColorSpace;      // clouds stay linear: they are used as coverage

  // Planet
  const sun = { value: new Vector3() }, air = { value: new Color(...settings.atmosphere) }, cloudAmount = { value: 1 }, cloudShift = { value: 0 };
  const sphere = new SphereGeometry(1, 128, 96);
  const planet = new Group();
  const earth = new Mesh(sphere, new ShaderMaterial({
    vertexShader: globeVertex, fragmentShader: earthFragment,
    uniforms: { dayMap: { value: day }, nightMap: { value: night }, cloudMap: { value: clouds }, sun, air, cloudAmount, cloudShift, cityLights: { value: settings.cityLights } },
  }));
  const cloudLayer = new Mesh(sphere, new ShaderMaterial({
    vertexShader: globeVertex, fragmentShader: cloudFragment, uniforms: { cloudMap: { value: clouds }, sun, cloudAmount }, transparent: true, depthWrite: false,
  }));
  cloudLayer.scale.setScalar(settings.cloudHeight);
  planet.add(earth, cloudLayer);
  const shell = 1.24;
  const atmosphere = new Mesh(sphere, new ShaderMaterial({
    vertexShader: airVertex, fragmentShader: airFragment, uniforms: { sun, air, shell: { value: shell } },
    side: BackSide, blending: AdditiveBlending, transparent: true, depthWrite: false,
  }));
  atmosphere.scale.setScalar(shell);
  // On the sphere's map, longitude -90 faces +z (the camera) when nothing is turned.
  planet.rotation.y = -rad(settings.view.longitude + 90);
  const stars = createStars();
  scene.add(planet, atmosphere, stars);

  // Camera
  const controls = new OrbitControls(camera, canvas);
  Object.assign(controls, { enablePan: false, enableDamping: !reducedMotion, dampingFactor: 0.07, rotateSpeed: 0.55, zoomSpeed: 0.7 });
  const home = new Spherical(4, Math.PI / 2 - rad(settings.view.latitude), 0);
  const place = (s) => camera.position.setFromSpherical(s);
  const here = () => new Spherical().setFromVector3(camera.position);
  let flight = null, size = '';

  function resize() {
    const w = canvas.clientWidth, h = canvas.clientHeight, ratio = Math.min(devicePixelRatio || 1, settings.maxPixelRatio);
    if (!w || !h) return;
    const area = freeArea(), key = [w, h, ratio, area.top, area.bottom].join();
    if (key === size) return;
    const first = !size;
    size = key;
    renderer.setPixelRatio(ratio);
    renderer.setSize(w, h, false);
    stars.material.uniforms.pixelRatio.value = ratio;
    camera.aspect = w / h;
    // Shift the picture so the planet sits in the middle of the space the controls leave free.
    camera.setViewOffset(w, h, 0, h / 2 - (area.top + area.bottom) / 2, w, h);
    // Distance at which the planet's outline fills the wanted share of that space.
    const radius = Math.min(w, area.bottom - area.top) * settings.fill / 2;
    const tangent = radius / (h / 2) * Math.tan(rad(camera.fov / 2));
    const distance = Math.sqrt(1 + 1 / (tangent * tangent));
    const s = first ? home.clone() : here();
    s.radius = first ? distance : MathUtils.clamp(s.radius * distance / home.radius, settings.zoom.nearest, distance * settings.zoom.farthest);
    home.radius = distance;
    controls.minDistance = settings.zoom.nearest;
    controls.maxDistance = distance * settings.zoom.farthest;
    place(s);
    controls.update();
  }

  function stopFlight() { flight = null; }
  controls.addEventListener('start', stopFlight);
  canvas.addEventListener('wheel', stopFlight, { passive: true });

  /** Turn by degrees and scale the distance; used by the keyboard. */
  function nudge(turn, tilt, zoom = 1) {
    stopFlight();
    const s = here();
    s.theta += rad(turn);
    s.phi = MathUtils.clamp(s.phi + rad(tilt), 0.05, Math.PI - 0.05);
    s.radius = MathUtils.clamp(s.radius * zoom, controls.minDistance, controls.maxDistance);
    place(s);
  }

  function resetView() {
    // Drop any leftover drag momentum before flying home.
    const damping = controls.enableDamping;
    controls.enableDamping = false; controls.update(); controls.enableDamping = damping;
    if (reducedMotion) { place(home); return; }
    const from = here();
    from.theta = MathUtils.euclideanModulo(from.theta + Math.PI, Math.PI * 2) - Math.PI;   // the short way round
    flight = { from, t: 0 };
  }

  function setSun(degrees) {
    const a = rad(degrees), e = rad(settings.sunElevation);
    sun.value.set(Math.sin(a) * Math.cos(e), Math.sin(e), Math.cos(a) * Math.cos(e));
  }
  setSun(settings.sunAngle);

  // Loop
  let last = 0;
  function frame(now) {
    const dt = Math.min((now - last) / 1000, 0.1);
    last = now;
    resize();
    if (state.rotating) planet.rotation.y += rad(settings.rotationSpeed) * dt;
    if (state.rotating || !reducedMotion) cloudLayer.rotation.y += rad(settings.cloudDrift) * dt;
    cloudShift.value = cloudLayer.rotation.y / (Math.PI * 2);
    const target = state.clouds ? 1 : 0;
    cloudAmount.value = reducedMotion ? target : MathUtils.damp(cloudAmount.value, target, 7, dt);
    cloudLayer.visible = cloudAmount.value > 0.004;
    if (flight) {
      flight.t = Math.min(flight.t + dt / 0.9, 1);
      const k = 1 - (1 - flight.t) ** 3, { from } = flight;
      place(new Spherical(MathUtils.lerp(from.radius, home.radius, k), MathUtils.lerp(from.phi, home.phi, k), MathUtils.lerp(from.theta, home.theta, k)));
      if (flight.t === 1) flight = null;
    }
    controls.update();
    renderer.render(scene, camera);
  }
  resize();
  renderer.setAnimationLoop(frame);

  return {
    setSun, nudge, resetView,
    setRotating(on) { state.rotating = on; },
    setClouds(on) { state.clouds = on; },
    /** Numbers for tests and debugging. */
    inspect: () => ({
      camera: camera.position.toArray(), home: new Vector3().setFromSpherical(home).toArray(), sun: sun.value.toArray(),
      spin: planet.rotation.y, clouds: cloudAmount.value, cloudSpin: cloudLayer.rotation.y, buffer: [canvas.width, canvas.height], flying: !!flight,
    }),
  };
}

function createStars() {
  let seed = 41;
  const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const position = [], size = [], tint = [];
  for (let i = 0; i < settings.stars; i++) {
    const z = random() * 2 - 1, a = random() * Math.PI * 2, r = Math.sqrt(1 - z * z);
    position.push(r * Math.cos(a) * 90, z * 90, r * Math.sin(a) * 90);
    const bright = random() ** 5;                          // many faint, very few bright
    size.push(1.9 + bright * 2);
    const level = 0.3 + random() * 0.3 + bright * 0.4, warm = random();
    tint.push(level * (0.86 + warm * 0.14), level * 0.93, level * (1.06 - warm * 0.16));
  }
  const geometry = new BufferGeometry();
  geometry.setAttribute('position', new BufferAttribute(new Float32Array(position), 3));
  geometry.setAttribute('size', new BufferAttribute(new Float32Array(size), 1));
  geometry.setAttribute('tint', new BufferAttribute(new Float32Array(tint), 3));
  const stars = new Points(geometry, new ShaderMaterial({
    vertexShader: starVertex, fragmentShader: starFragment, uniforms: { pixelRatio: { value: 1 } }, blending: AdditiveBlending, transparent: true, depthWrite: false,
  }));
  stars.renderOrder = -1;
  return stars;
}
