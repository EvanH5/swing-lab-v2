/* Swing Lab: automatic video events (takeaway, top, impact) from a face-on slow-motion clip,
 * and the clip's sync to the sensor.
 *
 * Runs in the browser: the <video> element decodes the clip (iPhone HEVC plays in Safari and in
 * Chrome on a Mac), frames are drawn small onto a canvas and analysed here. No libraries.
 * Each analysed frame is timed by the browser's own timestamp of that frame; the server's frame table
 * (/api/video_frames) says which frames exist and the clip's frame rate. Clips that drop frames
 * stay on real time. Exposed as window.VSync.
 *
 * Method (checked against the 18 hand-picked face-on clips of 2026-11-11/12; see web/README.md):
 *  1. Coarse pass (whole clip, 96 px wide, about every 4th frame): image motion per 25 ms.
 *  2. Rough sync: slide the sensor's rotation-rate curve (square-rooted; 1.9 s and 2.4 s before the
 *     peak, scores averaged) along the video motion curve and keep the best correlation. This only picks *where* in the clip the swing is
 *     (±80 ms on the test clips); every event below is then measured from the video alone.
 *  3. Dense passes (every frame, 270 px wide) around takeaway, top and impact.
 *  4. First picks from image change alone (auto-1, at 160 px), only to say where to look:
 *     impact = the sharpest spike in frame-to-frame change at the bottom of the club region; takeaway = that region's
 *     bottom starts to differ from address for good; top = the slowest stretch above the hands' address height.
 *  5. Then the club itself is followed (auto-2, 2026-12-21):
 *     - Takeaway: the clubhead's patch is tracked from its address place; the moment it has moved 0.5 px for good.
 *     - Impact: the clubhead's smear is lined up along the ground through its address place (time and speed searched).
 *     - Top: the shaft is found as a line; its outer end stops and turns. The shaft's angle turns about 22 ms before the
 *       clubhead does (hands lead), and the angle is what the hand picks and the gyro see, so 22 ms is taken off.
 *     Where the club can't be followed the first pick stays, with a warning.
 */
"use strict";
(function () {
  const VERSION = "auto-2 (2026-12-21)";
  const FOLLOW_FPS = 100;
  const COARSE_W = 96, DENSE_W = 270;
  const SEED_W = 160;                       // the first picks were tuned at this width
  const TAKE_PX = 0.5;                      // takeaway: the clubhead has moved this much (at 270 px wide; about 3.5 mm)
  const TOP_LAG_MS = 22;                    // the clubhead turns this much after the shaft angle does (17 hand-picked clips)

  // ---------------------------------------------------------------- decoding
  function loadVideo(url) {
    const v = document.createElement("video");
    v.muted = true; v.playsInline = true; v.preload = "auto"; v.src = url;
    return new Promise((res, rej) => {
      v.onloadeddata = () => res(v);
      v.onerror = () => rej(new Error("this browser cannot decode the video" + (v.error && v.error.message ? ` (${v.error.message})` : "") + ". Safari plays iPhone HEVC clips."));
    });
  }

  function containerFps(ft) {
    const d = []; for (let i = 1; i < ft.length; i++) d.push(ft[i] - ft[i - 1]);
    d.sort((a, b) => a - b);
    return 1 / d[d.length >> 1];
  }

  /** Seeks and waits for the frame to be shown; returns the browser's own timestamp of that frame
   *  (s), or null if no new frame was shown. */
  function seekFrame(v, t) {
    return new Promise((res) => {
      let done = false;
      const finish = (mt) => { if (!done) { done = true; clearTimeout(guard); res(mt); } };
      const guard = setTimeout(() => finish(null), 1500);
      v.requestVideoFrameCallback((now, md) => finish(md.mediaTime));
      v.currentTime = t;
    });
  }

  /** Plays media time t0..t1 (s) and calls grab(mediaTime) for every presented frame, then seeks
   *  to the frames playback skipped (a hidden or busy page shows fewer): all of them with `all`,
   *  else one in every 4. Frames are timed by the browser's own timestamps (md.mediaTime), never by
   *  index: the browser's timeline can sit a few ms (and around dropped frames, a frame) off the
   *  file's table, and a frame labelled with its neighbour's time would put a spike in the wrong place. */
  async function sweep(v, ft, t0, t1, rate, grab, all, onProgress) {
    const have = new Set(), got = [];
    const key = (mt) => Math.round(mt * 1e5);
    const take = (mt) => {
      if (mt == null || mt < t0 - 1e-4 || mt > t1 + 1e-4 || have.has(key(mt))) return;
      have.add(key(mt)); got.push(mt); grab(mt);
    };
    take(await seekFrame(v, t0));
    if (t1 > t0) {
      v.playbackRate = rate;
      await new Promise((res) => {
        let done = false;
        const finish = () => { if (!done) { done = true; v.pause(); clearTimeout(guard); res(); } };
        const guard = setTimeout(finish, ((t1 - t0) / rate + 5) * 1000);
        const cb = (now, md) => {
          if (done) return;
          take(md.mediaTime);
          onProgress && onProgress(Math.min(1, (md.mediaTime - t0) / (t1 - t0)));
          if (md.mediaTime >= t1 || v.ended) finish(); else v.requestVideoFrameCallback(cb);
        };
        v.requestVideoFrameCallback(cb);
        v.onended = finish;
        v.play().catch(finish);
      });
    }
    // where the browser's timeline sits against the file's table
    const near = (t) => { let lo = 0, hi = ft.length - 1; while (hi - lo > 1) { const m = (lo + hi) >> 1; if (ft[m] <= t) lo = m; else hi = m; } return t - ft[lo] < ft[hi] - t ? lo : hi; };
    const off = got.length ? median(got.map((mt) => mt - ft[near(mt)])) : 0;
    const sorted = () => got.slice().sort((x, y) => x - y);
    const step = all ? 1 : 4;
    let list = sorted();
    const haveNear = (e, tol) => { let lo = 0, hi = list.length - 1; while (lo <= hi) { const m = (lo + hi) >> 1; if (list[m] < e - tol) lo = m + 1; else if (list[m] > e + tol) hi = m - 1; else return true; } return false; };
    for (let i = near(t0); i < ft.length && ft[i] <= t1 + 1e-4; i += step) {
      const dtn = (i + 1 < ft.length ? ft[i + 1] : ft[i] + 0.004) - ft[i];
      const span = all ? 0.35 * dtn : (ft[Math.min(ft.length - 1, i + step)] - ft[i]);
      if (haveNear(ft[i] + off + (all ? 0 : span / 2), all ? span : span / 2 + 1e-4)) continue;
      take(await seekFrame(v, ft[i] + off + 0.3 * dtn));
      list = sorted();
    }
  }

  function grabber(v, W) {
    const H = Math.round(W * v.videoHeight / v.videoWidth);
    const c = document.createElement("canvas"); c.width = W; c.height = H;
    const g = c.getContext("2d", { willReadFrequently: true });
    const frames = new Map();
    const grab = (t) => {
      g.drawImage(v, 0, 0, W, H);
      const d = g.getImageData(0, 0, W, H).data, out = new Uint8Array(W * H);
      for (let p = 0, j = 0; j < out.length; p += 4, j++) out[j] = (77 * d[p] + 150 * d[p + 1] + 29 * d[p + 2]) >> 8;
      frames.set(t, out);
    };
    return { W, H, frames, grab };
  }

  // ---------------------------------------------------------------- image maths
  const median = (xs) => { const a = xs.slice().sort((p, q) => p - q); return a.length ? (a.length % 2 ? a[a.length >> 1] : (a[a.length / 2 - 1] + a[a.length / 2]) / 2) : null; };

  /** % of (masked) pixels that changed between frames a and b, after removing a frame-wide
   *  brightness change (dusk clips flicker) and above the frame's own noise level. */
  function changed(a, b, minThr, mask) {
    const n = a.length; let sa = 0, sb = 0;
    for (let q = 0; q < n; q++) { sa += a[q]; sb += b[q]; }
    const gain = sa > 0 ? sb / sa : 1;
    const smp = []; for (let q = 0; q < n; q += 7) smp.push(Math.abs(b[q] - a[q] * gain));
    smp.sort((x, y) => x - y);
    const thr = Math.max(minThr, smp[smp.length >> 1] * 4);
    let c = 0, tot = 0;
    for (let q = 0; q < n; q++) {
      if (mask && !mask[q]) continue;
      tot++;
      if (Math.abs(b[q] - a[q] * gain) > thr) c++;
    }
    return c / Math.max(1, tot) * 100;
  }
  function absDiff(a, b) {
    const n = a.length; let sa = 0, sb = 0;
    for (let q = 0; q < n; q++) { sa += a[q]; sb += b[q]; }
    const gain = sa > 0 ? sb / sa : 1, d = new Float32Array(n);
    for (let q = 0; q < n; q++) d[q] = Math.abs(b[q] - a[q] * gain);
    return d;
  }
  function medianFrame(Fs) {
    const n = Fs[0].length, out = new Uint8Array(n), buf = new Array(Fs.length);
    for (let q = 0; q < n; q++) { for (let i = 0; i < Fs.length; i++) buf[i] = Fs[i][q]; buf.sort((a, b) => a - b); out[q] = buf[buf.length >> 1]; }
    return out;
  }
  function smooth(T, y, win) {
    return T.map((t, k) => {
      let s = 0, n = 0;
      for (let q = k; q >= 0 && T[q] >= t - win / 2; q--) if (y[q] != null) { s += y[q]; n++; }
      for (let q = k + 1; q < T.length && T[q] <= t + win / 2; q++) if (y[q] != null) { s += y[q]; n++; }
      return n ? s / n : null;
    });
  }
  function interp(T, y, t) {
    let lo = 0, hi = T.length - 1;
    if (t < T[0] || t > T[hi]) return null;
    while (hi - lo > 1) { const m = (lo + hi) >> 1; if (T[m] <= t) lo = m; else hi = m; }
    if (y[lo] == null || y[hi] == null) return y[lo] != null ? y[lo] : y[hi];
    return y[lo] + (y[hi] - y[lo]) * (t - T[lo]) / ((T[hi] - T[lo]) || 1);
  }
  const nearK = (T, ms) => { let lo = 0, hi = T.length - 1; while (hi - lo > 1) { const m = (lo + hi) >> 1; if (T[m] <= ms) lo = m; else hi = m; } return Math.abs(T[lo] - ms) <= Math.abs(T[hi] - ms) ? lo : hi; };
  /** time where y last rises through lvl (going back from the end) */
  function lastRise(T, y, lvl) {
    let k = y.length - 1;
    while (k > 0 && y[k - 1] > lvl) k--;
    return k > 0 ? T[k - 1] + (lvl - y[k - 1]) / ((y[k] - y[k - 1]) || 1) * (T[k] - T[k - 1]) : T[0];
  }
  /** motion: % changed per `lag` ms, at the middle of each frame pair */
  function motion(T, F, lag, minThr, mask) {
    const out = [], tm = [];
    let j = 0;
    for (let k = 1; k < T.length; k++) {
      while (j + 1 < k && T[j + 1] <= T[k] - lag) j++;
      const dt = T[k] - T[j];
      if (dt < lag * 0.5) continue;
      out.push(changed(F[j], F[k], minThr, mask) * lag / dt);
      tm.push((T[k] + T[j]) / 2);
    }
    return { T: tm, y: out };
  }
  /** Rough sync: slide sqrt(sensor rate) along the video motion curve and score each lag by the
   *  Pearson r over two sensor windows, 1.9 s and 2.4 s before the peak (the longer one includes the
   *  still address, so a stretch of the clip that moves while the club was still scores badly; the
   *  shorter one keeps clips that start late). Returns the best lag (video ms − sensor ms). */
  function roughSync(mT, mY, sen, opts = {}) {
    const pres = opts.pres || [1900, 2400], post = opts.post ?? 200, minCover = opts.minCover ?? 0.6;
    const wins = pres.map((pre) => {
      const s = sen.pts.filter((p) => p[0] >= sen.peak - pre && p[0] <= sen.peak + post);
      return { s, sv: s.map((p) => Math.sqrt(Math.max(0, p[1]))) };
    });
    const corr = (w, L) => {
      let n = 0, sx = 0, sy = 0, sxx = 0, syy = 0, sxy = 0, need = 0, peakIn = false;
      for (let i = 0; i < w.s.length; i += 2) {
        need++;
        const y = interp(mT, mY, w.s[i][0] + L);
        if (y == null) continue;
        if (Math.abs(w.s[i][0] - sen.peak) < 10) peakIn = true;
        const x = w.sv[i]; n++; sx += x; sy += y; sxx += x * x; syy += y * y; sxy += x * y;
      }
      if (n < need * minCover || !peakIn) return null;      // the clip must hold the impact
      return (sxy - sx * sy / n) / Math.sqrt(Math.max(1e-9, (sxx - sx * sx / n) * (syy - sy * sy / n)));
    };
    const all = sen.pts.filter((p) => p[0] >= sen.peak - Math.max(...pres) && p[0] <= sen.peak + post);
    const xc = [];
    let L0 = mT[0] - all[all.length - 1][0], L1 = mT[mT.length - 1] - all[0][0];
    // live clips (2026-11-23): the clocks already place the swing roughly; search only near there
    if (opts.prior && isFinite(opts.prior.L)) {
      L0 = Math.max(L0, opts.prior.L - (opts.prior.win || 400));
      L1 = Math.min(L1, opts.prior.L + (opts.prior.win || 400));
    }
    for (let L = L0; L <= L1; L += 5) {
      const rs = wins.map((w) => corr(w, L));
      if (rs.some((r) => r == null)) continue;
      xc.push([L, rs.reduce((a, b) => a + b, 0) / rs.length]);
    }
    if (!xc.length) return null;
    const best = xc.reduce((a, b) => (b[1] > a[1] ? b : a));
    const second = xc.filter((p) => Math.abs(p[0] - best[0]) > 300).reduce((a, b) => (b[1] > a[1] ? b : a), [null, -1]);
    return { L: best[0], r: best[1], L2: second[0], r2: second[1], xc };
  }

  /** Coarse motion curve of a whole clip (for roughSync); also used by analyze(). */
  async function scan(v, ft, slow, onProgress) {
    const cfps = containerFps(ft);
    const co = grabber(v, COARSE_W);
    await sweep(v, ft, ft[0], ft[ft.length - 1], Math.max(0.25, Math.min(4, 4 * 60 / cfps)), co.grab, false, onProgress);
    const ci = [...co.frames.keys()].sort((a, b) => a - b);
    const cT = ci.map((t) => t * 1000 / slow), cF = ci.map((t) => co.frames.get(t));
    if (cT.length < 20) throw new Error("too few frames decoded from the clip");
    const mo = motion(cT, cF, 25, 12, null);
    return { T: mo.T, y: smooth(mo.T, mo.y, 40) };
  }

  // ---------------------------------------------------------------- following the club (auto-2)
  /** Gaussian blur, with the frame's brightness brought to `level` (dusk clips flicker). */
  function blurred(F, W, H, sd, level) {
    const n = F.length, r = Math.ceil(2.5 * sd), k = [], t = new Float32Array(n), o = new Float32Array(n);
    let ks = 0, m = 0;
    for (let i = -r; i <= r; i++) { const g = Math.exp(-i * i / (2 * sd * sd)); k.push(g); ks += g; }
    for (let q = 0; q < n; q++) m += F[q];
    const gain = level ? level * n / Math.max(1, m) / ks : 1 / ks;
    const cl = (v, hi) => (v < 0 ? 0 : v > hi ? hi : v);
    for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) { let a = 0; for (let i = -r; i <= r; i++) a += k[i + r] * F[y * W + cl(x + i, W - 1)]; t[y * W + x] = a * gain; }
    for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) { let a = 0; for (let i = -r; i <= r; i++) a += k[i + r] * t[cl(y + i, H - 1) * W + x]; o[y * W + x] = a / ks; }
    return o;
  }
  const mean = (F) => { let m = 0; for (let q = 0; q < F.length; q++) m += F[q]; return m / F.length; };
  const pct = (xs, p) => { const a = xs.slice().sort((x, y) => x - y); return a.length ? a[Math.min(a.length - 1, Math.floor(a.length * p))] : null; };
  /** sub-sample position of a peak from its neighbours */
  const peakAt = (a, b, c) => { const d = a - 2 * b + c; return d < 0 ? Math.max(-1, Math.min(1, 0.5 * (a - c) / d)) : 0; };

  /** Where the clubhead sits at address: the low end of what has changed ~120 ms into the backswing. */
  function findHead(A, F, W, H) {
    const a = blurred(A, W, H, 1), f = blurred(F, W, H, 1, mean(A)), d = new Float32Array(W * H), smp = [];
    for (let q = 0; q < d.length; q++) { d[q] = Math.abs(f[q] - a[q]); if (q % 5 === 0) smp.push(d[q]); }
    const thr = Math.max(12, 6 * median(smp));
    const px = [];
    for (let y = Math.floor(H * 0.6); y < H; y++) for (let x = 0; x < W; x++) if (d[y * W + x] > thr) px.push([x, y]);
    if (px.length < 20) return null;
    const xm = median(px.map((p) => p[0])), near = px.filter((p) => Math.abs(p[0] - xm) < W * 0.12);
    const yb = pct(near.map((p) => p[1]), 0.99), low = near.filter((p) => p[1] > yb - 14);
    return low.length ? { x: Math.round(median(low.map((p) => p[0]))), y: Math.round(yb) - 5 } : null;
  }

  /** Follows the clubhead's patch from its address place (normalised correlation, sub-pixel): px moved per frame. */
  function trackHead(D, A, head) {
    const { W, H } = D, R = 11, S = 9;
    if (head.x - R < 0 || head.x + R >= W || head.y - R < 0 || head.y + R >= H) return null;
    const a = blurred(A, W, H, 1), N = (2 * R + 1) ** 2, P = new Float32Array(N);
    let i = 0, m = 0;
    for (let y = -R; y <= R; y++) for (let x = -R; x <= R; x++) { P[i] = a[(head.y + y) * W + head.x + x]; m += P[i++]; }
    m /= N; let nP = 0; for (i = 0; i < N; i++) { P[i] -= m; nP += P[i] * P[i]; } nP = Math.sqrt(nP) + 1e-6;
    const w = 2 * S + 1;
    D.soft = D.soft || D.F.map((F) => blurred(F, W, H, 1));      // kept: several places are tried
    return D.soft.map((f) => {
      const c = new Float32Array(w * w).fill(-1);
      let b = 0;
      for (let dy = -S; dy <= S; dy++) for (let dx = -S; dx <= S; dx++) {
        const x0 = head.x - R + dx, y0 = head.y - R + dy;
        if (x0 < 0 || y0 < 0 || x0 + 2 * R >= W || y0 + 2 * R >= H) continue;
        let s1 = 0, s2 = 0, sp = 0, j = 0;
        for (let y = 0; y <= 2 * R; y++) for (let x = 0, q = (y0 + y) * W + x0; x <= 2 * R; x++, q++) { const v = f[q]; s1 += v; s2 += v * v; sp += v * P[j++]; }
        const k = (dy + S) * w + dx + S;
        c[k] = sp / (nP * Math.sqrt(Math.max(1e-6, s2 - s1 * s1 / N)));
        if (c[k] > c[b]) b = k;
      }
      const x = b % w, y = (b / w) | 0;
      return [x - S + (x > 0 && x < w - 1 ? peakAt(c[b - 1], c[b], c[b + 1]) : 0), y - S + (y > 0 && y < w - 1 ? peakAt(c[b - w], c[b], c[b + w]) : 0), c[b]];
    });
  }

  /** Takeaway: the last time the clubhead was within TAKE_PX of its address place before it goes for good. */
  function headTakeaway(D, A, seed, after) {
    const T = D.T, head = findHead(A, D.F[nearK(T, seed + after)], D.W, D.H);
    if (!head) return null;
    const p = trackHead(D, A, head);
    if (!p) return null;
    let ref = T.map((t, k) => k).filter((k) => T[k] < seed - 150);       // the first pick can be 90 ms late
    if (ref.length < 5) ref = T.map((t, k) => k).filter((k) => T[k] < seed - 60);
    if (ref.length < 3) ref = [0, 1, 2].filter((k) => k < T.length);
    const x0 = median(ref.map((k) => p[k][0])), y0 = median(ref.map((k) => p[k][1]));
    const d = p.map((q) => Math.hypot(q[0] - x0, q[1] - y0)), noise = pct(ref.map((k) => d[k]), 0.95);
    if (noise > TAKE_PX * 0.8) return null;                    // the clubhead isn't still, or isn't what was found
    const far = T.findIndex((t, j) => t > seed - 80 && d[j] > 2.5 && (j + 1 >= d.length || d[j + 1] > 2));
    if (far < 1) return null;
    const side = Math.sign(p[far][0] - x0) || -1;
    let k = far;
    while (k > 0 && d[k - 1] >= TAKE_PX) k--;
    if (k < 1) return null;
    // a clubhead sets off gradually and still looks like itself; something that jumps or changes was only covered by it
    let like = 0; for (let j = k; j <= far; j++) like += p[j][2] / (far - k + 1);
    if (T[far] - T[k] < 25 || like < 0.8) return null;
    return { t: T[k - 1] + (TAKE_PX - d[k - 1]) / (d[k] - d[k - 1]) * (T[k] - T[k - 1]), head, side, d };
  }

  /** Impact: the clubhead's smear runs along the ground through its address place. Every frame's changed columns are lined up
   *  along x = head + speed · (t − impact); the time and speed that collect the most of the smear win. */
  function smearImpact(D, head, side, seed) {
    const { T, F, W } = D, up = 10, dn = 5, HW = 60, x0 = Math.max(0, head.x - HW), x1 = Math.min(W, head.x + HW), n = x1 - x0;
    if (head.y - up < 0 || head.y + dn >= D.H) return null;
    const lev = F.map(mean), L = median(lev);
    const S = T.map((t, i) => {
      if (Math.abs(t - seed) > 70) return null;
      let bg = T.map((u, k) => k).filter((k) => T[k] < t - 14 && T[k] > t - 75);          // the ground just before
      if (bg.length < 4) bg = T.map((u, k) => k).filter((k) => Math.abs(T[k] - t) > 14 && Math.abs(T[k] - t) < 75);
      if (!bg.length) return null;
      const c = new Float32Array(n);
      for (let x = 0; x < n; x++) {
        for (let y = head.y - up; y <= head.y + dn; y++) {
          const q = y * W + x0 + x, b = median(bg.map((k) => F[k][q] * L / lev[k]));
          c[x] += Math.min(40, Math.max(0, Math.abs(F[i][q] * L / lev[i] - b) - 6));
        }
        c[x] /= up + dn + 1;
      }
      const sm = Array.from(c, (_, x) => { let a = 0, m = 0; for (let j = Math.max(0, x - 4); j <= Math.min(n - 1, x + 4); j++) { a += c[j]; m++; } return a / m; });
      const md = median(sm);
      return sm.map((v) => Math.min(12, Math.max(0, v - md)));
    });
    let best = { s: 0 };
    for (let t0 = seed - 45; t0 <= seed + 45; t0 += 1) {
      const ks = T.map((t, k) => k).filter((k) => S[k] && Math.abs(T[k] - t0) <= 14);
      if (ks.length < 2) continue;
      for (let v = 2; v <= 7; v += 0.5) {
        let a = 0, m = 0;
        for (const k of ks) {
          const x = head.x - side * v * (T[k] - t0) - x0;                                    // back through address: against the takeaway
          if (x < 0 || x >= n - 1) continue;
          const j = Math.floor(x); a += S[k][j] + (S[k][j + 1] - S[k][j]) * (x - j); m++;
        }
        if (m < 2) continue;
        const s = a / m * Math.min(1, m / 4) * Math.exp(-(((t0 - seed) / 40) ** 2) / 2);    // near the first pick, all else equal
        if (s > best.s) best = { s, t: t0, v };
      }
    }
    return best.s > 0.8 ? best : null;
  }

  /** The shaft at the top, as a line: what is there in that frame and in none of three others 170-290 ms away, thin and
   *  clear on both sides, above the middle of the body. */
  function findShaft(at, W, H, c) {
    const f = at(c), others = [-290, -190, 170].map((q) => at(c + q)), Y = Math.floor(H * 0.55), d = new Float32Array(W * Y), smp = [];
    for (let q = 0; q < d.length; q++) { d[q] = Math.min(...others.map((o) => Math.abs(f[q] - o[q]))); if (q % 5 === 0) smp.push(d[q]); }
    const thr = Math.max(8, 5 * median(smp)), M = new Uint8Array(W * Y), ys = [], xs = [];
    for (let q = 0; q < d.length; q++) if (d[q] > thr) { M[q] = 1; ys.push((q / W) | 0); xs.push(q % W); }
    if (ys.length < 100) return null;
    const by = median(ys), bx = median(xs), top = Math.floor(by);
    const on = (x, y) => (x >= 0 && x < W && y >= 0 && y < top ? M[y * W + x] : 0);
    let best = { s: 0 };
    const cx = W / 2, cy = Y / 2, half = Math.hypot(cx, cy);
    for (let deg = 0; deg < 180; deg++) {
      const ux = Math.cos(deg * Math.PI / 180), uy = -Math.sin(deg * Math.PI / 180), vx = -uy, vy = ux;
      const at1 = (s, o) => on(Math.round(cx + ux * s + vx * o), Math.round(cy + uy * s + vy * o));
      for (let o = -half; o <= half; o++) {
        let run = 0, st = 0;
        for (let s = -half; s <= half; s++) {
          let hit = 0;
          if (at1(s, o) || at1(s, o - 1) || at1(s, o + 1)) { hit = 1; for (let k = 5; k <= 8 && hit; k++) if (at1(s, o - k) || at1(s, o + k)) hit = 0; }
          if (run <= 0) { run = 0; st = s; }
          run += hit ? 1 : -0.7;
          if (run > best.s) best = { s: run, deg, o, a: st, b: s, ux, uy, vx, vy };
        }
      }
    }
    if (best.s < 20) return null;
    const P = (s) => [cx + best.ux * s + best.vx * best.o, cy + best.uy * s + best.vy * best.o];
    const far = (s) => Math.hypot(P(s)[0] - bx, P(s)[1] - by);
    if (far(best.b) < far(best.a)) [best.a, best.b] = [best.b, best.a];
    return Object.assign(best, { P, others });                  // a = the hands' end, b = the clubhead's
  }

  /** Top: the outer end of the shaft stops and turns. Its sideways movement is followed and the turning point fitted (cubic). */
  function shaftTop(D, seed) {
    const { T, W, H } = D, lev = median(D.F.map(mean)), G = D.F.map((F) => blurred(F, W, H, 0.8, lev));
    const at = (ms) => G[nearK(T, ms)], L = findShaft(at, W, H, seed);
    if (!L) return null;
    const px = (F, x, y) => {
      const i = Math.floor(x), j = Math.floor(y); if (i < 0 || j < 0 || i >= W - 1 || j >= H - 1) return 0;
      const a = x - i, b = y - j, q = j * W + i;
      return (F[q] * (1 - a) + F[q + 1] * a) * (1 - b) + (F[q + W] * (1 - a) + F[q + W + 1] * a) * b;
    };
    const med3 = (a, b, c) => Math.max(Math.min(a, b), Math.min(Math.max(a, b), c));
    const bg = new Float32Array(W * H); for (let q = 0; q < bg.length; q++) bg[q] = med3(L.others[0][q], L.others[1][q], L.others[2][q]);
    const n = 107, prof = G.map((F) => {
      const p = new Float32Array(n), df = new Float32Array(W * H); for (let q = 0; q < df.length; q++) df[q] = Math.abs(F[q] - bg[q]);
      for (let i = 0; i < 25; i++) { const [x, y] = L.P(L.a + (0.7 + 0.3 * i / 24) * (L.b - L.a)); for (let j = 0; j < n; j++) { const w = -26.5 + j * 0.5; p[j] += px(df, x + L.vx * w, y + L.vy * w) / 25; } }
      return p;
    });
    const ref = prof[nearK(T, seed)], S = 40;
    const x = prof.map((q) => {
      const c = [];
      for (let l = -S; l <= S; l++) {
        let m = 0, a = 0, b = 0, aa = 0, bb = 0, ab = 0;
        for (let i = Math.max(0, -l); i < n - Math.max(0, l); i++) { const u = ref[i], w = q[i + l]; m++; a += u; b += w; aa += u * u; bb += w * w; ab += u * w; }
        c.push((ab - a * b / m) / Math.sqrt(Math.max(1e-9, (aa - a * a / m) * (bb - b * b / m))));
      }
      let i = 0; c.forEach((v, k) => { if (v > c[i]) i = k; });
      return [(i - S + (i > 0 && i < 2 * S ? peakAt(c[i - 1], c[i], c[i + 1]) : 0)) * 0.5, c[i]];
    });
    let t = seed + TOP_LAG_MS;
    for (let it = 0; it < 15; it++) {
      const ks = T.map((_, k) => k).filter((k) => Math.abs(T[k] - t) < 70 && x[k][1] > 0.6);
      if (ks.length < 10) return null;
      const c = cubic(ks.map((k) => (T[k] - t) / 70), ks.map((k) => x[k][0]));
      const A = 3 * c[3], B = 2 * c[2], C = c[1], disc = B * B - 4 * A * C;
      const r = Math.abs(A) < 1e-9 ? [-C / B] : disc < 0 ? [] : [(-B + Math.sqrt(disc)) / (2 * A), (-B - Math.sqrt(disc)) / (2 * A)];
      if (!r.length) return null;
      const dt = 70 * r.reduce((p, q) => (Math.abs(q) < Math.abs(p) ? q : p));
      t += Math.max(-40, Math.min(40, dt));
      if (Math.abs(t - seed) > 120) return null;
      if (Math.abs(dt) < 0.3) {
        // a real turn: the shaft comes from one side and goes back to it
        const v = x.filter((p, k) => Math.abs(T[k] - t) < 90 && p[1] > 0.6).map((p) => p[0]), lo = Math.min(...v), hi = Math.max(...v);
        return hi - lo > 2.5 && Math.abs(c[2]) > 0.7 ? { t: t - TOP_LAG_MS, turn: t, x, line: L } : null;
      }
    }
    return null;
  }
  /** Least-squares cubic: [c0, c1, c2, c3]. */
  function cubic(X, Y) {
    const M = [0, 1, 2, 3].map((i) => [0, 1, 2, 3].map((j) => X.reduce((s, x) => s + x ** (i + j), 0)).concat(X.reduce((s, x, k) => s + Y[k] * x ** i, 0)));
    for (let i = 0; i < 4; i++) {
      let p = i; for (let k = i + 1; k < 4; k++) if (Math.abs(M[k][i]) > Math.abs(M[p][i])) p = k;
      [M[i], M[p]] = [M[p], M[i]];
      for (let k = 0; k < 4; k++) if (k !== i) { const f = M[k][i] / (M[i][i] || 1e-12); for (let j = i; j < 5; j++) M[k][j] -= f * M[i][j]; }
    }
    return M.map((r, i) => r[4] / (r[i] || 1e-12));
  }

  /** The three events from the dense frames, in ms on the video's clock. The first picks (image change, auto-1) only say
   *  where to look; the club itself is then followed. Where that fails, the first pick stays and a warning says so. */
  function pickEvents(big, ap, fps) {
    const dn = {}; for (const k of ["take", "top", "imp"]) dn[k] = shrink(big[k], SEED_W);
    const { W, H } = dn.take;
    const warn = [];

    // address frame
    let ak = dn.take.T.map((t, k) => k).filter((k) => dn.take.T[k] < ap.take - 120);
    if (ak.length < 5) { warn.push("the clip starts less than ~150 ms before takeaway, so the still address reference is short"); ak = ak.length ? ak : [0, 1, 2].filter((k) => k < dn.take.F.length); }
    const A = medianFrame(ak.map((k) => dn.take.F[k]));

    // club region: lower-half pixels that differ from address at the top and early in the backswing
    const dTop = absDiff(A, dn.top.F[nearK(dn.top.T, ap.top)]), dEarly = absDiff(A, dn.take.F[dn.take.F.length - 1]);
    const rows = [], cols = [];
    for (let y = Math.floor(H * 0.4); y < H; y++) for (let x = 0; x < W; x++) {
      const q = y * W + x;
      if (dTop[q] > 30 && dEarly[q] > 30) { rows.push(y); cols.push(x); }
    }
    if (rows.length < 30) throw new Error("could not find the club against the background (is the clip face-on?)");
    rows.sort((a, b) => a - b); cols.sort((a, b) => a - b);
    const yLo = rows[Math.floor(rows.length * 0.02)], yHi = rows[Math.floor(rows.length * 0.98)], xc0 = cols[cols.length >> 1];
    const band = (frac) => {
      const M = new Uint8Array(W * H), yCut = yHi - (yHi - yLo) * frac;
      for (let y = Math.floor(yCut); y < Math.min(H, yHi + 8); y++) for (let x = Math.max(0, xc0 - W * 0.25 | 0); x < Math.min(W, xc0 + W * 0.25 | 0); x++) M[y * W + x] = 1;
      return M;
    };

    // impact: the clubhead sweeping through the bottom of the club region
    const MI = band(0.3), Di = dn.imp;
    const raw = Di.F.map((Fk, k) => (k === 0 ? null : changed(Di.F[k - 1], Fk, 15, MI) / (Math.max(1000 / fps, Di.T[k] - Di.T[k - 1]) / (1000 / fps))));
    const mid = Di.T.map((t, k) => (k === 0 ? null : (t + Di.T[k - 1]) / 2));
    // the sweep is a sharp spike: subtract a running median (±25 ms) so broad motion (arms, shaft,
    // shadows passing low in the downswing) doesn't count, and look within ±130 ms of the rough sync
    const spike = raw.map((y, k) => {
      if (y == null || Math.abs(mid[k] - ap.imp) > 130) return null;
      const nb = raw.filter((z, j) => z != null && Math.abs(mid[j] - mid[k]) <= 25);
      return Math.max(0, y - median(nb));
    });
    let kb = null; spike.forEach((y, k) => { if (y != null && (kb == null || y > spike[kb])) kb = k; });
    if (kb == null) throw new Error("no frames around impact");
    let sw = 0, st = 0;
    for (let k = kb; k >= 1 && spike[k] != null && spike[k] >= spike[kb] * 0.5; k--) { sw += spike[k]; st += spike[k] * mid[k]; }
    for (let k = kb + 1; k < spike.length && spike[k] != null && spike[k] >= spike[kb] * 0.5; k++) { sw += spike[k]; st += spike[k] * mid[k]; }
    let impact = st / sw;
    const rawBase = median(raw.filter((y, k) => y != null && Math.abs(mid[k] - ap.imp) <= 130));
    if (raw[kb] < 2 * rawBase) warn.push("weak impact signal (the clubhead's sweep barely stands out)");
    if (Math.abs(mid[kb] - ap.imp) > 115) warn.push("impact is at the edge of the search window");

    // takeaway: the clubhead end starts to differ from address for good
    const MT = band(0.2), Dt = dn.take;
    const tk = Dt.F.map((Fk) => changed(A, Fk, 15, MT));
    let bm, sd;
    const bk = Dt.T.map((t, k) => k).filter((k) => Dt.T[k] < ap.take - 120);
    if (bk.length >= 5) { const b = bk.map((k) => tk[k]); bm = median(b); sd = 1.4826 * median(b.map((y) => Math.abs(y - bm))); }
    else { bm = Math.min(...tk.slice(0, 3)); sd = 0.3; }
    const takeLvl = bm + Math.max(5 * sd, 1.5);
    let takeaway = lastRise(Dt.T, tk, takeLvl);
    if (takeaway <= Dt.T[0] + 1) warn.push("takeaway is at the start of the search window");

    // top: slowest moment above the hands' address height
    const MP = new Uint8Array(W * H); for (let y = 0; y < yLo; y++) for (let x = 0; x < W; x++) MP[y * W + x] = 1;
    const tm = motion(dn.top.T, dn.top.F, 25, 20, MP);
    const tmS = smooth(tm.T, tm.y, 50);
    let kt = null;
    tmS.forEach((y, k) => { if (y != null && tm.T[k] > ap.top - 200 && tm.T[k] < ap.top + 120 && (kt == null || y < tmS[kt])) kt = k; });
    if (kt == null) throw new Error("could not find the top of the swing");
    // the club often has two slow moments around the top (arms stop, then the club sets), so take
    // the weighted middle of the whole dip: everything below min + 20 % of the window's range
    const inWin = tmS.map((y, k) => (y != null && tm.T[k] > ap.top - 200 && tm.T[k] < ap.top + 120 ? y : null)).filter((y) => y != null);
    const lvl = tmS[kt] + 0.2 * (Math.max(...inWin) - tmS[kt]);
    let a = kt, b = kt;
    while (a - 1 >= 0 && tmS[a - 1] != null && tmS[a - 1] < lvl) a--;
    while (b + 1 < tmS.length && tmS[b + 1] != null && tmS[b + 1] < lvl) b++;
    let wsum = 0, tsum = 0;
    for (let k = a; k <= b; k++) { const w = lvl - tmS[k]; wsum += w; tsum += w * tm.T[k]; }
    let top = wsum > 0 ? tsum / wsum : tm.T[kt];
    if (Math.abs(tm.T[kt] - (ap.top - 200)) < 15 || Math.abs(tm.T[kt] - (ap.top + 120)) < 15) warn.push("top is at the edge of the search window");

    const how = { takeaway: "change", top: "motion", impact: "change" };
    const bf = big.take.T.map((t, k) => k).filter((k) => big.take.T[k] < Math.min(takeaway - 60, ap.take));
    const A2 = medianFrame((bf.length >= 3 ? bf : [0, 1, 2].filter((k) => k < big.take.F.length)).map((k) => big.take.F[k]));
    // below ~100 fps the clubhead jumps too far between frames to be followed
    const follow = fps >= FOLLOW_FPS;
    let hd = null;
    // how far into the backswing to look for the clubhead; and the first pick itself can be ~90 ms late
    if (follow) search: for (const early of [0, 50, 100]) for (const after of [120, 90, 150, 60]) {
      const at = takeaway - early, still = big.take.F.filter((_, k) => big.take.T[k] < Math.min(at - 60, ap.take));
      hd = headTakeaway(big.take, early && still.length >= 3 ? medianFrame(still) : A2, at, after);
      if (hd && Math.abs(hd.t - at) < 80) break search;
      hd = null;
    }
    if (hd) {
      takeaway = hd.t; how.takeaway = "clubhead";
      const im = smearImpact(big.imp, hd.head, hd.side, impact);
      if (im) { impact = im.t; how.impact = "clubhead"; }
    }
    const sh = follow ? shaftTop(big.top, top) : null;
    if (sh) { top = sh.t; how.top = "shaft"; }
    const lost = Object.keys(how).filter((k) => how[k] === "change" || how[k] === "motion");
    if (!follow) warn.push(`filmed at ${Math.round(fps)} frames a second: the picks are rougher than from slow motion`);
    else if (lost.length) warn.push(`couldn't follow the club for the ${lost.join(" and ")}: less exact there`);
    return { takeaway, top, impact, warn, how, followed: 3 - lost.length, dn, tk, takeLvl, tm, tmS, spike, MI, A, band };
  }
  /** The same frames at a smaller width (area average). */
  function shrink(D, w) {
    if (D.W <= w) return D;
    const h = Math.round(D.H * w / D.W), sx = D.W / w, sy = D.H / h;
    return { T: D.T, W: w, H: h, F: D.F.map((F) => {
      const o = new Uint8Array(w * h);
      for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
        let a = 0, m = 0;
        for (let j = Math.floor(y * sy); j < Math.min(D.H, Math.ceil((y + 1) * sy)); j++) for (let i = Math.floor(x * sx); i < Math.min(D.W, Math.ceil((x + 1) * sx)); i++) { a += F[j * D.W + i]; m++; }
        o[y * w + x] = a / m;
      }
      return o;
    }) };
  }

  // ---------------------------------------------------------------- the analysis
  /**
   * opts: { url, frameTimes (s), fps (capture fps, 240 for iPhone slow-mo),
   *         sensor: { pts: [[ms, dps]...], takeaway, top, peak } }  (sensor clock, ms)
   * Returns events on the video's real-time clock (ms), the sync, and curves for plotting.
   */
  async function analyze(opts, onProgress) {
    const ft = opts.frameTimes, fps = opts.fps || 240, sen = opts.sensor;
    // e.g. 240 fps shown at 60 = 4x slow; live clips (opts.slow = 1) play in real time
    const cfps = containerFps(ft), slow = opts.slow || fps / cfps;
    const real = (i) => ft[i] * 1000 / slow;                     // real ms of frame i
    const media = (ms) => ms * slow / 1000;                      // media s of real ms
    const prog = (stage, f) => onProgress && onProgress(stage, f);
    const v = await loadVideo(opts.url);
    try {
      // 1. coarse pass
      prog("Scanning the clip", 0);
      const mo = await scan(v, ft, slow, (f) => prog("Scanning the clip", f));
      const moS = mo.y;

      // 2. rough sync: video motion vs sqrt(sensor rate)
      let rs = opts.prior ? roughSync(mo.T, moS, sen, { prior: opts.prior }) : roughSync(mo.T, moS, sen);
      let priorMiss = false;
      if (opts.prior && !rs) { rs = roughSync(mo.T, moS, sen); priorMiss = !!rs; }
      if (!rs) throw new Error("the clip is shorter than the swing");
      // 3. dense passes around the three events, where the rough sync puts them. If the club can't be followed there,
      //    the second-best place in the clip gets the same look.
      const places = [[rs.L, rs.r]];
      if (fps >= FOLLOW_FPS && rs.L2 != null && rs.r2 > rs.r - 0.1) places.push([rs.L2, rs.r2]);
      let got = null, failed = null;
      for (const [L, r] of places) {
        const ap = { take: sen.takeaway + L, top: sen.top + L, imp: sen.peak + L };
        const wins = { take: [ap.take - 350, ap.take + 300], top: [ap.top - 300, ap.top + 200], imp: [ap.imp - 200, ap.imp + 150] };
        const dn = {};
        const names = { take: "Takeaway frames", top: "Top frames", imp: "Impact frames" };
        try {
          for (const key of ["take", "top", "imp"]) {
            const gr = grabber(v, DENSE_W);
            const t0 = media(Math.max(real(0), wins[key][0])), t1 = media(Math.min(real(ft.length - 1), wins[key][1]));
            await sweep(v, ft, t0, t1, Math.max(0.25, Math.min(1, 50 / cfps)), gr.grab, true, (f) => prog(names[key], f));
            const ts = [...gr.frames.keys()].sort((a, b) => a - b);
            // the window's frames, half of them missing at most
            if (ts.length < Math.max(4, Math.min(10, (wins[key][1] - wins[key][0]) / 1000 * fps / 2))) throw new Error("the clip doesn't hold the whole swing");
            dn[key] = { T: ts.map((t) => t * 1000 / slow), F: ts.map((t) => gr.frames.get(t)), W: gr.W, H: gr.H };
          }
          prog("Finding the events", 1);
          const ev = pickEvents(dn, ap, fps);
          if (!got || ev.followed > got.ev.followed) got = { ev, dn, L, r };
          if (ev.followed === 3) break;
        } catch (e) { failed = failed || e; }
      }
      if (!got) throw failed;
      const { ev, dn, L, r } = got, { takeaway, top, impact, warn, how, tk, takeLvl, tm, tmS, spike, MI, A, band } = ev;
      const Dt = ev.dn.take, Di = ev.dn.imp;

      if (r < 0.5) warn.push(`the video's motion matches the sensor curve poorly (r ${r.toFixed(2)}): is this the right swing?`);
      if (L !== rs.L) warn.push("the club was followed in another part of the clip than the best match with the sensor: check the sync");
      else if (places.length > 1 && places[1][1] > rs.r - 0.03 && ev.followed < 3) warn.push("another part of the clip matches the sensor almost as well: check the sync");
      if (!(takeaway < top && top < impact)) warn.push("events out of order");
      if (priorMiss) warn.push("the clocks placed the swing elsewhere in the clip than its shape does: check the clip");

      const back = top - takeaway, down = impact - top;
      return {
        version: VERSION, fps, slow, containerFps: cfps,
        takeaway_ms: takeaway, top_ms: top, impact_ms: impact,
        back, down, ratio: down > 0 ? back / down : null,
        sync: { shape_lag_ms: L, r, second_r: rs.r2, impact_lag_ms: impact - sen.peak },
        how, warnings: warn,
        debug: opts.debug ? { dn, MI, A, band } : undefined,
        curves: { motion: { T: mo.T, y: moS }, takeaway: { T: Dt.T, y: tk, lvl: takeLvl }, top: { T: tm.T, y: tmS }, impact: { T: Di.T, y: spike } },
      };
    } finally {
      v.removeAttribute("src"); v.load();
    }
  }

  window.VSync = { analyze, pickEvents, loadVideo, containerFps, scan, roughSync, VERSION };
})();
