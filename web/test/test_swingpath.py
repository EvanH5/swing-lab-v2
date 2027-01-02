#!/usr/bin/env python3
"""swinglab/swingpath.py on made-up swings whose path is known: it finds the way the head went, and says so when it can't.

    python3 web/test/test_swingpath.py              check
    python3 web/test/test_swingpath.py --write      write swingpath_cases.json anew (after changing swingpath.py on purpose)

swingpath_cases.json holds inputs and results for other versions of the same sums (the phone app's).
"""
import json
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

WEB = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(WEB), str(WEB.parent / "logger")]
import project_paths  # noqa: E402

sys.path += [str(project_paths.PROJECT / d) for d in ("tools", "analysis")]     # the scripts the server borrows
import orient  # noqa: E402
from swinglab import after as goes_on, swingpath as sp, v2pages  # noqa: E402
from swinglab.library import LEAN, from_address, swing_row  # noqa: E402
from swinglab.reread import end_ms, reread  # noqa: E402

CASES = Path(__file__).with_name("swingpath_cases.json")
SHAFT, FACE = (-0.76714, -0.43283, -0.47345), (0.00574, 0.04446, -0.99899)      # the club's own calibration, 2026-12-29
BIAS = (-0.6, -0.6, -0.35)
FAILED = []


def check(name, ok, info=""):
    print(("ok    " if ok else "FAIL  ") + name, info)
    if not ok:
        FAILED.append(name)


def add(a, b, k=1.0):
    return tuple(x + k * y for x, y in zip(a, b))


def times(M, v):
    return tuple(sp._dot(r, v) for r in M)


def back(M, v):
    return tuple(sum(M[i][k] * v[i] for i in range(3)) for k in range(3))


def about(axis, a):
    """The matrix that turns by a about a unit axis."""
    c, s, (x, y, z) = math.cos(a), math.sin(a), axis
    return [[c + x * x * (1 - c), x * y * (1 - c) - z * s, x * z * (1 - c) + y * s],
            [y * x * (1 - c) + z * s, c + y * y * (1 - c), y * z * (1 - c) - x * s],
            [z * x * (1 - c) - y * s, z * y * (1 - c) + x * s, c + z * z * (1 - c)]]


def mul(A, B):
    return [[sum(A[i][k] * B[k][j] for k in range(3)) for j in range(3)] for i in range(3)]


def at_address(lie, loft, hand=1):
    """Rows: the level face direction, the golfer's side and up, in the sensor's axes, for the resting club."""
    # up has a given part along the shaft and along the face; the rest is square to both, on the toe's side or the heel's
    a, b, d = math.sin(math.radians(lie)), math.sin(math.radians(loft)), sp._dot(SHAFT, FACE)
    p, q = (a - b * d) / (1 - d * d), (b - a * d) / (1 - d * d)
    n = sp._unit(sp._cross(SHAFT, FACE))
    flat = add(tuple(p * s for s in SHAFT), FACE, q)
    rest = math.sqrt(max(0.0, 1 - sp._dot(flat, flat)))
    best = None
    for sign in (1, -1):
        up = add(flat, n, sign * rest)
        ex = sp._unit(sp._less(FACE, up, sp._dot(FACE, up)))
        ey = sp._cross(up, ex)
        if best is None or hand * sp._dot(SHAFT, ey) > hand * sp._dot(SHAFT, best[1]):      # the shaft leans to the golfer
            best = (ex, ey, up)
    return best


def made_up(toward=0.0, plane=55.0, after=0.0, turn=205.0, down=0.29, hit=False, step=2.0, radius=1.55, hand=1):
    """read_raw_v2-like rows of a club swung as one piece round a fixed point, in a tilted plane.

    toward: deg, which way the lowest point's tangent goes (+ = away from the golfer, in to out). after: deg of the swing by
    which the lowest point comes after the address spot. hand: -1 for a left-hander. Returns rows, takeaway_ms, top_ms, hit_ms and the head's true way at time t.
    """
    M0 = at_address(60.0, 30.0, hand)
    t0, t1, t2 = 0.8, 1.7, 1.7 + down
    al, tilt = math.radians(-toward * hand), math.radians(plane)
    along = (math.cos(al), math.sin(al), 0.0)                            # the way at the lowest point
    side = (-math.sin(al) * hand, math.cos(al) * hand, 0.0)
    out = (side[0] * math.cos(tilt), side[1] * math.cos(tilt), math.sin(tilt))          # from the head to the middle of the circle
    axis = sp._cross(out, along)                                         # the head goes round this one, forwards
    axis = tuple(-v for v in axis)
    first = -math.radians(after)

    def angle(t):
        """How far round from the address spot, rad."""
        A = -math.radians(turn)
        if t <= t0:
            return 0.0
        if t <= t1:
            u = (t - t0) / (t1 - t0)
            return A * (10 * u ** 3 - 15 * u ** 4 + 6 * u ** 5)
        u = (t - t1) / (t2 - t1)
        return A * (1 - u ** 3 * (1.6 - 0.6 * u)) if u < 1.8 else A * (1 - 1.8 ** 3 * (1.6 - 1.08))

    def turned(t):
        return about(axis, angle(t))

    def place(t):
        a = first + angle(t)
        return tuple(radius * (math.sin(a) * along[k] + (1 - math.cos(a)) * out[k]) for k in range(3))
    here = place(0)

    def sensor(t):                                                       # the face's middle, less the way from the sensor to it
        return add(add(place(t), here, -1), times(turned(t), times(M0, sp.SENSOR_TO_FACE)), -1)
    rows, h, last = [], 1e-4, t2 + (0.02 if hit else 0.08)
    for i in range(int(last * 1000 / step)):
        t = i * step / 1000
        a = add(add(sensor(t + h), sensor(t - h)), sensor(t), -2)
        a = tuple(x / h / h / sp.G for x in a)
        R = mul(turned(t), M0)                                           # sensor to world
        f = back(R, add(a, (0, 0, 1)))
        w = math.degrees((angle(t + h) - angle(t - h)) / 2 / h)
        g = back(M0, tuple(w * x for x in axis))                         # the axis turns nothing on itself
        lo = [max(-16.0, min(16.0, v)) for v in f]
        big = max(abs(v) for v in f) > sp.LOW_END - sp.BLEND
        hi = [(v + sp.HG_OFFSET[k] * big) / (sp.HG_SCALE if big else 1) + (0.12, -0.14, 0.01)[k] for k, v in enumerate(f)]
        if hit and t >= t2:
            hi, g = [v + 90 * (-1) ** i * (k == 2) for k, v in enumerate(hi)], tuple(v + 3000 * (-1) ** i for v in g)
        rows.append([t * 1000] + [g[k] + BIAS[k] for k in range(3)] + lo + hi)

    def way(ms):
        a, b = place(ms / 1000 + h), place(ms / 1000 - h)
        v = tuple((x - y) / 2 / h for x, y in zip(a, b))
        level = math.hypot(v[0], v[1])
        return {"path_deg": math.degrees(math.atan2(-v[1] * hand, v[0])) - LEAN, "descent_deg": -math.degrees(math.atan2(v[2], level)),
                "speed_mph": math.sqrt(sp._dot(v, v)) * sp.MPH, "plane_deg": plane, "plane_way_deg": toward - LEAN}, tuple(x - y for x, y in zip(place(ms / 1000), here))
    return rows, t0 * 1000, t1 * 1000, (t2 * 1000 if hit else None), way


def run(rows, take, top, hit=None, **k):
    return sp.swing_path(rows, SHAFT, FACE, BIAS, take, top, hit, **k)


def close(a, b, by):
    return all(abs(a[k] - b[k]) <= by[k] for k in by)


NEAR = {"plane_deg": 0.7, "plane_way_deg": 0.7, "path_deg": 0.5, "descent_deg": 0.5, "speed_mph": 0.7}
SWINGS = {"straight": {}, "in to out": {"toward": 6}, "out to in": {"toward": -6}, "steep": {"after": 5}, "flat plane": {"plane": 46.0, "toward": -5}, "upright plane, a hit": {"plane": 68.0, "toward": 5, "after": 4, "hit": True}, "left-handed, flat plane": {"plane": 48.0, "toward": -6, "hand": -1}, "left-handed, in to out": {"toward": 6, "hand": -1}, "a hit": {"hit": True, "toward": 3, "after": 4},
          "every 0.5 ms, like the club": {"toward": 2, "after": 3, "step": 0.5}, "a hit, every 0.5 ms": {"hit": True, "after": 4, "step": 0.5}}
for name, k in SWINGS.items():
    *made, way = made_up(**k)
    r = run(*made)
    true, spot = way(r["contact_ms"]) if r["available"] else ({}, ())
    check(f"{name}: path, descent and speed", r["available"] and close(r, true, NEAR), {x: (r.get(x), round(true.get(x, 0), 2)) for x in NEAR} if true else r)
    if true:
        check(f"{name}: how far the head is from the ball's place, within 2 cm", abs(r["off_cm"] - 100 * math.hypot(*spot)) < 2, (r["off_cm"], round(100 * math.hypot(*spot), 1)))
        check(f"{name}: hit or no hit", r["hit"] == bool(k.get("hit")))

check("a straight way has no plane", sp._plane([(x / 100, 0.0, 0.0) for x in range(200)], False) is None and sp._plane([(x / 100, 0.0, (x / 100) ** 2) for x in range(30)], False) is None)
right = run(*made_up(toward=6)[:4])
check("always called an estimate, with its errors", right["status"] == "estimate" and right["plus_minus"]["path_deg"] >= 2 and right["plus_minus"]["descent_deg"] > 0)
r = run(*made_up(after=5)[:4])
check("a steep swing's lowest point is past contact", r["low_point_in"] and r["low_point_in"] > 0, r["low_point_in"])
*made, _ = made_up(hit=True)
r = run(*made)
check("after a hit nothing is drawn: the gyro is upset", r["points"][-1][0] <= made[3] and r["points"][-1][0] == r["contact_ms"], (r["points"][-1][0], made[3]))

rows, take, top, *_ = made_up()
check("no top: no path", "why" in run(rows, take, None))
check("missing samples in the swing: no path", "missing" in run(rows[:950] + rows[960:], take, top).get("why", ""))
want = run(rows, take, top)
at = next(i for i, r in enumerate(rows) if r[0] >= want["contact_ms"])


def same(r):
    return r["available"] and all(abs(r[k] - want[k]) < 0.05 for k in ("contact_ms", "path_deg", "descent_deg", "plane_deg", "speed_mph"))


def knocked(i, n, g):
    return [r[:9] + [r[9] + g * (i <= k < i + n)] for k, r in enumerate(rows)]


r = run(rows[:at + 10] + rows[at + 18:], take, top)
check("missing samples after contact: the same numbers, the points end there", same(r) and r["points"][-1][0] <= rows[at + 10][0], r.get("why"))
r = run(knocked(at + 14, 6, 20), take, top)
check("brushing the mat after the ball's place is no hit, and the points end there", same(r) and not r["hit"] and r["points"][-1][0] <= rows[at + 14][0], r.get("why"))
check("a knock high on the way down: no path", "why" in run(knocked(at - 40, 4, 20), take, top))
*hard, _ = made_up(hit=True)
check("a hit the board missed, after a knock at address, is still found", run([r[:1] + ([600.0, 0.0, 0.0] if i == 390 else r[1:4]) + r[4:9] + [r[9] + 20 * (i == 391)] for i, r in enumerate(hard[0])], *hard[1:3])["hit"])
check("a hit the board felt that can't be placed: no path", "felt" in run(rows, take, top, want["contact_ms"]).get("why", ""))
moved = [r[:4] + [r[4] + 0.2 * (r[0] < 400)] + r[5:] for r in rows]
check("the club still moving before the swing: no path", "why" in run(moved, take, top))
check("the same swing, read only from when it came to rest", same(run(moved, take, top, address_ms=400.0)))
check("a recording that stops too early: no path", "why" in run(rows[:int(top / 2) + 60], take, top))
check("no rest before the swing: no path", "why" in run([[r[0] - 700] + r[1:] for r in rows if r[0] > 700], take - 700, top - 700))


FULL = {"toward": 4, "plane": 78, "turn": 190, "radius": 1.35}
LEFT = {**FULL, "radius": 1.25, "hand": -1}


def cases():
    out = []
    for name in ("in to out", "steep", "a hit", "a hit, the ball on a tee", "hands as in a full swing", "left-handed, hands as in a full swing, the sensor reads off", "left-handed in to out, the sensor reads off"):
        rows, take, top, hit, _ = made_up(**(LEFT if "left-handed, hands" in name else SWINGS["left-handed, in to out"] if "left-handed" in name else SWINGS.get(name.split(",")[0], FULL)), step=2.0)
        if "reads off" in name:                              # both accelerometers a little off along one axis: the head passes in the air
            rows = [[*r[:5], r[5] - 0.035, *r[6:8], r[8] - 0.035, *r[9:]] if r[0] >= take else r for r in rows]
        rows = [[round(v, 3) for v in r] for r in rows if r[0] >= 100]
        a = {"rows": rows, "shaft": SHAFT, "face": FACE, "bias": BIAS, "takeaway_ms": take, "top_ms": top, "board_hit_ms": hit, "address_ms": 0.0, **({"tee_in": 1.4} if "tee" in name else {})}
        out.append({"name": name, "in": a, "out": sp.swing_path(**a)})
    return out


if "--write" in sys.argv:
    CASES.write_text("[\n" + ",\n".join(json.dumps(c, separators=(",", ":")) for c in cases()) + "\n]\n", encoding="utf-8")
kept = json.loads(CASES.read_text(encoding="utf-8"))
for c in kept:
    r, want = sp.swing_path(**c["in"]), c["out"]
    same = all(r[k] == v if v is None or k in ("available", "status", "hit", "plus_minus", "why", "place_from") else
               all(abs(x - y) < 0.0002 for x, y in zip(r[k], v)) if k == "place" else
               all(abs(x - y) < 0.002 for p, q in zip(r[k], v) for x, y in zip(p, q)) and len(r[k]) == len(v) if k == "points" else
               all(abs(r[k][j] - x) < 0.02 for j, x in v.items()) if k in ("club", "address") else abs(r[k] - v) < 0.02 for k, v in want.items())
    check(f"swingpath_cases.json, {c['name']}: unchanged", same)

# ---- the club at contact, and where the points take it
r = run(rows, take, top)
first, at = r["points"][0], next(p for p in r["points"] if p[0] == r["contact_ms"])
square = (abs(first[5]) / math.hypot(*first[4:6]), first[4] * (-1 if first[5] > 0 else 1) / math.hypot(*first[4:6]))      # level, square to the shaft
lean = [math.degrees(math.asin(sp._dot((*square, 0), p[4:7]))) for p in (first, at)]
check("without a hit, contact is 4.4 deg of extra lean", abs(lean[1] - lean[0] - sp.CONTACT_LEAN) < 2 and abs(lean[1] - r["club"]["lean_deg"]) < 0.05, lean)
k = {}
run(rows, take, top, keep=k)
raw, usual = next(w for w in k["way"] if w[0] >= at[0] - 0.01)[1], [d * ((at[0] - take) / 1000 / sp.DRIFT_S) ** 2 for d in sp.DRIFT]
check("nothing was hit: the points go where the club went, less the usual drift, not back to the start", r["place_from"] == "time" and math.dist(at[1:4], r["place"]) < 0.002
      and math.dist(r["place"], (raw[0] - usual[0], raw[1] - usual[1], max(0, raw[2] - usual[2]))) < 0.001 and math.dist(r["place"], (0, 0, 0)) > 0.03, (r["place"], raw, usual))
struck = run(*made_up(hit=True, toward=3, after=4)[:4])
check("a hit: they come back to the ball", struck["place_from"] == "ball" and all(abs(v) < 0.002 for v in struck["points"][-1][1:4]) and struck["off_cm"] > 0, struck["points"][-1])
f = made_up(**FULL)[:3]
full, k = run(*f), {}
run(*f, keep=k)
check("a full swing's hands give the drift away", full["place_from"] == "hands", full["place"])


def drifted(way, by, t0, t1):
    """way with a drift that is by (m) at t1 and grows with the square of the time from t0."""
    return [(s[0], tuple(a + d * max(0.0, (s[0] - t0) / (t1 - t0)) ** 2 for a, d in zip(s[1], by)), *s[2:]) for s in way]


c = next(i for i, s in enumerate(k["way"]) if s[0] >= full["contact_ms"])
was, how = sp._place(k["way"], c, *f[1:])
for by in ((-0.2, 0, 0), (0, -0.15, 0), (0, 0, 0.12)):
    now, still_ = sp._place(drifted(k["way"], by, f[1], full["contact_ms"]), c, *f[1:])
    left, j = math.dist(now, was), next(i for i, v in enumerate(by) if v)
    check(f"a drift of {100 * by[j]:+.0f} cm along {'xyz'[j]} is mostly taken out", how == still_ == "hands" and left < 0.5 * abs(by[j]), round(100 * left, 1))
mirror = [(s[0], (s[1][0], -s[1][1], s[1][2]), (s[2][0], -s[2][1], s[2][2]), s[3]) for s in k["way"]]
check("a left-hander's is the mirror image", math.dist(sp._place(mirror, c, *f[1:])[0], (was[0], -was[1], was[2])) < 1e-9)
check("the head isn't drawn in the mat", sp._place(drifted(k["way"], (0, 0, -0.3), f[1], full["contact_ms"]), c, *f[1:])[0][2] >= 0)
there = (0.05, -0.12, 0.13)
new = [a + b for a, b in zip(at[1:4], sp.moved(r, at[0], there))]
check("the video's place moves the points there, and not the start", math.dist(new, there) < 0.002 and sp.moved(r, r["points"][0][0], there) == [0, 0, 0], new)
b4 = r["points"][r["points"].index(at) - 1]
v = [(x - y) / (at[0] - b4[0]) for x, y in zip(at[1:4], b4[1:4])]
check("and keep their direction there", abs(math.degrees(math.atan2(-v[1], v[0])) - r["path_deg"] - r["lean_off_deg"]) < 2.5 and r["lean_off_deg"] == LEAN)

# ---- a ball on a tee: the head meets it higher up, and no number changes
*made, _ = made_up(hit=True, toward=3, after=4)
low, flat, high = run(*made), run(*made, tee_in=0), run(*made, tee_in=2.5)
check("on the mat is the same as not known, for the points and the numbers", low == flat and low["rise_m"] == 0)
check("on a tee the points meet the ball that much higher, and start where they did", all(abs(a - b) < 0.002 for a, b in zip(high["points"][-1][1:4], (0, 0, 0.0635))) and high["points"][0] == low["points"][0]
      and high["rise_m"] == 0.0635, high["points"][-1])
check("and every number stays", all(high[k] == v for k, v in low.items() if k not in ("points", "rise_m", "off_cm", "place")), {k: high[k] for k in ("path_deg", "descent_deg", "plane_deg")})
check("without a hit the tee changes nothing", run(*made_up(toward=3)[:4], tee_in=2.5) == run(*made_up(toward=3)[:4]))

# ---- after a hit: carried on the way the head was going, not the way of the swings it was learnt from
def cut(toward):
    rows, take, top, _, way = made_up(toward=toward, step=0.5)
    p = run(rows, take, top)
    ev = {"address_start": 0, "takeaway": take, "top": top, "impact": p["contact_ms"], "finish": None}
    tracks = [orient.orientation(some, ev, BIAS, mount=(SHAFT, FACE), source="cal") for some in (rows, [r for r in rows if r[0] <= p["contact_ms"] + 0.01])]
    for o in tracks:
        v2pages._move(o, p, None)
    return rows, p, way, tracks


rows, p, way, (whole, _) = cut(6)
flat = [(g or [0] * 6) + (h or [0] * 3) for g, h in zip(goes_on.grid(rows, BIAS, p["contact_ms"]), goes_on.hands(whole, p["contact_ms"]))]
goes_on._MODEL[:] = [{"head": "made up", "rest": 0.001, "mean": [v for row in flat for v in row], "shapes": [[0.01 * (i == j) for i in range(len(flat) * 9)] for j in range(2)]}]
rows, p, way, (_, short) = cut(-6)                           # learnt in to out, swung out to in
c = p["contact_ms"]
shaken = [[r[0], *(v + 3000 * (-1) ** i for v in r[1:4]), *r[4:]] if c < r[0] < c + 40 else r for i, r in enumerate(rows)]
e = goes_on.after(short, p, shaken, BIAS, "made up")
off = max(math.dist(sp._less(h, p["place"], 1), sp._less(way(t)[1], way(c)[1], 1)) for t, h in zip(e["t_ms"], e["head_at"]) if t < c + 25) if e else None
check("a pull across the ball stays one after the hit", p["path_deg"] < -3 and off is not None and off < 0.02, (p["path_deg"], off))
first = math.dist(e["head_at"][1], e["head_at"][0]) / (e["t_ms"][1] - e["t_ms"][0]) * 1000 * sp.MPH
check("and starts at the speed of the hit", abs(math.dist(e["head_at"][0], short["head_at"][-1]) / (e["t_ms"][0] - c) * 1000 * sp.MPH - p["speed_mph"]) < 2 and abs(first - p["speed_mph"]) < 2, first)
check("no estimate for another head, or when the gyro never calms down", goes_on.after(short, p, shaken, BIAS, "v2.2") is None and goes_on.after(short, p, shaken, BIAS, "made up", 300) is None)
goes_on._MODEL.clear()
check("the real one is there", goes_on._model()["head"] == "v2.2" and len(goes_on._model()["mean"]) == goes_on.N * 9)

# ---- a session as the club saves it: read again, and what the replay gets
LSB = [0.14] * 3 + [0.488e-3] * 3 + [10.417e-3] * 3


def session(d, rows, **row):
    d.mkdir(parents=True, exist_ok=True)
    (d / "raw_01.csv").write_text("# odr_hz=1932 gyro_mdps_per_lsb=140 xl_mg_per_lsb=0.488 hg_mg_per_lsb=10.417\n" + "\n".join(
        ",".join(str(round(v)) for v in [r[0] * 1000] + [x / k for x, k in zip(r[1:], LSB)]) for r in rows) + "\n")
    base = {"swing": "1", "raw_file": "raw_01.csv", "v2_aligned": "cal", "v2_address_start_ms": "0", "v2_backswing_1ms": "900", "v2_downswing_1ms": "400",
            **{f"v2_align_{k}_{a}": str(v) for k, w in (("shaft", SHAFT), ("face", FACE)) for a, v in zip("xyz", w)}, **{f"gyro_bias_dps_{a}": str(v) for a, v in zip("xyz", BIAS)}}
    base.update({k: str(v) for k, v in row.items()})
    (d / "swings.csv").write_text(",".join(base) + "\n" + ",".join(base.values()) + "\n")
    return base


with tempfile.TemporaryDirectory() as tmp:
    tmp, old = Path(tmp), "swing_lab_v2 0.9.5"
    air = made_up(toward=6, step=0.5)
    truth = run(*air[:3])["contact_ms"]
    late = {"v2_takeaway_ms": air[1], "v2_top_ms": air[2], "v2_ball": "no", "v2_impact_ms": truth + 12, "v2_face_deg": 20}
    a = session(tmp / "air", air[0], fw=old, **late)
    x = reread(tmp / "air", a)
    check("an old swing marked 12 ms late is read again", abs(float(x["v2_impact_ms"]) - truth) < 0.6 and abs(float(x["reread_ms"]) - 12) < 0.6 and abs(float(x["v2_downswing_1ms"]) - 388) < 0.6
          and x["v2_ball"] == "no" and float(x["v2_face_deg"]) != 20 and a["v2_face_deg"] == "20", x)
    for why, change in {"new club software": {"fw": "swing_lab_v2 0.9.6"}, "the club was right": {"v2_impact_ms": truth + 0.5}, "no calibration": {"v2_aligned": "cad"}, "no top": {"v2_top_ms": -1}}.items():
        a = session(tmp / "air", air[0], **{"fw": old, **late, **change})
        check(f"its numbers stand: {why}", reread(tmp / "air", a) is a)
    check("nothing was hit: the club is followed to the end", end_ms(tmp / "air", session(tmp / "air", air[0], fw=old, **late)) is None)
    ball = made_up(toward=3, after=4, step=0.5, hit=True)
    missed = {"v2_takeaway_ms": ball[1], "v2_top_ms": ball[2], "v2_ball": "no", "v2_impact_ms": ball[3] + 15}
    a = session(tmp / "ball", ball[0], fw=old, **missed, v2_impact_shock_g=0, v2_peak_dps=9999, v2_profile_t0_ms=100, tempo_top_ms=ball[2] - 100, backswing_ms=900, downswing_ms=700, v2_motion="")
    x = reread(tmp / "ball", a)
    check("a hit the old software missed", x["v2_ball"] == "yes" and abs(float(x["v2_impact_ms"]) - ball[3]) < 1, x["v2_impact_ms"])
    check("its fastest turn and tempo leave the shaking out", float(x["v2_peak_dps"]) < 3000 and abs(float(x["tempo_ratio"]) - 900 / (ball[3] - ball[2])) < 0.05 and x["v2_impact_shock_g"] == "", (x["v2_peak_dps"], x["tempo_ratio"]))
    slow = [[r[0], *(b + (v - b) * min(1, abs(r[0] - ball[2]) / 60) for v, b in zip(r[1:4], BIAS)), *r[4:]] for r in ball[0]]      # a real top is slow
    none = {k: "" for k in ("v2_takeaway_ms", "v2_top_ms", "v2_impact_ms", "v2_ball", "v2_address_start_ms", "v2_backswing_1ms", "v2_downswing_1ms", "tempo_ratio")}
    lost = {**none, "v2_status": "top of swing not found", "tempo_note": "top of swing not found", "v2_profile_t0_ms": 100}
    m = session(tmp / "lost", slow, fw=old, **lost)
    x = reread(tmp / "lost", m)
    check("a hit whose top the old software didn't find gets its numbers", x["v2_ball"] == "yes" and abs(float(x["v2_impact_ms"]) - ball[3]) < 1 and abs(float(x["v2_top_ms"]) - ball[2]) < 25
          and abs(float(x["v2_takeaway_ms"]) - ball[1]) < 60 and x["v2_status"].startswith("ok") and x["reread_from"] == "top of swing not found" and x["tempo_note"] == "", x)
    check("and its tempo adds up", abs(float(x["v2_ratio_1ms"]) - float(x["v2_backswing_1ms"]) / float(x["v2_downswing_1ms"])) < 0.01
          and abs(float(x["tempo_peak_ms"]) + 100 - ball[3]) < 1.6 and abs(end_ms(tmp / "lost", m) - ball[3]) < 1)
    for why, change, rows in (("new club software", {"fw": "swing_lab_v2 0.9.6"}, slow), ("no calibration", {"v2_aligned": "cad"}, slow),
                              ("nothing was hit", {}, [r[:7] + [0, 0, 1] for r in slow]), ("another reason", {"v2_status": "no backswing found"}, slow), ("a waggle and a knock", {}, made_up(turn=60, step=0.5, hit=True)[0]), ("the club never moved", {}, [[r[0], *BIAS, *slow[0][4:7], *r[7:]] for r in slow])):
        m = session(tmp / "lost", rows, **{"fw": old, **lost, **change})
        check(f"no numbers are made up: {why}", reread(tmp / "lost", m) is m)
    check("an empty value stays empty", reread(tmp / "ball", {**a, "v2_align_warning": None})["v2_align_warning"] is None)
    p = run(*ball[:3])
    row = {"v2_face_deg": p["club"]["face_deg"], "v2_path_deg_experimental": p["club"]["path_deg"], "v2_address_face_deg": p["address"]["face_deg"]}
    shown = from_address(row)
    check("the pages' path is the path card's", abs(shown["v2_path_deg_experimental"] - p["path_deg"]) < 0.15 and abs(p["address"]["face_deg"]) > 1, (shown, p["path_deg"], row))
    raw = {**{k: str(v) for k, v in row.items()}, "swing": "1", "fw": old}
    out = swing_row("t", raw, {})
    check("a session's rows carry them, the recorded row stays", out["v2_face_deg"] == shown["v2_face_deg"] and raw["v2_face_deg"] == str(row["v2_face_deg"]), out)
    check("no address, no change", from_address({**row, "v2_address_face_deg": ""}) == {} and from_address({"v2_address_face_deg": "3", "v2_face_deg": ""}) == {})
    check("the hit is known without a calibration too", abs(end_ms(tmp / "ball", {**a, "v2_aligned": ""}) - ball[3]) < 1)
    soft = [r[:9] + [r[9] + 5 * (r[0] > ball[3])] for r in made_up(toward=3, after=4, step=0.5)[0]]
    for why, change in {"with a top": {}, "without a top": {"v2_top_ms": ""}}.items():
        got = end_ms(tmp / "soft", session(tmp / "soft", soft, fw=old, **{**missed, "v2_aligned": "", **change}))
        check(f"a soft knock ends an uncalibrated swing too, {why}", got is not None and abs(got - ball[3]) < 1, got)
    v2pages.safe_session = lambda name: tmp / name
    tracks = {}
    for name in ("air", "ball"):
        o = tracks[name] = v2pages.api_v2orient({}, name, "1")
        check(f"{name}: a place for every moment", len(o["head_at"]) == len(o["t_ms"]) == len(o["q"]))
        (tmp / f"{name}.json").write_text(json.dumps(o))
    end = tracks["ball"]["end_ms"]
    check("the replay gets the swing plane", all(abs(o["plane_deg"] - 55) < 1 and o["plane_way_deg"] is not None for o in tracks.values()), [o.get("plane_deg") for o in tracks.values()])
    check("after a hit the track ends, at the hit", tracks["ball"]["t_ms"][-1] == end == v2pages.api_v2raw({}, "ball", "1")["end_ms"] and tracks["air"]["t_ms"][-1] > truth + 30, end)
    session(tmp / "air", air[0], fw=old, **{**late, "v2_aligned": "cad"})
    (tmp / "model.json").write_text(json.dumps(v2pages.api_v2orient({}, "air", "1")))
    at = next(i for i, r in enumerate(air[0]) if r[0] > truth + 15)
    session(tmp / "air", [r[:9] + [r[9] + 20 * (at <= i < at + 6)] for i, r in enumerate(air[0])], fw=old, **late)
    o = v2pages.api_v2orient({}, "air", "1")
    check("a knock on the mat after the ball ends the track too, and is no hit", abs(o["t_ms"][-1] - truth - 15) < 1.5 and o["events"]["impact"] < o["t_ms"][-1] - 10, o["t_ms"][-1] - truth)
    if shutil.which("node"):
        shutil.copy(WEB / "static" / "replay" / "clubgeo.js", tmp / "clubgeo.mjs")
        got = json.loads(subprocess.run(["node", str(CASES.with_name("replay_case.mjs")), str(tmp / "clubgeo.mjs"), *(str(tmp / f"{n}.json") for n in ("air", "ball", "model"))],
                                        capture_output=True, text=True, check=True).stdout)
        check("the replay's club is at the ball at impact, or without a hit where it passed", all(abs(g["off"] - math.dist(o.get("place") or (0, 0, 0), (0, 0, 0))) < 0.03 and g["top"] > 0.3 for g, o in zip(got, [*tracks.values(), {}])) and [g["measured"] for g in got] == [True, True, False], got)
        check("at impact the replay shows the measured club, not the estimate after it", got[1]["held"] and got[1]["held"]["off"] < 1e-4 and got[1]["held"] | {"off": 0} == {"off": 0, "from": 0, "n": 3, "plain": True}, got[1]["held"])
        d = got[0]["divots"]
        check("a divot only after a hit that was clearly going down, twice as long as the way to the lowest point", d[0] and abs(d[0]["length"] - 2 * 2.8 * 0.0254) < 1e-6 and d[1:5] == [None] * 4, d)
        check("no divot when the ball's height isn't known, or it was on a tee the club couldn't come down from", d[5:] == [None] * 2, d[5:])
        check("a divot stays when the club has swung on", got[0]["stays"] == [-1, 0.1, 0.4, 0.4, 0.4], got[0]["stays"])
        check("the replay gets what a divot needs", got[0]["way"][0] is False and got[1]["way"][0] is True and all(isinstance(v, float) for g in got[:2] for v in g["way"][1:]), [g["way"] for g in got])
        check("the replay's face at impact is the pages'", abs(got[1]["face"] - shown["v2_face_deg"]) < 0.3, (got, shown))

print("RESULT:", "FAIL " + "; ".join(FAILED) if FAILED else "all passed")
sys.exit(bool(FAILED))
