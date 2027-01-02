// Player swing page: the verdict over the full-width video or replay, then the metrics as instruments
// (each one shows its moment in the replay) and one tip.
// Detail levels add the Address · Impact · Tempo cards (Standard) and the speed detail, path and
// attack and this club's recent swings (Full). Every engineering detail is in Lab (#/lab/s/…).
import { api } from "../core/api.js";
import { curvePoints, getProfile, getV2Raw } from "../core/data.js";
import { h } from "../core/dom.js";
import { clock, clubName, f0, f1, f2, isNum, rollWord, sg1 } from "../core/fmt.js";
import { route } from "../core/router.js";
import { getSettings } from "../core/settings.js";
import { S, dayMates, dayOfSession, info, refreshSessions, swingHref } from "../core/state.js";
import { verdict } from "../tips.js";
import { fold } from "../ui/card.js";
import { atLeast, detailSwitch, getDetail } from "../ui/detail.js";
import { RANGE_NOTE, evalMetric, onGoal, rowsFor, speedOf, statusIcon, tagText, tempoOf } from "../ui/goalrows.js";
import { gaugeRow } from "../ui/gauges.js";
import { makeMedia } from "../ui/media.js";
import { swingPlayerCard } from "../ui/player.js";
import { customiseRows } from "../ui/rowsheet.js";
import { V2_CHECKED, isV2 } from "../ui/v2.js";
import { faceView, toeView } from "../ui/views.js";
import { contactCard } from "../ui/contactcard.js";
import { hasPath, pathCard } from "../ui/pathcard.js";
import { shotCard } from "../ui/shotcard.js";
import { labSwingHref } from "../lab/swing.js";

const MPH = 2.23694;
const dayWord = (d) => { const x = new Date(d + "T12:00"); return isNaN(x) ? d : x.toLocaleDateString(undefined, { month: "short", day: "numeric" }); };

/** A small number block: label, value (serif), unit, optional tag. */
function block(label, text, unit, tag) {
  return h("div", { class: "blk" }, h("div", { class: "blk-k" }, label),
    h("div", { class: "blk-v" }, h("span", { class: "serif" }, text), unit ? h("small", null, unit) : null,
      tag ? h("span", { class: "est" + (tag.startsWith("experimental") ? " exp" : ""), title: tag.includes("±") ? RANGE_NOTE : null }, tag) : null));
}
const mblock = (k, sw, ctx, label) => { const e = evalMetric(k, sw, ctx); return block(label || e.m.name, e.text + (e.suffix || ""), e.has ? (e.unit === ": 1" ? ": 1" : e.unit) : "", tagText(e)); };

function standardCards(sw, ctx) {
  const cards = [];
  if (isV2(sw)) {
    cards.push(h("div", { class: "card mini" }, h("h3", null, "Address"),
      h("div", { class: "blks" }, mblock("loft", sw, ctx, "Loft"), mblock("lie", sw, ctx, "Lie"),
        block("Face to shaft", isNum(sw.v2_address_face_deg) ? sg1(sw.v2_address_face_deg) : "–", "°", isNum(sw.v2_address_face_deg) && !V2_CHECKED.v2_address_face_deg ? "est" : null))));
    cards.push(h("div", { class: "card mini" }, h("h3", null, "Impact"),
      h("div", { class: "blks" }, mblock("dyn_loft", sw, ctx, "Dyn. loft"), mblock("shaft_lean", sw, ctx, "Shaft lean"), mblock("dyn_lie", sw, ctx, "Dyn. lie"))));
  } else if (sw.address) {
    cards.push(h("div", { class: "card mini" }, h("h3", null, "Address"),
      h("div", { class: "blks" }, block("Loft", f1(sw.address.loft_deg), "°"), block("Roll", f1(Math.abs(sw.address.roll_deg)), "° " + rollWord(sw.address.roll_deg)))));
  }
  const b = evalMetric("backswing", sw, ctx), d = evalMetric("downswing", sw, ctx);
  cards.push(h("div", { class: "card mini" }, h("h3", null, "Tempo"),
    h("div", { class: "blks" }, block("Back", b.text, "ms", tagText(b)), block("Down", d.text, "ms", tagText(d)),
      block("Total", isNum(b.v) && isNum(d.v) ? f0(b.v + d.v) : "–", "ms", b.tag))));
  return h("div", { class: "grid g3 mini-row" }, cards);
}

function fullCards(sw, ctx, list) {
  const out = [];
  if (isV2(sw)) {
    const sp = [sw.v2_speed_a_mps, sw.v2_speed_b_mps, sw.v2_speed_c_mps].filter(isNum).map((v) => v * MPH);
    const est = (k) => (V2_CHECKED[k] ? null : "est");
    const pk = isNum(sw.v2_speed_c_peak_ms) && isNum(sw.v2_impact_ms) ? sw.v2_speed_c_peak_ms - sw.v2_impact_ms : null;
    out.push(h("div", { class: "card mini" }, h("h3", null, "Speed detail"),
      h("div", { class: "blks" },
        block("Integrated", isNum(sw.v2_speed_c_mps) ? f1(sw.v2_speed_c_mps * MPH) : "–", "mph", est("v2_speed_c_mps")),
        block("Rotation × length", isNum(sw.v2_speed_a_mps) ? f1(sw.v2_speed_a_mps * MPH) : "–", "mph", est("v2_speed_a_mps")),
        block("Centripetal", isNum(sw.v2_speed_b_mps) ? f1(sw.v2_speed_b_mps * MPH) : "–", "mph", est("v2_speed_b_mps")),
        block("Spread", sp.length > 1 ? f1(Math.max(...sp) - Math.min(...sp)) : "–", "mph"),
        block("Peak speed", isNum(sw.v2_speed_c_peak_mps) ? f1(sw.v2_speed_c_peak_mps * MPH) : "–", isNum(pk) ? `mph at ${pk > 0 ? "+" : ""}${f0(pk)} ms` : "mph", est("v2_speed_c_peak_mps")),
        block("Face closing", f0(sw.v2_face_rate_dps), "°/s", est("v2_face_rate_dps")))));
    if (!hasPath(sw)) out.push(h("div", { class: "card mini" }, h("h3", null, "Path and attack"),
      h("div", { class: "blks" }, mblock("path", sw, ctx), mblock("attack", sw, ctx)),
      h("p", { class: "muted small", style: "margin:10px 0 0" }, "Experimental: sign and scale aren't checked until a launch monitor session.")));
  }
  // this club's recent swings (newest first), with this one marked
  const club = (sw.club || "").toLowerCase();
  const pool = sw.test ? S.tests : S.all;
  let same = pool.filter((x) => (x.club || "").toLowerCase() === club).slice(-10);
  if (!same.some((x) => x.session === sw.session && x.swing === sw.swing)) { const me = pool.find((x) => x.session === sw.session && x.swing === sw.swing); if (me) same = [...same.slice(1), me]; }
  same = same.sort((p, q) => String(q.time).localeCompare(String(p.time)));
  if (same.length > 1) {
    const v2 = isV2(sw);
    const tb = h("tbody");
    for (const x of same) {
      const on = x.session === sw.session && x.swing === sw.swing;
      tb.append(h("tr", { class: "click" + (on ? " on" : ""), onclick: () => { location.hash = swingHref(x.session, x.swing); } },
        h("td", null, statusIcon(isNum(tempoOf(x)) ? (onGoal(x, ctx) ? "good" : "warn") : null)), h("td", null, h("b", null, `${dayWord(x.day)} · ${x.day_n}`)),
        v2 ? h("td", { class: "r" }, isNum(speedOf(x)) ? f1(speedOf(x)) : "–") : null,
        v2 ? h("td", { class: "r" }, isNum(x.v2_face_deg) ? sg1(x.v2_face_deg) + "°" : "–") : null,
        h("td", { class: "r" }, isNum(tempoOf(x)) ? f2(tempoOf(x)) : "–")));
    }
    out.push(h("div", { class: "card mini span-all" }, h("h3", null, `Recent swings with this club`),
      h("div", { class: "tbl-wrap" }, h("table", { class: "compact" }, h("thead", null, h("tr", null, h("th"), h("th", null, "Swing"),
        v2 ? h("th", { class: "r" }, "Speed mph") : null, v2 ? h("th", { class: "r" }, "Face") : null, h("th", { class: "r" }, "Tempo"))), tb))));
  }
  return out.length ? h("div", { class: "grid g3 mini-row" }, out) : null;
}

async function pageSwing(main, name, n, query) {
  const cleanup = S.cleanup;
  const [d, settings] = await Promise.all([api(`/api/session/${encodeURIComponent(name)}`), getSettings()]);
  const sw = d.swings && d.swings.find((x) => x.swing === n);
  if (!sw) { main.append(h("p", { class: "empty" }, "Swing not found.")); return; }
  const me = info(name, n);
  const day = me ? me.day : dayOfSession(d.session);
  const list = me ? dayMates(me) : d.swings;
  const i = list.findIndex((x) => x.session === name && x.swing === n);
  const prev = list[i - 1], next = list[i + 1];
  const go = (x) => x && (location.hash = swingHref(x.session, x.swing));
  const level = getDetail("swing");
  const ctx = { goals: settings.goals, day: list };
  const v2 = isV2(sw);

  // the curve the page plays on: v2 at 1 ms on the raw clock, v1 the 200 Hz profile
  let csw = sw, pts = null;
  if (v2) {
    const raw = await getV2Raw(name, n);
    if (raw.available) {
      csw = Object.assign({}, sw, { tempo_start_ms: raw.events.takeaway, tempo_top_ms: raw.events.top, tempo_peak_ms: raw.events.impact });
      pts = curvePoints(raw);
      if (raw.after_ms != null) pts.until = raw.after_ms;             // the replay shows how the swing probably went on after the hit
    }
  }
  if (!pts) pts = await getProfile(name, n);
  if (cleanup.gone) return;

  const club = sw.club || d.session.club || "";
  const tip = verdict(sw, { goals: settings.goals, day: ctx.day, checked: (k) => !!V2_CHECKED[k] });
  const live = h("div", { class: "stage-live", "aria-hidden": "true" });
  const has3d = v2 && !!pts && csw !== sw;
  const media = await makeMedia({ sw, csw, pts, v2: has3d, detail: level, live, autoplay: query && query.get("play") === "1",
    labHref: labSwingHref(name, n), onPrev: () => go(prev), onNext: () => go(next) });
  if (cleanup.gone) return;
  if (query && query.has("play")) history.replaceState(null, "", swingHref(name, n));       // Back and reload don't play it again

  main.classList.add("page-wide");
  main.append(h("section", { class: "stage" },
    h("div", { class: "stage-head" },
      h("div", { class: "nav-arrows" },
        h("button", { class: "icon chev", disabled: !prev, "aria-label": "Previous swing", title: "Previous swing", onclick: () => go(prev) }, "‹"),
        h("button", { class: "icon chev", disabled: !next, "aria-label": "Next swing", title: "Next swing", onclick: () => go(next) }, "›")),
      h("h1", { class: "verdict" }, tip.verdict, tip.estimate ? h("span", { class: "est", title: "the numbers behind this aren't checked against a reference yet" }, "estimate") : null),
      h("p", { class: "stage-where" }, [`${me && me.test ? "Test" : "Swing"} ${me ? me.day_n : n} of ${list.length}`, dayWord(day), clock(sw.time), clubName(club)].filter(Boolean).join(" · "))),
    live, media.el));

  const body = h("div", { class: "band-in" });
  main.append(h("section", { class: "band" }, body));
  body.append(h("div", { class: "verdict-card" },
    h("div", { class: "band-head" }, h("h2", { class: "band-title" }, "The numbers"), h("div", { class: "row" },
      v2 ? h("button", { class: "link small", onclick: () => customiseRows(settings) }, "Customise rows") : null, detailSwitch("swing", () => route({ stay: true })))),
    gaugeRow(rowsFor(sw, settings), sw, ctx, { context: atLeast(level, "standard"), onpick: media.show }),
    v2 && !sw.test ? h("p", { class: "muted small", style: "margin:14px 0 0" }, "± is how close 95 of 100 swings should come: speed, tempo and face from the club's first tests, the rest from simulated swings. A launch monitor still has to check the face.") : null,
    h("p", { class: "tipbox" }, tip.tip)));
  const shot = shotCard(sw, { onshot: (x) => media.setShot && media.setShot(x), onwatch: has3d ? () => media.show("shot") : null });
  const contact = contactCard(sw, { onspot: (p) => { if (media.setSpot) media.setSpot(p); shot.setSpot(p); },
    day: list, ontee: async () => { await refreshSessions(); route({ stay: true }); } });
  if (contact) body.append(contact);
  const path = pathCard(sw);
  if (path) body.append(path);
  if (shot) body.append(shot.el);
  if (atLeast(level, "standard")) body.append(standardCards(sw, ctx));
  if (atLeast(level, "full")) { const f = fullCards(sw, ctx, list); if (f) body.append(f); }

  body.append(fold("Swing details", "the full curve, the head at address and the Lab view", async () => {
    const big = await swingPlayerCard(csw, pts, { player: media.player, media: media.media, height: 300, noKeys: true, stepMs: v2 ? 1 : 5,
      title: v2 ? "Setup to contact · 1 ms" : "Setup to contact", peakLabel: v2 ? "impact" : undefined,
      xLabel: v2 ? "ms from impact" : undefined, eventsLabel: v2 ? "takeaway / top / impact" : "takeaway / top / peak" });
    big.classList.add("flat");
    const loft = v2 ? sw.v2_address_loft_deg : sw.address && sw.address.loft_deg;
    const draw = isNum(loft) ? h("div", { class: "setup", style: "max-width:520px;margin-top:16px" },
      h("figure", null, toeView(loft), h("figcaption", null, h("b", null, f1(loft) + "°"), "loft at address")),
      !v2 && sw.address ? h("figure", null, faceView(sw.address.roll_deg), h("figcaption", null, h("b", null, f1(Math.abs(sw.address.roll_deg)) + "° " + rollWord(sw.address.roll_deg)), "roll at address")) : null) : null;
    return h("div", null, big, draw,
      h("div", { class: "row", style: "margin-top:16px" }, h("a", { class: "btn", href: labSwingHref(name, n) }, "Open in Lab →"),
        h("span", { class: "muted small" }, "raw sensor, health, video vs sensor, files")));
  }));
}

export { pageSwing };
