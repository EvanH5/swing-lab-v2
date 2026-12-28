// The day in one drawing: the clubhead's path of every v2 swing, seen face-on and laid over each other, so a repeatable
// swing makes one clean loop and a loose one makes a cloud. The paths come from the replay's own maths (clubgeo.js): the
// sensor's rotation, with the hands on a model. Pointing at one brings it forward; pressing it opens its replay.
import { api } from "../core/api.js";
import { h } from "../core/dom.js";
import { f1, isNum } from "../core/fmt.js";
import { S, dayName, swingHref } from "../core/state.js";
import { headPath } from "../replay/clubgeo.js";
import { onGoal, speedOf } from "./goalrows.js";
import { V2_CHECKED } from "./v2.js";

const MOST = 40;                                     // the latest ones, on a very long day
const PATH = { light: ["#f3ecd6", "#f4c04c", "#ff7a62"], dark: ["#f3ecd6", "#e2a93f", "#ff5f45"] };
const PATHS = new Map();                             // "session:swing" -> path, for the visit

async function pathOf(x) {
  const k = `${x.session}:${x.swing}`;
  if (!PATHS.has(k)) {
    const o = await api(`/api/v2orient/${encodeURIComponent(x.session)}/${x.swing}`);
    if (!o.available) { PATHS.set(k, null); return null; }
    const e = o.events || {}, p = headPath(o, e.takeaway != null ? e.takeaway - 30 : o.t_ms[0]), imp = e.impact ?? p.T[p.V.indexOf(Math.max(...p.V))];
    const at = Math.max(0, p.T.findIndex((t) => t >= imp)), z = p.P[at];
    // lined up where the club meets the ball; face-on is the target line across and height up
    PATHS.set(k, { P: p.P.map((q) => [q[0] - z[0], q[2] - z[2]]), V: p.V.map((v) => v / Math.max(1, ...p.V)), T: p.T.map((t) => t - imp), at });
  }
  return PATHS.get(k);
}

/** swingArt(sw, ctx) -> element, or null when no swing has a raw capture. */
function swingArt(sw, ctx) {
  const list = sw.filter((x) => x.board === "v2" && x.raw_file).slice(-MOST);
  if (list.length < 2) return null;
  const cv = h("canvas", { "aria-hidden": "true" }), tip = h("p", { class: "art-tip" });
  const el = h("div", { class: "art", role: "img", "aria-label": `The clubhead's path on ${list.length} swings, laid over each other` }, cv, tip);
  let got = [], hot = -1, from = 0, raf = 0, gone = false, box = null, W = 0, H = 0;
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches, RUN = 2600;
  const XY = ([x, y]) => [box.ox + x * box.k, box.oy - y * box.k];
  function fit() {
    W = el.clientWidth; H = el.clientHeight;
    const dpr = Math.min(2, devicePixelRatio || 1);
    cv.width = W * dpr; cv.height = H * dpr;
    cv.getContext("2d").setTransform(dpr, 0, 0, dpr, 0, 0);
    let a = 1e9, b = -1e9, c = 1e9, d = -1e9;
    for (const g of got) for (const [x, y] of g.p.P) { a = Math.min(a, x); b = Math.max(b, x); c = Math.min(c, y); d = Math.max(d, y); }
    if (!got.length) return;
    const wide = W > 1000, room = wide ? 0.56 : 0.92, k = Math.min((W * room) / (b - a), (H * (wide ? 0.84 : 0.76)) / (d - c));
    box = { k, ox: W * (wide ? 0.71 : 0.5) - ((a + b) / 2) * k, oy: H * 0.93 + c * k };
  }
  function line(c, g, upTo, w, alpha, tint) {
    const { P, V, T } = g.p;
    c.lineWidth = w; c.lineCap = c.lineJoin = "round"; c.globalAlpha = alpha;
    if (!tint) { c.beginPath(); for (let i = 0; i < P.length && T[i] <= upTo; i++) { const [x, y] = XY(P[i]); i ? c.lineTo(x, y) : c.moveTo(x, y); } c.stroke(); return; }
    for (let i = 3; i < P.length && T[i - 3] <= upTo; i += 3) {
      c.strokeStyle = tint(V[i]); c.beginPath(); c.moveTo(...XY(P[i - 3])); for (const j of [i - 2, i - 1, i]) c.lineTo(...XY(P[j])); c.stroke();
    }
  }
  const mix = (a, b, u) => { const p = (s, i) => parseInt(s.slice(1 + i * 2, 3 + i * 2), 16); return `rgb(${[0, 1, 2].map((i) => Math.round(p(a, i) + (p(b, i) - p(a, i)) * u)).join(" ")})`; };
  function draw(now) {
    raf = 0;
    if (gone || !box) return;
    const c = cv.getContext("2d"), css = getComputedStyle(el), ink = css.getPropertyValue("--ink").trim(), look = document.documentElement.dataset.theme;
    const u = calm ? 1 : Math.min(1, (now - from) / RUN), t0 = Math.min(...got.map((g) => g.p.T[0])), t1 = Math.max(...got.map((g) => g.p.T[g.p.T.length - 1]));
    // the backswing at one pace, then through the ball: the swing's own time, eased
    const upTo = u >= 1 ? 1e9 : t0 + (t1 - t0) * (u < 0.55 ? (u / 0.55) * 0.62 : 0.62 + ((u - 0.55) / 0.45) * 0.38);
    c.clearRect(0, 0, W, H);
    c.globalAlpha = 0.35; c.strokeStyle = ink; c.lineWidth = 1.5; c.setLineDash([3, 7]); c.beginPath(); c.moveTo(W > 1000 ? W * 0.4 : 0, box.oy + 3); c.lineTo(W, box.oy + 3); c.stroke(); c.setLineDash([]);
    c.strokeStyle = ink;
    const a = Math.max(0.16, Math.min(0.5, 5 / got.length));
    got.forEach((g, i) => { if (i !== hot) line(c, g, upTo, 1.5, hot < 0 ? a : a * 0.5); });
    const show = hot >= 0 ? got[hot] : null, ramp = PATH[look] || PATH.dark;
    if (show) line(c, show, 1e9, 3.2, 1, (v) => { const s = v ** 1.5; return s < 0.5 ? mix(ramp[0], ramp[1], s * 2) : mix(ramp[1], ramp[2], s * 2 - 1); });
    c.globalAlpha = 1;
    if (u < 1) raf = requestAnimationFrame(draw);
  }
  const ask = () => { if (!raf) raf = requestAnimationFrame(draw); };
  const words = (g) => `${dayName(g.x)}${isNum(speedOf(g.x)) ? `, ${f1(speedOf(g.x))} mph${V2_CHECKED.v2_speed_c_mps ? "" : " (estimate)"}` : ""}${onGoal(g.x, ctx) ? ", on goal" : ""}`;
  function near(e) {
    const r = cv.getBoundingClientRect(), mx = e.clientX - r.left, my = e.clientY - r.top;
    let best = -1, d = 26 ** 2;
    if (box) got.forEach((g, i) => { for (let j = 0; j < g.p.P.length; j += 4) { const [x, y] = XY(g.p.P[j]), q = (x - mx) ** 2 + (y - my) ** 2; if (q < d) { d = q; best = i; } } });
    return best;
  }
  function pick(i) { if (i === hot) return; hot = i; el.classList.toggle("hot", i >= 0); tip.textContent = i >= 0 ? words(got[i]) : ""; ask(); }
  cv.addEventListener("pointermove", (e) => pick(near(e)));
  cv.addEventListener("pointerleave", () => pick(-1));
  cv.addEventListener("click", (e) => { const i = near(e); if (i >= 0) location.hash = swingHref(got[i].x.session, got[i].x.swing); });
  const ro = new ResizeObserver(() => { if (el.clientWidth === W && el.clientHeight === H) return; fit(); from = 0; ask(); });       // a new size: drawn at once
  window.addEventListener("themechange", ask);
  S.cleanup.push(() => { gone = true; cancelAnimationFrame(raf); ro.disconnect(); window.removeEventListener("themechange", ask); });
  (async () => {
    const todo = list.map((x, i) => [x, i]), found = [];
    await Promise.all([0, 1, 2, 3].map(async () => { while (todo.length && !gone) { const [x, i] = todo.shift(); const p = await pathOf(x).catch(() => null); if (p) found[i] = { x, p }; } }));
    if (gone) return;
    got = found.filter(Boolean);
    if (got.length < 2) { el.classList.add("none"); return; }
    el.classList.add("on");
    fit(); from = performance.now(); ro.observe(el); ask();
  })();
  return el;
}

export { swingArt };
