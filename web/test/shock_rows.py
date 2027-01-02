"""Made-up readings of a hit with a known spot, for test_shock.py and the phone app's cases (app/swing_lab_app/tool/strike_cases.py)."""
import random

from swinglab import shock

SHAFT, FACE = (-0.76714, -0.43283, -0.47345), (0.00574, 0.04446, -0.99899)      # the club's own calibration, 2026-12-29


def made_up(toe, high, ns=0.2, contact=4, start=0.2, drag=0.0, noise=1.0, seed=1, n=80):
    """read_raw_v2-like rows of a swing with one hit after row 40 (ns = 0: no hit)."""
    rnd, m, R, dt = random.Random(seed), shock.model(), shock.turned(SHAFT, FACE), 0.5175
    x = [ns, ns * toe, ns * high, ns * (m["friction"] + drag), 0.0]
    rows = []
    for i in range(n):
        t = (i - 40) * dt
        v = [-35 - 0.1 * t, 62 - 0.2 * t, 31 - 0.1 * t]
        u = (t - start) / m["step_ms"]
        if 0 <= u < len(m["loads"][contact]) - 1:
            j = int(u)
            a, b = m["loads"][contact][j], m["loads"][contact][j + 1]
            v = [v[c] + sum(p * (q * (1 - u + j) + r * (u - j)) for p, q, r in zip(x, a[c], b[c])) for c in range(3)]
        v = [y + rnd.gauss(0, noise) for y in v]
        rows.append([100 + i * dt, 1700, 0, 0, 0, 0, 0] + [sum(R[k][s] * v[k] for k in range(3)) for s in range(3)])
    return rows
