// The Lab's strip chart: every swing as one column, in the order they were hit, with several lanes under each other that
// share those columns (as a chart recorder or race telemetry does). Point at it to read a swing, click to open it.
import { h, s } from "../core/dom.js";
import { S, swingFull } from "../core/state.js";
import { shortDay } from "../core/fmt.js";
import { labSwingHref } from "./swing.js";

const LABEL = 22, GAP = 14, FOOT = 26, MIN = 5, SCALE = 50;           // px: a lane's label, the space under it, the day row, a column, the scale's margin

/**
 * strip(swings, { lanes, read, label, href })
 * lanes: [{ name, height, scale: [[value 0..1 from the top, text]], draw(swing, x, width, Y) -> svg nodes }], Y(0..1) = px
 * read(swing) -> what the line under the chart says about it. Shows the newest swings that fit.
 */
function strip(swings, { lanes, read, label, href = (x) => labSwingHref(x.session, x.swing) }) {
  const box = h("div", { class: "strip-plot", tabindex: "0", role: "group", "aria-label": `${label}. Arrow keys move, Enter opens the swing.` });
  const line = h("div", { class: "strip-read", "aria-live": "off" });
  const note = h("span", { class: "strip-note" });
  let W = 0, P = 0, shown = [], w = 1, at = null, mark = null, H = 0;
  const X = (i) => i * w;

  function draw() {
    const kept = at == null ? null : shown[at];
    W = box.clientWidth || 800; P = Math.max(60, W - SCALE);
    shown = swings.slice(-Math.max(1, Math.floor(P / MIN)));
    w = Math.min(22, P / shown.length);
    H = lanes.reduce((a, l) => a + LABEL + l.height + GAP, 0) + FOOT;
    const svg = s("svg", { width: W, height: H, viewBox: `0 0 ${W} ${H}`, "aria-hidden": "true" });
    // a hairline and a date where a new practice day starts
    let last = -99;
    shown.forEach((x, i) => {
      if (i && x.day === shown[i - 1].day) return;
      if (i) svg.append(s("line", { class: "strip-day", x1: X(i), x2: X(i), y1: 0, y2: H - FOOT }));
      if (X(i) - last > 52 && X(i) < P) { svg.append(s("text", { class: "strip-date", x: X(i) + 1, y: H - 8 }, shortDay(x.day))); last = X(i); }
    });
    mark = s("rect", { class: "strip-mark", y: 0, width: w, height: H - FOOT, x: -99 });
    svg.append(mark);
    let y = 0;
    for (const l of lanes) {
      const top = y + LABEL, Y = (v) => top + v * l.height;
      for (const [v, text] of l.scale || []) {
        svg.append(s("line", { class: "strip-grid", x1: 0, x2: P, y1: Y(v), y2: Y(v) }));
        if (text) svg.append(s("text", { class: "strip-tick", x: P + 8, y: Y(v) + 4 }, text));
      }
      shown.forEach((x, i) => svg.append(...[l.draw(x, X(i), w, Y)].flat().filter(Boolean)));
      svg.append(s("text", { class: "strip-name", x: 0, y: y + 14 }, l.name));
      y = top + l.height + GAP;
    }
    box.replaceChildren(svg);
    note.textContent = shown.length < swings.length ? `Newest ${shown.length} of ${swings.length} swings` : `${swings.length} swings, oldest first`;
    const i = kept ? shown.indexOf(kept) : -1;            // a resize keeps the swing being read, if it still fits
    at = null;
    show(i < 0 ? shown.length - 1 : i, i >= 0);
  }
  function show(i, on = true) {
    const x = shown[i];
    if (!x) return;
    if (on) at = i;
    mark.setAttribute("x", X(i));
    line.replaceChildren(h("b", null, swingFull(x.session, x.swing)), ...[read(x)].flat().filter(Boolean), h("a", { href: href(x) }, "Open swing"));
  }
  const under = (e) => Math.max(0, Math.min(shown.length - 1, Math.floor((e.clientX - box.getBoundingClientRect().left) / w)));
  let touch = false;
  box.addEventListener("pointerdown", (e) => { touch = e.pointerType !== "mouse"; show(under(e)); });
  box.addEventListener("pointermove", (e) => { line.setAttribute("aria-live", "off"); show(under(e)); });
  box.addEventListener("click", (e) => { if (!touch) location.hash = href(shown[under(e)]); });       // a finger reads first; the link opens
  box.addEventListener("keydown", (e) => {
    if (e.metaKey || e.ctrlKey || e.altKey) return;                    // the browser's own shortcuts
    line.setAttribute("aria-live", "polite");
    const step = { ArrowLeft: -1, ArrowRight: 1, Home: -1e6, End: 1e6 }[e.key], now = at == null ? shown.length - 1 : at;
    if (step) { e.preventDefault(); show(Math.max(0, Math.min(shown.length - 1, now + step))); }
    else if (e.key === "Enter") location.hash = href(shown[now]);
  });
  const ro = new ResizeObserver(() => { if (Math.abs((box.clientWidth || 0) - W) > 2) draw(); });
  ro.observe(box);
  S.cleanup.push(() => ro.disconnect());
  draw();
  return h("div", { class: "scope strip-chart" }, box, h("div", { class: "strip-foot" }, line, note));
}

export { strip };
