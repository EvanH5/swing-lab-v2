// 3D replay (three.js, bundled in vendor/three, loaded only when a replay opens): the club with the real
// printed head from the CAD folder (o.head, web/headmodel.py; a box if there's none), standing in a real place
// (range.js: photographs and their light, turf). The clubhead's path is a thin solid line coloured by speed; a
// faint copy of the club stays at address. Optional: another swing as a pale ghost (lined up at impact), and the
// hands' modelled path. Drag / pinch to orbit and zoom. Preset cameras: face-on, down the line and from above,
// framed on what the club really sweeps, and close-ups that follow the clubhead (for impact: the face's direction
// against the target line, with faint heads every few ms before and after contact). Driven by /api/v2orient and
// the swing page's playhead. The club's rotation is the sensor's, and for a calibrated club its place too, brought back
// to the ball at impact; else the hands move on a model (clubgeo.js handsModel). The mat holds the club up: where
// the sensor's errors would put it lower, it slides along the top. A hit with the club clearly still going down takes a divot (divot.js), and the club goes through it.
import { axesAt, divotOf, faceCentre, facePoint, furthest, handsAt, handsModel, headPath, loftedNormal, normalAt, qAt, readouts, toWorld, withAfter } from "./clubgeo.js";
import { YD, ballAt as flightAt } from "../flight/ballflight.js";
import { depthAt } from "./divot.js";
import { ballGeometry, ballMaterial, creasedGeometry, dropRenderer, lookNow, makeRange, satinMetal, warmUp, webglOk } from "./range.js";

/** The way the head was going at impact in the replay's own world, deg: the path shown has the club's lean, or what the video found, taken off. */
const rawPath = (o) => (o.path_deg || 0) + (o.lean_off_deg || 0);

const SENSOR_COLOR = "#2f7fd0";          // the sensor's marker; the caption's swatch uses it too
const FACE_COLOR = "#e0a32a";            // the middle of the face and where it points
// slow -> fast
const PATH = ["#f3ecd6", "#e2a93f", "#c9402b"];
// a real club is a few pixels wide with the whole swing in view, so it's drawn larger there (the caption says so)
const EST_COLOR = "#8fd0ff", WAY_COLOR = "#3d8ee6", PATH_M = 0.5, PLANE_M = 1.3;      // the estimated part, the way at impact, and how much the Path view shows each side of the ball
const HEAD_X = 1.65, SHAFT_X = 2;

// light copies of the CAD heads, kept for the page's life (they don't change while it's open)
const MESHES = new Map();
async function loadHead(url) {
  if (!MESHES.has(url)) {
    MESHES.set(url, fetch(url).then((r) => {
      if (!r.ok) throw new Error(`head model: HTTP ${r.status}`);
      return r.arrayBuffer();
    }).then((buf) => {
      const magic = new TextDecoder().decode(new Uint8Array(buf, 0, 4));
      if (magic !== "GPH1") throw new Error("head model: unknown format");
      const dv = new DataView(buf), nv = dv.getUint32(4, true), nt = dv.getUint32(8, true);
      return { pos: new Float32Array(buf, 12, nv * 3), idx: new Uint32Array(buf, 12 + nv * 12, nt * 3) };
    }).catch((e) => { MESHES.delete(url); throw e; }));
  }
  return MESHES.get(url);
}

/**
 * A line that stays `px` pixels wide at any distance: solid, a touch darker at its edges so it reads on grass and
 * on sky. pts: Vector3s; colors: one THREE.Color per point, or a single one. show(n) draws the first n points.
 */
function lineOf(THREE, pts, colors, px, { opacity = 1, dash = 0, onTop = false } = {}) {
  const n = pts.length, P = new Float32Array(n * 6), A = new Float32Array(n * 6), B = new Float32Array(n * 6), C = new Float32Array(n * 6), S = new Float32Array(n * 2), D = new Float32Array(n * 2), I = [];
  const fill = (ps) => {
    let d = 0;
    ps.forEach((p, i) => {
      if (i) d += p.distanceTo(ps[i - 1]);
      for (const k of [0, 1]) {
        const w = (i * 2 + k) * 3;
        p.toArray(P, w); ps[Math.max(0, i - 1)].toArray(A, w); ps[Math.min(n - 1, i + 1)].toArray(B, w);
        S[i * 2 + k] = k ? 1 : -1; D[i * 2 + k] = d;
      }
    });
  };
  fill(pts);
  for (let i = 0; i < n; i++) {
    const c = Array.isArray(colors) ? colors[i] : colors, rgb = c.getRGB({ r: 0, g: 0, b: 0 }, THREE.SRGBColorSpace);
    for (const k of [0, 1]) C.set([rgb.r, rgb.g, rgb.b], (i * 2 + k) * 3);
    if (i) I.push(2 * i - 2, 2 * i - 1, 2 * i, 2 * i, 2 * i - 1, 2 * i + 1);
  }
  const g = new THREE.BufferGeometry();
  for (const [name, a, size] of [["position", P, 3], ["before", A, 3], ["after", B, 3], ["tint", C, 3], ["side", S, 1], ["along", D, 1]]) g.setAttribute(name, new THREE.BufferAttribute(a, size));
  g.setIndex(I);
  const mat = new THREE.ShaderMaterial({
    transparent: true, depthWrite: false, depthTest: !onTop, side: THREE.DoubleSide, toneMapped: false,
    uniforms: { size: { value: new THREE.Vector2(1, 1) }, px: { value: px }, opacity: { value: opacity }, dash: { value: dash } },
    vertexShader: `attribute vec3 before, after, tint; attribute float side, along; uniform vec2 size; uniform float px; varying vec3 vTint; varying float vSide, vAlong;
      vec4 at(vec3 p) { return projectionMatrix * modelViewMatrix * vec4(p, 1.); }
      void main() {
        vec4 c = at(position), a = at(before), b = at(after);
        vec2 d = (b.xy / max(b.w, .001) - a.xy / max(a.w, .001)) * size;
        d = length(d) < .0001 ? vec2(1., 0.) : normalize(d);
        c.xy += vec2(-d.y, d.x) * side * (px * .5 + .75) * 2. / size * c.w;
        c.z -= .0004 * c.w;
        gl_Position = c; vTint = tint; vSide = side; vAlong = along;
      }`,
    fragmentShader: `uniform float px, opacity, dash; varying vec3 vTint; varying float vSide, vAlong;
      void main() {
        if (dash > 0. && fract(vAlong / dash) > .58) discard;
        float w = px * .5 + .75, e = abs(vSide) * w;
        gl_FragColor = vec4(vTint * (1. - .42 * smoothstep(px * .5 - 1.4, px * .5, e)), opacity * (1. - smoothstep(px * .5 - .5, px * .5 + .75, e)));
      }`,
  });
  const mesh = new THREE.Mesh(g, mat);
  mesh.frustumCulled = false;
  mesh.renderOrder = onTop ? 9 : 3;
  mesh.userData.line = mat;
  mesh.show = (k) => g.setDrawRange(0, Math.max(0, k - 1) * 6);
  mesh.move = (ps) => { fill(ps); for (const a of ["position", "before", "after", "along"]) g.attributes[a].needsUpdate = true; };
  return mesh;
}

/** makeReplay3D(o, opts) -> Promise<{el, draw(t), preset(name), setHands(on), setAddress(on), setGhost(o2|null, color), lineUp(event), setSpot({ toe, high } mm|null), setShot(shot|null), hit(), dispose()}>.
 *  opts: events, t, preset, ball (the sensor felt a strike: draw one), shot (flight/shot.js: a digital ball and its
 *  flight, preset "shot"), color (the path in one color, not by speed). */
async function makeReplay3D(o, opts = {}) {
  if (!webglOk()) throw new Error("WebGL isn't available in this browser");
  const THREE = await import("../vendor/three/three.module.js");
  const { OrbitControls } = await import("../vendor/three/OrbitControls.js");
  // world (orient.py): +X target, +Y the golfer's side, +Z up  ->  three.js: x, y up, z toward the viewer
  const W = (p) => new THREE.Vector3(p[0], p[2], -p[1]);
  const L = o.club.length_m;
  const total = (o.club.length_in || 0) * 0.0254 || L + 0.1;
  o = withAfter(o);
  const ev = opts.events || o.events || {}, EST = o.est_from ?? Infinity;      // from there on it's an estimate

  const el = document.createElement("div");
  el.className = "replay3d";
  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
  renderer.domElement.setAttribute("role", "img");
  renderer.domElement.setAttribute("aria-label", "3D replay of the swing. Drag to look from another side.");
  el.append(renderer.domElement);
  const read = document.createElement("div");
  read.className = "replay-read";
  read.setAttribute("aria-live", "off");
  el.append(read);
  const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(32, 16 / 9, 0.02, 300);

  // the ground is at the address head's height (where the shaft axis meets it)
  const ax0 = axesAt(o, o.q[0]), groundY = -ax0.s[2] * L - 0.002, head0 = W(ax0.s.map((v) => -v * L));
  const began = lookNow();
  let place, headGeo = null, headNote = "";
  try {
    place = await makeRange(THREE, renderer, scene, { tees: true, blades: 0.45, shadow: 2, shadowClose: 0.3 });
    await place.setLook(began);
    if (o.head && o.head.mesh) {
      try { headGeo = creasedGeometry(THREE, await loadHead(o.head.mesh)); }
      catch (e) { headNote = e.message; }
    }
  } catch (e) { if (place) place.dispose(); dropRenderer(renderer); throw e; }

  // ---- the club: local +Y along the shaft from the ground point, +Z the face (square), +X = Y × Z
  const mats = {
    steel: satinMetal(THREE, { color: 0xc6cacc, roughness: 0.2 }), head: satinMetal(THREE, { color: 0xc4c7c9, roughness: 0.34, side: THREE.DoubleSide }),
    grip: new THREE.MeshStandardMaterial({ color: 0x17191a, roughness: 0.85 }), ball: ballMaterial(THREE),
  };
  const fc = faceCentre(o), nl = loftedNormal(o), headBox = new THREE.BoxGeometry(0.075, 0.045, 0.018);
  const headMesh = (mat) => {
    const m = new THREE.Mesh(headGeo || headBox, mat), g = new THREE.Group();
    if (!headGeo) m.position.set(fc[0], fc[1] + 0.008, fc[2] - 0.009);
    g.add(m);
    return g;
  };
  function makeClub(m, solid) {
    const g = new THREE.Group(), shaft = new THREE.Mesh(new THREE.CylinderGeometry(0.0068, 0.0046, total - 0.32, 20), m.steel), grip = new THREE.Mesh(new THREE.CylinderGeometry(0.0125, 0.0095, 0.27, 20), m.grip);
    shaft.position.y = 0.05 + (total - 0.32) / 2;
    grip.position.y = total - 0.135;
    const head = headMesh(m.head);
    g.add(shaft, grip, head);
    g.userData = { thick: [shaft, grip], head };
    if (solid) g.traverse((x) => { if (x.isMesh) x.castShadow = x.receiveShadow = true; });
    return g;
  }
  const club = makeClub(mats, true);
  // the middle of the face and, when this swing's sensor sat in the head, the sensor (from the CAD), seen
  // through the head in the close-ups
  const hs = headGeo && o.head.sensor && o.align && o.align.head === o.head.sensor.head && o.head.sensor, marks = [], dots = new THREE.Group();
  if (headGeo && o.head.face_centre) marks.push([fc, FACE_COLOR]);
  if (hs) marks.push([hs.centre, SENSOR_COLOR]);
  for (const [p, color] of marks) {
    const dot = new THREE.Mesh(new THREE.SphereGeometry(0.0016, 16, 12), new THREE.MeshBasicMaterial({ color, depthTest: false, transparent: true, toneMapped: false }));
    dot.position.set(...p);
    dot.renderOrder = 10;
    dots.add(dot);
  }
  club.add(dots);
  scene.add(club);
  const pale = (opacity) => { const m = new THREE.MeshStandardMaterial({ color: 0xe8e8e2, roughness: 0.7, transparent: true, opacity }); return { steel: m, grip: m, head: m }; };
  const addr = makeClub(pale(0.26));            // a faint copy at address
  scene.add(addr);

  const m4 = new THREE.Matrix4();
  // how far the club must be raised for its lowest corner to lie on the mat. k: the size the head is drawn at
  const corners = [];
  { const p = headGeo ? headGeo.attributes.position : headBox.attributes.position, up = new Map();
    for (let i = 0; i < p.count; i++) {
      const c = headGeo ? [p.getX(i), p.getY(i), p.getZ(i)] : [p.getX(i) + fc[0], p.getY(i) + fc[1] + 0.008, p.getZ(i) + fc[2] - 0.009];
      // the lowest corner in each thin slice across the head, toe to heel and front to back: enough for any way it's turned near the mat
      const cell = Math.round(c[0] / 0.004) + "," + Math.round(c[2] / 0.004), was = up.get(cell);
      if (!was || c[1] < was[1]) up.set(cell, c);
    }
    corners.push(...up.values()); }
  // a divot, from where the middle of the face was at the hit, the way it was going there
  const dig = opts.color || ev.impact == null ? null : divotOf(o), way = [1, 0], from = [0, 0];
  const spotOf = (a, hands, Lc) => [0, 1].map((i) => hands[i] - a.s[i] * Lc + a.x[i] * fc[0] + a.s[i] * fc[1] + a.f[i] * fc[2]);
  const past = (a, hands, Lc) => { const p = spotOf(a, hands, Lc); return (p[0] - from[0]) * way[0] + (p[1] - from[1]) * way[1]; };
  if (dig) {
    const rad = (rawPath(o) * Math.PI) / 180, left = o.q[0] && axesAt(o, o.q[0]).s[1] > 0 ? 1 : -1;
    way[0] = Math.cos(rad); way[1] = -left * Math.sin(rad);
    const p = spotOf(axesAt(o, qAt(o, ev.impact)), handsAt(o, ev.impact), L);
    from[0] = p[0]; from[1] = p[1];
  }
  function raise(a, hands, Lc, k, through = false) {
    const z0 = hands[2] - a.s[2] * Lc - groundY;           // the club's own origin above the mat
    if (z0 > 0.25) return 0;
    let low = 0;
    for (const c of corners) low = Math.min(low, a.x[2] * c[0] + a.s[2] * c[1] + a.f[2] * c[2]);
    if (through && dig) {
      const x = past(a, hands, Lc) / k, u = (x - dig.start) / dig.length;
      // in the ground the head's lowest corner runs along the divot's floor, and leaves it as it goes up
      if (u > 0 && u < 1) { const z = z0 + low * k, off = -depthAt(dig, x) * k - z; return off > 0 ? off : off * Math.min(1, u * 8) * (1 - Math.max(0, u - 0.5) * 2); }
    }
    return Math.max(0, -(z0 + low * k));
  }
  function put(grp, oo, q, Lc, hands = [0, 0, 0], k = 1) {
    const a = axesAt(oo, q);
    hands = [hands[0], hands[1], hands[2] + raise(a, hands, Lc, k, oo === o && grp !== addr)];
    m4.makeBasis(W(a.x), W(a.s), W(a.f));
    grp.quaternion.setFromRotationMatrix(m4);
    grp.position.copy(W(a.s.map((v, k) => hands[k] - v * Lc)));
  }
  put(addr, o, o.q[0], L, undefined, HEAD_X);

  // ---- the path of the middle of the face (as the club is drawn), pale -> amber -> red with speed, up to the playhead
  const shades = PATH.map((c) => new THREE.Color(c)), big = fc.map((v) => v * HEAD_X);
  const shade = (u) => (u < 0.5 ? shades[0].clone().lerp(shades[1], u * 2) : shades[1].clone().lerp(shades[2], u * 2 - 1));
  const pathOf = (oo, t0, one) => {
    const p = headPath(oo, t0, big, (a, h) => raise(a, h, oo.club.length_m, HEAD_X, oo === o)), top = Math.max(1, ...p.V.filter((_, i) => oo !== o || p.T[i] <= EST));
    return { T: p.T, pts: p.P.length ? p.P.map(W) : [new THREE.Vector3(), new THREE.Vector3()], colors: one ? new THREE.Color(one) : p.V.map((v) => shade(Math.min(1, v / top) ** 1.5)) };
  };
  const t0 = ev.takeaway != null ? ev.takeaway - 50 : o.t_ms[0];
  const path = pathOf(o, t0, opts.color);
  const measured = path.T.filter((t) => t <= EST).length;
  const trail = lineOf(THREE, path.pts, path.colors.length === 0 ? shades[0] : path.colors, opts.color ? 5.6 : 3.2);
  scene.add(trail);
  const guess = (pts, n, dash) => (n > 1 && n < pts.length ? lineOf(THREE, pts.slice(n - 1), new THREE.Color(EST_COLOR), 3.2, { dash }) : null);
  const est = guess(path.pts, measured, 0.09);
  if (est) scene.add(est);
  // the same at life size for the Path view, with the target line and the way the head was going at impact
  const over = new THREE.Group();
  let thin = null, thinEst = null;
  if (o.head_at && ev.impact != null) {
    const p = headPath(o, ev.top ?? t0, fc, (a, h) => raise(a, h, L, 1, true)), P = p.P.map(W), n = p.T.filter((t) => t <= EST).length;       // the way down
    if (P.length > 2) {
      thin = lineOf(THREE, P, path.colors.length ? path.colors.slice(-P.length) : path.colors, 4);
      thin.userData.T = p.T; thin.userData.n = n;
      thinEst = guess(P, n, 0.05);
      const at = p.T.findIndex((t) => t >= ev.impact - 0.01), k = at < 0 ? P.length - 1 : Math.max(1, at), c = P[k],   // with no estimate the last reading can be just before the hit
        y = groundY + 0.004, flat = (x, z) => new THREE.Vector3(c.x + x, y, c.z + z);
      const a = (rawPath(o) * Math.PI) / 180, z = ((o.lean_off_deg || 0) * Math.PI) / 180, side = o.q[0] && axesAt(o, o.q[0]).s[1] > 0 ? 1 : -1;       // + is in to out: away from the golfer
      over.add(thin, lineOf(THREE, [flat(-PATH_M * Math.cos(z), -PATH_M * Math.sin(z) * side), flat(PATH_M * Math.cos(z), PATH_M * Math.sin(z) * side)], new THREE.Color("#f4f3ea"), 2, { dash: 0.04 }),
        lineOf(THREE, [flat(-PATH_M * Math.cos(a), -PATH_M * Math.sin(a) * side), flat(PATH_M * Math.cos(a), PATH_M * Math.sin(a) * side)], new THREE.Color(WAY_COLOR), 2.4));
      if (thinEst) over.add(thinEst);
      over.userData.at = c;
      scene.add(over);
    }
  }

  // from down the line: the swing plane, up from the ball toward the golfer, over the ground (dashed). Not with two swings to compare
  const tilt = new THREE.Group();
  if (o.plane_deg != null && !opts.color && ev.impact != null && path.pts.length > 2) {
    const j = path.T.findIndex((t) => t >= ev.impact - 0.01), c = path.pts[j < 0 ? path.pts.length - 1 : j], T = (o.plane_deg * Math.PI) / 180, b = (((o.plane_way_deg || 0) + (o.lean_off_deg || 0)) * Math.PI) / 180;
    const side = o.q[0] && axesAt(o, o.q[0]).s[1] > 0 ? 1 : -1, level = new THREE.Vector3(Math.sin(b), 0, -side * Math.cos(b));      // toward the golfer, square to the way the plane runs
    const to = (deg, m) => c.clone().addScaledVector(level, Math.cos(deg) * m).add(new THREE.Vector3(0, Math.sin(deg) * m, 0));
    tilt.add(lineOf(THREE, [c, to(T, PLANE_M)], new THREE.Color(WAY_COLOR), 2.6), lineOf(THREE, [c, to(0, 0.6)], new THREE.Color("#f4f3ea"), 2, { dash: 0.05 }),
      lineOf(THREE, Array.from({ length: 25 }, (_, i) => to((T * i) / 24, 0.35)), new THREE.Color("#f4f3ea"), 1.6));
    tilt.userData.tip = to(T, PLANE_M);
    scene.add(tilt);
  }

  // the hands (modelled, not measured): a faint line from the chest to the hands, and optionally their path
  const hm = handsModel(o), hub = W(hm.hub), white = new THREE.Color("#f4f3ea");
  const handsPts = [], handsT = [];
  for (let i = 0; i < o.t_ms.length; i++) if (o.t_ms[i] >= t0) { handsPts.push(W(hm.H[i])); handsT.push(o.t_ms[i]); }
  if (handsPts.length < 2) handsPts.push(new THREE.Vector3(), new THREE.Vector3());
  const arc = lineOf(THREE, handsPts, white, 2, { dash: 0.05, opacity: 0.85 });
  const arm = lineOf(THREE, [hub, new THREE.Vector3()], white, 1.5, { opacity: 0.4 });
  scene.add(arc, arm);

  // ---- close to impact: the clubhead every 4 ms from 12 ms before to 8 ms after, faint, and the face's direction
  // drawn long, to read against the target line
  const strobes = [], still = new THREE.MeshStandardMaterial({ color: 0xe8e8e2, roughness: 0.7, transparent: true, opacity: 0.2 });
  if (ev.impact != null) for (let dt = -12; dt <= 8; dt += 4) {
    const t = ev.impact + dt;
    if (t < o.t_ms[0] || t > Math.min(EST, o.t_ms[o.t_ms.length - 1])) continue;
    const g = headMesh(still);
    g.userData.t = t;
    put(g, o, qAt(o, t), L, handsAt(o, t));
    strobes.push(g); scene.add(g);
  }
  const LINE_M = 0.2, aim = new THREE.Group();            // aim moves with the middle of the face
  const faceLine = lineOf(THREE, [new THREE.Vector3(), new THREE.Vector3(1, 0, 0)], new THREE.Color(FACE_COLOR), 3, { onTop: true });
  const targetLine = lineOf(THREE, [new THREE.Vector3(-LINE_M, 0, 0), new THREE.Vector3(LINE_M, 0, 0)], white, 2, { dash: 0.017, onTop: true });
  aim.add(targetLine, faceLine);
  scene.add(aim);

  // ---- the ball: in front of the face at impact, then off along the simulated shot (without one: gone a moment later)
  let ball = null, ballAt = null, ballDir = null, ballSpeed = 0;
  // on a tee (o.tee_in: inches from the mat to the bottom of the ball) the ball is as high as the player said, whatever height the club's path gives
  const BALL_R = 0.02135, teed = o.tee_in > 0 ? o.tee_in * 0.0254 : 0;
  const aloft = !o.hit && !teed && o.place && o.place[2] > 0.02;      // nothing was hit and the head passed in the air: a ball would hang there
  let peg = null;
  const atTee = (p) => { if (teed) p.y = groundY + teed + BALL_R; return p; };
  const at = (oo, t, p) => {
    const h = handsAt(oo, t), a = axesAt(oo, qAt(oo, t)), w = W(toWorld(oo, a, p).map((v, k) => v + h[k]));
    w.y += raise(a, h, oo.club.length_m, 1, oo === o);
    return w;
  };
  let shot = null, tracer = null, landed = null, began0 = 0, flown = -1;      // flown: seconds since the strike, -1 = still on the mat
  if (ev.impact != null) {
    ball = new THREE.Mesh(ballGeometry(THREE), mats.ball);
    ball.castShadow = ball.receiveShadow = true;
    ballDir = W(normalAt(o, axesAt(o, qAt(o, ev.impact))));
    const step = at(o, ev.impact, fc).sub(at(o, ev.impact - 4, fc));
    ballSpeed = (step.length() / 4) * 1.3;               // m per ms, off a mid iron: about 1.3 times the club's speed
    ballAt = atTee(at(o, ev.impact, fc));
    ballDir.y *= 0.55; ballDir.normalize();              // it leaves lower than the loft
    scene.add(ball);
    if (teed) {                                          // a rubber tee: a wide foot, a narrow neck and a cup the ball rests in
      const prof = [[0, 0], [0.017, 0], [0.017, 0.003], [0.0085, 0.006], [0.0062, teed * 0.55], [0.0095, teed + 0.0015], [0.0078, teed + 0.0015], [0, teed - 0.001]].map(([x, y]) => new THREE.Vector2(x, y));
      peg = new THREE.Mesh(new THREE.LatheGeometry(prof, 28), new THREE.MeshStandardMaterial({ color: 0xd9682b, roughness: 0.7 }));
      peg.castShadow = peg.receiveShadow = true;
      scene.add(peg);
    }
  }
  /** Where on the face the ball is met (mm from the middle, + toe and up). */
  let met = null;
  const swung = ball && { dir: ballDir.clone(), speed: ballSpeed };
  const meet = () => atTee(at(o, ev.impact, met ? facePoint(o, met.toe / 1000, met.high / 1000) : fc));
  function setSpot(p) {
    if (!ball) return;
    met = p;
    ballAt = meet();
    draw(cur);
  }
  const TRACE = new THREE.Color("#fbf8ec");
  /** The simulated flight (metres from the ball; its axes are three.js's here): a thin line and a ring where it lands. */
  function setShot(x) {
    if (!ball) return;
    if (tracer) { scene.remove(tracer, landed); for (const m of [tracer, landed]) { m.geometry.dispose(); m.material.dispose(); } tracer = landed = null; }
    if (shot) { ballAt = meet(); ballDir.copy(swung.dir); ballSpeed = swung.speed; }      // back to the ball that was really hit
    shot = x && x.flight.carry > 0 ? x : null;
    if (shot) {
      // the ball sits where the face met it
      ballAt = atTee(at(o, ev.impact, facePoint(o, shot.club.toe, shot.club.high)));
      const v = shot.ball.v, P = shot.flight.points.map((p) => new THREE.Vector3(...p).add(ballAt)), end = P[P.length - 1];
      ballDir.set(...v).normalize(); ballSpeed = shot.ball.speed / 1000;
      tracer = lineOf(THREE, P, TRACE, 2.4);
      landed = new THREE.Mesh(new THREE.RingGeometry(0.85, 1.1, 48), new THREE.MeshBasicMaterial({ color: TRACE, transparent: true, depthWrite: false, toneMapped: false, side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: -6, polygonOffsetUnits: -60 }));
      landed.rotation.x = -Math.PI / 2;
      landed.position.set(end.x, groundY + 0.04, end.z);
      landed.renderOrder = 2;
      scene.add(tracer, landed);
      sizeLines();
      if (flown >= 0) flown = shot.flight.time;       // already hit: show the new flight whole
    }
    dress();
    draw(cur);
  }
  /** Hits the digital ball: it flies in real time (whole at once with reduced motion). */
  function hit() {
    if (!shot) return;
    flown = calm.matches ? shot.flight.time : 0;
    began0 = performance.now();
    ask();
  }

  // ---- another swing, lined up at impact: a pale club and a dashed line, or a club and line in a color of its own
  let ghost = null;
  const drop = (...gs) => { for (const g of gs) { scene.remove(g); g.traverse((x) => { if (x.geometry && x.geometry !== headGeo && x.geometry !== headBox) x.geometry.dispose(); if (x.material) x.material.dispose(); }); } };
  /** Lines the other swing up at "takeaway", "top" or "impact" (the default). */
  function lineUp(name) {
    const e2 = (ghost && ghost.o.events) || {}, both = (k) => ev[k] != null && e2[k] != null, k = both(name) ? name : "impact";
    if (ghost) ghost.off = both(k) ? e2[k] - ev[k] : 0;
    draw(cur);
  }
  function setGhost(o2, color) {
    if (ghost) { drop(ghost.club, ghost.trail); ghost = null; }
    if (o2 && o2.available) {
      const e2 = o2.events || {}, p2 = pathOf(o2, e2.takeaway != null ? e2.takeaway - 50 : o2.t_ms[0], color), m = pale(color ? 0.92 : 0.4);
      if (color) m.steel.color.set(color).lerp(white, 0.55);
      ghost = { club: makeClub(m), trail: color ? lineOf(THREE, p2.pts, p2.colors, 2) : lineOf(THREE, p2.pts, white, 2.2, { dash: 0.05, opacity: 0.9 }), T: p2.T, o: o2, off: ev.impact != null && e2.impact != null ? e2.impact - ev.impact : 0 };
      ghost.trail.renderOrder = 4;                    // over this swing's wider line, so both show where they run together
      if (color) sweep.push(...p2.pts);
      scene.add(ghost.club, ghost.trail);
      sizeLines();
    }
    dress();
    draw(cur);
  }

  const controls = new OrbitControls(camera, renderer.domElement);
  Object.assign(controls, { enableDamping: true, minDistance: 0.12, maxDistance: 14 });
  // The whole-swing cameras fit what the club sweeps: the clubhead's path, the hands' path and the club at address.
  // toWorld points, three.js axes.
  const sweep = [...path.pts, ...handsPts, head0, W(ax0.s.map((v) => v * (total - L)))];
  const DIRS = { "face-on": [0, 0.05, 1], "down-the-line": [-1, 0.08, 0.02], top: [0, 1, 0.001] };
  // Impact: close on the clubhead, following it. From above is the one that shows the face against the target line.
  const CLOSE = { above: [0.0, 1, 0.12], "face-on": [0.1, 0.25, 1], "down-the-line": [-1, 0.3, 0.12] };
  let current = "face-on";
  const close = () => current.startsWith("impact"), birdsEye = () => current === "path", flying = () => current === "shot";
  const headPos = new THREE.Vector3();
  /** Nearest camera along direction d that sees every point (exact for a perspective camera). */
  function fit(points, d, margin) {
    const f = d.clone().negate().normalize(), rt = new THREE.Vector3().crossVectors(f, camera.up).normalize(), up = new THREE.Vector3().crossVectors(rt, f);
    const ky = Math.tan((camera.fov * Math.PI) / 360) * margin, kx = ky * camera.aspect;
    const m = { a: -1e9, b: -1e9, c: -1e9, d: -1e9 };
    for (const p of points) {
      const x = p.dot(rt), y = p.dot(up), z = -p.dot(f);         // z: toward the camera
      m.a = Math.max(m.a, x + kx * z); m.b = Math.max(m.b, -x + kx * z);
      m.c = Math.max(m.c, y + ky * z); m.d = Math.max(m.d, -y + ky * z);
    }
    const D = Math.max((m.a + m.b) / (2 * kx), (m.c + m.d) / (2 * ky));
    const cx = (m.a - m.b) / 2, cy = (m.c - m.d) / 2;
    const eye = rt.clone().multiplyScalar(cx).addScaledVector(up, cy).addScaledVector(f, -D);
    eye.addScaledVector(up, -0.035 * D * ky);                    // a little more room under the club than over it
    const mid = hub.clone().sub(eye).dot(f);
    return { eye, target: eye.clone().addScaledVector(f, mid) };
  }
  let address = true, hands = false;
  /** What depends on the camera: the club's drawn size, and what each view shows. */
  function dress() {
    const near = close() || birdsEye(), k = near ? 1 : SHAFT_X;
    for (const g of [club, addr, ghost && ghost.club]) if (g) {
      for (const x of g.userData.thick) x.scale.set(k, 1, k);
      g.userData.head.scale.setScalar(near ? 1 : HEAD_X);
    }
    if (ball) ball.scale.setScalar(near ? 1 : HEAD_X);
    const shotCam = flying();
    trail.visible = arm.visible = !near && !shotCam;
    arc.visible = hands && !near && !shotCam;
    addr.visible = address && !near && !shotCam;
    if (tracer) tracer.visible = landed.visible = shotCam;
    if (est) est.visible = trail.visible;
    over.visible = birdsEye();
    tilt.visible = current === "down-the-line";
    dots.visible = aim.visible = close();
    if (ghost) { ghost.club.visible = !shotCam; ghost.trail.visible = !near && !shotCam; }
    place.setClose(near);
  }
  const calm = matchMedia("(prefers-reduced-motion: reduce)");
  let tween = null, ready = false;
  /** Behind the ball at a standing player's height, with the ball and the whole flight in the picture. */
  function behind() {
    const eye = ballAt.clone().add(new THREE.Vector3(-6.4, 1.75, -0.55));
    let hi = 0, left = 0, right = 0;
    for (const p of shot.flight.points) {
      const x = p[0] + 6.4, z = p[2] + 0.55;
      hi = Math.max(hi, Math.atan2(p[1] - 1.75, x)); left = Math.min(left, Math.atan2(z, x)); right = Math.max(right, Math.atan2(z, x));
    }
    const lo = -0.3, pitch = (hi + 0.07 + lo) / 2, yaw = (left + right) / 2, tall = hi + 0.07 - lo, wide = (right - left + 0.12) / camera.aspect;
    const f = new THREE.Vector3(Math.cos(pitch) * Math.cos(yaw), Math.sin(pitch), Math.cos(pitch) * Math.sin(yaw));
    return { eye, target: eye.clone().addScaledVector(f, 8), fov: Math.min(75, (Math.max(tall, wide) * 180) / Math.PI) };
  }
  /** "face-on" | "down-the-line" | "top" (the whole swing), "path" (from above, round the ball: the way through it against the target line), "shot" (the simulated flight, once there is one), or "impact:above" | "impact:face-on" | "impact:down-the-line". */
  function preset(name, resized) {
    const was = { p: camera.position.clone(), t: controls.target.clone() };
    if ((name === "shot" && !shot) || (name === "path" && !over.userData.at)) name = "face-on";
    current = name;
    const back = flying() ? behind() : null;
    camera.fov = back ? back.fov : 32;
    camera.far = back ? 600 : 300;
    camera.updateProjectionMatrix();
    camera.up.set(0, 1, 0);
    dress();
    aside();
    draw(cur);
    let v = back;
    if (back) { if (!resized) hit(); }         // turning the phone doesn't hit it again
    else if (close()) {
      const d = new THREE.Vector3(...(CLOSE[name.slice(7)] || CLOSE.above)).normalize();
      v = { target: headPos.clone(), eye: headPos.clone().addScaledVector(d, 0.42 / Math.min(1, camera.aspect / 1.3)) };
    } else if (birdsEye()) {
      const c = over.userData.at, up = PATH_M * 1.06 / Math.tan((camera.fov * Math.PI) / 360) / Math.min(camera.aspect, 1.9);
      v = { target: c.clone(), eye: c.clone().add(new THREE.Vector3(0, up, up * 0.001)) };
    } else v = fit(tilt.visible && tilt.userData.tip ? [...sweep, tilt.userData.tip] : sweep, new THREE.Vector3(...(DIRS[name] || DIRS["face-on"])), 0.84);
    if (ready && !calm.matches) tween = { ...was, v, s: performance.now() };
    else { tween = null; camera.position.copy(v.eye); controls.target.copy(v.target); }
    controls.update();
    ask();
  }

  // drawn only when something changed
  let raf = 0, dead = false, warm = false;
  const ask = () => { if (!raf && !dead && warm) raf = requestAnimationFrame(render); };
  function render() {
    raf = 0;
    if (dead) return;
    if (tween) {
      const u = Math.min(1, (performance.now() - tween.s) / 750), k = u * u * (3 - 2 * u);
      camera.position.lerpVectors(tween.p, tween.v.eye, k);
      controls.target.lerpVectors(tween.t, tween.v.target, k);
      if (u >= 1) tween = null; else ask();
    }
    if (flown >= 0 && flying() && shot) {
      if (flown < shot.flight.time) { flown = Math.min(shot.flight.time, (performance.now() - began0) / 1000); place.moved(); ask(); }
      placeBall();
    }
    controls.update();                       // a change (a drag still settling) asks for the next frame
    renderer.render(scene, camera);
  }
  controls.addEventListener("change", ask);
  controls.addEventListener("start", () => { tween = null; });
  const px = new THREE.Vector2();
  function sizeLines() { renderer.getSize(px); scene.traverse((x) => { if (x.userData.line) x.userData.line.uniforms.size.value.copy(px); }); }
  /** In the dark look the words lie over the picture's left side: the whole swing moves over a little. */
  function aside() {
    const dark = lookNow() === "dark" && !close() && el.clientWidth > 1000;
    if (dark) camera.setViewOffset(el.clientWidth, el.clientHeight, -0.07 * el.clientWidth, 0, el.clientWidth, el.clientHeight); else camera.clearViewOffset();
  }
  function size() {
    const w = el.clientWidth || 640, h = el.clientHeight || Math.round(w * 9 / 16);
    renderer.setSize(w, h, false);
    sizeLines();
    const was = camera.aspect;
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    aside();
    if (Math.abs(was - camera.aspect) > 0.01) { ready = false; preset(current, true); ready = true; }
    render();                                // a resized canvas is blank until it's drawn
  }
  const ro = new ResizeObserver(size);
  ro.observe(el);
  const restyle = async (e) => {
    try { if (await place.setLook(e.detail)) { wear(); aside(); ask(); } } catch (x) { console.warn("That look didn't load:", x.message); }
  };
  const wear = () => { mats.head.color.set(place.look.metal.color); mats.head.roughness = place.look.metal.roughness; };
  window.addEventListener("themechange", restyle);
  if (lookNow() !== began) restyle({ detail: lookNow() });      // switched while this was loading
  wear();

  const sgn = (v, pos, neg, none) => (Math.abs(v) < 0.05 ? none : `${Math.abs(v).toFixed(1)}° ${v > 0 ? pos : neg}`);
  const upTo = (T, t) => { let n = 0; while (n < T.length && T[n] <= t) n++; return n; };
  let cur = opts.t != null ? opts.t : o.t_ms[0];
  const tell = (items) => read.replaceChildren(...items.map(([k, v]) => { const d = document.createElement("span"), i = document.createElement("i"), b = document.createElement("b"); i.textContent = k; b.textContent = v; d.append(i, " ", b); return d; }));
  /** In the shot view: the ball, the line behind it and the numbers so far. A far ball is drawn at least 5 pixels wide. */
  function placeBall() {
    const t = Math.max(0, flown), p = flightAt(shot.flight, t), over = t >= shot.flight.time, P = shot.flight.points;
    ball.position.set(...p).add(ballAt);
    const d = camera.position.distanceTo(ball.position), px1 = (0.04267 * (el.clientHeight || 400)) / (2 * Math.tan((camera.fov * Math.PI) / 360) * d);
    ball.scale.setScalar(Math.max(1, 5 / px1));
    ball.position.y = Math.max(groundY + 0.02135 * ball.scale.x, ball.position.y);
    ball.visible = true;
    tracer.show(flown < 0 ? 0 : over ? P.length : Math.min(P.length, Math.floor(t / shot.flight.step) + 1));
    landed.visible = over;
    const side = p[2] / YD, a = Math.round(Math.abs(side));
    tell([[over ? "Carry" : "Distance", `${Math.round(p[0] / YD)} yd`], ["Side", a ? `${a} yd ${side > 0 ? "right" : "left"}` : "0 yd"], [over ? "Highest" : "Height", `${Math.round((over ? shot.flight.height : p[1]) / YD)} yd`]]);
  }
  function draw(t) {
    const last = cur;
    cur = t;
    if (flying() && shot) { if (t < ev.impact - 0.5) flown = -1; else if (last < ev.impact - 0.5) hit(); }      // played through impact: off it goes
    const q = qAt(o, t), hp = handsAt(o, t), near = close(), sure = t <= EST + 0.01;
    put(club, o, q, L, hp, near || birdsEye() ? 1 : HEAD_X);
    if (dig) place.showDivot(t > ev.impact ? Math.max(past(axesAt(o, q), hp, L), dug[upTo(o.t_ms, t) - 1] ?? -1) : -1, t - ev.impact, pace, near || birdsEye() ? 1 : HEAD_X);
    const was = headPos.clone();
    headPos.copy(at(o, t, fc));
    arm.move([hub, W(hp)]);
    for (const x of strobes) x.visible = near && Math.abs(x.userData.t - t) > 1.5;      // not on top of the club itself
    faceLine.visible = sure;                                         // an estimated face shows no direction
    if (near) {
      const f = normalAt(o, axesAt(o, q)), dir = W([f[0], f[1], 0]).normalize().multiplyScalar(LINE_M);
      faceLine.move([new THREE.Vector3(), dir]);
      aim.position.copy(headPos);
      if (tween) { const d = headPos.clone().sub(was); for (const v of [tween.p, tween.t, tween.v.eye, tween.v.target]) v.add(d); }
      else {
        const off = camera.position.clone().sub(controls.target);     // keep the angle the player has orbited to
        controls.target.copy(headPos);
        camera.position.copy(headPos).add(off);
      }
    }
    const n = upTo(path.T, t);
    trail.show(Math.min(n, measured));
    if (est) est.show(n - measured + 1);
    if (thin) { const { T, n: known } = thin.userData, m = upTo(T, t); thin.show(Math.min(m, known)); if (thinEst) thinEst.show(m - known + 1); }
    arc.show(upTo(handsT, t));
    if (peg) {                                                       // under the ball at rest, and it stays there
      const wide = near || birdsEye() || flying() ? 1 : HEAD_X;
      peg.scale.set(wide, 1, wide);
      peg.position.copy(ballAt).addScaledVector(ballDir, BALL_R * wide).setY(groundY);
      peg.visible = opts.ball || !!shot;
    }
    if (ball && flying() && shot) {
      ball.scale.setScalar(1);
      placeBall();
      place.moved();
      return ask();
    }
    if (ball) {
      ball.scale.setScalar(near || birdsEye() ? 1 : HEAD_X);
      const r = 0.02135 * ball.scale.x, since = Math.max(0, t - ev.impact);
      ball.position.copy(ballAt).addScaledVector(ballDir, r + ballSpeed * since);
      ball.position.y = teed ? groundY + teed + r + Math.max(0, ballDir.y * ballSpeed * since) : Math.max(groundY + r, ball.position.y);
      ball.visible = (opts.ball || !!shot) && since < 45 && !(aloft && t < ev.impact);
    }
    if (ghost) {
      const t2 = t + ghost.off;
      put(ghost.club, ghost.o, qAt(ghost.o, t2), ghost.o.club.length_m, handsAt(ghost.o, t2), near ? 1 : HEAD_X);
      ghost.trail.show(upTo(ghost.T, t2));
    }
    place.moved();
    const plane = tilt.visible && tilt.children.length ? [["Swing plane into the ball", o.plane_deg.toFixed(0) + "° from the ground"]] : [];
    if (!sure && !birdsEye()) { tell([...plane, ["Estimated", dig ? "after the hit, with a divot because the club was still going down" : "after the hit"]]); return ask(); }
    if (birdsEye()) {
      tell([[o.path_from === "video" ? "Path at impact, from the video" : "Path at impact", o.path_deg == null ? "–" : sgn(o.path_deg, "in to out", "out to in", "straight")], ["Dashed white", o.path_from === "video" ? "target line (the tape on the mat)" : "target line (where the face pointed at address)"], ["Blue", "the way the head was going at impact"], ...(sure ? [] : [["Dashed blue", "estimated"]])]);
      return ask();
    }
    const r = readouts(o, q);
    tell([...plane, ["Face", sgn(r.face_deg, "closed", "open", "square")], ["Loft", r.loft_deg.toFixed(1) + "°"],
      ["Shaft lean", sgn(r.lean_deg, "fwd", "back", "0.0°")], ["Lie", r.lie_deg.toFixed(1) + "°"]]);
    ask();
  }
  const feet = ev.impact != null ? at(o, ev.impact, fc) : head0;      // the real grass stands where the club meets it
  place.at(feet.x, groundY, feet.z);
  let dug = [], pace = 30;                                // how far the head has come past the ball by each time, and how fast it goes there (m/s)
  if (dig) {
    const X = (t) => (t > ev.impact ? past(axesAt(o, qAt(o, t)), handsAt(o, t), L) : -1);
    dug = furthest(o.t_ms.map(X)); pace = Math.max(5, X(ev.impact + 4) / 0.004);
    place.setDivot(dig, way[0], -way[1]);
  }
  if (opts.spot) setSpot(opts.spot);
  if (opts.shot) setShot(opts.shot);
  preset(opts.preset || "face-on");
  await warmUp(renderer, scene, camera);
  ready = warm = true;
  ask();
  return {
    el, draw, preset, setGhost, lineUp, setSpot, setShot, hit, headNote,
    hasHead: !!headGeo,
    // the markers drawn in the head: [{what, color}], for the caption
    marks: [hs && { what: "sensor", color: SENSOR_COLOR }, headGeo && o.head.face_centre && { what: "middle of the face", color: FACE_COLOR }].filter(Boolean),
    setHands(on) { hands = !!on; dress(); ask(); },
    setAddress(on) { address = !!on; dress(); ask(); },
    dispose() {
      if (dead) return;
      dead = true;
      cancelAnimationFrame(raf);
      window.removeEventListener("themechange", restyle);
      ro.disconnect(); controls.dispose(); place.dispose();
      scene.traverse((x) => { if (x.geometry) x.geometry.dispose(); if (x.material && x.material.dispose) x.material.dispose(); });
      dropRenderer(renderer);
    },
  };
}

export { makeReplay3D, webglOk };
