// The Player metrics as instruments: a big number with the drawing that explains it (a speed dial, the face from
// above, the tempo as two bars, the strike). One tile per metric of goalrows.js, which stays the one place that
// decides values, goals and "est" tags. And the day's swings as a fan of face directions.
import { h } from "../core/dom.js";
import { f0, f1, isNum } from "../core/fmt.js";
import { dayName, swingHref } from "../core/state.js";
import { METRICS, RANGE_NOTE, evalMetric, speedOf, statusIcon, tagText } from "./goalrows.js";

const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
// a point / an arc on a circle; angles in degrees, 0 = up, clockwise
const xy = (cx, cy, r, a) => [cx + r * Math.sin((a * Math.PI) / 180), cy - r * Math.cos((a * Math.PI) / 180)];
const pt = (...a) => xy(...a).map((v) => v.toFixed(2)).join(" ");
const arc = (cx, cy, r, a, b) => `M${pt(cx, cy, r, a)}A${r} ${r} 0 ${b - a > 180 ? 1 : 0} 1 ${pt(cx, cy, r, b)}`;
const svg = (body) => `<svg viewBox="0 0 220 132" class="gauge-art" aria-hidden="true">${body}</svg>`;

/** A dial from 0 to top, with a mark at the goal when there is one. */
function dial(v, top, step, goal) {
  const A = (x) => -110 + (clamp(x, 0, top) / top) * 220, ticks = [];
  for (let x = 0; x <= top; x += step) ticks.push(x);
  const g = isNum(goal) ? `<path d="M${pt(110, 104, 80, A(goal))}L${pt(110, 104, 98, A(goal))}" class="g-goal"/>` : "";
  return svg(`<path d="${arc(110, 104, 88, -110, 110)}" class="g-track"/><path d="${arc(110, 104, 88, -110, A(v) + 0.01)}" class="g-fill" pathLength="1"/>${g}` +
    ticks.map((x) => { const [a, b] = xy(110, 104, 66, A(x)); return `<text x="${a.toFixed(1)}" y="${(b + 5).toFixed(1)}">${f0(x)}</text>`; }).join("") +
    `<g class="g-needle" style="--a:${A(v).toFixed(2)}deg"><path d="M110 104V56"/></g><circle cx="110" cy="104" r="5.5" class="g-hub"/>`);
}
/** The clubhead from above, the target straight up: closed (+) turns it left. The colored slice is how far it is turned, drawn 4 times
 *  larger, or it wouldn't show; the side it turned to is named in bold; the green ticks are the goal. The
 *  hosel is on the left, where a right-handed player stands. */
function faceArt(v, tol) {
  const k = 4, a = clamp(-v, -15, 15) * k, side = Math.abs(v) < 0.05 ? "" : v > 0 ? "closed" : "open", R = 96, c = [110, 112];
  const tick = (x) => `<path d="M${pt(...c, R - 7, x)}L${pt(...c, R + 5, x)}" class="g-face-goal"/>`;
  return svg(`<path d="M110 112V8" class="g-target"/>` + (side ? `<path d="M110 112L${pt(...c, R - 14, Math.min(0, a))}A${R - 14} ${R - 14} 0 0 1 ${pt(...c, R - 14, Math.max(0, a))}Z" class="g-turn"/>` : "") +
    tick(-tol * k) + tick(tol * k) +
    ["closed", "open"].map((w, i) => `<text x="${i ? 212 : 8}" y="84" class="${i ? "r" : "l"}${w === side ? " g-side" : ""}">${i ? `${w} ›` : `‹ ${w}`}</text>`).join("") +
    `<g class="g-needle g-face" style="--a:${a.toFixed(2)}deg"><path d="M110 98V28" class="g-aim"/><path d="m102 30 8-15 8 15Z" class="g-tip"/>` +
    `<path d="M166 103H70q-12 0-12 9 0 8 12 9l78 7q24 1 24-13 0-12-6-12Z" class="g-head"/><path d="M167 103.5H69" class="g-edge"/><circle cx="66" cy="112" r="8" class="g-hosel"/></g>`);
}
/** Backswing and downswing to scale, and where they'd meet at the goal tempo. */
function tempoArt(back, down, goals) {
  const T = back + down, b = (back / T) * 200, at = (r) => 10 + (r / (r + 1)) * 200;
  const lo = at(goals.tempo_ratio * (1 - goals.tempo_tol_pct / 100)), hi = at(goals.tempo_ratio * (1 + goals.tempo_tol_pct / 100));
  return svg(`<text x="10" y="46" class="l">back</text><text x="210" y="46" class="r">down</text><rect x="10" y="56" width="${(b - 1.5).toFixed(1)}" height="26" rx="4" class="g-back"/>` +
    `<rect x="${(11.5 + b).toFixed(1)}" y="56" width="${(198.5 - b).toFixed(1)}" height="26" rx="4" class="g-down"/><path d="M${lo.toFixed(1)} 90v8H${hi.toFixed(1)}v-8" class="g-goal"/><text x="${((lo + hi) / 2).toFixed(1)}" y="116">goal</text>`);
}
const DIMPLES = [[98, 66], [112, 62], [126, 69], [92, 80], [106, 78], [120, 82], [100, 93], [115, 95], [130, 88]];
function strikeArt(v) {
  const ball = `<circle cx="110" cy="80" r="31" class="g-ball${v === "yes" ? "" : " off"}"/>` + (v === "yes" ? DIMPLES.map(([x, y]) => `<circle cx="${x}" cy="${y}" r="2.6" class="g-dimple"/>`).join("") : "");
  return svg(`<path d="M8 112H212" class="g-target"/>${ball}${v === "yes" ? '<path d="M70 52 44 34M64 76 32 72M150 52l26-18M156 76l32-4" class="g-burst"/>' : ""}`);
}
/** An angle as a line over the ground (loft, lie), or either side of a dashed line (lean, path, attack). */
function angleArt(v, signed) {
  if (signed) return svg(`<path d="M110 118V10" class="g-target"/><path d="M110 118L${pt(110, 118, 104, clamp(v * 3, -80, 80))}" class="g-aim"/><circle cx="110" cy="118" r="5" class="g-hub"/>`);
  return svg(`<path d="M30 112H200" class="g-target"/><path d="${arc(50, 112, 60, 90 - clamp(v, 1, 90), 90)}" class="g-goal"/><path d="M50 112L${pt(50, 112, 104, 90 - v)}" class="g-aim"/><circle cx="50" cy="112" r="5" class="g-hub"/>`);
}

function art(k, e, sw, ctx) {
  if (!e.has) return "";
  if (k === "strike") return strikeArt(e.v);
  if (!isNum(e.v)) return "";
  const back = METRICS.backswing.value(sw), down = METRICS.downswing.value(sw), g = ctx.goals;
  if (k === "speed") { const top = Math.max(e.v, g.speed_target_mph || 0) > 80 ? 140 : 80; return dial(e.v, top, top / 4, g.speed_target_mph); }
  if (k === "face") return faceArt(e.v, g.face_tol_deg);
  if (k === "tempo") return isNum(back) && isNum(down) ? tempoArt(back, down, g) : "";
  if (k === "backswing") return dial(e.v, 2000, 500);
  if (k === "downswing") return dial(e.v, 800, 200);
  if (k === "peak") return e.v > 2400 ? dial(e.v, 4000, 1000) : dial(e.v, 2400, 600);
  return angleArt(e.v, ["shaft_lean", "path", "attack"].includes(k));
}

/** One metric as a tile. opts.context: goal / comparison line; opts.onpick(k): makes it a button (the swing page jumps to that moment). */
function gaugeTile(k, sw, ctx, opts = {}) {
  const e = evalMetric(k, sw, ctx);
  const tag = tagText(e), line = [tag ? h("span", { title: e.range ? RANGE_NOTE : "Not yet checked against a reference." }, tag) : null, opts.context && e.ctx.length ? e.ctx.join(", ") : null].filter(Boolean);
  const words = k === "strike" ? null : { good: "On goal", warn: "Outside goal" }[e.st];
  return h(opts.onpick ? "button" : "div", { class: `gm gm-${k}`, "data-metric": k, type: opts.onpick ? "button" : null, onclick: opts.onpick ? () => opts.onpick(k) : null },
    h("span", { class: "gm-name" }, e.m.name),
    h("span", { class: "gm-val" }, h("b", null, e.text), h("i", null, !e.has ? "" : k === "tempo" ? "to 1" : k === "face" ? "°" + e.suffix : e.unit)),
    h("span", { class: "gm-ctx" }, line.flatMap((x, i) => (i ? [", ", x] : [x]))),
    h("span", { class: "gm-art", html: art(k, e, sw, ctx) }),
    words ? h("span", { class: "gm-st " + e.st }, statusIcon(e.st), words) : null);
}
const gaugeRow = (keys, sw, ctx, opts) => h("div", { class: "gauges", style: `--n:${Math.min(4, keys.length)}` }, keys.map((k) => gaugeTile(k, sw, ctx, opts)));

/** The day's swings from above: each line points where the face pointed (6 times the real angle), and is as long as the swing was fast. */
function faceFan(day, ctx) {
  const list = day.map((x) => ({ x, v: speedOf(x), a: x.v2_face_deg })).filter((d) => isNum(d.v) && isNum(d.a));
  if (list.length < 2) return null;
  const W = 560, H = 440, cx = W / 2, cy = H - 34, K = 6, tol = ctx.goals.face_tol_deg;
  const sp = list.map((d) => d.v), step = Math.max(...sp) - Math.min(...sp) > 12 ? 5 : 2;
  const lo = Math.floor((Math.min(...sp) - step * 0.6) / step) * step, hi = Math.max(lo + 3 * step, Math.ceil((Math.max(...sp) + 0.1) / step) * step);
  const R = (v) => 130 + ((v - lo) / (hi - lo)) * 232, rings = [];
  for (let v = lo; v <= hi; v += step) rings.push(v);
  const many = list.length > 14, word = (a) => (Math.abs(a) < 0.05 ? "square" : `${f1(Math.abs(a))}° ${a > 0 ? "closed" : "open"}`);
  const text = (d) => `${dayName(d.x)}: ${f1(d.v)} mph, face ${word(d.a)}`;
  const tip = h("p", { class: "fan-tip", "aria-live": "polite" });
  const idle = "Point at a swing, or tap it to open its replay.";
  tip.textContent = idle;
  const host = h("div", { class: "fan", html: `<svg viewBox="0 0 ${W} ${H}" role="group" aria-label="Face direction and club speed of each swing">` +
    `<path d="M${cx} ${cy}L${pt(cx, cy, 385, -tol * K)}A385 385 0 0 1 ${pt(cx, cy, 385, tol * K)}Z" class="g-wedge"/>` +
    rings.map((v) => { const [a, b] = xy(cx, cy, R(v), 40); return `<path d="${arc(cx, cy, R(v), -36, 36)}" class="fan-ring"/><text x="${a.toFixed(1)}" y="${(b + 5).toFixed(1)}">${f0(v)}${v === rings[rings.length - 1] ? " mph" : ""}</text>`; }).join("") +
    `<path d="M${cx} ${cy}V8" class="g-target"/><text x="${cx - 205}" y="${cy - 6}">closed</text><text x="${cx + 205}" y="${cy - 6}">open</text>` +
    list.map((d, i) => { const [a, b] = xy(cx, cy, R(d.v), clamp(-d.a, -11, 11) * K).map((v) => v.toFixed(1)); return `<a href="${swingHref(encodeURIComponent(d.x.session), d.x.swing)}" class="ray${Math.abs(d.a) <= tol ? "" : " out"}" data-i="${i}"><path d="M${cx} ${cy}L${a} ${b}" class="hit"/><path d="M${cx} ${cy}L${a} ${b}" class="ry"/><circle cx="${a}" cy="${b}" r="${many ? 7 : 13}"/>${many ? "" : `<text x="${a}" y="${+b + 5}">${f0(d.x.day_n)}</text>`}</a>`; }).join("") +
    `<circle cx="${cx}" cy="${cy}" r="8" class="fan-tee"/></svg>` });
  host.querySelectorAll(".ray").forEach((el) => {
    const d = list[+el.dataset.i], on = () => { tip.textContent = text(d); el.classList.add("hot"); }, off = () => { tip.textContent = idle; el.classList.remove("hot"); };
    el.setAttribute("aria-label", text(d));
    for (const n of ["pointerenter", "focus"]) el.addEventListener(n, on);
    for (const n of ["pointerleave", "blur"]) el.addEventListener(n, off);
  });
  host.append(tip);
  return host;
}

export { faceFan, gaugeRow, gaugeTile };
