// Was the ball on a tee, and how high? Inches from the mat to the bottom of the ball: 0 = on the mat, null = not said
// (swinglab/tee.py). teeNext(): what the next balls get. teeRow(): one swing's, on its page, also for the day's other hits.
import { api } from "../core/api.js";
import { h } from "../core/dom.js";
import { isNum } from "../core/fmt.js";
import { getSettings, saveSettings } from "../core/settings.js";

const TEE_MOST = 4;                      // in, as in swinglab/tee.py
const inches = (v) => String(Math.round(v * 100) / 100);
const teeWords = (v) => (!isNum(v) ? "not set" : v > 0 ? `on a tee, ${inches(v)} in high` : "on the mat");

/** Not set / on the mat / on a tee, and its height. { el, get() -> inches, null, or undefined while the height typed isn't one }. onChange(what get() gives): at each change. */
function teeInput(value, onChange) {
  let kind = !isNum(value) ? "" : value > 0 ? "tee" : "mat";
  const high = h("input", { type: "number", min: "0.1", max: String(TEE_MOST), step: "0.1", inputmode: "decimal", placeholder: "1.5", "aria-label": "Tee height in inches, from the mat to the bottom of the ball", style: "width:76px", value: value > 0 ? inches(value) : "" });
  const row = h("label", { class: "row" }, high, h("span", { class: "muted small" }, "in, mat to the bottom of the ball"));
  const pick = h("select", { "aria-label": "Ball on a tee" }, [["", "Not set"], ["mat", "On the mat"], ["tee", "On a tee"]].map(([v, t]) => h("option", { value: v }, t)));
  const get = () => {
    if (!kind) return null;
    if (kind === "mat") return 0;
    const v = Number(high.value);
    return v > 0 && v <= TEE_MOST ? v : undefined;
  };
  const show = () => { row.hidden = kind !== "tee"; };
  const said = () => { if (onChange) onChange(get()); };
  pick.value = kind;
  pick.addEventListener("change", () => { kind = pick.value; show(); if (kind === "tee" && !high.value) high.focus(); said(); });
  high.addEventListener("change", said);
  show();
  return { el: h("span", { class: "row tee-in" }, pick, row), get };
}

/** The height for the next balls, kept on the Mac until it is changed. */
function teeNext() {
  const el = h("span", { class: "row" }), said = h("span", { class: "muted small", role: "status" });
  getSettings().then((s) => el.replaceChildren(teeInput(s.ui && s.ui.tee_in, async (v) => {
    if (v === undefined) { said.textContent = `Not saved yet: type a height up to ${TEE_MOST} in.`; return; }
    const r = await saveSettings({ ui: { tee_in: v } }).catch(() => null);
    said.textContent = r && r.ok ? "Kept for the next balls." : "Not saved.";
  }).el, said));
  return el;
}

/** The ball of one hit: what it was on, and a form to change it. others: the day's other hits with nothing set. onsaved: after a save. */
function teeRow(sw, others, onsaved) {
  const el = h("div", { class: "tee-row" });
  const closed = () => el.replaceChildren(h("p", { class: "muted small" }, `The ball: ${teeWords(sw.tee_in)}. `, h("button", { type: "button", class: "link small", onclick: open }, isNum(sw.tee_in) ? "Change" : "Set the tee height")));
  function open() {
    const input = teeInput(isNum(sw.tee_in) ? sw.tee_in : null), said = h("span", { class: "muted small", role: "status" }), all = h("input", { type: "checkbox" });
    const save = h("button", { type: "button", class: "btn small-btn", onclick: async () => {
      const v = input.get();
      if (v === undefined) { said.textContent = `Type a height up to ${TEE_MOST} in.`; return; }
      save.disabled = true;
      try {
        const r = await api("/api/tee", { tee_in: v, swings: [sw, ...(all.checked ? others : [])].map((x) => ({ session: x.session, swing: x.swing })) });
        if (!r.ok) throw new Error(r.error || "not saved");
        await onsaved();
      } catch (e) { said.textContent = `Not saved: ${e.message}`; save.disabled = false; }
    } }, "Save");
    el.replaceChildren(h("div", { class: "row" }, h("span", { class: "small" }, "The ball"), input.el),
      ...(others.length ? [h("label", { class: "row small" }, all, `Also for the day's ${others.length} other hit${others.length === 1 ? "" : "s"} with nothing set`)] : []),
      h("div", { class: "row" }, save, h("button", { type: "button", class: "link small", onclick: closed }, "Cancel"), said));
  }
  closed();
  return el;
}

export { TEE_MOST, teeInput, teeNext, teeRow, teeWords };
