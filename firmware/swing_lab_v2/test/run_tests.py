#!/usr/bin/env python3
"""Host tests for swingcore against every recorded swing.

1. Logged profiles: every data/raw/<session>/swing_NN.csv (+ data/processed/recovered/)
   -> swingcore's analyzeTempo, both valley rules, against
   a) analysis/tempo_replay.py's analyze_tempo (the Python reference), and
   b) the tempo the sketch logged in swings.csv (v1.0 sessions used the old valley
      rule, v1.1 on the 25 % rule).
2. Raw 1 kHz captures: every data/raw/Raw*.csv -> swingcore's full swing-mode pipeline
   (stillest-500 ms bias, median, magnitude, EMA, 5 ms bins, trigger, tempo) against
   analysis/raw_tempo.py: bias, every profile bin and the tempo events.

3. Swing phases (A3) on the raw captures at 1 ms, scored against the 240 fps video picks
   in data/video/raw_video.csv (labelled estimates otherwise).
4. Swing simulator (A4): v1-mode sims must give back their truth through the v1 pipeline;
   v2-mode files are checked for format, ranges, clipping and low-g/high-g agreement.
5. LSM6DSV320X driver (B5) against a fake sensor: config bytes, error paths, FIFO round trip.
6. v2 measurements on simulated swings: alignment, address loft/lie/face, impact (ball/air),
   face and dynamic loft/lie/shaft lean at impact, club speed three ways, against the sim's truth.
7. Raw swing capture in RAM (B7): window, contents, short pre-trigger flag.
8. USB report (D14) replayed through logger/session_logger.py into a throwaway project folder,
   plus a v1 regression replay.
9. Low-g accel calibration fit (B6) vs analysis/accel_calibration.py on the v1 bench statics.
10. Stored swing record + Bluetooth chunks (D15/D16): C++ writer -> logger/swing_record.py, with
    lost, repeated and resent chunks and a CRC check.
11. Swing store, settings, battery and LED codes (D15-D17): store_test on a fake NOR flash
    (wrap-around, eviction counting, restart, power cut mid-write, meta fallback).
12. Bluetooth logger (E19): logger/ble_logger.py against board_sim (the real C++ protocol and
    store behind a pipe instead of Bluetooth): dropped connection mid-swing, small MTU, full
    send queue, restart, settings, new-swing events, session files.
13. Swing loop on the board (G1): board_test (arming lines word for word, button / Bluetooth /
    USB arm and cancel, settle + still check, timeouts, debounce, sensor-clock check) and the
    whole board pipeline on simulated swings (FIFO words from a sensor clock 0.73 % fast ->
    corrected parser -> swing loop -> analysis read straight from the 3.5 s ring -> USB report +
    raw block -> stored record) replayed through session_logger.py and swing_record.py; the
    stored accel scale applied; ring = array; no club alignment (bench).
14. Bench recordings (real v2 data, 2026-11-26_bench_04..08; read only): the logger replays
    each serial.log to the same statics.csv; the board's accel fit and stored calibration on
    the real 6-position statics; the real sensor clock (crystal vs timestamps, freq_fine) that
    section 13's pipeline runs at; the simulator's noise and the still-check limits against
    the measured noise.
15. Fault injection (2026-11-30): fault_test - power cut at every byte of a swing's save and
    every erase of a larger one (journal, header, data, CRC, commit), during an ack and a settings save; flash full of
    unsent swings; the swing being sent overwritten; an old (0.5.x) meta copy. (Sensor,
    Bluetooth and battery faults: coming in the next steps of the hardening plan.)
16. The sensor in the v2.2 head (2026-12-18): headpose.h = the CAD's sensor_pose_v2.2.json; alignment
    with +Z into the head, its angle to the CAD (flagged over 5 degrees, a card put in turned round
    too), the CAD standing in without an alignment, and nothing on the bench (no head set).
17. Missing rows before impact (2026-12-21): gaps cut out of simulated swings are bridged close to the
    complete swing, or the impact angles, path and speeds are withheld.
18. Real hits (2026-12-31): the gyro's false turns after a strike, put onto simulated swings, change nothing before it; a
    knock on the way back or after the swing is no strike; without a strike, impact is where the shaft would meet the ball.
    With the recordings of 2026-12-30 in the project: all 30 ball and tee hits are felt, none on the other swings.
20. Takeaway and top from the head's own movement (2026-12-31): right when the hands pull away and the head turns round long
    before the club stops turning; short swings and a missing alignment keep the turning's times.

The double build must match exactly. The float build (what the nRF52 runs) is reported:
any bin that differs, and whether the events are still identical.
Writes data/processed/v2_host_tests/summary.txt + results.json. Exit code 1 on a mismatch.
Stdlib only. Finds the data through logger/project_paths.py.
"""
import contextlib, csv, io, json, math, os, re, subprocess, sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO / "logger"))
from project_paths import PROJECT  # noqa: E402

sys.path.insert(0, str(PROJECT / "analysis"))
import tempo_replay  # noqa: E402
import raw_tempo  # noqa: E402

RAW = PROJECT / "data" / "raw"
RECOVERED = PROJECT / "data" / "processed" / "recovered"
OUT = PROJECT / "data" / "processed" / "v2_host_tests"
BUILD = HERE / "build"
V11_START = datetime(2026, 10, 31, 15, 40)   # vault Hardware/Prototype versions.md
BIN = tempo_replay.BIN_MS


def cli(build, mode, files):
    out = subprocess.run([str(BUILD / f"replay_cli_{build}"), mode, *map(str, files)],
                         check=True, capture_output=True, text=True).stdout
    return [json.loads(l) for l in out.splitlines() if l.strip()]


def as_tuple(t):
    return t["status"] if t["status"] != "ok" else (t["start"], t["top"], t["peak"])


def logged_events(row):
    if row.get("tempo_ratio"):
        return tuple(int(row[k]) // BIN for k in ("tempo_start_ms", "tempo_top_ms", "tempo_peak_ms"))
    return row.get("tempo_note") or "not logged"


def ended_at_hit(row, prof):
    """The tempo of a swing with a felt hit, from firmware 0.9.6 on: the board ends the profile at the hit, because the gyro reads
    false swings after it. The bin the hit falls in may or may not be counted. Empty for every other swing."""
    fw = re.fullmatch(r"swing_lab_v2 (\d+)\.(\d+)\.(\d+).*", row.get("fw") or "")
    if not fw or tuple(map(int, fw.groups())) < (0, 9, 6) or row.get("v2_ball") != "yes":
        return []
    k = int((float(row["v2_impact_ms"]) - float(row["v2_profile_t0_ms"])) / BIN)
    return [tempo_replay.analyze_tempo(prof[:n], True) for n in (k - 1, k)]


# ---------------------------------------------------------------- profiles
MAX_DPS = 3500   # 2000*sqrt(3): the most the v1 gyro can read (web/swinglab/library.py uses the same)
MAX_DPS_V2 = 6929   # 4000*sqrt(3): the v2 one, which does read that in the shaking after a hit


def clean_profile(path, most=MAX_DPS):
    """Rows the serial link damaged (a cut row, a corrupt sample) are dropped, the same
    for C++ and Python. Returns (profile, list of dropped rows)."""
    prof, dropped = [], []
    with open(path, newline="") as f:
        for i, r in enumerate(csv.reader(f)):
            if i == 0:
                continue
            if len(r) == 2 and r[1].strip().isdigit() and int(r[1]) <= most:
                prof.append(int(r[1]))
            else:
                dropped.append(",".join(r))
    return prof, dropped


def profile_tests(lines):
    files, logs, damaged, run_files, most = [], {}, {}, {}, {}
    clean_dir = BUILD / "cleaned"
    dirs = sorted(p for p in RAW.iterdir() if p.is_dir()) + sorted(p for p in RECOVERED.iterdir() if p.is_dir())
    for d in dirs:
        rows = {}
        if (d / "swings.csv").exists():
            rows = {r["profile_file"]: r for r in csv.DictReader(open(d / "swings.csv", newline=""))}
        for f in sorted(d.glob("swing_*.csv")):
            if rows.get(f.name, {}).get("test_record"):   # the board's synthetic test record ('s'): not a swing
                continue
            files.append(f)
            logs[str(f)] = rows.get(f.name, {})
            most[str(f)] = MAX_DPS_V2 if (rows.get(f.name, {}).get("fw") or "").startswith("swing_lab_v2") else MAX_DPS
            prof, dropped = clean_profile(f, most[str(f)])
            run_files[str(f)] = f
            lp = logs[str(f)].get("tempo_peak_ms")
            if lp and int(lp) >= len(prof) * BIN:       # report cut off before the logged peak
                damaged[str(f)] = [f"profile ends at {(len(prof) - 1) * BIN} ms, logged peak {lp} ms"]
            if dropped:   # give C++ the same cleaned profile Python gets
                damaged[str(f)] = dropped
                clean_dir.mkdir(parents=True, exist_ok=True)
                c = clean_dir / f"{d.name}_{f.name}"
                c.write_text("t_ms,rate_dps\n" + "".join(f"{i * BIN},{v}\n" for i, v in enumerate(prof)))
                run_files[str(f)] = c
    res = {b: {r["file"]: r for r in cli(b, "profile", list(run_files.values()))} for b in ("double", "float")}
    res = {b: {k: res[b][str(v)] for k, v in run_files.items()} for b in res}
    fails, results = 0, []
    lines.append(f"## Logged profiles: {len(files)} files")
    for f in files:
        prof, _ = clean_profile(f, most[str(f)])
        ref = {"old": tempo_replay.analyze_tempo(prof, False), "new": tempo_replay.analyze_tempo(prof, True)}
        row = logs[str(f)]
        t = datetime.fromisoformat(row["time"]) if row.get("time") else None
        if t and t.tzinfo:                      # BLE-fetched swings carry the offset; V11_START is local time
            t = t.astimezone().replace(tzinfo=None)
        rule = "old" if (t and t < V11_START) else "new"
        name = f"{f.parent.name}/{f.name}"
        ok = True
        notes = []
        for b in ("double", "float"):
            got = res[b][str(f)]
            for r in ("old", "new"):
                if as_tuple(got[r]) != ref[r]:
                    ok = False
                    notes.append(f"{b} {r}: C++ {as_tuple(got[r])} vs Python {ref[r]}")
        if row:
            lg = logged_events(row)
            at_hit = ended_at_hit(row, prof)
            if at_hit:
                ref[rule] = lg if lg in at_hit else at_hit[-1]
            if lg != ref[rule]:
                if str(f) in damaged:   # the board saw the undamaged profile
                    notes.append(f"damaged in transmission ({len(damaged[str(f)])} row(s) dropped: "
                                 f"{damaged[str(f)][:2]}): logged {lg} vs replay {ref[rule]}, not counted")
                else:
                    ok = False
                    notes.append(f"logged {lg} vs {rule}-rule {ref[rule]}")
            elif str(f) in damaged:
                notes.append(f"damaged in transmission ({len(damaged[str(f)])} row(s) dropped), still matches the log")
        else:
            notes.append("no swings.csv row (not compared with the log)")
        fails += not ok
        desc = ref[rule] if isinstance(ref[rule], str) else "start/top/peak " + "/".join(str(i * BIN) for i in ref[rule]) + " ms"
        results.append({"file": name, "rule": rule, "ok": ok, "events": desc, "notes": notes})
        lines.append(f"- {'PASS' if ok else 'FAIL'} {name} ({rule} rule{', ended at the hit' if row and at_hit else ''}): {desc}" + (f"  [{'; '.join(notes)}]" if notes else ""))
    nd = len(damaged)
    lines.append(f"Profiles: {len(files) - fails}/{len(files)} pass. C++ (double and float) = Python on all {len(files)}; "
                 f"= the logged tempo on {len(files) - nd}; {nd} damaged in transmission can't be compared "
                 f"with the log (in each, the events after the damage are shifted by the same amount).\n")
    return fails, results


# ---------------------------------------------------------------- raw captures
def python_raw(name):
    captured = {}
    orig = raw_tempo.analyze_tempo

    def spy(prof, deep):
        captured["prof"] = list(prof)
        return orig(prof, deep)

    raw_tempo.analyze_tempo = spy
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            res = raw_tempo.run(name)
    finally:
        raw_tempo.analyze_tempo = orig
    spread, bias, at = raw_tempo.still_bias(raw_tempo.load(name))
    return captured.get("prof"), res, bias, at, buf.getvalue().strip()


def raw_tests(lines):
    files = sorted(p for p in RAW.glob("*.csv") if p.name.lower().startswith("raw"))
    res = {b: {Path(r["file"]).name: r for r in cli(b, "raw", files)} for b in ("double", "float")}
    fails, results = 0, []
    lines.append(f"## Raw 1 kHz captures: {len(files)} files")
    for f in files:
        prof, ref, bias, at, text = python_raw(f.name)
        d, fl = res["double"][f.name], res["float"][f.name]
        notes, ok = [], True
        if d["bias"] != bias or d["bias_start_t"] != at:
            ok = False
            notes.append(f"bias {d['bias']}@{d['bias_start_t']} vs {bias}@{at}")
        if d["prof"] != prof:
            ok = False
            diff = sum(a != b for a, b in zip(d["prof"], prof)) + abs(len(d["prof"]) - len(prof))
            notes.append(f"double profile differs in {diff} bins")
        ev_py = None if ref is None else (ref["takeaway"], ref["top"], ref["peak"])
        t = d["tempo"]
        ev_c = None if t["status"] != "ok" else tuple(d["off_ms"] + BIN * t[k] for k in ("start", "top", "peak"))
        if ev_c != ev_py:
            ok = False
            notes.append(f"events C++ {ev_c} vs Python {ev_py}")
        # float build: report differences
        fdiff = sum(a != b for a, b in zip(fl["prof"], prof)) + abs(len(fl["prof"]) - len(prof))
        ft = fl["tempo"]
        ev_f = None if ft["status"] != "ok" else tuple(fl["off_ms"] + BIN * ft[k] for k in ("start", "top", "peak"))
        float_note = f"float: {fdiff} bin(s) differ, events {'identical' if ev_f == ev_py else f'DIFFER {ev_f}'}"
        if ev_f != ev_py:
            ok = False
        fails += not ok
        desc = ("tempo: " + t["status"]) if ev_c is None else \
            f"takeaway/top/peak {ev_c[0]}/{ev_c[1]}/{ev_c[2]} ms, ratio {(ev_c[1]-ev_c[0])/(ev_c[2]-ev_c[1]):.2f}"
        results.append({"file": f.name, "ok": ok, "events": desc, "float_bins_differ": fdiff, "notes": notes})
        lines.append(f"- {'PASS' if ok else 'FAIL'} {f.name}: {desc}; {len(prof or [])} bins identical on double; {float_note}"
                     + (f"  [{'; '.join(notes)}]" if notes else ""))
    lines.append(f"Raw captures: {len(files) - fails}/{len(files)} match raw_tempo.py.\n")
    return fails, results


# ---------------------------------------------------------------- phases (A3)
GOALS = {"ratio_avg_pct": 4, "ratio_all_pct": 8, "ms_avg": 10, "ms_all": 25}   # Measurable performance goals.md


def acc_cal_args():
    p = PROJECT / "data" / "processed" / "accel_calibration.json"
    if not p.exists():
        return []
    c = json.load(open(p))
    off = ",".join(str(c["offset_g"][k]) for k in "xyz")
    sc = ",".join(str(c["scale"][k]) for k in "xyz")
    return ["--acc-off", off, "--acc-scale", sc]


def video_picks():
    p = PROJECT / "data" / "video" / "raw_video.csv"
    return {r["raw"]: r for r in csv.DictReader(open(p, newline=""))} if p.exists() else {}


def phase_tests(lines):
    files = sorted(p for p in RAW.glob("*.csv") if p.name.lower().startswith("raw"))
    out = subprocess.run([str(BUILD / "replay_cli_double"), "phases", *acc_cal_args(), *map(str, files)],
                         check=True, capture_output=True, text=True).stdout
    ph = {Path(d["file"]).stem: d for d in map(json.loads, out.splitlines())}
    vid = video_picks()
    fails = 0
    lines.append("## Swing phases from the raw 1 kHz captures (A3). ESTIMATES except where scored against video")
    lines.append("| capture | address ms | takeaway | top (valley / reversal) | impact | finish | back / down ms | ratio | pause ms | transition ms | backswing turn ° (shaft / roll) | impact vs address ° |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for name, d in ph.items():
        if not d.get("ok"):
            lines.append(f"| {name} | – | {d.get('error') or d.get('why')} | | | | | | | | | |")
            continue
        t = d["t"]
        v1 = d["v1"]
        # check: refined events stay within a bin + the search window of v1's
        for key, ref in (("takeaway", v1[0]), ("top_valley", v1[1]), ("impact", v1[2])):
            if abs(t[key] - ref) > 30:
                fails += 1
                lines.append(f"FAIL {name}: {key} {t[key]} ms is {t[key] - ref:+.0f} ms from v1's {ref}")
        fin = f"{t['finish']:.0f}" if t["finish"] >= 0 else "not found"
        lines.append(f"| {name} | {d['address_ms']:.0f} | {t['takeaway']:.0f} | {t['top_valley']:.0f} / {t['top_reversal']:.0f} | "
                     f"{t['impact']:.0f} | {fin} | {d['back_ms']:.0f} / {d['down_ms']:.0f} | {d['ratio']:.2f} | "
                     f"{d['pause_ms']:.0f} | {d['transition_ms']:.0f} | {d['back_total_deg']:.0f} ({d['back_shaft_swing_deg']:.0f} / "
                     f"{d['back_roll_deg']:+.0f}) | {d['impact_vs_address_deg']:.0f} |")
    lines.append("Times in ms from the start of each file. Angles: integrated gyro from the takeaway; shaft from the "
                 "address gravity + 64° lie (assumed); roll = rotation about the shaft (negative = face opening for this mounting, estimate).\n")

    # score against the video picks (raw_video.csv), three ways to time the top
    rows = []
    for name, v in vid.items():
        d = ph.get(name)
        if not d or not d.get("ok"):
            continue
        vt, vp, vi = (float(v[k]) for k in ("takeaway_ms", "top_ms", "impact_ms"))
        vb, vd = vp - vt, vi - vp
        s1, s2, s3 = d["v1"]
        t = d["t"]
        for method, (tk, tp, im) in {
            "v1 (5 ms bins)": (s1, s2, s3),
            "1 ms, top = valley": (t["takeaway"], t["top_valley"], t["impact"]),
            "1 ms, top = reversal": (t["takeaway"], t["top_reversal"], t["impact"]),
        }.items():
            b, dn = tp - tk, im - tp
            rows.append((method, name, b - vb, dn - vd, 100 * ((b / dn) / (vb / vd) - 1)))
    if rows:
        lines.append(f"### Scored against the 240 fps video picks (data/video/raw_video.csv, {len(vid)} swings)")
        lines.append("Goals: ratio ±4 % average / ±8 % every swing; back/down ±10 ms average / ±25 ms every swing.")
        lines.append("| method | swing errors (back ms / down ms / ratio %) | mean ratio % | worst ratio % | mean back / down ms | worst back / down ms | goals met |")
        lines.append("|---|---|---|---|---|---|---|")
        for method in dict.fromkeys(r[0] for r in rows):
            rs = [r for r in rows if r[0] == method]
            mr = sum(r[4] for r in rs) / len(rs)
            wr = max(abs(r[4]) for r in rs)
            mb = sum(r[2] for r in rs) / len(rs)
            md = sum(r[3] for r in rs) / len(rs)
            wb = max(abs(r[2]) for r in rs)
            wd = max(abs(r[3]) for r in rs)
            met = (abs(mr) <= GOALS["ratio_avg_pct"] and wr <= GOALS["ratio_all_pct"] and abs(mb) <= GOALS["ms_avg"]
                   and abs(md) <= GOALS["ms_avg"] and max(wb, wd) <= GOALS["ms_all"])
            per = "; ".join(f"{r[1]} {r[2]:+.0f}/{r[3]:+.0f}/{r[4]:+.1f}" for r in rs)
            lines.append(f"| {method} | {per} | {mr:+.1f} | {wr:.1f} | {mb:+.0f} / {md:+.0f} | {wb:.0f} / {wd:.0f} | "
                         f"{'yes' if met else 'no'} (n = {len(rs)}) |")
        lines.append("Only 3 filmed raw swings: indicative, not a verdict. The video picks are automatic "
                     "(head tracking, sky top, impact pixel change), see raw_video.csv.\n")
    lines.append(f"Phases: {'PASS' if not fails else f'FAIL ({fails})'} (refined events within 30 ms of v1's).\n")
    return fails, {"phases": ph, "video_scores": rows}


# ---------------------------------------------------------------- simulator (A4)
SIM = HERE / "sim" / "swing_sim.py"
SIM_CASES = [   # name, extra args (v1 mode: the v1 pipeline must recover the truth)
    ("simv1_a", ["--ratio", "3.1", "--down-ms", "450", "--seed", "1"]),
    ("simv1_b", ["--ratio", "2.5", "--down-ms", "400", "--seed", "2"]),
    ("simv1_c", ["--ratio", "3.6", "--down-ms", "500", "--seed", "3"]),
    ("simv1_d", ["--ratio", "3.0", "--down-ms", "420", "--seed", "4", "--arm-power", "3.5", "--face-impact", "4"]),
    ("simv1_e", ["--ratio", "3.3", "--down-ms", "470", "--seed", "5", "--address-ms", "600"]),
]


def run_sim(name, args, mode, out):
    # the real project folder, for --head's pose file (some sections leave GPP_PROJECT on a throwaway one)
    subprocess.run([sys.executable, str(SIM), "--name", name, "--mode", mode, "--out", str(out), *args],
                   check=True, capture_output=True, text=True, env=dict(os.environ, GPP_PROJECT=str(PROJECT)))
    return json.load(open(out / f"{name}_truth.json"))


def read_v2(path):
    meta, rows = {}, []
    for line in open(path):
        if line.startswith("#"):
            for kv in line[1:].split():
                if "=" in kv:
                    k, v = kv.split("=")
                    meta[k] = float(v)
        elif line[0].isdigit() or line[0] == "-":
            rows.append([int(x) for x in line.split(",")])
    return meta, rows


def sim_tests(lines, real_phases):
    out = BUILD / "sim"
    out.mkdir(parents=True, exist_ok=True)
    fails = 0
    lines.append("## Swing simulator (A4)")
    lines.append("v1-mode sims through the v1 pipeline + 1 ms phases, against the sim's truth "
                 "(pass: takeaway and impact within 5 ms, top (reversal) within 10 ms, ratio within 2 %). "
                 "The sim's top is flat (every move starts and ends at zero rate), so its exact instant is "
                 "uncertain by a few ms; real tops are a sharper V (20-30 dps at the bottom).")
    lines.append("| sim | truth takeaway / top / impact ms | found (1 ms) | v1 bins | ratio truth / found | peak dps | address gravity | back turn ° (shaft / roll) | result |")
    lines.append("|---|---|---|---|---|---|---|---|---|")
    found = {}
    for name, args in SIM_CASES:
        tr = run_sim(name, args, "v1", out)
        d = json.loads(subprocess.run([str(BUILD / "replay_cli_double"), "phases", "--acc-off", "0,0,0",
                                       str(out / f"{name}.csv")], check=True, capture_output=True, text=True).stdout)
        found[name] = d
        e = tr["events_ms"]
        if not d.get("ok"):
            fails += 1
            lines.append(f"| {name} | | {d.get('error') or d.get('why')} | | | | | | FAIL |")
            continue
        t = d["t"]
        errs = [t["takeaway"] - e["takeaway"], t["top_reversal"] - e["top"], t["impact"] - e["impact"]]
        rerr = 100 * (d["ratio_rev"] / tr["tempo_ratio"] - 1)
        ok = abs(errs[0]) <= 5 and abs(errs[1]) <= 10 and abs(errs[2]) <= 5 and abs(rerr) <= 2
        fails += not ok
        lines.append(f"| {name} | {e['takeaway']:.0f} / {e['top']:.0f} / {e['impact']:.0f} | "
                     f"{errs[0]:+.0f} / {errs[1]:+.0f} / {errs[2]:+.0f} ms | "
                     f"{d['v1'][0] - e['takeaway']:+.0f} / {d['v1'][1] - e['top']:+.0f} / {d['v1'][2] - e['impact']:+.0f} ms | "
                     f"{tr['tempo_ratio']:.2f} / {d['ratio_rev']:.2f} ({rerr:+.1f} %) | {d['peak_dps']:.0f} | "
                     f"{'/'.join(f'{x:+.2f}' for x in d['up'])} | {d['back_total_deg']:.0f} ({d['back_shaft_swing_deg']:.0f} / {d['back_roll_deg']:+.0f}) | "
                     f"{'PASS' if ok else 'FAIL'} |")
    # resemblance to the real raw captures
    real = [d for d in real_phases.values() if d.get("ok")]
    if real:
        def rng(vals):
            return f"{min(vals):.2f}–{max(vals):.2f}" if max(vals) < 10 else f"{min(vals):.0f}–{max(vals):.0f}"
        lines.append("\nSim vs the real raw captures (ranges):")
        lines.append("| quantity | real captures | sims |")
        lines.append("|---|---|---|")
        sims = [d for d in found.values() if d.get("ok")]
        for label, f in (("peak rate dps", lambda d: d["peak_dps"]), ("downswing ms", lambda d: d["down_ms"]),
                         ("ratio", lambda d: d["ratio"]), ("address gravity y g", lambda d: d["up"][1]),
                         ("address gravity z g", lambda d: d["up"][2]), ("backswing turn °", lambda d: d["back_total_deg"]),
                         ("roll about shaft at top °", lambda d: d["back_roll_deg"]), ("pause ms", lambda d: d["pause_ms"]),
                         ("transition ms", lambda d: d["transition_ms"])):
            lines.append(f"| {label} | {rng([f(d) for d in real])} | {rng([f(d) for d in sims])} |")
        lines.append("The sim's top is rounder than a real swing (longer pause); it's a test signal, not a swing model.")

    # v2-mode files: format and channel checks
    lines.append("\nv2-mode sim files (format + channel checks; noise and offsets = the datasheet's typical values until the bench check):")
    for name, args in (("simv2_air", ["--seed", "11"]), ("simv2_ball", ["--seed", "12", "--ball"])):
        tr = run_sim(name, args, "v2", out)
        meta, rows = read_v2(out / f"{name}.csv")
        gl, xl, hl = meta["gyro_mdps_per_lsb"] / 1000, meta["xl_mg_per_lsb"] / 1000, meta["hg_mg_per_lsb"] / 1000
        t = [r[0] for r in rows]
        dt_ok = all(0 < b - a < 2e6 / meta["odr_hz"] for a, b in zip(t, t[1:]))
        gmax = max(max(abs(v) for v in r[1:4]) for r in rows) * gl
        xclip = sum(1 for r in rows if max(abs(v) for v in r[4:7]) >= int(16 / xl * 0.998))
        hmax = max(math.sqrt(sum((v * hl) ** 2 for v in r[7:10])) for r in rows)
        hclip = sum(1 for r in rows if max(abs(v) for v in r[7:10]) >= int(min(32767, 341 / hl) * 0.998))
        addr = rows[: int(0.5 * meta["odr_hz"])]
        g_addr = [sum(r[4 + k] for r in addr) / len(addr) * xl for k in range(3)]
        # the two channels agree once the high-g offset is removed (datasheet: +/-1.5 g typ.; the
        # analysis re-zeroes it against the low-g at every address the same way)
        below = [r for r in rows if max(abs(v) for v in r[4:7]) * xl < 15]
        off = [sum(r[7 + k] * hl - r[4 + k] * xl for r in below) / len(below) for k in range(3)]
        diffs = [math.sqrt(sum((r[4 + k] * xl + off[k] - r[7 + k] * hl) ** 2 for k in range(3))) for r in below]
        rms = math.sqrt(sum(x * x for x in diffs) / len(diffs))
        ok = (dt_ok and gmax < 4000 and xclip > 0 and abs(math.sqrt(sum(x * x for x in g_addr)) - 1) < 0.03
              and rms < 0.3 and (hclip > 0) == tr["impact"]["ball"])
        fails += not ok
        lines.append(f"- {'PASS' if ok else 'FAIL'} {name}: {len(rows)} samples at {meta['odr_hz']:g} Hz, timestamps "
                     f"{'monotonic' if dt_ok else 'BROKEN'}; gyro max {gmax:.0f} dps (< 4000); low-g clipped on {xclip} samples; "
                     f"high-g peak {hmax:.0f} g, clipped on {hclip} ({'ball shock' if tr['impact']['ball'] else 'air swing: none expected'}); "
                     f"address |g| {math.sqrt(sum(x * x for x in g_addr)):.3f}; low-g vs high-g below 15 g: rms {rms:.3f} g "
                     f"after the high-g offset ({', '.join(f'{x:+.2f}' for x in off)} g) is removed; "
                     f"truth speed {tr['speed']['at_impact_mph']:.1f} mph")
    lines.append(f"\nSimulator: {'PASS' if not fails else f'FAIL ({fails})'}\n")
    return fails


# ---------------------------------------------------------------- driver (B5, fake sensor)
def driver_tests(lines):
    r = subprocess.run([str(BUILD / "driver_test"), str(BUILD / "sim" / "simv2_ball.csv")],
                       capture_output=True, text=True)
    lines.append("## LSM6DSV320X driver + FIFO parser against a fake sensor (B5; register values checked against datasheet DS14623 Rev 3)")
    lines += ["- " + l for l in r.stdout.splitlines() if l and not l.startswith("RESULT")]
    ok = r.returncode == 0
    lines.append(f"Driver: {'PASS' if ok else 'FAIL'}\n")
    return 0 if ok else 1


# ---------------------------------------------------------------- v2 measurements (B6-B8, C9-C11, on sims)
V2_CASES = [   # name, sim args, tolerance set
    ("v2_ideal_air", ["--ideal", "--mount-tilt-x", "4", "--mount-tilt-y", "-3", "--face-impact", "3", "--seed", "21"], "ideal"),
    ("v2_ball_closed", ["--ball", "--mount-tilt-x", "4", "--mount-tilt-y", "-3", "--face-impact", "-4", "--seed", "22"], "noisy"),
    ("v2_air_fast", ["--down-ms", "380", "--arm-power", "3.5", "--seed", "23"], "noisy"),
    ("v2_ball_tilted", ["--ball", "--mount-tilt-x", "-6", "--mount-tilt-y", "5", "--face-impact", "2", "--ratio", "3.5",
                        "--loft", "32", "--lie", "62.5", "--club-m", "0.95", "--seed", "24"], "noisy"),
    # the ball's shock straddles a sample boundary: "at impact" must come from before contact
    # (found by analysis/score_v2.py selftest, 2026-11-23: speed b read -145 %, c -1.8 %)
    ("v2_ball_straddle", ["--ball", "--face-impact", "-3", "--ratio", "2.7", "--seed", "13"], "noisy"),
]
V2_TOL = {   # algorithm checks against the sim's truth (NOT real accuracy: that needs references)
    "ideal": dict(addr=0.1, face=0.5, dyn=0.5, lean=0.5, speed_pct=1.0, impact_ms=1.0),
    "noisy": dict(addr=0.5, face=1.0, dyn=1.0, lean=1.0, speed_pct=2.0, impact_ms=1.0),
}


def v2_tests(lines):
    out = BUILD / "sim"
    fails = 0
    lines.append("## v2 measurements on simulated swings (alignment, address, impact, orientation, speed)")
    lines.append("Checks the maths against the simulator's truth; real accuracy needs the reference sessions. "
                 "Noisy sims use the assumed v2 noise/bias, with the low-g offsets the 6-position calibration would measure. "
                 "Speed a (gyro model, grip speed 6.2 m/s assumed) and b (centripetal) are models: reported, not tested.")
    lines.append("| sim | impact ms (ball) | address loft / lie / face ° | face / dyn loft / dyn lie / lean at impact ° | speed at impact m/s: truth / c / b / a | path / attack ° (experimental) | result |")
    lines.append("|---|---|---|---|---|---|---|")
    for name, args, tol_key in V2_CASES:
        tol = V2_TOL[tol_key]
        tr = run_sim(name, args, "v2", out)
        cal_args = [a for a in args if a not in ("--ball",)]
        run_sim(name + "_cal", cal_args, "v2cal", out)
        ax = tr["club_in_sensor_axes"]
        off = ",".join(str(-x) for x in ax["face_centre_to_sensor_m"])
        xoff = ",".join(str(x) for x in tr["sensor_bias"]["a"])
        cm = tr["settings"]["club_m"]
        d = json.loads(subprocess.run([str(BUILD / "v2_cli"), "--cal", str(out / f"{name}_cal.csv"), "--xl-offset", xoff,
                                       "--sensor-to-face", off, "--grip-to-face", str(cm), str(out / f"{name}.csv")],
                                      check=True, capture_output=True, text=True).stdout)
        if not d.get("ok"):
            fails += 1
            lines.append(f"| {name} | {d.get('why')} | | | | FAIL |")
            continue
        ti, ad, im, sp = tr["events_ms"]["impact"], tr["address"], tr["impact"], tr["speed"]["at_impact_mps"]
        e = dict(
            impact=d["t"]["impact"] - ti,
            loft=d["address_loft_deg"] - ad["loft_deg"], lie=d["address_lie_deg"] - ad["lie_deg"],
            aface=d["address_face_deg"] - ad["face_deg"],
            face=d["face_deg"] - im["face_angle_deg"], dloft=d["dyn_loft_deg"] - im["dynamic_loft_deg"],
            dlie=d["dyn_lie_deg"] - im["dynamic_lie_deg"], lean=d["shaft_lean_deg"] - im["shaft_lean_deg"],
            c=100 * (d["speed_c_impact"] / sp - 1), b=100 * (d["speed_b_impact"] / sp - 1), a=100 * (d["speed_a_impact"] / sp - 1),
            path=d["path_deg"] - im["path_deg"], attack=d["attack_deg"] - im["attack_deg"])
        ok = (abs(e["impact"]) <= tol["impact_ms"] + 0.53 and d["ball"] == im["ball"]
              and max(abs(e["loft"]), abs(e["lie"]), abs(e["aface"])) <= tol["addr"]
              and abs(e["face"]) <= tol["face"] and max(abs(e["dloft"]), abs(e["dlie"])) <= tol["dyn"]
              and abs(e["lean"]) <= tol["lean"] and abs(e["c"]) <= tol["speed_pct"]
              and abs(e["path"]) <= 2 * tol["face"] and abs(e["attack"]) <= 2 * tol["face"]
              # models a and b aren't scored (radar calibrates them), but a shock sample in
              # "at impact" throws b far off its usual -14 %
              and -25 <= e["b"] <= 0 and abs(e["a"]) <= 10)
        fails += not ok
        lines.append(f"| {name} ({tol_key}) | {e['impact']:+.2f} ({'ball' if d['ball'] else 'air'}; truth {'ball' if im['ball'] else 'air'}) | "
                     f"{e['loft']:+.2f} / {e['lie']:+.2f} / {e['aface']:+.2f} | "
                     f"{e['face']:+.2f} / {e['dloft']:+.2f} / {e['dlie']:+.2f} / {e['lean']:+.2f} (truth face {im['face_angle_deg']:+.1f}) | "
                     f"{sp:.2f} / {e['c']:+.1f} % / {e['b']:+.1f} % / {e['a']:+.1f} % | "
                     f"{e['path']:+.2f} / {e['attack']:+.2f} (truth {im['path_deg']:+.1f} / {im['attack_deg']:+.1f}) | {'PASS' if ok else 'FAIL'} |")
    lines.append("Errors are measured − truth. Tolerances: ideal ±0.1° address, ±0.5° impact angles, ±1 % speed c; "
                 "noisy ±0.5° / ±1° / ±2 %; impact within 1 ms + half a sample; speed b within −25…0 % and a within ±10 % "
                 "(model errors, calibrated by the radar session; a value outside means a sample of the ball's shock got in).")
    lines.append(f"v2 measurements: {'PASS' if not fails else f'FAIL ({fails})'}\n")
    return fails


# ---------------------------------------------------------------- raw capture (B7)
def capture_tests(lines):
    fails = 0
    lines.append("## Raw swing capture in RAM (B7): 1 s before the takeaway to 300 ms after the peak")
    for name, secs, expect_short in (("v2_ball_closed", 3.5, False), ("v2_air_fast", 3.5, False), ("v2_ball_tilted", 2.5, True)):
        d = json.loads(subprocess.run([str(BUILD / "capture_test"), str(BUILD / "sim" / f"{name}.csv"), str(secs)],
                                      check=True, capture_output=True, text=True).stdout)
        tr = json.load(open(BUILD / "sim" / f"{name}_truth.json"))["events_ms"]
        start_ok = d["pre_short"] if expect_short else abs(d["first_ms"] - (d["takeaway_ms"] - 1000)) <= 1
        ok = (d["done"] and d["bad_rows"] == 0 and start_ok and d["last_ms"] >= d["peak_ms"] + 295
              and abs(d["takeaway_ms"] - tr["takeaway"]) <= 10 and d["pre_short"] == expect_short)
        fails += not ok
        lines.append(f"- {'PASS' if ok else 'FAIL'} {name}, {secs} s ring ({d['ring_kb']:.0f} KB): kept {d['kept']} rows "
                     f"{d['first_ms']:.0f}–{d['last_ms']:.0f} ms (takeaway {d['takeaway_ms']:.0f}, truth {tr['takeaway']:.0f}; "
                     f"peak {d['peak_ms']:.0f}), pre-trigger short: {d['pre_short']} (expected {expect_short}), "
                     f"rows differing from the source: {d['bad_rows']}")
    lines.append("End check: at least 295 ms after the peak bin (the 300 ms run from the filtered peak sample inside the 5 ms bin); takeaway from the 5 ms bins, within 2 bins of the truth. "
                 "A 3.5 s ring holds a backswing up to ~1.75 s at a 450 ms downswing (the real ones: 1.3–1.55 s).")
    lines.append(f"Capture: {'PASS' if not fails else f'FAIL ({fails})'}\n")
    return fails


# ---------------------------------------------------------------- USB report + logger (D14 / E19)
def report_tests(lines):
    import os, shutil, tempfile
    out = BUILD / "sim"
    names = ["v2_ball_closed", "v2_air_fast"]
    rep = BUILD / "report_replay.txt"
    with open(rep, "w") as f:
        for name in names:   # one alignment per mounting: report each swing with its own calibration
            tr = json.load(open(out / f"{name}_truth.json"))
            xoff = ",".join(str(x) for x in tr["sensor_bias"]["a"])
            r = subprocess.run([str(BUILD / "v2_cli"), "--report", "--cal", str(out / f"{name}_cal.csv"),
                                "--xl-offset", xoff, str(out / f"{name}.csv")], check=True, capture_output=True, text=True)
            f.write(r.stdout)
    tmp = Path(tempfile.mkdtemp(prefix="gpp_logger_"))
    (tmp / "data" / "raw").mkdir(parents=True)
    env = dict(os.environ, GPP_PROJECT=str(tmp))
    r = subprocess.run([sys.executable, str(REPO / "logger" / "session_logger.py"), "--replay", str(rep), "--club", "sim",
                        "--no-vault", "--no-test-log"], capture_output=True, text=True, env=env)
    lines.append("## USB report through session_logger.py (D14): a replay of two simulated v2 swings")
    fails = 0
    sess = sorted((tmp / "data" / "raw").iterdir())
    if r.returncode or not sess:
        lines.append(f"- FAIL logger: {r.stderr.strip()[-300:]}")
        shutil.rmtree(tmp, ignore_errors=True)
        return 1
    d = sess[0]
    rows = list(csv.DictReader(open(d / "swings.csv", newline="")))
    checks = [("2 swings saved", len(rows) == 2)]
    for i, (name, row) in enumerate(zip(names, rows), 1):
        prof = sum(1 for _ in open(d / f"swing_{i:02d}.csv")) - 1
        checks.append((f"swing {i}: 200 Hz profile ({prof} rows) and v1 tempo saved", prof > 400 and bool(row.get("tempo_ratio"))))
        checks.append((f"swing {i}: v2 fields saved (speed c {row.get('v2_speed_c_mps')} m/s, ball {row.get('v2_ball')})",
                       bool(row.get("v2_speed_c_mps")) and row.get("v2_ball") in ("yes", "no")))
        # 1 ms event times (for the Swing Lab), on the raw block's clock = the sim file's clock
        tr = json.load(open(out / f"{name}_truth.json"))["events_ms"]
        ev = {k: float(row.get(f"v2_{k}_ms") or "nan") for k in ("takeaway", "top", "impact")}
        head = row.get("v2_top_by") == "head"           # takeaway and top: when the head moves off and turns round
        errs = {"takeaway": ev["takeaway"] - tr["head_start" if head else "takeaway"],
                "top": ev["top"] - tr["head_top" if head else "top"], "impact": ev["impact"] - tr["impact"]}
        checks.append((f"swing {i}: 1 ms events on the raw clock vs truth (takeaway {errs['takeaway']:+.1f}, "
                       f"top {errs['top']:+.1f}, impact {errs['impact']:+.1f} ms; within 10 ms)",
                       all(abs(e) <= 10 for e in errs.values())))
        t0 = float(row.get("v2_profile_t0_ms") or "nan")
        pk = float(row.get("tempo_peak_ms") or "nan")
        checks.append((f"swing {i}: tempo_*_ms on the profile's clock as in v1: peak at {pk:.0f} ms falls on a bin "
                       f"of the {prof * 5} ms profile (bin 0 at {t0:.0f} ms on the raw clock)",
                       pk % 5 == 0 and 0 <= pk < prof * 5))
        raw = d / f"raw_{i:02d}.csv"
        n_src = sum(1 for l in open(out / f"{name}.csv") if l[:1].isdigit())
        if raw.exists():
            n_raw = sum(1 for l in open(raw) if l[:1].isdigit())
            checks.append((f"swing {i}: raw block saved as raw_{i:02d}.csv ({n_raw} rows of {n_src})", n_raw == n_src))
        else:
            checks.append((f"swing {i}: raw block in serial.log only (logger doesn't save RAW blocks yet)", True))
    warn = "expected 0x68" in r.stdout
    checks.append(("no WHO_AM_I warning for the v2 sensor (0x73)" if not warn else
                   "WHO_AM_I 0x73 still warned about (logger expects 0x68)", not warn))
    for what, ok in checks:
        fails += not ok
        lines.append(f"- {'PASS' if ok else 'FAIL'} {what}")
    # v1 regression: a recorded v1 session replayed through today's logger gives the same swings.csv
    v1 = RAW / "2026-11-08_ApproachWedge_01"
    tmp2 = Path(tempfile.mkdtemp(prefix="gpp_logger_v1_"))
    (tmp2 / "data" / "raw").mkdir(parents=True)
    subprocess.run([sys.executable, str(REPO / "logger" / "session_logger.py"), "--replay", str(v1 / "serial.log"),
                    "--club", "ApproachWedge", "--no-vault", "--no-test-log"], capture_output=True, text=True,
                   env=dict(os.environ, GPP_PROJECT=str(tmp2)))
    new = sorted((tmp2 / "data" / "raw").iterdir())
    same = False
    if new:
        old_rows = list(csv.DictReader(open(v1 / "swings.csv", newline="")))
        new_rows = list(csv.DictReader(open(new[0] / "swings.csv", newline="")))
        skip = {"time", "notes", "club"}
        same = (len(old_rows) == len(new_rows) and set(old_rows[0]) == set(new_rows[0]) and
                all({k: v for k, v in a_.items() if k not in skip} == {k: v for k, v in b_.items() if k not in skip}
                    for a_, b_ in zip(old_rows, new_rows)))
    fails += not same
    lines.append(f"- {'PASS' if same else 'FAIL'} v1 regression: {v1.name}/serial.log replayed through today's logger "
                 f"gives the same swings.csv columns and values as logged (time/notes aside)")
    shutil.rmtree(tmp2, ignore_errors=True)
    lines.append(f"Report: {'PASS' if not fails else f'FAIL ({fails})'}\n")
    shutil.rmtree(tmp, ignore_errors=True)
    return fails


# ---------------------------------------------------------------- accel calibration (B6)
def accelcal_tests(lines):
    lines.append("## Low-g accel calibration fit (B6): the board's C++ fit vs analysis/accel_calibration.py")
    rows = []
    for f in sorted(RAW.glob("2026-10-27_bench_*/statics.csv")):
        rows += [f"{r['accel_mean_g_x']},{r['accel_mean_g_y']},{r['accel_mean_g_z']}" for r in csv.DictReader(open(f))]
    d = json.loads(subprocess.run([str(BUILD / "accelcal_cli")], input="\n".join(rows), capture_output=True, text=True).stdout)
    ref = json.load(open(PROJECT / "data" / "processed" / "accel_calibration.json"))
    do = max(abs(d["offset"][i] - ref["offset_g"][k]) for i, k in enumerate("xyz"))
    ds = max(abs(d["scale"][i] - ref["scale"][k]) for i, k in enumerate("xyz"))
    ok = d["ok"] and do <= 0.0006 and ds <= 0.0006
    lines.append(f"- {'PASS' if ok else 'FAIL'} {d['n']} v1 bench statics: offset {d['offset']} g, scale {d['scale']} "
                 f"(stored fit: {ref['offset_g']}, {ref['scale']}; largest difference {do:.4f} g / {ds:.4f}, "
                 f"stored values have 4 decimals); |g| error rms {d['rms_g']:.4f} g, worst {d['max_g']:.4f} g")
    lines.append(f"Accel calibration: {'PASS' if ok else 'FAIL'}\n")
    return 0 if ok else 1


# ---------------------------------------------------------------- stored record + BLE chunks (D15/D16)
def record_tests(lines):
    sys.path.insert(0, str(REPO / "logger"))
    import swing_record as sr
    name = "v2_ball_closed"
    out = BUILD / "sim"
    tr = json.load(open(out / f"{name}_truth.json"))
    xoff = ",".join(str(x) for x in tr["sensor_bias"]["a"])
    rep = subprocess.run([str(BUILD / "v2_cli"), "--report", "--chunks", str(BUILD / "chunks.bin"), "--cal",
                          str(out / f"{name}_cal.csv"), "--xl-offset", xoff, str(out / f"{name}.csv")],
                         check=True, capture_output=True, text=True).stdout
    chunks = sr.read_chunk_file(BUILD / "chunks.bin")
    lines.append("## Stored swing record + Bluetooth chunks (D15/D16): board C++ -> Mac logger/swing_record.py")
    checks = []
    r = sr.Reassembler()
    dropped = set(range(3, len(chunks), 7))                      # every 7th chunk lost on the air
    for i, c in enumerate(chunks):
        if i not in dropped:
            r.feed(c)
    r.feed(chunks[5])                                            # and one arrives twice
    checks.append((f"{len(chunks)} chunks; {len(dropped)} dropped are reported missing", r.missing() == sorted(dropped)))
    for i in r.missing():                                        # the Mac asks again
        r.feed(chunks[i])
    checks.append(("complete after the resend", r.complete()))
    rec = sr.parse_record(r.data())
    checks.append(("record CRC ok and identical to the stored record", r.data() == open(BUILD / "chunks.bin.rec", "rb").read()))
    src = [l.split(",") for l in open(out / f"{name}.csv") if l[:1].isdigit()]
    same = len(src) == len(rec["rows"]) and all(
        [int(x) for x in a[:10]] == list(b) for a, b in zip(src, rec["rows"]))
    checks.append((f"{len(rec['rows'])} raw rows identical to the source after the round trip", same))
    swing_block = rep[rep.index("SWING_BEGIN"):rep.index("SWING_END") + len("SWING_END\n")]
    checks.append(("summary = the USB report's SWING block", rec["summary"] == swing_block))
    checks.append(("flags: ball strike, tempo found", rec["ball"] and rec["tempo_ok"]))
    bad = bytearray(r.data())
    bad[1000] ^= 1
    try:
        sr.parse_record(bytes(bad))
        checks.append(("a flipped bit is caught by the CRC", False))
    except sr.RecordError:
        checks.append(("a flipped bit is caught by the CRC", True))
    fails = 0
    for what, ok in checks:
        fails += not ok
        lines.append(f"- {'PASS' if ok else 'FAIL'} {what}")
    kb = len(r.data()) / 1024
    lines.append(f"Record {kb:.0f} KB for {len(rec['rows'])} rows ({len(rec['rows']) / rec['odr_hz']:.1f} s); a trimmed "
                 f"capture (~3.1 s) is ~{3.1 * rec['odr_hz'] * 20 / 1024 + 3:.0f} KB, ~15 in the 2 MB flash.")
    lines.append(f"Record: {'PASS' if not fails else f'FAIL ({fails})'}\n")
    return fails


# ---------------------------------------------------------------- store, settings, power (D15-D17)
def store_tests(lines):
    r = subprocess.run([str(BUILD / "store_test")], capture_output=True, text=True)
    lines.append("## Swing store, settings, accel calibration, battery % and LED codes (D15-D17, B6): store_test on a fake NOR flash")
    try:
        d = json.loads(r.stdout)
    except ValueError:
        lines.append(f"- FAIL store_test crashed: {r.stderr[-300:]}")
        return 1
    fails = 0
    for c in d["checks"]:
        fails += not c["ok"]
        lines.append(f"- {'PASS' if c['ok'] else 'FAIL'} {c['what']}")
    duty = ", ".join(f"{k} {v:g} %" for k, v in d["info"]["led_duty_pct"].items())
    lines.append(f"LED on-time per code: {duty} (for the G1 current budget, estimate).")
    lines.append(f"Store: {'PASS' if not fails else f'FAIL ({fails})'}\n")
    return fails


# ---------------------------------------------------------------- Bluetooth logger (E19)
class SimTransport:
    """board_sim behind the BoardClient transport interface."""

    def __init__(self):
        self.p = subprocess.Popen([str(BUILD / "board_sim")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.on_notify = None
        self.connected = False
        self.mtu = 247
        self.split = 0          # notifications longer than MTU - 3 (Bluefruit would split them)

    def cmd(self, line):
        self.p.stdin.write(line + "\n")
        self.p.stdin.flush()
        out = []
        while True:
            l = self.p.stdout.readline().rstrip("\n")
            if l == "OK" or not l and self.p.poll() is not None:
                return out
            out.append(l)
            if l.startswith("N "):
                _, ch, hx = l.split(" ")
                if self.on_notify:
                    self.on_notify({"1": "status", "2": "control", "3": "data"}[ch], bytes.fromhex(hx))
            elif l == "DISCONNECTED":
                self.connected = False
            elif "Bluefruit would split" in l:
                self.split += 1

    def connect(self, mtu=247):
        self.mtu = mtu
        self.cmd(f"mtu {mtu}")
        self.connected = True
        self.cmd("connect")

    async def write_control(self, b):
        import ble_logger as bl
        if not self.connected:
            raise bl.Disconnected("not connected")
        out = self.cmd("write " + b.hex())
        while any(l.startswith("N ") for l in out) and self.connected:   # the board's loop keeps pumping
            out = self.cmd("pump")

    async def read_status(self):
        return bytes.fromhex([l for l in self.cmd("read_status") if l.startswith("R ")][0][2:])

    def close(self):
        self.p.stdin.close()
        self.p.wait()


def ble_tests(lines):
    import asyncio, os, shutil, tempfile
    sys.path.insert(0, str(REPO / "logger"))
    lines.append("## Bluetooth logger (E19): logger/ble_logger.py against board_sim (real C++ protocol + store, no radio)")
    out = BUILD / "sim"
    names = ["v2_ball_closed", "v2_air_fast", "v2_ball_tilted"]
    recs = []
    for name in names:
        tr = json.load(open(out / f"{name}_truth.json"))
        xoff = ",".join(str(x) for x in tr["sensor_bias"]["a"])
        subprocess.run([str(BUILD / "v2_cli"), "--report", "--capture", "--chunks", str(BUILD / f"ble_{name}.bin"), "--cal",
                        str(out / f"{name}_cal.csv"), "--xl-offset", xoff, str(out / f"{name}.csv")],
                       check=True, capture_output=True, text=True)
        recs.append(BUILD / f"ble_{name}.bin.rec")
    tmp = Path(tempfile.mkdtemp(prefix="gpp_ble_"))
    (tmp / "data" / "raw").mkdir(parents=True)
    os.environ["GPP_PROJECT"] = str(tmp)            # session_logger reads it at import
    for m in ("project_paths", "session_logger", "ble_logger"):
        sys.modules.pop(m, None)
    import session_logger as sl
    import ble_logger as bl
    import swing_record as sr
    checks = []
    t = SimTransport()
    msgs = []

    async def run():
        for rec in recs[:2]:
            t.cmd(f"store {rec}")                       # two swings stored while no Mac is connected
        t.connect(247)
        board = bl.BoardClient(t, log=msgs.append)
        st = await board.refresh_status()
        checks.append((f"status read: {st['stored']} stored, {st['unsent']} unsent, battery {st['battery_pct']} %, "
                       f"clock not synced yet", st["stored"] == 2 and st["unsent"] == 2 and not st["clock_synced"]))
        now = 1795000000
        await board.sync_time(now)
        s = await board.get_settings()
        checks.append(("settings: board defaults read (grip to face 0.89 m, trigger 600 dps)",
                       abs(s["grip_to_face_m"] - 0.89) < 1e-4 and s["trigger_dps"] == 600))
        s2 = await board.set_settings(dict(s, grip_to_face_m=0.84, sensor_to_face_m=(0.031, 0.0, -0.012), club="7iron"))
        refused = False
        try:
            await board.set_settings(dict(s2, trigger_dps=5000))
        except bl.BoardError as e:
            refused = "trigger" in str(e)
        s3 = await board.get_settings()
        checks.append(("settings: changed (0.84 m, offset, club 7iron) and read back; an out-of-range trigger is "
                       "refused with the reason, and the stored settings stay as they were",
                       s3["grip_to_face_m"] == 0.84 and s3["club"] == "7iron" and s3["sensor_to_face_m"][0] == 0.031
                       and refused))
        a1 = await board.set_settings(dict(s3, arm_timeout_s=180))
        bad = False
        try:
            await board.set_settings(dict(s3, arm_timeout_s=5))
        except bl.BoardError as e:
            bad = "arm_timeout" in str(e)
        a2 = await board.set_settings(dict(s3, arm_timeout_s=60))
        checks.append((f"settings: arming timeout (default {s['arm_timeout_s']} s) set to 180 s and back to 60; 5 s is refused "
                       f"with the reason", s["arm_timeout_s"] == 60 and a1["arm_timeout_s"] == 180 and bad
                       and a2["arm_timeout_s"] == 60))
        sess = sl.Session("sim", "", "ble", "board_sim", None, False)
        known = set()
        t.cmd("cut 150")                                 # the link drops 150 chunks into the first swing
        dropped = False
        try:
            await bl.sync_board(board, sess, known, log=msgs.append)
        except bl.Disconnected:
            dropped = True
        partial = board._partial.get(1)
        have = len(partial[0].parts) if partial else 0
        t.connect(247)
        board.attach(t)
        await bl.sync_board(board, sess, known, log=msgs.append)
        checks.append((f"connection dropped after {have} chunks of swing 1; after reconnecting only the missing "
                       f"chunks were asked for and both swings were saved", dropped and have == 150 and len(sess.swings) == 2))
        lst = await board.list_swings()
        st = await board.refresh_status()
        checks.append(("both swings acknowledged after saving (board: 0 unsent)",
                       all(a for _, _, a in lst) and st["unsent"] == 0 and st["clock_synced"]))
        # a new swing while connected
        board.event.clear()
        t.cmd("ms 5000")
        t.cmd(f"store {recs[2]}")
        ev = list(board.new_swings)
        board.new_swings.clear()
        await bl.sync_board(board, sess, known, log=msgs.append)
        checks.append((f"a swing stored while connected is announced (event for swing {ev}) and fetched",
                       ev == [3] and len(sess.swings) == 3))
        # smaller MTU, full queue
        t.cmd("reboot")
        t.cmd("budget 3")
        t.connect(185)
        board.attach(t)
        lst2 = await board.list_swings()
        data = await board.fetch(2)
        same_rows = sr.parse_record(data)["rows"] == sr.parse_record(open(recs[1], "rb").read())["rows"]
        checks.append((f"after a restart the board still lists the same 3 swings, acknowledged; at MTU 185 with a send "
                       f"queue of 3 swing 2 comes back identical ({bl.chunk_payload(185)}-byte chunks, none split)",
                       [x[0] for x in lst2] == [1, 2, 3] and all(a for *_, a in lst2) and same_rows and t.split == 0))
        t.cmd("budget 0")
        t.connect(100)
        board.attach(t)
        for _ in range(10):
            t.cmd(f"store {recs[0]}")
        lst3 = await board.list_swings()
        st = await board.refresh_status()
        checks.append((f"LIST at MTU 100 comes in parts: {len(lst3)} swings, matching the status count ({st['stored']})",
                       len(lst3) == st["stored"] and len(lst3) > 10 and t.split == 0))
        # discharge log (2026-12-05): --status-every 30 --auto-arm 45 on a fake clock (logger only, no protocol change)
        clk = [1000.0]
        per = bl.Periodic(status_every=30, auto_arm=45, clock=lambda: clk[0])
        plog, waits = [], []
        boot = (await board.refresh_status())["boot_id"]

        async def at(dt, *sim):
            clk[0] += dt
            for c in sim:
                t.cmd(c)
            await per.run(board, sess, log=plog.append)
            waits.append(per.wait_time())
            t.cmd("ms 1000")                             # the readable Status is refreshed once a second

        await at(0)                                      # t=0: status (idle) + armed
        await at(10)                                     # t=10: nothing due
        await at(20)                                     # t=30: status (armed, busy)
        await at(15)                                     # t=45: arm due but armed: skipped
        await at(15, "state 0")                          # t=60: status; the board disarmed itself (arm_timeout_s)
        await at(30)                                     # t=90: status (idle) + armed again
        st_end = await board.refresh_status()
        slog = [l.split(" ", 1)[1] for l in open(sess.dir / "serial.log", encoding="utf-8")
                if " # status " in l or " # auto-arm: " in l]
        want = [f"# status mv=4080 pct=87 charging=0 state={s} busy={b} boot={boot} low=0"
                for s, b in (("idle", 0), ("armed", 1), ("idle", 0), ("idle", 0))]
        got_status = [l.strip() for l in slog if l.startswith("# status")]
        order = ["s" if l.startswith("# status") else "a" for l in slog]
        checks.append((f"discharge log: --status-every 30 --auto-arm 45 over 90 s (fake clock): {len(got_status)} "
                       f"'# status mv=… pct=… charging=… state=… busy=… boot=…' lines in serial.log at 0/30/60/90 s with "
                       f"the board's values; armed {per.armed}x when idle, skipped {per.skipped}x while armed; "
                       f"next wake-ups {[round(w) for w in waits]} s",
                       got_status == want and order == ["s", "a", "s", "a", "s", "s", "a"] and per.armed == 2
                       and per.skipped == 1 and per.refused == 0 and st_end["state"] == "armed"
                       and [round(w) for w in waits] == [30, 20, 15, 15, 30, 30]
                       and sum(l.startswith("   # status") for l in plog) == 4
                       and bl.Periodic().wait_time() is None))
        checks.append(("discharge log: the board armed by --auto-arm can be cancelled (x) as usual",
                       await board.cancel()))
        # after a long drop the timers restart from now (no burst of catch-up reads), and a refused / busy arm
        clk[0] += 1000
        await per.run(board, sess, log=plog.append)
        caught_up = per.wait_time() == 30 and per.next_arm == clk[0] + 45

        class NoArm:                                     # the board answers ARM with 'no', then with ERR_BUSY
            def __init__(self):
                self.status, self.answers = None, [False, bl.BoardError("busy", bl.ERR_BUSY)]

            async def refresh_status(self):
                return {"state": "idle", "busy": False, "battery_mv": None, "battery_pct": None, "charging": False,
                        "boot_id": None, "low_battery": False}

            async def arm(self):
                a = self.answers.pop(0)
                if isinstance(a, Exception):
                    raise a
                return a

        per2 = bl.Periodic(status_every=10, auto_arm=10, clock=lambda: clk[0])
        nb = NoArm()
        await per2.run(nb, sess, log=plog.append)
        clk[0] += 10
        await per2.run(nb, sess, log=plog.append)
        tail = [l.split(" ", 1)[1].strip() for l in open(sess.dir / "serial.log", encoding="utf-8")][-4:]
        checks.append((f"discharge log: after a 1000 s gap the next status read is 30 s later (no catch-up burst); an ARM "
                       f"answered 'no' or busy is logged '# auto-arm: refused' and counted ({per2.refused}); a Status "
                       f"without a battery reading or boot count prints '-' ({tail[0]})",
                       caught_up and per2.refused == 2 and per2.armed == 0
                       and tail[0] == "# status mv=- pct=- charging=0 state=idle busy=0 boot=- low=0"
                       and tail[1] == "# auto-arm: refused" and tail[3] == "# auto-arm: refused"))
        # the program shuts off: ble_logger's quit sends SLEEP (protocol 0x0C)
        t.cmd("usb 1")
        on_usb = await board.sleep()
        t.cmd("usb 0")
        on_batt = await board.sleep()
        checks.append(("the program closing (ble_logger q) asks the board to sleep: accepted on battery, refused on USB power",
                       on_batt and not on_usb))
        sess.close()
        return sess

    try:
        sess = asyncio.run(run())
    except Exception as e:   # report, don't hide
        import traceback
        lines.append("- FAIL ble test crashed: " + traceback.format_exc().strip().splitlines()[-1])
        t.close()
        shutil.rmtree(tmp, ignore_errors=True)
        return 1
    t.close()
    d = sess.dir
    rows = list(csv.DictReader(open(d / "swings.csv", newline="")))
    ok_rows = len(rows) == 3 and [r["board_swing_id"] for r in rows] == ["1", "2", "3"]
    src = [r.get("time_source") for r in rows]
    t3 = rows[2]["time"] if len(rows) == 3 else ""
    checks.append((f"swings.csv: board ids 1-3; swings 1-2 (recorded before the clock was set) dated from the board's "
                   f"uptime, swing 3 from its clock ({t3} = sync time + 5 s)",
                   ok_rows and src == ["board uptime", "board uptime", "board clock"]
                   and t3 == bl.iso_local(1795000005)))
    good, sizes = True, []
    for i, rec in enumerate(recs, 1):
        src = sr.parse_record(open(rec, "rb").read())
        sizes.append(f"{len(src['rows'])} rows / {rec.stat().st_size / 1024:.0f} KB")
        raw = d / f"raw_{i:02d}.csv"
        got = [tuple(int(x) for x in l.split(",")[:10]) for l in open(raw) if l[:1].isdigit()] if raw.exists() else []
        prof = d / f"swing_{i:02d}.csv"
        good &= (got == src["rows"] and prof.exists() and bool(rows[i - 1].get("v2_speed_c_mps"))
                 and bool(rows[i - 1].get("tempo_ratio")))
    checks.append((f"each swing (the board's trimmed capture: {', '.join(sizes)}) has its 200 Hz profile, v1 tempo, "
                   f"v2 fields, and a raw_NN.csv identical to the board's rows", good))
    fails = 0
    for what, ok in checks:
        fails += not ok
        lines.append(f"- {'PASS' if ok else 'FAIL'} {what}")
    lines.append(f"Bluetooth logger: {'PASS' if not fails else f'FAIL ({fails})'}\n")
    shutil.rmtree(tmp, ignore_errors=True)
    return fails


# ---------------------------------------------------------------- swing loop on the board (G1)
BOARD_SIMS = [   # name, sim args: 4 s of address so the 2 s arming (settle + still check) comes first
    ("v2_board_ball", ["--ball", "--odr", "1934", "--address-ms", "4000", "--seed", "31"]),
    ("v2_board_air", ["--odr", "1934", "--address-ms", "4000", "--down-ms", "400", "--ratio", "2.6", "--seed", "32"]),
]


def web_arming_lines():
    """The (prefix, kind) pairs the Swing Lab's live video listens for, read from web/swinglab/recorder.py."""
    import ast, re
    src = (REPO / "web" / "swinglab" / "recorder.py").read_text()
    m = re.search(r"ARMING_LINES = (\(.*?\))\n\n", src, re.S)
    return ast.literal_eval(m.group(1)) if m else ()


def board_tests(lines):
    import os, shutil, tempfile
    sys.path.insert(0, str(REPO / "logger"))
    import swing_record as sr
    out = BUILD / "sim"
    fails = 0
    lines.append("## Swing loop on the board (G1): arming, capture, analysis from the ring, report, record; sleep")
    # 1. the loop's own tests (no sim) + the pipeline on each sim
    first = True
    web = web_arming_lines()
    for name, args in BOARD_SIMS:
        tr = run_sim(name, args, "v2", out)
        xoff = ",".join(str(x) for x in tr["sensor_bias"]["a"])
        prefix = BUILD / name
        ck = bench_clock()
        tick = ["--real-tick-ps", str(ck["real_tick_ps"])] if ck else []
        r = subprocess.run([str(BUILD / "board_test"), str(out / f"{name}.csv"), str(prefix), "--xl-offset", xoff, *tick],
                           capture_output=True, text=True)
        res = [l for l in r.stdout.splitlines() if l.startswith(("PASS", "FAIL"))]
        e2e = next((json.loads(l[4:]) for l in r.stdout.splitlines() if l.startswith("E2E ")), None)
        n_loop = sum(1 for l in res if not l.startswith(("PASS simulated", "FAIL simulated", "PASS analysis", "FAIL analysis",
                                                          "PASS the report", "FAIL the report", "PASS record", "FAIL record",
                                                          "PASS after", "FAIL after")))
        if first:
            lines.append("Swing loop (SwingLoop, Button, ClockCheck) and sleep (SleepPolicy) without a sensor:")
            lines += ["- " + l for l in res[:n_loop]]
            first = False
        lines.append(f"Whole pipeline, {name} ({'ball' if tr['impact']['ball'] else 'air'} swing, sensor clock as measured on "
                     f"the bench ({(e2e or {}).get('real_tick_us', 0):.4f} us per count), stored accel offsets applied):")
        lines += ["- " + l for l in res[n_loop:]]
        fails += r.returncode != 0
        if r.returncode or not e2e:
            lines.append(f"- FAIL board_test: {r.stderr.strip()[-300:]}")
            continue
        serial = (BUILD / f"{name}_serial.txt").read_text()
        # 2. through the USB logger, as a session
        tmp = Path(tempfile.mkdtemp(prefix="gpp_board_"))
        (tmp / "data" / "raw").mkdir(parents=True)
        lg = subprocess.run([sys.executable, str(REPO / "logger" / "session_logger.py"), "--replay", str(prefix) + "_serial.txt",
                             "--club", "bench", "--no-vault", "--no-test-log"], capture_output=True, text=True,
                            env=dict(os.environ, GPP_PROJECT=str(tmp)))
        sess = sorted((tmp / "data" / "raw").iterdir())
        checks = []
        if lg.returncode or not sess:
            checks.append((f"logger: {lg.stderr.strip()[-200:]}", False))
        else:
            d = sess[0]
            rows = list(csv.DictReader(open(d / "swings.csv", newline="")))
            row = rows[0] if rows else {}
            checks.append((f"session_logger saved 1 swing ({len(rows)}), tempo ratio {row.get('tempo_ratio')}, "
                           f"v2_status '{row.get('v2_status')}'",
                           len(rows) == 1 and bool(row.get("tempo_ratio")) and row.get("v2_status") == "ok - no club alignment yet"))
            raw = d / "raw_01.csv"
            raw_rows = [l.split(",") for l in open(raw) if l[:1].isdigit()] if raw.exists() else []
            checks.append((f"raw_01.csv saved with the whole capture ({len(raw_rows)} rows of {e2e['capture_rows']}; "
                           f"{e2e['capture_rows'] / 1934:.2f} s)", len(raw_rows) == e2e["capture_rows"]))
            # event times: v2_*_ms are on the raw block's clock; + its first row's time = the parser's clock,
            # which starts at the first FIFO row (= the sim's t 0). Durations don't depend on that offset.
            t0 = e2e["first_row_us"] / 1000
            ev = tr["events_ms"]
            got = {k: float(row.get(f"v2_{k}_ms") or "nan") + t0 for k in ("takeaway", "top", "impact")}
            back, down = got["top"] - got["takeaway"], got["impact"] - got["top"]
            tb, td = ev["top"] - ev["takeaway"], ev["impact"] - ev["top"]
            errs = {k: got[k] - ev[k] for k in got}
            checks.append((f"1 ms events vs the sim's truth: takeaway {errs['takeaway']:+.1f}, top {errs['top']:+.1f}, impact "
                           f"{errs['impact']:+.1f} ms (within 10); backswing {back - tb:+.1f}, downswing {down - td:+.1f} ms "
                           f"(within 5: the freq_fine correction leaves ~0.08 %)",
                           all(abs(e) <= 10 for e in errs.values()) and abs(back - tb) <= 5 and abs(down - td) <= 5))
            want_ball = "yes" if tr["impact"]["ball"] else "no"
            checks.append((f"impact: v2_ball {row.get('v2_ball')} (truth {want_ball}), shock {row.get('v2_impact_shock_g')} g",
                           row.get("v2_ball") == want_ball))
            ppm = float(row.get("v2_clock_check_ppm") or "nan")
            checks.append((f"sensor clock: {row.get('v2_clock_us_per_tick')} us per count from freq_fine; the crystal check "
                           f"reports {ppm:+.0f} ppm (expected {e2e['expect_ppm']:+.0f})", abs(ppm - e2e["expect_ppm"]) < 30))
            checks.append(("no club angles or speeds a/b without an alignment (bench)",
                           not row.get("v2_address_loft_deg") and not row.get("v2_speed_a_mps")
                           and bool(row.get("v2_speed_c_mps"))))
            # 3. the stored record = the USB copy
            rec = sr.parse_record((BUILD / f"{name}.rec").read_bytes())
            same = len(rec["rows"]) == len(raw_rows) and all([int(x) for x in a[:10]] == list(b)
                                                                 for a, b in zip(raw_rows, rec["rows"]))
            block = serial[serial.index("SWING_BEGIN"):serial.index("SWING_END") + len("SWING_END\n")]
            checks.append((f"stored record ({len((BUILD / f'{name}.rec').read_bytes()) // 1024} KB, CRC ok): rows identical to "
                           f"raw_01.csv, summary = the USB SWING block, flags ball={rec['ball']} tempo={rec['tempo_ok']}",
                           same and rec["summary"] == block and rec["ball"] == tr["impact"]["ball"] and rec["tempo_ok"]))
        # 4. the arming lines the Swing Lab's live video listens for
        kinds = []
        for l in serial.splitlines():
            for pre, kind in web:
                if l.startswith(pre):
                    kinds.append(kind)
        checks.append((f"Swing Lab live video sees the arming lines in order: {' -> '.join(kinds)} (web/swinglab/recorder.py ARMING_LINES)",
                       kinds == ["arming", "armed"] and "# Press the button to arm again." in serial))
        checks.append((f"RAM beside the ring: ring {e2e['ring_kb']:.0f} KB + rate array {e2e['rate_kb']:.0f} KB = "
                       f"{e2e['ring_kb'] + e2e['rate_kb']:.0f} KB (no float copies of the rows)",
                       e2e["ring_kb"] + e2e["rate_kb"] < 165))
        for what, ok in checks:
            fails += not ok
            lines.append(f"- {'PASS' if ok else 'FAIL'} {what}")
        shutil.rmtree(tmp, ignore_errors=True)

    # 5. the analysis read from the ring = from an array copy, and without club alignment
    lines.append("Analysis paths on the v2 sims (v2_cli --capture):")
    for name, args, _ in V2_CASES:
        tr = json.load(open(out / f"{name}_truth.json"))
        xoff = ",".join(str(x) for x in tr["sensor_bias"]["a"])
        base = [str(BUILD / "v2_cli"), "--cal", str(out / f"{name}_cal.csv"), "--xl-offset", xoff, "--capture"]
        a = json.loads(subprocess.run(base + [str(out / f"{name}.csv")], check=True, capture_output=True, text=True).stdout)
        b = json.loads(subprocess.run(base + ["--no-align", str(out / f"{name}.csv")], check=True, capture_output=True,
                                      text=True).stdout)
        # without a strike, impact is where the shaft is back at address, which only a known shaft can tell: within 2 ms here
        at = [x.get("t", {}).pop("impact", -9) for x in (a, b)]
        close = at[0] == at[1] if a.get("ball") else abs(at[0] - at[1]) < 2
        # takeaway and top are the head's then, the turning's here. The head moves 5 mm up to 18 ms before the turning counts, and
        # these downswings start so softly (0.004 deg in the first 13 ms) that the head's top is only good to that
        for k, lim in (("takeaway", 25), ("top_reversal", 15)):
            at = [x.get("t", {}).pop(k, -99) for x in (a, b)]
            close = close and abs(at[0] - at[1]) < lim
        same_core = (b.get("ok") and not b.get("aligned") and close and a.get("t") == b.get("t") and a.get("ball") == b.get("ball")
                     and abs(a.get("speed_c_impact", 0) - b.get("speed_c_impact", 1)) < (1e-6 if a.get("ball") else 0.3) and b.get("address_loft_deg") == 0)
        ok = a.get("ring_same_as_array") and b.get("ring_same_as_array") and a.get("aligned") and same_core
        fails += not ok
        lines.append(f"- {'PASS' if ok else 'FAIL'} {name}: report from the ring identical to the array copy (aligned and not); "
                     f"without alignment the same events, ball call and speed c (takeaway, top and an air swing's impact close by), club angles left out")
    # 6. the stored accel scale is applied: a copy of a sim with its low-g scaled by (1.02, 0.98, 1.01)
    name = "v2_ball_closed"
    tr = json.load(open(out / f"{name}_truth.json"))
    off = tr["sensor_bias"]["a"]
    scl = (1.02, 0.98, 1.01)
    lsb = 0.488e-3
    src = (out / f"{name}.csv").read_text().splitlines()
    scaled = []
    for l in src:
        if not l[:1].isdigit():
            scaled.append(l)
            continue
        v = l.split(",")
        for i in range(3):
            g = int(v[4 + i]) * lsb
            v[4 + i] = str(max(-32768, min(32767, round(((g - off[i]) * scl[i] + off[i]) / lsb))))
        scaled.append(",".join(v))
    (out / f"{name}_scaled.csv").write_text("\n".join(scaled) + "\n")
    cal_scaled = []
    for l in (out / f"{name}_cal.csv").read_text().splitlines():
        if not l[:1].isdigit():
            cal_scaled.append(l)
            continue
        v = l.split(",")
        for i in range(3):
            g = int(v[4 + i]) * lsb
            v[4 + i] = str(round(((g - off[i]) * scl[i] + off[i]) / lsb))
        cal_scaled.append(",".join(v))
    (out / f"{name}_scaled_cal.csv").write_text("\n".join(cal_scaled) + "\n")
    xoff = ",".join(str(x) for x in off)
    def run(csvf, calf, extra):
        return json.loads(subprocess.run([str(BUILD / "v2_cli"), "--cal", str(calf), "--xl-offset", xoff, *extra, str(csvf)],
                                         check=True, capture_output=True, text=True).stdout)
    ref = run(out / f"{name}.csv", out / f"{name}_cal.csv", [])
    fixed = run(out / f"{name}_scaled.csv", out / f"{name}_scaled_cal.csv", ["--xl-scale", ",".join(map(str, scl))])
    raw = run(out / f"{name}_scaled.csv", out / f"{name}_scaled_cal.csv", [])
    keys = ("address_loft_deg", "address_lie_deg", "address_face_deg")
    d_fix = max(abs(fixed[k] - ref[k]) for k in keys)
    d_raw = max(abs(raw[k] - ref[k]) for k in keys)
    sp_fix = abs(fixed["speed_c_impact"] / ref["speed_c_impact"] - 1) * 100
    ok = d_fix < 0.02 and sp_fix < 0.3 and d_raw > 0.1
    fails += not ok
    lines.append(f"- {'PASS' if ok else 'FAIL'} stored accel scale applied: low-g scaled by {scl}; with the scale the address "
                 f"angles match the unscaled swing within {d_fix:.3f}° and speed c within {sp_fix:.2f} % "
                 f"(without it they're off by up to {d_raw:.2f}°)")
    lines.append(f"Swing loop: {'PASS' if not fails else f'FAIL ({fails})'}\n")
    return fails


# ---------------------------------------------------------------- bench recordings (real v2 data)
BENCH = [f"2026-11-26_bench_0{i}" for i in range(4, 9)]   # still tests, 6-position statics, hand turns
BENCH_STILL = ["2026-11-26_bench_04", "2026-11-26_bench_05"]   # clean still tests, warm and cold start
BENCH_SIX = "2026-11-26_bench_06"                            # accel calibration, 6 faces
# The calibration the board stored with K (6 faces + 2 odd angles), as its 'k' command prints it
# (vault v2.0 bench and build plan, test 6). The board's own K positions weren't saved to a file.
BENCH_STORED_CAL = {"offset": (0.0020, -0.0046, 0.0038), "scale": (0.9988, 0.9990, 0.9984)}


def bench_rows(names):
    rows = []
    for n in names:
        f = RAW / n / "statics.csv"
        if f.exists():
            rows += [dict(r, session=n) for r in csv.DictReader(open(f, newline=""))]
    return rows


def bench_clock():
    """The bench sensor's real timestamp count from the still tests: the board counted the rows
    by its crystal (rate_hz) and by the sensor's timestamps at the nominal 21.7 us (0.3.x firmware,
    rate_sensor_clock_hz), so the real count = 21.7 us x sensor-clock rate / crystal rate."""
    rows = [r for r in bench_rows(BENCH) if r.get("rate_hz") and r.get("rate_sensor_clock_hz")]
    if not rows:
        return None
    xt = [float(r["rate_hz"]) for r in rows]
    nom = [float(r["rate_sensor_clock_hz"]) for r in rows]
    ff = sorted({int(r["freq_fine"]) for r in rows if r.get("freq_fine")})
    real_tick_us = 21.7 * (sum(nom) / len(nom)) / (sum(xt) / len(xt))
    return dict(n=len(rows), xtal=(min(xt), max(xt)), nominal=(min(nom), max(nom)), freq_fine=ff,
                real_tick_ps=round(real_tick_us * 1e6), real_tick_us=real_tick_us)


def bench_tests(lines):
    import os, shutil, tempfile
    lines.append("## Bench recordings (real v2 data: 2026-11-26_bench_04 to _08, read only)")
    present = [n for n in BENCH if (RAW / n / "serial.log").exists()]
    if not present:
        lines.append("- (bench sessions not found: skipped)\nBench data: PASS\n")
        return 0
    checks = []
    # 1. the USB logger, replayed on every bench serial.log: the same statics.csv as saved
    for n in present:
        tmp = Path(tempfile.mkdtemp(prefix="gpp_bench_"))
        (tmp / "data" / "raw").mkdir(parents=True)
        subprocess.run([sys.executable, str(REPO / "logger" / "session_logger.py"), "--replay", str(RAW / n / "serial.log"),
                        "--club", "bench", "--no-vault", "--no-test-log"], capture_output=True, text=True,
                       env=dict(os.environ, GPP_PROJECT=str(tmp)))
        new = sorted((tmp / "data" / "raw").iterdir())
        old = list(csv.DictReader(open(RAW / n / "statics.csv", newline="")))
        got = list(csv.DictReader(open(new[0] / "statics.csv", newline=""))) if new and (new[0] / "statics.csv").exists() else []
        skip = {"time", "windows_file"}
        same = (len(old) == len(got) and all({k: v for k, v in a.items() if k not in skip} ==
                                              {k: v for k, v in b.items() if k not in skip} for a, b in zip(old, got)))
        wins = all((new[0] / r["windows_file"]).read_text() == (RAW / n / r["windows_file"]).read_text() for r in got) if same else False
        checks.append((f"logger replay of {n}/serial.log: {len(got)} static test(s), statics.csv and the 2 s windows identical "
                       f"to what was saved", same and wins))
        shutil.rmtree(tmp, ignore_errors=True)
    # 2. the board's accel fit on the real 6-position statics vs analysis/accel_calibration.py's fit
    six = bench_rows([BENCH_SIX])
    means = [[float(r[f"accel_mean_g_{k}"]) for k in "xyz"] for r in six]
    if len(means) >= 6:
        import accel_calibration as ac
        pf = ac.fit(means, 6)
        py_off, py_sc = pf[:3], [1 / pf[3 + i] for i in range(3)]
        d = json.loads(subprocess.run([str(BUILD / "accelcal_cli")], input="\n".join(",".join(map(str, m)) for m in means),
                                      capture_output=True, text=True).stdout)
        do = max(abs(d["offset"][i] - py_off[i]) for i in range(3))
        ds = max(abs(d["scale"][i] - py_sc[i]) for i in range(3))
        checks.append((f"accel fit on {BENCH_SIX}'s 6 faces: board C++ offset {', '.join(f'{v:+.4f}' for v in d['offset'])} g, "
                       f"scale {', '.join(f'{v:.4f}' for v in d['scale'])}; Python fit within {do * 1000:.2f} mg / {ds:.5f} "
                       f"(limit 0.2 mg / 0.0002; 6 positions for 6 unknowns is an exact fit, so the check that counts is the next one)",
                       d["ok"] and do < 0.0002 and ds < 0.0002 and d["max_g"] < 0.002))
        so = max(abs(d["offset"][i] - BENCH_STORED_CAL["offset"][i]) for i in range(3))
        checks.append((f"that fit vs the calibration the board stored with K (other positions, same day): offsets within "
                       f"{so * 1000:.1f} mg (limit 1.5)", so < 0.0015))
        # 3. the stored calibration, applied by the board's own code (applyCal -> lowG) to real still positions
        flat = bench_rows(BENCH_STILL)
        pos = means + [[float(r[f"accel_mean_g_{k}"]) for k in "xyz"] for r in flat]
        cal = BENCH_STORED_CAL
        a = json.loads(subprocess.run([str(BUILD / "accelcal_cli"), "--apply", ",".join(map(str, cal["offset"])),
                                       ",".join(map(str, cal["scale"]))],
                                      input="\n".join(",".join(map(str, m)) for m in pos), capture_output=True, text=True).stdout)
        err_cal = max(abs(g[0] - 1) for g in a["g"]) * 1000
        err_raw = max(abs(g[1] - 1) for g in a["g"]) * 1000
        checks.append((f"stored calibration applied by the board's code (applyCal, lowG) to {len(pos)} real still positions "
                       f"(6 faces + {len(flat)} flat still tests): |g| within {err_cal:.2f} mg of 1 g (raw: {err_raw:.1f} mg; "
                       f"limit 1.5 mg, the counts are 0.49 mg)", err_cal < 1.5 and err_raw > err_cal))
    # 4. the sensor clock
    ck = bench_clock()
    if ck:
        import math as _m
        corr_ps = 1e12 / (46080 * (1 + 0.0013 * ck["freq_fine"][0])) if len(ck["freq_fine"]) == 1 else float("nan")
        resid = (corr_ps / ck["real_tick_ps"] - 1) * 1e6
        checks.append((f"sensor clock over {ck['n']} still tests: {ck['xtal'][0]}–{ck['xtal'][1]} Hz by the crystal, "
                       f"{ck['nominal'][0]}–{ck['nominal'][1]} Hz by the timestamps at 21.7 us, freq_fine {ck['freq_fine']} "
                       f"-> real count {ck['real_tick_us']:.4f} us; the freq_fine count ({corr_ps / 1e6:.4f} us) leaves "
                       f"{resid:+.0f} ppm (limit ±1500: freq_fine has 0.13 % steps); section 13 runs the pipeline at this clock",
                       len(ck["freq_fine"]) == 1 and ck["xtal"][1] - ck["xtal"][0] <= 0.2 and abs(resid) < 1500))
    # 5. noise: the simulator and the still-check limits against the measured noise
    still = bench_rows(BENCH_STILL)
    if still:
        def mean(key):
            return sum(float(r[f"{key}_{k}"]) for r in still for k in "xyz") / (3 * len(still))
        g_sd, a_sd, h_sd = mean("gyro_noise_std_dps"), mean("accel_noise_std_mg"), mean("hg_noise_std_mg")
        sim = [l.split(",") for l in open(BUILD / "sim" / "v2_board_ball.csv") if l[:1].isdigit()]
        n0 = int(1934 * 3.5)                                    # the sim's 4 s address, before any motion
        def sd(col, scale):
            out = []
            for c in col:
                v = [int(r[c]) * scale for r in sim[:n0]]
                m = sum(v) / len(v)
                out.append(_m.sqrt(sum((x - m) ** 2 for x in v) / (len(v) - 1)))
            return sum(out) / 3
        sg, sa, sh = sd((1, 2, 3), 0.140), sd((4, 5, 6), 0.488), sd((7, 8, 9), 10.417)
        ok = all(0.75 <= s_ / b_ <= 1.33 for s_, b_ in ((sg, g_sd), (sa, a_sd), (sh, h_sd)))
        checks.append((f"simulator noise vs the bench still tests: gyro {sg:.3f} vs {g_sd:.3f} dps, low-g {sa:.2f} vs {a_sd:.2f} mg, "
                       f"high-g {sh:.1f} vs {h_sd:.1f} mg (within -25/+33 %)", ok))
        p2p = 6.6 * g_sd                                       # expected max-min over ~970 samples of Gaussian noise
        checks.append((f"still check at arming: the bench noise gives ~{p2p:.2f} dps wobble over 0.5 s against the 10 dps limit "
                       f"({10 / p2p:.0f}x margin); K's 'it moved' limits 0.3 dps / 4 mg sd are {0.3 / g_sd:.1f}x / {4 / a_sd:.1f}x "
                       f"the bench noise", p2p < 2 and 0.3 / g_sd >= 2 and 4 / a_sd >= 2))
    fails = 0
    for what, ok in checks:
        fails += not ok
        lines.append(f"- {'PASS' if ok else 'FAIL'} {what}")
    lines.append("No raw sample rows were saved on the bench yet (the still tests send 2 s window means and a summary); the hand "
                 "swings of bench test 9 will be the first real raw swings for these tests.")
    lines.append(f"Bench data: {'PASS' if not fails else f'FAIL ({fails})'}\n")
    return fails


# ---------------------------------------------------------------- fault injection (2026-11-30)
def ble_fault_tests(lines):
    """Bluetooth drop-outs against logger/ble_logger.py and board_sim (the real protocol + store)."""
    import asyncio, os, random, struct, tempfile
    sys.path.insert(0, str(REPO / "logger"))
    tmp = Path(tempfile.mkdtemp(prefix="gpp_blefault_"))
    (tmp / "data" / "raw").mkdir(parents=True)
    os.environ["GPP_PROJECT"] = str(tmp)
    for m in ("project_paths", "session_logger", "ble_logger"):
        sys.modules.pop(m, None)
    import session_logger as sl
    import ble_logger as bl
    import swing_record as sr
    small, big = BUILD / "ble_small.bin.rec", BUILD / "ble_v2_air_fast.bin.rec"
    if not small.exists() or not big.exists():
        lines.append("- FAIL Bluetooth fault tests: records missing (sections 12 and 15 write them)")
        return 1
    small_b, big_b = small.read_bytes(), big.read_bytes()
    same = lambda a, b: sr.parse_record(a)["rows"] == sr.parse_record(b)["rows"] and \
        sr.parse_record(a)["summary"] == sr.parse_record(b)["summary"]
    res = []

    async def fresh(rec, mtu):
        t = SimTransport()
        t.cmd(f"store {rec}")
        t.connect(mtu)
        return t, bl.BoardClient(t, log=lambda m: None)

    async def run():
        # 1. a disconnect at every chunk of a small swing (MTU 100: 87-byte chunks), resumed after reconnecting
        total = -(-len(small_b) // bl.chunk_payload(100))
        bad = []
        for k in range(total + 1):
            t, b = await fresh(small, 100)
            t.cmd(f"cut {k}")
            try:
                d = await b.fetch(1)
                cut = False
            except bl.Disconnected:
                cut = True
                t.connect(100)
                b.attach(t)
                d = await b.fetch(1)
            await b.ack(1)
            st = await b.refresh_status()
            if not same(d, small_b) or st["unsent"] != 0 or (k < total) != cut:
                bad.append(k)
            t.close()
        res.append((f"a disconnect at every chunk of a small swing (0..{total}, the last one = before the board's "
                    f"'done'), then a resume: the swing arrives byte-identical every time and is acknowledged"
                    + (f"; bad at {bad}" if bad else ""), not bad))
        # 2. a full swing: cuts at the first, middle and last chunk, the MTU changing between connections
        t, b = await fresh(big, 247)
        n = -(-len(big_b) // bl.chunk_payload(247))
        ok = True
        for cut, mtu in ((0, 100), (n // 2, 185), (n - 1, 247)):
            t.cmd(f"cut {cut}")
            try:
                await b.fetch(1)
                ok = False                      # it should have been cut
            except bl.Disconnected:
                pass
            t.connect(mtu)
            b.attach(t)
        d = await b.fetch(1)
        ok &= same(d, big_b) and t.split == 0
        t.close()
        res.append((f"a full swing ({n} chunks) cut at its first, middle and last chunk, reconnecting at MTU 100, 185 "
                    f"and 247 in turn: it arrives byte-identical, no notification ever split", ok))
        # 3. the ACK's answer is lost (the board has it, the Mac doesn't know): the next sync doesn't fetch it again
        t, b = await fresh(small, 247)
        sess = sl.Session("simfault", "", "ble", "board_sim", None, False)
        known = set()
        orig = t.write_control

        async def drop_on_ack(x):
            if x[0] == 0x04:
                t.cmd("write " + x.hex())
                t.cmd("disconnect")
                t.connected = False
                return
            await orig(x)
        t.write_control = drop_on_ack
        try:
            await bl.sync_board(b, sess, known, log=lambda m: None)
            lost = False
        except bl.Disconnected:
            lost = True
        t.write_control = orig
        t.connect(247)
        b.attach(t)
        await bl.sync_board(b, sess, known, log=lambda m: None)
        lst = await b.list_swings()
        res.append(("the answer to the ACK lost with the connection: after reconnecting the swing is not fetched or saved "
                    "again (saved once, the board has it acknowledged)",
                    lost and len(sess.swings) == 1 and lst and all(a for *_, a in lst)))
        t.close()
        # 4. the board is armed (sensor running): 'busy'; the logger waits and fetches after the swing
        t, b = await fresh(small, 247)
        t.cmd("state 1")
        task = asyncio.create_task(b.fetch(1))
        await asyncio.sleep(1.5)
        waited = not task.done()
        t.cmd("state 0")
        d = await asyncio.wait_for(task, 20)
        res.append(("the board armed (error 6, busy): the logger waits for idle instead of failing, then the swing "
                    "arrives byte-identical", waited and same(d, small_b)))
        t.close()
        # 5. duplicated, out-of-order chunks and a stale chunk of another size
        r = sr.Reassembler()
        pay = bl.chunk_payload(100)
        cnt = -(-len(big_b) // pay)
        chunks = [struct.pack("<BBIHH", 1, 1, 9, i, cnt) + big_b[i * pay:(i + 1) * pay] for i in range(cnt)]
        stale = struct.pack("<BBIHH", 1, 1, 9, 3, -(-len(big_b) // 234)) + big_b[3 * 234:4 * 234]
        order = chunks + chunks[::7]
        random.Random(5).shuffle(order)
        r.feed(order[0])
        r.feed(stale)
        for c in order[1:]:
            r.feed(c)
        # the stale chunk first: the reassembler starts with the wrong size until the board's 82 corrects it
        r2 = sr.Reassembler(9)
        r2.feed(stale)
        r2.feed(struct.pack("<BBIHH", 1, 1, 4, 0, 2) + b"x" * 10)    # a late chunk of another swing
        for c in chunks[:5]:
            r2.feed(c)
        r2.adopt_total(cnt)                                           # the 82 says how many there are
        for c in chunks:
            r2.feed(c)
        res.append((f"chunks arriving out of order, {len(chunks[::7])} twice, and a stale chunk from a transfer with "
                    f"another chunk size: the stale one is ignored, the swing is exact; with the stale chunk first and "
                    f"a late chunk of another swing, the board's 'done' count puts it right",
                    r.complete() and r.data() == big_b and r.ignored == 1 and r2.complete() and r2.data() == big_b))
        # the button arms the board in the middle of a transfer: it stops, the logger waits, then gets the rest
        t, b = await fresh(big, 247)
        t.cmd("arm_after 120")
        task = asyncio.create_task(b.fetch(1))
        await asyncio.sleep(2.5)
        had = len(b._partial[1][0].parts)
        mid = not task.done() and had == 120
        after = {"data": 0, "get": 0}
        notify, write = t.on_notify, t.write_control

        def count_notify(ch, data):
            after["data"] += ch == "data"
            notify(ch, data)

        async def count_write(x):
            after["get"] += x[0] == 0x02
            await write(x)
        t.on_notify, t.write_control = count_notify, count_write
        t.cmd("state 0")
        d = await asyncio.wait_for(task, 30)
        res.append((f"the board armed after 120 of {n} chunks: the transfer stops there, the logger waits (Status 'busy'), "
                    f"then asks only for the {after['data']} missing chunks (no new GET) and the swing is byte-identical",
                    mid and after["get"] == 0 and after["data"] == n - had and same(d, big_b)))
        t.close()
        # 6. a swing overwritten on the board (flash full) between the list and its fetch: logged, skipped, the rest saved
        t, b = await fresh(small, 247)
        msgs = []
        orig_fetch = b.fetch
        filled = []

        async def fill_then_fetch(sid, rounds=6):
            if sid == 1 and not filled:
                filled.append(1)
                for _ in range(18):
                    t.cmd(f"store {big}")
            return await orig_fetch(sid, rounds)
        b.fetch = fill_then_fetch
        sess = sl.Session("simfault2", "", "ble", "board_sim", None, False)
        known = set()
        await bl.sync_board(b, sess, known, log=msgs.append)   # swing 1: gone -> logged, skipped (no error)
        first = len(sess.swings)
        await bl.sync_board(b, sess, known, log=msgs.append)   # the next sync gets the swings stored meanwhile
        st = await b.refresh_status()
        res.append((f"a swing overwritten on the board (flash full) between the list and its fetch: the logger says so "
                    f"('{next((m.strip() for m in msgs if 'overwritten' in m), '')}') without failing the sync; the next "
                    f"sync saves the {len(sess.swings)} swings stored meanwhile; the board's Status counts the lost one "
                    f"in 'dropped' ({st['dropped']})",
                    any("overwritten" in m for m in msgs) and first == 0 and len(sess.swings) >= 15 and st["dropped"] >= 1))
        t.close()

    asyncio.run(run())
    fails = 0
    for what, ok in res:
        lines.append(f"- {'PASS' if ok else 'FAIL'} {what}")
        fails += not ok
    return fails


def fault_tests(lines):
    lines.append("## Fault injection (hardening before the club build): power cuts and a full flash "
                 "(sensor, Bluetooth and battery faults: next steps)")
    sims = [str(BUILD / "sim" / f"{name}.csv") for name, _ in BOARD_SIMS]   # written by section 13
    r = subprocess.run([str(BUILD / "fault_test"), *sims], capture_output=True, text=True)
    res = [l for l in r.stdout.splitlines() if l.startswith(("PASS", "FAIL"))]
    lines += ["- " + l for l in res]
    fails = sum(1 for l in res if l.startswith("FAIL"))
    # the format-2 record (a sensor restart at impact) through the Mac's reader: the capture's exact times
    rec, times = BUILD / "ble_fault_gap.bin.rec", BUILD / "fault_gap_times.txt"
    if rec.exists() and times.exists():
        sys.path.insert(0, str(REPO / "logger"))
        import swing_record as sr
        try:
            d = sr.parse_record(rec.read_bytes())
            want = [int(x) for x in times.read_text().split()]
            got = [row[0] for row in d["rows"]]
            ok = d["format"] == 2 and d["gap_at_event"] and got == want and "# v2_ball: unknown" in d["summary"]
            big = max(b - a for a, b in zip(got, got[1:]))
            msg = (f"logger/swing_record.py reads the format-2 record: {len(got)} rows at the capture's exact times "
                   f"(longest step {big / 1000:.1f} ms, past the 65.5 ms a 16-bit step holds), flag 'gap at event', "
                   f"'v2_ball: unknown'")
        except Exception as e:   # noqa: BLE001 - reported as a failure
            ok, msg = False, f"logger/swing_record.py on the format-2 record: {e}"
        lines.append(f"- {'PASS' if ok else 'FAIL'} {msg}")
        fails += not ok
    # the Mac's Status parser on the 32-byte Status (lost count, battery-fault flag) and on a 28-byte one
    sys.path.insert(0, str(REPO / "logger"))
    import importlib, struct as _st
    try:
        bl = importlib.import_module("ble_logger")
        b32 = _st.pack("<BBBBHHHIIhIII", 1, 0, 255, 64, 0, 2, 1, 9, 0, 0x7FFF, 1000, 5, 3)
        s32, s28 = bl.parse_status(b32), bl.parse_status(b32[:28])
        ok = s32["lost"] == 3 and s32["battery_fault"] and s28["lost"] is None and "3 swing(s) lost" in bl.fmt_status(s32)
        why = ""
    except Exception as e:   # noqa: BLE001 - reported as a failure
        ok, why = False, f": {e!r}"
    lines.append(f"- {'PASS' if ok else 'FAIL'} logger/ble_logger.py reads the 32-byte Status (lost 3, battery reading "
                 f"fault, shown in its status line) and still a 28-byte one{why}")
    fails += not ok
    if r.returncode and not fails:
        lines.append(f"- FAIL fault_test crashed: {r.stderr.strip()[-300:]}")
        fails = 1
    fails += ble_fault_tests(lines)
    lines.append(f"Fault injection: {'PASS' if not fails else f'FAIL ({fails})'}\n")
    return fails


# ---------------------------------------------------------------- the sensor in the printed head (v2.2)
POSE = PROJECT / "hardware" / "cad" / "v2.2 mockup" / "sensor_pose_v2.2.json"


def head_tests(lines):
    from concurrent.futures import ThreadPoolExecutor
    out = BUILD / "sim"
    checks = []
    lines.append("## The sensor in the v2.2 head: CAD pose, alignment against it, CAD stand-in")
    pose = json.load(open(POSE))
    ax = pose["in_sensor_axes"]
    dot3 = lambda a, b: sum(x * y for x, y in zip(a, b))
    # the pose file itself: a proper rotation, and the same geometry as both prototypes' frame files
    R = pose["rotation_head_from_sensor"]
    X, Y, Z = zip(*R)
    det = dot3((X[1] * Y[2] - X[2] * Y[1], X[2] * Y[0] - X[0] * Y[2], X[0] * Y[1] - X[1] * Y[0]), Z)
    frames = [json.load(open(POSE.parent / f)) for f in pose["heads"]]
    lever = [dot3([f - c for f, c in zip(pose["face_centre"], pose["chip_centre"])], e) / 1000 for e in (X, Y, Z)]
    checks.append((f"pose file: right-handed rotation (det {det:.6f}), lever arm = face centre - chip, and the shaft, face, "
                   f"loft and lie of {len(frames)} frame files",
                   abs(det - 1) < 1e-5 and all(abs(a - b) < 2e-5 for a, b in zip(lever, ax["sensor_to_face_m"]))
                   and all(f[k] == pose[k] for f in frames for k in ("face_centre", "shaft_axis_dir", "shaft_axis_point", "loft_deg", "lie_deg"))
                   and all(abs(dot3(f["face_normal"], e) - a) < 1e-5 for f in frames for e, a in zip((X, Y, Z), ax["face"]))))
    # the firmware's copy
    import re
    src = (HERE.parent / "src" / "swingcore" / "headpose.h").read_text()
    block = src[src.index('{"v2.2"'):src.index("};\nconst uint8_t HEAD_COUNT")]
    nums = [float(x) for x in re.findall(r"\(real\)(-?[\d.]+)", block)]
    want = ax["shaft"] + ax["face"] + ax["sensor_to_face_m"]
    checks.append((f"headpose.h has the pose file's numbers ({len(nums)} values)",
                   len(nums) == 9 and all(abs(a - b) < 2e-6 for a, b in zip(nums, want))))

    H = ["--head", "v2.2"]
    runs = {   # name: sim args (the calibration recording gets the same mount)
        "head_ideal": ["--ideal", "--face-impact", "3", "--seed", "41"],
        "head_ball": ["--ball", "--face-impact", "-3", "--mount-tilt-x", "1.5", "--mount-tilt-y", "-1", "--seed", "42"],
        "head_far": ["--mount-tilt-x", "8", "--seed", "43"],
        "head_tilt": ["--ideal", "--mount-tilt-x", "2", "--mount-tilt-y", "2", "--seed", "45"],
        "head_flip180": ["--mount-tilt-y", "180", "--seed", "46"],   # chip toward the face
        "head_flip178": ["--mount-tilt-y", "178", "--seed", "46"],
        "head_turned": ["--mount-tilt-z", "180", "--seed", "44"],     # the card in its recess the wrong way round
    }
    jobs = [(n, H + a, "v2") for n, a in runs.items()] + [(n + "_cal", H + [x for x in a if x != "--ball"], "v2cal") for n, a in runs.items()]
    with ThreadPoolExecutor(4) as ex:
        truth = dict(zip((j[0] for j in jobs), ex.map(lambda j: run_sim(*j, out), jobs)))
    r = ",".join(str(x) for x in ax["sensor_to_face_m"])

    def cli(name, *extra, report=False):
        cmd = [str(BUILD / "v2_cli"), "--xl-offset", ",".join(str(x) for x in truth[name]["sensor_bias"]["a"]), *extra,
               *(["--report"] if report else []), str(out / f"{name}.csv")]
        t = subprocess.run(cmd, check=True, capture_output=True, text=True).stdout
        return t[:t.index("SWING_END")] if report else json.loads(t)

    def errs(d, tr):
        im, ad = tr["impact"], tr["address"]
        return {"loft": d["address_loft_deg"] - ad["loft_deg"], "lie": d["address_lie_deg"] - ad["lie_deg"],
                "face": d["face_deg"] - im["face_angle_deg"], "dloft": d["dyn_loft_deg"] - im["dynamic_loft_deg"],
                "path": d["path_deg"] - im["path_deg"], "attack": d["attack_deg"] - im["attack_deg"],
                "speed_pct": 100 * (d["speed_c_impact"] / tr["speed"]["at_impact_mps"] - 1)}

    def fits(e, addr, imp, pct):
        return (max(abs(e["loft"]), abs(e["lie"])) <= addr and max(abs(e["face"]), abs(e["dloft"])) <= imp
                and max(abs(e["path"]), abs(e["attack"])) <= 2 * imp and abs(e["speed_pct"]) <= pct)
    show = lambda e: ", ".join(f"{k} {v:+.2f}" for k, v in e.items())
    cal = lambda n: ("--cal", str(out / f"{n}_cal.csv"), "--head", "v2.2", "--sensor-to-face", r)

    for name, tol, far in (("head_ideal", (0.1, 0.5, 1.0), 0.2), ("head_ball", (0.5, 1.0, 2.0), 2.5)):
        d = cli(name, *cal(name))
        e = errs(d, truth[name])
        checks.append((f"{name}: aligned by its calibration with +Z into the head, {d['align_cad_deg']:.1f} deg from the CAD "
                       f"(<= {far}); errors {show(e)}",
                       d["ok"] and d["align_source"] == "cal" and d["align_head"] == "v2.2" and d["align_cad_deg"] <= far
                       and not d["align_cad_far"] and d["ball"] == truth[name]["impact"]["ball"] and fits(e, *tol)))
    t = cli("head_ball", *cal("head_ball"), report=True)
    checks.append(("report: v2_aligned cal, the head and the angle to the CAD, no warning",
                   "# v2_aligned: cal\n" in t and "# v2_head: v2.2\n" in t and "# v2_align_cad_deg: " in t and "v2_align_warning" not in t))
    for name, lo, hi in (("head_far", 7, 9), ("head_turned", 90, 180)):
        d = cli(name, *cal(name))
        t = cli(name, *cal(name), report=True)
        checks.append((f"{name}: {d['align_cad_deg']:.1f} deg from the CAD is flagged (> 5), warning in the report",
                       lo <= d["align_cad_deg"] <= hi and d["align_cad_far"] and "# v2_align_warning: " in t))
    for name in ("head_flip180", "head_flip178"):        # chip toward the face: no silent failure
        d = cli(name, *cal(name))
        t = cli(name, *cal(name), report=True)
        checks.append((f"{name}: the calibration fails with a warning and the head's name, no club angles",
                       not d["aligned"] and "# v2_align_warning: calibration failed" in t and "# v2_head: v2.2\n" in t
                       and "v2_address_loft_deg" not in t))
    # no calibration: the CAD stands in, found from sensor_to_face_m as on the board
    d = cli("head_ideal", "--cad", "--sensor-to-face", r)
    e = errs(d, truth["head_ideal"])
    t = cli("head_ideal", "--cad", "--sensor-to-face", r, report=True)
    checks.append((f"no calibration: the CAD stands in (v2_aligned cad); errors {show(e)}",
                   d["align_source"] == "cad" and d["aligned"] and fits(e, 0.1, 0.5, 1.0)
                   and "# v2_aligned: cad\n" in t and "# v2_head: v2.2\n" in t and "v2_align_cad_deg" not in t))
    # ... and what a card 2 deg off the CAD about both level axes costs: address errors up to the tilt, the
    # face up to ~2.5 x it (so cad angles are coarse); the calibration takes it out
    d, c = cli("head_tilt", "--cad", "--sensor-to-face", r), cli("head_tilt", *cal("head_tilt"))
    e, ec = errs(d, truth["head_tilt"]), errs(c, truth["head_tilt"])
    checks.append((f"card 2 deg off about X and Y: CAD stand-in errors {show(e)}; calibrated {show(ec)}",
                   d["align_source"] == "cad" and 1 < abs(e["face"]) <= 6 and abs(e["loft"]) <= 2.5 and abs(e["lie"]) <= 2.5
                   and abs(e["speed_pct"]) <= 1 and fits(ec, 0.1, 0.7, 1.0)))
    # the board's own calibration (D): its steps, the stored bytes, then the swing
    t = subprocess.run([str(BUILD / "aligncal_test")], capture_output=True, text=True).stdout
    rows = [ln.split(" ", 1) for ln in t.splitlines()]
    checks += [("board alignment: " + what, res == "PASS") for res, what in rows]
    checks.append((f"board alignment: all {len(rows)} checks ran", len(rows) == 18))
    for name, tol in (("head_ideal", (0.1, 0.5, 1.0)), ("head_tilt", (0.1, 0.7, 1.0)), ("head_ball", (0.5, 1.0, 2.0))):
        d = cli(name, *cal(name), "--board-align")
        e = errs(d, truth[name])
        checks.append((f"{name}: aligned by the board's steps and the stored bytes; errors {show(e)}",
                       d["align_source"] == "cal" and d["align_head"] == "v2.2" and fits(e, *tol)))
    t = cli("head_tilt", *cal("head_tilt"), "--board-align", report=True)
    sys.path.insert(0, str(HERE.parents[2] / "logger"))
    import session_logger
    keys = {}
    for ln in t.splitlines():
        if ln.startswith("# v2_align"):
            session_logger.parse_summary_line(ln, keys)
    got = [[float(keys.get(f"v2_align_{w}_{a}", "nan")) for a in "xyz"] for w in ("shaft", "face")]
    d = cli("head_tilt", *cal("head_tilt"), "--board-align")
    checks.append(("report: the calibrated shaft and face directions, read back by the Mac logger's parser",
                   all(abs(a - b) < 2e-5 for g, w in zip(got, (d["shaft"], d["face"])) for a, b in zip(g, w))))
    # realistic swings (shaft bend, changing plane, unsteady hands, a head that rings after the strike): the board's
    # numbers against the simulator's truth. The downswing ends at the contact, not at the ringing's fastest rotation.
    real = ["--head", "v2.2", "--ball", "--down-ms=420", "--ratio=2.75", "--arm-top=102", "--hinge-top=92", "--roll-top=-90", "--arm-power=2",
            "--release-power=4", "--roll-release=3.5", "--plane-top-deg=5", "--plane-impact-deg=1", "--sway-mm=20", "--lift-mm=20", "--lag-deg=1.5",
            "--lead-deg=2", "--droop-deg=1", "--tremor-deg=0.05", "--ring-g=40", "--twist-dps=400"]
    worst = {"down": 0.0, "ratio_pct": 0.0, "face": 0.0, "path": 0.0, "speed_pct": 0.0}
    for seed in range(1, 9):
        tr = truth["real"] = run_sim("real", [*real, f"--seed={seed}", "--ring-dps=500"], "v2", out)
        d = cli("real", "--cad", "--sensor-to-face", r)
        for k, v in (("down", d["down_rev_ms"] - tr["downswing_ms"]), ("ratio_pct", 100 * (d["ratio_rev"] / tr["tempo_ratio"] - 1)),
                     ("face", d["face_deg"] - tr["impact"]["face_angle_deg"]), ("path", d["path_deg"] - tr["impact"]["path_deg"]),
                     ("speed_pct", 100 * (d["speed_c_impact"] / tr["speed"]["at_impact_mps"] - 1))):
            worst[k] = max(worst[k], abs(v))
    checks.append(("8 realistic struck swings, largest errors: " + ", ".join(f"{k} {v:.2f}" for k, v in worst.items()),
                   worst["down"] < 5 and worst["ratio_pct"] < 2 and worst["face"] < 2 and worst["path"] < 2 and worst["speed_pct"] < 3))
    # soft hits on the light head: a rubber tee is a strike too, down to the weakest one simulated; an air swing isn't
    soft = [x for x in real if x != "--ball" and not x.startswith(("--ring", "--twist"))]
    got = []
    for seed, strike in enumerate(("0,0,0.4,1.2", "12,5,0.35,1", "-6,-10,0.12,1.5", "5,-14,0.07,2.2", "0,-10,0.06,2", None), 1):
        tr = truth["real"] = run_sim("real", [*soft, f"--seed={seed}", *([f"--strike={strike}"] if strike else [])], "v2", out)
        d = cli("real", "--cad", "--sensor-to-face", r)
        got.append((strike, d["ball"], d["impact_shock_g"], abs(d["t"]["impact"] - tr["events_ms"]["impact"]), abs(d["face_deg"] - tr["impact"]["face_angle_deg"])))
    checks.append(("soft hits (foam ball, rubber tee, air): noticed at " + ", ".join(f"{g[2]:.0f}" for g in got) + f" g, impact within "
                   f"{max(g[3] for g in got[:-1]):.2f} ms, face within {max(g[4] for g in got[:-1]):.2f} deg; the air swing is no hit",
                   all(g[1] == bool(g[0]) for g in got) and all(g[3] < 1.1 and g[4] < 2 for g in got[:-1])))
    # the swing's own peak rate: a hit that builds up over 4 ms and spikes the gyro (a tap on the palm, bench 2026-12-25)
    # lifts peak_rate_dps, not v2_peak_dps
    tr = truth["real"] = run_sim("real", [*soft, "--seed=2"], "v2", out)
    f_real, keep = out / "real.csv", (out / "real.csv").read_text()
    def peaks():
        k = {}
        for ln in cli("real", "--cad", "--sensor-to-face", r, report=True).splitlines():
            if ln.startswith(("# v2_peak", "# peak_rate", "# v2_ball")):
                session_logger.parse_summary_line(ln, k)
        return float(k["v2_peak_dps"]), float(k["peak_rate_dps"]), k["v2_ball"]
    air = peaks()
    t_hit, head, hit = (tr["events_ms"]["impact"] - 4) * 1000, [], []
    for ln in keep.splitlines():
        v = ln.split(",")
        if ln[:1].isdigit() and t_hit <= float(v[0]) < t_hit + 10000:
            u = min(1.0, (float(v[0]) - t_hit) / 4000) if float(v[0]) < t_hit + 5000 else 0.4
            v[2] = str(int(v[2]) + int(15000 * u))                          # gyro y: up to 2100 dps
            v[9] = str(max(-32000, int(v[9]) - int(60 / 0.010417 * u)))       # high-g z: up to 60 g
            ln = ",".join(v)
        hit.append(ln)
    try:
        f_real.write_text("\n".join(hit) + "\n")
        soft_hit = peaks()
    finally:
        f_real.write_text(keep)
    checks.append((f"peak before the hit: air swing {air[0]:.0f} dps (filtered {air[1]:.0f}); with a soft hit's gyro spike {soft_hit[0]:.0f} "
                   f"(filtered {soft_hit[1]:.0f}, ball {soft_hit[2]})",
                   abs(air[0] / air[1] - 1) < 0.02 and air[2] == "no" and soft_hit[2] == "yes" and soft_hit[1] > 1.3 * air[1]
                   and 0.9 * air[0] < soft_hit[0] < 1.05 * air[0]))
    # a fast swing with a sharp release: its own load changes by more than 1.5 g per sample near the ball, which isn't a hit
    fast = ["--head", "v2.2", "--down-ms=325", "--release-power=7", "--roll-release=7", "--seed=3"]
    truth["real"] = run_sim("real", fast, "v2", out)
    free = peaks()
    truth["real"] = run_sim("real", [*fast, "--ball"], "v2", out)
    struck = peaks()
    checks.append((f"peak before a hard strike on a fast swing: {struck[0]:.0f} dps, the same swing without a ball {free[0]:.0f}",
                   free[0] > 2400 and struck[2] == "yes" and abs(struck[0] / free[0] - 1) < 0.05))
    # the high-g sensor's scale, corrected in every swing from the samples low-g can measure too
    err, used, off = [], 0, 0.0
    for seed in range(1, 9):
        tr = truth["real"] = run_sim("real", [*real, f"--seed={seed}", "--ring-dps=500", "--sensor-errors=1", "--hg-lag-ms=0.26"], "v2", out)
        d = cli("real", "--cad", "--sensor-to-face", r)
        err.append(abs(100 * (d["speed_c_impact"] / tr["speed"]["at_impact_mps"] - 1)))
        used += any(d[f"hg_scale_{a}"] != 1 for a in "xyz") and d["hg_scale_rows"] > 100
        off = max(off, d["hg_scale_off_g"])
    checks.append((f"8 swings with a high-g scale 2 % off: corrected in {used}, left over {off:.2f} g, speed within {max(err):.2f} %",
                   used == 8 and off < 0.2 and max(err) < 2.0))
    t, d, keys = cli("real", "--cad", "--sensor-to-face", r, report=True), cli("real", "--cad", "--sensor-to-face", r), {}
    for ln in t.splitlines():
        if ln.startswith("# v2_hg_scale"):
            session_logger.parse_summary_line(ln, keys)
    checks.append(("report: the high-g factors, read back by the Mac logger's parser",
                   all(abs(float(keys.get(f"v2_hg_scale_{a}", "nan")) - d[f"hg_scale_{a}"]) < 1e-4 for a in "xyz") and "v2_hg_scale_off_g" in keys))
    tr = truth["real"] = run_sim("real", [*[x for x in real if x != "--ball" and not x.startswith("--ring")], "--sensor-errors=1", "--seed=4"], "v2", out)
    d = cli("real", "--cad", "--sensor-to-face", r)
    e = 100 * (d["speed_c_impact"] / tr["speed"]["at_impact_mps"] - 1)
    checks.append((f"an air swing gets the same correction ({d['hg_scale_rows']:.0f} samples, speed {e:+.2f} %)", d["hg_scale_rows"] > 100 and abs(e) < 2))
    real6 = [run_sim("real", [*real, f"--seed={s}", "--sensor-errors=8"], "v2", out) for s in (3,)]
    truth["real"] = real6[0]
    d = cli("real", "--cad", "--sensor-to-face", r)
    checks.append((f"a difference too big to be a scale error is left alone (factors {d['hg_scale_x']:.3f} {d['hg_scale_y']:.3f} {d['hg_scale_z']:.3f}, {d['hg_scale_off_g']:.2f} g)",
                   all(d[f"hg_scale_{a}"] == 1 for a in "xyz")))
    plain = cli("head_ideal", report=True)                              # no head flags at all
    near = ",".join(f"{x:.4f}" for x in ax["sensor_to_face_m"])          # as the settings round it
    for what, v, want_src in (("rounded to 0.1 mm as the settings store it", near, "cad"), ("0,0,0 (the bench)", "0,0,0", "none"),
                              ("another lever arm (31, 0, -12 mm)", "0.031,0,-0.012", "none")):
        d = cli("head_ideal", "--cad", "--sensor-to-face", v)
        t = cli("head_ideal", "--cad", "--sensor-to-face", v, report=True)
        checks.append((f"sensor_to_face_m {what}: {'the v2.2 head' if want_src == 'cad' else 'no head, no club angles, report as before'}",
                       d["align_source"] == want_src and d["aligned"] == (want_src == "cad")
                       and (t == plain if v == "0,0,0" else True)
                       and ("v2_aligned" in t) == (want_src == "cad") and ("v2_head" in t) == (want_src == "cad") and ("v2_address_loft_deg" in t) == (want_src == "cad")))
    fails = 0
    for what, ok in checks:
        fails += not ok
        lines.append(f"- {'PASS' if ok else 'FAIL'} {what}")
    lines.append(f"Sensor in the head: {'PASS' if not fails else f'FAIL ({fails})'}\n")
    return fails


def gap_tests(lines):
    """Rows missing from the swing (a sensor restart, a FIFO overrun): the impact angles, path and speed must
    either stay close to the complete swing's or be withheld, never be quietly wrong."""
    from concurrent.futures import ThreadPoolExecutor
    out = BUILD / "sim"
    lines.append("## Missing rows before impact: bridged close to the complete swing, or withheld")
    ax = json.load(open(POSE))["in_sensor_axes"]
    swings = {"gap_normal": [], "gap_fast": ["--down-ms", "300"],
              "gap_sharp": ["--down-ms", "350", "--release-power", "7", "--roll-release", "7"]}
    H = ["--head", "v2.2", "--seed", "47"]
    jobs = [(n, H + ["--ball"] + a, "v2") for n, a in swings.items()] + [("gap_cal", H, "v2cal")]
    with ThreadPoolExecutor(4) as ex:
        truth = dict(zip((j[0] for j in jobs), ex.map(lambda j: run_sim(*j, out), jobs)))
    base = [str(BUILD / "v2_cli"), "--cal", str(out / "gap_cal_cal.csv"), "--head", "v2.2", "--sensor-to-face",
            ",".join(map(str, ax["sensor_to_face_m"]))]
    if not (out / "gap_cal_cal.csv").exists():
        base[2] = str(out / "gap_cal.csv")
    KEYS = ("face_deg", "dyn_loft_deg", "path_deg", "speed_c_impact")
    LIMIT = (0.5, 0.5, 1.0, 0.4)                     # deg, deg, deg, m/s: small beside the +/-2 deg and 2 % goals

    def run(path, *extra):
        t = subprocess.run([*base, *extra, str(path)], check=True, capture_output=True, text=True).stdout
        return t[:t.index("SWING_END")] if extra else json.loads(t)

    def cut(name, before, length):                   # drop the rows from `before` + length to `before` ms before impact
        ti = truth[name]["events_ms"]["impact"]
        keep = [ln for ln in (out / f"{name}.csv").read_text().splitlines()
                if not ln[0].isdigit() or not ti - before - length <= int(ln.split(",", 1)[0]) / 1000 < ti - before]
        p = out / f"{name}_{before}_{length}.csv"
        p.write_text("\n".join(keep) + "\n")
        return p
    clean = {n: run(out / f"{n}.csv") for n in swings}
    cases = [(n, b, g) for n in swings for b in (20, 40, 80, 150, 300, 700) for g in (10, 20, 30, 45, 60, 80, 120)]
    with ThreadPoolExecutor(8) as ex:
        res = list(ex.map(lambda c: run(cut(*c)), cases))
    worst, bad, held = [0.0] * 4, [], 0
    for c, d in zip(cases, res):
        if not d["ok"]:
            continue                                 # no swing found: nothing is reported
        if d["motion_withheld"]:
            held += 1
            continue
        e = [abs(d[k] - clean[c[0]][k]) for k in KEYS]
        worst = [max(a, b) for a, b in zip(worst, e)]
        if any(a > b for a, b in zip(e, LIMIT)):
            bad.append((c, [round(x, 2) for x in e]))
    checks = [(f"{len(cases)} gaps of 10-120 ms, 20-700 ms before impact: {held} withheld, the rest within "
               f"{worst[0]:.2f} deg face, {worst[1]:.2f} deg loft, {worst[2]:.2f} deg path, {worst[3]:.2f} m/s {bad or ''}", not bad)]
    short = [d["motion_withheld"] for c, d in zip(cases, res) if c[2] <= 20]
    checks.append((f"gaps up to 20 ms are all bridged, not withheld ({len(short)} cases)", not any(short)))
    checks.append(("complete swings: nothing bridged or withheld", all(not d["motion_withheld"] and d["gap_bridged_ms"] == 0 for d in clean.values())))
    # an air swing with rows missing near its fastest moment: the swing's own rise across the gap is no strike, and no
    # wrong angle gets out
    run_sim("gap_air", H, "v2", out)
    air, truth["gap_air"] = run(out / "gap_air.csv"), json.load(open(out / "gap_air_truth.json"))
    acases = [("gap_air", b, g) for b in (3, 6, 10, 16, 24, 34) for g in (1.2, 2.2, 3, 4, 4.8, 8)]
    ares = [run(cut(*c)) for c in acases]
    off = [max(abs(d[k] - air[k]) / m for k, m in zip(KEYS, LIMIT)) for d in ares if not d["motion_withheld"]]
    checks.append((f"an air swing with {len(acases)} gaps of 1-8 ms near impact: {sum(d['ball'] for d in ares)} called a strike, "
                   f"the {len(off)} not withheld within {max(off):.2f} of the limits above", not any(d["ball"] for d in ares) and max(off) <= 1))
    t = run(cut("gap_normal", 80, 30), "--report")
    checks.append(("report of a bridged swing: the time filled in, and the angles", "# v2_gap_bridged_ms: 3" in t and "# v2_face_deg: " in t and "v2_motion" not in t))
    for what, p in (("120 ms missing", cut("gap_normal", 40, 120)), ("impact itself missing", cut("gap_normal", -15, 45))):
        t = run(p, "--report")
        checks.append((f"report with {what}: v2_motion withheld, no impact angles, path or speeds; tempo and address stay",
                       "# v2_motion: withheld" in t and not any(f"# {k}" in t for k in ("v2_face_deg", "v2_dyn_loft", "v2_path", "v2_speed"))
                       and "# v2_address_loft_deg: " in t and "# v2_status: ok" in t and "# v2_ratio_1ms: " in t))
    def cuts(name, tag, spans):                      # several gaps: (start, length) in ms after the first row
        keep, t0 = [], None
        for ln in (out / f"{name}.csv").read_text().splitlines():
            if ln[0].isdigit():
                t = int(ln.split(",", 1)[0]) / 1000
                t0 = t if t0 is None else t0
                if any(a <= t - t0 < a + g for a, g in spans):
                    continue
            keep.append(ln)
        p = out / f"{name}_{tag}.csv"
        p.write_text("\n".join(keep) + "\n")
        return p
    first = next(int(ln.split(",", 1)[0]) / 1000 for ln in (out / "gap_normal.csv").read_text().splitlines() if ln[0].isdigit())
    ev = {k: v - first for k, v in truth["gap_normal"]["events_ms"].items() if isinstance(v, (int, float))}
    d = run(cuts("gap_normal", "many", [(20 + 30 * i, 7) for i in range(9)] + [(ev["impact"] - 15, 45)]))
    checks.append(("impact missing after nine earlier gaps (the list keeps eight): withheld", d["motion_withheld"]))
    i = ev["impact"]
    d = run(cuts("gap_normal", "noslope", [(i - 110, 50), (i - 123, 11), (i - 58, 11)]))
    checks.append(("a gap with another close on each side (no slope to follow): withheld", d["motion_withheld"]))
    t = run(cuts("gap_normal", "back", [(ev["impact"] - 700, 150)]), "--report")
    checks.append(("150 ms missing in the backswing: no backswing turn", "# v2_motion: withheld" in t and "v2_backswing_turn_deg" not in t))
    fails = 0
    for what, ok in checks:
        fails += not ok
        lines.append(f"- {'PASS' if ok else 'FAIL'} {what}")
    lines.append(f"Missing rows: {'PASS' if not fails else f'FAIL ({fails})'}\n")
    return fails


REAL_DAY = "2026-12-30_7Iron_"
REAL_HITS = {"07": 2, "08": 8, "09": 20}             # ball and tee hits in each session; 08's swing 5 missed the tee


def real_hit_tests(lines):
    """What a real strike does to the sensors (2026-12-30), and what must not count as one."""
    from concurrent.futures import ThreadPoolExecutor
    out = BUILD / "sim"
    lines.append("## Real hits: found by the first jolt, the false gyro readings after them left out")
    r = ",".join(map(str, json.load(open(POSE))["in_sensor_axes"]["sensor_to_face_m"]))
    base = ["--head", "v2.2", "--down-ms=400", "--ratio=2.9", "--arm-top=102", "--hinge-top=92", "--roll-top=-90", "--arm-power=2",
            "--release-power=4", "--roll-release=3.5", "--plane-top-deg=5", "--plane-impact-deg=1", "--sway-mm=20", "--lift-mm=20", "--lag-deg=1.5",
            "--lead-deg=2", "--droop-deg=1", "--tremor-deg=0.05"]

    def run(p, *extra):
        return json.loads(subprocess.run([str(BUILD / "v2_cli"), "--cad", "--sensor-to-face", r, *extra, str(p)], check=True, capture_output=True, text=True).stdout)

    def edit(name, tag, change):                     # change(ms, row) on every row
        p = out / f"{name}_{tag}.csv"
        with open(p, "w") as f:
            for ln in (out / f"{name}.csv").read_text().splitlines():
                if ln[:1].isdigit():
                    v = [int(x) for x in ln.split(",")]
                    change(v[0] / 1000, v)
                    ln = ",".join(map(str, v))
                f.write(ln + "\n")
        return p

    def shake(at, length, dps):                      # the gyro back and forth from `at` ms on, a few samples each way
        def f(ms, v):
            if at <= ms < at + length:
                left = 1 - (ms - at) / length
                for i, k in ((1, 1), (2, -0.8), (3, 0.2)):
                    v[i] = max(-32767, min(32767, v[i] + int(k * left * dps / 0.14 * math.sin((ms - at) * 1.1))))
        return f

    def knock(at, g):                                # one short jolt on the high-g sensor
        def f(ms, v):
            if at <= ms < at + 1.2:
                v[9] += int(g / 0.010417)
        return f
    seeds = range(1, 5)
    with ThreadPoolExecutor(4) as ex:
        hits = list(ex.map(lambda s: run_sim(f"hit{s}", [*base, "--ball", f"--seed={s}"], "v2", out), seeds))
        airs = list(ex.map(lambda s: run_sim(f"air{s}", [*base, f"--seed={s}"], "v2", out), seeds))
    same = ("back_rev_ms", "down_rev_ms", "speed_c_impact", "face_deg", "dyn_loft_deg")
    checks, bad = [], []
    for s, tr in zip(seeds, hits):
        t = tr["events_ms"]["impact"]
        cleans = {x: run(out / f"hit{s}.csv", *x) for x in ((), ("--capture",))}
        for length, dps in ((60, 3000), (120, 4500), (190, 6000)):
            p = edit(f"hit{s}", "shake", shake(t + 0.6, length, dps))
            for extra, clean in cleans.items():
                d = run(p, *extra)
                if not (d["ok"] and d["ball"] and d.get("capture_rows", 0) >= clean.get("capture_rows", 0) and all(abs(d[k] - clean[k]) < 0.1 for k in same)):
                    bad.append((s, length, dps, extra, d.get("why"), d.get("ball")))
    checks.append((f"24 strikes that shake the gyro for 60-190 ms: felt, and tempo, speed and angles as without the shaking {bad or ''}", not bad))
    bad = []
    for s, tr in zip(seeds, airs):
        e, clean = tr["events_ms"], run(out / f"air{s}.csv")
        for what, at in (("on the way back", (e["takeaway"] + e["top"]) / 2), ("at the top", e["top"]), ("100 ms before", e["impact"] - 100),
                         ("50 ms before", e["impact"] - 50), ("50 ms after", e["impact"] + 50), ("0.15 s after", e["impact"] + 150)):
            d = run(edit(f"air{s}", "knock", knock(at, 60)))
            if not d["ok"] or d["ball"] or any(abs(d[k] - clean[k]) > 3 for k in same[:2]):
                bad.append((s, what))
    checks.append((f"24 swings with a 60 g knock, from the way back to 0.15 s after the swing: no strike, same tempo {bad or ''}", not bad))
    bad = []
    for s, tr in zip(seeds, hits):
        t, clean = tr["events_ms"]["impact"], run(out / f"hit{s}.csv")
        for before in (100, 45, 20, 10):
            for g in (12, 60):
                def both(ms, v, a=shake(t + 0.6, 190, 6000), b=knock(t - before, g)):
                    a(ms, v)
                    b(ms, v)
                d = run(edit(f"hit{s}", "both", both))
                if not d["ok"] or not d["ball"] or any(abs(d[k] - clean[k]) > (1 if k == "speed_c_impact" else 3 if k.endswith("_ms") else 0.3) for k in same):
                    bad.append((s, before, g, {k: (d.get(k), clean[k]) for k in same}))   # 60 g for 1.2 ms is itself 0.7 m/s
    checks.append((f"32 strikes with a smaller knock 10-100 ms before: the strike is the hit, same numbers {bad or ''}", not bad))
    t = subprocess.run([str(BUILD / "v2_cli"), "--cad", "--sensor-to-face", r, "--report", str(out / "hit1_shake.csv")], check=True, capture_output=True, text=True).stdout
    a = subprocess.run([str(BUILD / "v2_cli"), "--cad", "--sensor-to-face", r, "--report", str(out / "air1.csv")], check=True, capture_output=True, text=True).stdout
    prof = [ln for ln in t[:t.index("SWING_END")].splitlines() if ln[:1].isdigit()]
    peak = float(re.search(r"tempo_peak_ms\S* ?\S*: (\d+)", t).group(1))
    after = float(prof[-1].split(",")[0]) - peak
    checks.append((f"the report's profile runs on {after:.0f} ms after the strike (as after any swing: Swing Lab places live video by it)", 280 <= after <= 320))
    checks.append(("shaft lean is reported with a strike, and left out where impact is the address direction itself",
                   "# v2_shaft_lean_deg" in t and "# v2_shaft_lean_deg" not in a and "# v2_dyn_loft_deg" in a))
    off, late = [], []
    for s, tr in zip(seeds, airs):
        # a wrist release that peaks late: the club gets faster still past the bottom
        t = tr["events_ms"]["impact"]

        def faster(ms, v):
            if t - 5 <= ms < t + 25:
                for i in (1, 2, 3):
                    v[i] = int(v[i] * (1 + 0.02 * (ms - t + 5)))
        d = run(edit(f"air{s}", "late", faster))
        off.append(d["t"]["impact"] - t)
        late.append(d["t"]["rate_peak"] - t)
    checks.append((f"no strike, fastest {min(late):.0f} to {max(late):.0f} ms past the bottom: impact within {max(map(abs, off)):.1f} ms of it",
                   min(late) > 5 and max(map(abs, off)) < 2))
    early = []
    for s in seeds:
        a, b = (run(out / f"air{s}.csv", "--contact-lean", x)["t"]["impact"] for x in ("0", "4.4"))
        early.append(a - b)
    checks.append((f"no strike, the shaft 4.4 deg ahead of its address direction as at real hits: impact {min(early):.1f} to {max(early):.1f} ms sooner",
                   1.5 < min(early) and max(early) < 5))
    far = []
    for s in seeds:                                  # without the club's directions impact is the fastest moment
        plain = json.loads(subprocess.run([str(BUILD / "v2_cli"), str(out / f"air{s}.csv")], check=True, capture_output=True, text=True).stdout)
        far.append(abs(run(out / f"air{s}.csv", "--contact-lean", "60")["t"]["impact"] - plain["t"]["impact"]))
    checks.append((f"a lean the shaft never has there: impact falls back to the fastest moment (within {max(far):.2f} ms)", max(far) < 0.01))
    felt, missed, false, n = 0, [], [], 0
    for d in sorted(RAW.glob(REAL_DAY + "*")):
        for row in csv.DictReader(open(d / "swings.csv", newline="")):
            p = d / (row.get("raw_file") or "-")
            if not p.exists() or not row.get("v2_align_shaft_x"):
                continue
            n += 1
            x = run(p, "--axes", ",".join(row[f"v2_align_{w}_{a}"] for w in ("shaft", "face") for a in "xyz"))
            hit = d.name[-2:] in REAL_HITS and (d.name[-2:], row["swing"]) != ("08", "5")
            felt += hit and bool(x.get("ball"))
            if hit and not x.get("ball"):
                missed.append((d.name, row["swing"]))
            if not hit and x.get("ball"):
                false.append((d.name, row["swing"]))
    if n:
        checks.append((f"{n} real swings of 2026-12-30: {felt} hits felt, missed {missed or 'none'}, false {false or 'none'}",
                       not missed and not false))
    else:
        lines.append("- (the recordings of 2026-12-30 aren't in this project: not replayed)")
    fails = 0
    for what, ok in checks:
        fails += not ok
        lines.append(f"- {'PASS' if ok else 'FAIL'} {what}")
    lines.append(f"Real hits: {'PASS' if not fails else f'FAIL ({fails})'}\n")
    return fails


def head_top_tests(lines):
    """20. Takeaway and top are the head's own (2026-12-31): hands that pull away around the top turn the head round 19 to 45 ms
    before the club stops turning; a short swing whose head never comes over the player and a missing alignment keep the turning's."""
    from concurrent.futures import ThreadPoolExecutor
    ax = json.load(open(POSE))["in_sensor_axes"]
    out, lens = BUILD / "head_top", ",".join(map(str, ax["sensor_to_face_m"]))
    out.mkdir(parents=True, exist_ok=True)
    lines.append("## Takeaway and top from the head's movement")
    base = ["--head", "v2.2", "--down-ms=400", "--ratio=2.9", "--arm-top=102", "--hinge-top=92", "--roll-top=-90", "--arm-power=2",
            "--release-power=4", "--roll-release=3.5", "--plane-top-deg=5", "--plane-impact-deg=1", "--sway-mm=20", "--lift-mm=20",
            "--lag-deg=1.5", "--lead-deg=2", "--droop-deg=1", "--tremor-deg=0.05"]

    def run(name, *extra):
        r = subprocess.run([str(BUILD / "v2_cli"), *extra, "--sensor-to-face", lens, str(out / f"{name}.csv")], check=True, capture_output=True, text=True)
        return json.loads(r.stdout)
    cases = [(f"p{pull}{ball}{seed}", [f"--pull-mm={pull}", f"--seed={seed}", *(["--ball"] if ball else [])])
             for pull in (0, 30, 60, 100) for ball in ("", "b") for seed in (1, 2)]
    with ThreadPoolExecutor(4) as ex:
        truths = list(ex.map(lambda c: run_sim(c[0], [*base, *c[1]], "v2", out)["events_ms"], cases))
    start, top, gap = [], [], []
    for (name, _), e in zip(cases, truths):
        d = run(name, "--cad")
        start.append(abs(d["t"]["takeaway"] - e["head_start"]))
        top.append(abs(d["t"]["top_reversal"] - e["head_top"]) if d.get("head_times") else 999)
        gap.append(e["top"] - e["head_top"])
    checks = [(f"{len(cases)} swings whose head turns round up to {max(gap):.0f} ms before the club does: top within {max(top):.1f} ms of the head's, "
               f"start within {max(start):.1f} ms", max(gap) > 40 and max(top) < 6 and max(start) < 4)]
    plain = run("p60" + "1")
    checks.append(("without the club's directions: the turning's times", plain["ok"] and not plain["head_times"]))

    # a short gap in the samples away from the events: bridged, so the head's times stay; a long one: the turning's, marked uncertain
    def cut(name, at, ms):
        rows = (out / f"{name}.csv").read_text().splitlines(True)
        t0 = next(int(ln.split(",")[0]) for ln in rows if ln[:1].isdigit())
        keep = [ln for ln in rows if not (ln[:1].isdigit() and at <= (int(ln.split(",")[0]) - t0) / 1000 < at + ms)]
        (out / "cut.csv").write_text("".join(keep))
        return run("cut", "--cad")
    worst, bad = 0, []
    for name in ("p01", "p601", "p60b2"):
        whole = run(name, "--cad")
        t = whole["t"]
        for ms in (6, 45):
            for at in (t["takeaway"] + 300, t["takeaway"] + 600, t["top_reversal"] - 150, t["top_reversal"] + 100, t["impact"] - 150):
                d = cut(name, at, ms)
                off = abs(d["ratio_rev"] / whole["ratio_rev"] - 1) * 100 if d["ok"] else 999
                worst = max(worst, off)
                if not d.get("head_times") or d["tempo_uncertain"] or off > 3:
                    bad.append((name, ms, round(at), d.get("head_times"), d.get("tempo_uncertain"), round(off, 1)))
    checks.append((f"30 gaps of 6 and 45 ms away from the events: still the head's times, tempo ratio within {worst:.1f} % {bad or ''}", not bad))
    d = cut("p601", run("p601", "--cad")["t"]["takeaway"] + 500, 90)
    checks.append(("a 90 ms gap: the turning's times, tempo marked uncertain", d["ok"] and not d["head_times"] and d["tempo_uncertain"]))

    # shorter swings: where the head hardly turns back, its top can't be told well from its speed
    off, by = [], []
    for arm, hinge in ((60, 30), (66, 42), (68, 45), (70, 42), (75, 45), (80, 50), (85, 60), (90, 70)):
        for seed in (1, 2):
            name = f"short{arm}_{seed}"
            e = run_sim(name, [*[a for a in base if not a.startswith(("--arm-top", "--hinge-top"))], f"--arm-top={arm}", f"--hinge-top={hinge}",
                               f"--seed={seed}"], "v2", out)["events_ms"]
            d = run(name, "--cad")
            by.append(d["head_times"])
            off.append(abs(d["t"]["top_reversal"] - e["head_top" if d["head_times"] else "top"]))
    checks.append((f"{len(off)} swings from a half swing up, {by.count(False)} by the turning: top within {max(off):.1f} ms",
                   max(off) < 5 and by[-1] and not by[0]))
    fails = 0
    for what, ok in checks:
        fails += not ok
        lines.append(f"- {'PASS' if ok else 'FAIL'} {what}")
    lines.append(f"Head's top: {'PASS' if not fails else f'FAIL ({fails})'}\n")
    return fails


def setup_angle_tests(lines):
    """19. The setup angle test (logger/setup_angles.py) against a pretend board: 10 positions; refused: one reading while
    moving, one leaning too far back, one where the club moved under the phone."""
    import pty
    import tempfile
    import threading
    lines.append("## Setup angles over USB against a phone's level")
    board, port = pty.openpty()
    asked = []

    def pretend():
        while True:
            try:
                if b"g" not in os.read(board, 64):
                    continue
            except OSError:
                return
            asked.append(1)
            n = len(asked)                           # 1, 2: position 1 before and after; 3 no reading; 4 too far; 5, 6 moved
            body = ("# it moved (gyro sd 2.00 dps, accel sd 30.0 mg) - steady it, hands off, and measure again" if n == 3
                    else f"# loft_deg: {51.8 if n == 4 else 31.5}\r\n# lie_deg: {61.0 if n == 6 else 62.2}\r\n# calibrated: yes")
            os.write(board, f"ANGLES_BEGIN\r\n{body}\r\nANGLES_END\r\n".encode())

    threading.Thread(target=pretend, daemon=True).start()
    # position 1: lie as the level's other side (27 = 63), a typing slip, a second lie that differs and a third.
    # Then three refused goes, 8 plain positions, and a last one with the loft 2 degrees out.
    typed = ["", "27", "x", "31", "60", "59", "63", "", "", "", *["63", "31"] * 2] + ["", *["63", "31"] * 2] * 8 + ["", *["63", "33.5"] * 2]
    with tempfile.TemporaryDirectory() as tmp:
        r = subprocess.run([sys.executable, str(REPO / "logger" / "setup_angles.py"), os.ttyname(port)], input="\n".join(typed) + "\n",
                           capture_output=True, text=True, timeout=60, env={**os.environ, "GPP_PROJECT": tmp})
        files = list(Path(tmp).glob("data/lab_tests/setup_angles_*.csv"))
        rows = list(csv.DictReader(open(files[0]))) if files else []
    os.close(port)
    out = r.stdout
    checks = [
        (f"10 positions saved ({len(rows)}), the unsteady, the far leaning and the moved one asked for again", len(rows) == 10
         and all(out.count(x) == 1 for x in ("it moved", "leans too far", "The club moved while"))),
        ("a second reading that differs asks for a third; the numbers are saved as typed", bool(rows) and rows[0]["typed_lie"] == "27 60 63"
         and rows[0]["typed_loft"] == "31 59" and float(rows[0]["phone_loft_deg"]) == 31),
        ("27 on the level is read as 63 (its other side)", bool(rows) and float(rows[0]["phone_lie_deg"]) == 63),
        ("lie: average 0.8, goal met", bool(re.search(r"lie +average 0\.8 .*: goal met", out))),
        ("loft: largest 2.0, goal not met", bool(re.search(r"loft +average 0\.\d .*largest 2\.0 .*: goal not met", out))),
    ]
    fails = 0
    for what, ok in checks:
        fails += not ok
        lines.append(f"- {'PASS' if ok else 'FAIL'} {what}")
    if fails:
        lines.append(out[-800:] + r.stderr[-800:])
    lines.append(f"Setup angles: {'PASS' if not fails else f'FAIL ({fails})'}\n")
    return fails


def main():
    subprocess.run(["make", "-s", "-C", str(HERE), "all"], check=True)
    lines = [f"# swingcore host tests ({datetime.now():%Y-%m-%d %H:%M})",
             "Reference: analysis/tempo_replay.py, analysis/raw_tempo.py and the logged swings.csv.\n"]
    f1, r1 = profile_tests(lines)
    f2, r2 = raw_tests(lines)
    f3, r3 = phase_tests(lines)
    f4 = sim_tests(lines, r3["phases"])
    f5 = driver_tests(lines)
    f6 = v2_tests(lines)
    f7 = capture_tests(lines)
    f8 = report_tests(lines)
    f9 = accelcal_tests(lines)
    f10 = record_tests(lines)
    f11 = store_tests(lines)
    f12 = ble_tests(lines)
    f13 = board_tests(lines)
    f14 = bench_tests(lines)
    f15 = fault_tests(lines)
    f16 = head_tests(lines)
    f17 = gap_tests(lines)
    f18 = real_hit_tests(lines)
    f19 = setup_angle_tests(lines)
    f20 = head_top_tests(lines)
    nf = f1 + f2 + f3 + f4 + f5 + f6 + f7 + f8 + f9 + f10 + f11 + f12 + f13 + f14 + f15 + f16 + f17 + f18 + f19 + f20
    lines.append(f"RESULT: {'PASS' if nf == 0 else f'FAIL ({nf})'}")
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "summary.txt").write_text("\n".join(lines) + "\n")
    (OUT / "results.json").write_text(json.dumps({"profiles": r1, "raw": r2, **r3}, indent=1))
    print("\n".join(lines))
    print(f"\nwritten: {OUT / 'summary.txt'}")
    sys.exit(1 if nf else 0)


if __name__ == "__main__":
    main()
