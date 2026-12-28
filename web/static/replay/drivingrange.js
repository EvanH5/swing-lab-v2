// What makes the replay's field a driving range (range.js adds it when asked with { tees: true }): a concrete tee line
// with a row of bays, each a rubber-edged mat with a tray of balls; range balls lying out on the grass; and target greens
// with flags, yardage boards, a net on tall poles and floodlights downrange. All of it is modelled, at real sizes and
// distances (in yards), but the flags and boards, which are larger than life so they can be read. What is far away is drawn a little soft, like the photograph behind it.
// Axes as in range.js: X = target, Y = up, Z = away from the golfer. The ball is struck at the origin, on the mat's top.

const YD = 0.9144, BAY = 2.9, TOP = -0.05;            // TOP: the grass, below the mat's top (y = 0)
const PAD = -0.03;                                     // the concrete's top
const GREENS = [[50, -17, 8], [75, 14, 9], [100, -30, 11], [120, 6, 11], [150, -12, 13], [165, 40, 13], [60, -44, 8], [110, -44, 11]];      // yards from the ball, metres aside, radius
const BOARDS = [[50, 7.5], [100, -9], [150, 13], [200, -4]];
const FLAGS = ["#c9301f", "#f2f0e6", "#d9a21b"];

/** A small picture drawn on a canvas, `soft` pixels out of focus (without ctx.filter, which Safari lacks). */
function picture(THREE, w, h, soft, paint) {
  const a = document.createElement("canvas"), b = document.createElement("canvas");
  a.width = b.width = w; a.height = b.height = h;
  paint(a.getContext("2d"), w, h);
  const c = b.getContext("2d");
  const n = soft ? 24 : 1;                             // softened: the average of copies laid a little apart
  c.globalCompositeOperation = "lighter"; c.globalAlpha = 1 / n;
  for (let i = 0; i < n; i++) { const r = soft * Math.sqrt(i / n), t = i * 2.4; c.drawImage(a, r * Math.cos(t), r * Math.sin(t)); }
  const t = new THREE.CanvasTexture(b);
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 4;
  return t;
}

/** makeTees(THREE, { turf, ballMaterial, keep }) -> { group, grass (its height), setLook(name) } */
function makeTees(THREE, { turf, ballMaterial, keep }) {
  const group = new THREE.Group(), far = new THREE.Group(), night = new THREE.Group();
  group.add(far, night);
  let s = 5;
  const r = () => ((s = (s * 16807) % 2147483647) - 1) / 2147483646;
  const add = (to, g, m, x = 0, y = 0, z = 0) => { const o = new THREE.Mesh(keep(g), m); o.position.set(x, y, z); to.add(o); return o; };
  const m4 = new THREE.Matrix4(), q = new THREE.Quaternion(), one = new THREE.Vector3(1, 1, 1), at = (x, y, z) => m4.compose(new THREE.Vector3(x, y, z), q, one);

  // ---- the tee line
  const concrete = keep(new THREE.MeshStandardMaterial({ color: 0x84837c, roughness: 0.93, envMapIntensity: 0.55 }));
  concrete.onBeforeCompile = (p) => {
    p.vertexShader = p.vertexShader.replace("#include <common>", "#include <common>\nvarying vec3 vC;").replace("#include <begin_vertex>", "#include <begin_vertex>\nvC = position;");
    p.fragmentShader = p.fragmentShader.replace("#include <common>", `#include <common>\nvarying vec3 vC;
        float hh(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
        float nn(vec2 p) { vec2 i = floor(p), f = fract(p); f = f * f * (3. - 2. * f); return mix(mix(hh(i), hh(i + vec2(1, 0)), f.x), mix(hh(i + vec2(0, 1)), hh(i + vec2(1, 1)), f.x), f.y); }`)
      .replace("#include <map_fragment>", `vec2 c = vC.xz; float px = length(fwidth(c)), fine = 1. - smoothstep(.002, .012, px);
        diffuseColor.rgb *= .80 + .16 * nn(c * 1.7) + .12 * nn(c * 6.) + fine * .16 * (nn(c * 260.) - .5) + .08 * (nn(c * vec2(3., 60.)) - .5);
        float joint = abs(fract(c.y / ${BAY.toFixed(2)} ) - .5) * ${BAY.toFixed(2)};      // a saw cut between bays
        diffuseColor.rgb *= 1. - .45 * (1. - smoothstep(.004, .012 + px, joint));`);
  };
  const pad = add(group, new THREE.BoxGeometry(3.7, 0.2, BAY * 13), concrete, -0.62, PAD - 0.1, -0.55);
  pad.receiveShadow = true;

  const rubber = keep(new THREE.MeshStandardMaterial({ color: 0x191b1b, roughness: 0.9, envMapIntensity: 0.5 }));
  const grassOf = (color, scale) => {
    const m = keep(new THREE.MeshStandardMaterial({ map: turf, color, roughness: 0.97, envMapIntensity: 0.45 }));
    m.onBeforeCompile = (p) => {                       // short, even nylon: the lawn's picture, small, most of its colour taken out
      p.vertexShader = p.vertexShader.replace("#include <common>", "#include <common>\nvarying vec2 vM;").replace("#include <begin_vertex>", "#include <begin_vertex>\nvec4 wp = vec4(position, 1.);\n#ifdef USE_INSTANCING\nwp = instanceMatrix * wp;\n#endif\nvM = wp.xz;");
      p.fragmentShader = p.fragmentShader.replace("#include <common>", "#include <common>\nvarying vec2 vM;")
        .replace("#include <map_fragment>", `vec3 n1 = texture2D(map, vM * ${scale}).rgb; float g1 = dot(n1, vec3(.3, .6, .1)) * 4.6; diffuseColor.rgb *= mix(1., g1, .62);
          float worn = 1. - smoothstep(.05, .3, length((vM - vec2(.02, 0.)) * vec2(.75, 1.4))); diffuseColor.rgb = mix(diffuseColor.rgb, diffuseColor.rgb * 1.16 + vec3(.012, .012, .006), worn * .6);`);
    };
    m.customProgramCacheKey = () => `mat${scale}`;     // or both mats would get the first one's scale
    return m;
  };
  const N = 13, bays = [...Array(N)].map((_, i) => (i - 6) * BAY);
  const row = (g, m, x, y, z) => { const o = new THREE.InstancedMesh(keep(g), m, N); keep(o); bays.forEach((b, i) => o.setMatrixAt(i, at(x, y, z + b))); o.receiveShadow = true; o.castShadow = true; o.frustumCulled = false; group.add(o); return o; };
  row(new THREE.BoxGeometry(1.62, 0.027, 1.86), rubber, 0, -0.0185, -0.58);                              // the edge and the gap
  row(new THREE.BoxGeometry(1.54, 0.03, 1.1), grassOf(0x35573f, 2.6), 0, -0.0165, -0.93);                // to stand on
  row(new THREE.BoxGeometry(1.54, 0.03, 0.66), grassOf(0x50764a, 3.1), 0, -0.015, -0.03);                // to hit from

  // a tray of balls at each bay, on the far side of the ball from the golfer, a little ahead
  const TX = 0.36, TZ = 0.66, ballMat = keep(ballMaterial(THREE)), small = keep(new THREE.SphereGeometry(0.02135, 16, 12)), tiny = keep(new THREE.SphereGeometry(0.02135, 8, 6));
  row(new THREE.BoxGeometry(0.62, 0.012, 0.34), rubber, TX, PAD + 0.006, TZ);
  for (const [w, d, x, z] of [[0.62, 0.014, 0, 0.17], [0.62, 0.014, 0, -0.17], [0.014, 0.34, 0.31, 0], [0.014, 0.34, -0.31, 0]]) row(new THREE.BoxGeometry(w, 0.055, d), rubber, TX + x, PAD + 0.027, TZ + z);
  const lying = [];
  for (const [i, b] of bays.entries()) {
    const n = i === 6 ? 46 : 14 + Math.floor(r() * 34);
    for (let k = 0; k < n; k++) { const c = k % 12, l = Math.floor(k / 12); lying.push([TX - 0.262 + c * 0.0475 + r() * 0.003, PAD + 0.0335, b + TZ - 0.13 + l * 0.0475 + r() * 0.004]); }
  }
  for (const mine of [true, false]) {                  // the next bays' balls are plainer, and outside the shadows
    const some = lying.filter((p) => mine === (Math.abs(p[2] - TZ) < 1)), balls = new THREE.InstancedMesh(mine ? small : tiny, ballMat, some.length);
    some.forEach((p, i) => balls.setMatrixAt(i, at(...p)));
    balls.castShadow = balls.receiveShadow = mine; balls.frustumCulled = false;
    keep(balls); group.add(balls);
  }

  // ---- balls lying out on the grass: a few just off the tees, most where the short shots land
  const COUNT = 900, out = new THREE.InstancedMesh(tiny, keep(new THREE.MeshStandardMaterial({ color: 0xf0f0ea, roughness: 0.5 })), COUNT), tone = new THREE.Color();
  for (let i = 0; i < COUNT; i++) {
    const x = i < 90 ? 1.5 + r() * 9 : 6 + 52 * Math.pow(r(), 0.75), z = (r() - 0.5) * (i < 90 ? 34 : 96);
    out.setMatrixAt(i, at(x, TOP + 0.014, z));
    out.setColorAt(i, r() < 0.12 ? tone.set(0xe8d23a) : tone.setScalar(0.82 + r() * 0.18));
  }
  out.frustumCulled = false; keep(out); group.add(out);

  // ---- downrange
  const plain = (map, o = {}) => keep(new THREE.MeshBasicMaterial({ map, transparent: true, depthWrite: false, toneMapped: false, ...o }));
  const greenPic = keep(picture(THREE, 256, 256, 0, (c, w) => {
    const g = c.createRadialGradient(w / 2, w / 2, 0, w / 2, w / 2, w / 2);
    g.addColorStop(0, "rgba(140,176,86,.8)"); g.addColorStop(0.62, "rgba(134,170,84,.72)"); g.addColorStop(0.7, "rgba(74,104,46,.55)"); g.addColorStop(0.86, "rgba(74,104,46,.4)"); g.addColorStop(1, "rgba(74,104,46,0)");
    c.fillStyle = g; c.fillRect(0, 0, w, w);
  }));
  const greenMat = plain(greenPic, { polygonOffset: true, polygonOffsetFactor: -4, polygonOffsetUnits: -40 });
  const flagMats = FLAGS.map((color) => keep(new THREE.SpriteMaterial({ transparent: true, depthWrite: false, toneMapped: false, map: keep(picture(THREE, 128, 256, 1.4, (c) => {
    c.fillStyle = "#e9e6d8"; c.fillRect(30, 8, 4, 244);
    const g = c.createLinearGradient(34, 0, 110, 0); g.addColorStop(0, "rgba(0,0,0,.18)"); g.addColorStop(0.35, "rgba(255,255,255,.12)"); g.addColorStop(0.65, "rgba(0,0,0,.2)"); g.addColorStop(1, "rgba(0,0,0,0)");
    for (const f of [color, g]) { c.fillStyle = f; c.beginPath(); c.moveTo(34, 10); c.bezierCurveTo(60, 2, 78, 24, 112, 14); c.lineTo(108, 62); c.bezierCurveTo(78, 72, 60, 50, 34, 60); c.fill(); }
  })) })));
  GREENS.forEach(([yd, z, rad], i) => {
    const x = Math.sqrt((yd * YD) ** 2 - z * z), disc = add(far, new THREE.CircleGeometry(1, 48), greenMat, x, TOP + 0.05, z);
    disc.rotation.x = -Math.PI / 2; disc.scale.set(rad * 1.45, rad * 1.1, 1);
    const f = new THREE.Sprite(flagMats[i % 3]);
    f.center.set(0.25, 0.015); f.scale.set(1.9, 3.8, 1); f.position.set(x, TOP, z);
    far.add(f);
  });
  const dark = [];                                      // what the night has to darken
  dark.push([greenMat, 0.2], ...flagMats.map((m) => [m, 0.6]));
  const steel = keep(new THREE.MeshBasicMaterial({ color: 0x5c605c, toneMapped: false }));
  dark.push([steel, 0.45], [concrete, 0.6]);
  for (const [yd, z] of BOARDS) {
    const big = 1 + yd / 160, face = plain(keep(picture(THREE, 512, 288, yd > 120 ? 3 : 1.6, (c) => {
      c.fillStyle = "#1c3a2a"; c.fillRect(6, 6, 500, 276); c.fillStyle = "#f4f1e4"; c.fillRect(20, 20, 472, 248);
      c.fillStyle = "#16241c"; c.font = "800 218px Archivo, Arial, sans-serif"; c.textAlign = "center"; c.textBaseline = "middle"; c.fillText(String(yd), 256, 154, 440);
    })), { side: THREE.DoubleSide });
    dark.push([face, 0.62]);
    const b = add(far, new THREE.PlaneGeometry(2.3 * big, 1.3 * big), face, yd * YD, TOP + 0.62 + 0.65 * big, z);
    b.rotation.y = -Math.PI / 2;
    for (const k of [-0.8, 0.8]) add(far, new THREE.BoxGeometry(0.08, 0.7, 0.08), steel, yd * YD + 0.06, TOP + 0.33, z + k * big);
  }
  // the net: poles down the far side and across the end, with ropes and a fine mesh that only darkens what's behind it
  const mesh = keep(picture(THREE, 64, 64, 0, (c) => { c.fillStyle = "rgba(18,26,22,.13)"; c.fillRect(0, 0, 64, 64); c.strokeStyle = "rgba(18,26,22,.2)"; c.lineWidth = 2; c.beginPath(); c.moveTo(0, 0); c.lineTo(64, 64); c.moveTo(64, 0); c.lineTo(0, 64); c.stroke(); }));
  mesh.wrapS = mesh.wrapT = THREE.RepeatWrapping; mesh.generateMipmaps = true;
  const NET = [[-14, -58, 196, -58], [196, -58, 196, 66], [196, 66, 30, 66]], H = 15;
  const poles = [], pole = keep(new THREE.CylinderGeometry(0.1, 0.17, H + 0.6, 8));
  for (const [x0, z0, x1, z1] of NET) {
    const len = Math.hypot(x1 - x0, z1 - z0), n = Math.round(len / 15), g = new THREE.PlaneGeometry(len, H), uv = g.attributes.uv;
    for (let i = 0; i < uv.count; i++) uv.setXY(i, uv.getX(i) * len * 1.4, uv.getY(i) * H * 1.4);
    const net = add(far, g, plain(mesh, { side: THREE.DoubleSide }), (x0 + x1) / 2, TOP + H / 2, (z0 + z1) / 2);
    net.rotation.y = -Math.atan2(z1 - z0, x1 - x0);
    const rope = add(far, new THREE.BoxGeometry(len, 0.07, 0.07), steel, net.position.x, TOP + H, net.position.z);
    rope.rotation.y = net.rotation.y;
    for (let i = 0; i <= n; i++) poles.push([x0 + ((x1 - x0) * i) / n, z0 + ((z1 - z0) * i) / n]);
  }
  const standing = new THREE.InstancedMesh(pole, steel, poles.length);
  poles.forEach(([x, z], i) => standing.setMatrixAt(i, at(x, TOP + H / 2, z)));
  standing.frustumCulled = false; keep(standing); far.add(standing);

  // ---- floodlights: banks of lamps on the net's poles, seen only at night
  const glow = keep(new THREE.SpriteMaterial({ transparent: true, depthWrite: false, toneMapped: false, blending: THREE.AdditiveBlending, map: keep(picture(THREE, 256, 256, 0, (c) => {
    const halo = c.createRadialGradient(128, 128, 0, 128, 128, 128);
    halo.addColorStop(0, "rgba(255,246,224,.5)"); halo.addColorStop(0.12, "rgba(255,240,210,.2)"); halo.addColorStop(0.4, "rgba(230,232,220,.05)"); halo.addColorStop(1, "rgba(230,232,220,0)");
    c.fillStyle = halo; c.fillRect(0, 0, 256, 256);
    for (let i = 0; i < 4; i++) for (let k = 0; k < 2; k++) { const x = 104 + i * 16, y = 121 + k * 14, g = c.createRadialGradient(x, y, 0, x, y, 9); g.addColorStop(0, "rgba(255,252,240,1)"); g.addColorStop(0.45, "rgba(255,248,228,.85)"); g.addColorStop(1, "rgba(255,240,210,0)"); c.fillStyle = g; c.fillRect(x - 9, y - 9, 18, 18); }
  })) }));
  for (const [x, z] of [[16, -58], [76, -58], [136, -58], [196, -27], [196, 35], [106, 66]]) { const g = new THREE.Sprite(glow); g.scale.setScalar(15); g.position.set(x, TOP + H + 0.8, z); night.add(g); }

  const base = dark.map(([m]) => m.color.clone());
  return {
    group,
    grass: TOP,
    setLook(name) { const d = name === "dark"; night.visible = d; dark.forEach(([m, k], i) => m.color.copy(base[i]).multiplyScalar(d ? k : 1)); },
  };
}

export { makeTees };
