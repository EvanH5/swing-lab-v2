// A drawn clip through static/video/shottrack.js: node shottrack_case.mjs -> what it found, as JSON (test_shotvideo.py).
// A bright ball on speckled ground; a dark club swings past twice, a practice swing (faster) and then the one that hits.
import { follow } from "../static/video/shottrack.js";

const w = 960, h = 540, R = 7.5, HIT = 1500, ball = { x: 260.3, y: 400.6 }, v = [9.2, -3.1], times = [];
for (let i = 0; i < 430; i++) if (i % 5 !== 3) times.push(i * 1000 / 240);              // every fifth picture missing
let s = 7;
const rnd = () => (s = (s * 48271) % 2147483647) / 2147483647, ground = new Uint8Array(w * h).map(() => 70 + 25 * rnd());
function picture(t) {
  const px = ground.slice(), f = Math.max(0, (t - HIT) * 0.24), bx = ball.x + v[0] * f, by = ball.y + v[1] * f + 0.012 * f * f;
  const disc = (x, y, r, c) => { for (let j = Math.max(0, Math.floor(y - r - 1)); j <= Math.min(h - 1, y + r + 1); j++) for (let i = Math.max(0, Math.floor(x - r - 1)); i <= Math.min(w - 1, x + r + 1); i++) { const a = Math.max(0, Math.min(1, r + 0.5 - Math.hypot(i - x, j - y))); px[j * w + i] = px[j * w + i] * (1 - a) + c * a; } };
  for (const [at, speed, up] of [[500, 3.4, 60], [HIT, 2.6, 0]]) { const d = (t - at) * speed; if (Math.abs(d) < 330) disc(ball.x - 22 + d, ball.y - 6 - up - d * d / 900, 15, 25); }
  disc(bx, by, R, 235);
  return px;
}
const src = { times, w, h, get: async (idx, box, k) => idx.map((i) => {
  const b = box || { x: 0, y: 0, w, h }, W = Math.floor(b.w / k), H = Math.floor(b.h / k), px = new Uint8Array(W * H), all = picture(times[i]);
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) px[y * W + x] = all[(b.y + y * k) * w + b.x + x * k];
  return { t: times[i], px, w: W, h: H };
}) };
const r = await follow(src, { view: "face-on" });
const off = r.ball.map(([t, x, y]) => { const f = (t - HIT) * 0.24; return Math.hypot(x - ball.x - v[0] * f, y - ball.y - v[1] * f - 0.012 * f * f); });
console.log(JSON.stringify({ rest: [r.rest.x - ball.x, r.rest.y - ball.y, r.rest.r - R], t0: r.t0 - HIT, n: off.length, off: Math.max(...off) }));
