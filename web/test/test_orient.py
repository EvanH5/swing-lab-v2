#!/usr/bin/env python3
"""web/orient.py (the v2 replay's gyro integration) against rotations with a known answer.

    python3 web/test/test_orient.py [-v]

The endpoint itself (/api/v2orient on simulated v2 swings) is checked in test_redesign_ui.py,
which already builds a throwaway project. Stdlib only.
"""
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import orient  # noqa: E402
import server  # noqa: E402


def qangle(a, b):
    """Angle between two orientations, degrees."""
    d = abs(sum(x * y for x, y in zip(a, b)))
    return 2 * math.acos(min(1.0, d)) * orient.DEG


def rows_still_then_spin(up, w, spin_s, odr=1920, still_s=1.0, after_s=0.0, bias=(0, 0, 0)):
    """Raw rows: still at address (accel = up), a constant rate w (dps) for spin_s, then still again."""
    rows, dt = [], 1000.0 / odr
    n0, n1, n2 = int(still_s * odr), int(spin_s * odr), int(after_s * odr)
    for k in range(n0 + n1 + n2):
        spinning = n0 <= k < n0 + n1
        g = [w[j] + bias[j] for j in range(3)] if spinning else list(bias)
        rows.append([k * dt, *g, *up, 0.0, 0.0, 0.0])
    return rows, n0 * dt


class Orient(unittest.TestCase):
    def test_integrate_known_rotation(self):
        # 90 deg/s for 1 s about each body axis = a 90 deg turn about that axis
        for axis in range(3):
            w = [0.0, 0.0, 0.0]
            w[axis] = 90.0
            q, dt = (1.0, 0.0, 0.0, 0.0), 1 / 1920
            for _ in range(1920):
                q = orient.qintegrate(q, w, dt)
            want = [math.cos(math.pi / 4), 0.0, 0.0, 0.0]
            want[1 + axis] = math.sin(math.pi / 4)
            self.assertLess(qangle(q, want), 0.01, axis)

    def test_body_frame_order(self):
        # body-frame steps compose on the right: x 90 then (new) z 90 = q_x * q_z
        q = (1.0, 0.0, 0.0, 0.0)
        for w in ((90.0, 0.0, 0.0), (0.0, 0.0, 90.0)):
            for _ in range(1000):
                q = orient.qintegrate(q, w, 0.001)
        s = math.sin(math.pi / 4)
        want = orient.qmul((s, s, 0, 0), (s, 0, 0, s))
        self.assertLess(qangle(q, want), 0.01)

    def test_gravity_aligned_start(self):
        up = orient.unit((0.05, 0.65, 0.76))          # an address like the v1 club's (x heel, y up, z face)
        rows, tk = rows_still_then_spin(up, (0.0, 0.0, 0.0), 0.5)
        r = orient.orientation(rows, {"takeaway": tk})
        q0 = r["q"][0]
        world_up = orient.qrotate(q0, up)
        self.assertLess(orient.angle_deg(world_up, (0, 0, 1)), 0.01)
        face_w = orient.qrotate(q0, tuple(r["axes"]["face"]))
        self.assertAlmostEqual(face_w[1], 0.0, places=4)    # the face's level part is world +X
        self.assertGreater(face_w[0], 0)
        shaft_w = orient.qrotate(q0, tuple(r["axes"]["shaft"]))
        self.assertAlmostEqual(math.asin(shaft_w[2]) * orient.DEG, orient.CLUB_LIE_DEG, places=2)   # assumed lie
        self.assertTrue(r["club"]["assumed"])

    def test_mount_from_the_cad(self):
        # a v2.2 head at address (sensor +X down the face, +Y to the toe, +Z into the head): with the CAD's
        # directions the club stands up with its face toward the target; the nominal mount has it backward
        shaft, face, up = (-0.763742, -0.45399, -0.458903), (0.0, 0.0, -1.0), (-0.857167, 0.0, -0.515038)
        rows, tk = rows_still_then_spin(up, (0.0, 0.0, 0.0), 0.5)
        r = orient.orientation(rows, {"takeaway": tk}, mount=(shaft, face))
        self.assertEqual(r["axes"]["source"], "cad")
        s, f = (orient.qrotate(r["q"][0], tuple(r["axes"][k])) for k in ("shaft", "face"))
        self.assertAlmostEqual(math.asin(s[2]) * orient.DEG, 63.0, places=1)      # the lie, from the sensor
        self.assertAlmostEqual(orient.dot(r["axes"]["shaft"], r["axes"]["face"]), 0.0, places=4)
        n = orient.qrotate(r["q"][0], face)                                       # the real face normal
        self.assertAlmostEqual(math.asin(n[2]) * orient.DEG, 31.0, places=1)      # the loft
        self.assertGreater(f[0], 0.8)                                             # toward the target
        self.assertAlmostEqual(s[0], 0.0, places=3)                               # no lean
        self.assertGreater(s[1], 0.4)                                             # the grip on the golfer's side
        self.assertEqual(orient.orientation(rows, {"takeaway": tk})["axes"]["source"], "nominal")
        self.assertEqual(orient.orientation(rows, {"takeaway": tk}, mount=(shaft, face), source="cal")["axes"]["source"], "cal")

    def test_calibrated_mount_from_a_swing_row(self):
        row = {"v2_aligned": "cal"}
        for k, v in (("shaft", (-0.76374, -0.45399, -0.4589)), ("face", (0.0, 0.0349, -0.99939))):
            row.update({f"v2_align_{k}_{a}": str(x) for a, x in zip("xyz", v)})
        self.assertEqual(server.calibrated_mount(row), ((-0.76374, -0.45399, -0.4589), (0.0, 0.0349, -0.99939)))
        self.assertIsNone(server.calibrated_mount(dict(row, v2_aligned="cad")))
        self.assertIsNone(server.calibrated_mount(dict(row, v2_align_face_z="")))       # a sketch before 0.8.0
        self.assertIsNone(server.calibrated_mount(dict(row, v2_align_face_z="0.2")))

    def test_swing_track_and_quality(self):
        up = (0.0, 0.6, 0.8)
        bias = (1.5, -0.7, 0.4)
        # 1 s still, 180 deg/s about the sensor's up-ish axis for 1 s, then 0.6 s still: a 180 deg turn
        rows, tk = rows_still_then_spin(up, (0.0, 180.0, 0.0), 1.0, after_s=0.6, bias=bias)
        fin = rows[int(2.0 * 1920)][0]
        # after the turn the accel reads gravity in the turned body frame
        q_turn = orient.qfrom_rotvec((0.0, math.pi, 0.0))
        up_after = orient.qrotate(orient.qconj(q_turn), up)
        for k in range(int(2.0 * 1920), len(rows)):
            rows[k][4:7] = list(up_after)
        r = orient.orientation(rows, {"takeaway": tk, "finish": fin}, bias=bias)
        self.assertTrue(r["available"])
        ts = r["t_ms"]
        self.assertTrue(all(b > a for a, b in zip(ts, ts[1:])))
        self.assertTrue(all(abs(sum(x * x for x in q) - 1) < 1e-4 for q in r["q"]))
        self.assertLess(abs((ts[1] - ts[0]) - 2.0), 0.6)
        self.assertEqual(r["quality"]["flag"], "good", r["quality"])
        self.assertLess(r["quality"]["finish_err_deg"], 0.5)
        # total turn from the first to the last sample = 180 deg
        self.assertAlmostEqual(qangle(r["q"][0], r["q"][-1]), 180.0, delta=0.5)
        # 60 ms of rows missing in the turn: it still ends 180 deg round, not 11 deg short
        cut = [x for x in rows if not 1200 <= x[0] < 1260]
        r3 = orient.orientation(cut, {"takeaway": tk, "finish": fin}, bias=bias)
        self.assertAlmostEqual(qangle(r3["q"][0], r3["q"][-1]), 180.0, delta=0.5)
        # drift: an unremoved bias of 20 dps on x over the turn shows up in the finish check
        r2 = orient.orientation(rows, {"takeaway": tk, "finish": fin}, bias=(bias[0] - 20, bias[1], bias[2]))
        self.assertGreater(r2["quality"]["finish_err_deg"], 5)


if __name__ == "__main__":
    unittest.main(verbosity=2 if "-v" in sys.argv else 1, argv=[a for a in sys.argv if a != "-v"])
