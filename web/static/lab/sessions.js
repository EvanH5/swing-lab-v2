// Lab · Sessions: every swing on one strip chart, the latest swings, the address at every arming, and every session file.
import { h, s } from "../core/dom.js";
import { clock, clubName, f0, f2, fmtDay, isNum, median, sg1 } from "../core/fmt.js";
import { S, swingFull } from "../core/state.js";
import { fold } from "../ui/card.js";
import { emptyState } from "../ui/empty.js";
import { swingsTable } from "../ui/tables.js";
import { addressScatter } from "../ui/views.js";
import { readings } from "./scope.js";
import { strip } from "./strip.js";

const mph = (x) => (isNum(x.v2_speed_c_mps) ? x.v2_speed_c_mps * 2.23694 : null);
const dot = (cls, x, w, y) => s("circle", { class: cls, cx: x + w / 2, cy: y, r: Math.min(3.2, Math.max(1.8, w / 3)) });
const bar = (cls, x, w, y0, y1) => s("rect", { class: cls, x: x + w * 0.16, width: w * 0.68, y: Math.min(y0, y1), height: Math.abs(y1 - y0) });

/** A lane of dots between lo and hi (values outside sit on the edge). */
function dots(name, height, get, lo, hi, scale, zero) {
  const at = (v) => 1 - (Math.max(lo, Math.min(hi, v)) - lo) / (hi - lo);
  return { name, height, scale: scale.map((v) => [at(v), zero === v ? "square" : (v > 0 && zero === 0 ? "+" : "") + v]), draw: (x, X, w, Y) => (isNum(get(x)) ? dot("sig", X, w, Y(at(get(x)))) : []) };
}

function swingLanes(all) {
  const v = all.map(mph).filter(isNum), lanes = [];
  if (v.length) {
    const lo = Math.floor(Math.min(...v) / 10) * 10, hi = Math.max(lo + 10, Math.ceil(Math.max(...v) / 10) * 10);
    lanes.push(dots("Club speed, mph, estimate", 64, mph, lo, hi, [lo, hi]));
    lanes.push(dots("Face at impact, °, + closed, estimate (ends at ±8)", 64, (x) => x.v2_face_deg, -8, 8, [-5, 0, 5], 0));
  }
  const most = Math.max(600, ...all.map((x) => x.backswing_ms).filter(isNum)), least = Math.max(300, ...all.map((x) => x.downswing_ms).filter(isNum)), mid = most / (most + least);
  lanes.push({ name: "Backswing up, downswing down, ms", height: 132, scale: [[mid, ""], [mid - 1000 / (most + least), most >= 1000 ? "1,000" : ""]].filter((x, i) => !i || x[1]),
    draw: (x, X, w, Y) => (isNum(x.tempo_ratio) ? [bar("back", X, w, Y(mid) - 1, Y(mid - x.backswing_ms / (most + least))), bar("down", X, w, Y(mid) + 1, Y(mid + x.downswing_ms / (most + least)))] : dot("miss", X, w, Y(mid))) });
  return lanes;
}

/** The session's swings as small bars, so a file's row shows what is in it. */
function miniBars(swings, most) {
  const n = Math.min(swings.length, 24), more = swings.length - n;
  const svg = s("svg", { class: "mini-bars", width: n * 7, height: 26, "aria-hidden": "true" }, swings.slice(0, n).map((x, i) => (isNum(x.tempo_ratio)
    ? [s("rect", { class: "back", x: i * 7, width: 5, y: 18 - (x.backswing_ms / most) * 18, height: (x.backswing_ms / most) * 18 }), s("rect", { class: "down", x: i * 7, width: 5, y: 19, height: Math.min(7, (x.downswing_ms / most) * 18) })]
    : s("rect", { class: "miss", x: i * 7, width: 5, y: 17, height: 2 }))));
  return more ? h("span", { class: "mini-more" }, svg, h("span", { class: "muted small" }, `+${more}`)) : svg;
}

async function pageSessions(main) {
  const all = S.all, days = new Set(all.map((x) => x.day)).size, files = [...S.sessions].reverse();
  main.append(h("div", { class: "page-head" }, h("div", null, h("h1", null, "Sessions"),
    h("p", { class: "lede" }, "Everything the club has logged. A session file is one connection to the club, so a practice day can have several."))));
  if (all.length) {
    const speed = median(all.map(mph)), ratio = median(all.map((x) => x.tempo_ratio));
    main.append(readings([["Swings", f0(all.length), null, `on ${days} day${days === 1 ? "" : "s"}`],
      isNum(speed) ? ["Median club speed", f0(speed), "mph", "estimate"] : null,
      isNum(ratio) ? ["Median tempo", f2(ratio), ": 1", "backswing to downswing"] : null,
      ["Filmed", f0(all.filter((x) => x.video).length), null, `of ${f0(all.length)}`]]),
    strip(all, { label: "Every swing, oldest first", lanes: swingLanes(all), read: (x) => [
      h("span", null, clubName(x.club) || ""), isNum(mph(x)) ? h("span", null, f0(mph(x)), " mph") : null, isNum(x.v2_face_deg) ? h("span", null, "face ", sg1(x.v2_face_deg), "°") : null,
      h("span", null, isNum(x.tempo_ratio) ? `${f0(x.backswing_ms)} / ${f0(x.downswing_ms)} ms, ${f2(x.tempo_ratio)} : 1` : "tempo not found")] }));
    const recent = all.slice(-8).reverse();
    main.append(h("div", { class: "card" }, h("div", { class: "card-head" }, h("h2", null, "Latest swings"),
      h("a", { href: "#/compare?k=" + recent.slice(0, 5).map((x) => x.session + ":" + x.swing).join(",") }, "Compare the last 5")),
      swingsTable(recent, { showDay: true })));
    const pts = all.filter((x) => x.address);
    if (pts.length > 1) main.append(fold("Address at every arming", "loft and roll of the head at setup, every swing",
      () => h("div", null, addressScatter(pts, null, { width: 760, height: 260, noLabels: true, label: (x) => swingFull(x.session, x.swing) }),
        h("p", { class: "muted small", style: "margin:6px 0 0" }, "Click a dot to open the swing."))));
  }
  if (!files.length) { main.append(emptyState("No sessions yet", "Record one and it appears here.", "Record a session", "#/lab/record")); return; }
  const has = { statics: files.some((p) => p.n_statics), version: files.some((p) => p.version), notes: files.some((p) => p.notes) };   // columns with nothing in them are left out
  main.append(fold("Session files", `${files.length} in data/raw/`, () => {
    const by = new Map(), tb = h("tbody"), most = Math.max(1, ...all.map((x) => x.backswing_ms).filter(isNum));
    for (const x of [...all, ...S.tests]) by.set(x.session, [...(by.get(x.session) || []), x]);
    for (const p of files) tb.append(h("tr", { class: "click", onclick: () => { location.hash = `#/s/${p.name}`; } },
      h("td", null, h("a", { class: "file", href: `#/s/${p.name}`, onclick: (e) => e.stopPropagation() }, p.name)), h("td", { class: "muted" }, fmtDay((p.start || p.name).slice(0, 10) + "T12:00"), " ", clock(p.start)),
      h("td", null, clubName(p.club)), h("td", { class: "r" }, p.n_swings || 0), h("td", null, miniBars(by.get(p.name) || [], most)),
      has.statics ? h("td", { class: "r" }, p.n_statics || "") : null, has.version ? h("td", { class: "muted small" }, p.version || "") : null, has.notes ? h("td", { class: "muted small" }, p.notes || "") : null));
    return h("div", { class: "tbl-wrap" }, h("table", null, h("thead", null, h("tr", null, h("th", null, "Session file"), h("th", null, "Started"),
      h("th", null, "Club"), h("th", { class: "r" }, "Swings"), h("th", null, "Back and down"), has.statics ? h("th", { class: "r" }, "Static tests") : null, has.version ? h("th", null, "Version") : null, has.notes ? h("th", null, "Notes") : null)), tb));
  }, { open: true }));
}

export { pageSessions };
