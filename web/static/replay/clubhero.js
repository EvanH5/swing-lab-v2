// The club on the Today page: head B of v2.2 from the CAD, standing on turf, that turns slowly, can be dragged
// round and pulls apart to show the sensor, the Bluetooth board and the battery. Loaded only by that page.
// static/models/club_v2.2B.bin holds the parts (models/README.md); CAD axes: x heel to toe, y target, z up, 0.01 mm.
import { ballGeometry, ballMaterial, creasedGeometry, dropRenderer, get, lookNow, makeRange, satinMetal, warmUp, webglOk } from "./range.js";

const MODEL = "/models/club_v2.2B.bin";
const DEG = Math.PI / 180, SHAFT_M = 0.92;
const LABELS = { head: "Face, 31° loft", hosel: "Hosel, pinned and glued", xiao: "Bluetooth board, USB-C", sensor: "Motion sensor", battery: "Battery", cover: "Back cover" };

function readParts(buf) {
  const dv = new DataView(buf);
  if (new TextDecoder().decode(new Uint8Array(buf, 0, 4)) !== "GPC1") throw new Error("club model: unknown format");
  const n = dv.getUint32(4, true), list = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 8, n))), out = {};
  for (const p of list) {
    const raw = new Int16Array(buf, 8 + n + p.at, p.nv * 3), pos = new Float32Array(p.nv * 3);
    for (let i = 0; i < raw.length; i += 3) { pos[i] = raw[i + 1] * 1e-5; pos[i + 1] = raw[i + 2] * 1e-5; pos[i + 2] = raw[i] * 1e-5; }
    out[p.name] = { pos, idx: new Uint16Array(buf, 8 + n + p.at + p.nv * 6, p.ni) };
  }
  return out;
}

/** makeClubHero(opts) -> Promise<{el, setOpen(0..1), setShift(x, y), setLook(name), dispose()}>. opts.onOpen(v) as it moves. */
async function makeClubHero(opts = {}) {
  if (!webglOk()) throw new Error("WebGL isn't available in this browser");
  const [THREE, { OrbitControls }, buf] = await Promise.all([import("../vendor/three/three.module.js"), import("../vendor/three/OrbitControls.js"), get(MODEL, "arrayBuffer")]);
  const V = (x, y, z) => new THREE.Vector3(x, y, z), cad = (x, y, z) => V(y / 1000, z / 1000, x / 1000);
  const still = matchMedia("(prefers-reduced-motion: reduce)"), phone = matchMedia("(max-width: 760px)");
  const raw = readParts(buf), geo = {};
  for (const k in raw) geo[k] = creasedGeometry(THREE, raw[k]);

  const el = document.createElement("div");
  el.className = "club3d";
  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
  renderer.domElement.setAttribute("role", "img");
  renderer.domElement.setAttribute("aria-label", "3D view of the v2.2 club head. Drag to turn it.");
  el.append(renderer.domElement);
  const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(27, 1.6, 0.01, 200);
  const controls = new OrbitControls(camera, renderer.domElement);
  Object.assign(controls, { enableDamping: true, enablePan: false, enableZoom: false, maxPolarAngle: 1.5 });
  renderer.domElement.style.touchAction = "pan-y";              // a swipe up or down still scrolls the page
  let place;
  try { place = await makeRange(THREE, renderer, scene, { blades: 0.8, shadowClose: 0.24 }); }
  catch (e) { controls.dispose(); dropRenderer(renderer); throw e; }
  place.setClose(true);

  // ---- materials and parts
  const std = (p) => new THREE.MeshStandardMaterial(p);
  const MAT = {
    head: satinMetal(THREE, { color: 0xc4c7c9, roughness: 0.34 }), hosel: satinMetal(THREE, { color: 0xc9cccd, roughness: 0.26 }),
    cover: satinMetal(THREE, { color: 0x33383a, roughness: 0.46 }),
    ferrule: new THREE.MeshPhysicalMaterial({ color: 0x0b0c0c, roughness: 0.3, clearcoat: 0.8 }), steel: satinMetal(THREE, { color: 0xc6cacc, roughness: 0.2 }),
    pcb: std({ color: 0x0d4a31, roughness: 0.5, metalness: 0.1 }), pcb2: std({ color: 0x15181a, roughness: 0.5, metalness: 0.1 }),
    shield: std({ color: 0xb9bdbf, metalness: 1, roughness: 0.42 }), gold: std({ color: 0xc79a45, metalness: 1, roughness: 0.36 }),
    battery: std({ color: 0x9aa1a5, metalness: 0.55, roughness: 0.5 }), tape: std({ color: 0xa8691a, roughness: 0.6 }),
    led: new THREE.MeshPhysicalMaterial({ color: 0xdfe8e2, roughness: 0.18, transmission: 0, clearcoat: 1 }), ball: ballMaterial(THREE),
  };
  const mesh = (g, m) => { const o = new THREE.Mesh(g, m); o.castShadow = o.receiveShadow = true; return o; };
  const SHAFT = V(0, 0.891007, -0.45399), AXIS0 = cad(12, -6.875, 0), FACE = cad(50, -12.361, 20.572);
  const FR = { u: V(0, 0, 1), v: V(-0.515038, 0.857167, 0), n: V(-0.857167, -0.515038, 0) };       // the plane of the face; n points out of the back
  const basis = new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().makeBasis(FR.u, FR.v, FR.u.clone().cross(FR.v)));
  /** Small blocks laid on a board: [u, v, width, height, depth, material] in mm. */
  function bits(g, list) {
    g.computeBoundingBox();
    const c = g.boundingBox.getCenter(V(0, 0, 0)), out = new THREE.Group(), p = g.attributes.position, q = V(0, 0, 0);
    let top = -1e9;
    for (let i = 0; i < p.count; i++) top = Math.max(top, q.fromBufferAttribute(p, i).dot(FR.n));
    for (const [u, v, w, h, d, m] of list) {
      const b = mesh(new THREE.BoxGeometry(w / 1000, h / 1000, d / 1000), MAT[m]);
      b.quaternion.copy(basis);
      b.position.copy(c).addScaledVector(FR.u, u / 1000).addScaledVector(FR.v, v / 1000);
      b.position.addScaledVector(FR.n, top - b.position.dot(FR.n) + d / 2000);
      out.add(b);
    }
    return out;
  }
  const pads = (n, u0, du, v) => Array.from({ length: n }, (_, i) => [u0 + i * du, v, 1.5, 1.5, 0.25, "gold"]);
  const club = new THREE.Group(), parts = {};
  const part = (name, ...kids) => { const g = new THREE.Group(); g.add(...kids); club.add(g); parts[name] = g; };
  const along = (m, d) => { m.quaternion.setFromUnitVectors(V(0, 1, 0), SHAFT); m.position.copy(AXIS0).addScaledVector(SHAFT, d); return m; };
  part("head", mesh(geo.head_B, MAT.head));
  part("hosel", mesh(geo.part_hosel, MAT.hosel), mesh(geo.ferrule, MAT.ferrule), along(mesh(new THREE.CylinderGeometry(0.0062, 0.0047, SHAFT_M - 0.1, 32), MAT.steel), 0.055 + (SHAFT_M - 0.1) / 2));
  part("sensor", mesh(geo.part_steval, MAT.pcb), bits(geo.part_steval, [...pads(10, -11.4, 2.54, 7.4), ...pads(10, -11.4, 2.54, -7.4)]));
  part("xiao", mesh(geo.part_xiao, MAT.pcb2), mesh(geo.part_usbc, MAT.shield), bits(geo.part_xiao, [[-3, 0, 11, 11.5, 0.3, "shield"], ...pads(7, -8, 2.54, 8), ...pads(7, -8, 2.54, -8)]));
  part("battery", mesh(geo.part_battery, MAT.battery), bits(geo.part_battery, [[-11.6, 0, 3.4, 18, 0.25, "tape"]]));
  part("led", mesh(geo.part_led, MAT.led));
  part("cover", mesh(geo.cover, MAT.cover));
  scene.add(club);
  const ball = mesh(ballGeometry(THREE), MAT.ball);
  ball.position.set(0.122, 0.0235, 0.052);
  ball.rotation.set(0.6, 0.3, 0.2);
  scene.add(ball);

  // ---- labels, joined to their part by a line
  const names = document.createElement("div");
  names.className = "club-labels";
  names.setAttribute("aria-hidden", "true");
  const tags = Object.fromEntries(Object.entries(LABELS).map(([k, text]) => {
    const t = document.createElement("span");
    t.append(document.createElement("i"), text);
    names.append(t);
    return [k, t];
  }));
  el.append(names);
  const ANCHOR = { head: cad(70, -34, 46), sensor: cad(36, -14, 10), xiao: cad(76, -14, 10), battery: cad(46, -24, 24), cover: cad(50, -32, 30), hosel: cad(-8, -7, 40) };
  function paintLabels() {
    const on = open > 0.6;
    names.classList.toggle("on", on);
    if (!on) return;
    for (const row of [["cover", "battery", "hosel", "head"], ["sensor", "xiao"]]) {
      const up = row.length > 2, done = [];
      const items = row.map((k) => {
        const v = ANCHOR[k].clone().add(parts[k].position).applyQuaternion(club.quaternion).add(club.position).project(camera);
        return { t: tags[k], w: tags[k].offsetWidth, x: (v.x * 0.5 + 0.5) * W, y: (0.5 - v.y * 0.5) * H };
      }).sort((a, b) => a.x - b.x);
      for (const o of items) {
        const x = Math.min(Math.max(o.x - 18, 8), Math.max(8, W - o.w - 8));
        let y = o.y + (up ? -74 : 66);
        for (let n = 0; n < 6; n++) {
          const q = done.find((d) => x < d.x + d.w + 8 && d.x < x + o.w + 8 && Math.abs(d.y - y) < 38);
          if (!q) break;
          y = up ? q.y - 40 : q.y + 40;
        }
        done.push({ x, y, w: o.w });
        o.t.style.zIndex = Math.round(up ? 2000 + y : 2000 - y);
        o.t.style.transform = `translate(${x}px,${y}px)`;
        const line = o.t.firstElementChild;
        line.className = up ? "down" : "up";
        line.style.left = `${Math.min(Math.max(o.x - x, 6), o.w - 6)}px`;
        line.style.height = `${Math.max(0, Math.abs(o.y - y) - 17)}px`;
      }
    }
  }

  // ---- cameras, and the pull-apart
  const HOME = { light: { p: V(0.32, 0.088, 0.27), t: V(0, 0.043, 0.028) }, dark: { p: V(0.335, 0.08, 0.235), t: V(0, 0.041, 0.03) } };
  const APART = { p: V(-0.238, 0.235, 0.432), t: V(-0.05, 0.146, 0.035) };
  let name = lookNow(), W = 0, H = 0, open = 0, goal = 0, shift = [0, 0], tween = null, dirty = true, shown = true, spin = true, idle = 0, dead = false;
  const cam = () => {
    const c = goal > 0.02 ? APART : HOME[name], a = camera.aspect;
    const k = a < 1 ? 1.12 / Math.max(0.5, a) : a < 1.45 ? 1.2 : name === "dark" ? 1.08 : 1;
    return { p: c.t.clone().add(c.p.clone().sub(c.t).multiplyScalar(k)), t: c.t };
  };
  function fly(to, ms) {
    if (still.matches) ms = 1;
    tween = { p0: camera.position.clone(), t0: controls.target.clone(), to, s: performance.now(), ms };
    dirty = true;
  }
  const jump = () => { const c = cam(); camera.position.copy(c.p); controls.target.copy(c.t); dirty = true; };
  const OUT = { sensor: 0.042, xiao: 0.042, battery: 0.082, led: 0.1, cover: 0.128 };
  const ease = (x) => x * x * (3 - 2 * x);
  let posed = -1;
  function applyOpen() {
    const e = ease(open);
    club.quaternion.setFromAxisAngle(V(0, 0, 1), -58 * DEG * e);
    club.position.copy(FACE).sub(FACE.clone().applyQuaternion(club.quaternion));
    club.position.y += 0.09 * e + 0.002;
    club.position.x += 0.02 * e;
    for (const k in OUT) parts[k].position.copy(FR.n).multiplyScalar(OUT[k] * e);
    parts.hosel.position.copy(SHAFT).multiplyScalar(0.034 * e);
    ball.visible = e < 0.02;
    // opened up, the flat back would mirror the lamp straight into the camera
    place.key.intensity = place.look.key[1] * (1 - (name === "dark" ? 0.8 : 0.3) * e);
    MAT.head.roughness = place.look.metal.roughness + 0.16 * e;
    if (e !== posed) { posed = e; place.moved(); }
  }
  function size() {
    const w = Math.max(2, el.clientWidth), h = Math.max(2, el.clientHeight);
    if (w === W && h === H) return;
    W = w; H = h;
    renderer.setPixelRatio(Math.min(devicePixelRatio || 1, phone.matches ? 1.75 : 2));
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    if (!tween) jump();
    dirty = true;
    frame(performance.now(), true);          // the canvas is blank until it's drawn again
  }
  let prev = performance.now();
  function frame(now, force) {
    if (dead) return;
    const dt = Math.min(0.05, Math.max(0, (now - prev) / 1000));
    prev = now;
    if (!shown && !force) return;
    if (tween) {
      const u = Math.min(1, (performance.now() - tween.s) / tween.ms), k = u * u * u * (u * (6 * u - 15) + 10);
      camera.position.lerpVectors(tween.p0, tween.to.p, k);
      controls.target.lerpVectors(tween.t0, tween.to.t, k);
      if (u >= 1) tween = null;
      dirty = true;
    }
    controls.autoRotate = spin && !still.matches && !tween;
    if (controls.autoRotate) { idle += dt; controls.autoRotateSpeed = 1.1 * Math.cos(idle * 0.36); }
    if (Math.abs(goal - open) > 0.0005) { open += (goal - open) * (still.matches ? 1 : Math.min(1, dt * 5)); dirty = true; } else open = goal;
    controls.update(dt);
    if (!dirty) return;
    dirty = false;
    applyOpen();
    if (shift[0] || shift[1]) camera.setViewOffset(W, H, -shift[0] * W, -shift[1] * H, W, H); else camera.clearViewOffset();
    camera.updateProjectionMatrix();
    renderer.render(scene, camera);
    paintLabels();
  }
  controls.addEventListener("start", () => { tween = null; spin = false; });
  controls.addEventListener("change", () => { dirty = true; });
  const ro = new ResizeObserver(size), io = new IntersectionObserver((e) => { shown = e[e.length - 1].isIntersecting; dirty = true; });
  ro.observe(el);
  io.observe(el);
  async function setLook(n) {
    const ok = await place.setLook(n);
    if (!ok || dead) return;
    name = n;
    for (const k of ["head", "steel"]) MAT[k].color.set(place.look.metal.color);
    MAT.cover.color.set(place.look.dark).lerp(new THREE.Color(0x555b5d), 0.35);
    if (!tween) jump();
  }
  try { await setLook(name); } catch (e) { api().dispose(); throw e; }
  await warmUp(renderer, scene, camera);
  renderer.setAnimationLoop((n) => frame(n));

  function api() {
    return {
      el, setLook,
      get open() { return open; },
      setOpen(v) { const was = goal > 0.02; goal = v; if (was !== v > 0.02) fly(cam(), 1300); dirty = true; },
      /** Slides the picture sideways or up (fractions of the frame) to leave room for words. */
      setShift(x, y) { shift = [x, y]; dirty = true; },
      draw() { dirty = true; frame(performance.now(), true); },
      dispose() {
        dead = true;
        renderer.setAnimationLoop(null);
        ro.disconnect(); io.disconnect(); controls.dispose(); place.dispose();
        club.traverse((x) => x.geometry && x.geometry.dispose());
        ball.geometry.dispose();
        for (const k in MAT) MAT[k].dispose();
        dropRenderer(renderer);
      },
    };
  }
  return api();
}

export { makeClubHero };
