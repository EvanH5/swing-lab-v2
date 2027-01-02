"""How a swing probably went on after a hit: an estimate for the replay's picture. No number may come from it.

Two parts. The first 60 ms, where a pull across the ball shows, are the club's own: it starts with the speed and direction measured at
the hit and adds up the 320 g sensor, which a hit doesn't upset for long. With the gyro hidden in swings without a hit, the direction
seen from above came back within 0.2 deg (one standard deviation) 20 ms after the ball and 1 deg after 40 ms. Whether it holds through
a real hit nobody has checked. From there to 140 ms it goes over into the golfer's usual way round, and stays on it.

A hit shakes the gyro for 16 to 205 ms (25 hits of 2026-12-30), and then it reads right again. after() fills that gap with what the
golfer's swings without a hit did there: six shapes of the turning, of the 320 g sensor and of the hands' way, learnt from 30 of them
(after_model.json, web/tools/after_model.py), fitted to the swing before the hit, to the gyro once it is calm and to the 320 g sensor,
which settles within a few ms. With the same stretch hidden in swings without a hit, the clubhead came back 2 cm off 60 ms after
the ball, 4 cm after 100 and 15 cm at the end on average, 36 cm at worst. What a real hit does to the club is not in there: it slows and twists it.

One golfer, one club: only for the head it was learnt on and a right-hander.
"""
import json
import math
from pathlib import Path

import orient

from .swingpath import G as G0, HG_OFFSET, HG_SCALE, SENSOR_TO_FACE

MODEL = Path(__file__).with_name("after_model.json")
FROM, STEP, N = -40.0, 5.0, 65                             # ms from contact: the grid of the model
UNTIL = 250.0                                              # ms after contact: no further than this
TURN, FORCE, PLACE = 400.0, 12.0, 0.5                     # deg/s, g and m that count as 1 in the model
HANDS = 0.88                                               # m up the shaft from the middle of the face
CALM = 60.0                                                # deg/s between two readings: the gyro still shakes
SPREAD = 1.0                                               # how tightly the shapes are held to the swings they came from
OWN = (60.0, 140.0)                                        # ms after the hit: the head's own way until here, the usual one from here
ODD = 9.0                                                  # a shape this many times its usual size: not a swing like those
_MODEL = []


def grid(rows, bias, contact):
    """[turn x y z, force x y z] per grid step, means of 5 ms, or None where there are no readings."""
    sums = [[0] + [0.0] * 6 for _ in range(N)]
    for r in rows:
        i = round((r[0] - contact - FROM) / STEP)
        if 0 <= i < N:
            s = sums[i]
            s[0] += 1
            for k in range(3):
                s[1 + k] += r[1 + k] - bias[k]
                s[4 + k] += r[7 + k]
    return [[v / s[0] / (TURN if k < 3 else FORCE) for k, v in enumerate(s[1:])] if s[0] >= 2 else None for s in sums]


def hands(o, contact):
    """[x y z] of the hands per grid step from a track with head_at (orientation() and _move()), None outside it."""
    T, out, j = o["t_ms"], [], 0
    for i in range(N):
        t = contact + FROM + i * STEP
        if not T[0] <= t <= T[-1] + 0.01:
            out.append(None)
            continue
        while j < len(T) - 2 and T[j + 1] < t:
            j += 1
        u = max(0.0, min(1.0, (t - T[j]) / (T[j + 1] - T[j])))
        a, b = (_hands(o, k) for k in (j, j + 1))
        out.append([(a[k] + (b[k] - a[k]) * u) / PLACE for k in range(3)])
    return out


def _hands(o, i):
    s = orient.qrotate(o["q"][i], o["axes"]["shaft"])
    return [o["head_at"][i][k] + HANDS * s[k] for k in range(3)]


def _solve(A, y):
    """A x = y, A symmetric and positive."""
    n = len(y)
    M = [row[:] + [v] for row, v in zip(A, y)]
    for i in range(n):
        for j in range(i + 1, n):
            f = M[j][i] / M[i][i]
            for k in range(i, n + 1):
                M[j][k] -= f * M[i][k]
    x = [0.0] * n
    for i in reversed(range(n)):
        x[i] = (M[i][n] - sum(M[i][k] * x[k] for k in range(i + 1, n))) / M[i][i]
    return x


def fill(model, seen):
    """The most likely grid (N rows of 9), from seen: {(row, column): (value, how far to trust it)}. None: a swing unlike the model's."""
    mean, shapes, q = model["mean"], model["shapes"], len(model["shapes"])
    A, y = [[SPREAD * (i == j) for j in range(q)] for i in range(q)], [0.0] * q
    for (i, k), (v, sd) in seen.items():
        c = i * 9 + k
        b, w = [s[c] for s in shapes], 1 / (sd * sd + model["rest"])
        for m in range(q):
            y[m] += b[m] * w * (v - mean[c])
            for n in range(q):
                A[m][n] += b[m] * w * b[n]
    z = _solve(A, y)
    if max(map(abs, z)) > ODD:
        return None
    return [[mean[i * 9 + k] + sum(a * s[i * 9 + k] for a, s in zip(z, shapes)) for k in range(9)] for i in range(N)]


def _at(F, t, k):
    u = max(0.0, min(N - 1.001, (t - FROM) / STEP))
    i = int(u)
    return F[i][k] + (F[i + 1][k] - F[i][k]) * (u - i)


def known(G, H, calm):
    """What may be believed of a swing with a hit: {(row, column): (value, sd)}. calm: ms after the hit when the gyro is right again."""
    seen = {}
    for i in range(N):
        t = FROM + i * STEP
        if G[i] and not -2 < t < calm + 3:
            for k in range(3):
                seen[i, k] = (G[i][k], 0.15 if t < 0 else 0.0)        # the ball changed the swing: what came before says less
        if G[i] and not -3 < t < 8:
            for k in range(3, 6):
                seen[i, k] = (G[i][k], 0.05 if -2 < t < calm + 3 else 0.0)
        if H[i] and t <= 0:
            for k in range(3):
                seen[i, 6 + k] = (H[i][k], 0.02)
    return seen


def _model():
    if not _MODEL:
        try:
            m = json.loads(MODEL.read_text(encoding="utf-8"))
            ok = m["head"] and m["rest"] > 0 and m["shapes"] and all(len(s) == 9 * N for s in (m["mean"], *m["shapes"]))
        except (OSError, ValueError, KeyError, TypeError):
            ok = False
        _MODEL.append(m if ok else None)
    return _MODEL[0]


def _rest(o, rows):
    """At address: (g the 16 g sensor reads, what the 320 g sensor reads more than it)."""
    still = [r for r in rows if o["address_ms"][0] <= r[0] < o["address_ms"][1]]
    m = [sum(r[k] for r in still) / len(still) for k in range(4, 10)]
    return math.sqrt(sum(v * v for v in m[:3])), [m[3 + k] - m[k] for k in range(3)]


def after(o, path, rows, bias, head, calm=None):
    """The track o (with head_at, ending at a hit) carried on: {t_ms, q, head_at} like o's own, or None. path: swing_path()'s answer; rows: the whole recording."""
    model = _model()
    if not model or head != model["head"] or not o.get("head_at") or not rows or orient.qrotate(o["q"][0], o["axes"]["shaft"])[1] <= 0:
        return None
    contact = o["t_ms"][-1]
    g, more = _rest(o, rows)
    late = [r for r in rows if contact - 45 <= r[0] <= contact + UNTIL + 35]
    if not late or late[-1][0] < contact + 60 or max(b[0] - a[0] for a, b in zip(late, late[1:])) > 3:
        return None                                          # too short, or samples are missing
    if calm is None:
        shook = [b[0] for a, b in zip(late, late[1:]) if b[0] > contact and math.dist(a[1:4], b[1:4]) > CALM]
        calm = shook[-1] - contact + 4 if shook else 0.0
    if calm > min(UNTIL, late[-1][0] - contact) - 10:
        return None                                          # it never calms down: nothing to tie the end to
    F = fill(model, known(grid(late, bias, contact), hands(o, contact), calm))
    if not F:
        return None
    turn = [(r[0] - contact, [r[1 + k] - bias[k] for k in range(3)], [((r[7 + k] - more[k]) * HG_SCALE - HG_OFFSET[k]) / g for k in range(3)]) for r in late]

    def mean(a, b):
        w = [v for t, v, _ in turn if a <= t < b]
        return [sum(v[k] for v in w) / len(w) for k in range(3)]
    # where the filled turning doesn't meet the gyro's at either end, the difference fades into the gap
    before, then = mean(-4, 0.01), mean(calm, calm + 4)
    before, then = [v - _at(F, -2, k) * TURN for k, v in enumerate(before)], [v - _at(F, calm + 2, k) * TURN for k, v in enumerate(then)]
    shaft, q, last = o["axes"]["shaft"], tuple(o["q"][-1]), None
    start = [v - _at(F, 0, 6 + k) * PLACE for k, v in enumerate(_hands(o, len(o["t_ms"]) - 1))]
    way, down, fast = math.radians(path["path_deg"] + path["lean_off_deg"]), math.radians(path["descent_deg"]), path["speed_mph"] / 2.2369363
    v = [fast * math.cos(down) * math.cos(way), -fast * math.cos(down) * math.sin(way), -fast * math.sin(down)]        # of the middle of the face
    p, pull = list(o["head_at"][-1]), None
    out, due = {"t_ms": [], "q": [], "head_at": []}, 2.0
    for t, w, f in turn:
        if t < -0.01:                                        # contact is rounded to 0.01 ms
            continue
        if t > UNTIL:
            break
        if t < calm:
            u = t / calm
            w = [_at(F, t, k) * TURN + before[k] * math.exp(-t / 8) + then[k] * u * u * (3 - 2 * u) for k in range(3)]
        if last:
            q = orient.qintegrate(q, [(a + b) / 2 for a, b in zip(w, last[1])], (t - last[0]) / 1000)
        # the sensor's own speed from its forces, and round it the face
        f = [(x - (k == 2)) * G0 for k, x in enumerate(orient.qrotate(q, f))]
        lever = orient.qrotate(q, orient.cross([math.radians(x) for x in w], SENSOR_TO_FACE))
        if pull is None:
            v = [a - b for a, b in zip(v, lever)]
        else:
            dt = (t - last[0]) / 1000
            v = [a + (b + c) / 2 * dt for a, b, c in zip(v, f, pull)]
        face = [a + b for a, b in zip(v, lever)]
        if last:
            p = [a + (b + c) / 2 * dt for a, b, c in zip(p, face, was)]
        pull, was, last = f, face, (t, w)
        if t >= due:
            due += 2
            s, e = orient.qrotate(q, shaft), math.exp(-t / 60)
            u = max(0.0, min(1.0, (t - OWN[0]) / (OWN[1] - OWN[0])))
            u = u * u * (3 - 2 * u)
            out["t_ms"].append(round(contact + t, 2))
            out["q"].append([round(v, 5) for v in q])
            out["head_at"].append([round(p[k] * (1 - u) + (_at(F, t, 6 + k) * PLACE + start[k] * e - HANDS * s[k]) * u, 4) for k in range(3)])
    return out if len(out["t_ms"]) > 10 else None
