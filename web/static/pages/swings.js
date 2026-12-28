// Swings (#/swings?club=&show=): the practice calendar, then every practice day, newest first. A day is a row with its
// swings as bars (taller is faster, or a longer tempo on v1; solid when on goal) and opens to its scorecard.
import { h } from "../core/dom.js";
import { clubName, f1, f2, fmtDay, isNum, mean } from "../core/fmt.js";
import { S, dayHref, dayName, dayOfSession, swingHref } from "../core/state.js";
import { camIcon } from "../ui/card.js";
import { getSettings } from "../core/settings.js";
import { onGoal, speedOf, tempoOf } from "../ui/goalrows.js";
import { setShowTests, showTests } from "../core/prefs.js";
import { route } from "../core/router.js";
import { calendar } from "../ui/calendar.js";
import { getDetail } from "../ui/detail.js";
import { emptyState } from "../ui/empty.js";
import { cardKey, scorecard } from "../ui/scorecard.js";
import { V2_CHECKED, isV2 } from "../ui/v2.js";

const clubKey = (c) => String(c || "").toLowerCase().replace(/\s+/g, "");
const good = (x, ctx) => isNum(tempoOf(x)) && onGoal(x, ctx);

/** The day's swings as small bars, each a link. */
function bars(sw, ctx) {
  const v2 = sw.some((x) => isNum(speedOf(x))), get = v2 ? speedOf : tempoOf, all = sw.map(get).filter(isNum);
  if (!all.length) return null;
  const lo = Math.min(...all), hi = Math.max(...all), tall = (v) => (isNum(v) ? 0.42 + 0.58 * (hi - lo < 1e-6 ? 0.5 : (v - lo) / (hi - lo)) : 0.2);
  const say = (x) => `${dayName(x)}${isNum(get(x)) ? `: ${v2 ? `${f1(get(x))} mph${V2_CHECKED.v2_speed_c_mps ? "" : " (estimate)"}` : `tempo ${f2(get(x))}`}` : ""}${x.test ? "" : good(x, ctx) ? ", on goal" : ", off goal"}`;
  return h("span", { class: "bars" }, sw.map((x) => h("a", { href: swingHref(x.session, x.swing), class: x.test ? "test" : good(x, ctx) ? "good" : "", style: `--t:${tall(get(x)).toFixed(2)}`, title: say(x), "aria-label": say(x), onclick: (e) => e.stopPropagation() })));
}

async function pageSwings(main, query) {
  const cleanup = S.cleanup, goals = (await getSettings()).goals, tests = showTests();
  if (cleanup.gone) return;
  const club = (query && query.get("club")) || "", filmed = !!query && query.get("show") === "filmed";
  const setQ = (c, f) => { const q = new URLSearchParams(); if (c) q.set("club", c); if (f) q.set("show", "filmed"); location.hash = "#/swings" + (q.toString() ? "?" + q : ""); };
  const pick = (x) => (!club || clubKey(x.club) === club) && (!filmed || x.video);
  const clubs = new Map();
  for (const x of S.all) if (x.club && !clubs.has(clubKey(x.club))) clubs.set(clubKey(x.club), clubName(x.club));
  const days = new Map();
  for (const x of tests ? [...S.all, ...S.tests] : S.all) if (pick(x)) { if (!days.has(x.day)) days.set(x.day, []); days.get(x.day).push(x); }
  const testDays = new Set(S.tests.map((x) => x.day));          // days of bench tests only: hidden with them
  if (!club && !filmed) for (const x of S.sessions) if (x.n_statics && (tests || !testDays.has(dayOfSession(x)) && !/_bench(_|$)/i.test(x.name)) && !days.has(dayOfSession(x))) days.set(dayOfSession(x), []);
  const order = [...days.keys()].sort().reverse(), real = S.all.filter(pick);
  const counts = new Map();
  for (const d of order) { const sw = days.get(d).filter((x) => !x.test); if (sw.length) counts.set(d, { n: sw.length, good: sw.filter((x) => good(x, { goals, day: sw })).length }); }
  const nGood = [...counts.values()].reduce((a, d) => a + d.good, 0), nVid = S.all.filter((x) => x.video).length;

  main.classList.add("page-wide");
  const chip = (label, on, go, extra) => h("button", { class: "chip" + (on ? " on" : ""), "aria-pressed": String(on), onclick: go }, label, extra || null);
  const box = S.tests.length ? h("input", { type: "checkbox", role: "switch" }) : null;
  if (box) { box.checked = tests; box.addEventListener("change", () => { setShowTests(box.checked); route({ stay: true }); }); }
  main.append(h("section", { class: "scene swings-scene" }, h("div", { class: "scene-in" },
    h("div", null, h("h1", null, "Swings"),
      h("dl", { class: "facts" }, [[real.length, real.length === 1 ? "swing" : "swings"], [counts.size, counts.size === 1 ? "practice day" : "practice days"], [nGood, "on goal"], ...(nVid ? [[real.filter((x) => x.video).length, "filmed"]] : [])]
        .map(([v, k]) => h("div", null, h("dt", null, k), h("dd", null, h("b", null, v)))))),
    counts.size ? h("div", null, calendar(counts), h("p", { class: "cal-key" }, "A bigger dot is more swings. A brighter one is more of them on goal.")) : null)));

  const body = h("div", { class: "band-in" });
  main.append(h("section", { class: "band" }, body));
  if (S.all.length) body.append(h("div", { class: "chips" }, chip("All clubs", !club, () => setQ("", filmed)), [...clubs].map(([k, v]) => chip(v, k === club, () => setQ(k === club ? "" : k, filmed))),
    nVid ? chip("Filmed", filmed, () => setQ(club, !filmed), camIcon("filmed")) : null,
    box ? h("label", { class: "tests-switch" }, box, `Bench tests (${S.tests.length})`) : null));
  if (!order.length) {
    body.append(club || filmed ? emptyState("No swings match", "Pick another club, or show every swing.", null) : emptyState("No swings yet", "Record a session and your swings appear here, one practice day at a time.", "Start your first session", "#/lab/record"));
    return;
  }
  if (!S.openDays.size) S.openDays.add(order[0]);
  let month = "";
  for (const d of order) {
    const every = days.get(d), sw = every.filter((x) => !x.test), nt = every.length - sw.length, ctx = { goals, day: sw }, date = new Date(d + "T12:00");
    const m = date.toLocaleDateString(undefined, { month: "long", year: date.getFullYear() === new Date().getFullYear() ? undefined : "numeric" });
    if (m !== month) { month = m; body.append(h("h2", { class: "month" }, m)); }
    const names = [...new Set(every.map((x) => x.club).filter(Boolean))].map(clubName), sp = mean(sw.map(speedOf).filter(isNum)), tp = mean(sw.map(tempoOf).filter(isNum)), nv = sw.filter((x) => x.video).length;
    const det = h("details", { class: "dayg" }), inside = h("div", { class: "dayg-in" });
    det.append(h("summary", null,
      h("span", { class: "d-date" }, h("b", null, date.getDate()), h("i", null, date.toLocaleDateString(undefined, { weekday: "short" }))),
      h("span", { class: "d-what" }, h("b", null, names.join(", ") || fmtDay(d + "T12:00")), h("span", null, [sw.length ? `${sw.length} swing${sw.length === 1 ? "" : "s"}, ${counts.get(d).good} on goal` : nt ? null : "static tests only", nt ? `${nt} bench test${nt === 1 ? "" : "s"}` : null].filter(Boolean).join(", "), nv ? h("span", { class: "vidn" }, " ", camIcon("filmed"), ` ${nv}`) : null)),
      bars(every, ctx) || h("span"),
      h("span", { class: "d-num" }, isNum(sp) ? [h("b", null, f1(sp)), h("i", null, V2_CHECKED.v2_speed_c_mps ? "mph" : "mph est")] : isNum(tp) ? [h("b", null, f2(tp)), h("i", null, "tempo")] : null)), inside);
    let built = false;
    const build = () => {
      if (built) return;
      built = true;
      const level = getDetail("swings"), tst = every.filter((x) => x.test);
      inside.append(...[sw.length ? scorecard(sw, ctx, level) : null, tst.length ? h("p", { class: "muted" }, "Bench tests: ", tst.map((x, i) => [i ? ", " : "", h("a", { href: swingHref(x.session, x.swing) }, dayName(x))])) : null,
        h("div", { class: "dayg-foot" }, sw.length ? cardKey(sw) : h("span"), h("a", { class: "btn", href: dayHref(d) }, "Open the day"))].filter(Boolean));
    };
    det.addEventListener("toggle", () => { det.open ? S.openDays.add(d) : S.openDays.delete(d); if (det.open) build(); });
    if (S.openDays.has(d)) { det.open = true; build(); }
    if (sw.length && sw.every((x) => !isV2(x))) det.classList.add("v1");
    body.append(det);
  }
}

export { pageSwings };
