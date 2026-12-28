#!/usr/bin/env python3
"""How the printed v2.2 head answers a hit: writes web/swinglab/strike_model.json, which swinglab/strike.py uses to work
out where on the face the ball or the tee was met.

    python3 web/tools/strike_model.py            needs numpy and scipy, and the project folder's hardware/cad

1. Weight, balance and resistance to twisting of head B, from its STLs (PLA, solid) and the weights of the parts inside
   (hardware/cad/v2.2 mockup/scripts/export_all.py).
2. That head on a steel iron shaft (24 beam elements: bending both ways, twisting, stretching) with the hands at the
   other end. The shaft is assumed: 0.85 m from head to hands, 112 g, 9.4 to 15.2 mm across.
3. What the sensor then reads for 1 N s on the middle of the face, and for each mm toward the toe or up the face, for
   eight contact times, through the sensor's own filters (gyro 491 Hz, ST AN6119 table 24; high-g half its rate, assumed).
   And how far the same hits turn the face while the ball is still on it.

Run it again when the head's shape or weight changes. SIMULATED: no real hit has checked it yet.
"""
import json
import struct
import sys
from pathlib import Path

import numpy as np
from scipy.linalg import eigh
from scipy.signal import butter, lfilter

WEB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WEB.parent / "logger"))
from project_paths import PROJECT  # noqa: E402

CAD = PROJECT / "hardware" / "cad" / "v2.2 mockup"
OUT = WEB / "swinglab" / "strike_model.json"
STLS = ("head_7iron_v2.2_B.stl", "hosel_7iron_v2.2_B.stl", "cover_7iron_v2.2.stl")
PLA = 1240.0                                            # kg/m3
# the parts inside: kg, middle (u, v, w in mm: along the face from the heel, up the face, out of the face), size in m
PARTS = [(.003, (45.7, 19.9, -4.5), (.0308, .0183, .0026)), (.006, (46, 21, -12), (.026, .0198, .0057)),
         (.003, (71, 21, -5), (.021, .0178, .004)), (.0057, (45, 30, -6), (.04, .004, .004))]
CONTACT_S = (.0006, .0008, .001, .00125, .0015, .0018, .0022, .0027)
RUB = 0.12                                              # force up the face for each unit of force into it, at an iron's loft
STEP, DT, SPAN = 1e-4, 1e-5, .0055                      # s: between the numbers written, of the sums, how long after the hit

pose = json.loads((CAD / "sensor_pose_v2.2.json").read_text(encoding="utf-8"))
AXIS = np.array(pose["shaft_axis_dir"])
FOOT, FACE, CHIP = (np.array(pose[k]) / 1000 for k in ("shaft_axis_point", "face_centre", "chip_centre"))
L = np.radians(pose["loft_deg"])
TOE, UP, OUTW = np.array([1., 0, 0]), np.array([0, -np.sin(L), np.cos(L)]), np.array([0, np.cos(L), np.sin(L)])
FRAME = np.stack([TOE, UP, OUTW])                       # head axes -> toe, up the face, out of the face


def solid(path):
    """Mass, middle and second moments (about the head's origin) of a closed STL, SI."""
    b = path.read_bytes()
    n = struct.unpack("<I", b[80:84])[0]
    t = np.frombuffer(b[84:84 + 50 * n], dtype=[("n", "<3f4"), ("v", "<9f4"), ("x", "<u2")])["v"].reshape(-1, 3, 3).astype(float) / 1000
    v = np.einsum("ij,ij->i", t[:, 0], np.cross(t[:, 1], t[:, 2])) / 6
    s = t.sum(1)
    second = (sum(np.einsum("i,ij,ik->jk", v, t[:, k], t[:, k]) for k in range(3)) + np.einsum("i,ij,ik->jk", v, s, s)) / 20
    return v.sum() * PLA, (s / 4 * v[:, None]).sum(0) / v.sum(), second * PLA


def head():
    """(mass, balance point, inertia about it) in head axes."""
    def block(m, uvw, size):
        c = (np.array(uvw) / 1000) @ FRAME
        return m, c, FRAME.T @ np.diag(np.array(size) ** 2 / 12 * m) @ FRAME + m * np.outer(c, c)
    ps = [solid(CAD / f) for f in STLS] + [block(*p) for p in PARTS]
    m = sum(p[0] for p in ps)
    c = sum(p[0] * p[1] for p in ps) / m
    second = sum(p[2] for p in ps) - m * np.outer(c, c)
    return m, c, np.trace(second) * np.eye(3) - second


def skew(r):
    return np.array([[0, -r[2], r[1]], [r[2], 0, -r[0]], [-r[1], r[0], 0]])


class Club:
    """The head on its shaft, free to move; hit() gives what one hit adds at the sensor."""

    def __init__(self, body, length=.85, shaft_kg=.112, stiff=1.0, n=24):
        m, c, inertia = body
        self.end = FOOT + AXIS * .045                   # where the shaft comes out of the hosel
        r, le = skew(c - self.end), length / n
        K, M = np.zeros((2, (n + 1) * 6, (n + 1) * 6))
        e2 = np.cross(AXIS, TOE)
        e2 /= np.linalg.norm(e2)
        turn = np.kron(np.eye(4), np.stack([AXIS, e2, np.cross(AXIS, e2)]))
        od, wall, rho = np.linspace(.0094, .0152, n), np.linspace(.0006, .0003, n), 7850
        wall = wall * shaft_kg / (rho * (np.pi * od * wall).sum() * le)
        flip = np.diag([1, -1, 1, -1.])
        pair = np.array([[1, -1], [-1, 1]])
        for i in range(n):
            a = np.pi * od[i] * wall[i]
            j, mu = a * od[i] ** 2 / 8, rho * a * le
            k, q = np.zeros((2, 12, 12))
            k[np.ix_([0, 6], [0, 6])] = 200e9 * stiff * a / le * pair
            k[np.ix_([3, 9], [3, 9])] = 77e9 * stiff * 2 * j / le * pair
            q[np.ix_([0, 6], [0, 6])] = mu / 6 * np.array([[2, 1], [1, 2]])
            q[np.ix_([3, 9], [3, 9])] = rho * 2 * j * le / 6 * np.array([[2, 1], [1, 2]])
            bend = 200e9 * stiff * j / le ** 3 * np.array([[12, 6 * le, -12, 6 * le], [6 * le, 4 * le ** 2, -6 * le, 2 * le ** 2],
                                                         [-12, -6 * le, 12, -6 * le], [6 * le, 2 * le ** 2, -6 * le, 4 * le ** 2]])
            mass = mu / 420 * np.array([[156, 22 * le, 54, -13 * le], [22 * le, 4 * le ** 2, 13 * le, -3 * le ** 2],
                                        [54, 13 * le, 156, -22 * le], [-13 * le, -3 * le ** 2, -22 * le, 4 * le ** 2]])
            for ix, f in (([1, 5, 7, 11], np.eye(4)), ([2, 4, 8, 10], flip)):
                k[np.ix_(ix, ix)] += f @ bend @ f
                q[np.ix_(ix, ix)] += f @ mass @ f
            s = slice(6 * i, 6 * i + 12)
            K[s, s] += turn.T @ k @ turn
            M[s, s] += turn.T @ q @ turn
        M[:6, :6] += np.block([[m * np.eye(3), -m * r], [m * r, inertia - m * r @ r]])
        M[-6:, -6:] += np.diag([.6] * 3 + [.002] * 3)  # the hands
        w2, self.modes = eigh(K, M)
        self.w = np.sqrt(np.maximum(w2, 0))

    def hit(self, p, force, damping=.02):
        """force (steps of DT, 3) on the head at p -> turning rate (rad/s) and acceleration at the sensor (m/s2), head axes."""
        load = np.hstack([force, np.cross(p - self.end, force)]) @ self.modes[:6]
        w, arm = self.w, CHIP - self.end
        x, v, rate, acc = np.zeros(len(w)), np.zeros(len(w)), [], []
        soft = (w < 2 * np.pi * 4000) / (1 + (w * DT) ** 2 / 4 + damping * w * DT)
        for f in load:
            a = (f - 2 * damping * w * v - w * w * x) * soft
            v = v + a * DT
            x = x + v * DT
            tv, ta = self.modes[:6] @ v, self.modes[:6] @ a
            rate.append(tv[3:])
            acc.append(ta[:3] + np.cross(ta[3:], arm))
        return np.array(rate), np.array(acc)


def low_pass(x, hz):
    b, a = butter(2, hz * 2 * DT)
    return lfilter(b, a, x, axis=0)


def main():
    m, c, inertia = body = head()
    club, t, every = Club(body), np.arange(0, SPAN + STEP / 2, DT), round(STEP / DT)
    off = FRAME @ (c - FACE) * 1000
    spread = np.sqrt(np.diag(FRAME @ inertia @ FRAME.T) / m) * 1000
    push = -(OUTW + RUB * UP)
    loads, turns = [], []
    for tc in CONTACT_S:
        y = np.sin(np.pi * np.clip(t / tc, 0, 1))
        y /= y.sum() * DT
        seen, turn = [], []
        for p in (FACE, FACE + TOE / 1000, FACE + UP / 1000):
            w, a = club.hit(p, push[None] * y[:, None])
            turn.append((np.degrees(w[:round(tc / DT)]).sum(0) * DT) @ FRAME.T)
            seen.append(np.hstack([low_pass(np.degrees(w), 491) @ FRAME.T, low_pass(a / 9.80665, 960) @ FRAME.T])[::every])
        loads.append([[[float(f"{v:.4g}") for v in row] for row in x] for x in (seen[0], seen[1] - seen[0], seen[2] - seen[0])])
        turns.append([[float(f"{v:.4g}") for v in (-x[1], x[0])] for x in (turn[0], turn[1] - turn[0], turn[2] - turn[0])])
    out = {"note": "Written by web/tools/strike_model.py; don't edit by hand. Simulated, not measured.", "heads": ["v2.2"],
           "head": {"kg": round(m, 4), "balance_mm": {"toe": round(off[0], 1), "high": round(off[1], 1), "out": round(off[2], 1)},
                    "gyration_mm": {"toe": round(spread[0], 1), "up": round(spread[1], 1), "out": round(spread[2], 1)}},
           "axes_from_sensor": (FRAME @ np.array(pose["rotation_head_from_sensor"])).round(6).tolist(),
           "step_ms": STEP * 1000, "contact_ms": [round(x * 1000, 2) for x in CONTACT_S],
           "cols": ["rate about toe, up, out (deg/s)", "acceleration along toe, up, out (g)"],
           "per": ["N s on the middle of the face", "N s mm toward the toe", "N s mm up the face"], "loads": loads,
           "turned": "deg the face opens and gains loft while the ball is on it", "turns": turns}
    OUT.write_text(json.dumps(out, separators=(",", ":")) + "\n", encoding="utf-8")
    print(OUT, f"{OUT.stat().st_size / 1000:.0f} kB", json.dumps(out["head"]))


if __name__ == "__main__":
    main()
