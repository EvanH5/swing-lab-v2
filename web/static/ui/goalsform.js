// Goals: the player's targets (tempo, face, speed), saved on the Mac (/api/settings goals).
// Used on the Settings page and in the Goals sheet opened from Today and Progress.
import { h, s } from "../core/dom.js";
import { f1, isNum } from "../core/fmt.js";
import { route } from "../core/router.js";
import { getSettings, saveSettings } from "../core/settings.js";
import { openSheet } from "./sheet.js";

/** What the goals ask for, drawn: the wedge the face has to be in, and where the top of the swing has to come. */
function goalPictures(tol, ratio, pct) {
  const wedge = Math.min(80, tol * 6), P = (a, r) => [120 + r * Math.sin((a * Math.PI) / 180), 118 - r * Math.cos((a * Math.PI) / 180)].map((v) => v.toFixed(1)).join(" ");
  const face = s("svg", { viewBox: "0 0 240 140", role: "img", "aria-label": `Face within ${tol}° of square` },
    s("path", { class: "gp-wedge", d: `M120 118 L${P(-wedge, 104)} A104 104 0 0 1 ${P(wedge, 104)} Z` }), s("path", { class: "gp-mid", d: "M120 118V10" }), s("rect", { class: "gp-face", x: 92, y: 117, width: 56, height: 10, rx: 3 }));
  const W = 228, top = (r) => 6 + W * (r / (r + 1)), a = top(ratio * (1 - pct / 100)), b = top(ratio * (1 + pct / 100)), m = top(ratio);
  const tempo = s("svg", { viewBox: "0 0 240 140", role: "img", "aria-label": `Backswing ${ratio} times the downswing, within ${pct} %` },
    s("rect", { class: "gp-back", x: 6, y: 52, width: m - 6, height: 34, rx: 6 }), s("rect", { class: "gp-down", x: m, y: 52, width: 6 + W - m, height: 34, rx: 6 }),
    s("rect", { class: "gp-zone", x: a, y: 38, width: Math.max(2, b - a), height: 62, rx: 5 }),
    s("text", { x: 8, y: 32 }, "back"), s("text", { x: 234, y: 32, "text-anchor": "end" }, "down"), s("text", { x: (a + b) / 2, y: 120, "text-anchor": "middle" }, "top of the swing"));
  return [h("figure", null, face, h("figcaption", null, `Face within ${tol}° of square (drawn six times wider)`)), h("figure", null, tempo, h("figcaption", null, `Back takes ${f1(ratio)} times as long as down, give or take ${pct} %`))];
}

/** The goals form. opts.onSaved() after a save (Settings: nothing; the sheet: close and re-render). */
function goalsForm(set, opts = {}) {
  const g = set.goals, d = set.goal_defaults || {};
  const num = (k, step, min, max, unit) => h("label", { class: "field" }, METRIC_LABEL[k],
    h("span", { class: "num-in" }, h("input", { type: "number", name: k, step, min, max, value: g[k] ?? "", inputmode: "decimal", placeholder: k === "speed_target_mph" ? "none" : "" }), h("small", null, unit)));
  const confirmed = h("input", { type: "checkbox", name: "tempo_confirmed" });
  confirmed.checked = !!g.tempo_confirmed;
  const msg = h("span", { class: "small muted", role: "status" });
  const picture = h("div", { class: "goal-pics" });
  const form = h("form", { class: "goals-form" }, picture,
    h("div", { class: "grid form-grid" },
      num("tempo_ratio", 0.1, 1, 6, ": 1"), num("tempo_tol_pct", 1, 1, 30, "%"),
      num("face_tol_deg", 0.5, 0.5, 15, "°"), num("speed_target_mph", 1, 10, 150, "mph")),
    h("label", { class: "row small", style: "margin-top:12px" }, confirmed, "I've confirmed the tempo target (it shows as unconfirmed until then)"),
    h("div", { class: "row", style: "margin-top:14px" }, h("button", { class: "primary", type: "submit" }, "Save goals"),
      h("button", { type: "button", onclick: async () => { await saveSettings({ goals: { ...d } }); opts.onSaved ? opts.onSaved() : route(); } }, "Reset to defaults"), msg));
  const paint = () => {
    const v = (k) => { const x = parseFloat(form.elements[k].value); return isNum(x) && x > 0 ? x : null; };
    picture.replaceChildren(...goalPictures(v("face_tol_deg") ?? g.face_tol_deg, v("tempo_ratio") ?? g.tempo_ratio, v("tempo_tol_pct") ?? g.tempo_tol_pct));
  };
  form.addEventListener("input", paint);
  paint();
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const out = { tempo_confirmed: confirmed.checked };
    for (const k of ["tempo_ratio", "tempo_tol_pct", "face_tol_deg", "speed_target_mph"]) {
      const v = form.elements[k].value.trim();
      out[k] = v === "" ? (k === "speed_target_mph" ? null : g[k]) : +v;
    }
    const r = await saveSettings({ goals: out });
    msg.textContent = r.ok ? "Saved." : r.error || "Could not save.";
    msg.className = "small " + (r.ok ? "muted" : "bad");
    if (r.ok && opts.onSaved) opts.onSaved();
  });
  return form;
}
const METRIC_LABEL = { tempo_ratio: "Tempo target", tempo_tol_pct: "Tempo within ±", face_tol_deg: "Face at impact within ±", speed_target_mph: "Club speed target" };

/** The Goals sheet: the same form in a sheet; saving closes it and re-renders the page. */
async function openGoalsSheet() {
  const s = await getSettings();
  let close = () => {};
  const form = goalsForm(s, { onSaved: () => { close(); route(); } });
  close = openSheet("Goals", h("div", null, h("p", { class: "muted small", style: "margin:0 0 12px" },
    "The goal rows, verdicts and tips check each swing against these. Saved on the Mac, for every device."), form));
}

export { goalsForm, openGoalsSheet };
