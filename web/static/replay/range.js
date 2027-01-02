// The place the 3D views stand in: a real field in daylight (light look) or a golf course at night (dark
// look). The surroundings are photographs, so the metal reflects a real sky and the picture reads as a photo
// (static/scenery/README.md says where they come from). The turf close by is a texture baked from modelled
// grass and fades into the photo's own ground; close-up views also get real blades.
// With { tees: true } it is a driving range (drivingrange.js), and the ball is struck from a mat.
// three.js axes: X = target, Y = up, Z = away from the golfer (toward a face-on camera). Metres.
//
//   const place = await makeRange(THREE, renderer, scene, { blades: 0.5 });
//   place.setLook("light" | "dark"); place.setClose(true); place.at(x, groundY, z); place.dispose();
//   place.moved();     // something that casts a shadow moved: they're only redrawn then

import { SHAPE, makeDivot } from "./divot.js";
import { makeTees } from "./drivingrange.js";

const LOOKS = {
  light: {
    file: "day", turn: -0.2, exposure: 0.84, env: 1.9,
    key: [0xfff3dc, 3.0, [0.9, 2.5, 2.2]], fill: [0xdfeaff, 0.35, [-2, 1.6, -2]],
    turf: 0xc3cba6, fade: [8, 30], tees: { turn: -0.06, fade: [12, 46] }, near: [0.55, 2.6], sky: 0.12, photo: 0.9,
    metal: { color: 0xc4c7c9, roughness: 0.34 }, dark: 0x1c1e1d,
  },
  dark: {
    file: "night", turn: 0.25, exposure: 0.9, env: 1.0,
    key: [0xfff1dc, 3.4, [1.3, 3.0, 2.2]], fill: [0xcfe0f2, 1.1, [-2.6, 2.4, -2.4]],
    turf: 0x6f8058, fade: [4, 20], near: [0.45, 2.0], sky: 0.25, photo: 0.55, pool: 0.9, tees: { turn: 0.25, fade: [16, 56], flood: 0.75 },
    metal: { color: 0xaeb3b5, roughness: 0.36 }, dark: 0x141615,
  },
};
const DIR = "/scenery/";
const EYE = 1.55;                         // the photographs were taken from about here
const R = 60;

const isDark = () => document.documentElement.dataset.theme === "dark";
const lookNow = () => (isDark() ? "dark" : "light");

function webglOk() {
  try {
    const c = document.createElement("canvas");
    return !!(window.WebGLRenderingContext && (c.getContext("webgl2") || c.getContext("webgl")));
  } catch (_) { return false; }
}

const get = async (url, kind) => {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${url}: HTTP ${r.status}`);
  return r[kind]();
};

/** Vertex normals that keep the CAD's edges: each corner averages the facets round it that turn less than ~35°. */
function creasedGeometry(THREE, m) {
  const P = m.pos, I = m.idx, nt = I.length / 3, nv = P.length / 3;
  const fn = new Float32Array(nt * 3), len = new Float32Array(nt);
  const count = new Uint32Array(nv + 1);                        // the triangles at each vertex, packed
  for (let k = 0; k < I.length; k++) count[I[k] + 1]++;
  for (let v = 0; v < nv; v++) count[v + 1] += count[v];
  const at = new Uint32Array(I.length), fillAt = count.slice();
  for (let t = 0; t < nt; t++) {
    const a = I[t * 3] * 3, b = I[t * 3 + 1] * 3, c = I[t * 3 + 2] * 3;
    const ux = P[b] - P[a], uy = P[b + 1] - P[a + 1], uz = P[b + 2] - P[a + 2];
    const vx = P[c] - P[a], vy = P[c + 1] - P[a + 1], vz = P[c + 2] - P[a + 2];
    const x = uy * vz - uz * vy, y = uz * vx - ux * vz, z = ux * vy - uy * vx;      // length = 2 x area
    fn[t * 3] = x; fn[t * 3 + 1] = y; fn[t * 3 + 2] = z; len[t] = Math.hypot(x, y, z) || 1e-15;
    for (let j = 0; j < 3; j++) at[fillAt[I[t * 3 + j]]++] = t;
  }
  const pos = new Float32Array(nt * 9), nor = new Float32Array(nt * 9);
  for (let t = 0; t < nt; t++) for (let j = 0; j < 3; j++) {
    const i = I[t * 3 + j], w = t * 9 + j * 3;
    let x = 0, y = 0, z = 0;
    for (let k = count[i]; k < count[i + 1]; k++) {
      const q = at[k], d = fn[t * 3] * fn[q * 3] + fn[t * 3 + 1] * fn[q * 3 + 1] + fn[t * 3 + 2] * fn[q * 3 + 2];
      if (d > 0.82 * len[t] * len[q]) { x += fn[q * 3]; y += fn[q * 3 + 1]; z += fn[q * 3 + 2]; }
    }
    const l = Math.hypot(x, y, z) || 1;
    pos[w] = P[i * 3]; pos[w + 1] = P[i * 3 + 1]; pos[w + 2] = P[i * 3 + 2];
    nor[w] = x / l; nor[w + 1] = y / l; nor[w + 2] = z / l;
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  g.setAttribute("normal", new THREE.BufferAttribute(nor, 3));
  return g;
}

/** Brushed, slightly uneven metal: a perfectly even one is what makes a render look computed. `scale`: metres -> grain. */
function satinMetal(THREE, props, scale = 1) {
  const m = new THREE.MeshStandardMaterial({ metalness: 1, ...props });
  m.onBeforeCompile = (s) => {
    s.uniforms.grain = { value: scale };
    s.vertexShader = s.vertexShader.replace("#include <common>", "#include <common>\nvarying vec3 vObj;")
      .replace("#include <begin_vertex>", "#include <begin_vertex>\nvObj = position;");
    s.fragmentShader = s.fragmentShader.replace("#include <common>", `#include <common>
      varying vec3 vObj; uniform float grain;
      float h3(vec3 p) { return fract(sin(dot(p, vec3(127.1, 311.7, 74.7))) * 43758.5453); }
      float n3(vec3 p) { vec3 i = floor(p), f = fract(p); f = f * f * (3. - 2. * f);
        return mix(mix(mix(h3(i), h3(i + vec3(1,0,0)), f.x), mix(h3(i + vec3(0,1,0)), h3(i + vec3(1,1,0)), f.x), f.y),
                   mix(mix(h3(i + vec3(0,0,1)), h3(i + vec3(1,0,1)), f.x), mix(h3(i + vec3(0,1,1)), h3(i + vec3(1,1,1)), f.x), f.y), f.z); }`)
      .replace("#include <roughnessmap_fragment>", `#include <roughnessmap_fragment>
      { vec3 g = vObj * grain; float brushed = n3(g * vec3(5200., 420., 420.)), cloud = n3(g * 90.);
        roughnessFactor = clamp(roughnessFactor + (brushed - .5) * .08 + (cloud - .5) * .05, .08, 1.); }`);
  };
  return m;
}

/** A golf ball, dimples modelled. */
let ballShape = null;                      // worked out once: the 3D views are made again for every swing
function ballGeometry(THREE) {
  const r = 0.02135;
  if (ballShape) return ballShape.clone();
  const g = new THREE.SphereGeometry(r, 160, 110), p = g.attributes.position, n = 336, C = [], v = new THREE.Vector3();
  for (let i = 0; i < n; i++) {
    const y = 1 - (2 * (i + 0.5)) / n, q = Math.sqrt(1 - y * y), a = i * 2.399963;
    C.push([Math.cos(a) * q, y, Math.sin(a) * q]);
  }
  for (let i = 0; i < p.count; i++) {
    v.set(p.getX(i), p.getY(i), p.getZ(i)).normalize();
    let best = -1;
    for (const c of C) if (Math.abs(c[1] - v.y) < 0.11) best = Math.max(best, c[0] * v.x + c[1] * v.y + c[2] * v.z);
    const a = Math.acos(Math.min(1, best)), k = a < 0.098 ? 1 - 0.015 * (1 - (a / 0.098) ** 2) : 1;
    v.multiplyScalar(r * k); p.setXYZ(i, v.x, v.y, v.z);
  }
  g.computeVertexNormals();
  ballShape = g.clone();
  return g;
}
const ballMaterial = (THREE) => new THREE.MeshPhysicalMaterial({ color: 0xeeeeea, roughness: 0.42, clearcoat: 0.45, clearcoatRoughness: 0.25 });

/** n blades of grass within `radius`, laid in a grid of patches so that only those in view are drawn. */
function bladesMesh(THREE, radius, n, holes) {
  const seg = 3, P = [], C = [], I = [];
  for (let i = 0; i <= seg; i++) {
    const t = i / seg, w = 0.5 * (1 - t * t * 0.9), y = t * (1 - 0.3 * t), z = t * t * 0.6, c = 0.3 + 0.7 * t;     // darker where it's shaded, near the soil
    P.push(-w, y, z, w, y, z); C.push(c, c, c, c, c, c);
    if (i) I.push(2 * i - 2, 2 * i - 1, 2 * i, 2 * i, 2 * i - 1, 2 * i + 1);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(P, 3));
  g.setAttribute("normal", new THREE.Float32BufferAttribute(P.map((_, i) => (i % 3 === 1 ? 1 : 0)), 3));
  g.setAttribute("color", new THREE.Float32BufferAttribute(C, 3));
  g.setIndex(I);
  const mat = new THREE.MeshStandardMaterial({ side: THREE.DoubleSide, vertexColors: true, roughness: 0.8, envMapIntensity: 0.6 });
  // both sides of a blade take the light from above, as thin leaves do (three.js would turn the back's normal down)
  mat.onBeforeCompile = (s) => { s.fragmentShader = s.fragmentShader.replace("#include <normal_fragment_begin>", "#include <normal_fragment_begin>\nnormal = normalize(vNormal);");
    // none stand in a divot: `holes.dvAt` turns the scenery's place into the divot's
    Object.assign(s.uniforms, holes);
    s.vertexShader = s.vertexShader.replace("#include <common>", `#include <common>\nuniform vec4 dvAt; ${SHAPE}`)
      .replace("#include <begin_vertex>", `#include <begin_vertex>
        vec2 root = (instanceMatrix * vec4(0., 0., 0., 1.)).xz * dvAt.zw, way = dvAt.xy;
        if (dvCut > 0. && hole(vec2(dot(root, way), dot(root, vec2(-way.y, way.x)))).y > -.001) transformed *= 0.;`); };
  const GRID = 10, cell = (2 * radius) / GRID, cells = Array.from({ length: GRID * GRID }, () => []), M = new Float32Array(n * 16), T = new Float32Array(n * 3);
  let s = 11;
  const r = () => ((s = (s * 16807) % 2147483647) - 1) / 2147483646;
  const m = new THREE.Matrix4(), q = new THREE.Quaternion(), e = new THREE.Euler(), v = new THREE.Vector3(), k = new THREE.Vector3(), c = new THREE.Color();
  for (let i = 0; i < n; i++) {
    const d = radius * Math.pow(r(), 0.7), a = r() * 6.2832, edge = 1 - Math.pow(d / radius, 2) * 0.8;
    const h = (0.010 + r() * 0.009) * edge;
    e.set((r() - 0.3) * 1.0, r() * 6.2832, (r() - 0.5) * 0.8);
    m.compose(v.set(Math.cos(a) * d, -0.003, Math.sin(a) * d), q.setFromEuler(e), k.set(0.0011 + r() * 0.0012, h, h));
    m.toArray(M, i * 16);
    cells[Math.min(GRID - 1, Math.floor((v.x + radius) / cell)) * GRID + Math.min(GRID - 1, Math.floor((v.z + radius) / cell))].push(i);
    const x = r();                                  // mostly green, some of it dry
    if (x < 0.05) c.setHSL(0.13 + r() * 0.02, 0.32, 0.38 + r() * 0.1);
    else if (x < 0.18) c.setHSL(0.19 + r() * 0.03, 0.36, 0.29 + r() * 0.08);
    else c.setHSL(0.225 + r() * 0.04, 0.36 + r() * 0.12, 0.2 + r() * 0.14);
    c.toArray(T, i * 3);
  }
  const group = new THREE.Group();
  cells.forEach((list, k) => {
    if (!list.length) return;
    const mesh = new THREE.InstancedMesh(g, mat, list.length), tint = new Float32Array(list.length * 3);
    list.forEach((i, j) => { mesh.instanceMatrix.array.set(M.subarray(i * 16, i * 16 + 16), j * 16); tint.set(T.subarray(i * 3, i * 3 + 3), j * 3); });
    mesh.instanceColor = new THREE.InstancedBufferAttribute(tint, 3);
    mesh.boundingSphere = new THREE.Sphere(new THREE.Vector3((Math.floor(k / GRID) + 0.5) * cell - radius, 0, ((k % GRID) + 0.5) * cell - radius), cell * 0.7072 + 0.03);   // a blade leans up to 2 cm
    mesh.receiveShadow = true;
    group.add(mesh);
  });
  return { group, material: mat, dispose() { g.dispose(); mat.dispose(); for (const x of group.children) x.dispose(); } };
}

/** The raw .rgbe light map (256 x 128, top row first) -> half-float texture, with soft lamps painted in where the photo has none. */
function lightMap(THREE, buf, look, turn) {
  const W = 256, H = 128, src = new Uint8Array(buf), out = new Uint16Array(W * H * 4), half = THREE.DataUtils.toHalfFloat;
  const shift = Math.round(turn * W);
  // [direction u, height v (0 = up), half width, half height, r, g, b]
  const at = (d) => [Math.atan2(d[2], d[0]) / (2 * Math.PI) + 0.5, Math.acos(d[1] / Math.hypot(...d)) / Math.PI];
  const lamps = look === LOOKS.dark
    ? [[...at([1.3, 1.5, 2.2]), 0.04, 0.026, 11, 10, 8.4], [...at([-2.6, 1.6, 1.0]), 0.05, 0.03, 9, 9.6, 10], [...at([-1.5, 1.4, -2.6]), 0.04, 0.025, 13, 12, 10], [...at([2.6, 0.9, -1.2]), 0.07, 0.05, 3.2, 3, 2.7]]
    : [[...at([0.9, 2.0, 2.2]), 0.02, 0.02, 40, 36, 28]];
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
    const i = (y * W + ((x + shift) % W + W) % W) * 4, k = src[i + 3] ? Math.pow(2, src[i + 3] - 136) : 0;
    const c = [src[i] * k, src[i + 1] * k, src[i + 2] * k], grey = (c[0] + 2 * c[1] + c[2]) / 4;
    for (let j = 0; j < 3; j++) c[j] = grey + (c[j] - grey) * look.sky;      // the camera's own colour cast, eased: metal shows it strongly
    for (const [u, v, hw, hh, ...rgb] of lamps) {
      const du = Math.abs(((x / W - u + 1.5) % 1) - 0.5) / hw, dv = Math.abs(y / H - v) / hh, d = Math.max(du, dv);
      if (d < 1.4) for (let j = 0; j < 3; j++) c[j] += rgb[j] * Math.min(1, (1.4 - d) / 0.4);
    }
    const o = ((H - 1 - y) * W + x) * 4;
    for (let j = 0; j < 3; j++) out[o + j] = half(Math.min(60000, c[j]));
    out[o + 3] = half(1);
  }
  const t = new THREE.DataTexture(out, W, H, THREE.RGBAFormat, THREE.HalfFloatType);
  t.mapping = THREE.EquirectangularReflectionMapping;
  t.magFilter = t.minFilter = THREE.LinearFilter;
  t.wrapS = THREE.RepeatWrapping;
  t.needsUpdate = true;
  return t;
}

// the photo in a direction from the camera's place; its values are already what the screen should show
const PHOTO = `uniform sampler2D photo; uniform float turn, vivid;
  vec3 seen(vec3 d) { d = normalize(d); vec2 uv = vec2(atan(d.z, d.x) * .15915494 + .5 + turn, asin(clamp(d.y, -1., 1.)) * .31830989 + .5);
    vec3 c = textureGrad(photo, uv, vec2(.0006, 0.), vec2(0., .0006)).rgb; return mix(vec3(dot(c, vec3(.3, .59, .11))), c, vivid); }`;

/**
 * Puts the scenery and its light into `scene`. opts.blades: radius (m) of the real grass round the origin of
 * at() in close views (0 = none); opts.shadow: half size (m) of the shadowed area; opts.shadowClose: the same, close up.
 */
async function makeRange(THREE, renderer, scene, opts = {}) {
  const phone = matchMedia("(max-width: 760px)").matches;
  renderer.toneMapping = THREE.NeutralToneMapping;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap;
  renderer.shadowMap.autoUpdate = false;                       // turning the camera doesn't move a shadow
  const moved = () => { renderer.shadowMap.needsUpdate = true; };
  const group = new THREE.Group(), made = [];
  scene.add(group);
  const keep = (x) => { made.push(x); return x; };
  const picture = (url) => new Promise((ok, no) => new THREE.TextureLoader().load(url, ok, undefined, () => no(new Error("couldn't load " + url))));
  const turf = keep(await picture(DIR + "turf.jpg"));
  turf.colorSpace = THREE.SRGBColorSpace;
  turf.wrapS = turf.wrapT = THREE.RepeatWrapping;
  turf.anisotropy = 8;

  const U = { photo: { value: null }, turn: { value: 0 }, vivid: { value: 1 }, fade: { value: new THREE.Vector2(3, 12) }, eye: { value: EYE }, pool: { value: 0 }, flood: { value: 0 } };
  const dome = new THREE.Mesh(keep(new THREE.SphereGeometry(R, 48, 32)), keep(new THREE.ShaderMaterial({
    side: THREE.BackSide, depthWrite: false, toneMapped: false, uniforms: U,
    vertexShader: "varying vec3 d; void main() { d = position; gl_Position = (projectionMatrix * modelViewMatrix * vec4(position, 1.)).xyww; }",
    fragmentShader: `varying vec3 d; ${PHOTO} void main() { gl_FragColor = vec4(seen(d), 1.); }`,
  })));
  dome.position.y = EYE;
  dome.renderOrder = 2;                                        // the sky last, behind everything, and the grass before it: what's covered isn't worked out
  const floorMat = keep(new THREE.MeshStandardMaterial({ map: turf, roughness: 0.95, metalness: 0, envMapIntensity: 0.6 }));
  floorMat.onBeforeCompile = (s) => {
    Object.assign(s.uniforms, U);
    s.vertexShader = s.vertexShader.replace("#include <common>", "#include <common>\nvarying vec3 vG;")
      .replace("#include <begin_vertex>", "#include <begin_vertex>\nvG = vec3(position.x, 0., -position.y);");
    // the tile is laid twice, turned and at another size, so it doesn't repeat; a slow drift of tone like a real lawn's
    s.fragmentShader = s.fragmentShader.replace("#include <common>", `#include <common>\nvarying vec3 vG; uniform vec2 fade; uniform float eye, pool, flood; ${PHOTO}
        float soft(vec2 p) { return sin(p.x * 1.7 + 1.3 * sin(p.y * .9)) * sin(p.y * 1.3 + 1.1 * sin(p.x * .7)); }`)
      .replace("#include <map_fragment>", `vec2 g1 = vG.xz * 1.08, g2 = mat2(.7986, .6018, -.6018, .7986) * vG.xz * .83 + 3.7;
        vec3 lawn = mix(texture2D(map, g1).rgb, texture2D(map, g2).rgb, smoothstep(-.35, .35, soft(vG.xz * 2.1)));
        diffuseColor.rgb *= lawn * (1. + .10 * soft(vG.xz * .55 + 2.) + .06 * soft(vG.zx * 3.1));
        // the mower's stripes, up and back, a little uneven; at night the lamps' pool of light round the club
        float lane = dot(vG.xz, vec2(.5, .866)) / .95 + .05 * soft(vG.xz * .8), row = sin(lane * 3.14159265);
        diffuseColor.rgb *= 1. + .085 * smoothstep(-.22, .22, row) - .0425;
        diffuseColor.rgb *= 1. + pool * exp(-dot(vG.xz, vG.xz) / 5.5) + flood * exp(-dot(vG.xz, vG.xz) / 900.);`)
      .replace("#include <dithering_fragment>", `#include <dithering_fragment>
        gl_FragColor.rgb = mix(gl_FragColor.rgb, seen(vG - vec3(0., eye, 0.)), smoothstep(fade.x, fade.y, length(vG.xz)));`);
  };
  const floor = new THREE.Mesh(keep(new THREE.CircleGeometry(R - 0.5, 72)), floorMat);
  floor.rotation.x = -Math.PI / 2;
  floor.receiveShadow = true;
  floor.renderOrder = 1;
  group.add(dome, floor);

  const turnOf = (L) => (opts.tees ? L.tees.turn : L.turn);
  let tees = null;
  if (opts.tees) {
    tees = makeTees(THREE, { turf, ballMaterial, keep });
    floor.position.y = tees.grass;                             // the mat's top is where the club meets the ground
    group.add(tees.group);
  }
  let blades = null, divot = null;
  const holes = { dvAt: { value: new THREE.Vector4(1, 0, 0.74, 0.74) }, dvSize: { value: new THREE.Vector3(0, 1, 0) }, dvCut: { value: -1 } };
  if (!tees) holes.dvAt.value.set(1, 0, 1, 1);
  function growBlades() {                                      // the first time a view comes close
    blades = keep(bladesMesh(THREE, opts.blades, phone ? 70000 : 170000, holes));
    if (tees) blades.group.scale.set(0.74, 0.5, 0.74);          // the mat's short pile, over the strip to hit from
    group.add(blades.group);
  }

  const key = new THREE.DirectionalLight(), fill = new THREE.DirectionalLight();
  key.castShadow = true;
  key.shadow.mapSize.set(2048, 2048);
  key.shadow.radius = 4;
  Object.assign(key.shadow.camera, { near: 0.1, far: 14 });
  group.add(key, key.target, fill, fill.target);
  const pmrem = keep(new THREE.PMREMGenerator(renderer));
  const ready = {};                       // look -> {photo, env}
  let look = LOOKS.light, close = false, wanted = "", gone = false;

  async function load(name) {
    const L = LOOKS[name];
    if (!ready[name]) ready[name] = (async () => {
      const [photo, buf] = await Promise.all([picture(DIR + L.file + ".jpg"), get(DIR + L.file + ".rgbe", "arrayBuffer")]);
      photo.colorSpace = THREE.NoColorSpace;                  // shown as it is, not lit
      photo.wrapS = THREE.RepeatWrapping;
      photo.generateMipmaps = false;
      photo.minFilter = THREE.LinearFilter;
      if (gone) { photo.dispose(); return null; }
      const map = lightMap(THREE, buf, L, turnOf(L)), env = pmrem.fromEquirectangular(map);
      map.dispose();
      keep(photo); keep(env);
      return { photo, env };
    })();
    ready[name].catch(() => { delete ready[name]; });          // so the next switch tries again
    return ready[name];
  }
  function light() {
    const half = close ? opts.shadowClose || 0.3 : opts.shadow || 1.9, c = key.shadow.camera;
    Object.assign(c, { left: -half, right: half, top: half, bottom: -half });
    c.updateProjectionMatrix();
    key.shadow.bias = close ? -0.00015 : -0.0006;
    key.shadow.normalBias = close ? 0.0006 : 0.006;
    key.color.set(look.key[0]); key.intensity = look.key[1]; key.position.set(...look.key[2]).multiplyScalar(close ? 0.6 : 1.6);
    fill.color.set(look.fill[0]); fill.intensity = look.fill[1]; fill.position.set(...look.fill[2]);
    // close to the ground the photo is looked at from down there too, and takes over sooner, like a lens focused on the club
    U.eye.value = dome.position.y = close ? 0.1 : EYE;
    U.fade.value.set(...(tees ? look.tees.fade : close ? look.near : look.fade));
    U.pool.value = close ? 0 : look.pool || 0;
    U.flood.value = tees ? look.tees.flood || 0 : 0;
    if (close && opts.blades && !blades) growBlades();
    if (blades) { blades.group.visible = close; blades.material.color.set(tees ? 0x7ba693 : look.turf); }
    moved();
  }
  /** Loads the look if it hasn't been yet, then switches to it. */
  async function setLook(name) {
    wanted = name;
    const t = await load(name);
    if (gone || wanted !== name || !t) return false;
    look = LOOKS[name];
    U.photo.value = t.photo; U.turn.value = turnOf(look); U.vivid.value = look.photo;
    if (tees) tees.setLook(name);
    scene.environment = t.env.texture; scene.environmentIntensity = look.env;
    renderer.toneMappingExposure = look.exposure;
    floorMat.color.set(look.turf);
    light();
    return true;
  }
  return {
    group, setLook, key, moved,
    get look() { return look; },
    setClose(on) { close = !!on; light(); },
    at(x, y, z) { group.position.set(x, y, z); },
    /** A divot (clubgeo.js divotOf) from the origin of at() on, along the ground direction (x, z). showDivot(x, ms, pace, scale): see divot.js; scale: as the head is drawn. */
    setDivot(d, x, z) {
      divot = makeDivot(THREE, d, keep);
      divot.group.rotation.y = -Math.atan2(z, x);
      holes.dvAt.value.x = x; holes.dvAt.value.y = z;
      holes.dvSize.value.copy(divot.uniforms.dvSize.value);
      group.add(divot.group);
    },
    showDivot(x, ms, pace, scale) {
      if (!divot) return;
      divot.group.scale.setScalar(scale);
      divot.show(x / scale, ms, pace / scale);
      holes.dvCut.value = divot.uniforms.dvCut.value;
    },
    dispose() { gone = true; for (const x of made) x.dispose(); scene.environment = null; },
  };
}

/** Readies every material before the first picture, without holding up the page while the graphics driver works. */
const warmUp = (renderer, scene, camera) => Promise.race([renderer.compileAsync(scene, camera).catch(() => {}), new Promise((r) => setTimeout(r, 5000))]);

/** Frees the drawing context right away (browsers keep only a few alive). */
function dropRenderer(renderer) { renderer.dispose(); renderer.forceContextLoss(); }

export { LOOKS, ballGeometry, ballMaterial, creasedGeometry, dropRenderer, get, lookNow, makeRange, satinMetal, warmUp, webglOk };
