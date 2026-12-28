// Where a real golf ball would go: from the club at impact to the ball's launch, and from there through the air.
// Pure arithmetic (no page, no three.js), so test/test_ballflight.py can check it against published numbers.
//
// 1. impact(): the head and the ball as two free rigid bodies that meet at one point. The ball leaves along the face
//    normal at `e` times the speed it was met with, and along the face with the grip that `grip` says (0 = the ball just
//    rolls off the face, more = the cover springs back and it spins faster). A strike away from the middle turns the head,
//    which costs ball speed.
// 2. fly(): gravity, drag and lift (backspin holds the ball up, a tilted spin axis curves it), 5 ms steps.
//
// The free numbers were fitted, not chosen (2026-12-22):
//   e, grip      the PGA Tour averages by club (Trackman: club speed, attack, ball speed, launch, spin, carry), 3 iron to
//                wedge and driver to hybrid apart. Loft at impact isn't in that table, so it is the one that gives the
//                table's launch; the published 6 iron and driver values (20.2 and 12.8 deg) hold it in place.
//   AIR          the same table's carry, height and landing angle, and wind tunnel points (US patent 6186002).
// Checked on numbers they weren't fitted to: the LPGA Tour averages and the USGA / R&A report R22-01 (6 iron, club
// speeds of 53 to 89 mph). README.md has the results. Woods are rougher than irons: driver spin comes out too high.
//
// Axes: x = target, y = up, z = right of the target. Angles in degrees: loft and attack + = up, face and path + = RIGHT
// (the board's face is + = closed; flight/shot.js turns it round). SI units.
const RAD = Math.PI / 180, MPH = 0.44704, YD = 0.9144;
const BALL = { m: 0.04593, r: 0.02135 };
const G = 9.80665, RHO = 1.194, NU = 1.52e-5;            // 20 °C at sea level, no wind
const AIR = { d0: 0.1824, d1: 0.6118, d2: -0.5019, slow: 0.4, l0: 0.3395, l1: 0.145, spinLife: 25 };
const FACE = { iron: { e: 0.7752, eSlope: 0.00092, grip: 0.2678 }, wood: { e: 0.8524, eSlope: 0, grip: -0.0129 } };
// how the head's weight is spread, as radii of gyration (m): about the up-the-face, heel-toe and face-normal axes.
// Typical iron figures (about 2600, 650 and 3000 g cm2 at 268 g); a printed head's own aren't known.
const GYR = { up: 0.0311, toe: 0.0156, out: 0.0335 };

const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const add = (a, b, k = 1) => [a[0] + b[0] * k, a[1] + b[1] * k, a[2] + b[2] * k];
const mul = (a, k) => [a[0] * k, a[1] * k, a[2] * k];
const len = (a) => Math.hypot(a[0], a[1], a[2]);
const aim = (up, right) => [Math.cos(up * RAD) * Math.cos(right * RAD), Math.sin(up * RAD), Math.cos(up * RAD) * Math.sin(right * RAD)];

/** Solves the 3 x 3 system with columns A, B, C. */
function solve3(A, B, C, y) {
  const d = dot(A, cross(B, C));
  return [dot(y, cross(B, C)) / d, dot(A, cross(y, C)) / d, dot(A, cross(B, y)) / d];
}

/**
 * The ball just after the strike.
 * c: { speed (m/s), loft, face, attack, path (deg), mass (kg), kind: "iron" | "wood", toe, high (m from the middle of the face) }
 * -> { v, w (rad/s, vector), speed, launch, start (deg right), rpm, tilt (deg, + = curves right), smash }
 */
function impact(c) {
  const n = aim(c.loft, c.face), V = mul(aim(c.attack, c.path), c.speed);
  const toe = [-Math.sin(c.face * RAD), 0, Math.cos(c.face * RAD)], up = cross(toe, n);      // along the face: to the toe (right-hander), and up
  const un = dot(V, n);
  const zero = { v: [0, 0, 0], w: [0, 0, 0], speed: 0, launch: 0, start: 0, rpm: 0, tilt: 0, smash: 0 };
  if (!(un > 0)) return zero;
  const ut = add(V, n, -un), f = FACE[c.kind] || FACE.iron, e = f.e - f.eSlope * (un - 40);
  const want = add(mul(n, (1 + e) * un), ut, 1 + f.grip);         // how much the strike changes the speed between the two at the contact
  const rc = add(mul(toe, c.toe || 0), up, c.high || 0), rb = mul(n, -BALL.r), Ib = 0.4 * BALL.m * BALL.r ** 2;
  const turn = (t) => add(add(mul(up, dot(t, up) / (c.mass * GYR.up ** 2)), toe, dot(t, toe) / (c.mass * GYR.toe ** 2)), n, dot(t, n) / (c.mass * GYR.out ** 2));
  const gives = (J) => add(add(mul(J, 1 / BALL.m + 1 / c.mass), cross(mul(cross(rb, J), 1 / Ib), rb)), cross(turn(cross(rc, J)), rc));
  const J = solve3(gives([1, 0, 0]), gives([0, 1, 0]), gives([0, 0, 1]), want);
  const v = mul(J, 1 / BALL.m), w = mul(cross(rb, J), 1 / Ib), s = len(v);
  const right = [-v[2], 0, v[0]], k = Math.hypot(right[0], right[2]) || 1;          // level, to the right of the ball's start line
  const back = dot(w, right) / k, side = -w[1];                                     // backspin turns about "right", a ball curving right about "down"
  return { v, w, speed: s, launch: Math.asin(v[1] / s) / RAD, start: Math.atan2(v[2], v[0]) / RAD, rpm: len(w) * 30 / Math.PI,
    tilt: Math.atan2(side, back) / RAD, smash: s / c.speed };
}

/** Drag and lift coefficients at spin ratio S (rim speed / ball speed) and speed v. */
function coefficients(S, v) {
  const Re = (2 * BALL.r * v) / NU / 1e5, s = Math.min(S, 0.6);
  return [AIR.d0 + AIR.d1 * s + AIR.d2 * s * s + AIR.slow * Math.max(0, 1 - Re / 0.8), AIR.l0 * (1 - Math.exp(-s / AIR.l1))];
}

/**
 * The flight from level ground to level ground.
 * b: { v, w } from impact(), or { speed, launch, start, rpm, tilt } from a launch monitor.
 * -> { carry, side, height (m), time (s), land (deg), points: [[x, y, z]] every `every` s, step }
 */
function fly(b, every = 0.05) {
  const start = b.v || mul(aim(b.launch, b.start || 0), b.speed);
  let v = start, p = [0, 0, 0], t = 0, height = 0;
  let w = b.w;
  if (!w) {
    const h = Math.hypot(v[0], v[2]) || 1, right = [-v[2] / h, 0, v[0] / h], a = (b.tilt || 0) * RAD, k = b.rpm * Math.PI / 30;
    w = add(mul(right, k * Math.cos(a)), [0, -1, 0], k * Math.sin(a));
  }
  const dt = 0.005, per = Math.round(every / dt), points = [[0, 0, 0]], k0 = (0.5 * RHO * Math.PI * BALL.r ** 2) / BALL.m;
  const acc = (u, spin) => {
    const s = len(u) || 1e-9, L = cross(spin, u), l = len(L), [cd, cl] = coefficients((BALL.r * l) / (s * s), s);
    return add(add([0, -G, 0], u, -k0 * cd * s), L, l > 1e-9 ? (k0 * cl * s * s) / l : 0);
  };
  const none = { carry: 0, side: 0, height: 0, time: 0, land: 0, points: [[0, 0, 0]], step: every };
  if (!(v[1] > 0)) return none;
  const fade = Math.exp(-dt / AIR.spinLife);
  for (let i = 1; i < 4000; i++) {
    const a1 = acc(v, w), vm = add(v, a1, dt / 2), a2 = acc(vm, w), q = add(p, vm, dt), u = add(v, a2, dt);
    if (q[1] <= 0 && u[1] < 0) {
      const f = p[1] / (p[1] - q[1] || 1), end = add(p, add(q, p, -1), f);
      end[1] = 0; points.push(end);
      return { carry: end[0], side: end[2], height, time: t + f * dt, land: Math.atan2(-u[1], Math.hypot(u[0], u[2])) / RAD, points, step: every };
    }
    p = q; v = u; w = mul(w, fade); t += dt; height = Math.max(height, p[1]);
    if (i % per === 0) points.push(p);
  }
  return none;
}

/** Where the ball is t seconds after the strike (m); at the end it stays where it landed. */
function ballAt(flight, t) {
  const P = flight.points, last = P.length - 1, u = Math.max(0, t) / flight.step, i = Math.floor(u);
  if (last < 1 || t >= flight.time) return P[last];
  if (i >= last - 1) { const t0 = (last - 1) * flight.step; return add(P[last - 1], add(P[last], P[last - 1], -1), Math.min(1, (t - t0) / Math.max(1e-6, flight.time - t0))); }
  return add(P[i], add(P[i + 1], P[i], -1), u - i);
}

export { BALL, MPH, YD, ballAt, coefficients, fly, impact };
