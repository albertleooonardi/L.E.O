// All lighting is done here, in world space, from one shared sun direction.
const vertex = /* glsl */ `
  varying vec2 vUv; varying vec3 vNormalW; varying vec3 vPosW;
  void main() {
    vUv = uv;
    vNormalW = normalize(mat3(modelMatrix) * normal);
    vec4 world = modelMatrix * vec4(position, 1.0);
    vPosW = world.xyz;
    gl_Position = projectionMatrix * viewMatrix * world;
  }`;
const light = /* glsl */ `
  // Daylight strength, and the warm tint sunlight takes close to the boundary.
  float daylight(float n) { return smoothstep(-0.07, 0.22, n) * (0.35 + 0.65 * pow(max(n, 0.0), 0.75)); }
  vec3 sunTint(float n) { return mix(vec3(1.0), vec3(1.0, 0.62, 0.4), exp(-pow((n - 0.04) / 0.12, 2.0)) * 0.75); }`;

export const earthShader = {
  vertexShader: vertex,
  fragmentShader: /* glsl */ `
    uniform sampler2D dayMap, nightMap, cloudMap;
    uniform vec3 sunDir; uniform float cloudShift, cloudAmount;
    varying vec2 vUv; varying vec3 vNormalW; varying vec3 vPosW;
    ${light}
    void main() {
      vec3 n = normalize(vNormalW), view = normalize(cameraPosition - vPosW);
      float ndl = dot(n, sunDir), ndv = max(dot(n, view), 0.0);
      vec3 day = texture2D(dayMap, vUv).rgb;
      float water = smoothstep(0.0005, 0.007, day.b - day.r * 1.08) * (1.0 - smoothstep(0.12, 0.3, day.r));
      day = mix(day * 1.55, day * 1.5 + vec3(0.002, 0.014, 0.036), water);

      float cloud = texture2D(cloudMap, vec2(vUv.x - cloudShift, vUv.y)).r * cloudAmount;
      float lit = daylight(ndl);
      vec3 color = day * lit * sunTint(ndl) * (1.0 - cloud * 0.35);

      // Sun glint on open water
      float glint = max(dot(reflect(-sunDir, n), view), 0.0);
      color += water * lit * (1.0 - cloud) * vec3(1.0, 0.88, 0.7) * (pow(glint, 60.0) * 0.22 + pow(glint, 14.0) * 0.035);

      // City lights: keep only the bright, warm part of the night map, and fade
      // it out through dusk, before the ground is lit.
      vec3 raw = texture2D(nightMap, vUv).rgb;
      float city = smoothstep(0.045, 0.55, raw.r);
      float night = 1.0 - smoothstep(-0.24, -0.03, ndl);
      color += vec3(1.0, 0.66, 0.32) * city * night * 1.9 * (1.0 - cloud * 0.75);
      color += day * vec3(0.010, 0.017, 0.032) * night;           // faint ground at night

      // Air seen through the edge of the disc
      float rim = pow(1.0 - ndv, 3.2);
      color += vec3(0.16, 0.42, 1.0) * rim * smoothstep(-0.25, 0.5, ndl) * 0.85;
      gl_FragColor = vec4(1.0 - exp(-color * 1.7), 1.0);
      #include <colorspace_fragment>
    }`,
};

export const cloudShader = {
  vertexShader: vertex,
  fragmentShader: /* glsl */ `
    uniform sampler2D cloudMap; uniform vec3 sunDir;
    varying vec2 vUv; varying vec3 vNormalW; varying vec3 vPosW;
    ${light}
    void main() {
      float ndl = dot(normalize(vNormalW), sunDir), cover = texture2D(cloudMap, vUv).r;
      vec3 color = vec3(0.92, 0.95, 1.0) * daylight(ndl + 0.03) * sunTint(ndl) + vec3(0.004, 0.006, 0.011);
      gl_FragColor = vec4(1.0 - exp(-color * 1.7), cover * 0.9);
      #include <colorspace_fragment>
    }`,
};

// Glow outside the disc, from how close each view ray passes to the surface.
export const airShader = {
  vertexShader: vertex,
  fragmentShader: /* glsl */ `
    uniform vec3 sunDir; varying vec3 vPosW;
    void main() {
      vec3 ray = normalize(vPosW - cameraPosition);
      vec3 nearest = cameraPosition - ray * dot(cameraPosition, ray);
      float height = max(length(nearest) - 1.0, 0.0), sun = dot(normalize(nearest), sunDir);
      float glow = (exp(-height / 0.016) * 0.55 + exp(-height / 0.05) * 0.15) * (1.0 - smoothstep(0.1, 0.23, height));
      vec3 tint = mix(vec3(0.75, 0.42, 0.34), vec3(0.22, 0.52, 1.0), smoothstep(-0.25, 0.1, sun));
      gl_FragColor = vec4(tint * glow * smoothstep(-0.32, 0.4, sun), 1.0);
      #include <colorspace_fragment>
    }`,
};

export const starShader = {
  vertexShader: /* glsl */ `
    attribute float size; attribute vec3 tint; uniform float pixelRatio; varying vec3 vTint;
    void main() { vTint = tint; gl_PointSize = size * pixelRatio; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`,
  fragmentShader: /* glsl */ `
    varying vec3 vTint;
    void main() { float d = length(gl_PointCoord - 0.5); gl_FragColor = vec4(vTint * smoothstep(0.5, 0.1, d), 1.0); }`,
};
