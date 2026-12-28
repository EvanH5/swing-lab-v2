"""
Swing Lab: the guided bench tests (Lab > Bench tests), gate G1 of "v2.0 bench and build plan" in the vault.

The page records each part of a test as an ordinary session (club "bench", notes "Guided bench test 9: ..."), and this module
reads those session files back and decides. So a result can always be checked again from the raw files, a test that needs
several sessions (power cuts, USB against Bluetooth) is judged over all of them, and nothing here talks to the board.

An attempt = the sessions of that test started after its last saved result. save() appends one line to
data/bench/results.jsonl in the project folder (never changed afterwards); the raw sessions stay untouched.

Each check is {"name", "ok": True | False | None, "got", "want"}: None = not enough data yet.
A test passes when every check is True, fails when one is False, else it isn't finished.
"""
import csv
import datetime as dt
import json
import re
from pathlib import Path

NOTE = re.compile(r"^Guided bench test (\w+):")
TS = re.compile(r"^(\d{4}-\d\d-\d\dT[\d:.]+)\S*\s(.*)$")
EMPTY_MV = 3450          # power.h BATT_CRITICAL_MV: the board puts itself to sleep below this
STACK_MIN = 600          # bytes of the loop task's 4 KB that must never have been used
N_SWINGS, N_CUTS, N_WAKES, N_READINGS = 10, 4, 20, 3
STATES = [("sleep", "Asleep"), ("idle", "Awake, waiting for a connection"), ("connected", "Connected"),
          ("armed", "Armed"), ("saving", "Saving a swing"), ("sending", "Sending a swing")]
TRIGGERS = [("idle", "Slept after 10 minutes idle on battery"), ("quit", "Slept when the session was finished"),
            ("lost", "Slept 2 minutes after the connection was lost"), ("usb", "Never slept on USB power"),
            ("busy", "Never slept while armed or mid-swing")]

# cmds: [letter sent, text the board answers with when it is done, seconds to wait]. A check run sends them in turn.
TESTS = [
    dict(id="0", title="Upload check", link="usb", need="Board on USB, lying flat and still.",
         why="Shows that the new firmware runs, and that the sensor, flash and stored calibration still work.",
         steps=["Start the test, then press Run the checks.", "Keep the board still until it finishes, about a minute."],
         run=[["i", "# sensor:", 8], ["f", "# store:", 12], ["k", "# accel cal", 8], ["x", "# sensor self-test: [PF]", 15],
              ["n", "STATIC_END", 40], ["S", "# stored as swing id|# not stored|no swing captured", 40], ["m", "# up_s:", 8]]),
    dict(id="9", title="Hand swings with the soldered sensor", link="usb",
         need="Sensor power and ground soldered pin to pin. Everything taped down. Board on USB.",
         why="The sensor reset on jolts when its power went through the breadboard. This shows the soldered joints hold.",
         steps=["Start the test.", "Press the board's button and hold still until the LED says armed.",
                "Twist the breadboard fast by hand and end with a hit into your other hand.",
                f"Repeat until {N_SWINGS} swings are saved."]),
    dict(id="10", title="Power cut while saving", link="usb", need="Board on USB only, no battery.",
         why="A swing cut off mid-save must be counted once, and must never damage the swings already stored.",
         steps=["Start the test. The page asks the board what it has stored.",
                "Make a swing (or press Practice swing) and pull the USB cable while the LED is yellow. The save takes about 2 seconds.",
                "Plug in again and start the next part. Vary the moment: early, middle and late in the save.",
                f"After {N_CUTS} cuts, unplug and plug in once more with nothing being saved, and start one more part.",
                "Last, start a Bluetooth part so the page can compare the stored swings with their USB copies."],
         start=["l", "m"], both=True, buttons=[["S", "Practice swing"], ["l", "List stored swings"]]),
    dict(id="14", title="Swing Lab over Bluetooth", link="ble", need="Board on USB power.",
         why="Checks wireless recording, and that arming the club in the middle of a transfer loses nothing.",
         steps=["Start a USB part and record 3 swings, then finish it. The board keeps them to send.",
                "Start a Bluetooth part. While the LED blinks blue fast, press the board's button. The transfer pauses.",
                "Make that swing. The paused transfer then carries on by itself.",
                "Open one of the swings and check that its pages show it."],
         both=True, inputs=[["pages", "check", "The swing's pages showed the swing"]]),
    dict(id="12a", title="Battery reading and charge light", link="ble",
         need="Battery wired and its polarity checked with the meter. USB unplugged for the readings.",
         why="The battery percentage is only as good as the voltage the board reads.",
         steps=["Start the test over Bluetooth and unplug USB.", "Measure at the BAT pads and press Read the board at the same moment. Type in the meter's value.",
                f"Repeat at {N_READINGS} or more different charge levels, letting the battery run down in between. Do this before the discharge log, which keeps the board's Bluetooth to itself.",
                "Plug in USB and watch the light: red while charging, green when full."],
         battery=True, inputs=[["red", "check", "Red while charging"], ["green", "check", "Green when full"]]),
    dict(id="13", title="Sleep and current", link=None, need="Meter in series with the battery, on a fixed range. USB unplugged.",
         why="Gives the battery life, and shows that the club always wakes.",
         steps=["Let the club sleep in each of the ways below and tick what happened.",
                f"Wake it with the button {N_WAKES} times and count the times it woke.",
                "Write down the current in each state. Keep a clip lead across the meter while the board starts, and take it off to read."],
         inputs=[[k, "check", t] for k, t in TRIGGERS] + [["tries", "number", "Wake tries"], ["wakes", "number", "Times it woke"]]
         + [["ma_" + k, "number", t + ", mA"] for k, t in STATES] + [["mah", "number", "Battery size, mAh"]]),
    dict(id="12c", title="Discharge log", link=None, need="A full battery. USB unplugged. Finish any open session first.",
         why="Gives the real battery percentage curve, and shows the club puts itself to sleep when empty.",
         steps=["Run this command in Terminal, from the repository folder, and leave it until the club goes to sleep.",
                "Come back here afterwards. The page reads the log."],
         shell='python3 logger/ble_logger.py --club bench --notes "Guided bench test 12c: discharge log" --status-every 30 --auto-arm 45'),
]
BY_ID = {t["id"]: t for t in TESTS}
EARLIER = "Tests 1 to 8 and 11 passed on the breadboard in November. Test 9 ran, but the sensor reset on jolts."


# ---------------------------------------------------------------- reading a session
def _epoch(s):
    try:
        return dt.datetime.fromisoformat(s).timestamp()
    except (TypeError, ValueError):
        return None


def _rows(p):
    try:
        with open(p, newline="", encoding="utf-8", errors="replace") as f:
            return list(csv.DictReader(f))
    except OSError:
        return []


class Sess:
    def __init__(self, d, meta):
        self.dir, self.name, self.notes = d, d.name, meta.get("notes") or ""
        self.start = _epoch(meta.get("start"))
        self.ble = meta.get("source") == "ble"
        self.lines = []                                   # (epoch or None, text), without the data rows of a report
        try:
            text = (d / "serial.log").read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        for l in text.splitlines():
            m = TS.match(l)
            if m and m.group(2)[:1] in "#>SRC":
                self.lines.append((_epoch(m.group(1)), m.group(2)))
        self.ble = self.ble or any(t.startswith("# BLE connected") for _, t in self.lines)
        self.swings, self.statics = _rows(d / "swings.csv"), _rows(d / "statics.csv")

    @property
    def real(self):
        return [r for r in self.swings if "dry run" not in (r.get("fw") or "")]

    def find(self, pat):
        return [m for _, t in self.lines for m in [re.search(pat, t)] if m]

    def last(self, pat):
        m = self.find(pat)
        return m[-1] if m else None

    def count(self, pat):
        return len(self.find(pat))

    @property
    def stored_ids(self):
        """USB: logger's swing number -> the board's id, from the "stored as" line that follows each report."""
        out, n = {}, 0
        for _, t in self.lines:
            n += t == "SWING_END"
            m = re.match(r"# stored as swing id (\d+) \(", t)
            if m and n:
                out[n] = int(m.group(1))
        return out


def sessions(raw, test, after=None):
    """This attempt's sessions, oldest first."""
    out = []
    for p in Path(raw).glob("*/session.json"):
        try:
            meta = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        m = NOTE.match(meta.get("notes") or "")
        t = _epoch(meta.get("start"))
        if m and m.group(1) == test and t and (after is None or t > after):
            out.append(Sess(p.parent, meta))
    return sorted(out, key=lambda s: s.start)


def usb_ids(raw):
    """Ids of every swing a guided bench test recorded over USB: a Bluetooth part may fetch these to compare them."""
    return {i for t in BY_ID for s in sessions(raw, t) if not s.ble for i in s.stored_ids.values()}


def usb_copy(raw, lines):
    """The session that already has these raw rows from USB, or None. The same swing gives the same file."""
    size = sum(len(l) + 1 for l in lines)
    for p in Path(raw).glob("*/raw_*.csv"):
        try:
            if abs(p.stat().st_size - size) > 2 * len(lines) or p.read_text(encoding="utf-8", errors="replace").splitlines() != lines:
                continue
            if not Sess(p.parent, json.loads((p.parent / "session.json").read_text(encoding="utf-8"))).ble:
                return p.parent.name
        except (OSError, ValueError):
            continue
    return None


# ---------------------------------------------------------------- judging
def chk(name, ok, got="", want=""):
    return {"name": name, "ok": ok, "got": str(got), "want": want}


def _n(v):
    try:
        f = float(v)
        return f if f == f and abs(f) != float("inf") else None
    except (TypeError, ValueError):
        return None


def _zero(name, rows, keys):
    """Every row reports 0 (or doesn't have the key: the board leaves some out when they are 0)."""
    if not rows:
        return chk(name, None, "no data yet", "0")
    tot = sum(int(_n(r.get(k)) or 0) for r in rows for k in keys)
    return chk(name, tot == 0, tot, "0")


def j_upload(ss, inp, ctx):
    s = ss[-1] if ss else None
    if not s:
        return []
    def has(name, pat, good, want):
        m = s.last(pat)
        return chk(name, None if not m else m.group(1).strip() == good, m.group(1).strip() if m else "no answer yet", want)
    fw = s.last(r"(swing_lab_v2 \d+\.\d+\.\d+)")
    st = s.statics[-1:]
    stack = s.last(r"# loop_stack_free_bytes: (\d+)")
    dry = any("dry run" in (r.get("fw") or "") and r.get("raw_file") for r in s.swings)
    cal = s.last(r"# accel cal(?: \((stored)\)|: none)")
    rate = _n(st[0].get("rate_hz")) if st else None
    return [
        chk("Firmware on the board", None if not fw else fw.group(1) == ctx.get("fw"), fw.group(1) if fw else "not seen yet", ctx.get("fw") or "the current version"),
        has("Sensor answers", r"# WHO_AM_I=(0x\w+)", "0x73", "0x73"),
        has("Sensor settings", r"# sensor: (.+)", "ok", "ok"),
        has("Flash and swing store", r"# flash: .*, (store ok|FAILED)", "store ok", "store ok"),
        chk("Stored calibration", None if not cal else bool(cal.group(1)), "" if not cal else "stored" if cal.group(1) else "none", "stored"),
        has("Sensor self-test", r"# sensor self-test: (PASS|FAIL)", "PASS", "PASS"),
        chk("Sample rate", None if rate is None else 1850 <= rate <= 2010, f"{rate:.0f} Hz" if rate else "no still test yet", "about 1,930 Hz"),
        _zero("Lost samples in the still test", st, ("timestamp_gaps", "fifo_overruns", "bus_errors", "incomplete_rows")),
        chk("Practice swing saved with its raw data", True if dry else None, "yes" if dry else "not yet", "yes"),
        chk("Memory left for the program", None if not stack else int(stack.group(1)) >= STACK_MIN,
            f"{int(stack.group(1)):,} bytes" if stack else "not read yet", f"{STACK_MIN} bytes or more"),
    ]


def j_hand(ss, inp, ctx):
    if not ss:
        return []
    real = [r for s in ss for r in s.real]
    stored = sum(s.count(r"# stored as swing id \d+ \(") for s in ss)
    total = sum(len(s.swings) for s in ss)
    nodata = sum(s.count(r"no data from the sensor|# sensor error|# Sensor stopped|# Calibration failed") for s in ss)
    nodata += sum("cut short" in (r.get("v2_capture") or "") for r in real)
    restarts = sum(s.count(r"# sensor restarted") for s in ss) + sum(int(_n(r.get("v2_sensor_resets")) or 0) for r in real)
    raw_missing = sum(1 for s in ss for r in s.real if not r.get("raw_file") or not (s.dir / r["raw_file"]).exists())
    n = len(real)
    return [
        chk("Hand swings saved", True if n >= N_SWINGS else None, n, f"{N_SWINGS} or more"),
        chk("Sensor restarts", (restarts == 0) if n or restarts else None, "none" if not restarts else "yes, see the log", "none"),
        _zero("Gaps in the sensor data", real, ("v2_sensor_gaps", "v2_sample_gaps")),
        _zero("Times the board fell behind", real, ("timing_overruns", "bus_read_failures")),
        chk("Armings that lost the sensor", (nodata == 0) if n or nodata else None, nodata, "0"),
        chk("Every swing stored on the board", None if not total else stored >= total, f"{stored} of {total}", "all"),
        chk("Raw data for every swing", None if not n else raw_missing == 0, f"{n - raw_missing} of {n}", "all"),
    ]


def same_over_bluetooth(ss):
    """(compared, different ids): swings with a USB copy and a Bluetooth copy, compared file by file."""
    usb, ble = {}, {}
    for s in ss:
        for r in s.swings:
            sid = r.get("board_swing_id")
            if not sid and not s.ble:                       # over USB the id is only in the "stored as" line
                sid = s.stored_ids.get(int(r.get("swing") or 0))
            if sid:
                (ble if s.ble else usb)[int(sid)] = (s.dir, r)
    bad, n = [], 0
    for sid in sorted(set(usb) & set(ble)):
        n += 1
        for k in ("raw_file", "profile_file"):
            (da, a), (db, b) = usb[sid], ble[sid]
            try:
                if (da / a[k]).read_bytes() != (db / b[k]).read_bytes():
                    raise ValueError
            except (KeyError, TypeError, OSError, ValueError):
                bad.append(sid)
                break
    return n, bad


def _stores(s):
    """What the board said about its store over USB: first listing, last known ids and lost count, boot time, and what it
    was doing when the log ends: "saving" (a practice swing was captured: its save had begun), "armed" or None."""
    first, ids, lost, boot, doing = None, set(), None, None, None
    cur = None
    for t, l in s.lines:
        m = re.match(r"# store: (\d+) swing\(s\), dropped (\d+), lost (\d+)", l)
        if m:
            cur, lost = set(), int(m.group(3))
            ids = cur
            if first is None:
                first = {"ids": cur, "lost": lost, "dropped": int(m.group(2))}
            continue
        m = re.match(r"#   id (\d+),", l)
        if m and cur is not None:
            cur.add(int(m.group(1)))
            continue
        m = re.match(r"# stored as swing id (\d+) \(", l)
        if m:
            ids = set(ids) | {int(m.group(1))}
        if l.startswith(("# ARMED", "# Dry run")):
            doing = "armed"
        elif re.match(r"# dry run: \d+ rows", l):
            doing = "saving"
        elif l.startswith(("# stored as", "# not stored", "# Cancelled", "# Timed out", "# dry run: no swing", "# Calibration failed")):
            doing = None
        m = re.match(r"# up_s: (\d+)", l)
        if m and boot is None and t:
            boot = t - int(m.group(1))
        if not l.startswith("#   id"):
            cur = None
    return {"first": first, "ids": ids, "lost": lost, "boot": boot, "doing": doing, "end": s.lines[-1][0] if s.lines else None}


def j_cuts(ss, inp, ctx):
    usb = [(s, _stores(s)) for s in ss if not s.ble]
    usb = [(s, x) for s, x in usb if x["first"]]
    if not usb:
        return []
    counted, whole, twice, early, missed = 0, 0, 0, 0, 0
    gone, reused, quiet = [], [], None
    top = max(usb[0][1]["ids"], default=0)                   # the newest id the board has given out so far
    for (_, a), (_, b) in zip(usb, usb[1:]):
        fresh = b["first"]["ids"] - a["ids"]
        reused += [i for i in fresh if i <= top]
        lost = b["first"]["lost"] - a["lost"]
        if b["boot"] is not None and a["end"] is not None and b["boot"] >= a["end"] - 5:      # it restarted in between
            n = max(0, lost) + len(fresh)
            twice += max(0, n - 1)
            counted += lost > 0
            whole += lost <= 0 and bool(fresh)               # the last byte was in flash before the power went
            quiet = None
            if n == 0 and a["doing"] == "saving":
                missed += 1
            elif n == 0 and a["doing"] == "armed":
                early += 1                                   # pulled before the swing was captured, as far as the log shows
            elif n == 0 and lost == 0:
                quiet = True
        missed += lost < 0                                   # the count must never go down
        # the oldest swings make room when the flash is full: only a hole above the oldest one kept is a loss
        low = min(b["first"]["ids"], default=0)
        gone += [i for i in a["ids"] - b["first"]["ids"] if i > low or not b["first"]["ids"]]
        top = max([top, *b["first"]["ids"]]) + max(0, lost)
        reused += [i for i in b["ids"] - b["first"]["ids"] if i <= top]
        top = max([top, *b["ids"]])
    cuts = counted + whole
    n, bad = same_over_bluetooth(ss)
    got = f"{cuts}: {counted} lost and counted, {whole} saved whole" + (f". {early} more came too early to count" if early else "")
    return [
        chk("Cuts while a swing was being saved", True if cuts >= N_CUTS and counted >= 2 else None, got, f"{N_CUTS} or more, 2 of them lost"),
        chk("Every lost swing counted", None if not cuts and not missed else not missed, "yes" if not missed else f"{missed} not counted", "yes"),
        chk("No cut counted twice", None if not cuts else twice == 0, "yes" if not twice else f"{twice} extra", "yes"),
        chk("A normal unplug loses nothing", quiet, "yes" if quiet else "do this last", "yes"),
        chk("Swings stored before are still there", None if not cuts else not gone, "all" if not gone else "missing " + ", ".join(map(str, sorted(set(gone)))), "all"),
        chk("No swing number used twice", None if not cuts else not reused, "none" if not reused else ", ".join(map(str, sorted(set(reused)))), "none"),
        chk("Stored swings match their USB copies", None if not n else not bad, "no Bluetooth part yet" if not n else f"{n - len(bad)} of {n}", "all"),
    ]


def j_wireless(ss, inp, ctx):
    ble = [s for s in ss if s.ble]
    if not ss:
        return []
    got = [r for s in ble for r in s.real]
    paused = {int(m.group(1)) for s in ble for m in s.find(r"# transfer paused swing=(\d+)")}
    saved = {int(r["board_swing_id"]) for r in got if r.get("board_swing_id")}
    n, bad = same_over_bluetooth(ss)
    usb_ids = {i for s in ss if not s.ble for i in s.stored_ids.values()}
    during = [r for r in got if paused and r.get("board_swing_id") and int(r["board_swing_id"]) > max(paused | usb_ids)]
    return [
        chk("Swings recorded over Bluetooth", True if len(got) >= 3 else None, len(got), "3 or more"),
        chk("Armed during a transfer", True if paused else None, "yes" if paused else "not yet", "yes"),
        chk("The paused swing arrived", None if not paused else (paused <= saved) or None, "yes" if paused and paused <= saved else "not yet", "yes"),
        chk("Swings match their USB copies", None if not n else not bad, "none to compare yet" if not n else f"{n - len(bad)} of {n}", "all"),
        _zero("Times the board fell behind on the swing made meanwhile", during, ("timing_overruns", "bus_read_failures", "v2_sample_gaps")),
        chk("The swing's pages show it", True if inp.get("pages") else None, "yes" if inp.get("pages") else "not ticked", "yes"),
    ]


def j_battery(ss, inp, ctx):
    pairs = [(_n(r.get("board")), _n(r.get("meter"))) for r in inp.get("readings") or [] if isinstance(r, dict)]
    pairs = [(b, m) for b, m in pairs if b and m]
    err = [100 * (b - m) / m for b, m in pairs]
    worst = max(err, key=abs, default=None)
    span = max((m for _, m in pairs), default=0) - min((m for _, m in pairs), default=0)
    return [
        chk("Readings", True if len(pairs) >= N_READINGS else None, len(pairs), f"{N_READINGS} or more"),
        chk("Spread of the readings", True if span >= 300 else None, f"{span:.0f} mV", "300 mV or more"),
        chk("Largest error against the meter", None if worst is None else abs(worst) <= 2, "" if worst is None else f"{worst:+.1f} %", "within 2 %"),
        chk("Red while charging", True if inp.get("red") else None, "yes" if inp.get("red") else "not ticked", "yes"),
        chk("Green when full", True if inp.get("green") else None, "yes" if inp.get("green") else "not ticked", "yes"),
    ]


def j_sleep(ss, inp, ctx):
    tries, wakes = _n(inp.get("tries")), _n(inp.get("wakes"))
    ma = {k: _n(inp.get("ma_" + k)) for k, _ in STATES}
    have = [k for k in ma if ma[k] is not None and ma[k] >= 0]
    out = [chk(t, True if inp.get(k) else None, "yes" if inp.get(k) else "not ticked", "yes") for k, t in TRIGGERS]
    ok = None if tries is None or wakes is None else False if wakes < tries else True if tries >= N_WAKES else None
    return out + [
        chk("Woke with the button", ok, "" if tries is None or wakes is None else f"{wakes:.0f} of {tries:.0f}", f"every time, {N_WAKES} tries"),
        chk("Current measured", True if len(have) == len(ma) else None, f"{len(have)} of {len(ma)} states", "every state"),
    ]


def j_discharge(ss, inp, ctx):
    pts = []
    for s in ss:
        for t, l in s.lines:
            m = re.match(r"# status mv=(\d+) .*charging=(\d)", l)
            if m and t and m.group(2) == "0":
                pts.append((t, int(m.group(1))))
    if not pts:
        return []
    pts.sort()
    gap = max((b[0] - a[0] for a, b in zip(pts, pts[1:])), default=0)
    first, last = pts[0][1], pts[-1][1]
    return [
        chk("Started from a full battery", first >= 4050, f"{first / 1000:.2f} V", "4.05 V or more"),
        chk("Ran until empty", True if last <= EMPTY_MV + 50 else None, f"{last / 1000:.2f} V", f"about {EMPTY_MV / 1000:.2f} V"),
        chk("Longest hole in the log", gap <= 600, f"{gap / 60:.0f} min", "10 min or less"),
    ]


JUDGE = {"0": j_upload, "9": j_hand, "10": j_cuts, "14": j_wireless, "12a": j_battery, "13": j_sleep, "12c": j_discharge}


def extra(test, ss, inp):
    """Numbers worth keeping that aren't pass or fail."""
    if test == "13":
        mah = _n(inp.get("mah"))
        out = []
        for k, label in (("sleep", "Asleep"), ("connected", "Connected")):
            ma = _n(inp.get("ma_" + k))
            if mah and ma:
                h = mah / ma
                out.append(f"{label}: about {h / 24:.0f} days" if h >= 72 else f"{label}: about {h:.0f} hours")
        return ["Battery life from the measured current. " + ". ".join(out) + "."] if out else []
    if test == "12c":
        t = [t for s in ss for t, l in s.lines if t and l.startswith("# status mv=")]
        return [f"The battery lasted {(max(t) - min(t)) / 3600:.1f} hours."] if len(t) > 1 else []
    return []


def verdict(checks):
    if any(c["ok"] is False for c in checks):
        return "fail"
    return "pass" if checks and all(c["ok"] for c in checks) else "open"


# ---------------------------------------------------------------- results file
class Bench:
    def __init__(self, project, raw, fw=None):
        self.raw, self.file, self.fw = Path(raw), Path(project) / "data" / "bench" / "results.jsonl", fw

    def history(self):
        out = []
        try:
            for l in self.file.read_text(encoding="utf-8").splitlines():
                try:
                    r = json.loads(l)
                    if isinstance(r, dict) and r.get("test") in BY_ID:
                        out.append(r)
                except ValueError:
                    pass
        except OSError:
            pass
        return out

    def judge(self, test, inputs=None):
        if test not in BY_ID:
            return {"ok": False, "error": "unknown test"}
        inputs = inputs if isinstance(inputs, dict) else {}
        past = [r for r in self.history() if r["test"] == test]
        ss = sessions(self.raw, test, _epoch(past[-1].get("saved")) if past else None)
        checks = JUDGE[test](ss, inputs, {"fw": self.fw() if self.fw else None})
        return {"ok": True, "test": test, "verdict": verdict(checks), "checks": checks, "extra": extra(test, ss, inputs),
                "sessions": [{"name": s.name, "link": "Bluetooth" if s.ble else "USB", "swings": len(s.swings)} for s in ss]}

    def overview(self):
        h = self.history()
        return {"tests": [dict(t, history=[r for r in h if r["test"] == t["id"]]) for t in TESTS], "earlier": EARLIER,
                "file": "data/bench/results.jsonl"}

    def save(self, test, inputs=None, note=""):
        r = self.judge(test, inputs)
        if not r["ok"]:
            return r
        if not r["checks"]:
            return {"ok": False, "error": "Nothing to save yet."}
        row = {"saved": dt.datetime.now().astimezone().isoformat(timespec="seconds"), "test": test, "title": BY_ID[test]["title"],
               "verdict": r["verdict"], "checks": r["checks"], "extra": r["extra"], "sessions": [s["name"] for s in r["sessions"]],
               "inputs": inputs if isinstance(inputs, dict) else {}, "note": str(note or "")[:1000]}
        self.file.parent.mkdir(parents=True, exist_ok=True)
        with open(self.file, "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        return {"ok": True, "saved": row}
