#!/usr/bin/env python3
"""The simulated shot (static/flight/) against published numbers, in headless Chrome. No project data needed.

    python3 web/test/test_ballflight.py [-v]

fly():    launch numbers -> carry, height, landing angle.
impact(): club numbers -> ball speed and spin, and the two together -> carry.
The PGA Tour irons are what the model was fitted to; the LPGA Tour and the USGA / R&A numbers it has never seen.
Sources: Trackman tour averages (yards); USGA / R&A report R22-01, tables 5-7 (mean 6 iron shots by handicap).
"""
import functools
import http.server
import json
import re
import sys
import threading
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from cdp import Chrome  # noqa: E402

# club: speed mph, attack deg, ball mph, launch deg, spin rpm, height yd, land deg, carry yd
PGA = {"driver": (113, -1.3, 167, 10.9, 2686, 32, 38, 275), "3wood": (107, -2.9, 158, 9.2, 3655, 30, 43, 243), "5wood": (103, -3.3, 152, 9.4, 4350, 31, 47, 230),
       "3iron": (98, -3.1, 142, 10.4, 4630, 27, 46, 212), "4iron": (96, -3.4, 137, 11.0, 4836, 28, 48, 203), "5iron": (94, -3.7, 132, 12.1, 5361, 31, 49, 194),
       "6iron": (92, -4.1, 127, 14.1, 6231, 30, 50, 183), "7iron": (90, -4.3, 120, 16.3, 7097, 32, 50, 172), "8iron": (87, -4.5, 115, 18.1, 7998, 31, 50, 160),
       "9iron": (85, -4.7, 109, 20.4, 8647, 30, 51, 148), "pitchingwedge": (83, -5.0, 102, 24.2, 9304, 29, 52, 136)}
LPGA = {"driver": (94, 3.0, 140, 13.2, 2611, 25, 37, 218), "3wood": (90, -0.9, 132, 11.2, 2704, 23, 39, 195), "5wood": (88, -1.8, 128, 12.1, 4501, 26, 43, 185),
        "4iron": (80, -1.7, 116, 14.3, 4801, 24, 43, 169), "5iron": (79, -1.9, 112, 14.8, 5081, 23, 45, 161), "6iron": (78, -2.3, 109, 17.1, 5943, 25, 46, 152),
        "7iron": (76, -2.3, 104, 19.0, 6699, 26, 47, 141), "8iron": (74, -3.1, 100, 20.8, 7494, 25, 47, 130), "9iron": (72, -3.1, 93, 23.9, 7589, 26, 47, 119),
        "pitchingwedge": (70, -2.8, 86, 25.7, 8403, 23, 48, 107)}
# 6 iron: ball mph, launch deg, spin rpm, carry yd (professionals and the best amateurs, whose shots vary least; and the slowest group)
USGA = {"men, professional": (125.0, 12.8, 6097, 176.4), "men, best amateurs": (120.2, 12.4, 5171, 164.4), "women, professional": (112.9, 15.1, 5217, 155.5),
        "women, best amateurs": (102.8, 14.2, 4685, 132.0), "women, slowest": (71.2, 14.3, 3460, 64.5)}

JS = """(async () => {
  const f = await import('/flight/ballflight.js'), s = await import('/flight/shot.js'), T = %s, U = %s, out = {tour: {}, usga: {}};
  const wood = (c) => /driver|wood/.test(c);
  for (const [tour, rows] of Object.entries(T)) for (const [c, [cs, attack, bs, launch, rpm]] of Object.entries(rows)) {
    let lo = attack + 1, hi = 60, b;                 // the loft at impact isn't published: the one that gives the published launch
    for (let i = 0; i < 50; i++) { const loft = (lo + hi) / 2; b = f.impact({speed: cs * f.MPH, loft, face: 0, path: 0, attack, mass: s.headMass(c), kind: wood(c) ? 'wood' : 'iron'}); if (b.launch > launch) hi = loft; else lo = loft; }
    const a = f.fly({speed: bs * f.MPH, launch, rpm}), z = f.fly(b);
    out.tour[tour + ' ' + c] = {loft: lo, ball: b.speed / f.MPH, spin: b.rpm, carry: a.carry / f.YD, height: a.height / f.YD, land: a.land, whole: z.carry / f.YD};
  }
  for (const [k, [bs, launch, rpm]] of Object.entries(U)) out.usga[k] = f.fly({speed: bs * f.MPH, launch, rpm}).carry / f.YD;
  const base = {speed: 34, loft: 24, face: 0, path: 0, attack: -3, mass: 0.268, kind: 'iron', toe: 0, high: 0};
  const shot = (o) => { const ball = f.impact({...base, ...o}), fl = f.fly(ball); return {speed: ball.speed, start: ball.start, tilt: ball.tilt, launch: ball.launch, carry: fl.carry, side: fl.side, time: fl.time, end: f.ballAt(fl, 99), mid: f.ballAt(fl, fl.time / 2), n: fl.points.length}; };
  out.shots = {plain: shot({}), open: shot({face: 3}), closed: shot({face: -3}), out: shot({path: 3}), push: shot({face: 3, path: 3}), light: shot({mass: 0.083}), toe: shot({toe: 0.02}), heel: shot({toe: -0.02}), top: shot({loft: -10})};
  const sw = {board: 'v2', club: '7iron', fw: 'swing_lab_v2 0.9.1', v2_speed_c_mps: 34, v2_dyn_loft_deg: 24, v2_face_deg: 3, v2_attack_deg_experimental: -3, v2_path_deg_experimental: 0};
  const x = s.simulate(sw);
  out.printed = {mass: s.PRINTED.mass, slow: s.realSpeed(33.528, 0.268) / f.MPH, club: x.club.speed, swung: x.club.swung, metal: s.simulate({...sw, v2_head: 'c-steel'}).club.speed,
    unsure: s.simulate(sw, {pm: {toe: 0.009, high: 0.009}}).range.carry, sure: x.range.carry};
  out.swing = {side: x.flight.side, range: x.range, none: [s.simulate({...sw, v2_path_deg_experimental: null}), s.simulate({...sw, club: 'putter'}), s.simulate({...sw, v2_motion: 'withheld'}), s.simulate({...sw, v2_face_deg: 81})], path_pm: s.PATH_PM, attack_pm: s.ATTACK_PM};
  return JSON.stringify(out);
})()""" % (json.dumps({"PGA": PGA, "LPGA": LPGA}), json.dumps(USGA))


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


class BallFlight(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(HERE.parent / "static")))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            with Chrome(fake_camera=False) as c:
                t = c.open(f"http://127.0.0.1:{srv.server_port}/logo.svg")
                c.wait(t, "document.readyState === 'complete' && location.protocol === 'http:'")
                cls.r = json.loads(c.eval(t, JS))
        finally:
            srv.shutdown()
            srv.server_close()

    def each(self):
        for tour, rows in (("PGA", PGA), ("LPGA", LPGA)):
            for club, row in rows.items():
                yield tour, club, row, self.r["tour"][f"{tour} {club}"]

    def test_flight(self):
        for tour, club, (_, _, _, _, _, height, land, carry), r in self.each():
            with self.subTest(f"{tour} {club}"):
                self.assertLess(abs(r["carry"] - carry), 7.5)
                if (tour, club) != ("LPGA", "3wood"):            # its published height and landing angle don't go with its spin
                    self.assertLess(abs(r["height"] - height), 4)
                    self.assertLess(abs(r["land"] - land), 6)

    def test_flight_of_other_golfers(self):
        for who, (_, _, _, carry) in USGA.items():
            with self.subTest(who):
                self.assertLess(abs(self.r["usga"][who] / carry - 1), 0.06)

    def test_club_to_carry(self):
        for tour, club, (_, _, ball, _, spin, _, _, carry), r in self.each():
            with self.subTest(f"{tour} {club}"):
                self.assertLess(abs(r["ball"] / ball - 1), 0.035)
                self.assertLess(abs(r["whole"] / carry - 1), 0.07)          # the README's 7 %
                if "iron" in club or "wedge" in club:
                    self.assertLess(abs(r["spin"] / spin - 1), 0.11)
        self.assertLess(abs(self.r["tour"]["LPGA 6iron"]["loft"] - 23.6), 1)        # published, not fitted
        self.assertLess(abs(self.r["tour"]["LPGA driver"]["loft"] - 15.5), 1)

    def test_shapes(self):
        s = self.r["shots"]
        self.assertAlmostEqual(s["plain"]["side"], 0, places=6)
        self.assertGreater(s["open"]["side"], 5)                                    # open face: right, and curving right
        self.assertGreater(s["open"]["tilt"], 1)
        self.assertAlmostEqual(s["open"]["side"], -s["closed"]["side"], places=6)
        self.assertGreater(s["open"]["start"], 0.6 * 3)                             # the ball starts mostly where the face points
        self.assertLess(s["out"]["side"], 0)                                        # path to the right of the face: curves left
        self.assertAlmostEqual(s["push"]["tilt"], 0, places=2)                      # face and path together: a straight push
        self.assertLess(s["light"]["speed"], 0.8 * s["plain"]["speed"])
        for k in ("toe", "heel"):
            self.assertTrue(0.88 < s[k]["speed"] / s["plain"]["speed"] < 0.97)
        self.assertEqual(s["top"]["carry"], 0)
        self.assertAlmostEqual(s["plain"]["end"][0], s["plain"]["carry"], places=6)
        self.assertTrue(0 < s["plain"]["mid"][0] < s["plain"]["carry"] and s["plain"]["mid"][1] > 10)

    def test_printed_head(self):
        """The light head: its weight is the CAD's, and the speed it's swung at isn't a real club's."""
        p = self.r["printed"]
        cad = json.loads((HERE.parent / "swinglab" / "strike_model.json").read_text())["head"]
        self.assertAlmostEqual(p["mass"], cad["kg"], delta=0.0006)
        self.assertAlmostEqual(p["slow"], 59, delta=1)                              # 75 mph with the printed head
        self.assertAlmostEqual(p["club"] / p["swung"], 0.78, delta=0.01)
        self.assertAlmostEqual(p["metal"], p["swung"], places=6)                    # a head of a real weight: as measured
        self.assertGreater(p["unsure"], p["sure"])

    def test_swing(self):
        w = self.r["swing"]
        self.assertLess(w["side"], -4)                                              # the board's + face is closed: left
        self.assertGreater(w["range"]["carry"], 5)
        self.assertGreater(w["range"]["side"], 4)
        self.assertEqual(w["none"], [None] * 4)                                      # also a face the board lost
        # the path and the way down are as unsure here as the page says they are (swinglab/swingpath.py, one standard deviation: at a hit, without)
        text = (HERE.parent / "swinglab" / "swingpath.py").read_text()
        path, down = ([2 * float(v) for v in re.search(rf'"{k}": \(([\d.]+), ([\d.]+)\)', text).groups()] for k in ("path", "descent"))
        self.assertEqual(w["path_pm"], max(path))
        self.assertEqual(w["attack_pm"], down)


if __name__ == "__main__":
    unittest.main()
