// Progress (#/progress?club=&range=&m=): how one metric has moved over the practice days, for one club or all, against
// the goals. A big chart that's read by moving over it, the metrics as buttons under it, the best swings, the face and
// speed pattern of every swing, and (Standard) the practice days. Full: every Player metric gets a button.
import { h } from "../core/dom.js";
import { clock, clubName, f0, f1, f2, fmtDay, isNum, isoDay, mean, sg1, shortDay } from "../core/fmt.js";
import { route } from "../core/router.js";
import { getSettings } from "../core/settings.js";
import { S, dayName, swingHref } from "../core/state.js";
import { atLeast, detailSwitch, getDetail } from "../ui/detail.js";
import { emptyState } from "../ui/empty.js";
import { METRICS, evalMetric, onGoal, speedOf, tempoOf } from "../ui/goalrows.js";
import { openGoalsSheet } from "../ui/goalsform.js";
import { bigTrend, miniTrend, patternPlot, perDay } from "../ui/trend.js";
import { V2_CHECKED, isV2 } from "../ui/v2.js";

const clubKey = (c) => String(c || "").toLowerCase().replace(/\s+/g, "");
const RANGES = [["7", "7 days"], ["30", "30 days"], ["all", "All"]];
const faceOf = (x) => x.v2_face_deg;
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
const faceWords = (v) => (Math.abs(v) < 0.05 ? "square" : v > 0 ? "closed" : "open");

/** Where a v2 number is checked (V2_CHECKED); some metrics depend on the board. */
const keyOf = (m) => (typeof m.key === "function" ? m.key({ board: "v2" }) : m.key);

/** The metrics this selection has: value, how it's written, its goal, one sentence about it. */
function metricsFor(sw, g, level) {
  const v2 = sw.some(isV2), est = (k) => !V2_CHECKED[k], share = (n, d) => `${n} of ${d} (${d ? Math.round((n / d) * 100) : 0} %)`, out = [];
  const within = (k, list) => list.filter((x) => evalMetric(k, x, { goals: g, day: [] }).st === "good").length;
  if (v2) {
    const all = sw.map(speedOf).filter(isNum), goal = g.speed_target_mph || null;
    if (all.length) out.push({ k: "speed", name: "Club speed", get: speedOf, fmt: f1, tick: f0, unit: "mph", est: est("v2_speed_c_mps"), line: goal, better: 1,
      sum: `Average ${f1(mean(all))} mph, best ${f1(Math.max(...all))} mph${goal ? `. ${share(all.filter((v) => v >= goal).length, all.length)} reached your ${goal} mph goal` : ""}.` });
    const withF = sw.filter((x) => isNum(faceOf(x)));
    if (withF.length) out.push({ k: "face", name: "Face at impact", get: faceOf, fmt: (v) => f1(Math.abs(v)), tick: sg1, unit: "°", word: faceWords, est: est("v2_face_deg"), band: [-g.face_tol_deg, g.face_tol_deg],
      sum: `${share(within("face", withF), withF.length)} swings within ±${g.face_tol_deg}°. Up is closed, down is open.` });
  }
  const withT = sw.filter((x) => isNum(tempoOf(x)));
  if (withT.length) out.push({ k: "tempo", name: "Tempo", get: tempoOf, fmt: f2, tick: f1, unit: "to 1", est: v2 && est("v2_ratio_1ms"), band: [g.tempo_ratio * (1 - g.tempo_tol_pct / 100), g.tempo_ratio * (1 + g.tempo_tol_pct / 100)],
    sum: `${share(within("tempo", withT), withT.length)} swings within ${g.tempo_tol_pct} % of your ${g.tempo_ratio} to 1 goal.` });
  if (v2 && atLeast(level, "standard")) {
    const withB = sw.filter((x) => x.v2_ball === "yes" || x.v2_ball === "no");
    if (withB.length) out.push({ k: "strike", name: "Balls struck", get: (x) => (x.v2_ball === "yes" ? 100 : x.v2_ball === "no" ? 0 : null), fmt: f0, unit: "%", pct: true, est: est("v2_ball"),
      sum: `${withB.filter((x) => x.v2_ball === "yes").length} of ${plural(withB.length, "swing")} struck a ball. The rest were air swings.` });
  }
  if (atLeast(level, "full")) for (const k of ["backswing", "downswing", "peak", ...(v2 ? ["shaft_lean", "dyn_loft", "loft"] : [])]) {
    const m = METRICS[k], all = sw.map((x) => m.value(x)).filter(isNum);
    if (all.length) out.push({ k, name: m.name, get: (x) => m.value(x), fmt: m.fmt, unit: m.unit, est: v2 && !!keyOf(m) && est(keyOf(m)), sum: `From ${m.fmt(Math.min(...all))} to ${m.fmt(Math.max(...all))} ${m.unit}.` });
  }
  return out;
}

/** The first practice days against the last ones, in words. Needs four days, or it says nothing. */
function change(m, data) {
  if (data.length < 4) return "";
  const n = Math.max(1, Math.min(3, Math.floor(data.length / 3))), avg = (d) => mean(d.flatMap((x) => x.pts.map((p) => p.v)));
  const a = avg(data.slice(0, n)), b = avg(data.slice(-n)), since = `your first ${n === 1 ? "day" : `${n} days`}`;
  if (m.k === "face") { const s = (d) => { const v = d.flatMap((x) => x.pts.map((p) => Math.abs(p.v))); return mean(v); }, p = s(data.slice(0, n)), q = s(data.slice(-n));
    return `On average ${f1(q)}° off square lately, ${f1(p)}° in ${since}.`; }
  const d = b - a;
  return m.fmt(Math.abs(d)) === m.fmt(0) ? `About the same as ${since}.` : `${d > 0 ? "Up" : "Down"} ${m.fmt(Math.abs(d))}${m.unit === "to 1" ? "" : (m.unit === "°" || m.unit === "%" ? "" : " ") + m.unit} on ${since}.`;
}

/** The best swings of the selection, each a link to its replay. */
function bests(sw, g) {
  const out = [], pick = (get) => sw.filter((x) => isNum(get(x))).reduce((a, x) => (a && get(a) >= get(x) ? a : x), null);
  const fast = pick(speedOf), square = pick((x) => (isNum(faceOf(x)) ? -Math.abs(faceOf(x)) : null)), even = pick((x) => (isNum(tempoOf(x)) ? -Math.abs(tempoOf(x) / g.tempo_ratio - 1) : null));
  const card = (x, name, val, unit, e) => out.push(h("a", { class: "best", href: swingHref(x.session, x.swing) }, h("span", { class: "best-name" }, name, e ? h("span", { class: "est" }, "estimate") : null),
    h("span", { class: "best-val" }, h("b", null, val), h("i", null, unit)), h("span", { class: "best-where" }, `${dayName(x)}, ${shortDay(x.day)} at ${clock(x.time)}`, h("span", { "aria-hidden": "true" }, " →"))));
  if (fast) card(fast, "Fastest swing", f1(speedOf(fast)), "mph", !V2_CHECKED.v2_speed_c_mps);
  if (square) card(square, "Squarest face", f1(Math.abs(faceOf(square))), "° " + faceWords(faceOf(square)), !V2_CHECKED.v2_face_deg);
  if (even) card(even, "Closest to your tempo", f2(tempoOf(even)), "to 1", isV2(even) && !V2_CHECKED.v2_ratio_1ms);
  return out;
}

async function pageProgress(main, query) {
  const cleanup = S.cleanup, settings = await getSettings(), g = settings.goals, level = getDetail("progress");
  if (cleanup.gone) return;
  const clubs = new Map();
  for (const x of S.all) if (x.club && !clubs.has(clubKey(x.club))) clubs.set(clubKey(x.club), clubName(x.club));
  const club = query.get("club") || "", range = query.get("range") || "all";
  let metric = query.get("m") || "";
  const hashOf = (c, r) => { const q = new URLSearchParams(); if (c) q.set("club", c); if (r !== "all") q.set("range", r); if (metric) q.set("m", metric); return "#/progress" + (q.toString() ? "?" + q : ""); };
  const setQ = (c, r) => { location.hash = hashOf(c, r); };

  const cutoff = range === "all" ? "" : isoDay(new Date(Date.now() - (+range) * 864e5));
  const sw = S.all.filter((x) => (!club || clubKey(x.club) === club) && (!cutoff || x.day >= cutoff));
  const byDay = new Map();
  for (const x of sw) { if (!byDay.has(x.day)) byDay.set(x.day, []); byDay.get(x.day).push(x); }
  const days = [...byDay.entries()].sort((a, b) => a[0].localeCompare(b[0]));

  main.classList.add("page-wide");
  const clubSel = h("select", { "aria-label": "Club", onchange: () => setQ(clubSel.value, range) },
    h("option", { value: "" }, "All clubs"), [...clubs].map(([k, v]) => h("option", { value: k, selected: k === club }, v)));
  const rangeSeg = h("div", { class: "seg", role: "radiogroup", "aria-label": "Date range" },
    RANGES.map(([v, l]) => h("button", { class: v === range ? "on" : "", role: "radio", "aria-checked": v === range ? "true" : "false", onclick: () => setQ(club, v) }, l)));
  const top = h("div", { class: "scene-in" });
  main.append(h("section", { class: "scene prog-scene" }, top));
  top.append(h("div", { class: "scene-head" }, h("div", null, h("h1", null, "Progress"),
    h("p", { class: "scene-sub" }, `${plural(sw.length, "swing")} on ${plural(days.length, "practice day")}${club ? ` with the ${clubs.get(club) || club}` : ""}`)),
    h("div", { class: "row filters" }, clubSel, rangeSeg)));
  if (!days.length) { top.append(emptyState("No swings in this range", "Pick another club or a longer date range.", null)); return; }

  // the metric in use: its number, chart and sentence; the others are buttons under it
  const ms = metricsFor(sw, g, level).map((m) => ({ ...m, data: perDay(days, m.get) }));
  const num = h("b"), unit = h("i"), name = h("span", { class: "read-name" }), when = h("span", { class: "read-when" }), chartHost = h("div"), sum = h("p", { class: "trend-sum" });
  const tabs = h("div", { class: "metric-tabs", role: "radiogroup", "aria-label": "Metric", style: `--n:${ms.length}` });
  function choose(k) {
    const m = ms.find((x) => x.k === k) || ms[0];
    if (!m) return;
    const avg = mean(m.data.flatMap((d) => d.pts.map((p) => p.v)));
    const say = (v, text) => { num.textContent = m.fmt(v); unit.textContent = m.unit + (m.word ? " " + m.word(v) : ""); unit.classList.toggle("deg", m.unit === "°"); when.replaceChildren(text); };
    const idle = () => say(avg, `average of ${plural(m.data.reduce((a, d) => a + d.pts.length, 0), "swing")}`);
    name.replaceChildren(m.name, m.est ? h("span", { class: "est" }, "estimate") : "");
    chartHost.replaceChildren();
    const text = [change(m, m.data), m.sum].filter(Boolean).join(" ");
    chartHost.append(bigTrend({ data: m.data, label: `${m.name} on each practice day`, summary: text, fmt: m.fmt, tick: m.tick, band: m.band, line: m.line, pct: m.pct,
      onPoint: (d) => (d ? say(d.v, h("span", null, h("a", { href: `#/d/${d.day}` }, fmtDay(d.day + "T12:00")), `, ${m.pct ? "" : "average of "}${plural(d.pts.length, "swing")}`)) : idle()) }));
    idle();
    sum.textContent = text;
    [...tabs.children].forEach((b) => { const on = b.dataset.k === m.k; b.classList.toggle("on", on); b.setAttribute("aria-checked", on); });
  }
  for (const m of ms) {
    const all = m.data.flatMap((d) => d.pts.map((p) => p.v)), avg = mean(all);
    tabs.append(h("button", { "data-k": m.k, role: "radio", onclick: () => { metric = m.k === ms[0].k ? "" : m.k; history.replaceState(null, "", hashOf(club, range)); choose(m.k); } },
      h("span", { class: "tab-name" }, m.name), h("span", { class: "tab-val" }, h("b", null, m.fmt(avg)), ` ${m.unit}${m.word ? " " + m.word(avg) : ""}`), miniTrend(m.data, m.band)));
  }
  top.append(h("div", { class: "read" }, name, h("span", { class: "read-val" }, num, unit), when, sum), chartHost, tabs);
  choose(metric);

  // the best swings, and the pattern of all of them
  const best = bests(sw, g), v2 = sw.some(isV2);
  const recent = Math.min(3, Math.max(1, Math.floor(days.length / 3)));
  const pat = v2 && days.length > 1 ? patternPlot(sw, { face: faceOf, speedOf, tol: g.face_tol_deg, goal: g.speed_target_mph, recent }) : null;
  const off = (l) => f1(mean(l.map((x) => Math.abs(faceOf(x)))));
  main.append(h("section", { class: "band" }, h("div", { class: "band-in" },
    h("div", { class: "band-head" }, h("h2", { class: "band-title" }, club ? `Best with the ${clubs.get(club) || club}` : "Your best swings"),
      h("div", { class: "row" }, h("a", { class: "btn", href: "#/coach" }, "Coach"), h("a", { class: "btn", href: "#/compare" }, "Compare swings"), h("button", { onclick: openGoalsSheet }, "Edit goals"), detailSwitch("progress", () => route({ stay: true })))),
    h("div", { class: "bests" }, best))));
  if (pat) main.append(h("section", { class: "band day-band" }, h("div", { class: "band-in pat-in" },
    h("div", null, h("h2", { class: "band-title" }, "Your pattern"),
      h("p", { class: "muted" }, `Every swing by where the face pointed and how fast the club was. The shaded strip is your ±${g.face_tol_deg}° goal.`),
      pat.early.length >= 5 && pat.late.length >= 5 ? h("dl", { class: "pat-key" },
        h("div", { class: "now" }, h("dt", null, `Last ${recent === 1 ? "practice day" : `${recent} practice days`}`), h("dd", null, h("b", null, off(pat.late) + "°"), " off square on average")),
        h("div", { class: "then" }, h("dt", null, "Before that"), h("dd", null, h("b", null, off(pat.early) + "°"), " off square on average"))) : null,
      h("p", { class: "muted small" }, `Each ring holds about two thirds of its swings.${V2_CHECKED.v2_face_deg && V2_CHECKED.v2_speed_c_mps ? "" : " Face and speed are estimates until a launch monitor session checks them."}`)),
    pat.el)));

  if (atLeast(level, "standard")) {
    const tb = h("tbody");
    for (const [day, x] of [...days].reverse()) {
      const ctx = { goals: g, day: x }, t = x.map(tempoOf).filter(isNum), sp = x.map(speedOf).filter(isNum), n = x.filter((y) => isNum(tempoOf(y)) && onGoal(y, ctx)).length;
      tb.append(h("tr", { class: "click", onclick: () => { location.hash = `#/d/${day}`; } },
        h("td", null, h("a", { href: `#/d/${day}` }, h("b", null, fmtDay(day + "T12:00")))), h("td", { class: "r" }, x.length),
        h("td", null, h("span", { class: "share", style: `--v:${n / x.length}` }, h("i"), `${n} of ${x.length}`)),
        v2 ? h("td", { class: "r" }, sp.length ? f1(mean(sp)) : "–") : null, h("td", { class: "r" }, t.length ? f2(mean(t)) : "–")));
    }
    main.append(h("section", { class: "band" }, h("div", { class: "band-in" }, h("div", { class: "band-head" }, h("h2", { class: "band-title" }, "Practice days")),
      h("div", { class: "tbl-wrap" }, h("table", { class: "days-table" }, h("thead", null, h("tr", null, h("th", null, "Day"), h("th", { class: "r" }, "Swings"),
        h("th", null, "On goal"), v2 ? h("th", { class: "r" }, "Speed, mph") : null, h("th", { class: "r" }, "Tempo"))), tb)))));
  }
}

export { pageProgress };
