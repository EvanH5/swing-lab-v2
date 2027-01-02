#!/usr/bin/env python3
"""The shot from a slow-motion clip (swinglab/shotvideo.py and static/video/shottrack.js), on made-up places and a drawn clip.
No project data needed.

    python3 web/test/test_shotvideo.py [-v]

How good the numbers are on whole made-up clips is web/tools/shot_check.py's job (minutes); this checks that the sums, the
files and the ball finder do what they say.
"""
import importlib
import json
import math
import os
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[1] / "logger"))
import project_paths  # noqa: E402

sys.path += [str(project_paths.PROJECT / d) for d in ("tools", "analysis")]     # the scripts the server borrows
TMP = tempfile.TemporaryDirectory(prefix="gpp_shot_")
ROOT = Path(TMP.name).resolve()
os.environ.update(GPP_PROJECT=str(ROOT), GPP_VAULT=str(ROOT / "vault"))
for sub in ("data/raw/2026-01-01_7iron_01", "data/video/2026-01-01_7iron_01", "tools", "analysis", "vault"):
    (ROOT / sub).mkdir(parents=True, exist_ok=True)
importlib.reload(project_paths)
from swinglab import clips, media, shotvideo as sv  # noqa: E402

assert str(sv.VIDEO.resolve()).startswith(str(ROOT))                             # never the real data
SES = "2026-01-01_7iron_01"
MPH = sv.MPH


def seen(view, speed, launch, start, drag=.0047, w=1920, h=1080, noise=.3, side=1, seed=3, turn=0):
    """The places a perfect ball finder would give for this shot (m/s, deg), row by row readout included."""
    r, f = random.Random(seed), sv.FOCAL * max(w, h)
    far = 2.8
    rest = (w * (.3 if side > 0 else .7), h * .7) if view == "face-on" else (w * .5, h * .7)
    cam = sv.Camera(view, w, h, rest, f, far, .5, 0, 0, side)
    a, b = math.radians(launch), math.radians(start)
    along = lambda x, y: 1 - x / w if turn == 90 else y / h
    out = []
    for i in range(1, 14):
        t = i / 240 + .001
        for _ in range(4):                                   # when its row was read depends on where it is
            go = math.log1p(drag * speed * t) / drag
            x, y, _s = cam.see((math.cos(a) * math.cos(b) * go, -math.cos(a) * math.sin(b) * go, math.sin(a) * go - sv.G * t * t / 2))
            t = i / 240 + .001 + (along(x, y) - along(*rest)) * sv.READOUT
        if 0 < x < w and 0 < y < h:
            out.append([1000 * (i / 240 + .001) + 500, x - .5 + r.gauss(0, noise), y - .5 + r.gauss(0, noise)])
    return {"view": view, "w": w, "h": h, "turn": turn, "rest": {"x": rest[0] - .5, "y": rest[1] - .5, "r": f * sv.BALL_R / far, "sure": 1}, "t0": 500.5, "ball": out, "head": []}


def movie(a, b, c, d):
    """A .mov with nothing but a video track header turned by the matrix a b c d."""
    box = lambda t, body: struct.pack(">I", 8 + len(body)) + t + body
    fx = lambda v: struct.pack(">i", v * 65536)
    tkhd = box(b"tkhd", bytes(40) + fx(a) + fx(b) + bytes(4) + fx(c) + fx(d) + bytes(4) + bytes(8) + struct.pack(">i", 1 << 30) + bytes(8))
    hdlr = box(b"hdlr", bytes(8) + b"vide" + bytes(13))
    return box(b"ftyp", b"qt  " + bytes(4)) + box(b"moov", box(b"trak", tkhd + box(b"mdia", hdlr)))


class Sums(unittest.TestCase):
    def near(self, got, want, by, what):
        self.assertLessEqual(abs(got - want), by, f"{what}: {got:.2f}, should be {want:.2f}")

    def test_face_on_gives_speed_and_launch(self):
        for speed, launch, side in ((24, 21, 1), (48, 17, 1), (35, 25, -1)):
            b = sv.solve(seen("face-on", speed, launch, 0, side=side))["ball"]
            self.near(b["speed"] * MPH, speed * MPH, 2.5, "ball speed")
            self.near(b["launch"], launch, 1.2, "launch")
            self.assertLess(b["pm"]["speed"] * MPH, 6)

    def test_behind_gives_the_start_direction_right_is_plus(self):
        for start in (-6, 0, 5):
            b = sv.solve(seen("behind", 32, 20, start))["ball"]
            self.near(b["start"], start, 1.5, "start")
            self.assertGreater(b["pm"]["start"], .5)

    def test_a_phone_held_upright(self):
        t = seen("face-on", 45, 20, 0, w=1080, h=1920, turn=90, noise=.1)
        good, bad = (sv.solve(dict(t, turn=a))["ball"]["speed"] * MPH for a in (90, 0))
        self.near(good, 45 * MPH, 2.5, "ball speed")
        self.assertGreater(abs(bad - 45 * MPH), abs(good - 45 * MPH))              # the rows' direction matters

    def test_the_wrong_view_is_refused(self):
        self.assertIn("why", sv.solve(dict(seen("face-on", 40, 18, 0), view="behind")))

    def strike(self, toe, high, felt=None):
        """Straight at the target at 30 m/s, a face square to it that stands up: toward the golfer is the heel."""
        track, f, w, h, far = seen("behind", 38, 20, 0), sv.FOCAL * 1920, 1920, 1080, 2.8
        rest, r = (w * .5, h * .7), random.Random(5)
        cam = sv.Camera("behind", w, h, rest, f, far, .5, 0, 0)
        for i in range(-7, 1):
            ms = 1000 * i / 240 - 1
            y = 0
            for _ in range(4):
                at = ms / 1000 + ((y or rest[1]) - rest[1]) / h * sv.READOUT
                x, y, _s = cam.see((-sv.BALL_R + 30 * at, toe / 1000, -high / 1000))
            track["head"].append([500 + ms, x - .5 + r.gauss(0, .5), y - .5 + r.gauss(0, .5)])
        lie = math.radians(63)
        motion = {"t": [-60, 0], "q": [(1, 0, 0, 0)] * 2, "bend": [[0, 0, 0]] * 2, "shaft": (0, math.cos(lie), math.sin(lie)), "square": (1, 0, 0), "normal": (1, 0, 0)}
        return sv.solve(track, motion, {"speed": 30, "path": 0, "attack": 0}, "real", felt)

    def test_strike_spot_toe_heel_high_low(self):
        for toe, high in ((14, 0), (-12, 5), (0, -8)):
            r = self.strike(toe, high)
            self.near(r["strike"]["toe"], toe, 5, "toe")
            self.near(r["strike"]["high"], high, 12, "high")
            self.near(r["club"]["speed"], 30, 2, "club speed")
        a, b = self.strike(10, 0), self.strike(10, 0, {"toe": 10, "high": 0, "sd": 4.5})
        self.assertLess(b["strike"]["pm"]["toe"], a["strike"]["pm"]["toe"])

    def test_a_foam_ball_slows_down(self):
        t = seen("face-on", 25, 20, 0, drag=.045)
        self.near(sv.solve(t, kind="foam")["ball"]["speed"] * MPH, 25 * MPH, 2.5, "ball speed")

    def test_one_stray_place_does_not_spoil_it(self):
        t = seen("face-on", 40, 18, 0)
        t["ball"][3][2] += 60
        self.near(sv.solve(t)["ball"]["launch"], 18, 1.5, "launch")

    def test_nonsense_says_why(self):
        r = random.Random(1)
        t = seen("face-on", 40, 18, 0)
        t["ball"] = [[p[0], r.uniform(0, 1900), r.uniform(0, 1000)] for p in t["ball"]]
        self.assertIn("why", sv.solve(t))
        t["ball"] = t["ball"][:2]
        self.assertIn("why", sv.solve(t))


class Files(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(sv.SHOTS, ignore_errors=True)
        sv.SHOTS.mkdir(parents=True)
        self.clip = sv.SHOTS / "2026-01-01_01.mov"
        self.clip.write_bytes(movie(1, 0, 0, 1))
        self.rel = "data/video/shots/2026-01-01_01.mov"

    def save(self, **k):
        t = seen("face-on", 40, 18, 0)
        return sv.save_shot({"video": self.rel, "view": "face-on", "kind": "real", "track": {a: t[a] for a in ("w", "h", "rest", "t0", "ball", "head")}, **k})

    def test_how_the_picture_is_turned(self):
        for m, deg in (((1, 0, 0, 1), 0), ((0, 1, -1, 0), 90), ((-1, 0, 0, -1), 180), ((0, -1, 1, 0), 270)):
            self.clip.write_bytes(movie(*m))
            self.assertEqual(media.rotation(self.clip), deg)

    def test_kept_next_to_the_clip_and_listed(self):
        self.assertEqual(sv.api_shots({})["loose"], [self.rel])
        r = self.save(fps=120)
        self.assertTrue(r["ok"], r)
        self.assertTrue((sv.SHOTS / "2026-01-01_01.mov.shot.json").is_file())
        got = sv.api_shot({"video": [self.rel]})
        self.assertAlmostEqual(got["saved"]["result"]["ball"]["speed"], 40, delta=1.2)
        self.assertEqual((got["club"], got["saved"]["fps"]), (None, 120))
        self.assertIn("ball", got["saved"]["at"])
        lst = sv.api_shots({})
        self.assertEqual(([d["video"] for d in lst["shots"]], lst["loose"]), ([self.rel], []))

    def test_launch_monitor_numbers_stay_when_it_is_worked_out_again(self):
        self.assertFalse(sv.save_ref({"video": self.rel, "speed": 90})["ok"])
        self.save()
        self.assertEqual(sv.save_ref({"video": self.rel, "speed": "90", "launch": ""})["ref"], {"speed": 90})
        self.assertFalse(sv.save_ref({"video": self.rel, "speed": 900})["ok"])
        self.assertEqual(self.save()["saved"]["ref"], {"speed": 90})

    def test_bad_input_is_refused(self):
        for k in ({"video": "data/video/../raw/x.mov"}, {"video": None}, {"view": "above"}, {"kind": "egg"}, {"fps": 0}, {"track": None}, {"track": {"w": 1}},
                  {"track": {"w": 1920, "h": 1080, "t0": 1, "rest": {"x": 1, "y": 1, "r": float("nan")}, "ball": []}}):
            self.assertFalse(self.save(**k)["ok"], k)
        self.assertEqual(list(sv.SHOTS.glob("*.json")), [])

    def test_uploads_never_land_on_a_clip(self):
        a, why = clips.upload_target({"shot": ["1"], "filename": ["IMG_1.MOV"]})
        self.assertIsNone(why)
        a.write_bytes(b"x")
        b, _ = clips.upload_target({"shot": ["1"], "filename": ["IMG_2.mp4"]})
        self.assertNotEqual(a.stem, b.stem)
        self.assertEqual(a.parent.resolve(), sv.SHOTS.resolve())

    def test_a_swings_spot_comes_from_its_clip_from_behind(self):
        for n, view, toe in (("swing_03.mov", "behind", 4.0), ("swing_03_2.mov", "face-on", 9.0)):
            p = sv.VIDEO.resolve() / SES / n
            p.write_bytes(movie(1, 0, 0, 1))
            self.addCleanup(sv._side(p).unlink)
            sv._write(p, {"video": sv._rel(p), "view": view, "made": "2026-01-01 10:00", "felt": None, "result": {"strike": {"toe": toe, "high": 1.0, "pm": {"toe": 8.0, "high": 7.0}}}})
        self.assertEqual(sv._swing_of(p), (SES, 3))
        self.assertEqual(sv.spot(SES, 3)["toe"], 4.0)
        self.assertIsNone(sv.spot(SES, 4))


@unittest.skipUnless(shutil.which("node"), "needs Node")
class Finder(unittest.TestCase):
    def test_finds_the_ball_after_a_practice_swing(self):
        r = subprocess.run(["node", str(HERE / "shottrack_case.mjs")], capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        d = json.loads(r.stdout)
        self.assertLess(max(map(abs, d["rest"])), .6, d)
        self.assertLess(abs(d["t0"]), 5, d)
        self.assertGreaterEqual(d["n"], 8, d)
        self.assertLess(d["off"], 1.5, d)


if __name__ == "__main__":
    unittest.main()
