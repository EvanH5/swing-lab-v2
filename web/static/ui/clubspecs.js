// Clubs (Settings): each club's length, only where it isn't standard (the typical length shows
// faint); loft, lie and where the hands hold the grip use the club's standard values (user,
// 2026-11-26: the clubs will be standard; the assembled club's own measurements go in once it's
// measured). Also how long the club stays armed, and the clubhead model (the 3D replay's head; a chosen one
// also tells the board where its sensor sits, swinglab/clubs.py board_settings). Saved on the Mac
// (/api/settings club_specs, arm_timeout_s, head_model); swinglab/clubs.py club_spec reads them.
import { api } from "../core/api.js";
import { h, s as svg } from "../core/dom.js";
import { saveSettings } from "../core/settings.js";
import { clubKey } from "./clubpicker.js";

const FIELDS = [["length_in", "Length", "in", 0.25]];

/** The bag: every club side by side, its length to scale. at(key) -> inches; pressing one goes to its length. */
function bagPicture(clubs, at, own, go) {
  const kind = (k) => (/putter/.test(k) ? "putter" : /driver|wood/.test(k) ? "wood" : /hybrid/.test(k) ? "hybrid" : "iron");
  const G = 62, H = 330, K = 6.2, base = H - 44, W = clubs.length * G + 10;
  const HEAD = { wood: "M-3 0C-20 -3 -27 6 -25 12C-22 19 4 19 5 9L4 0Z", hybrid: "M-3 0C-15 -1 -22 7 -20 13C-17 17 4 17 5 9L4 0Z", iron: "M-3 -3L4 -3L5 13C-3 18 -17 18 -20 14C-21 9 -10 5 -3 -3Z", putter: "M-22 6H7V14H-22Z" };
  const pic = svg("svg", { viewBox: `0 0 ${W} ${H}`, class: "bag", role: "group", "aria-label": "Your clubs, to scale" }, svg("path", { class: "bag-floor", d: `M0 ${base + 18}H${W}` }));
  clubs.forEach((c, i) => {
    const x = i * G + G / 2 + 12, len = at(c.key) || 36, top = base + 14 - len * K;
    const go1 = () => go(c.key), g = svg("g", { class: "bag-club" + (own(c.key) ? " own" : ""), "data-key": c.key, role: "button", tabindex: -1, "aria-label": `${c.name}, ${len} inches` },
      svg("rect", { x: x - G / 2 - 6, y: 0, width: G, height: H, fill: "transparent" }), svg("path", { class: "bag-shaft", d: `M${x} ${top}V${base}` }), svg("path", { class: "bag-grip", d: `M${x} ${top}v52` }),
      svg("path", { class: "bag-head", d: HEAD[kind(c.key)], transform: `translate(${x} ${base})` }), svg("text", { x: x - 6, y: H - 6, "text-anchor": "middle" }, short(c.name)), svg("text", { class: "bag-len", x: x - 6, y: top - 8, "text-anchor": "middle" }, `${len}"`));
    g.addEventListener("click", go1);
    pic.append(g);
  });
  return pic;
}
const short = (n) => { const m = /^(\d+)[ -]?(wood|hybrid|iron)$/i.exec(n); return m ? m[1] + m[2][0].toUpperCase() : ({ driver: "Driver", putter: "Putter", "pitching wedge": "PW", "approach wedge": "AW", "sand wedge": "SW", "lob wedge": "LW" })[n.toLowerCase()] || (n.length > 8 ? n.slice(0, 7) + "…" : n); };

function clubSpecsForm(s) {
  const mine = s.club_specs || {};
  const typical = s.club_typical || [];
  const fallback = typical.find((c) => c.key === "approachwedge") || typical[0] || {};
  const custom = ((s.ui && s.ui.clubs) || []).filter((c) => !typical.some((t) => t.key === clubKey(c)));
  const lastKey = clubKey(s.ui && s.ui.last_club);
  const clubs = [...typical.map((t) => ({ name: t.name, key: t.key, typ: t })),
    ...custom.map((c) => ({ name: c, key: clubKey(c), typ: null }))];
  // the club in use first
  clubs.sort((a, b) => (b.key === lastKey) - (a.key === lastKey));

  const inputs = new Map();
  const rows = clubs.map((c) => {
    const own = mine[c.key] || {};
    const cells = FIELDS.map(([f, label, unit, step]) => {
      const lim = (s.club_limits || {})[f] || [0, 100];
      const ph = c.typ ? c.typ[f] : fallback[f];
      const inp = h("input", { type: "number", step, min: lim[0], max: lim[1], inputmode: "decimal", value: own[f] ?? "",
        placeholder: ph ?? "", "aria-label": `${c.name} ${label.toLowerCase()} (${unit})`, class: "spec-in" });
      inputs.set(`${c.key}|${f}`, inp);
      return h("td", null, inp);
    });
    const tag = h("span", { class: own.length_in ? "tag good" : "tag" }, own.length_in ? "yours" : c.typ ? "standard" : "assumed");
    return h("tr", { "data-key": c.key, class: c.key === lastKey ? "current" : null },
      h("th", { scope: "row" }, c.name, c.key === lastKey ? h("small", { class: "muted" }, " · in use") : null), ...cells,
      h("td", { class: "spec-tag" }, tag));
  });

  const arm = h("input", { type: "number", step: 5, min: 10, max: 600, inputmode: "numeric", value: s.arm_timeout_s ?? "",
    placeholder: 60, class: "spec-in", "aria-label": "Stay armed without a swing (s)" });
  const model = h("select", { "aria-label": "Clubhead model" }, h("option", { value: "" }, "Newest in hardware/cad"));
  let models = [];
  api("/api/headmodels").then((r) => {
    models = r.models || [];
    for (const m of r.models || []) model.append(h("option", { value: m.id }, `${m.name} (${m.folder})${m.frame_assumed ? ": frame assumed" : ""}`));
    model.value = s.head_model || "";
    paintNote();
  }).catch(() => {});

  // a chosen head with a sensor pose file also goes to the club: it then works out the club's angles
  const sensorNote = h("small", { class: "muted", id: "head-sensor-note" });
  const paintNote = () => {
    const m = models.find((x) => x.id === model.value);
    sensorNote.textContent = !model.value ? "Pick the head once the electronics are in it: the club then knows where its sensor sits."
      : m && m.sensor ? "Tells the club its sensor sits in this head, the next time it connects over Bluetooth here. Back on the bench: choose “Newest” and connect once."
        : m ? "Drawing only: this head has no sensor position file." : "";
  };
  model.addEventListener("change", paintNote);
  paintNote();

  const msg = h("span", { class: "small muted", role: "status" });
  const bagHost = h("div", { class: "bag-wrap" }), order = [...clubs].sort((a, b) => ((b.typ || {}).length_in || 0) - ((a.typ || {}).length_in || 0));
  const typed = (k) => inputs.get(`${k}|length_in`), paintBag = () => bagHost.replaceChildren(bagPicture(order, (k) => parseFloat(typed(k).value || typed(k).placeholder), (k) => !!typed(k).value, (k) => { typed(k).focus({ preventScroll: true }); typed(k).scrollIntoView({ block: "nearest" }); }));
  paintBag();
  const form = h("form", { class: "club-specs" }, bagHost,
    h("div", { class: "tbl-wrap" }, h("table", { class: "compact spec-table" },
      h("thead", null, h("tr", null, h("th", null, "Club"), h("th", null, "Length (in)"), h("th", null, ""))),
      h("tbody", null, rows))),
    h("div", { class: "grid form-grid", style: "margin-top:14px" },
      h("label", { class: "field" }, "Stay armed without a swing", h("span", { class: "num-in" }, arm, h("small", null, "s (10–600, the club's default 60)"))),
      h("label", { class: "field" }, "Clubhead model", model, sensorNote)),
    h("div", { class: "row", style: "margin-top:14px" }, h("button", { class: "primary", type: "submit" }, "Save clubs"), msg));

  form.addEventListener("input", paintBag);
  const mark = (e) => { const tr = e.target.closest("tr[data-key]"); for (const g of bagHost.querySelectorAll(".bag-club")) g.classList.toggle("on", !!tr && e.type === "focusin" && g.dataset.key === tr.dataset.key); };
  form.addEventListener("focusin", mark); form.addEventListener("focusout", mark);
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const specs = {}, cur = s.club_specs || {};
    for (const c of clubs) {
      const row = { name: c.name };
      let any = false;
      for (const [f] of FIELDS) {
        const v = inputs.get(`${c.key}|${f}`).value.trim();
        if (v !== "") { row[f] = +v; any = true; }
      }
      if (any) specs[c.name] = row;
      else if (cur[c.key]) specs[c.name] = null;        // emptied: back to typical
    }
    const r = await saveSettings({ club_specs: specs, arm_timeout_s: arm.value.trim() === "" ? null : +arm.value, head_model: model.value });
    msg.textContent = r.ok ? "Saved. Replays use these from now on." : r.error || "Could not save.";
    msg.className = "small " + (r.ok ? "muted" : "bad");
    if (r.ok) {
      Object.assign(s, r);
      for (const tr of form.querySelectorAll("tbody tr")) {
        const own = (r.club_specs || {})[tr.dataset.key];
        const tag = tr.querySelector(".spec-tag .tag");
        const typ = clubs.find((c) => c.key === tr.dataset.key).typ;
        tag.className = own && own.length_in ? "tag good" : "tag";
        tag.textContent = own && own.length_in ? "yours" : typ ? "standard" : "assumed";
      }
    }
  });
  return form;
}

export { clubSpecsForm };
