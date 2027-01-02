// Club geometry for the replays, from /api/v2orient (o): quaternions q (sensor -> world: +Z up, +X the
// face's level direction at address ≈ target, +Y = Z × X, the golfer's side), the club's axes in the
// sensor frame (o.axes.shaft toward the grip, o.axes.face square to the shaft), the club's length /
// loft / lie from Settings > Clubs (o.club) and the CAD head (o.head, headmodel.py).
//
// The club frame (same as headmodel.py and the replay's club group): origin where the shaft axis meets
// the ground, +Y the shaft (toward the grip), +Z the face direction square to the shaft, +X = Y × Z.
// The club hangs from the middle of the hands, o.club.length_m above that origin. Where they go: for a
// calibrated club from the clubhead's measured way (o.head_at, swinglab/swingpath.py), which is brought back to
// the ball at contact; else from a model (handsModel: the lead arm swinging from the chest in the club's
// address plane, the wrists hinging and releasing), which is illustrative and brought back the same way.
//
// readouts() follows v2swing.cpp's impact geometry: face + = closed (right-hander), loft and lie =
// the face normal's and the shaft's angle above level, shaft lean + = grip ahead toward the target.
// Unlike the board, the face is measured from its direction at address (taken as square there).
const DEG = 180 / Math.PI;

const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const unit = (a) => { const n = Math.hypot(a[0], a[1], a[2]) || 1; return [a[0] / n, a[1] / n, a[2] / n]; };
const add = (...vs) => vs.reduce((s, v) => [s[0] + v[0], s[1] + v[1], s[2] + v[2]], [0, 0, 0]);
const mul = (v, k) => [v[0] * k, v[1] * k, v[2] * k];
const level = (v) => [v[0], v[1], 0];

function qrot(q, v) {
  const [w, x, y, z] = q;
  const tx = 2 * (y * v[2] - z * v[1]), ty = 2 * (z * v[0] - x * v[2]), tz = 2 * (x * v[1] - y * v[0]);
  return [v[0] + w * tx + (y * tz - z * ty), v[1] + w * ty + (z * tx - x * tz), v[2] + w * tz + (x * ty - y * tx)];
}
function nlerp(a, b, f) {
  const d = a[0] * b[0] + a[1] * b[1] + a[2] * b[2] + a[3] * b[3];
  const sg = d < 0 ? -1 : 1;
  const q = a.map((v, i) => v + (sg * b[i] - v) * f);
  const n = Math.hypot(...q);
  return q.map((v) => v / n);
}
/** The track's orientation at time t (ms, raw clock). */
function qAt(o, t) {
  const T = o.t_ms;
  if (t <= T[0]) return o.q[0];
  if (t >= T[T.length - 1]) return o.q[T.length - 1];
  let lo = 0, hi = T.length - 1;
  while (hi - lo > 1) { const m = (lo + hi) >> 1; if (T[m] <= t) lo = m; else hi = m; }
  return nlerp(o.q[lo], o.q[hi], (t - T[lo]) / (T[hi] - T[lo]));
}

/** World directions of the club at orientation q: s shaft, f face (square), x = s × f. */
function axesAt(o, q) {
  const s = qrot(q, o.axes.shaft), f = qrot(q, o.axes.face);
  return { s, f, x: cross(s, f) };
}
/** A club-frame point (m) in world coordinates, relative to the hands (the pivot). */
function toWorld(o, ax, p) {
  return add(mul(ax.s, p[1] - o.club.length_m), mul(ax.x, p[0]), mul(ax.f, p[2]));
}
/** Middle of the face, club frame (the CAD head's, else a typical iron's). */
function faceCentre(o) {
  return (o.head && o.head.face_centre) || [-0.035, 0.012, 0.008];
}

/** The face normal with the club's loft, club frame. At address (the club soled, as the sensor found
 *  it) loft tilts the square face's level direction straight up by the loft angle, about the level
 *  heel-toe line; that direction is then fixed in the club. */
function loftedNormal(o) {
  if (o._n) return o._n;
  if (o.axes.normal) {                   // the sensor sits in a printed head: the real normal, from its CAD
    const { shaft: s, face: f, normal: m } = o.axes;
    o._n = [dot(m, cross(s, f)), dot(m, s), dot(m, f)];
    return o._n;
  }
  const loft = (o.club && o.club.loft_deg != null ? o.club.loft_deg : 30) / DEG;
  const a0 = axesAt(o, o.q[0]);
  const t0 = [1, 0, 0];                 // world +X: the face's level direction at address (orient.py)
  const n = [t0[0] * Math.cos(loft), t0[1] * Math.cos(loft), Math.sin(loft)];
  o._n = [dot(n, a0.x), dot(n, a0.s), dot(n, a0.f)];
  return o._n;
}
function normalAt(o, ax) {
  const n = loftedNormal(o);
  return unit(add(mul(ax.x, n[0]), mul(ax.s, n[1]), mul(ax.f, n[2])));
}

/** A point on the face, club frame (m): `toe` toward the toe and `high` up the face from its middle. Up the face is
 *  the way world up falls on it with the club at address. */
function facePoint(o, toe, high) {
  const n = loftedNormal(o), a0 = axesAt(o, o.q[0]), z = [a0.x[2], a0.s[2], a0.f[2]];
  const up = unit(add(z, mul(n, -dot(z, n))));
  let side = cross(up, n);
  if (side[0] > 0) side = mul(side, -1);         // the toe is on the -X side of the shaft (faceCentre)
  return add(faceCentre(o), mul(side, toe), mul(up, high));
}

/** The target direction: the face's level direction at address = world +X (orient.py: from the head's CAD
 *  for a swing with the sensor in a printed head, else from the nominal mount). The face is taken as
 *  square at address and the face angle is measured from there. */
function targetDir(o) {
  if (o._t) return o._t;
  const a0 = axesAt(o, o.q[0]);
  o._t = [1, 0, 0];                     // world +X (orient.py)
  o._sh0 = level(a0.s);
  // shaft lean is measured as on the board: along the direction square to the shaft's address plane
  let ts = unit(cross([0, 0, 1], o._sh0));
  if (dot(ts, o._t) < 0) ts = mul(ts, -1);
  o._ts = ts;
  return o._t;
}

/** Face (+ closed), loft, lie and shaft lean at orientation q, degrees (estimates). */
function readouts(o, q) {
  const ax = axesAt(o, q), up = [0, 0, 1];
  const t = targetDir(o), n = normalAt(o, ax), fh = level(n);
  let face = Math.atan2(dot(up, cross(t, fh)), dot(t, fh)) * DEG;
  if (dot(cross(t, o._sh0), up) < 0) face = -face;
  const st = dot(ax.s, o._ts);
  return {
    face_deg: face,
    loft_deg: Math.asin(Math.max(-1, Math.min(1, n[2]))) * DEG,
    lie_deg: Math.asin(Math.max(-1, Math.min(1, ax.s[2]))) * DEG,
    lean_deg: Math.atan2(st, Math.sqrt(Math.max(0, 1 - st * st))) * DEG,
  };
}

// ---- the hands (a model: the sensor doesn't see them). A two-lever swing, like the classic double
// pendulum: the lead arm (ARM_M from a hub at the chest to the hands) swings in the club's address
// plane (the shaft and the target line), and the club hinges at the wrists. phi = the shaft's angle in
// that plane from address (+ going back, unwrapped past the top); the arm turns by phi minus the wrist
// hinge. Backswing and follow-through: the wrists set gradually (hinge = HINGE_K * phi). Downswing: the
// hinge from the top is held (lag) until phi falls below RELEASE of its top value, then released
// steadily (easing in), so arm and club line up at impact. All in metres, world frame, relative to the hands at
// address; the hub is at -ARM_M * e1 (up the shaft line from the hands).
const ARM_M = 0.6, HINGE_K = 0.4, RELEASE = 0.6;

function handsModel(o) {
  if (o._hands) return o._hands;
  const a0 = axesAt(o, o.q[0]);
  const e1 = unit(mul(a0.s, -1));                       // from the hands down the shaft to the ball
  const back = [-1, 0, 0];                              // away from the target (world +X ≈ target)
  const e2 = unit(add(back, mul(e1, -dot(back, e1))));  // in the plane, square to e1, going back
  const n = o.t_ms.length, phi = new Array(n);
  let prev = 0;
  for (let i = 0; i < n; i++) {
    const d = mul(axesAt(o, o.q[i]).s, -1);
    const u = dot(d, e1), v = dot(d, e2);
    // shaft nearly square to the plane: its angle there is meaningless, keep the last one
    if (i && Math.hypot(u, v) < 0.2) { phi[i] = prev; continue; }
    let a = Math.atan2(v, u);
    if (i) { while (a - prev > Math.PI) a -= 2 * Math.PI; while (a - prev < -Math.PI) a += 2 * Math.PI; }
    phi[i] = prev = a;
  }
  // the top: the furthest back the club goes, searched up to impact (the board's), or within 150 ms of
  // the board's top when there's no impact
  const ev = o.events || {};
  let top = 0;
  for (let i = 0; i < n; i++) {
    const t = o.t_ms[i];
    if (ev.impact != null ? t > ev.impact : ev.top != null && t > ev.top + 150) break;
    if (ev.impact == null && ev.top != null && t < ev.top - 150) continue;
    if (phi[i] > phi[top] || (top === 0 && i > 0 && ev.impact == null && ev.top != null)) top = i;
  }
  let imp = n - 1;
  if (ev.impact != null) { imp = top; while (imp < n - 1 && o.t_ms[imp] < ev.impact) imp++; }
  else { for (let i = top; i < n; i++) if (phi[i] <= 0) { imp = i; break; } }
  const pTop = Math.max(phi[top], 1e-3), hTop = HINGE_K * pTop, pRel = RELEASE * pTop;
  const w = 0.25 * pTop;                                // the release eases in over this much either side of pRel, or the path has a corner
  const down = (p) => (p >= pRel + w ? hTop : p <= pRel - w ? hTop * p / pRel : hTop - (hTop / pRel) * (pRel + w - p) ** 2 / (4 * w));
  const hImp = down(phi[imp]);
  const H = new Array(n), A = new Array(n);
  for (let i = 0; i < n; i++) {
    const p = phi[i];
    const h = i <= top ? HINGE_K * p : i <= imp ? down(p) : hImp + HINGE_K * (p - phi[imp]);
    const al = p - h;
    A[i] = al;
    H[i] = add(mul(e1, ARM_M * (Math.cos(al) - 1)), mul(e2, ARM_M * Math.sin(al)));
  }
  const fc = faceCentre(o), face = (i) => toWorld(o, axesAt(o, o.q[i]), fc), at0 = face(0);
  if (o.head_at) for (let i = 0; i < n; i++) H[i] = add(at0, o.head_at[i], mul(face(i), -1));
  else if (ev.takeaway != null && ev.impact > ev.takeaway) {
    // the model ends its swing beside the ball: what it misses by is taken out bit by bit from the takeaway on
    const miss = add(H[imp], face(imp), mul(at0, -1));
    for (let i = 0; i < n; i++) {
      const u = Math.max(0, Math.min(1, (o.t_ms[i] - ev.takeaway) / (ev.impact - ev.takeaway)));
      H[i] = add(H[i], mul(miss, -u * u * (3 - 2 * u)));
    }
  }
  o._hands = { H, A, phi, e1, e2, hub: mul(e1, -ARM_M), arm_m: ARM_M, measured: !!o.head_at };
  return o._hands;
}
/** The track with the part after a hit joined on (o.after, an estimate: swinglab/after.py), and est_from: where that begins.
 *  The club may put the hit a reading later than the last good one: up to there the club stays as it was measured. */
function withAfter(o) {
  const a = o.after;
  if (!a || !o.head_at) return o;
  const n = o.t_ms.length - 1, end = Math.max(o.t_ms[n], (o.events || {}).impact ?? 0), k = a.t_ms.findIndex((t) => t > end + 0.1);
  if (k < 0 || end > o.t_ms[n] + 2) return o;
  const hold = end > o.t_ms[n] ? [n] : [];
  return { ...o, _hands: null, after: null, est_from: end, t_ms: [...o.t_ms, ...hold.map(() => end), ...a.t_ms.slice(k)],
    q: [...o.q, ...hold.map((i) => o.q[i]), ...a.q.slice(k)], head_at: [...o.head_at, ...hold.map((i) => o.head_at[i]), ...a.head_at.slice(k)] };
}

/** The hands at time t (world, relative to the hands at address). */
function handsAt(o, t) {
  const T = o.t_ms, H = handsModel(o).H;
  if (t <= T[0]) return H[0];
  if (t >= T[T.length - 1]) return H[T.length - 1];
  let lo = 0, hi = T.length - 1;
  while (hi - lo > 1) { const m = (lo + hi) >> 1; if (T[m] <= t) lo = m; else hi = m; }
  const f = (t - T[lo]) / (T[hi] - T[lo]);
  return [0, 1, 2].map((k) => H[lo][k] + (H[hi][k] - H[lo][k]) * f);
}

/** The face centre's path from t0 on (world, relative to the hands at address, the modelled hands'
 *  motion included) and its speed (m/s). fc: another point of the club to follow (club frame);
 *  raise(axes, hands): how far the mat holds the club up. */
function headPath(o, t0, fc = faceCentre(o), raise = null) {
  const H = handsModel(o).H, T = [], P = [], V = [];
  for (let i = 0; i < o.t_ms.length; i++) {
    if (o.t_ms[i] < t0) continue;
    T.push(o.t_ms[i]);
    const a = axesAt(o, o.q[i]);
    P.push(add(H[i], toWorld(o, a, fc), [0, 0, raise ? raise(a, H[i]) : 0]));
  }
  for (let i = 0; i < P.length; i++) {
    const a = Math.max(0, i - 2), b = Math.min(P.length - 1, i + 2);
    const d = [P[b][0] - P[a][0], P[b][1] - P[a][1], P[b][2] - P[a][2]];
    V.push(b > a ? Math.hypot(...d) / ((T[b] - T[a]) / 1000) : 0);
  }
  return { T, P, V };
}

/** The divot of a swing that was still going down at the ball and could reach the mat, or null (also when the ball's height, tee_in, isn't known): { start, length, width, depth } in metres along the way at impact, from where
 *  the ball was met. Only after a hit (without one the sensor would have felt the ground) and from DOWN deg on: at hits, video had the club coming
 *  down steeper than the sensor says, not flatter (swingpath.py). It is as long as the head stays below the ball's level, twice the way to the
 *  lowest point. The depth is a guess for the look: the sensor can't tell it. */
const DOWN = 2;
/** The furthest that anything has come by each moment: the club swings back over the golfer, a divot stays. */
const furthest = (X) => { let m = -Infinity; return X.map((x) => (m = Math.max(m, x))); };
function divotOf(o) {
  const d = o.descent_deg, low = o.low_point_in;
  if (!o.hit || !(d >= DOWN) || !(low > 0) || !o.head_at || o.tee_in == null) return null;
  if ((low * 0.0254 * Math.tan(d / DEG)) / 2 <= (o.rise_m || 0)) return null;      // from a tee: how far the head still comes down after the ball
  return { start: 0.018, length: Math.min(0.2, Math.max(0.08, 2 * low * 0.0254)), width: 0.062, depth: Math.min(0.009, 0.004 + 0.0015 * (d - DOWN)) };
}

export { DEG, axesAt, cross, divotOf, dot, furthest, faceCentre, facePoint, handsAt, handsModel, headPath, loftedNormal, normalAt, qAt, qrot, readouts, toWorld, unit, withAfter };
