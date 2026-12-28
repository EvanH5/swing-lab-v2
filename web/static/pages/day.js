// Day page (#/d/<day>): one practice day. It opens with every swing's path drawn together, then the scorecard, where the
// face pointed, the day against the goals and where on the face it hit. Full detail adds the overlay of every swing's rotation curve and the head
// at setup. The session files the day was recorded in are listed at the bottom (each opens its Lab session page).
import { h } from "../core/dom.js";
import { clock, clubName, f1, f2, fmtDay, isNum, mean } from "../core/fmt.js";
import { route } from "../core/router.js";
import { getSettings } from "../core/settings.js";
import { S, dayHref, dayOfSession } from "../core/state.js";
import { fold } from "../ui/card.js";
import { dayGoalsCard } from "../ui/daycards.js";
import { atLeast, detailSwitch, getDetail } from "../ui/detail.js";
import { emptyState } from "../ui/empty.js";
import { faceFan } from "../ui/gauges.js";
import { evalMetric, onGoal, speedOf, tempoOf } from "../ui/goalrows.js";
import { cardKey, scorecard } from "../ui/scorecard.js";
import { swingArt } from "../ui/swingart.js";
import { strikeMap } from "../ui/strikemap.js";
import { overlayChart, setupAverage, swingsTable } from "../ui/tables.js";
import { V2_CHECKED, isV2 } from "../ui/v2.js";

async function pageDay(main, day) {
  const cleanup = S.cleanup, settings = await getSettings();
  if (cleanup.gone) return;
  const sw = S.all.filter((x) => x.day === day);
  const tests = S.tests.filter((x) => x.day === day);
  const parts = S.sessions.filter((x) => dayOfSession(x) === day).reverse();
  if (!sw.length && !parts.length) { main.append(emptyState("Nothing recorded on this day", null, "See all practice days", "#/swings")); return; }
  const level = getDetail("day"), g = settings.goals;
  const ctx = { goals: g, day: sw };
  const clubs = [...new Set(parts.map((x) => x.club).filter(Boolean))];
  const nGoal = sw.filter((x) => isNum(tempoOf(x)) && onGoal(x, ctx)).length;
  const order = [...new Set([...S.all, ...S.tests].map((x) => x.day))].sort(), at = order.indexOf(day), prev = order[at - 1], next = at < 0 ? null : order[at + 1];
  const go = (d, word, sign) => (d ? h("a", { class: "btn chev", href: dayHref(d), "aria-label": `${word} practice day, ${fmtDay(d + "T12:00")}`, title: fmtDay(d + "T12:00") }, sign) : h("button", { class: "chev", disabled: true, "aria-label": `No ${word.toLowerCase()} practice day` }, sign));

  main.classList.add("page-wide");
  const art = swingArt(sw, ctx), speed = mean(sw.map(speedOf).filter(isNum)), faces = sw.filter((x) => isNum(x.v2_face_deg)), tempo = mean(sw.map(tempoOf).filter(isNum));
  const fact = (v, unit, name) => h("div", null, h("dt", null, name), h("dd", null, h("b", null, v), unit ? h("i", null, unit) : null));
  const long = new Date(day + "T12:00").toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" });
  main.append(h("section", { class: "scene day-scene" + (art ? " drawn" : "") }, art, h("div", { class: "scene-in" },
    h("div", { class: "nav-arrows" }, go(prev, "Previous", "‹"), go(next, "Next", "›"), h("a", { href: "#/swings" }, "All practice days")),
    h("h1", null, long),
    h("p", { class: "scene-sub" }, [clubs.map(clubName).join(", "), sw.length ? `${clock(sw[0].time)} to ${clock(sw[sw.length - 1].time)}` : tests.length ? "bench tests only" : "static tests only"].filter(Boolean).join(" · ")),
    sw.length ? h("dl", { class: "facts" }, fact(sw.length, "", sw.length === 1 ? "swing" : "swings"), fact(nGoal, "", "on goal"),
      isNum(speed) ? fact(f1(speed), "mph", V2_CHECKED.v2_speed_c_mps ? "average speed" : "average speed (est)") : null,
      faces.length ? fact(faces.filter((x) => evalMetric("face", x, ctx).st === "good").length, `of ${faces.length}`, `face within ${g.face_tol_deg}°${V2_CHECKED.v2_face_deg ? "" : " (est)"}`) : isNum(tempo) ? fact(f2(tempo), "to 1", "average tempo") : null) : null,
    art ? h("p", { class: "art-cap" }, "Every swing's clubhead path, seen face-on. Point at one to pick it out, press it to watch it. The club's rotation is measured; the hands are a model.") : null)));

  if (sw.length) {
    main.append(h("section", { class: "band" }, h("div", { class: "band-in" },
      h("div", { class: "band-head" }, h("div", null, h("h2", { class: "band-title" }, "Scorecard"), cardKey(sw)),
        h("div", { class: "row" }, detailSwitch("day", () => route({ stay: true })),
          h("a", { class: "btn", href: "#/compare?k=" + sw.slice(0, 8).map((x) => x.session + ":" + x.swing).join(",") }, "Compare"))),
      scorecard(sw, ctx, level))));
    const fan = sw.some(isV2) ? faceFan(sw, ctx) : null, goals = dayGoalsCard(sw, ctx, level, "The day against your goals");
    main.append(h("section", { class: "band day-band" }, h("div", { class: "band-in" + (fan ? " day-in" : "") },
      fan ? h("div", null, h("h2", { class: "band-title" }, "Where the face pointed"),
        h("p", { class: "muted" }, `Seen from above, with angles drawn six times larger than they were. The shaded wedge is your ±${g.face_tol_deg}° goal, and longer lines are faster swings.${V2_CHECKED.v2_face_deg ? "" : " Both numbers are estimates."}`), fan) : null, goals)));
  }
  const more = h("div", { class: "band-in" }), files = h("section", { class: "band files-band" }, more);
  if (sw.length && atLeast(level, "full")) {
    more.append(fold("Every swing, lined up at impact", "rotation rate overlay", () => overlayChart(sw)));
    const su = setupAverage(sw);
    if (su) more.append(fold("Head at setup", su.sub, su.build));
  }
  if (tests.length) more.append(fold("Bench tests", `${tests.length} recorded on the bench or synthetic: not in goals or progress`, () => h("div", { class: "tbl-wrap" }, swingsTable(tests))));
  more.append(h("p", { class: "muted small day-files" }, `Recorded in ${parts.length} session file${parts.length === 1 ? "" : "s"}: `,
    parts.map((p, i) => [i ? ", " : "", h("a", { href: `#/s/${p.name}` }, p.name)])));
  main.append(files);
  strikeMap(sw).then((el) => { if (el && !cleanup.gone) files.before(el); }, () => {});
}

export { pageDay };
