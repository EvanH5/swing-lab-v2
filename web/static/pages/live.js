// Today while a session records: the live view, a full-screen display to read from the ball. The last swing's number
// as large as the screen allows, a ring for the board's state (press the button / hold still / armed / swing), the
// verdict and rows, a strip of the session's swings, Cancel arming and the two-click Finish. Same events and finish as Lab · Record
// (live/recorder.js); the screen is kept awake while it's open.
import { api } from "../core/api.js";
import { h } from "../core/dom.js";
import { clock, clubName, f0, f1, f2, isNum } from "../core/fmt.js";
import { route } from "../core/router.js";
import { getSettings } from "../core/settings.js";
import { S, refreshSessions, swingHref } from "../core/state.js";
import { finishButton, followEvents, keepAwake, startSession } from "../live/recorder.js";
import { verdict } from "../tips.js";
import { setRecDot } from "../ui/shell.js";
import { teeNext } from "../ui/tee.js";
import { clubPicker } from "../ui/clubpicker.js";
import { goalRow, onGoal, speedOf, tempoOf } from "../ui/goalrows.js";
import { openSheet } from "../ui/sheet.js";
import { V2_CHECKED, isV2 } from "../ui/v2.js";

const STATE = {
  start: ["ready", "Press the club button at address."],
  arming: ["arming", "Hold still…"],
  armed: ["armed", "Armed: swing when ready."],
  swing_begin: ["swing", "Swing!"],
  arm_abort: ["ready", "Arming ended: press the button again."],
  error: ["error", null],
  ble: ["ready", null],
};

async function pageLive(main, st) {
  const cleanup = S.cleanup, settings = await getSettings();
  if (cleanup.gone) return;
  const g = settings.goals;
  let current = st.session, last = null, swings = [];
  const release = keepAwake();
  setRecDot(true);
  S.cleanup.push(release);

  const stateEl = h("div", { class: "live-state", role: "status", "aria-live": "polite" });
  const heroNum = h("div", { class: "hero-num serif" }, "–");
  const heroUnit = h("span", { class: "hero-unit" });
  const heroLabel = h("div", { class: "overline" }, "WAITING FOR THE FIRST SWING");
  const heroBody = h("div");
  const listHost = h("div", { class: "live-film" });
  const err = h("div");
  const chips = h("p", { class: "live-chips" });

  const fin = finishButton({
    getCurrent: () => current,
    onFinished: (name, msg) => {
      msg.replaceChildren(h("span", { class: "tag good" }, "saved"));
      main.querySelector(".live-scene .scene-in").prepend(h("div", { class: "note" }, `Session ${name} saved. `,
        h("a", { href: "#/", onclick: () => setTimeout(route, 0) }, "Back to Today")));
    },
    onError: (text) => err.replaceChildren(h("div", { class: "note bad", style: "margin-top:8px" }, text)),
  });
  const cancel = h("button", { title: "Cancel the current arming", onclick: async () => {
    // v1 cancels with x; on v2 x is the sensor self-test and a = arm / cancel (like the button), so
    // a v2 only gets it while it's arming or armed (a would arm an idle board)
    const v1 = S.rec.status && S.rec.status.board === "v1";
    if (!v1 && !/st-(arming|armed)/.test(stateEl.className)) { err.replaceChildren(h("div", { class: "note", style: "margin-top:8px" }, "Not arming: nothing to cancel.")); return; }
    const r = await api("/api/record/cmd", { cmd: v1 ? "x" : "a" });
    err.replaceChildren(r.ok ? "" : h("div", { class: "note bad", style: "margin-top:8px" }, r.error));
  } }, "Cancel arming");

  main.classList.add("page-wide");
  const ring = h("div", { class: "live-ring" }, h("i", { "aria-hidden": "true" }), stateEl);
  main.append(h("section", { class: "scene live-scene live-card" }, h("div", { class: "scene-in" },
    h("div", { class: "live-top" },
      h("div", null, h("h1", null, h("span", { class: "live-dot", "aria-hidden": "true" }), clubName(st.club) || "Live session"), chips),
      h("div", { class: "row" }, fin.msg, fin.btn)),
    h("div", { class: "live-main" },
      h("div", { class: "live-read" }, heroLabel, h("div", { class: "hero" }, heroNum, heroUnit)), ring),
    heroBody, listHost,
    h("div", { class: "live-foot" }, cancel, h("a", { class: "btn", href: "#/lab/record" }, "All controls (Lab)"), h("span", { class: "row" }, h("span", { class: "small" }, "Next balls"), teeNext()), err))));

  const setState = (kind, text) => {
    const s = STATE[kind] || ["ready", text];
    stateEl.className = "live-state st-" + s[0];
    ring.dataset.state = s[0];
    stateEl.textContent = (kind === "error" ? text : s[1]) || text || "";
  };
  setState("start");

  const paintChips = (status) => {
    const last2 = swings.length ? swings[swings.length - 1] : null;
    const n = status.swings ?? swings.length;
    chips.textContent = [`${n} swing${n === 1 ? "" : "s"}`, status.board ? (status.board === "v1" ? "v1 board" : status.board === "v2" ? "v2.0 board" : "board not identified yet") : null,
      last2 && isNum(last2.v2_battery_v) ? `battery ${f2(last2.v2_battery_v)} V` : null, status.port === "ble" ? "Bluetooth" : "USB"].filter(Boolean).join(" · ");
  };

  const paintLast = () => {
    if (!last) return;
    const ctx = { goals: g, day: swings };
    const v2 = isV2(last);
    const sp = speedOf(last), tp = tempoOf(last);
    heroLabel.textContent = `SWING ${last.swing} · ${clock(last.time)}`;
    heroNum.classList.remove("in"); void heroNum.offsetWidth; heroNum.classList.add("in");          // plays again for each swing
    heroNum.textContent = v2 && isNum(sp) ? f1(sp) : isNum(tp) ? f2(tp) : "–";
    heroUnit.textContent = v2 && isNum(sp) ? (V2_CHECKED.v2_speed_c_mps ? "mph" : "mph, estimate") : isNum(tp) ? ": 1 tempo" : "";
    const tip = verdict(last, { goals: g, day: swings, checked: (k) => !!V2_CHECKED[k] });
    heroBody.replaceChildren(
      h("div", { class: "live-say" }, h("p", { class: "verdict" }, tip.verdict, tip.estimate ? h("span", { class: "est" }, "estimate") : null), h("p", null, tip.tip), h("a", { class: "btn", href: swingHref(last.session, last.swing) }, "Open the swing")),
      h("div", { class: "grows" }, (v2 ? ["face", "tempo"] : ["backswing", "downswing"]).map((k) => goalRow(k, last, ctx, { context: true }))));

  };
  const paintList = () => {
    const get = swings.some((x) => isNum(speedOf(x))) ? speedOf : tempoOf, all = swings.map(get).filter(isNum), ctx = { goals: g, day: swings };
    if (!all.length) { listHost.replaceChildren(); return; }
    const lo = Math.min(...all), hi = Math.max(...all), show = swings.slice(-24);
    listHost.replaceChildren(...show.map((x) => {
      const v = get(x), tall = isNum(v) ? 0.35 + 0.65 * (hi > lo ? (v - lo) / (hi - lo) : 0.5) : 0.15, on = isNum(tempoOf(x)) && onGoal(x, ctx), text = isNum(v) ? (get === speedOf ? f0(v) : f1(v)) : "–";
      return h("a", { href: swingHref(x.session, x.swing), class: (on ? "good" : "") + (x === last ? " now" : ""), "aria-label": `Swing ${x.swing}: ${text}${get === speedOf ? " mph" : " to 1"}${on ? ", on goal" : ""}` },
        h("b", null, text), h("i", { style: `--t:${tall.toFixed(2)}` }), h("span", null, x.swing));
    }));
    listHost.scrollLeft = 1e6;
  };
  const loadSwings = async (session, newest) => {
    const d = await api(`/api/session/${encodeURIComponent(session)}`);
    if (!d.swings) return;
    swings = d.swings;
    last = (newest && swings.find((x) => x.swing === newest)) || swings[swings.length - 1] || null;
    paintLast(); paintList(); paintChips(S.rec.status || {});
  };
  if (current) loadSwings(current);
  S.rec.status = st;
  paintChips(st);
  followEvents({
    onEvent: (ev) => {
      if (ev.kind === "start" && !current) current = ev.session;
      if (STATE[ev.kind]) setState(ev.kind, ev.text);
      // Bluetooth: say when the club is being looked for, connects or drops (not every message)
      if (ev.kind === "ble" && /^(Looking|Reconnecting|Connected|Connection lost)/.test(ev.text)) setState("ble", ev.text);
      if (ev.kind === "swing" && ev.session === current) {
        setState("start");
        stateEl.textContent = `Swing ${ev.swing} saved. Press the button for the next one.`;
        loadSwings(ev.session, ev.swing); refreshSessions();
      }
      if (ev.kind === "stop" && ev.session === current) fin.markFinished(ev.session);
    },
    onStatus: (status) => { S.rec.status = status; paintChips(status); setRecDot(status.active); },
  });
}

/** Start recording (Player): club + board, the rest as Lab · Record's defaults (vault Session log, test-log row). */
async function startRecordingSheet() {
  const ports = await api("/api/ports").catch(() => ({ ports: [], pyserial: false }));
  const club = clubPicker();
  const ble = ports.ble && ports.ble.available ? ports.ble : null;
  const port = h("select", { "aria-label": "Board" }, (ports.ports.length ? ports.ports : ble ? [] : [""]).map((p) => h("option", { value: p }, p ? "USB · " + p.replace("/dev/cu.", "") : "(no board found)")),
    ble ? h("option", { value: ble.port }, `Bluetooth · ${ble.name} (v2 club)`) : null);
  port.value = ports.default || ports.ports[0] || (ble ? ble.port : "");
  const msg = h("div");
  const problems = [];
  if (!ports.pyserial && !ble) problems.push("pyserial isn't installed for this Python: pip3 install pyserial, then restart Swing Lab.");
  if (!ports.ports.length && !ble) problems.push("No board found. Plug in the USB cable, then try again.");
  const body = h("div", { class: "start-form" },
    problems.map((p) => h("div", { class: "note warn", style: "margin-bottom:10px" }, p)),
    h("div", { class: "field" }, "Club", club.el),
    h("div", { class: "field", style: "margin-top:12px" }, "Ball on a tee", teeNext()),
    h("label", { class: "field", style: "margin-top:12px" }, "Board", port),
    h("p", { class: "muted small", style: "margin:12px 0 0" }, "Adds the session to the vault's Session log and a test-log row, like the launcher. Notes, raw capture and the cameras are on Lab · Record."),
    msg);
  openSheet("Start recording", body, [
    { label: "More options", onclick: () => { location.hash = "#/lab/record"; } },
    { label: "● Start", primary: true, onclick: async () => {
      msg.replaceChildren(h("div", { class: "note", style: "margin-top:10px" }, port.value === "ble" ? "Looking for the club over Bluetooth (press its button if it's asleep)…" : "Opening the port (the board resets, about 2 s)…"));
      const r = await startSession({ port: port.value, club: club.get() });
      if (!r.ok) { msg.replaceChildren(h("div", { class: "note bad", style: "margin-top:10px" }, r.error || "Could not start.")); return false; }
      if (location.hash === "#/" || location.hash === "") route(); else location.hash = "#/";
    } },
  ]);
}

export { pageLive, startRecordingSheet };
