// Generates the original cloud map: node tools/make-clouds.mjs out.png
// Layered 3D noise sampled on a sphere (so there is no seam), twisted by a set
// of storms and thinned or thickened by latitude like real weather belts.
import { deflateSync } from 'node:zlib';
import { writeFileSync } from 'node:fs';
const W = 2048, H = 1024;
let seed = 20261;
const rnd = () => ((seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0) / 4294967296);
const perm = new Uint8Array(512), value = new Float32Array(256);
{ const p = [...Array(256).keys()]; for (let i = 255; i > 0; i--) { const j = (rnd() * (i + 1)) | 0; [p[i], p[j]] = [p[j], p[i]]; } for (let i = 0; i < 512; i++) perm[i] = p[i & 255]; for (let i = 0; i < 256; i++) value[i] = rnd() * 2 - 1; }
const s = (t) => t * t * t * (t * (t * 6 - 15) + 10), mix = (a, b, t) => a + (b - a) * t;
const smooth = (a, b, x) => { const t = Math.min(1, Math.max(0, (x - a) / (b - a))); return t * t * (3 - 2 * t); };
function noise(x, y, z) {
  const i = Math.floor(x), j = Math.floor(y), k = Math.floor(z), u = s(x - i), v = s(y - j), w = s(z - k);
  const at = (a, b, c) => value[perm[perm[perm[(i + a) & 255] + ((j + b) & 255)] + ((k + c) & 255)]];
  return mix(mix(mix(at(0, 0, 0), at(1, 0, 0), u), mix(at(0, 1, 0), at(1, 1, 0), u), v), mix(mix(at(0, 0, 1), at(1, 0, 1), u), mix(at(0, 1, 1), at(1, 1, 1), u), v), w);
}
function fbm(x, y, z, octaves) { let sum = 0, a = .5; for (let o = 0; o < octaves; o++) { sum += a * noise(x, y, z); x = x * 2.03 + 17.1; y = y * 2.03 + 9.2; z = z * 2.03 + 4.7; a *= .52; } return sum; }
const storms = Array.from({ length: 22 }, (_, i) => {
  const south = i % 2, tropical = i > 17, lat = (tropical ? 12 + rnd() * 10 : 36 + rnd() * 24) * (south ? -1 : 1) * Math.PI / 180, lon = rnd() * 2 * Math.PI;
  return { c: [Math.cos(lat) * Math.cos(lon), Math.sin(lat), Math.cos(lat) * Math.sin(lon)], r: tropical ? .07 + rnd() * .04 : .09 + rnd() * .08, turn: (south ? -1 : 1) * (1.5 + rnd() * 1.1) };
});
const band = (lat, at, width) => Math.exp(-(((lat - at) / width) ** 2));
const px = Buffer.alloc((W + 1) * H);
for (let y = 0; y < H; y++) {
  const lat = Math.PI / 2 - (y + .5) / H * Math.PI, deg = lat * 180 / Math.PI;
  const belt = .20 * band(deg, 6, 8) + .23 * band(deg, 50, 16) + .27 * band(deg, -52, 17) - .13 * band(deg, 23, 10) - .13 * band(deg, -22, 10) + .06 * band(deg, 80, 14);
  for (let x = 0; x < W; x++) {
    const lon = (x + .5) / W * 2 * Math.PI;
    const a0 = Math.cos(lat) * Math.cos(lon), b0 = Math.sin(lat), c0 = Math.cos(lat) * Math.sin(lon);
    let a = Math.cos(lat) * Math.cos(lon), b = Math.sin(lat), c = Math.cos(lat) * Math.sin(lon), boost = 0;
    for (const t of storms) {                       // twist space around each storm
      const [i, j, k] = t.c, dot = a * i + b * j + c * k;
      if (dot < .8) continue;
      const d = Math.sqrt(Math.max(0, 2 - 2 * dot)) / t.r;
      if (d > 3) continue;
      const g = Math.exp(-d * d), q = t.turn * g, cs = Math.cos(q), sn = Math.sin(q);
      const m = j * c - k * b, n = k * a - i * c, o = i * b - j * a;
      a = a * cs + m * sn + i * dot * (1 - cs); b = b * cs + n * sn + j * dot * (1 - cs); c = c * cs + o * sn + k * dot * (1 - cs);
      boost += .1 * g;
    }
    const wx = fbm(a * 2.3 + 5, b * 3.1, c * 2.3, 4), wy = fbm(a * 2.3, b * 3.1 + 11, c * 2.3 + 3, 4);
    const u = a * 3.1 + wx * 1.5, v = b * 5.6 + wy * 1.1, w = c * 3.1 - wx * 1.2;
    // Broad shapes follow the storms; the fine texture does not, so it never smears.
    const mass = fbm(u, v, w, 4), dx = a0 * 9 + wx * 2, dy = b0 * 13 + wy * 2, dz = c0 * 9 - wx * 2;
    const puffs = fbm(dx, dy, dz, 6), fine = fbm(a0 * 42 + puffs * 3, b0 * 50, c0 * 42, 4);
    const cover = mass * .85 + belt * .8 + boost + puffs * .62 + fine * .2;
    px[y * (W + 1) + 1 + x] = 255 * Math.min(1, smooth(.02, .66, cover) ** 1.15 * (.95 + fine * .6));
  }
}
const table = Array.from({ length: 256 }, (_, n) => { for (let k = 0; k < 8; k++) n = n & 1 ? 0xedb88320 ^ (n >>> 1) : n >>> 1; return n >>> 0; });
const chunk = (type, data) => { const body = Buffer.concat([Buffer.from(type), data]); let c = ~0; for (const v of body) c = table[(c ^ v) & 255] ^ (c >>> 8); const len = Buffer.alloc(4), crc = Buffer.alloc(4); len.writeUInt32BE(data.length); crc.writeUInt32BE(~c >>> 0); return Buffer.concat([len, body, crc]); };
const head = Buffer.alloc(13); head.writeUInt32BE(W, 0); head.writeUInt32BE(H, 4); head[8] = 8;
writeFileSync(process.argv[2] ?? 'clouds.png', Buffer.concat([Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]), chunk('IHDR', head), chunk('IDAT', deflateSync(px)), chunk('IEND', Buffer.alloc(0))]));
