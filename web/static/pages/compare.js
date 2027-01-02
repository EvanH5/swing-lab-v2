// Compare (#/compare?k=<session>:<n>,…&align=&norm=): two swings overlaid in 3D and played together, with their
// differences drawn; then up to eight swings' rotation curves lined up, their numbers, and the picker. The first two
// picked are A and B. With nothing in the address it opens on the latest swing against the best one with that club.
import { api } from "../core/api.js";
import { curvePoints, getProfile, getV2Raw } from "../core/data.js";
import { h } from "../core/dom.js";
import { clubName, f0, f1, f2, fmtDay, isNum, peakRate, sg1 } from "../core/fmt.js";
import { S, dayName, swingHref } from "../core/state.js";
import { lsGet, lsSet, showTests } from "../core/prefs.js";
import { getSettings } from "../core/settings.js";
import { legend, slimTable } from "../ui/card.js";
import { PALETTE, makeChart, peakOf } from "../ui/chart.js";
import { evalMetric, onGoal, speedOf, tempoOf } from "../ui/goalrows.js";
import { jumps, seg, thinCurve } from "../ui/media.js";
import { Player } from "../ui/player.js";
import { V2_CHECKED, boardBadge, isV2, setupLoft, setupSide } from "../ui/v2.js";

const MOST = 8, EVENT = { peak: "impact", top: "top", takeaway: "takeaway" };
const PAIR = { light: ["#e8482c", "#2456b8"], dark: ["#f0b93a", "#8fb4ea"] };       // A and B on the photographs
const keyOf = (x) => x.session + ":" + x.swing;
const longName = (x) => `${fmtDay(x.day + "T12:00")}, ${dayName(x).toLowerCase()}`;

/** What differs: each number of A and B on a strip of every swing made with those clubs, so a gap reads as big or small for you. */
function differences(a, b, goals, all) {
  const day = (x) => all.filter((y) => y.day === x.day), ev = (k, x) => evalMetric(k, x, { goals, day: day(x) }), pool = all.filter((x) => !x.test && isV2(x) === isV2(a) && (x.club === a.club || x.club === b.club));
  const rows = [
    ["speed", "Club speed", "mph", f1, (d) => `${f1(Math.abs(d))} mph ${d > 0 ? "faster" : "slower"}`, "v2_speed_c_mps"],
    ["face", "Face at impact", "°, + is closed", sg1, (d, p, q) => { const e = Math.abs(p) - Math.abs(q); return Math.abs(e) < 0.05 ? "just as square" : `${f1(Math.abs(e))}° ${e < 0 ? "squarer" : "further off square"}`; }, "v2_face_deg"],
    ["tempo", "Tempo", "to 1", f2, (d) => `${f2(Math.abs(d))} ${d > 0 ? "higher" : "lower"}`, "v2_ratio_1ms"],
    ["backswing", "Backswing", "ms", f0, (d) => `${f0(Math.abs(d))} ms ${d > 0 ? "longer" : "shorter"}`, "v2_backswing_1ms"],
    ["downswing", "Downswing", "ms", f0, (d) => `${f0(Math.abs(d))} ms ${d > 0 ? "longer" : "shorter"}`, "v2_backswing_1ms"],
  ].map(([k, name, unit, fmt, say, key]) => {
    const p = ev(k, a), q = ev(k, b);
    if (!isNum(p.v) || !isNum(q.v)) return null;
    const vs = pool.map(p.m.value).filter(isNum).sort((x, y) => x - y), cut = (u) => vs[Math.round(u * (vs.length - 1))];      // a freak swing doesn't squeeze the strip
    let lo = Math.min(p.v, q.v, vs.length ? cut(0.02) : p.v), hi = Math.max(p.v, q.v, vs.length ? cut(0.98) : q.v);
    if (k === "face") { hi = Math.max(-lo, hi, goals.face_tol_deg * 1.3); lo = -hi; }
    const pad = (hi - lo) * 0.04 || 1, at = (v) => `${(((v - lo + pad) / (hi - lo + 2 * pad)) * 100).toFixed(2)}%`;
    const tol = k === "face" ? [-goals.face_tol_deg, goals.face_tol_deg] : k === "tempo" ? [1 - goals.tempo_tol_pct / 100, 1 + goals.tempo_tol_pct / 100].map((u) => u * goals.tempo_ratio) : null;
    const clip = (v) => Math.max(lo - pad, Math.min(hi + pad, v));
    const guess = key && !V2_CHECKED[key] && (isV2(a) || isV2(b));
    return h("div", { class: "duel" }, h("b", { class: "duel-a" }, fmt(p.v)),
      h("div", { class: "duel-mid" }, h("p", null, h("b", null, name), h("small", null, ` ${unit}${guess ? ", estimate" : ""}`), h("span", null, fmt(p.v) === fmt(q.v) ? "the same" : "A is " + say(p.v - q.v, p.v, q.v))),
        h("div", { class: "strip", "aria-hidden": "true" }, tol && tol[0] < hi && tol[1] > lo ? h("i", { class: "goal", style: `left:${at(clip(tol[0]))};right:calc(100% - ${at(clip(tol[1]))})`, title: "your goal" }) : null,
          vs.filter((v) => v >= lo && v <= hi).map((v) => h("i", { class: "all", style: `left:${at(v)}` })),
          h("i", { class: "gap", style: `left:${at(Math.min(p.v, q.v))};right:calc(100% - ${at(Math.max(p.v, q.v))})` }), h("i", { class: "dot a", style: `left:${at(p.v)}` }, "A"), h("i", { class: "dot b", style: `left:${at(q.v)}` }, "B"))),
      h("b", { class: "duel-b" }, fmt(q.v)));
  }).filter(Boolean);
  if (a.v2_ball && b.v2_ball && a.v2_ball !== b.v2_ball) rows.push(h("p", { class: "muted duel-note" }, `${a.v2_ball === "yes" ? "A struck a ball" : a.v2_ball === "no" ? "A was an air swing" : "A's strike wasn't detected"}, ${b.v2_ball === "yes" ? "B struck a ball" : b.v2_ball === "no" ? "B was an air swing" : "B's strike wasn't detected"}.`));
  return h("div", { class: "duels" }, rows);
}

async function pageCompare(main, query) {
  const page = S.cleanup;
  const [got, settings] = await Promise.all([api("/api/swings"), getSettings()]);
  if (page.gone) return;
  const all = got.swings.filter((x) => showTests() || !x.test).map((x) => ({ ...x, day: x.day || x.session.slice(0, 10) }));   // bench tests only when Swings shows them
  const goals = settings.goals, find = (k) => all.find((x) => keyOf(x) === k), canShow = (x) => x.board === "v2" && !!x.raw_file;
  let sel = (query.get("k") || "").split(",").filter((k) => k && find(k)).slice(0, MOST);
  let align = EVENT[query.get("align")] ? query.get("align") : "peak", norm = query.get("norm") === "1";
  const real = all.filter((x) => !x.test);
  if (!query.get("k") && real.length > 1) {
    const last = [...real].reverse().find(canShow) || real[real.length - 1], off = (x) => Math.abs((tempoOf(x) || 0) / goals.tempo_ratio - 1);
    const same = real.filter((x) => x !== last && x.club === last.club && isV2(x) === isV2(last)), on = same.filter((x) => isNum(tempoOf(x)) && onGoal(x, { goals, day: same }));
    const best = (on.length ? on : same).sort((p, q) => (speedOf(q) || 0) - (speedOf(p) || 0) || off(p) - off(q))[0];
    sel = [last, best].filter(Boolean).map(keyOf);
  }
  main.classList.add("page-wide", "cmp");
  const stage = h("section", { class: "scene cmp-scene" }), diffs = h("div", { class: "band-in" }), diffBand = h("section", { class: "band" }, diffs), chartCard = h("div", { class: "card" }), tableCard = h("div", { class: "card" }), picker = h("div", { class: "band-in" });
  const curves = h("section", { class: "band cmp-curves" }, h("div", { class: "band-in" }, chartCard, tableCard));
  main.append(stage, diffBand, curves, h("section", { class: "band", id: "pick" }, picker));

  const setHash = () => {
    const q = new URLSearchParams();
    if (sel.length) q.set("k", sel.join(","));
    if (align !== "peak") q.set("align", align);
    if (norm) q.set("norm", "1");
    history.replaceState(null, "", "#/compare" + (q.toString() ? "?" + q.toString().replace(/%3A/g, ":").replace(/%2C/g, ",") : ""));
  };
  const color = (k) => PALETTE[sel.indexOf(k) % PALETTE.length];

  // ---- the stage: A and B in one place. Its own cleanup list, since another pair rebuilds only this
  let own = [], turn = 0;
  const clear = () => { for (const f of own.splice(0)) f(); };
  page.push(() => { turn++; clear(); });
  const curveOf = async (x) => {
    if (canShow(x)) {
      const raw = await getV2Raw(x.session, x.swing);
      if (raw.available) return { sw: { ...x, tempo_start_ms: raw.events.takeaway, tempo_top_ms: raw.events.top, tempo_peak_ms: raw.events.impact }, pts: curvePoints(raw), exact: true };
    }
    return { sw: x, pts: await getProfile(x.session, x.swing), exact: false };
  };
  // both line-up controls: the stage keeps its scene, camera and moment
  let relined = () => {};
  const setAlign = (v) => { align = v; setHash(); relined(); drawChart(); };
  async function drawStage() {
    clear();
    relined = () => {};
    const me = ++turn, mine = own = [], [a, b] = sel.map(find);
    const slot = (x, l) => h("div", { class: "slot slot-" + l.toLowerCase() }, h("i", null, l), x
      ? h("a", { href: swingHref(x.session, x.swing) }, h("b", null, longName(x)), h("span", null, [clubName(x.club), isNum(speedOf(x)) ? `${f1(speedOf(x))} mph${V2_CHECKED.v2_speed_c_mps ? "" : " (est)"}` : null, isNum(tempoOf(x)) ? `${f2(tempoOf(x))} to 1` : null].filter(Boolean).join(" · ")))
      : h("span", { class: "muted" }, "Pick a swing below"));
    const jump = h("button", { onclick: () => picker.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" }) }, "Pick swings");
    const swap = h("button", { class: "swap", title: "Swap A and B", "aria-label": "Swap A and B", disabled: !b, onclick: () => { [sel[0], sel[1]] = [sel[1], sel[0]]; changed(); } }, "⇄");
    const inside = h("div", { class: "scene-in" }, h("div", { class: "scene-head" }, h("h1", null, "Compare"), jump), h("div", { class: "slots" }, slot(a, "A"), swap, slot(b, "B")));
    const old = stage.querySelector(".cmp-view");
    if (old) stage.style.minHeight = stage.offsetHeight + "px";                       // no jump while the next pair loads
    stage.replaceChildren(inside);
    diffBand.hidden = !(a && b);
    if (!a || !b) { stage.style.minHeight = ""; return; }
    diffs.replaceChildren(h("h2", { class: "band-title" }, "What's different"), h("p", { class: "muted" }, "Each thin mark is one of your swings with the same club. The shaded part is your goal."), differences(a, b, goals, all));
    const [ca, cb] = await Promise.all([curveOf(a), curveOf(b)]);
    if (me !== turn || !ca.pts.length || !cb.pts.length) { if (me === turn) stage.style.minHeight = ""; return; }
    const evOf = (c) => ({ takeaway: c.sw.tempo_start_ms, top: c.sw.tempo_top_ms, impact: peakOf(c.sw, c.pts) }), ea = evOf(ca), eb = evOf(cb);
    const off = () => { const k = EVENT[align]; return isNum(ea[k]) && isNum(eb[k]) ? eb[k] - ea[k] : eb.impact - ea.impact; };
    const player = new Player({ pts: ca.pts, sw: ca.sw, video: null, pick: null, frameTimes: null, onTime: null });
    player.stepMs = ca.exact ? 1 : 5;
    player.setSpeed(0.5);
    player.pace = (t) => (slow && isNum(ea.impact) ? Math.min(1, 0.07 + 1.93 * Math.min(1, Math.max(0, (Math.abs(t - ea.impact) - 14) / 400))) : 1);
    mine.push(() => player.destroy());
    let slow = lsGet("swinglab_slow") !== "0", touched = false, replay = null, cam = "face-on";
    const slowBtn = h("button", { class: "slow-btn", "aria-pressed": String(slow), onclick: () => { slow = !slow; lsSet("swinglab_slow", slow ? null : "0"); slowBtn.setAttribute("aria-pressed", slow); } }, "Slow at impact");
    const play = h("button", { class: "media-play", "aria-label": "Play both", title: "Play / pause (space)", onclick: () => player.toggle() }, h("span", { class: "ico-play" }));
    mine.push(player.onPlayState((on) => { play.classList.toggle("on", on); play.setAttribute("aria-label", on ? "Pause" : "Play both"); }));
    const curve = thinCurve(ca.pts, ea, player, mine, { pts: cb.pts, off, colors: ["--c1", "--c2"] });
    const lined = seg([["peak", "Impact"], ["top", "Top"], ["takeaway", "Takeaway"]], align, setAlign, "Line the swings up at");
    relined = () => { if (replay) replay.lineUp(EVENT[align]); player.seek(player.t); for (const b of lined.children) { const on = b.dataset.v === align; b.classList.toggle("on", on); b.setAttribute("aria-checked", on); } };
    const pane = h("div", { class: "cmp-view" }), cams = h("div", { class: "replay-bar" }), note = h("p", { class: "media-caption" });
    const both = canShow(a) && canShow(b);
    inside.append(...[both ? pane : null, h("div", { class: "transport" }, play, h("div", { class: "curve" }, curve, jumps(player, ea, false, (t) => { player.pause(); player.seek(t); }, mine)), slowBtn),
      h("div", { class: "replay-tools" }, both ? cams : null, h("div", { class: "lined" }, h("span", null, "Line up at"), lined)), note].filter(Boolean));
    inside.addEventListener("pointerdown", () => { touched = true; });
    const key = (e) => {
      touched = true;
      if (e.target.closest("input,textarea,select,button,a,summary")) return;
      if (e.key === " ") { e.preventDefault(); player.toggle(); } else if (e.key === "ArrowLeft" || e.key === "ArrowRight") { e.preventDefault(); player.step(e.key === "ArrowLeft" ? -1 : 1); }
    };
    document.addEventListener("keydown", key);
    mine.push(() => document.removeEventListener("keydown", key));
    stage.style.minHeight = "";
    note.textContent = both ? "Both clubs' rotation is measured, but their place drifts (at a hit it is brought back to the ball, without one it is a few inches off), so how far apart the two paths are is approximate." : "Only v2 swings with a raw capture can be drawn in 3D, so these two play as curves.";
    if (!both) return;
    pane.append(h("div", { class: "media-empty" }, "Loading both swings…"));
    let building = 0;
    async function build() {
      const now = ++building, stale = () => me !== turn || now !== building;
      const look = document.documentElement.dataset.theme, [A, B] = PAIR[look] || PAIR.dark;
      let r = null;
      try {
        const [oa, ob] = await Promise.all([a, b].map((x) => api(`/api/v2orient/${encodeURIComponent(x.session)}/${x.swing}`)));
        if (!oa.available || !ob.available) throw new Error("no raw swing saved for one of them");
        const { makeReplay3D } = await import("../replay/replay3d.js");
        if (stale()) return;
        r = await makeReplay3D({ ...oa, after: null }, { events: oa.events, t: player.t, color: A });
        if (stale()) { r.dispose(); return; }
        r.setGhost(ob, B); r.setAddress(false); r.preset(cam);
      } catch (e) {
        if (r) r.dispose();
        if (!stale()) pane.replaceChildren(h("div", { class: "media-empty" }, `3D view unavailable (${e.message}).`));
        return;
      }
      if (replay) replay.dispose();
      replay = r;
      pane.replaceChildren(r.el);
      cams.replaceChildren(seg([["face-on", "Face-on"], ["down-the-line", "Down the line"], ["top", "Above"], ["impact:above", "Impact"]], cam, (v) => {
        cam = v;
        if (v.startsWith("impact")) { player.pause(); player.seek(ea.impact); }
        replay.preset(v);
      }, "Camera"));
      relined();
    }
    mine.push(player.on((t) => { if (replay) replay.draw(t); }));
    window.addEventListener("themechange", build);                 // the two lines' colors belong to the look
    mine.push(() => { window.removeEventListener("themechange", build); if (replay) replay.dispose(); });
    await build();
    if (me === turn && replay && !touched) player.seek(Math.min(player.t1, ea.impact + 160));          // both paths, drawn
  }

  // ---- the picker: a row per day, a button per swing
  const shown = { days: 8 };
  function drawPicker() {
    const days = new Map();
    for (const x of all) { if (!days.has(x.day)) days.set(x.day, []); days.get(x.day).push(x); }
    const order = [...days.keys()].sort().reverse(), deep = Math.max(shown.days, ...sel.map((k) => order.indexOf(find(k).day) + 1));
    picker.replaceChildren(h("div", { class: "band-head" }, h("div", null, h("h2", { class: "band-title" }, "Pick swings"), h("p", { class: "muted" }, `Up to ${MOST}. The first two are A and B in the picture; every one is in the curves.`)),
      h("button", { disabled: !sel.length, onclick: () => { sel = []; changed(); } }, "Clear")),
    h("div", { class: "pick" }, order.slice(0, deep).map((d) => h("div", { class: "pick-day" }, h("span", { class: "pick-date" }, fmtDay(d + "T12:00")), h("div", { class: "pick-swings" }, days.get(d).map((x) => {
      const k = keyOf(x), at = sel.indexOf(k), num = isNum(speedOf(x)) ? `${f0(speedOf(x))}` : isNum(tempoOf(x)) ? f1(tempoOf(x)) : "–";
      return h("button", { class: "pick-one" + (at >= 0 ? " on" : ""), "data-k": k, "aria-pressed": String(at >= 0), disabled: at < 0 && sel.length >= MOST, style: at >= 0 ? `--mine:${color(k)}` : null,
        title: `${dayName(x)}, ${clubName(x.club)}`, "aria-label": `${longName(x)}, ${clubName(x.club)}, ${isNum(speedOf(x)) ? `${num} mph` : `tempo ${num}`}`,
        onclick: () => { sel = at >= 0 ? sel.filter((z) => z !== k) : [...sel, k]; changed(); const b = picker.querySelector(`[data-k="${CSS.escape(k)}"]`); if (b) b.focus({ preventScroll: true }); } },
      h("b", null, at === 0 ? "A" : at === 1 ? "B" : x.day_n || x.swing), h("small", null, num));
    }))))), deep < order.length ? h("button", { class: "more-days", onclick: () => { shown.days = order.length; drawPicker(); } }, `Show ${order.length - deep} earlier days`) : "");
  }

  let chartTurn = 0;
  async function drawChart() {
    const me = ++chartTurn, rows = sel.map(find).filter(Boolean);
    curves.hidden = !rows.length;
    if (!rows.length) return;
    const profiles = await Promise.all(rows.map((x) => getProfile(x.session, x.swing)));
    if (page.gone || me !== chartTurn) return;
    const normBtn = h("button", { class: norm ? "on" : "", "aria-pressed": String(norm), onclick: () => { norm = !norm; setHash(); drawChart(); } }, "Scale to own peak");
    const segA = seg([["peak", "Impact"], ["top", "Top"], ["takeaway", "Takeaway"]], align, setAlign, "Line the curves up at");
    chartCard.replaceChildren(h("div", { class: "card-head" }, h("h2", null, "How fast the club turned"),
      h("div", { class: "row" }, h("span", { class: "muted small" }, "line up at"), segA, h("div", { class: "seg" }, normBtn))));
    const series = [];
    let xmin = 0, xmax = 0, ymax = 0;
    rows.forEach((x, i) => {
      const pts = profiles[i], pk = peakOf(x, pts);
      const ref = align === "top" && isNum(x.tempo_top_ms) ? x.tempo_top_ms : align === "takeaway" && isNum(x.tempo_start_ms) ? x.tempo_start_ms : pk;
      const top = Math.max(...pts.map((p) => p[1]));
      const p2 = pts.map(([t, v]) => [t - ref, norm ? (v / top) * 100 : v]);
      xmin = Math.min(xmin, p2[0]?.[0] ?? 0); xmax = Math.max(xmax, p2[p2.length - 1]?.[0] ?? 0);
      ymax = Math.max(ymax, ...p2.map((p) => p[1]));
      series.push({ pts: p2, color: color(keyOf(x)), width: 2.2 });
    });
    const markers = [];
    if (align === "peak") {
      rows.forEach((x) => {
        if (isNum(x.tempo_top_ms)) markers.push({ x: x.tempo_top_ms - x.tempo_peak_ms, color: color(keyOf(x)), dash: true });
        if (isNum(x.tempo_start_ms)) markers.push({ x: x.tempo_start_ms - x.tempo_peak_ms, color: color(keyOf(x)), dash: true });
      });
      xmin = Math.max(xmin, -2000);
    }
    makeChart(chartCard, { height: 340, x: [xmin, xmax], y: [0, norm ? 110 : Math.ceil((ymax * 1.08) / 100) * 100], series, markers,
      xLabel: `ms from ${EVENT[align]}`, yLabel: norm ? "% of own peak" : "°/s", xFmt: (v) => (v > 0 ? "+" : "") + f0(v) });
    chartCard.append(legend(rows.map((x, i) => ({ label: `${i < 2 ? "AB"[i] + ": " : ""}${longName(x)}`, color: color(keyOf(x)) }))),
      h("p", { class: "muted small", style: "margin:6px 0 0" }, align === "peak" ? "Dashed lines: each swing's takeaway and top. " : "", "Tempo in the table uses the same (v1) method for every board, so any two swings compare."));
    // table
    const anyV2 = rows.some(isV2);
    const t = h("table", null, h("thead", null, h("tr", null, h("th", null, ""), h("th", null, "Swing"),
      anyV2 ? h("th", { class: "r" }, "Speed mph") : null, anyV2 ? h("th", { class: "r" }, "Face °") : null, h("th", { class: "r" }, "Tempo"), h("th", { class: "r" }, "Back ms"), h("th", { class: "r" }, "Down ms"), h("th", { class: "r" }, "Peak °/s"),
      h("th", { class: "r x" }, "Max axis °/s"), h("th", { class: "r x" }, "Loft °"), h("th", { class: "r x" }, "Roll / face °"))));
    const tb = h("tbody"), num = (v, f) => h("td", { class: "r" }, isNum(v) ? f(v) : "–");
    for (const x of rows) tb.append(h("tr", { class: "click", onclick: () => { location.hash = swingHref(x.session, x.swing); } },
      h("td", null, h("span", { class: "swatch", style: `background:${color(keyOf(x))}` })), h("td", null, h("a", { href: swingHref(x.session, x.swing) }, longName(x)), " ", boardBadge(x)),
      anyV2 ? num(speedOf(x), f1) : null, anyV2 ? num(x.v2_face_deg, sg1) : null, num(x.tempo_ratio, f2), num(x.backswing_ms, f0), num(x.downswing_ms, f0),
      num(peakRate(x), f0), h("td", { class: "r x" }, f0(x.max_axis_dps)),
      h("td", { class: "r x" }, f1(setupLoft(x))), h("td", { class: "r x" }, sg1(setupSide(x)))));
    if (rows.length > 1) {
      const sp = (get, f) => { const v = rows.map(get).filter(isNum); return h("td", { class: "r muted" }, v.length > 1 ? f(Math.max(...v) - Math.min(...v)) : "–"); };
      tb.append(h("tr", null, h("td"), h("td", { class: "muted" }, "spread (max − min)"), anyV2 ? sp(speedOf, f1) : null, anyV2 ? sp((x) => x.v2_face_deg, f1) : null,
        sp((x) => x.tempo_ratio, f2), sp((x) => x.backswing_ms, f0), sp((x) => x.downswing_ms, f0), sp((x) => peakRate(x), f0),
        h("td", { class: "r muted x" }, sp((x) => x.max_axis_dps, f0).textContent), h("td", { class: "x" }), h("td", { class: "x" })));
    }
    t.append(tb);
    tableCard.replaceChildren(h("h2", null, "Side by side"), slimTable(t));
  }
  let pair = "";
  function changed() {
    setHash(); drawPicker(); drawChart();
    const now = sel.slice(0, 2).join();
    if (now !== pair) { pair = now; drawStage().catch((e) => { stage.append(h("p", { class: "note bad" }, e.message)); }); }
  }
  pair = sel.slice(0, 2).join();
  drawPicker();
  await Promise.all([drawStage(), drawChart()]);
}

export { pageCompare };
