"""Where on the face a v2 swing met the ball or the tee, from what the hit did to the head.

A hit away from the balance point twists the head, and the light printed head twists a lot: a foam ball 5 mm further toward
the toe adds about 750 deg/s. So the readings from just before the hit are carried on for 4 ms, and what the sensor shows
beyond that is matched to what the head's model says a hit would give (strike_model.json, web/tools/strike_model.py):
how hard, how far toward the toe, how far up the face, and how long the contact took.

SIMULATED so far. In 419 foam ball and 240 rubber tee hits (web/tools/strike_check.py: heads up to 28 % lighter, shafts, balls
and contact times all varied) 95 of 100 came within 8 mm of the truth, half within 2.3; PM leaves a little room. Until real
hits are checked, the page says so. The same match gives how far the hit turned the face while the ball was on it: within
0.4 deg in 95 of 100 of them. The player can mark where a hit really was (save_mark), and once there are MARKS_MIN of
them their average miss is taken out.

REAL hits upset the gyro, so a club with an alignment calibration is read by shock.py instead: from the 320 g sensor alone, also
when the board missed the hit. How good those spots are stands there. New marks don't move them by themselves: tools/shock_marks.py does.
"""
import csv
import json
import math
import re
import threading
from datetime import datetime
from pathlib import Path

from .common import ROOT, num, read_csv
from .library import safe_session
from .v2swing import calibrated_mount, read_raw_v2

MODEL = Path(__file__).with_name("strike_model.json")
MARKS = ROOT / "data" / "strike_marks.csv"
MARK_COLS = ["session", "swing", "toe_mm", "high_mm", "felt_toe_mm", "felt_high_mm", "marked"]
MARKS_MIN = 3
MARK_MM = 3.0                          # a mark itself is no better than this
PM = {"toe": 9.0, "high": 9.0}         # mm: over 95 % of the simulated hits
FACE = {"toe": (-34, 38), "high": (-24, 26)}            # mm from the middle: beyond this it wasn't met on the face
FIT_MAX = 2.5                          # how unlike a hit on the face the readings may be: 99 of 100 simulated hits stay under it, heads that were only shaken start at 3
TEE_KG, FOAM_KG = 0.0075, 0.0105      # with less weight than this behind it, it was a tee; with more, a ball; between, either
BEFORE, AFTER = 20, 8                  # samples: the run-up that is carried on, and what is matched
GYRO_MAX, HIGH_MAX = 3990.0, 318.0     # deg/s, g: at its end the reading says nothing
# what the matching may be off by: deg/s and g, a share of the largest change, and how that grows per sample
NOISE, SHARE, GROWS = (10.0, 4.0), 0.04, 0.35
# the swing's own change after the hit that the carried-on curve can't know: deg/s per ms, g
SWING = (15.0, 20.0)

_MODEL = {}


def model():
    if not _MODEL:
        _MODEL.update(json.loads(MODEL.read_text(encoding="utf-8")))
    return _MODEL


def solve(A, y):
    """x of A x = y (small, symmetric), by elimination with pivots; None when it has no single answer."""
    n = len(y)
    M = [row[:] + [v] for row, v in zip(A, y)]
    for i in range(n):
        p = max(range(i, n), key=lambda r: abs(M[r][i]))
        if abs(M[p][i]) < 1e-12:
            return None
        M[i], M[p] = M[p], M[i]
        for r in range(i + 1, n):
            f = M[r][i] / M[i][i]
            if f:
                for c in range(i, n + 1):
                    M[r][c] -= f * M[i][c]
    x = [0.0] * n
    for i in reversed(range(n)):
        x[i] = (M[i][n] - sum(M[i][c] * x[c] for c in range(i + 1, n))) / M[i][i]
    return x


def carry_on(ts, ys, at):
    """The parabola through ys (least squares), read at the times `at`."""
    S = [sum(t ** k for t in ts) for k in range(5)]
    c = solve([[S[i + j] for j in range(3)] for i in range(3)], [sum(y * t ** i for t, y in zip(ts, ys)) for i in range(3)])
    return [c[0] + c[1] * t + c[2] * t * t for t in at]


def locate(rows, impact_ms):
    """rows: read_raw_v2's; impact_ms: the board's impact (the first sample of the contact).
    -> {toe, high (mm from the middle of the face, + toe and up), ns (N s), contact_ms, opened (deg the hit turned the face
    while the ball was on it, + = open), opened_middle (the same hit in the middle), fit}, or {why}."""
    first = next((i for i, r in enumerate(rows) if r[0] >= impact_ms - 0.05), None)
    if first is None or first <= BEFORE or first + AFTER > len(rows):
        return {"why": "the recording has no samples around the hit"}
    near = rows[first - 1 - BEFORE:first + AFTER]
    usual = (near[BEFORE][0] - near[0][0]) / BEFORE
    if any(b[0] - a[0] > 1.6 * max(usual, 0.4) for a, b in zip(near, near[1:])) or usual > 0.8:
        return {"why": "samples are missing around the hit"}
    m = model()
    R, t0 = m["axes_from_sensor"], near[BEFORE][0]
    turn = lambda v: [sum(a * b for a, b in zip(row, v)) for row in R]
    Y = [turn(r[1:4]) + turn(r[7:10]) for r in near]
    t = [r[0] - t0 for r in near]
    after = range(BEFORE + 1, len(near))
    base = [carry_on(t[:BEFORE + 1], [y[c] for y in Y[:BEFORE + 1]], [t[i] for i in after]) for c in range(6)]
    axis = [max(range(3), key=lambda a: abs(R[c][a])) for c in range(3)]        # the sensor's axis behind each of the head's
    seen, full = [], []                                 # (channel, sample, time, what the hit added); full: at the sensor's end
    for k, i in enumerate(after):
        for c in range(6):
            g = c // 3
            raw = near[i][(1, 7)[g] + axis[c % 3]]
            (full if abs(raw) > (GYRO_MAX, HIGH_MAX)[g] else seen).append((c, k, t[i], Y[i][c] - base[c][k]))
    if sum(c < 3 for c, *_ in seen) < 12:
        return {"why": "the hit turned the head faster than the sensor can read"}
    top = [max([abs(d) for c, _, _, d in seen + full if c // 3 == g] or [0]) for g in (0, 1)]
    off = lambda c, k: math.hypot(NOISE[c // 3], SHARE * top[c // 3]) * (1 + GROWS * k) * (1 + c // 3)     # the plastic rings: trust the push less
    rows_ = [(c, ti, d / off(c, k), 1 / off(c, k), (ti * SWING[0] if c < 3 else SWING[1]) / off(c, k)) for c, k, ti, d in seen]
    best = None
    for tc, load in zip(m["contact_ms"], m["loads"]):
        last = len(load[0]) - 1
        for step in range(11):
            start = -0.1 + 0.1 * step
            A, y = [[0.0] * 9 for _ in range(9)], [0.0] * 9
            for i in range(3, 9):
                A[i][i] = 1.0                           # the swing's own change stays near SWING
            yy = 0.0
            for c, ti, d, w, own in rows_:
                u = (ti - start) / m["step_ms"]
                j = int(u)
                f = u - j
                v = [(x[j][c] * (1 - f) + x[j + 1][c] * f) * w if 0 <= u < last else 0.0 for x in load]
                for a in range(3):
                    y[a] += v[a] * d
                    A[a][3 + c] += v[a] * own
                    for b in range(3):
                        A[a][b] += v[a] * v[b]
                A[3 + c][3 + c] += own * own
                y[3 + c] += own * d
                yy += d * d
            for a in range(3):
                for b in range(3, 9):
                    A[b][a] = A[a][b]
            x = solve(A, y)
            if x is None or x[0] <= 0:
                continue
            miss = yy - sum(p * q for p, q in zip(x, y))
            for c, k, ti, d in full:                    # it was at least this much
                u = (ti - start) / m["step_ms"]
                got = sum(p * load[a][min(last, max(0, round(u)))][c] for a, p in enumerate(x[:3])) if u >= 0 else 0.0
                miss += max(0.0, (abs(d) - (got if d > 0 else -got)) / off(c, k)) ** 2
            if best is None or miss < best[0]:
                best = (miss, x, tc)
    if best is None:
        return {"why": "the readings don't look like a hit on the face"}
    miss, x, tc = best
    if miss / max(1, len(rows_) - 5) > FIT_MAX:
        return {"why": "the readings don't look like a hit on the face", "fit": miss / max(1, len(rows_) - 5)}
    turn = [t[0] for t in m["turns"][m["contact_ms"].index(tc)]]
    return {"toe": x[1] / x[0], "high": x[2] / x[0], "ns": x[0], "contact_ms": tc, "opened": sum(a * b for a, b in zip(x, turn)), "opened_middle": x[0] * turn[0], "fit": miss / max(1, len(rows_) - 5)}


def on_face(p):
    return FACE["toe"][0] <= p["toe"] <= FACE["toe"][1] and FACE["high"][0] <= p["high"] <= FACE["high"][1]


def to_edge(r):
    """shock.py's answer; one just past the edge, by no more than it is usually off, was met at the edge."""
    if not r["sure"]:
        return r
    near = {k: min(max(r[k], FACE[k][0]), FACE[k][1]) for k in FACE}
    return dict(r, **near) if all(abs(near[k] - r[k]) <= r[k + "_pm"] for k in FACE) else r


def weight_behind(ns, speed, loft, attack):
    """kg: the weight that, simply pushed along, would take this hit. A tee gives 3 to 7 g, a foam ball 11 to 19."""
    into = speed * math.cos(math.radians(loft - attack))
    return ns / into if into > 1 else None


def marks():
    return [dict(r, **{k: num(r.get(k)) for k in MARK_COLS[2:6]}) for r in read_csv(MARKS) if num(r.get("toe_mm")) is not None]


def correction():
    """What the marked hits say: {n, toe, high (mm to add), left (mm: 95 % of what then remains, from 5 marks on), within (mm: the same as one distance)}."""
    # a spot that was off the face was no measurement: its mark counts for that swing, not for the correction
    d = [(m["toe_mm"] - m["felt_toe_mm"], m["high_mm"] - m["felt_high_mm"]) for m in marks() 
         if m["felt_toe_mm"] is not None and m["felt_high_mm"] is not None and on_face({"toe": m["felt_toe_mm"], "high": m["felt_high_mm"]})
         and not calibrated_mount(_row(m["session"], m["swing"])[1] or {})]          # shock.py reads those: what the gyro felt there says nothing
    n = len(d)
    if n < MARKS_MIN:
        return {"n": n, "toe": 0.0, "high": 0.0, "left": None, "within": None}
    mean = [sum(x[k] for x in d) / n for k in (0, 1)]
    sd = [math.sqrt(sum((x[k] - mean[k]) ** 2 for x in d) / (n - 1)) for k in (0, 1)]
    wide = (1.96 + 2.37 / (n - 1) + 2.8 / (n - 1) ** 2) * math.sqrt(1 + 1 / n)          # Student's t: few marks say little about the next hit
    return {"n": n, "toe": mean[0], "high": mean[1], "left": {k: round(max(MARK_MM, wide * v), 1) for k, v in zip(("toe", "high"), sd)} if n >= 5 else None,
            # 95 of 100 distances: 2.45 sd when both ways vary alike, 1.96 when only one does
            "within": round(max(MARK_MM, wide / 1.96 * max(2.45 * math.hypot(*sd) / math.sqrt(2), 1.96 * max(sd))), 1) if n >= 5 else None}


def _row(name, swing):
    d = safe_session(name)
    row = next((r for r in read_csv(d / "swings.csv") if str(r.get("swing")) == str(swing)), None) if d else None
    fname = (row or {}).get("raw_file") or ""
    return d, row, fname if re.fullmatch(r"raw_\d+\.csv", fname) and (d / fname).exists() else None


_DONE = {}


def _once(key, work):
    if key not in _DONE:
        if len(_DONE) > 256:
            _DONE.clear()
        _DONE[key] = work()
    return _DONE[key]


def _jolt(d, row, fname):
    """What shock.py says about the hit in the recording, or None: no calibration, another head, or no jolt in it."""
    from . import shock                                 # it borrows solve() from here
    mount = calibrated_mount(row)
    if not mount or not fname or (row.get("v2_head") or "") not in shock.model()["heads"]:
        return None

    def work():
        rows = read_raw_v2(d / fname)[1]
        at = shock.first_shock(rows, num(row.get("v2_impact_ms")) if row.get("v2_ball") == "yes" else None)
        if at is None:
            return None
        r = shock.place(rows, *mount, at=at)
        return dict(r if "why" in r else to_edge(r), method="jolt")
    return _once((str(d / fname), (d / fname).stat().st_mtime, "jolt", mount, row.get("v2_ball"), row.get("v2_impact_ms")), work)


def _hit(row, r):
    return "yes" if r.get("method") == "jolt" else row.get("v2_ball") or None


def felt(name, swing):
    """locate() for a swing, before any correction; cached by file time. None: no such swing."""
    d, row, fname = _row(name, swing)
    if not row:
        return None, None
    jolt = _jolt(d, row, fname)
    if jolt:
        return row, jolt
    if row.get("v2_ball") == "no":
        return row, {"why": "nothing was hit"}
    ms = num(row.get("v2_impact_ms"))
    if row.get("v2_ball") != "yes" or not fname or ms is None or ms < 0 or row.get("v2_motion"):
        return row, {"why": "this swing has no clear hit in its recording"}
    if (row.get("v2_head") or "") not in model()["heads"]:
        return row, {"why": "the head's model covers the printed v2.2 head only"}
    key = (str(d / fname), (d / fname).stat().st_mtime, ms)
    return row, _once(key, lambda: locate(read_raw_v2(d / fname)[1], ms))


def api_strike(q, name, swing):
    """GET /api/strike/<session>/<swing>: where on the face it hit, how hard, how far that turned the face, and what it probably was."""
    row, r = felt(name, swing)
    if row is None:
        return None
    mine = next(({"toe": m["toe_mm"], "high": m["high_mm"]} for m in marks() if m["session"] == name and str(m["swing"]) == str(swing)), None)
    fix = correction()
    out = {"available": False, "hit": _hit(row, r), "missed": r.get("method") == "jolt" and row.get("v2_ball") != "yes", "method": r.get("method", "twist"), "mark": mine, "marks": fix["n"], "marks_min": MARKS_MIN}
    from .shotvideo import spot
    out["video"] = spot(name, swing)                    # seen in a clip from behind, with what the club felt weighed in
    if "why" in r:
        return dict(out, why=r["why"])
    if r.get("method") == "jolt":
        out.update(ns=round(r["ns"], 3), contact_ms=round(r["contact_ms"], 2), what=None, checked=False)
        if not on_face(r):
            return dict(out, why="the hit doesn't fit anywhere on the face, so the spot isn't shown")
        return dict(out, available=True, toe=round(r["toe"], 1), high=round(r["high"], 1), sure=r["sure"], pm={k: round(2 * r[k + "_pm"], 1) for k in ("toe", "high")})
    toe, high = r["toe"] + fix["toe"], r["high"] + fix["high"]
    kg = None
    v = [num(row.get(k)) for k in ("v2_speed_c_mps", "v2_dyn_loft_deg", "v2_attack_deg_experimental")]
    if None not in v:
        kg = weight_behind(r["ns"], *v)
    out.update(ns=round(r["ns"], 3), contact_ms=r["contact_ms"], what=None if kg is None or TEE_KG <= kg <= FOAM_KG else "tee" if kg < TEE_KG else "foam")
    if not on_face(r) or not on_face({"toe": toe, "high": high}):
        return dict(out, why="the hit doesn't fit anywhere on the face, so the spot isn't shown")
    return dict(out, available=True, toe=round(toe, 1), high=round(high, 1), opened=round(r["opened"], 1), opened_middle=round(r["opened_middle"], 1), pm=fix["left"] or PM, checked=fix["left"] is not None)


def api_strikes(q, name):
    """GET /api/strike/<session>: the same for each of its v2 swings, by number."""
    d = safe_session(name)
    if not d:
        return None
    return {"swings": {r["swing"]: api_strike(q, name, r["swing"]) for r in read_csv(d / "swings.csv") if r.get("v2_ball") or calibrated_mount(r)}}


def api_strike_marks(q):
    """GET /api/strike: how good the spots are on the hits the player marked: {marks, marks_min, within (mm: 95 of 100 spots are this close, from 5 marks on)}."""
    fix = correction()
    return {"marks": fix["n"], "marks_min": MARKS_MIN, "within": fix["within"]}


_LOCK = threading.Lock()


def save_mark(body):
    """POST /api/strike/mark {session, swing, toe, high} (mm): where this swing really hit; {session, swing, remove: true} takes the mark away."""
    name, swing = str(body.get("session") or ""), str(body.get("swing") or "")
    row, r = felt(name, swing)
    if row is None:
        return {"ok": False, "error": "no such swing"}
    new = None
    if body.get("remove") is not True:
        toe, high = num(body.get("toe")), num(body.get("high"))
        if _hit(row, r) != "yes":
            return {"ok": False, "error": "this swing hit nothing"}
        if toe is None or high is None or abs(toe) > 60 or abs(high) > 60:
            return {"ok": False, "error": "the spot must be on the face"}
        ok = "toe" in r and on_face(r) and r.get("method") != "jolt"      # marks correct the gyro's spots only
        new = dict(session=name, swing=swing, toe_mm=round(toe, 1), high_mm=round(high, 1), felt_toe_mm=round(r["toe"], 1) if ok else "",
                   felt_high_mm=round(r["high"], 1) if ok else "", marked=datetime.now().strftime("%Y-%m-%d %H:%M"))
    with _LOCK:
        keep = [m for m in read_csv(MARKS) if not (m.get("session") == name and str(m.get("swing")) == swing)]
        MARKS.parent.mkdir(parents=True, exist_ok=True)
        tmp = MARKS.with_suffix(".tmp")
        with open(tmp, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=MARK_COLS, extrasaction="ignore")
            w.writeheader()
            w.writerows(keep + ([new] if new else []))
        tmp.replace(MARKS)
    return dict(ok=True, marks=correction()["n"])
