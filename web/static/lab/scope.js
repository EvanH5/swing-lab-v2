// The Lab's dark screen: a signal on a grid with its numbers beside it, and the drawing of the board.
import { getProfile, getV2Raw } from "../core/data.js";
import { h, s } from "../core/dom.js";
import { f0, isNum } from "../core/fmt.js";
import { makeChart, peakOf } from "../ui/chart.js";
import { swingChartCfg } from "../ui/player.js";
import { isV2 } from "../ui/v2.js";

/** The curve of one swing on a screen; caption says what it is. null when its file can't be read. */
async function swingScope(sw, caption, height = 260) {
  let pts = [], ev = sw, at = "peak";                  // the 5 ms profile only has the peak; the 1 ms events have impact
  if (isV2(sw)) {
    const d = await getV2Raw(sw.session, sw.swing).catch(() => null);
    if (d && d.available && isNum(d.events.impact)) {
      pts = d.points.map((r) => [r[0], r[4]]); at = "impact";
      ev = { ...sw, tempo_start_ms: d.events.takeaway, tempo_top_ms: d.events.top, tempo_peak_ms: d.events.impact };
    }
  }
  if (!pts.length) pts = await getProfile(sw.session, sw.swing).catch(() => []);
  if (!pts || !pts.length) return null;
  const peak = peakOf(ev, pts), host = h("div", { class: "scope sweep" }, h("div", { class: "scope-cap" }, caption));
  const cfg = swingChartCfg(ev, pts, { height, peakLabel: at, xLabel: `ms from ${at}` });
  if (isNum(ev.tempo_start_ms)) cfg.x[0] = Math.max(cfg.x[0], ev.tempo_start_ms - peak - 350);
  makeChart(host, cfg);
  return host;
}

/** A screen with nothing on it yet: a flat line and what makes a signal appear. */
function quietScope(title, text, action) {
  return h("div", { class: "scope quiet" },
    s("svg", { viewBox: "0 0 1000 120", preserveAspectRatio: "none", "aria-hidden": "true" }, s("path", { d: "M0 60H1000", "vector-effect": "non-scaling-stroke" })),
    h("div", null, h("h2", null, title), text ? h("p", null, text) : null, action || null));
}

// ---------------------------------------------------------------- the electronics, as they are wired
const PARTS = { usb: "USB-C", chip: "Processor", flash: "Swing storage", radio: "Bluetooth", sensor: "Motion sensor", led: "Light", button: "Button", battery: "Battery" };
/** The board with the parts a test looks at lit up. A sketch of what connects to what, not a drawing to scale. */
function boardDrawing(lit) {
  const on = (k) => (lit.includes(k) ? " lit" : "");
  const part = (k, x, y, w, hh, tx = x + w / 2, ty = y + hh / 2 + 4, anchor = "middle") => s("g", { class: "bd-part" + on(k) },
    s("rect", { x, y, width: w, height: hh, rx: 3 }), s("text", { x: tx, y: ty, "text-anchor": anchor }, PARTS[k]));
  const wire = (d, ...ends) => s("path", { class: "bd-wire" + (ends.some((k) => lit.includes(k)) ? " lit" : ""), d });
  const pads = [];
  for (let i = 0; i < 7; i++) for (const y of [27, 163]) pads.push(s("circle", { class: "bd-pad", cx: 82 + i * 32, cy: y, r: 3.4 }));
  return h("figure", { class: "board-drawing" }, s("svg", { viewBox: "0 0 600 190", role: "img", "aria-label": "The electronics. This test looks at: " + lit.map((k) => PARTS[k]).join(", ") },
    wire("M306 60H372", "sensor"), wire("M306 76H372", "sensor"), wire("M306 92H372", "sensor"),
    wire("M274 163V178H400V156", "battery"), wire("M242 163V184H416V156", "battery"), wire("M306 120H330V34H520V56", "button"),
    s("rect", { class: "bd-pcb", x: 40, y: 16, width: 266, height: 158, rx: 9 }), ...pads,
    part("usb", 18, 66, 62, 58), part("chip", 100, 58, 92, 76), part("flash", 204, 44, 90, 34), part("radio", 204, 88, 90, 30), part("led", 204, 128, 52, 22),
    part("sensor", 372, 46, 108, 62), part("battery", 372, 122, 200, 34), part("button", 506, 56, 66, 44)),
    h("figcaption", null, "How the parts connect, not to scale. The lit ones are what this test checks."));
}

/** Errors against a goal: one dot per swing on a line, the goal window shaded. rows: [{ name, unit, goal, points: [[value, title, href]] }] */
function errorScope(rows) {
  return h("div", { class: "scope errs" }, rows.map((r) => {
    const top = Math.max(r.goal * 2, ...r.points.map((p) => Math.abs(p[0]))) * 1.08, X = (v) => 50 + (v / top) * 50;
    const inside = r.points.filter((p) => Math.abs(p[0]) <= r.goal).length;
    return h("div", { class: "err" }, h("div", { class: "err-name" }, h("b", null, r.name), h("span", null, `${inside} of ${r.points.length} inside ±${r.goal}${r.unit}`)),
      h("div", { class: "err-line" }, h("i", { class: "err-goal", style: `left:${X(-r.goal)}%;right:${100 - X(r.goal)}%` }), h("i", { class: "err-zero" }),
        r.points.map((p) => h("a", { class: Math.abs(p[0]) <= r.goal ? "" : "out", style: `left:${X(p[0])}%`, href: p[2], title: p[1], "aria-label": p[1] }))),
      h("div", { class: "err-ends" }, h("span", null, `−${f0(top)}${r.unit}`), h("span", null, "same as the video"), h("span", null, `+${f0(top)}${r.unit}`)));
  }));
}

/** Numbers side by side: [[label, value, unit, note]]. */
const readings = (list) => h("dl", { class: "readings" }, list.filter(Boolean).map(([k, v, unit, note]) => h("div", null,
  h("dt", null, k), h("dd", null, v, unit ? h("small", null, unit) : null), note ? h("dd", { class: "nt" }, note) : null)));

export { boardDrawing, errorScope, quietScope, readings, swingScope };
