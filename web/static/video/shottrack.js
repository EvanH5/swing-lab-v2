// Finds the ball and the clubhead in the frames round a hit. Pixels only: what they mean in metres is worked out by the
// server (swinglab/shotvideo.py). No page and no video element in here, so the tests run it in Node on made-up clips
// (web/tools/shot_clips.py, web/tools/shot_check.py).
//
// A picture is { t (ms, real time), px (Uint8Array, one color), w, h }, all of one size. The camera stands still. Red is the
// color to use: grass is dark in it, and white, yellow and orange balls are bright. In grey a yellow ball nearly vanishes.
//
//   findRest(before, after)         the ball at rest: a round thing that is there before the hit and gone after it
//   whenGone(frames, rest)          between which two frames it left
//   flight(frames, rest, gone)      where it is in each frame after that
//   trackHead(frames, rest, club)   where the middle of the clubface is in each frame before that. The sensor knows which way
//                                   the club was turned, so the head's own outline (from its CAD) is looked for.

const clamp = (v, a, b) => (v < a ? a : v > b ? b : v);
const median = (xs) => { const a = Array.from(xs).sort((p, q) => p - q), n = a.length; return n ? (n % 2 ? a[n >> 1] : (a[n / 2 - 1] + a[n / 2]) / 2) : NaN; };

/** Each pixel's middle value over the pictures (at most 15 of them, spread out). */
function background(pics) {
  const n = Math.min(15, pics.length), F = Array.from({ length: n }, (_, i) => pics[Math.floor((i + 0.5) * pics.length / n)].px);
  const out = new Uint8Array(F[0].length), b = new Uint8Array(n), mid = n >> 1;
  for (let q = 0; q < out.length; q++) {
    for (let i = 0; i < n; i++) { const v = F[i][q]; let j = i; while (j > 0 && b[j - 1] > v) { b[j] = b[j - 1]; j--; } b[j] = v; }
    out[q] = b[mid];
  }
  return out;
}

/** How much two pictures of the same thing differ by noise alone (grey levels, sd). */
function noiseOf(a, b) {
  const d = [];
  for (let q = 0; q < a.length; q += 97) d.push(Math.abs(a[q] - b[q]));
  return Math.max(1, median(d) * 1.48);
}

/** Connected areas of d > thr: [{ n, x0, y0, x1, y1, cx, cy }]. */
function areas(d, w, h, thr, min, max) {
  const seen = new Uint8Array(w * h), stack = [], out = [];
  for (let s = 0; s < d.length; s++) {
    if (seen[s] || d[s] <= thr) continue;
    seen[s] = 1; stack.push(s);
    let n = 0, x0 = w, y0 = h, x1 = 0, y1 = 0, sx = 0, sy = 0, sw = 0;
    while (stack.length) {
      const q = stack.pop(), x = q % w, y = (q / w) | 0, v = d[q];
      n++; sx += x * v; sy += y * v; sw += v;
      if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y;
      if (x > 0 && !seen[q - 1] && d[q - 1] > thr) { seen[q - 1] = 1; stack.push(q - 1); }
      if (x < w - 1 && !seen[q + 1] && d[q + 1] > thr) { seen[q + 1] = 1; stack.push(q + 1); }
      if (y > 0 && !seen[q - w] && d[q - w] > thr) { seen[q - w] = 1; stack.push(q - w); }
      if (y < h - 1 && !seen[q + w] && d[q + w] > thr) { seen[q + w] = 1; stack.push(q + w); }
    }
    if (n >= min && n <= max) out.push({ n, x0, y0, x1, y1, cx: sx / sw, cy: sy / sw });
  }
  return out;
}

const at = (d, w, h, x, y) => {                       // between pixels; pixel centres on whole numbers
  const i = Math.floor(x), j = Math.floor(y);
  if (i < 0 || j < 0 || i >= w - 1 || j >= h - 1) return 0;
  const a = x - i, b = y - j, q = j * w + i;
  return (d[q] * (1 - a) + d[q + 1] * a) * (1 - b) + (d[q + w] * (1 - a) + d[q + w + 1] * a) * b;
};

/** The circle whose edge is where d falls to half of what it is just inside: rays from the middle, then a least-squares circle,
 *  without the strays. A ball in the sun is dark underneath, so each side has its own half. */
function circle(d, w, h, x, y, r, tight = false) {
  let fit = { x, y, r, miss: 9 };
  for (let turn = 0; turn < 3; turn++) {
    const P = [];
    for (let k = 0; k < 72; k++) {
      const c = Math.cos(k * Math.PI / 36), s = Math.sin(k * Math.PI / 36), v = [];
      for (let q = 0; q < fit.r * 1.7; q += 0.25) v.push(at(d, w, h, fit.x + c * q, fit.y + s * q));
      const inside = median(v.slice(Math.floor(fit.r * 1.4), Math.floor(fit.r * 2.9)));       // 0.35 to 0.72 of the way out
      if (inside < 8) continue;
      for (let i = Math.floor(fit.r * (tight ? 3.2 : 2)); i < v.length; i++) if (v[i] < inside / 2 && (!tight || v[i - 1] >= inside / 2)) { const e = 0.25 * (i - (inside / 2 - v[i]) / Math.max(1e-6, v[i - 1] - v[i])); P.push([fit.x + c * e, fit.y + s * e]); break; }
    }
    if (P.length < 24) return null;
    let use = P;
    for (let it = 0; it < 4; it++) {
      const m = [0, 0, 0, 0, 0, 0, 0, 0, 0], n = use.length;
      for (const [px, py] of use) { const a = px - fit.x, b = py - fit.y, z = a * a + b * b; m[0] += a; m[1] += b; m[2] += a * a; m[3] += a * b; m[4] += b * b; m[5] += z; m[6] += a * z; m[7] += b * z; }
      const s = solve([[m[2], m[3], m[0]], [m[3], m[4], m[1]], [m[0], m[1], n]], [m[6], m[7], m[5]]);
      if (!s) return null;
      const cx = s[0] / 2, cy = s[1] / 2, cr = Math.sqrt(Math.max(0.1, s[2] + cx * cx + cy * cy));
      const nx = fit.x + cx, ny = fit.y + cy, off = P.map(([px, py]) => Math.hypot(px - nx, py - ny) - cr), lim = Math.max(0.4, 2.5 * median(off.map(Math.abs)));
      use = P.filter((_, i) => Math.abs(off[i]) <= lim);
      fit = { x: nx, y: ny, r: cr, miss: median(off.map(Math.abs)), kept: use.length / 72 };
      if (use.length < 20 || !(cr > 3 && cr < 90)) return null;
    }
  }
  return fit;
}

/** A first guess for circle() where something bright lies behind the ball (a line on the mat): the ring that most of the way
 *  round is much brighter just inside than just outside. */
function ring(d, w, h, x, y, r) {
  const dirs = Array.from({ length: 36 }, (_, k) => [Math.cos(k * Math.PI / 18), Math.sin(k * Math.PI / 18)]);
  const good = (cx, cy, cr) => { let s = 0; for (const [c, e] of dirs) { const a = at(d, w, h, cx + c * (cr - 1.2), cy + e * (cr - 1.2)), b = at(d, w, h, cx + c * (cr + 1.2), cy + e * (cr + 1.2)); s += clamp((a - b) / Math.max(12, a), 0, 1); } return s / 36; };
  let best = { q: 0 };
  for (let cr = Math.max(4.5, 0.8 * r); cr <= 2.4 * r; cr += 0.7) for (let j = -r * 1.3; j <= r * 1.3; j += 1) for (let i = -r * 0.6; i <= r * 0.6; i += 1) { const q = good(x + i, y + j, cr); if (q > best.q) best = { q, x: x + i, y: y + j, r: cr }; }
  return best.q > 0.5 ? best : null;
}

function solve(A, y) {
  const n = y.length, M = A.map((r, i) => [...r, y[i]]);
  for (let i = 0; i < n; i++) {
    let p = i;
    for (let k = i + 1; k < n; k++) if (Math.abs(M[k][i]) > Math.abs(M[p][i])) p = k;
    if (Math.abs(M[p][i]) < 1e-12) return null;
    [M[i], M[p]] = [M[p], M[i]];
    for (let k = 0; k < n; k++) if (k !== i) { const f = M[k][i] / M[i][i]; for (let j = i; j <= n; j++) M[k][j] -= f * M[i][j]; }
  }
  return M.map((r, i) => r[n] / r[i]);
}

/**
 * The ball at rest. before / after: pictures from before and after the hit, with the club out of the way in most of them.
 * near: { x, y } where the player pointed, or { x, y, r } a circle they drew, or null. -> [{ x, y, r, sign (+1: brighter than the ground), sure (0..1) }], best first.
 */
function findRest(before, after, near = null) {
  const { w, h } = before[0], B = background(before), A = background(after), d = new Int16Array(w * h);
  const noise = noiseOf(before[0].px, before[before.length - 1].px), out = [];
  if (near && near.r) {                                                          // drawn by hand: a poor ruler, so the picture's own edge corrects it if it has one there
    const sign = at(B, w, h, near.x, near.y) >= at(A, w, h, near.x, near.y) ? 1 : -1;
    for (let q = 0; q < d.length; q++) d[q] = sign * (B[q] - A[q]);
    const c = circle(d, w, h, near.x, near.y, near.r);
    return [c && c.kept > 0.75 && c.miss < 0.08 * c.r && Math.abs(c.r / near.r - 1) < 0.3 && Math.hypot(c.x - near.x, c.y - near.y) < near.r * 0.6 ? { x: c.x, y: c.y, r: c.r, sign, sure: 0.7 } : { ...near, sign, sure: 0 }];
  }
  for (const sign of [1, -1]) {
    for (let q = 0; q < d.length; q++) d[q] = sign * (B[q] - A[q]);
    for (const thr of [Math.max(14, 5 * noise), Math.max(30, 9 * noise), 60]) for (const a of areas(d, w, h, thr, 60, 9000)) {
      const bw = a.x1 - a.x0 + 1, bh = a.y1 - a.y0 + 1, r0 = Math.min(bw, bh) / 2;
      if (r0 < 5 || r0 > 60 || Math.max(bw, bh) > 2.6 * Math.min(bw, bh) || a.n < 0.4 * bw * bh) continue;
      if (near && Math.hypot(a.cx - near.x, a.cy - near.y) > 60) continue;
      // a ball is one brightness inside, brighter than what's under it, and its edge is a circle most of the way round
      const rate = (c, far) => (!c || c.r < 4.5 || c.r > 60 || Math.hypot(c.x - a.cx, c.y - a.cy) > far ? 0
        : clamp(1 - c.miss / (0.08 * c.r + 0.25), 0, 1) * clamp((c.kept - 0.4) / 0.45, 0, 1) * clamp(at(d, w, h, c.x, c.y) / 60, 0.2, 1) * (sign > 0 ? 1 : 0.35));
      let c = circle(d, w, h, (a.x0 + a.x1) / 2, bw > bh * 1.15 ? a.y0 + r0 : (a.y0 + a.y1) / 2, r0), sure = rate(c, r0);
      if (sure < 0.4 && r0 < 25) {
        const g = ring(d, w, h, a.cx, a.cy, r0), c2 = g && circle(d, w, h, g.x, g.y, g.r, true), s2 = rate(c2, 2 * r0) * 0.8;
        if (s2 > sure) { c = c2; sure = s2; }
      }
      if (sure > 0.05 && !out.some((o) => Math.hypot(o.x - c.x, o.y - c.y) < c.r && o.sure >= sure)) out.push({ x: c.x, y: c.y, r: c.r, sign, sure });
    }
  }
  return out.sort((p, q) => q.sure - p.sure).filter((c, i, all) => !all.slice(0, i).some((o) => Math.hypot(o.x - c.x, o.y - c.y) < c.r));
}

/** The last frame that still has the ball in its place and the first in which it has left for good: { last, first } (indices), or null. */
function whenGone(frames, rest) {
  const { w, h } = frames[0], R = Math.max(2, rest.r * 0.7), spots = [];
  for (let y = Math.ceil(rest.y - R); y <= rest.y + R; y++) for (let x = Math.ceil(rest.x - R); x <= rest.x + R; x++) if ((x - rest.x) ** 2 + (y - rest.y) ** 2 < R * R && x >= 0 && y >= 0 && x < w && y < h) spots.push(y * w + x);
  const n = frames.length, m = Math.max(3, n >> 3), look = (fs) => spots.map((q) => median(fs.map((f) => f.px[q])));
  const was = look(frames.slice(0, m)), then = look(frames.slice(-m)), size = spots.reduce((s, _, i) => s + (was[i] - then[i]) ** 2, 0);
  if (size / spots.length < 36) return null;
  const there = frames.map((f) => spots.reduce((s, q, i) => s + (f.px[q] - then[i]) * (was[i] - then[i]), 0) / size), off = frames.map((f) => Math.sqrt(spots.reduce((s, q, i) => s + (f.px[q] - was[i]) ** 2, 0) / size));
  let last = -1;
  for (let k = 0; k < n; k++) if (off[k] < 0.35 && there[k] > 0.65) last = k;
  if (last < 0 || last >= n - 2) return null;
  // the head in front of the ball isn't the ball gone: that is when its place looks as it does later
  const bare = frames.map((f) => Math.sqrt(spots.reduce((s, q, i) => s + (f.px[q] - then[i]) ** 2, 0) / size));
  let first = last + 1;
  while (first < n - 1 && bare[first] > 0.5 && frames[first].t < frames[last].t + 26) first++;
  return { last, first, off };
}

// ---------------------------------------------------------------- the ball in the air
/** A round spot of radius r smeared by (bx, by) px, as a small picture with mean 0 and size 1. */
function spot(r, bx, by) {
  const R = Math.ceil(r * 1.45 + Math.max(Math.abs(bx), Math.abs(by)) / 2 + 1), n = 2 * R + 1, p = new Float32Array(n * n), steps = Math.max(1, Math.ceil(Math.hypot(bx, by)));
  for (let k = 0; k < steps; k++) {
    const f = steps > 1 ? k / (steps - 1) - 0.5 : 0;
    for (let y = -R, q = 0; y <= R; y++) for (let x = -R; x <= R; x++, q++) p[q] += clamp(r - Math.hypot(x - f * bx, y - f * by) + 0.5, 0, 1) / steps;
  }
  let m = 0, s = 0;
  for (const v of p) m += v / p.length;
  for (let q = 0; q < p.length; q++) { p[q] -= m; s += p[q] * p[q]; }
  s = Math.sqrt(s);
  for (let q = 0; q < p.length; q++) p[q] /= s;
  return { R, n, p };
}
/** How well picture d looks like the spot at whole pixel (x, y): -1..1. */
function like(d, w, h, t, x, y) {
  if (x < t.R || y < t.R || x >= w - t.R || y >= h - t.R) return -1;
  let s = 0, ss = 0, c = 0, i = 0;
  for (let j = -t.R; j <= t.R; j++) for (let q = (y + j) * w + x - t.R, e = q + t.n; q < e; q++) { const v = d[q]; s += v; ss += v * v; c += v * t.p[i++]; }
  return c / Math.sqrt(Math.max(1, ss - s * s / t.p.length));
}
const top3 = (a, b, c) => { const e = a - 2 * b + c; return e < 0 ? clamp(0.5 * (a - c) / e, -0.6, 0.6) : 0; };
/** The best place for the spot within `reach` px of (x, y), between pixels: { x, y, q }. */
function settle(d, w, h, t, x, y, reach) {
  let bx = Math.round(x), by = Math.round(y), b = -2;
  const X = bx, Y = by, step = reach > 6 ? 2 : 1;
  for (let j = -reach; j <= reach; j += step) for (let i = -reach; i <= reach; i += step) { const q = like(d, w, h, t, X + i, Y + j); if (q > b) { b = q; bx = X + i; by = Y + j; } }
  for (let moved = true, k = 0; moved && k < 12; k++) {
    moved = false;
    for (const [i, j] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) { const q = like(d, w, h, t, bx + i, by + j); if (q > b) { b = q; bx += i; by += j; moved = true; break; } }
  }
  if (b < 0) return { x, y, q: b };
  return { x: bx + top3(like(d, w, h, t, bx - 1, by), b, like(d, w, h, t, bx + 1, by)), y: by + top3(like(d, w, h, t, bx, by - 1), b, like(d, w, h, t, bx, by + 1)), q: b };
}

const HIDE_MS = 36;
const FLY_MS = 75;                 // how long the ball is followed
/**
 * The ball after the hit. gone: whenGone's. view: "behind" | "face-on".
 * -> { points: [{ t, x, y, r, q }], t0 (ms, when it left, roughly) } or null.
 */
function flight(frames, rest, gone, view) {
  const { w, h } = frames[0], t1 = frames[gone.last].t;
  // from behind, the head hides the ball for up to HIDE_MS before it hits it, so the ball may have left later than it was lost
  const t2 = view === "behind" ? t1 + HIDE_MS : frames[gone.first].t;
  const F = frames.filter((f) => f.t > t1 && f.t <= t2 + FLY_MS), late = frames.filter((f) => f.t > t2 + 8);
  if (F.length < 3 || late.length < 5) return null;
  const A = background(late), noise = noiseOf(late[0].px, late[late.length - 1].px), thr = Math.max(14, 5 * noise);
  const D = F.map((f) => { const d = new Int16Array(w * h); for (let q = 0; q < d.length; q++) d[q] = Math.max(0, rest.sign * (f.px[q] - A[q])); return d; });
  // everything ball-like in each frame: right size, or as wide as the ball and drawn out by its speed
  const area = Math.PI * rest.r ** 2, C = [];
  D.forEach((d, k) => {
    for (const a of areas(d, w, h, thr, 12, area * 4)) {
      const bw = a.x1 - a.x0 + 1, bh = a.y1 - a.y0 + 1, r = Math.min(bw, bh) / 2;
      if (r < 1.8 || r > rest.r * 1.35 || a.n < 0.5 * bw * bh * (Math.max(bw, bh) > 2 * r * 1.3 ? 0.6 : 1)) continue;
      if (Math.hypot(a.cx - rest.x, a.cy - rest.y) < rest.r * 0.6) continue;
      C.push({ k, t: F[k].t, x: a.cx, y: a.cy, r });
    }
  });
  // straight away from its place; seen from behind it also slows down and shrinks as it gets further off
  let best = null;
  const place = (m, t) => { const u = Math.max(0, t - m.t0), g = u / (1 + m.far * u); return [rest.x + m.vx * g, rest.y + m.vy * g, rest.r / (1 + m.far * u)]; };
  const judge = (m) => {
    let s = 0, n = 0, miss = 0;
    for (let k = 0; k < F.length; k++) {
      const [x, y, r] = place(m, F[k].t);
      let b = 1;
      for (const c of C) if (c.k === k) { const e = Math.hypot(c.x - x, c.y - y) / (2 + 0.35 * rest.r) + Math.abs(c.r - r) / (0.6 * rest.r); if (e < b) b = e; }
      if (b < 1) n++; else if (x > rest.r && y > rest.r && x < w - rest.r && y < h - rest.r) miss++;
      s += 1 - b;
    }
    return { s: s - 0.25 * miss, n };
  };
  const parts = Math.max(4, Math.round((t2 - t1) / (view === "behind" ? 1.5 : 0.4)));
  const search = () => { for (let s = 0; s <= parts; s++) {
    const t0 = t1 + (t2 - t1) * s / parts;
    for (const a of C) {
      const ua = a.t - t0;
      if (ua < 1) continue;
      const da = Math.hypot(a.x - rest.x, a.y - rest.y);
      if (da / ua < 0.12 * rest.r || da / ua > 6 * rest.r) continue;
      if (view === "behind" ? a.y > rest.y : Math.abs(a.x - rest.x) < 0.4 * (a.y - rest.y)) continue;
      const fars = view === "behind" ? [0.004, 0.007, 0.010, 0.014, 0.019, 0.026] : [0];
      for (const far of fars) {
        const g = ua / (1 + far * ua), m = { t0, far, vx: (a.x - rest.x) / g, vy: (a.y - rest.y) / g }, j = judge(m);
        if (j.n >= 3 && (!best || j.s > best.s)) best = { ...m, ...j };
      }
    }
  } };
  search();
  if ((!best || best.s < 0.35 * F.length) && view !== "behind") {
    // a slow ball flies in front of the head and shaft and is one area with them: look for its shape instead
    const t = spot(rest.r / 2, 0, 0);
    D.forEach((d, k) => {
      const e = small(d, w, h, 2), Q = new Float32Array(e.w * e.h).fill(-1), far = 6 * rest.r * (F[k].t - t1) / 2;
      const xa = Math.max(1, Math.floor(rest.x / 2 - far)), xb = Math.min(e.w - 2, Math.ceil(rest.x / 2 + far)), yb = Math.min(e.h - 2, Math.ceil((rest.y + rest.r) / 2));
      for (let y = 1; y <= yb; y++) for (let x = xa; x <= xb; x++) if (e.p[y * e.w + x] > thr) Q[y * e.w + x] = like(e.p, e.w, e.h, t, x, y);
      for (let y = 1; y <= yb; y++) for (let x = xa; x <= xb; x++) {
        const q = y * e.w + x, v = Q[q];
        if (v > 0.6 && v >= Q[q - 1] && v > Q[q + 1] && v >= Q[q - e.w] && v > Q[q + e.w] && Math.hypot(2 * x - rest.x, 2 * y - rest.y) > rest.r * 0.6) C.push({ k, t: F[k].t, x: 2 * x + 0.5, y: 2 * y + 0.5, r: rest.r });
      }
    });
    search();
  }
  if (!best || best.s < 1.4) return null;
  // then each place by the ball's own look, near where the others say it is
  const line = (m, pts) => {
    const use = pts.filter((p) => p.q > 0.55);
    if (use.length < 3) return m;
    let P = [m.vx, m.vy, m.far, m.t0];
    for (let it = 0; it < 6; it++) {
      const A2 = Array.from({ length: 4 }, () => [0, 0, 0, 0]), y = [0, 0, 0, 0];
      const f = (Q, p) => place({ vx: Q[0], vy: Q[1], far: Q[2], t0: Q[3] }, p.t), h2 = [1e-3, 1e-3, 1e-5, 1e-2];
      for (const p of use) {
        const v = f(P, p), J = P.map((_, i) => { const Q = P.slice(); Q[i] += h2[i]; const u = f(Q, p); return [(u[0] - v[0]) / h2[i], (u[1] - v[1]) / h2[i]]; });
        const e = [p.x - v[0], p.y - v[1]], k = 1 / (1 + (Math.hypot(...e) / 3) ** 2);
        for (let a = 0; a < 4; a++) { y[a] += k * (J[a][0] * e[0] + J[a][1] * e[1]); for (let b = 0; b < 4; b++) A2[a][b] += k * (J[a][0] * J[b][0] + J[a][1] * J[b][1]); }
      }
      A2[2][2] += view === "behind" ? 1 / 0.01 ** 2 : 1 / 0.002 ** 2; if (view !== "behind") y[2] -= P[2] / 0.002 ** 2;
      A2[3][3] += 0.1;
      const s = solve(A2, y);
      if (!s) break;
      P = P.map((v, i) => v + s[i]);
      P[2] = clamp(P[2], -0.004, 0.05); P[3] = clamp(P[3], t1 - 1, t2 + 1);
    }
    return { vx: P[0], vy: P[1], far: P[2], t0: P[3] };
  };
  let m = best, pts = [], open = 0.5;
  const read = (blur, reach) => F.map((f, k) => {
    const [x, y, r] = place(m, f.t), g = 1 / (1 + m.far * Math.max(0, f.t - m.t0)) ** 2;
    if (f.t < m.t0 + 0.3 || x < 2 * r || y < 2 * r || x > w - 2 * r || y > h - 2 * r) return null;
    const p = settle(D[k], w, h, spot(r, m.vx * blur * g, m.vy * blur * g), x, y, reach);
    return { t: f.t, k, x: p.x, y: p.y, r, q: p.q };
  }).filter(Boolean);
  for (let turn = 0; turn < 3; turn++) {
    if (turn === 1) {                                   // how long each frame was exposed: the smear that fits best
      let top = -1;
      for (const e of [0, 0.25, 0.5, 0.75, 1, 1.4]) { const q = read(e, 1).reduce((s, p) => s + p.q, 0); if (q > top + 1e-3) { top = q; open = e; } }
    }
    pts = read(open, turn ? 3 : Math.ceil(rest.r * 0.5));
    m = line(m, pts);
  }
  pts = pts.filter((p) => { const [x, y] = place(m, p.t); return p.q > 0.6 && Math.hypot(p.x - x, p.y - y) < Math.max(2.5, 0.25 * rest.r); });
  if (pts.length < 3) return null;
  for (const p of pts) { const e = edges(D[p.k], w, h, p, m.vx, m.vy, Math.hypot(m.vx, m.vy) * open / (1 + m.far * Math.max(0, p.t - m.t0)) ** 2); p.r = null; if (e) Object.assign(p, e); }
  return { points: pts.map(({ t, x, y, r, q }) => ({ t, x, y, r, q })), t0: m.t0, open };
}

/** The ball's middle and radius from its edges: half as bright as just inside, on each side by itself (a ball in the sun is dark
 *  underneath). The radius is measured across its path, where it isn't smeared. { x, y, r } or null. */
function edges(d, w, h, p, vx, vy, smear) {
  const n = Math.hypot(vx, vy) || 1, ux = vx / n, uy = vy / n;
  const edge = (ax, ay, far) => {                         // how far out along (ax, ay), averaged over three lines side by side
    const v = [], bx = -ay, by = ax;
    for (let q = 0; q < far * 1.7 + 3; q += 0.25) { let e = 0; for (let k = -1; k <= 1; k++) e += at(d, w, h, p.x + ax * q + k * bx * 0.25 * p.r, p.y + ay * q + k * by * 0.25 * p.r) / 3; v.push(e); }
    const a = Math.floor(p.r * 0.3 * 4), inside = median(v.slice(a, Math.max(a + 2, Math.floor((far - p.r * 0.35) * 4))));
    if (inside < 10) return null;
    for (let i = Math.max(2, Math.floor((far - p.r * 0.5) * 4)); i < v.length; i++) if (v[i] < inside / 2) return 0.25 * (i - (inside / 2 - v[i]) / Math.max(1e-6, v[i - 1] - v[i]));
    return null;
  };
  const a = edge(-uy, ux, p.r), b = edge(uy, -ux, p.r), c = edge(ux, uy, p.r + smear / 2), e = edge(-ux, -uy, p.r + smear / 2);
  if (a === null || b === null) return null;
  const r = (a + b) / 2 * 1.02, over = (a - b) / 2,      // the lines beside the middle one are 3 % shorter
     on = c === null || e === null ? 0 : (c - e) / 2;
  if (r < 0.6 * p.r || r > 1.4 * p.r || Math.abs(over) > 0.35 * p.r + 0.5) return null;
  const k = Math.abs(on) > 0.35 * p.r + 0.5 ? 0 : on;
  return { x: p.x - uy * over + ux * k, y: p.y + ux * over + uy * k, r };
}

// ---------------------------------------------------------------- the clubhead
/**
 * The head's outline as a picture. pts: Float32Array xyz (m, from the middle of the face, the club's own axes);
 * M: 3 x 3 (rows) turning those into the camera's axes (right, down, away); k: px per metre; blur: px it moves while exposed.
 */
function outline(pts, M, k, blur, pad = 3) {
  const n = pts.length / 3, X = new Float32Array(n), Y = new Float32Array(n);
  let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
  for (let i = 0; i < n; i++) {
    const a = pts[3 * i], b = pts[3 * i + 1], c = pts[3 * i + 2];
    X[i] = k * (M[0][0] * a + M[0][1] * b + M[0][2] * c); Y[i] = k * (M[1][0] * a + M[1][1] * b + M[1][2] * c);
    if (X[i] < x0) x0 = X[i]; if (X[i] > x1) x1 = X[i]; if (Y[i] < y0) y0 = Y[i]; if (Y[i] > y1) y1 = Y[i];
  }
  const bx = blur ? Math.abs(blur[0]) / 2 : 0, by = blur ? Math.abs(blur[1]) / 2 : 0;
  x0 = Math.floor(x0 - bx) - pad; y0 = Math.floor(y0 - by) - pad;
  const w = Math.ceil(x1 + bx) + pad + 1 - x0, h = Math.ceil(y1 + by) + pad + 1 - y0, S = 2, W = w * S, H = h * S;
  let m = new Uint8Array(W * H);
  for (let i = 0; i < n; i++) m[Math.round((Y[i] - y0) * S) * W + Math.round((X[i] - x0) * S)] = 1;
  // the points are close together but not touching: grow by one, then shrink by one
  for (const grow of [1, 1, 0, 0]) {
    const o = new Uint8Array(W * H);
    for (let y = 1; y < H - 1; y++) for (let x = 1, q = y * W + 1; x < W - 1; x++, q++) { const s = m[q] + m[q - 1] + m[q + 1] + m[q - W] + m[q + W]; o[q] = grow ? (s > 0 ? 1 : 0) : (s === 5 ? 1 : 0); }
    m = o;
  }
  const out = new Float32Array(w * h), steps = blur ? Math.max(1, Math.ceil(Math.hypot(...blur))) : 1;
  for (let e = 0; e < steps; e++) {
    const f = steps > 1 ? e / (steps - 1) - 0.5 : 0, dx = Math.round(f * (blur ? blur[0] : 0) * S), dy = Math.round(f * (blur ? blur[1] : 0) * S);
    for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) if (m[y * W + x]) { const X2 = x + dx, Y2 = y + dy; if (X2 >= 0 && Y2 >= 0 && X2 < W && Y2 < H) out[(Y2 >> 1) * w + (X2 >> 1)] += 0.25 / steps; }
  }
  return { w, h, x0, y0, p: out };                       // the middle of the face is at (-x0, -y0) in it
}

const small = (p, w, h, s) => {
  const W = Math.floor(w / s), H = Math.floor(h / s), o = new Float32Array(W * H);
  for (let y = 0; y < H * s; y++) for (let x = 0; x < W * s; x++) o[((y / s) | 0) * W + ((x / s) | 0)] += p[y * w + x] / (s * s);
  return { p: o, w: W, h: H };
};
/** Best place of the outline o in picture d (both mean-free): { x, y (of o's corner), q }. */
function match(d, w, h, o, xa, xb, ya, yb, step = 1) {
  let m = 0, s2 = 0;
  const N = o.w * o.h, p = new Float32Array(N);
  for (const v of o.p) m += v / N;
  for (let i = 0; i < N; i++) { p[i] = o.p[i] - m; s2 += p[i] * p[i]; }
  s2 = Math.sqrt(s2);
  const one = (x, y) => {
    if (x < 0 || y < 0 || x + o.w > w || y + o.h > h) return -1;
    let s = 0, ss = 0, c = 0, i = 0;
    for (let j = 0; j < o.h; j++) for (let q = (y + j) * w + x, e = q + o.w; q < e; q++) { const v = d[q]; s += v; ss += v * v; c += v * p[i++]; }
    return c / (s2 * Math.sqrt(Math.max(1e-6, ss - s * s / N)));
  };
  let b = { q: -2 };
  for (let y = ya; y <= yb; y += step) for (let x = xa; x <= xb; x += step) { const q = one(x, y); if (q > b.q) b = { x, y, q }; }
  if (b.q <= 0) return null;
  return { x: b.x + top3(one(b.x - 1, b.y), b.q, one(b.x + 1, b.y)), y: b.y + top3(one(b.x, b.y - 1), b.q, one(b.x, b.y + 1)), q: b.q };
}

/**
 * The middle of the clubface in the frames before the hit.
 * club: { pts, turn(ms before the hit, negative) -> 3 x 3 rows: the club's axes in the world (target, toward the golfer, up),
 *         speed (m/s) }; cam: { view, f (px), tip (rad, how far the camera looks down on the ball), right (+1: the target is on the right) }
 * -> [{ t, x, y, q }]
 */
function trackHead(frames, rest, t0, club, cam, from = 38) {
  const { w, h } = frames[0], F = frames.filter((f) => f.t < t0 - 0.4 && f.t > t0 - from), back = frames.filter((f) => f.t < t0 - 1 && f.t > t0 - 260);
  if (F.length < 2 || back.length < 6) return [];
  const B = background(back), noise = noiseOf(back[0].px, back[back.length - 1].px), far = cam.f * 0.02135 / rest.r, cap = Math.max(24, 7 * noise), floor = 2.5 * noise;
  const c = Math.cos(cam.tip), s = Math.sin(cam.tip), side = cam.right || 1;
  // the camera's right, down and away, in the world's axes
  const eye = cam.view === "behind" ? [[0, -1, 0], [-s, 0, -c], [c, 0, -s]] : [[side, 0, 0], [0, -s * side, -c], [0, c * side, -s]];
  const out = [];
  for (const f of F.reverse()) {
    const dt = f.t - t0, T = club.turn(dt), M = eye.map((e) => [0, 1, 2].map((j) => e[0] * T[0][j] + e[1] * T[1][j] + e[2] * T[2][j]));
    const gone = club.speed * dt / 1000, z = cam.view === "behind" ? far + gone : far, k = cam.f / z, d = new Float32Array(w * h);
    if (z < 0.7) continue;                    // passing the phone: far too big in the picture to match
    for (let q = 0; q < d.length; q++) d[q] = clamp((Math.abs(f.px[q] - B[q]) - floor) / cap, 0, 1);
    // where to look: near the ball, further out the earlier it is
    const px = cam.view === "behind" ? { x: rest.x, y: rest.y + cam.f * Math.tan(cam.tip) * (far / z - 1), a: 0.12 * k, b: 0.12 * k + 0.004 * Math.abs(dt) * k }
      : { x: rest.x + side * gone * k, y: rest.y, a: (0.05 + 0.18 * Math.abs(gone)) * k, b: (0.07 + 0.3 * Math.abs(gone)) * k };
    let best = null;
    for (const open of cam.view === "behind" ? [0] : [0, 0.3, 0.6, 1]) {
      const o = outline(club.pts, M, k, open ? [side * club.speed * open / 1000 * k, 0] : null), S = 3;
      const so = small(o.p, o.w, o.h, S), sd = small(d, w, h, S), X = px.x + o.x0, Y = px.y + o.y0;
      const g = match(sd.p, sd.w, sd.h, so, Math.round((X - px.a) / S), Math.round((X + px.a) / S), Math.round((Y - px.b) / S), Math.round((Y + px.b) / S));
      if (!g) continue;
      const gx = Math.round(g.x * S), gy = Math.round(g.y * S), r = match(d, w, h, o, gx - 4, gx + 4, gy - 4, gy + 4);
      if (r && (!best || r.q > best.q)) best = { t: f.t, x: r.x - o.x0, y: r.y - o.y0, q: r.q, open };
    }
    if (best && best.q > 0.5) out.push(best);
  }
  return out.reverse();
}

// ---------------------------------------------------------------- a whole clip
const spread = (list, n) => (list.length <= n ? list : Array.from({ length: n }, (_, i) => list[Math.floor((i + 0.5) * list.length / n)]));

/** When the picture changes fastest: about the hit, and up to two other moments (a practice swing is fast too), ms. */
async function fastest(src) {
  const scale = Math.max(1, Math.round(src.w / 200)), step = Math.max(3, Math.ceil(src.times.length / 300)), idx = src.times.map((_, i) => i).filter((i) => i % step === 0), F = await src.get(idx, null, scale);
  if (F.length < 5) throw new Error("Too few pictures could be read from the clip.");
  const m = F.slice(1).map((f, k) => { let s = 0; for (let q = 0; q < f.px.length; q++) { const e = Math.abs(f.px[q] - F[k].px[q]); if (e > 12) s += e; } return { t: (f.t + F[k].t) / 2, v: s / Math.sqrt(Math.max(1, f.t - F[k].t)) }; });
  const near = m.map((a) => m.filter((b) => Math.abs(b.t - a.t) < 40).reduce((s, b, _, all) => s + b.v / all.length, 0)), out = [];
  for (const k of near.map((_, i) => i).sort((a, b) => near[b] - near[a])) if (out.length < 3 && near[k] > 0.3 * Math.max(...near) && out.every((t) => Math.abs(t - m[k].t) > 700)) out.push(m[k].t);
  return out;
}

/**
 * Follows the hit through a clip.
 * src: { times (ms, real time, of each frame), w, h, get(indices, box | null, scale) -> pictures }; box: { x, y, w, h }
 * o: { view, impact (ms, about; found from the motion without it), near ({ x, y }: where the player says the ball lies), say(text) }
 * -> { rest: { x, y, r, sure }, t0, ball: [[t, x, y]], head(club, f, tip) -> [[t, x, y]] }, places in the whole picture's px. Throws when
 *    something can't be found; e.rest then says where the ball was, if that was.
 */
async function follow(src, o) {
  let first = null;
  for (const about of Number.isFinite(o.impact) ? [o.impact] : ((o.say || (() => {}))("Looking for the hit"), await fastest(src))) {
    try { return await followAt(src, o, about); } catch (e) { if (e.stopped) throw e; if (!first || (e.rest && !first.rest)) first = e; }
  }
  throw first;
}

async function followAt(src, o, about) {
  const say = o.say || (() => {}), range = (a, b) => src.times.map((t, i) => [t, i]).filter(([t]) => t >= a && t <= b).map(([, i]) => i);
  say("Looking for the ball");
  const early = spread(range(about - 500, about - 60), 15), late = spread(range(about + 90, about + 500), 15);
  if (early.length < 5 || late.length < 5) throw new Error("The clip has to run from half a second before the hit to a quarter of a second after it.");
  const spots = findRest(await src.get(early, null, 1), await src.get(late, null, 1), o.near).slice(0, 4);
  if (!spots.length) throw new Error(o.near ? "No ball found there: it has to lie still before the hit and be gone after it." : "No ball found: it has to lie still before the hit and be gone after it. Tap it in the picture to help.");
  let fail = null;
  for (const c of spots) {
    say("Following the ball");
    const wide = o.view === "behind" ? [380, 380] : [1100, 1100], x = Math.max(0, Math.round(c.x - wide[0])), y = Math.max(0, Math.round(c.y - 620));
    const box = { x, y, w: Math.min(src.w, Math.round(c.x + wide[1])) - x, h: Math.min(src.h, Math.round(c.y + 180)) - y };
    const frames = await src.get(range(about - 300, about + 200), box, 1), rest = { ...c, x: c.x - x, y: c.y - y };
    const gone = whenGone(frames, rest), fl = gone && flight(frames, rest, gone, o.view);
    if (!fl) { fail = fail || Object.assign(new Error("The ball was found, but not where it went. Is it filmed at 240 frames a second, in good light?"), { rest: c }); continue; }
    return { rest: c, t0: fl.t0, ball: fl.points.map((p) => [p.t, p.x + x, p.y + y]),
      head: (club, f, tip) => trackHead(frames, rest, fl.t0, club, { view: o.view, f, tip, right: fl.points[fl.points.length - 1].x >= rest.x || o.view === "behind" ? 1 : -1 }).map((p) => [p.t, p.x + x, p.y + y]) };
  }
  throw fail;
}

/** The server's club (GET /api/shot/club) and the head's points (its light copy, GPH1, plus the shaft) as trackHead wants them. */
function makeClub(c, mesh) {
  const v = new DataView(mesh), n = v.getUint32(4, true), nt = v.getUint32(8, true), P = [], m = c.middle, STEP = 0.0011;
  const vert = (i) => [0, 1, 2].map((k) => v.getFloat32(12 + 12 * i + 4 * k, true) - m[k]);
  for (let i = 0; i < nt; i++) {                         // points a millimetre apart all over it
    const [a, b, d] = [0, 1, 2].map((k) => vert(v.getUint32(12 + 12 * n + 12 * i + 4 * k, true)));
    const e = b.map((x, k) => x - a[k]), g = d.map((x, k) => x - a[k]), N = Math.max(1, Math.ceil(Math.max(Math.hypot(...e), Math.hypot(...g)) / STEP));
    for (let p = 0; p <= N; p++) for (let q = 0; q <= N - p; q++) P.push(a[0] + (e[0] * p + g[0] * q) / N, a[1] + (e[1] * p + g[1] * q) / N, a[2] + (e[2] * p + g[2] * q) / N);
  }
  for (let s = 0.055; s < 0.2; s += 0.0012) for (let a = 0; a < 6.28; a += 0.25) P.push(0.0047 * Math.cos(a) - m[0], s - m[1], 0.0047 * Math.sin(a) - m[2]);
  const T = c.t;
  return { pts: Float32Array.from(P), speed: c.speed, turn: (dt) => {
    let i = 0; while (i < T.length - 1 && T[i + 1] <= dt) i++;
    const q = c.turns[i]; return [q.slice(0, 3), q.slice(3, 6), q.slice(6, 9)];
  } };
}

export { background, fastest, follow, makeClub, findRest, flight, outline, trackHead, whenGone };
