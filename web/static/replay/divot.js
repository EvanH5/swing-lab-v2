// The divot a club leaves when it was still going down at the ball: the hole with its torn edge, the piece of turf and the
// crumbs that fly off. Where it starts, how long it is and which way it runs come from the swing (clubgeo.js divotOf); its
// width, its depth and the bits are only for the look, since the sensor can't tell how deep the club went.
// Axes of the group: X = the way the head was going, Y = up, Z = to the side; the origin is where the ball was met. Metres.

// how deep it is along the way (u 0..1), 1 = deepest; steep in, shallow out. The club follows the same line (depthAt)
const smooth = (a, b, x) => { const t = Math.min(1, Math.max(0, (x - a) / (b - a))); return t * t * (3 - 2 * t); };
const depthAt = (d, x) => { const u = (x - d.start) / d.length; return u <= 0 || u >= 1 ? 0 : d.depth * smooth(0, 0.22, u) * (1 - smooth(0.45, 1, u)); };

/** GLSL: hole(p) -> x: how deep (0..1), y: how far inside the torn edge (- = outside). p: metres in the group's axes. */
const SHAPE = `uniform vec3 dvSize; uniform float dvCut;      // start, length, width; how far the club has come
  float dvH(vec2 p) { p = fract(p * vec2(123.34, 456.21)); p += dot(p, p + 45.32); return fract(p.x * p.y); }
  float dvN(vec2 p) { vec2 i = floor(p), f = fract(p); f = f * f * (3. - 2. * f);
    return mix(mix(dvH(i), dvH(i + vec2(1, 0)), f.x), mix(dvH(i + vec2(0, 1)), dvH(i + vec2(1, 1)), f.x), f.y); }
  vec2 hole(vec2 p) {
    float u = (p.x - dvSize.x) / dvSize.y, w = dvSize.z * .5;
    float rag = (dvN(p * 95.) - .5) * .0085 + (dvN(p * vec2(160., 420.) + 9.) - .5) * .006;
    float ends = min((p.x - dvSize.x) * .9, (dvSize.x + dvSize.y - p.x) * .55), side = w * (.84 + .16 * smoothstep(0., .35, u)) - abs(p.y + .003 * sin(u * 5.));
    float r = .018, e = min(ends, side); if (ends < r && side < r) e = r - length(vec2(r - ends, r - side));      // round corners
    e = min(e + rag, dvCut - p.x);
    float d = smoothstep(0., .22, u) * (1. - smoothstep(.45, 1., u));
    return vec2(smoothstep(-.0005, .0075, e) * (.25 + .75 * d) * (.82 + .3 * dvN(p * 70. + 4.)), e);
  }`;

/** makeDivot(THREE, d, keep) -> { group, uniforms (for the grass, which leaves the hole free), show(x: metres the head has come past the ball at most, ms since the hit, speed: m/s there) }.
 *  d: clubgeo.js divotOf()'s. keep(x): takes what is to be disposed of. */
function makeDivot(THREE, d, keep) {
  const group = new THREE.Group(), U = { dvSize: { value: new THREE.Vector3(d.start, d.length, d.width) }, dvCut: { value: -1 }, dvDeep: { value: d.depth } };
  const soil = keep(new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.96, envMapIntensity: 0.4, transparent: true, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -4 }));
  soil.onBeforeCompile = (s) => {
    Object.assign(s.uniforms, U);
    s.vertexShader = s.vertexShader.replace("#include <common>", "#include <common>\nvarying vec3 dvP, dvEye, dvX, dvY, dvZ;")
      .replace("#include <begin_vertex>", `#include <begin_vertex>
        dvP = position; dvEye = (inverse(modelMatrix) * vec4(cameraPosition, 1.)).xyz;
        dvX = normalMatrix * vec3(1, 0, 0); dvY = normalMatrix * vec3(0, 1, 0); dvZ = normalMatrix * vec3(0, 0, 1);`);
    s.fragmentShader = s.fragmentShader.replace("#include <common>", `#include <common>\nvarying vec3 dvP, dvEye, dvX, dvY, dvZ; uniform float dvDeep; ${SHAPE}`)
      // the flat patch is looked through, down to the hole's floor
      .replace("#include <map_fragment>", `vec3 ray = normalize(dvP - dvEye); vec2 q = dvP.xz, go = ray.xz / max(.09, -ray.y) * dvDeep / 14.;
        vec2 h = hole(q), top = h;
        for (int i = 0; i < 14; i++) { if (h.x <= float(i) / 14.) break; q += go; h = hole(q); }
        if (top.y < -.007) discard;
        float grain = dvN(q * 900.), lump = dvN(q * 260.), damp = dvN(q * 60. + 7.);
        vec3 earth = mix(vec3(.040, .026, .016), vec3(.118, .080, .050), .55 * lump + .45 * grain) * (.75 + .5 * damp);
        float stone = smoothstep(.86, .93, dvN(q * 340. + 31.)); earth = mix(earth, vec3(.26, .20, .14), stone * .6);
        float root = smoothstep(.80, .92, dvN(vec2(q.x * 150., q.y * 900.) + 3.)) * (1. - smoothstep(.004, .016, h.y)); earth = mix(earth, vec3(.36, .31, .16), root * .75);
        float lip = 1. - smoothstep(-.001, .0035, top.y);      // torn, dry ends of grass round the hole
        vec3 torn = mix(vec3(.050, .075, .022), vec3(.23, .22, .09), dvN(dvP.xz * vec2(500., 900.)));
        diffuseColor.rgb = mix(earth * mix(1., .55, smoothstep(.2, 1., h.x)), torn, lip);
        diffuseColor.a = smoothstep(-.007, -.001, top.y + (dvN(dvP.xz * 700.) - .5) * .006);`)
      .replace("#include <normal_fragment_maps>", `#include <normal_fragment_maps>
        { float o = .0012, a = hole(q + vec2(o, 0.)).x - hole(q - vec2(o, 0.)).x, b = hole(q + vec2(0., o)).x - hole(q - vec2(0., o)).x;
          float ra = dvN(q * 420. + vec2(.6, 0.)) - dvN(q * 420. - vec2(.6, 0.)), rb = dvN(q * 420. + vec2(0., .6)) - dvN(q * 420. - vec2(0., .6));
          vec3 n = normalize(vec3(a * dvDeep / (2. * o) - ra * .55, 1., b * dvDeep / (2. * o) - rb * .55)); normal = normalize(dvX * n.x + dvY * n.y + dvZ * n.z); }`);
  };
  const pad = 0.02, patch = new THREE.PlaneGeometry(d.length + 2 * pad, d.width + 2 * pad);
  patch.rotateX(-Math.PI / 2); patch.translate(d.start + d.length / 2, 0.0006, 0);
  const mesh = new THREE.Mesh(keep(patch), soil);
  mesh.receiveShadow = true; mesh.renderOrder = 2;
  group.add(mesh);

  // ---- what flies: one piece of turf, grass above and earth below, and crumbs. Thrown where the clubhead goes, all from the playhead's time
  let s = 7;
  const r = () => ((s = (s * 16807) % 2147483647) - 1) / 2147483646;
  const pelt = new THREE.SphereGeometry(1, 48, 20), P = pelt.attributes.position, C = [], c = new THREE.Color();
  for (let i = 0; i < P.count; i++) {
    const x = P.getX(i), y = P.getY(i), z = P.getZ(i), k = 0.86 + 0.2 * Math.sin(x * 7 + z * 5) * Math.cos(z * 9 - x * 3) + 0.07 * Math.sin(23 * x + 17 * z) + 0.05 * Math.sin(41 * z - 37 * x);
    P.setXYZ(i, x * k, y * (y > 0 ? 0.6 : 1) + 0.28 * x * x, z * k);       // a curled slab with a torn rim
    if (y > 0.12) c.setRGB(0.035, 0.085, 0.03); else c.setRGB(0.085 + 0.025 * Math.sin(19 * x + 29 * z), 0.058, 0.036);
    C.push(c.r, c.g, c.b);
  }
  pelt.setAttribute("color", new THREE.Float32BufferAttribute(C, 3));
  pelt.computeVertexNormals();
  const bitMat = keep(new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.96, envMapIntensity: 0.5 })), turf = new THREE.Mesh(keep(pelt), bitMat);
  const size = new THREE.Vector3(d.length * 0.3, 0.0045, d.width * 0.36);
  turf.scale.copy(size); turf.castShadow = turf.receiveShadow = true;
  // short blades standing on the piece
  const tuft = new THREE.BufferGeometry(), B = [], BC = [];
  for (let i = 0; i < 1500; i++) {
    const a = r() * 6.283, q = Math.sqrt(r()) * 0.92, x = Math.cos(a) * q, z = Math.sin(a) * q, y = 0.45 + 0.28 * x * x, t = r() * 6.283, w = 0.011, h = 1 + r() * 1.3, g = 0.75 + r() * 0.6, dry = r() < 0.08 ? 2 : 1;
    B.push(x - w * Math.cos(t), y, z - w * 1.6 * Math.sin(t), x + w * Math.cos(t), y, z + w * 1.6 * Math.sin(t), x + (r() - 0.5) * 0.2, y + h, z + (r() - 0.5) * 0.45);
    for (const k of [0.45, 0.45, 1.25]) BC.push(0.055 * g * k * dry * dry, 0.16 * g * k * dry * 0.95, 0.05 * g * k);
  }
  tuft.setAttribute("position", new THREE.Float32BufferAttribute(B, 3)); tuft.setAttribute("color", new THREE.Float32BufferAttribute(BC, 3));
  tuft.setAttribute("normal", new THREE.Float32BufferAttribute(B.map((_, i) => (i % 3 === 1 ? 1 : 0)), 3));
  const blade = keep(new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.85, side: THREE.DoubleSide, envMapIntensity: 0.5 }));
  blade.onBeforeCompile = (p) => { p.fragmentShader = p.fragmentShader.replace("#include <normal_fragment_begin>", "#include <normal_fragment_begin>\nnormal = normalize(vNormal);"); };      // lit from above on both sides, as in range.js
  turf.add(new THREE.Mesh(keep(tuft), blade));
  const G = 9.81, UP = 0.9, N = 70, crumb = keep(new THREE.DodecahedronGeometry(1, 0)), crumbs = keep(new THREE.InstancedMesh(crumb, keep(new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.97, envMapIntensity: 0.4 })), N));
  const bits = Array.from({ length: N }, (_, i) => {
    c.setRGB(0.085, 0.057, 0.036).multiplyScalar(0.7 + r() * 0.8); if (r() < 0.2) c.setRGB(0.045, 0.085, 0.03); crumbs.setColorAt(i, c);
    const x = d.start + d.length * (0.1 + 0.7 * r()), up = 0.6 + 1.3 * r();
    return { x, z: (r() - 0.5) * d.width * 0.8, v: [Math.min(1 + 3 * r(), ((0.3 + 0.15 * r() - x) * G) / (2 * up)), up, (r() - 0.5) * 0.9],      // they come down on the mat
      size: 0.0008 + 0.0026 * r() ** 3, spin: [r() * 6, r() * 6, r() * 6] };
  });
  crumbs.castShadow = true; crumbs.frustumCulled = false;
  group.add(turf, crumbs);
  const m4 = new THREE.Matrix4(), q4 = new THREE.Quaternion(), e3 = new THREE.Euler(), at = new THREE.Vector3(), k3 = new THREE.Vector3();
  /** Where something thrown from (x, z) with v is after t seconds: in the air, then lying where it came down. */
  const thrown = (x, z, v, t, rest) => { const land = (v[1] + Math.sqrt(v[1] ** 2)) / G, f = Math.min(t, land); return at.set(x + v[0] * f, Math.max(rest, rest + v[1] * f - (G / 2) * f * f), z + v[2] * f); };
  // all of it depends on the time alone, so it looks the same played or sought
  function show(x, ms, speed) {
    const on = x > d.start && ms > 0;
    group.visible = on;
    U.dvCut.value = on ? x : -1;
    if (!on) return;
    const t = Math.max(0, ms / 1000 - (d.start + d.length * 0.95) / speed);
    turf.visible = t > 0;
    thrown(d.start + d.length * 0.62, 0, [1.9, UP, 0.2], t, 0.005);
    turf.position.copy(at);
    const u = Math.min(1, (t * G) / (2 * UP));                // once over, and flat on the ground before the replay ends
    turf.rotation.set(0.35 * Math.sin(Math.PI * u), 0.5 * u, -2 * Math.PI * u * u * (3 - 2 * u));
    bits.forEach((b, i) => {
      const f = Math.max(0, ms / 1000 - b.x / speed), a = Math.min(f, (2 * b.v[1]) / G) * 14;
      m4.compose(thrown(b.x, b.z, b.v, f, b.size * 0.6), q4.setFromEuler(e3.set(b.spin[0] + a, b.spin[1], b.spin[2] + a)), k3.set(b.size * 1.35, b.size * 0.75, b.size).multiplyScalar(f > 0 ? 1 : 0));
      crumbs.setMatrixAt(i, m4);
    });
    crumbs.instanceMatrix.needsUpdate = true;
  }
  show(-1, -1, 30);
  return { group, uniforms: U, show };
}

export { SHAPE, depthAt, makeDivot };
