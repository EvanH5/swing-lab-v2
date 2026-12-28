// The Progress charts. bigTrend: one metric over the practice days, every swing a dot and the day's average a line,
// read by moving over it (mouse, finger or arrow keys). miniTrend: the same line, small, for the metric buttons.
// patternPlot: where the face pointed against how fast the club was, for every swing, like a launch monitor's
// dispersion chart.
import { h, s } from "../core/dom.js";
import { f0, f1, fmtDay, isNum, shortDay } from "../core/fmt.js";
import { S, dayName, swingHref } from "../core/state.js";
import { niceTicks } from "./chart.js";

const mean = (a) => (a.length ? a.reduce((p, q) => p + q, 0) / a.length : null);
// the same sideways nudge for a swing every time, so its dot doesn't jump when the chart is drawn again
const nudge = (i) => ((i * 0.618034) % 1) - 0.5;

/** A smooth line through points that never overshoots them (monotone cubic). pts: [[x, y]] left to right. */
function smooth(pts) {
  const n = pts.length;
  if (!n) return "";
  if (n < 3) return pts.map(([x, y], i) => (i ? "L" : "M") + x.toFixed(1) + " " + y.toFixed(1)).join("");
  const dx = [], m = [], t = [];
  for (let i = 0; i < n - 1; i++) { dx[i] = pts[i + 1][0] - pts[i][0]; m[i] = (pts[i + 1][1] - pts[i][1]) / dx[i]; }
  t[0] = m[0]; t[n - 1] = m[n - 2];
  for (let i = 1; i < n - 1; i++) t[i] = m[i - 1] * m[i] <= 0 ? 0 : (2 * m[i - 1] * m[i]) / (m[i - 1] + m[i]);
  let d = `M${pts[0][0].toFixed(1)} ${pts[0][1].toFixed(1)}`;
  for (let i = 0; i < n - 1; i++) {
    const k = dx[i] / 3, [x0, y0] = pts[i], [x1, y1] = pts[i + 1];
    d += `C${(x0 + k).toFixed(1)} ${(y0 + t[i] * k).toFixed(1)} ${(x1 - k).toFixed(1)} ${(y1 - t[i + 1] * k).toFixed(1)} ${x1.toFixed(1)} ${y1.toFixed(1)}`;
  }
  return d;
}

/** Per practice day: the swings that have the metric and their average. days: [[day, [swings]]] */
function perDay(days, get) {
  return days.map(([day, sw]) => { const pts = sw.map((x) => ({ x, v: get(x) })).filter((p) => isNum(p.v)); return { day, pts, v: mean(pts.map((p) => p.v)) }; }).filter((d) => d.pts.length);
}

/**
 * bigTrend(o) -> element. o.data: perDay(); o.fmt, o.label, o.summary; o.band: [lo, hi] or o.line: the goal;
 * o.pct: a share, 0 to 100 (days only, no dots); o.onPoint(day or null) while it's being read.
 */
function bigTrend(o) {
  const { data } = o, wrap = h("div", { class: "trend-big", tabindex: 0, role: "slider", "aria-label": `${o.label}. Arrow keys go from day to day, Enter opens the day.`,
    "aria-valuemin": 1, "aria-valuemax": data.length, "aria-valuenow": data.length, "aria-valuetext": o.summary });
  let W = 0, X, Y, cur = -1, dots = [], rule = null, mark = null, first = true;
  function draw() {
    W = Math.max(280, wrap.clientWidth || 900);
    const H = wrap.clientHeight || 400, M = { l: 6, r: W < 600 ? 40 : 56, t: 18, b: 34 };
    const vals = [...(o.pct ? [0, 100] : data.flatMap((d) => d.pts.map((p) => p.v))), ...(o.band || []), ...(isNum(o.line) ? [o.line] : [])];
    let lo = Math.min(...vals), hi = Math.max(...vals);
    const pad = o.pct ? 0 : (hi - lo) * 0.07 || Math.abs(hi) * 0.08 || 1;
    lo -= pad; hi += pad;
    const n = data.length, step = n > 1 ? (W - M.l - M.r) / n : W - M.l - M.r;
    X = (i) => M.l + step * (i + 0.5);
    Y = (v) => M.t + (1 - (v - lo) / (hi - lo)) * (H - M.t - M.b);
    const svg = s("svg", { width: W, height: H, viewBox: `0 0 ${W} ${H}`, class: "trend", role: "img", "aria-label": `${o.label}: ${o.summary}` });
    if (o.band) svg.append(s("rect", { class: "trend-band", x: 0, width: W - M.r + 6, y: Y(o.band[1]), height: Math.max(1, Y(o.band[0]) - Y(o.band[1])), rx: 6 }));
    for (const v of niceTicks(lo, hi, H < 300 ? 3 : 5)) {
      svg.append(s("line", { class: "trend-grid", x1: 0, x2: W - M.r + 6, y1: Y(v), y2: Y(v) }), s("text", { class: "trend-ax", x: W, y: Y(v) + 4, "text-anchor": "end" }, (o.tick || o.fmt)(v)));
    }
    if (isNum(o.line)) svg.append(s("line", { class: "trend-goal", x1: 0, x2: W - M.r + 6, y1: Y(o.line), y2: Y(o.line) }));
    if (o.band || isNum(o.line)) svg.append(s("text", { class: "trend-goal-t", x: 8, y: Y(o.band ? o.band[1] : o.line) + (o.band ? 17 : -7) }, "your goal"));
    const every = Math.ceil((W < 600 ? 62 : 84) / step);
    data.forEach((d, i) => { if ((n - 1 - i) % every === 0) svg.append(s("text", { class: "trend-ax", x: X(i), y: H - 8, "text-anchor": "middle" }, shortDay(d.day))); });
    rule = s("rect", { class: "trend-col", y: M.t - 10, height: H - M.t - M.b + 16, width: Math.max(10, Math.min(step, 90)), rx: 8, visibility: "hidden" });
    svg.append(rule);
    const r = n > 40 ? 2.4 : W < 600 ? 2.8 : 3.8;
    dots = data.map((d, i) => {
      const g = s("g", { class: "trend-day" });
      if (!o.pct) d.pts.forEach((p, k) => g.append(s("circle", { cx: X(i) + nudge(k + 1) * Math.min(step * 0.62, 46), cy: Y(p.v), r })));
      svg.append(g);
      return g;
    });
    const line = s("path", { class: "trend-line", d: smooth(data.map((d, i) => [X(i), Y(d.v)])), pathLength: 1 });
    svg.append(line);
    if (n < 40) data.forEach((d, i) => svg.append(s("circle", { class: "trend-avg", cx: X(i), cy: Y(d.v), r: W < 600 ? 3.4 : 4.6 })));
    mark = s("circle", { class: "trend-mark", r: 9, visibility: "hidden" });
    svg.append(mark);
    if (first) svg.classList.add("fresh");
    first = false;
    wrap.replaceChildren(svg);
    show(cur);
  }
  function show(i) {
    cur = i;
    dots.forEach((g, k) => g.classList.toggle("on", k === i));
    for (const el of [rule, mark]) el.setAttribute("visibility", i < 0 ? "hidden" : "visible");
    if (i >= 0) {
      const d = data[i];
      rule.setAttribute("x", X(i) - rule.getAttribute("width") / 2);
      mark.setAttribute("cx", X(i)); mark.setAttribute("cy", Y(d.v));
      wrap.setAttribute("aria-valuenow", i + 1);
      wrap.setAttribute("aria-valuetext", `${fmtDay(d.day + "T12:00")}: ${o.fmt(d.v)}, ${d.pts.length} swing${d.pts.length === 1 ? "" : "s"}`);
    }
    wrap.classList.toggle("reading", i >= 0);
    if (o.onPoint) o.onPoint(i < 0 ? null : data[i]);
  }
  const at = (e) => { const x = e.clientX - wrap.getBoundingClientRect().left; let b = 0; data.forEach((_, i) => { if (Math.abs(X(i) - x) < Math.abs(X(b) - x)) b = i; }); return b; };
  const open = () => { if (cur >= 0) location.hash = `#/d/${data[cur].day}`; };
  let touch = false;
  wrap.addEventListener("pointerdown", (e) => { touch = e.pointerType !== "mouse"; if (touch) show(at(e)); });
  wrap.addEventListener("pointermove", (e) => { const i = at(e); if (i !== cur) show(i); });
  wrap.addEventListener("pointerleave", (e) => { if (e.pointerType === "mouse") show(-1); });
  wrap.addEventListener("click", () => { if (!touch) open(); });            // a finger reads the chart; the day's link is beside the number
  wrap.addEventListener("keydown", (e) => {
    const n = data.length, k = { ArrowLeft: cur < 0 ? n - 1 : Math.max(0, cur - 1), ArrowRight: cur < 0 ? n - 1 : Math.min(n - 1, cur + 1), Home: 0, End: n - 1, Escape: -1 }[e.key];
    if (k != null) { e.preventDefault(); show(k); } else if (e.key === "Enter") open();
  });
  wrap.addEventListener("blur", () => show(-1));
  const ro = new ResizeObserver(() => { if (!wrap.isConnected) return; if (Math.abs(wrap.clientWidth - W) > 2) draw(); });
  ro.observe(wrap);
  S.cleanup.push(() => ro.disconnect());
  draw();
  return wrap;
}

/** The days' averages as a small line. */
function miniTrend(data, band) {
  const W = 150, H = 40, v = data.map((d) => d.v), all = [...v, ...(band || [])];
  let lo = Math.min(...all), hi = Math.max(...all);
  if (hi - lo < 1e-6) { lo -= 1; hi += 1; }
  const X = (i) => 4 + (v.length > 1 ? (i / (v.length - 1)) * (W - 8) : (W - 8) / 2), Y = (y) => 5 + (1 - (y - lo) / (hi - lo)) * (H - 10);
  return s("svg", { viewBox: `0 0 ${W} ${H}`, class: "trend mini", "aria-hidden": "true", preserveAspectRatio: "none" },
    band ? s("rect", { class: "trend-band", x: 0, width: W, y: Y(band[1]), height: Y(band[0]) - Y(band[1]) }) : null,
    s("path", { class: "trend-line", d: v.length > 1 ? smooth(v.map((y, i) => [X(i), Y(y)])) : `M${X(0) - 6} ${Y(v[0])}h12` }));
}

/** The ellipse that holds most of a cloud of points (1.5 standard deviations each way, turned with the cloud). */
function cloud(p) {
  const mx = mean(p.map((q) => q[0])), my = mean(p.map((q) => q[1]));
  let a = 0, b = 0, c = 0;
  for (const [x, y] of p) { a += (x - mx) ** 2; b += (x - mx) * (y - my); c += (y - my) ** 2; }
  a /= p.length; b /= p.length; c /= p.length;
  const d = Math.sqrt(((a - c) / 2) ** 2 + b * b), k = 1.5;
  return { cx: mx, cy: my, rx: k * Math.sqrt((a + c) / 2 + d), ry: k * Math.sqrt(Math.max(0, (a + c) / 2 - d)), turn: (Math.atan2(2 * b, a - c) * 90) / Math.PI };
}

/**
 * patternPlot(sw, o) -> {el, now, then} or null. Face (left closed, right open, seen from above like the fan) against
 * club speed. o.recent: how many of the last practice days count as "lately". o.tol: the face goal, o.speed: the speed goal.
 */
function patternPlot(sw, o) {
  const p = sw.filter((x) => isNum(o.face(x)) && isNum(o.speedOf(x)));
  if (p.length < 6) return null;
  const last = new Set([...new Set(p.map((x) => x.day))].slice(-o.recent)), late = p.filter((x) => last.has(x.day)), early = p.filter((x) => !last.has(x.day));
  const W = 620, H = 470, M = { l: 14, r: 52, t: 14, b: 44 };
  const sp = p.map(o.speedOf), lo = Math.floor(Math.min(...sp, o.goal || Infinity) - 1.5), hi = Math.ceil(Math.max(...sp, o.goal || 0) + 1.5);
  const far = Math.min(15, Math.max(o.tol * 2, ...p.map((x) => Math.abs(o.face(x)))) * 1.06);
  const X = (f) => M.l + ((far - Math.max(-far, Math.min(far, f))) / (2 * far)) * (W - M.l - M.r), Y = (v) => M.t + (1 - (v - lo) / (hi - lo)) * (H - M.t - M.b);
  const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, role: "group", "aria-label": "Every swing's face direction and club speed" });
  svg.append(s("rect", { class: "trend-band", x: X(o.tol), width: X(-o.tol) - X(o.tol), y: M.t, height: H - M.t - M.b, rx: 6 }));
  for (const v of niceTicks(lo, hi, 5)) svg.append(s("line", { class: "trend-grid", x1: M.l, x2: W - M.r, y1: Y(v), y2: Y(v) }), s("text", { class: "trend-ax", x: W - 2, y: Y(v) + 4, "text-anchor": "end" }, f0(v)));
  if (o.goal) svg.append(s("line", { class: "trend-goal", x1: M.l, x2: W - M.r, y1: Y(o.goal), y2: Y(o.goal) }));
  svg.append(s("line", { class: "g-target", x1: X(0), x2: X(0), y1: M.t, y2: H - M.b }),
    s("text", { class: "trend-ax", x: M.l, y: H - 14 }, `${f0(far)}° closed`), s("text", { class: "trend-ax", x: X(0), y: H - 14, "text-anchor": "middle" }, "square"),
    s("text", { class: "trend-ax", x: W - M.r, y: H - 14, "text-anchor": "end" }, `${f0(far)}° open`));
  const ring = (list, cls) => {
    if (list.length < 5) return;
    const e = cloud(list.map((x) => [X(o.face(x)), Y(o.speedOf(x))]));
    svg.append(s("ellipse", { class: "pat-ring " + cls, cx: e.cx, cy: e.cy, rx: e.rx, ry: e.ry, transform: `rotate(${e.turn.toFixed(1)} ${e.cx.toFixed(1)} ${e.cy.toFixed(1)})` }));
  };
  ring(early, "then"); ring(late, "now");
  const tip = h("p", { class: "fan-tip", "aria-live": "polite" }), idle = "Point at a swing, or tap it to open its replay.";
  tip.textContent = idle;
  for (const x of [...early, ...late]) {
    const f = o.face(x), text = `${shortDay(x.day)}, ${dayName(x)}: ${f1(o.speedOf(x))} mph, face ${Math.abs(f) < 0.05 ? "square" : `${f1(Math.abs(f))}° ${f > 0 ? "closed" : "open"}`}`;
    const on = () => { tip.textContent = text; }, off = () => { tip.textContent = idle; };
    svg.append(s("a", { href: swingHref(x.session, x.swing), class: "pat" + (last.has(x.day) ? " now" : ""), "aria-label": text, onpointerenter: on, onpointerleave: off, onfocus: on, onblur: off, tabindex: last.has(x.day) ? 0 : -1 },
      s("circle", { class: "hit", cx: X(f), cy: Y(o.speedOf(x)), r: 12 }), s("circle", { class: "dot", cx: X(f), cy: Y(o.speedOf(x)), r: last.has(x.day) ? 6 : 4 })));
  }
  return { el: h("div", { class: "pattern" }, svg, tip), late, early };
}

export { bigTrend, miniTrend, patternPlot, perDay, smooth };
