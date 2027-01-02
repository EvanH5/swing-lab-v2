#!/usr/bin/env python3
"""Where on the face it hit (swinglab/strike.py), on made-up recordings with a known hit. No project data needed.

    python3 web/test/test_strike.py [-v]

The recordings are a smooth swing plus what strike_model.json says a hit does, with noise: they check the matching, the
marks and the answers, not the model itself (that needs real hits).
"""
import csv
import importlib
import json
import math
import os
import random
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[1] / "logger"))
import project_paths  # noqa: E402

sys.path += [str(project_paths.PROJECT / d) for d in ("tools", "analysis")]     # the scripts the server borrows
TMP = tempfile.TemporaryDirectory(prefix="gpp_strike_")
os.environ.update(GPP_PROJECT=TMP.name, GPP_VAULT=str(Path(TMP.name) / "vault"))
for sub in ("data/raw", "tools", "analysis", "vault"):
    (Path(TMP.name) / sub).mkdir(parents=True, exist_ok=True)
importlib.reload(project_paths)
from swinglab import strike  # noqa: E402

assert str(strike.MARKS).startswith(str(Path(TMP.name).resolve())) or str(strike.MARKS).startswith(TMP.name)      # never the real data
M = strike.model()
IMPACT = 60 / 1.92                                      # ms: the last sample before the contact


def rows(toe=0, high=0, ns=0.4, ms=1.2, seed=1, spin=1.0):
    """120 samples at 1920 Hz, (t_ms, gyro x 3, low-g x 3, high-g x 3) like read_raw_v2's."""
    r, R = random.Random(seed), M["axes_from_sensor"]
    load = M["loads"][min(range(len(M["contact_ms"])), key=lambda i: abs(M["contact_ms"][i] - ms))]
    out = []
    for i in range(120):
        t = i / 1.92
        u, hit = (t - IMPACT) / 10, [0.0] * 6
        j = int((t - IMPACT) / M["step_ms"])
        if 0 <= j < len(load[0]) - 1 and t > IMPACT:
            f = (t - IMPACT) / M["step_ms"] - j
            hit = [ns * sum(k * (x[j][c] * (1 - f) + x[j + 1][c] * f) for k, x in zip((1, toe, high), load)) for c in range(6)]
        w = [spin * v for v in (300 + 80 * u, 1100 - 150 * u, 1500 + 60 * u - 90 * u * u)]
        a = [spin * v for v in (52 - 6 * u * u, 12 + 5 * u, 8 - 3 * u)]
        w = [w[k] + sum(R[c][k] * hit[c] for c in range(3)) + r.gauss(0, 2) for k in range(3)]
        a = [a[k] + sum(R[c][k] * hit[3 + c] for c in range(3)) + r.gauss(0, 0.4) for k in range(3)]
        lim = lambda v, m: max(-m, min(m, v))
        out.append((t, *[lim(v, 4000) for v in w], *[lim(v, 16) for v in a], *[lim(v, 320) for v in a]))
    return out


HEAD = ["swing", "raw_file", "v2_ball", "v2_impact_ms", "v2_head", "v2_motion", "v2_speed_c_mps", "v2_dyn_loft_deg", "v2_attack_deg_experimental"]


class Strike(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """A session: 1 to 6 foam ball hits, 7 a tee, 8 an air swing, 9 another head, 10 off the face."""
        cls.name = "2026-12-23_7iron_01"
        d = Path(TMP.name) / "data" / "raw" / cls.name
        d.mkdir()
        cls.spots = [(-20, 6), (-9, -4), (0, 0), (5, 8), (12, -6), (18, 3), (-4, -12), (0, 0), (0, 0), (48, 0)]
        cls.raw, real = {}, strike.read_raw_v2
        with open(d / "swings.csv", "w", newline="") as f:
            w = csv.DictWriter(f, HEAD)
            w.writeheader()
            for n, (toe, high) in enumerate(cls.spots, 1):
                cls.raw[f"raw_{n:02d}.csv"] = rows(toe, high, *((0.15, 1.5) if n == 7 else (0.4, 1.2)), seed=n)
                (d / f"raw_{n:02d}.csv").write_text("")
                w.writerow(dict(swing=n, raw_file=f"raw_{n:02d}.csv", v2_ball="no" if n == 8 else "yes", v2_impact_ms=IMPACT, v2_head="" if n == 9 else "v2.2",
                                v2_motion="", v2_speed_c_mps=32, v2_dyn_loft_deg=30, v2_attack_deg_experimental=-2))
        strike.read_raw_v2 = lambda p: ({}, cls.raw[Path(p).name])
        cls.addClassCleanup(setattr, strike, "read_raw_v2", real)

    def setUp(self):
        strike.MARKS.unlink(missing_ok=True)

    def ask(self, n):
        return strike.api_strike({}, self.name, str(n))

    def test_spots(self):
        for n, (toe, high) in enumerate(self.spots[:7], 1):
            with self.subTest(swing=n):
                r = self.ask(n)
                self.assertTrue(r["available"], r)
                self.assertAlmostEqual(r["toe"], toe, delta=2.5)
                self.assertAlmostEqual(r["high"], high, delta=2.5)
                self.assertAlmostEqual(r["ns"], 0.15 if n == 7 else 0.4, delta=0.03)
                self.assertEqual(r["what"], "tee" if n == 7 else "foam")
                k = min(range(len(M["contact_ms"])), key=lambda i: abs(M["contact_ms"][i] - (1.5 if n == 7 else 1.2)))
                a, b, c = (t[0] for t in M["turns"][k])
                self.assertAlmostEqual(r["opened"], (0.15 if n == 7 else 0.4) * (a + b * toe + c * high), delta=0.3)
                self.assertFalse(r["checked"])

    def test_past_the_gyros_end(self):
        """A hard toe hit turns the head faster than the gyro reads: the samples at its end only say 'at least'."""
        x = rows(24, 0, 0.55, 1.0)
        self.assertGreater(max(abs(v) for r in x for v in r[1:4]), 3999)
        self.assertAlmostEqual(strike.locate(x, IMPACT)["toe"], 24, delta=5)

    def test_when_it_cant_tell(self):
        for n, why in ((8, "nothing was hit"), (9, "printed v2.2 head"), (10, "anywhere on the face|faster than the sensor")):
            r = self.ask(n)
            self.assertFalse(r["available"])
            self.assertRegex(r["why"], why)
            self.assertNotIn("opened", r)
        self.assertIsNone(self.ask(99))
        self.assertIsNone(strike.api_strike({}, "../etc", "1"))
        x = rows()
        self.assertIn("why", strike.locate(x[:62], IMPACT))              # cut off at the hit
        self.assertIn("missing", strike.locate(x[:55] + x[58:], IMPACT)["why"])
        self.assertIn("why", strike.locate([], IMPACT))

    def test_marks(self):
        """The player says where it really hit: from three on their average miss is taken out of every spot, from five on the ± is theirs."""
        was = {n: self.ask(n) for n in range(1, 7)}
        mark = lambda n, dt, dh: strike.save_mark(dict(session=self.name, swing=n, toe=was[n]["toe"] + dt, high=was[n]["high"] + dh))
        self.assertEqual(mark(1, 4, -2), {"ok": True, "marks": 1})
        mark(2, 6, -2)
        self.assertEqual(self.ask(6)["toe"], was[6]["toe"])
        self.assertEqual(self.ask(1)["mark"], {"toe": round(was[1]["toe"] + 4, 1), "high": round(was[1]["high"] - 2, 1)})
        mark(3, 5, -2)
        r = self.ask(6)
        self.assertAlmostEqual(r["toe"], was[6]["toe"] + 5, delta=0.15)
        self.assertAlmostEqual(r["high"], was[6]["high"] - 2, delta=0.15)
        self.assertEqual((r["marks"], r["checked"], r["pm"]), (3, False, strike.PM))
        mark(4, 4, -1)
        mark(5, 6, -3)
        r = self.ask(6)
        self.assertTrue(r["checked"])
        self.assertAlmostEqual(r["pm"]["toe"], 3.0, delta=0.3)                # sd 1 of five marks: 3.0 x, not 2 x
        mark(5, 5, -2)                                                   # said again: replaced, not added
        self.assertEqual(self.ask(6)["marks"], 5)
        c = strike.correction()                                              # one distance is never tighter than either way alone
        self.assertGreaterEqual(c["within"], max(c["left"].values()))
        self.assertLess(c["within"], 1.5 * max(c["left"].values()))
        self.assertEqual(strike.save_mark(dict(session=self.name, swing=5, remove=True)), {"ok": True, "marks": 4})
        self.assertIsNone(self.ask(5)["mark"])
        self.assertFalse(strike.save_mark(dict(session=self.name, swing=99, toe=0, high=0))["ok"])
        self.assertFalse(strike.save_mark(dict(session=self.name, swing=1, toe=500, high=0))["ok"])
        self.assertFalse(strike.save_mark(dict(session=self.name, swing=1, toe="x", high=0))["ok"])
        self.assertFalse(strike.save_mark(dict(session=self.name, swing=1))["ok"])              # half a request takes nothing away
        self.assertFalse(strike.save_mark(dict(session=self.name, swing=8, toe=0, high=0))["ok"])      # an air swing
        self.assertEqual(self.ask(1)["marks"], 4)

    def test_mark_on_a_hit_it_couldnt_place(self):
        """It counts for that swing, and doesn't move the others."""
        was = {n: self.ask(n) for n in (1, 2, 6)}
        for n in (1, 2):
            strike.save_mark(dict(session=self.name, swing=n, toe=was[n]["toe"], high=was[n]["high"]))
        self.assertEqual(strike.save_mark(dict(session=self.name, swing=10, toe=10, high=0)), {"ok": True, "marks": 2})
        self.assertEqual(self.ask(10)["mark"], {"toe": 10.0, "high": 0.0})
        self.assertEqual(self.ask(6)["toe"], was[6]["toe"])

    def test_shaken_not_hit(self):
        """Ringing without a hit on the face gets no spot."""
        shown = 0
        for seed in range(40):
            r, x = random.Random(seed), rows(ns=0, seed=seed)
            f, ph, amp = ([[g() for _ in range(6)] for g in (lambda: r.uniform(60, 400), lambda: r.uniform(0, 6.28), lambda: r.gauss(0, 1))])
            for i, row in enumerate(x):
                d = row[0] - IMPACT
                if d > 0:
                    e = math.exp(-d / 8) * min(1, d)
                    ring = [amp[k] * (600 if k < 3 else 40) * e * math.sin(6.28 * f[k] * d / 1000 + ph[k]) for k in range(6)]
                    x[i] = (row[0], *[row[1 + k] + ring[k] for k in range(3)], *row[4:7], *[row[7 + k] + ring[3 + k] for k in range(3)])
            p = strike.locate(x, IMPACT)
            shown += "why" not in p and strike.on_face(p)
        self.assertLessEqual(shown, 1)

    def test_turned(self):
        """A hit toward the toe opens the face, one far toward the heel closes it."""
        self.assertGreater(self.ask(6)["opened"], self.ask(3)["opened"] + 0.5)
        self.assertLess(self.ask(1)["opened"], 0.3)
        self.assertAlmostEqual(self.ask(3)["opened"], self.ask(3)["opened_middle"], delta=0.3)
        self.assertLess(strike.locate(rows(-28, 0), IMPACT)["opened"], -0.5)

    def test_model_file(self):
        self.assertEqual(json.loads(strike.MODEL.read_text())["heads"], ["v2.2"])
        self.assertEqual((len(M["loads"]), len(M["loads"][0])), (len(M["contact_ms"]), 3))
        self.assertEqual([len(t) for t in M["turns"]], [3] * len(M["contact_ms"]))


if __name__ == "__main__":
    unittest.main(verbosity=2 if "-v" in sys.argv else 1, argv=[a for a in sys.argv if a != "-v"])
