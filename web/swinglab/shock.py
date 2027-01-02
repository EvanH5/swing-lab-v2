"""Where on the face a REAL hit was, from the 320 g sensor alone.

strike.py matches the gyro as well, which works on simulated hits. In the real hits of 2026-12-30 the gyro read thousands of
deg/s back and forth from the first milliseconds on, for up to 0.2 s. The head did not turn like that: the 320 g sensor
beside it would have felt hundreds of g. So here:

- first_shock() finds the hit: the first step of over 8 g between two readings while the club swings. All 30 hits had it (50 g and up at the most),
  none of 41 swings that hit nothing did (1.3 g at the most).
- match() matches the 4 ms after it to the head on its shaft (shock_model.json, web/tools/shock_model.py): how hard, how far
  toward the toe and up the face, how much the ball dragged along the face, how long it touched.
- place() weighs that together with what 40 marked hits taught (the "marks" in the model, web/tools/shock_marks.py): how the
  spot goes with the jolt summed over its first 6 readings. Together they miss by less than either alone.

How good: scored on hits it was not fitted on, it is typically 6 mm off (median; 8.5 on average, 27 at the worst) on the 20
hits of 2026-12-31 marked from marker prints. Low hits stay the weak spot: 18 mm on average with a print 9 mm or more below
the middle. Only new hits can check it fully; the version before it, tested that way on those 20, was 7.3 / 10.1 / 36.7.
On the 20 hits of 2026-12-30, marked from feel and a faint print: 8.8 / 10.5 / 24.4.
strike.py uses this for every club with an alignment calibration.
"""
import json
import math
from pathlib import Path

from .strike import solve

MODEL = Path(__file__).with_name("shock_model.json")
STEP_G = 8.0                                            # between two readings: a hit
MOVING = 500.0                                          # deg/s just before it: slower is a tap or the club being put down (real hits: 1200 and up)
BOARD_MS = 3.0                                          # a hit the board felt is this close to the time it gave
HIGH_MAX = 318.0                                        # g: at its end the sensor says only "at least"
BEFORE, MATCH = 30, 9                                   # samples: the run-up that is carried on, and what is matched
NOISE, SHARE = 2.0, 0.05                                # g, and a share of the largest reading: what the match may be off by
FACE = (25.0, 20.0)                                     # mm: how far from the middle hits may well be (one standard deviation); wide, so hits near the edge aren't pulled in
DRAG = (0.05, 0.10)                                     # how much the drag up and across the face varies, per push into it
SWING = 1.5                                             # g per ms: the swing's own change
OTHERS = 2.0                                            # mm: what equally good models differ by
SUMMED = 6                                              # readings after the hit that what the marks taught goes by
UNSURE = 7.0                                            # misfit over this: the reading doesn't look like the model. A judgement: no marked hit was over 6.3, and among them a larger misfit meant no larger miss
LIGHTEST = 10.0                                         # g, summed into the face: less is no hit that can be read

_MODEL = {}


def model():
    if not _MODEL:
        _MODEL.update(json.loads(MODEL.read_text(encoding="utf-8")))
    return _MODEL


def first_shock(rows, board_ms=None):
    """Index of the last reading before the hit in read_raw_v2's rows, or None. board_ms: when the board felt it, if it did."""
    found = [i for i, (a, b) in enumerate(zip(rows, rows[1:])) if math.dist(a[7:10], b[7:10]) > STEP_G and math.hypot(*a[1:4]) > MOVING]
    near = [i for i in found if board_ms is not None and abs(rows[i][0] - board_ms) <= BOARD_MS]
    return (near or found or [None])[0]


def turned(shaft, face):
    """Rows that turn a reading into toe, up and out of the face, from the board's alignment calibration (sensor axes)."""
    out = [v / math.sqrt(sum(x * x for x in face)) for v in face]
    along = sum(a * b for a, b in zip(shaft, out))
    flat = [a - along * b for a, b in zip(shaft, out)]  # the shaft as it lies in the face: toward the heel and up
    n = math.sqrt(sum(x * x for x in flat))
    flat = [x / n for x in flat]
    side = [flat[1] * out[2] - flat[2] * out[1], flat[2] * out[0] - flat[0] * out[2], flat[0] * out[1] - flat[1] * out[0]]       # toward the heel
    c, s = LEAN
    return [[-s * f - c * q for f, q in zip(flat, side)], [c * f - s * q for f, q in zip(flat, side)], out]


def _lean():
    lie, loft = math.radians(63), math.radians(31)      # the v2.2 7 iron
    up, heel = math.sin(lie) * math.cos(loft), math.cos(lie)
    n = math.hypot(up, heel)
    return up / n, heel / n


LEAN = _lean()                                          # cos, sin of the shaft's lean toward the heel, seen on the face


def _inverse(A):
    n = len(A)
    cols = [solve(A, [1.0 if i == j else 0.0 for i in range(n)]) for j in range(n)]
    return None if any(c is None for c in cols) else [[cols[j][i] for j in range(n)] for i in range(n)]


def place(rows, shaft, face, at=None):
    """match() weighed with what the marked hits taught; toe_pm, high_pm: what was left on hits kept out of the fitting."""
    r, taught = match(rows, shaft, face, at), model().get("marks")
    if "why" in r or not taught:
        return r
    into, (low, top) = -r["summed"][2], taught["push"]
    if into < LIGHTEST:
        return {"why": "the readings don't look like a hit on the face"}
    size = min(max(into, low), top) / into              # a push the marked hits didn't have is read as the nearest one they had
    r["sure"] = r["sure"] and low / 2 <= into <= top * 1.5         # and far from theirs, nothing says how good the spot is
    felt = [v * size for v in r["summed"]]
    for k, name in enumerate(("toe", "high")):
        r[name] = taught["share"] * r[name] + taught["base"][k] + sum(a * b for a, b in zip(taught["per_g"][k], felt))
        r[name + "_pm"] = taught["pm"][k]
    return r


def match(rows, shaft, face, at=None):
    """-> {toe, high (mm from the middle of the face, + toe and up), toe_pm, high_pm (mm, one standard deviation), ns (N s),
    contact_ms, misfit, sure, summed (g: toe, up, out)}, or {why}. rows: read_raw_v2's; shaft, face: the calibration; at: first_shock's answer."""
    at = first_shock(rows) if at is None else at
    if at is None:
        return {"why": "nothing was hit"}
    if at < BEFORE or at + MATCH > len(rows):
        return {"why": "the recording has no samples around the hit"}
    near = rows[at - BEFORE:at + MATCH]
    gaps = [b[0] - a[0] for a, b in zip(near, near[1:])]
    if max(gaps) > 1.6 * sorted(gaps)[len(gaps) // 2]:
        return {"why": "samples are missing around the hit"}
    m, R, t0 = model(), turned(shaft, face), rows[at][0]
    t = [r[0] - t0 for r in near]
    Y = [[sum(a * b for a, b in zip(axis, r[7:10])) for axis in R] for r in near]
    tb = t[:BEFORE + 1]
    mt, seen = sum(tb) / len(tb), []
    for c in range(3):                                  # what the hit added: beyond the straight line through the run-up
        yb = [y[c] for y in Y[:BEFORE + 1]]
        my = sum(yb) / len(yb)
        slope = sum((a - mt) * (b - my) for a, b in zip(tb, yb)) / sum((a - mt) ** 2 for a in tb)
        seen.append([y[c] - my - slope * (a - mt) for a, y in zip(t[BEFORE:], Y[BEFORE:])])
    t = t[BEFORE:]
    off = math.hypot(NOISE, SHARE * max(abs(v) for ch in seen for v in ch))
    push = max(0.01, -sum(seen[2][:5]) * 0.52e-3)       # N s, roughly: sizes what is likely below
    likely = [4 * push, push * FACE[0], push * FACE[1], push * DRAG[0], push * DRAG[1], SWING, SWING, SWING]
    y = [v / off for k in range(MATCH) for v in (seen[0][k], seen[1][k], seen[2][k])]
    yy, tries = sum(v * v for v in y), []
    for tc, load in zip(m["contact_ms"], m["loads"]):
        last = len(load) - 2
        for step in range(12):
            start, A = -0.4 + 0.08 * step, []
            for k in range(MATCH):
                u = (t[k] - start) / m["step_ms"]
                j = min(last, max(0, int(u)))
                f = u - j
                for c in range(3):
                    v = [p * (1 - f) + q * f for p, q in zip(load[j][c], load[j + 1][c])] if u >= 0 else [0.0] * 5
                    v[0] += m["friction"] * v[3]
                    A.append([x / off for x in v] + [t[k] / off if c == d else 0.0 for d in range(3)])
            N = [[sum(r[a] * r[b] for r in A) + (1 / likely[a] ** 2 if a == b else 0.0) for b in range(8)] for a in range(8)]
            Ay = [sum(r[a] * v for r, v in zip(A, y)) for a in range(8)]
            x = solve(N, Ay)
            if x is None or x[0] <= 0:
                continue
            inv = _inverse(N)
            miss = max(0.0, yy - sum(a * b for a, b in zip(Ay, x)))
            # how well this start and contact time fit; exact fits don't count for more just by being narrow
            det = _logdet(N)
            tries.append((-15.5 * math.log(4 + miss) - 0.5 * det, x, tc, miss, inv))
    if not tries:
        return {"why": "the readings don't look like a hit on the face"}
    top = max(q[0] for q in tries)
    weigh = [math.exp(q[0] - top) for q in tries]
    total = sum(weigh)
    mean = lambda f: sum(w * f(q) for w, q in zip(weigh, tries)) / total
    toe, high, misfit = mean(lambda q: q[1][1] / q[1][0]), mean(lambda q: q[1][2] / q[1][0]), mean(lambda q: q[3]) / 22
    pm = [math.sqrt(mean(lambda q: max(1.0, (q[3] + 4) / 31) * q[4][i][i] / q[1][0] ** 2 + (q[1][i] / q[1][0] - v) ** 2) + OTHERS ** 2)
          for i, v in ((1, toe), (2, high))]
    return {"toe": toe, "high": high, "toe_pm": pm[0], "high_pm": pm[1], "ns": mean(lambda q: q[1][0]), "contact_ms": mean(lambda q: q[2]),
            "misfit": misfit, "summed": [sum(ch[:SUMMED]) for ch in seen], "sure": misfit <= UNSURE and max(abs(v) for r in near[BEFORE:] for v in r[7:10]) < HIGH_MAX}


def _logdet(A):
    M, s = [r[:] for r in A], 0.0
    for i in range(len(M)):                             # symmetric and positive: no pivots needed
        s += math.log(M[i][i])
        for r in range(i + 1, len(M)):
            f = M[r][i] / M[i][i]
            for c in range(i, len(M)):
                M[r][c] -= f * M[i][c]
    return s
