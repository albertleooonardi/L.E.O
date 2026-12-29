// All lighting uses world-space normals and one shared sun direction, so moving the sun moves the
// day-night boundary on the surface, the clouds and the atmosphere together.
export const globeVertex = /* glsl */ `
  varying vec2 vUv; varying vec3 vNormalW; varying vec3 vPositionW;
  void main() {
    vUv = uv;
    vNormalW = normalize(mat3(modelMatrix) * normal);
    vec4 world = modelMatrix * vec4(position, 1.0);
    vPositionW = world.xyz;
    gl_Position = projectionMatrix * viewMatrix * world;
  }`;

export const earthFragment = /* glsl */ `
  uniform sampler2D dayMap, nightMap, cloudMap;
  uniform vec3 sun, air;
  uniform float cloudAmount, cloudShift, cityLights;
  varying vec2 vUv; varying vec3 vNormalW; varying vec3 vPositionW;
  void main() {
    vec3 n = normalize(vNormalW), v = normalize(cameraPosition - vPositionW);
    float facing = dot(n, sun);
    float daylight = smoothstep(-0.10, 0.22, facing);
    vec3 surface = texture2D(dayMap, vUv).rgb;

    // Open water is the dark, blue part of the map: lift it a little and give it a soft sun glint.
    float water = smoothstep(1.3, 2.4, surface.b / (surface.r + 0.0015)) * (1.0 - smoothstep(0.10, 0.28, surface.r));
    surface = mix(surface * 1.18, surface * 1.15 + vec3(0.003, 0.013, 0.032), water);
    float mirror = max(dot(reflect(-sun, n), v), 0.0);
    float glint = (0.13 * pow(mirror, 90.0) + 0.05 * pow(mirror, 14.0)) * water;

    // The clouds turn slightly faster than the ground; look up where they are now to cast shadows.
    float cloud = texture2D(cloudMap, vec2(vUv.x - cloudShift, vUv.y)).r * cloudAmount;
    vec3 day = surface * (0.10 + 1.55 * max(facing, 0.0)) * (1.0 - 0.42 * cloud);
    day += vec3(1.0, 0.86, 0.66) * glint * (1.0 - cloud);
    // Low sun is warm: tint the narrow strip beside the boundary.
    float dusk = smoothstep(-0.10, 0.04, facing) * (1.0 - smoothstep(0.04, 0.30, facing));
    day *= mix(vec3(1.0), vec3(1.35, 0.86, 0.62), dusk * 0.7);

    // City lights: only the bright warm pixels of the night map, gone before the sun is up.
    float dark = 1.0 - smoothstep(-0.20, 0.0, facing);
    vec3 night = texture2D(nightMap, vUv).rgb;
    float lit = smoothstep(0.035, 0.5, night.r);
    vec3 lights = vec3(1.0, 0.70, 0.36) * lit * cityLights * dark * (1.0 - 0.72 * cloud);
    vec3 ground = surface * vec3(0.016, 0.026, 0.05);        // just enough to make out the coasts

    // Haze towards the limb, on the lit side.
    float rim = pow(1.0 - max(dot(n, v), 0.0), 3.2);
    vec3 color = mix(ground, day, daylight) + lights + air * rim * 0.62 * smoothstep(-0.22, 0.4, facing);
    gl_FragColor = vec4(color, 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
  }`;

export const cloudFragment = /* glsl */ `
  uniform sampler2D cloudMap;
  uniform vec3 sun;
  uniform float cloudAmount;
  varying vec2 vUv; varying vec3 vNormalW; varying vec3 vPositionW;
  void main() {
    vec3 n = normalize(vNormalW), v = normalize(cameraPosition - vPositionW);
    float facing = dot(n, sun), cover = texture2D(cloudMap, vUv).r;
    float dusk = smoothstep(-0.12, 0.02, facing) * (1.0 - smoothstep(0.02, 0.32, facing));
    vec3 color = mix(vec3(1.0), vec3(1.0, 0.66, 0.46), dusk * 0.75) * (0.05 + 1.02 * max(facing, 0.0));
    float daylight = smoothstep(-0.14, 0.16, facing);
    float edge = smoothstep(0.0, 0.28, dot(n, v));           // no hard outline at the limb
    gl_FragColor = vec4(color + vec3(0.004, 0.007, 0.014), smoothstep(0.05, 0.95, cover) * mix(0.22, 0.9, daylight) * cloudAmount * edge);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
  }`;

// The rim: a slightly larger shell seen from inside. Each pixel glows by how closely its line of
// sight passes the planet, which keeps the edge soft at every zoom level.
export const airVertex = /* glsl */ `
  varying vec3 vPositionW;
  void main() { vec4 world = modelMatrix * vec4(position, 1.0); vPositionW = world.xyz; gl_Position = projectionMatrix * viewMatrix * world; }`;
export const airFragment = /* glsl */ `
  uniform vec3 sun, air; uniform float shell;
  varying vec3 vPositionW;
  void main() {
    vec3 ray = normalize(vPositionW - cameraPosition);
    vec3 nearest = cameraPosition - ray * dot(cameraPosition, ray);
    float height = max(length(nearest) - 1.0, 0.0), top = shell - 1.0;
    float glow = (0.80 * exp(-height * 58.0) + 0.09 * exp(-height * 17.0)) * (1.0 - smoothstep(top * 0.35, top * 0.96, height));
    float sunward = smoothstep(-0.38, 0.55, dot(normalize(nearest), sun));
    gl_FragColor = vec4(mix(air, vec3(0.62, 0.80, 1.0), exp(-height * 60.0) * 0.5) * glow * sunward * 1.05, 1.0);
    #include <colorspace_fragment>
  }`;

export const starVertex = /* glsl */ `
  attribute float size; attribute vec3 tint; uniform float pixelRatio; varying vec3 vTint;
  void main() { vTint = tint; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); gl_PointSize = size * pixelRatio; }`;
export const starFragment = /* glsl */ `
  varying vec3 vTint;
  void main() { float d = length(gl_PointCoord - 0.5); gl_FragColor = vec4(vTint * smoothstep(0.5, 0.12, d), 1.0); }`;
