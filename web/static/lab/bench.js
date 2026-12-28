// Lab · Bench tests: walks through the bench tests one at a time, records each part as a session (club "bench"),
// and shows the checks web/bench.py makes from the session's files. #/lab/bench/<test id>.
import { api } from "../core/api.js";
import { h } from "../core/dom.js";
import { fmtWhen } from "../core/fmt.js";
import { S, refreshSessions } from "../core/state.js";
import { followEvents, startSession } from "../live/recorder.js";
import { statusIcon } from "../ui/goalrows.js";
import { boardDrawing } from "./scope.js";

const KEY = (id) => "swinglab_bench_" + id;
const load = (id) => { try { return JSON.parse(localStorage.getItem(KEY(id)) || "{}"); } catch (_) { return {}; } };
const keep = (id, v) => { try { localStorage.setItem(KEY(id), JSON.stringify(v)); } catch (_) { /* private window */ } };
const WORD = { pass: "Passed", fail: "Failed", open: "Not finished" };
// the parts of the electronics each test looks at (scope.js draws them)
const LOOKS_AT = { 0: ["usb", "chip", "flash", "sensor"], 9: ["sensor", "button", "led"], 10: ["usb", "flash", "led"], 14: ["radio", "flash", "button"],
  "12a": ["battery", "led", "radio"], 13: ["battery", "button", "chip"], "12c": ["battery", "radio"] };
const TAG = { pass: "good", fail: "bad", open: "" };
const verdictTag = (v) => h("span", { class: "tag " + TAG[v] }, WORD[v]);
const icon = (ok) => {
  const el = statusIcon(ok === true ? "good" : ok === false ? "warn" : "none");
  el.setAttribute("aria-label", ok === true ? "passed" : ok === false ? "failed" : "no data yet");
  return el;
};

async function pageBench(main, id) {
  const [over, ports, st] = await Promise.all([api("/api/bench"), api("/api/ports"), api("/api/record/status")]);
  S.rec.status = st;
  const last = (t) => t.history[t.history.length - 1];
  const next = over.tests.find((t) => !last(t) || last(t).verdict !== "pass") || over.tests[0];
  const test = over.tests.find((t) => t.id === id) || next;
  main.append(h("div", { class: "page-head" }, h("div", null, h("h1", null, "Bench tests"),
    h("p", { class: "lede" }, "What is left to check before the electronics go into the club head, in order. The recorded data decides whether a test passes."))));
  const list = h("nav", { class: "card bench-list", "aria-label": "Bench tests" }, over.tests.map((t) => h("a", {
    href: "#/lab/bench/" + t.id, class: t === test ? "on" : "", "aria-current": t === test ? "page" : null },
    icon(last(t) ? (last(t).verdict === "pass" ? true : last(t).verdict === "fail" ? false : null) : null),
    h("span", null, h("b", null, t.id === "0" ? t.title : `${t.id}. ${t.title}`), h("span", { class: "muted small" }, last(t) ? `${WORD[last(t).verdict]} ${fmtWhen(last(t).saved)}` : "Not done yet")))),
    h("p", { class: "muted small" }, over.earlier));
  const body = h("div", { class: "bench-body" });
  main.append(h("div", { class: "bench-grid" }, list, body));
  testView(body, test, ports);
}

function testView(body, t, ports) {
  const inputs = load(t.id);
  let alive = true, live = !!(S.rec.status && S.rec.status.active), running = false, judgeTimer = 0;
  S.cleanup.push(() => { alive = false; clearTimeout(judgeTimer); });
  const mine = () => live && (S.rec.status.notes || "").startsWith(`Guided bench test ${t.id}:`);
  const err = h("div", { "aria-live": "polite" });
  const say = (text, cls = "bad") => err.replaceChildren(text ? h("div", { class: "note " + cls, style: "margin-top:12px" }, text) : "");

  // ---- the checks, judged again whenever something changed
  const checks = h("div");
  let verdict = "open";
  async function judge() {
    const r = await api("/api/bench/judge", { test: t.id, inputs }).catch(() => null);
    if (!alive || !r || !r.ok) return;
    verdict = r.verdict;
    checks.replaceChildren(
      h("div", { class: "card-head" }, h("h2", null, "Checks"), r.checks.length ? verdictTag(r.verdict) : null),
      r.checks.length ? h("ul", { class: "bench-checks" }, r.checks.map((c) => h("li", { class: c.ok === false ? "bad" : "" }, icon(c.ok),
        h("span", { class: "nm" }, c.name), h("span", { class: "got" }, c.got), h("span", { class: "want muted small" }, c.want))))
        : h("p", { class: "muted" }, "They fill in once the test has recorded something."),
      r.extra.map((x) => h("p", { class: "small" }, x)),
      r.sessions.length ? h("p", { class: "muted small" }, "Recorded in ", r.sessions.map((s, i) => [i ? ", " : "", h("a", { href: "#/s/" + s.name }, s.name), ` (${s.link})`])) : "");
    save.disabled = !r.checks.length || live;
  }
  const judgeSoon = () => { clearTimeout(judgeTimer); judgeTimer = setTimeout(judge, 400); };

  // ---- recording
  const usbPort = ports.default || (ports.ports || [])[0] || "";
  const ctl = h("div", { class: "row bench-ctl" });
  const con = h("div", { class: "console", hidden: true });
  const print = (text) => { con.hidden = false; con.append(h("div", null, text)); while (con.childNodes.length > 200) con.firstChild.remove(); con.scrollTop = con.scrollHeight; };
  const waits = [];
  let saving = 0;                                               // a report is arriving: finishing now would cut its tail off
  const setSaving = (on) => { clearTimeout(saving); saving = on ? setTimeout(() => setSaving(false), 20000) : 0; if (alive && !running) draw(); };
  S.cleanup.push(() => clearTimeout(saving));
  const send = async (cmd) => { const r = await api("/api/record/cmd", { cmd }); if (!r.ok) say(r.error); return r.ok; };
  const answer = (re, s) => new Promise((ok) => {
    const w = { re, ok };
    waits.push(w);
    setTimeout(() => { const i = waits.indexOf(w); if (i >= 0) { waits.splice(i, 1); ok(false); } }, s * 1000);
  });

  async function sequence(cmds) {
    running = true; draw();
    for (const [cmd, until, s] of cmds) {
      if (!alive || !mine()) break;
      const got = answer(new RegExp(until), s);
      if (!(await send(cmd))) break;
      if (!(await got) && alive) { say(`The board didn't answer "${cmd}" in ${s} seconds. Check the cable, then run the checks again.`); break; }
    }
    running = false;
    if (alive) { draw(); judge(); }
  }

  async function start(link) {
    say("");
    const port = link === "ble" ? "ble" : usbPort;
    if (link === "usb") {                                       // the board gets a new port when it is plugged in again
      const p = await api("/api/ports");
      ports = p;
      if (!p.ports.length) return say("No board on USB. Plug it in, wait a few seconds and start again.");
    }
    ctl.querySelectorAll("button").forEach((b) => { b.disabled = true; });
    const r = await startSession({ port: link === "ble" ? port : ports.default || ports.ports[0], club: "bench", notes: `Guided bench test ${t.id}: ${t.title}` });
    if (!alive) return;
    if (!r.ok) { draw(); return say(r.error || "Could not start."); }
    live = true;
    con.replaceChildren();
    draw(); follow();
    if (link === "usb" && t.start) {
      await new Promise((ok) => setTimeout(ok, 3500));          // the board waits 3 s for the port at boot
      sequence(t.start.map((c) => [c, c === "l" ? "# store:" : "# up_s:", 10]));
    }
  }

  async function finish() {
    ctl.querySelectorAll("button").forEach((b) => { b.disabled = true; });
    const r = await api("/api/record/stop", {}).catch((e) => ({ ok: false, error: e.message }));
    if (!r.ok) say(r.error);
    ended();
  }
  async function ended() {
    S.rec.status = await api("/api/record/status").catch(() => ({ active: false }));
    live = !!S.rec.status.active;
    await refreshSessions();
    if (alive) { draw(); judge(); }
  }

  function follow() {
    followEvents({
      onEvent: (ev) => {
        if (!alive) return;
        // the logger prints a board line "# sensor: ok" as "   board sensor: ok"
        const text = (ev.text || "").replace(/^\s*board (?=\S)/, "# ");
        if (["logger", "board", "ble", "error", "cmd"].includes(ev.kind) && text) print(ev.kind === "cmd" ? "> " + text : text);
        for (const w of [...waits]) if (w.re.test(text) || (ev.kind === "static" && w.re.test("STATIC_END"))) { waits.splice(waits.indexOf(w), 1); w.ok(true); }
        if (ev.kind === "swing_begin" && S.rec.status.link !== "ble") setSaving(true);
        if (/^# (stored as|not stored)/.test(text)) setSaving(false);
        if (["swing", "static", "logger", "board"].includes(ev.kind)) judgeSoon();
        if (ev.kind === "stop" && live) ended();
      },
      onStatus: (s) => { S.rec.status = s; if (live && !s.active) ended(); },
    });
  }

  function draw() {
    const kids = [];
    if (live && !mine()) kids.push(h("div", { class: "note warn" }, "Another recording is running. ", h("a", { href: "#/lab/record" }, "Finish it first"), "."));
    else if (live) {
      if (t.run) kids.push(h("button", { class: "primary", disabled: running, onclick: () => { say(""); sequence(t.run); } }, running ? "Checking…" : "Run the checks"));
      if (S.rec.status.link !== "ble") for (const [c, label] of t.buttons || []) kids.push(h("button", { disabled: running, onclick: () => send(c) }, label));
      if (t.battery) kids.push(h("button", { class: "primary", onclick: readBattery }, "Read the board"));
      kids.push(h("button", { onclick: finish, disabled: running || !!saving }, saving ? "Saving the swing…" : "Finish this part"));
      kids.push(h("span", { class: "muted small" }, `Recording ${S.rec.status.session || ""} over ${S.rec.status.link === "ble" ? "Bluetooth" : "USB"}`));
    } else if (t.link) {
      const ble = ports.ble && ports.ble.available;
      if (t.link === "usb" || t.both) kids.push(h("button", { class: t.link === "usb" ? "primary" : "", onclick: () => start("usb") }, t.both ? "Start a USB part" : "Start the test"));
      if (t.link === "ble" || t.both) kids.push(h("button", { class: t.link === "ble" ? "primary" : "", disabled: !ble, onclick: () => start("ble") }, t.both ? "Start a Bluetooth part" : "Start the test"));
      if (!ble && (t.link === "ble" || t.both)) kids.push(h("span", { class: "muted small" }, "Bluetooth isn't available to Swing Lab on this Mac."));
    }
    ctl.replaceChildren(...kids);
    save.disabled = save.disabled || live;
  }

  // ---- what only a person can see
  const changed = () => { keep(t.id, inputs); judgeSoon(); };
  const readings = h("div");
  async function readBattery() {
    const r = await api("/api/bench/battery", {});
    if (!r.ok) return say(r.error);
    say("");
    (inputs.readings = inputs.readings || []).push({ board: r.mv, meter: "" });
    changed(); drawReadings();
  }
  function drawReadings() {
    const rows = inputs.readings || [];
    readings.replaceChildren(rows.length ? h("table", { class: "bench-readings" }, h("thead", null, h("tr", null, h("th", null, "Board"), h("th", null, "Meter, mV"), h("th", null, ""))),
      h("tbody", null, rows.map((x, i) => h("tr", null, h("td", null, `${x.board} mV`),
        h("td", null, h("input", { type: "number", min: 2500, max: 4500, step: 1, value: x.meter, "aria-label": `Meter reading ${i + 1} in millivolts`, oninput: (e) => { x.meter = e.target.value; changed(); } })),
        h("td", null, h("button", { onclick: () => { rows.splice(i, 1); changed(); drawReadings(); } }, "Remove")))))) : h("p", { class: "muted small" }, "No readings yet."));
  }
  const fields = h("div", { class: "bench-fields" }, (t.inputs || []).map(([k, kind, label]) => {
    if (kind === "check") {
      const c = h("input", { type: "checkbox", onchange: (e) => { inputs[k] = e.target.checked; changed(); } });
      c.checked = !!inputs[k];
      return h("label", { class: "row tick" }, c, label);
    }
    return h("label", { class: "field" }, label, h("input", { type: "number", min: 0, step: "any", value: inputs[k] ?? "", oninput: (e) => { inputs[k] = e.target.value; changed(); } }));
  }));

  // ---- saving
  const note = h("input", { type: "text", placeholder: "anything worth remembering", maxlength: 1000 });
  const save = h("button", { class: "primary", disabled: true }, "Save the result");
  save.addEventListener("click", async () => {
    if (verdict === "open" && !save.dataset.sure) {
      save.dataset.sure = "1"; save.textContent = "Save as not finished";
      return say("Some checks have no data yet. Saving now ends this attempt, and the next one starts from zero. Press again to save it anyway.", "warn");
    }
    save.disabled = true;
    const r = await api("/api/bench/save", { test: t.id, inputs, note: note.value.trim() });
    if (!r.ok) { save.disabled = false; return say(r.error || "Could not save."); }
    keep(t.id, {});
    const { route } = await import("../core/router.js");
    route();
  });
  const past = [...t.history].reverse();

  body.append(
    h("div", { class: "card" },
      h("div", { class: "card-head" }, h("h2", null, t.id === "0" ? t.title : `Test ${t.id}. ${t.title}`)),
      h("p", { class: "why" }, t.why), LOOKS_AT[t.id] ? boardDrawing(LOOKS_AT[t.id]) : null, h("p", null, h("b", null, "You need: "), t.need),
      h("ol", { class: "bench-steps" }, t.steps.map((x) => h("li", null, x))),
      t.shell ? h("pre", { class: "bench-shell" }, t.shell) : null,
      ctl, err, con,
      t.battery ? readings : null, (t.inputs || []).length ? fields : null),
    h("div", { class: "card" }, checks,
      h("label", { class: "field", style: "margin-top:16px" }, "Note", note),
      h("div", { class: "row", style: "margin-top:12px" }, save, h("button", { onclick: judge }, "Check again"))),
    past.length ? h("div", { class: "card" }, h("div", { class: "card-head" }, h("h2", null, "Saved results")),
      past.map((r) => h("details", { class: "bench-past" }, h("summary", null, verdictTag(r.verdict), " ", fmtWhen(r.saved), r.note ? h("span", { class: "muted" }, " · " + r.note) : null),
        h("ul", { class: "bench-checks" }, r.checks.map((c) => h("li", { class: c.ok === false ? "bad" : "" }, icon(c.ok), h("span", { class: "nm" }, c.name), h("span", { class: "got" }, c.got), h("span", { class: "want muted small" }, c.want)))),
        (r.extra || []).map((x) => h("p", { class: "small" }, x))))) : "");
  if (t.battery) drawReadings();
  draw(); judge();
  if (live) follow();
}

export { pageBench };
