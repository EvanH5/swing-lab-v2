// Today: the club in 3D with the day in one line, the last swing as instruments, then the day: where every
// swing's face pointed, the goals and the list. While recording it's the live view instead (live.js).
import { api } from "../core/api.js";
import { h } from "../core/dom.js";
import { clock, clubName, f1, f2, fmtDay, isNum, isoDay, mean } from "../core/fmt.js";
import { lsGet } from "../core/prefs.js";
import { route } from "../core/router.js";
import { getSettings } from "../core/settings.js";
import { S, dayName, swingHref } from "../core/state.js";
import { verdict } from "../tips.js";
import { dayGoalsCard, swingList } from "../ui/daycards.js";
import { atLeast, detailSwitch, getDetail } from "../ui/detail.js";
import { faceFan, gaugeRow } from "../ui/gauges.js";
import { evalMetric, onGoal, rowsFor, speedOf, tempoOf } from "../ui/goalrows.js";
import { bigTrend, perDay } from "../ui/trend.js";
import { V2_CHECKED, isV2 } from "../ui/v2.js";
import { coachLine } from "./coach.js";
import { pageLive, startRecordingSheet } from "./live.js";

const WORDS = ["None", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve"];
const inWords = (n) => WORDS[n] || String(n);

/** A drawing chip without a real GPU (or a phone asked to save data): the photo of the club does the job. */
function quiet() {
  if (lsGet("swinglab_hero3d") === "1") return false;          // for the tests, which have no GPU
  if (navigator.connection && navigator.connection.saveData) return true;
  try {
    const gl = document.createElement("canvas").getContext("webgl"), x = gl.getExtension("WEBGL_debug_renderer_info");
    const name = String(gl.getParameter(x ? x.UNMASKED_RENDERER_WEBGL : gl.RENDERER));
    gl.getExtension("WEBGL_lose_context")?.loseContext();
    return /swiftshader|llvmpipe|software|basic render/i.test(name);
  } catch (_) { return true; }
}

/** The club beside (light) or behind (dark) the words: a still of it first, the 3D one over it once it's ready. */
function heroStage(cleanup) {
  const slot = h("div", { class: "hero-slot" }, h("div", { class: "hero-still", role: "img", "aria-label": "The v2.2 club head on grass" }));
  const range = h("input", { type: "range", min: 0, max: 100, value: 0, "aria-label": "Take the club apart" });
  const btn = h("button", { type: "button", "aria-pressed": "false" }, "Look inside");
  const apart = h("div", { class: "apart", hidden: true }, h("span", null, "Take it apart"), range, btn);
  let club = null, gone = false;
  const wide = matchMedia("(min-width: 1001px)");
  const paint = () => {
    const v = range.value / 100;
    range.style.setProperty("--p", v);
    btn.textContent = v > 0.5 ? "Put it back" : "Look inside";
    btn.setAttribute("aria-pressed", v > 0.5);
    slot.parentElement && slot.parentElement.classList.toggle("open", v > 0.3);
    if (club) club.setOpen(v);
  };
  const place = () => {
    if (!club) return;
    const dark = document.documentElement.dataset.theme === "dark";
    club.setShift(...(dark ? (wide.matches ? [0.17, 0.03] : [0, range.value > 30 ? 0.02 : -0.17]) : [0, 0.03]));
  };
  range.addEventListener("input", () => { paint(); place(); });
  btn.addEventListener("click", () => { range.value = range.value > 50 ? 0 : 100; paint(); place(); });
  const look = (e) => { if (club) { club.setLook(e.detail).catch((x) => console.warn("That look didn't load:", x.message)); place(); } };
  window.addEventListener("themechange", look);
  wide.addEventListener("change", place);
  cleanup.push(() => { gone = true; window.removeEventListener("themechange", look); wide.removeEventListener("change", place); if (club) club.dispose(); });
  if (!quiet()) (async () => {
    try {
      const { makeClubHero } = await import("../replay/clubhero.js");
      if (gone) return;
      const theme = () => document.documentElement.dataset.theme, was = theme();
      const c = await makeClubHero();
      if (gone) return c.dispose();
      club = c;
      if (theme() !== was) look({ detail: theme() });              // switched while it was loading
      slot.append(c.el);
      apart.hidden = false;
      paint(); place();
      requestAnimationFrame(() => requestAnimationFrame(() => c.el.classList.add("on")));
    } catch (e) { console.warn("The 3D club couldn't start, so its picture stays:", e.message); }
  })();
  return { slot, apart };
}

function hero(cleanup, over, title, sub, buttons) {
  const { slot, apart } = heroStage(cleanup);
  return h("section", { class: "home-hero" }, slot,
    h("div", { class: "hero-copy" }, h("p", { class: "hero-over" }, over), h("h1", null, title), h("p", { class: "hero-sub" }, sub), h("div", { class: "row" }, buttons)), apart);
}
const recordButton = (text) => h("button", { class: "primary big", onclick: startRecordingSheet }, h("span", { class: "rec-ico", "aria-hidden": "true" }), text);

async function pageToday(main) {
  const cleanup = S.cleanup;
  const st = await api("/api/record/status").catch(() => null);
  if (cleanup.gone) return;
  if (st && st.active) return pageLive(main, st);     // while recording: the live view
  main.classList.add("page-wide");
  const settings = await getSettings();
  if (cleanup.gone) return;
  const g = settings.goals;
  const last = S.all.length ? S.all[S.all.length - 1] : null;
  if (!last) {
    main.append(hero(cleanup, "Swing Lab", "Your first swing goes here", "Arm the club and swing. Each swing shows up with its speed, face, tempo and a replay.", [recordButton("Start your first session")]));
    return;
  }
  const day = last.day;
  const sw = S.all.filter((x) => x.day === day);
  const level = getDetail("today");
  const ctx = { goals: g, day: sw };
  const v2 = sw.some(isV2);
  const clubs = [...new Set(sw.map((x) => x.club).filter(Boolean))];
  const nGoal = sw.filter((x) => onGoal(x, ctx)).length;
  const isToday = day === isoDay(new Date());

  // the day in one line, speed and face first
  const speed = mean(sw.map(speedOf)), faces = sw.filter((x) => isNum(x.v2_face_deg)), tempo = mean(sw.map(tempoOf));
  const faceOk = faces.filter((x) => evalMetric("face", x, ctx).st === "good").length;
  const say = [isNum(speed) ? `Average club speed ${f1(speed)} mph${V2_CHECKED.v2_speed_c_mps ? "" : " (estimate)"}.` : null,
    faces.length ? `Face within ${g.face_tol_deg}° on ${faceOk} of ${faces.length}${V2_CHECKED.v2_face_deg ? "" : " (estimate)"}.` : null,
    !faces.length && isNum(tempo) ? `Average tempo ${f2(tempo)} to 1.` : null].filter(Boolean).join(" ");
  main.append(hero(cleanup, [isToday ? "Today" : "Last practice, " + fmtDay(day + "T12:00"), clubs.map(clubName).join(", ")].filter(Boolean).join(" · "),
    `${inWords(sw.length)} swing${sw.length === 1 ? "" : "s"}, ${nGoal ? inWords(nGoal).toLowerCase() : "none"} on goal`, say,
    [recordButton("Start recording"), h("a", { class: "btn big", href: swingHref(last.session, last.swing) + "?play=1" }, "Watch last swing")]));

  // the last swing
  const tip = verdict(last, { goals: g, day: sw, checked: (k) => !!V2_CHECKED[k] });
  main.append(h("section", { class: "band last-band" }, h("div", { class: "band-in" },
    h("div", { class: "band-head" }, h("div", null, h("p", { class: "overline" }, `Last swing · ${dayName(last)} · ${clock(last.time)}`),
      h("h2", { class: "verdict" }, tip.verdict, tip.estimate ? h("span", { class: "est" }, "estimate") : null)),
    h("div", { class: "row" }, detailSwitch("today", () => route({ stay: true })), h("a", { class: "btn", href: swingHref(last.session, last.swing) }, "Open swing"))),
    gaugeRow(rowsFor(last, settings).slice(0, 4), last, ctx, { context: atLeast(level, "standard") }))));

  // the coach's one line: it reads the checks from the Mac, so it comes in when it's ready
  const line = h("div");
  main.append(line);
  coachLine(g).then((el) => el && line.replaceWith(el), (e) => console.warn("The coach couldn't be read:", e.message));

  // the day
  const fan = v2 ? faceFan(sw, ctx) : null;
  const goals = dayGoalsCard(sw, ctx, level, isToday ? "Today against your goals" : "That day against your goals");
  const list = h("div", { class: "card slist-card" }, h("div", { class: "card-head" }, h("h2", null, "Swings"), h("a", { class: "small", href: `#/d/${day}` }, "Day page →")), swingList(sw, ctx, level));
  main.append(h("section", { class: "band day-band" }, h("div", { class: "band-in day-in" },
    fan ? h("div", null, h("h2", { class: "band-title" }, "Where the face pointed"),
      h("p", { class: "muted" }, `Seen from above, the target straight ahead. The shaded wedge is your ±${g.face_tol_deg}° goal, longer lines are faster swings, and angles are drawn six times larger than they were${sw.some((x) => Math.abs(x.v2_face_deg) > 11) ? " (past 11° they stop at the edge)" : ""}.${V2_CHECKED.v2_face_deg && V2_CHECKED.v2_speed_c_mps ? "" : " Both numbers are estimates until a launch monitor session checks them."}`), fan) : null,
    h("div", { class: "stack" }, goals, fan ? list : null), fan ? null : list)));

  // lately: the main number over the last days with this club
  const get = v2 ? speedOf : tempoOf, mates = S.all.filter((x) => x.club === last.club);
  const days = perDay([...new Set(mates.map((x) => x.day))].sort().map((d) => [d, mates.filter((x) => x.day === d)]), get).slice(-12);
  if (days.length > 2) {
    const say = `${v2 ? "Club speed" : "Tempo"} with the ${clubName(last.club)}, last ${days.length} practice days${v2 && !V2_CHECKED.v2_speed_c_mps ? " (estimate)" : ""}`;
    const note = h("span", null, say);
    main.append(h("section", { class: "scene lately" }, h("div", { class: "scene-in" },
      h("div", { class: "scene-head" }, h("div", null, h("h2", { class: "band-title" }, "Lately"), h("p", { class: "scene-sub" }, note)), h("a", { class: "btn", href: "#/progress" }, "See all progress")),
      bigTrend({ data: days, label: say, summary: `latest day average ${f1(days[days.length - 1].v)}`, fmt: v2 ? f1 : f2,
        onPoint: (d) => { note.textContent = d ? `${fmtDay(d.day + "T12:00")}: average ${v2 ? `${f1(d.v)} mph` : `${f2(d.v)} to 1`}, ${d.pts.length} swing${d.pts.length === 1 ? "" : "s"}` : say; } }))));
  }
}

export { pageToday };
