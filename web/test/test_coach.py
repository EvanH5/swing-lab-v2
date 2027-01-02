#!/usr/bin/env python3
"""The coach (static/coach/, #/coach): does it find the habit a made-up golfer has, does it keep quiet about one who has none,
and does every tip stay locked until its number has been checked?

    python3 web/test/test_coach.py [-v]          (about half a minute; headless Chrome, a throwaway project)
"""
import csv
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "logger"))
from cdp import Chrome  # noqa: E402
from project_paths import PROJECT  # noqa: E402
from screenshots import free_port  # noqa: E402

GOLFERS = """(async () => { const { plan } = await import("/coach/engine.js");
  let s = 1; const u = () => { s = (s * 1664525 + 1013904223) >>> 0; return s / 4294967296; }, n = () => Math.sqrt(-2 * Math.log(u() + 1e-12)) * Math.cos(2 * Math.PI * u());
  const goals = { face_tol_deg: 2, tempo_ratio: 3, tempo_tol_pct: 8, tempo_confirmed: true }, all = { face: true, contact: true, speed: true, tempo: true };
  const golfer = (o, N) => Array.from({ length: N }, (_, i) => { const x = n(); return { day: "2027-01-" + String(5 + Math.floor(i / 15)).padStart(2, "0"),
    speed: 75 + (o.speedSd ?? 1.5) * x - ((o.fade ?? 0) * (i % 15)) / 15, face: (o.face ?? 0) + ((o.faceSd ?? 1.1) + (o.trade ?? 0) * Math.max(0, x)) * n(),
    tempo: (o.tempo ?? 3) * (1 + (o.tempoSd ?? 0.04) * n()), toe: (o.toe ?? 0) + (o.hitSd ?? 4.5) * n(), high: (o.high ?? 0) + (o.hitSd ?? 4.5) * n() }; });
  const say = (f) => (f ? f.id + "|" + f.title : "-"), share = (o, N, passed = all, g = goals) => { const c = {}; for (let i = 0; i < 400; i++) { const k = say(plan(golfer(o, N), { goals: g, passed }).focus); c[k] = (c[k] || 0) + 1 / 400; } return c; };
  const none = { face: false, contact: false, speed: false, tempo: false }, bad = { face: -4, toe: 14, fade: 12, tempo: 2.3 };
  const locked = plan(golfer(bad, 30), { goals, passed: none });
  return JSON.stringify({
    fine: [10, 12, 20, 30].map((N) => share({}, N)), edge: [12, 30].map((N) => share({ faceSd: 1.6 }, N)),
    open: share({ face: -3.5 }, 24), closed: share({ face: 3.5 }, 24), spread: share({ faceSd: 3.5 }, 30), toe: share({ toe: 11 }, 24), heel: share({ toe: -11 }, 24), low: share({ high: -11 }, 24), high: share({ high: 11 }, 24),
    hits: share({ hitSd: 11 }, 30), fade: share({ fade: 10 }, 30), trade: share({ trade: 5, speedSd: 4, faceSd: 0.6 }, 30), quick: share({ tempo: 2.5 }, 24), long: share({ tempo: 3.6 }, 24), wanders: share({ tempoSd: 0.15 }, 30),
    few: share(bad, 9),
    locked: { focus: locked.focus, others: locked.others, looked: locked.looked, waiting: locked.waiting.length },
    one: [...new Set(Array.from({ length: 50 }, () => plan(golfer(bad, 30), { goals, passed: { ...none, tempo: true } })).flatMap((p) => [p.focus, ...p.others].filter(Boolean).map((f) => f.id)))],
    unconfirmed: share({ tempo: 2.5 }, 24, all, { ...goals, tempo_confirmed: false }) }); })()"""

CHECKS = """(async () => { const { checksFrom } = await import("/coach/checks.js");
  const clip = (e, board = "v1", o = {}) => ({ board, scored: true, video_ratio: 3, sketch: { tempo_ratio: 3 * (1 + e / 100) }, sketch_1ms: { tempo_ratio: 3 * (1 + e / 100) }, ...o });
  const of = (errs, o) => errs.map((e) => clip(e, "v1", o)), ten = [1, -1, 2, -2, 3, -3, 1, -1, 2, -2], st = (d, b = "v1") => Object.fromEntries(checksFrom({ videos: [], marks: null, checked: {}, ...d }, b).map((c) => [c.id, c.state]));
  return JSON.stringify([st({ videos: of(ten) }), st({ videos: of(ten.slice(1)) }), st({ videos: of([...ten, 8.5]) }), st({ videos: of(ten.map((e) => Math.sign(e) * 5)) }), st({ videos: of(ten, { scored: false }) }), st({ videos: null }),
    st({ videos: of(ten) }, "v2"), st({ marks: { marks: 10, within: 9 } }, "v2"), st({ marks: { marks: 9, within: 9 } }, "v2"), st({ marks: { marks: 14, within: 12 } }, "v2"),
    st({ checked: { v2_face_deg: "2027-01-10 session", v2_speed_c_mps: "2027-01-10 session" } }, "v2")]); })()"""


def make(root, days, tempo, video_error):
    """v1 wedge swings on the given days with a tempo of about `tempo`; the first ten filmed, the sensor off by video_error % from the video."""
    picks = []
    for d, day in enumerate(days):
        ses = root / "data" / "raw" / f"{day}_ApproachWedge_01"
        ses.mkdir(parents=True)
        rows = []
        for i in range(8):
            ratio = tempo * (1 + 0.02 * ((i * 3 + d) % 5 - 2))
            down = 280
            back = round(down * ratio)
            rows.append({"swing": i + 1, "time": f"{day}T15:{i:02d}:00", "club": "ApproachWedge", "profile_file": f"swing_{i + 1:02d}.csv", "tempo_start_ms": 500, "tempo_top_ms": 500 + back,
                         "tempo_peak_ms": 500 + back + down, "backswing_ms": back, "downswing_ms": down, "tempo_ratio": f"{back / down:.2f}"})
            (ses / f"swing_{i + 1:02d}.csv").write_text("t_ms,rate_dps\n" + "".join(f"{t},{100 if t < 500 + back else 900}\n" for t in range(0, 800 + back + down, 5)))
            if len(picks) < 10:
                picks.append({"session": ses.name, "swing": i + 1, "video": "x.mov", "fps": 240, "takeaway_ms": 0, "top_ms": back / (1 + video_error / 100), "impact_ms": back / (1 + video_error / 100) + down, "notes": ""})
        with open(ses / "swings.csv", "w", newline="") as f:
            w = csv.DictWriter(f, rows[0])
            w.writeheader()
            w.writerows(rows)
    (root / "data" / "video").mkdir(parents=True)
    with open(root / "data" / "video" / "video_tempo.csv", "w", newline="") as f:
        w = csv.DictWriter(f, picks[0])
        w.writeheader()
        w.writerows(picks)
    (root / "tools").symlink_to(PROJECT / "tools")               # session_corrections.py lives there


class Coach(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp, cls.srv, cls.base = [], [], {}
        for name, err in (("checked", 2.0), ("off", 6.0)):
            t = tempfile.TemporaryDirectory()
            cls.tmp.append(t)
            make(Path(t.name), ["2026-12-01", "2026-12-04", "2026-12-08"], 2.5, err)
            port = free_port()
            cls.base[name] = f"http://127.0.0.1:{port}"
            cls.srv.append(subprocess.Popen([sys.executable, str(HERE.parent / "server.py"), "--port", str(port), "--no-browser"],
                                            env=dict(os.environ, GPP_PROJECT=t.name, GPP_VAULT=t.name, SWINGLAB_APP_DIR=t.name + "/app"), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        for b in cls.base.values():
            for _ in range(100):
                try:
                    urllib.request.urlopen(b + "/api/version", timeout=5).read()
                    break
                except OSError:
                    time.sleep(0.1)
        cls.c = Chrome(fake_camera=False).__enter__()
        cls.tab = {k: cls.c.open(b + "/#/") for k, b in cls.base.items()}

    @classmethod
    def tearDownClass(cls):
        cls.c.__exit__(None, None, None)
        for s in cls.srv:
            s.terminate()
            s.wait()
        for t in cls.tmp:
            t.cleanup()

    def go(self, which, hash_):
        t = self.tab[which]
        self.c.eval(t, "location.hash = '#/blank'; true")
        self.c.wait(t, "document.querySelector('#main').textContent.includes('Page not found')")
        self.c.eval(t, f"location.hash = {json.dumps(hash_)}; true")
        self.c.wait(t, "!!document.querySelector('.coach-scene, .coach-line')")
        return self.c.eval(t, "document.querySelector('#main').innerText")

    def test_1_golfers(self):
        got = json.loads(self.c.eval(self.tab["checked"], GOLFERS))
        for r in got["fine"] + got["edge"]:                       # a golfer without the habit hears nothing, at any number of swings
            self.assertGreater(r.get("-", 0), 0.97, r)
        for k, want, least in (("open", "face-side|The face comes in open", 0.95), ("closed", "face-side|The face comes in closed", 0.95), ("spread", "face-spread", 0.8),
                               ("toe", "contact-side|You hit it toward the toe", 0.9), ("heel", "contact-side|You hit it toward the heel", 0.9), ("low", "contact-height|You hit it low on the face", 0.9),
                               ("high", "contact-height|You hit it high on the face", 0.9), ("hits", "contact-spread", 0.85), ("fade", "speed-fades", 0.95),
                               ("quick", "tempo-side|Your backswing is quick", 0.95), ("long", "tempo-side|Your backswing is long", 0.95), ("wanders", "tempo-spread", 0.85)):
            self.assertGreater(sum(v for i, v in got[k].items() if i.startswith(want)), least, (k, got[k]))
        self.assertGreater(sum(v for i, v in got["trade"].items() if i.startswith("speed-costs-face")), 0.7, got["trade"])
        self.assertEqual(list(got["few"]), ["-"])                 # nine swings are too few

    def test_2_locks(self):
        got = json.loads(self.c.eval(self.tab["checked"], GOLFERS))
        self.assertEqual(got["locked"]["focus"], None)
        self.assertEqual((got["locked"]["others"], got["locked"]["looked"]), ([], []))
        self.assertTrue(got["one"] and all(k.startswith("tempo") for k in got["one"]), got["one"])
        self.assertFalse([k for k in got["unconfirmed"] if k.startswith("tempo-side")], "needs the tempo goal confirmed")
        ok, nine, worst, avg, unscored, unread, v1_clips, marks, few, wide, session = json.loads(self.c.eval(self.tab["checked"], CHECKS))
        self.assertEqual([x["tempo"] for x in (ok, nine, worst, avg, unscored, unread)], ["passed", "open", "missed", "missed", "open", "open"])
        self.assertEqual(v1_clips, {"face": "open", "contact": "open", "speed": "open", "tempo": "open"}, "a v1 clip says nothing about v2")
        self.assertEqual([x["contact"] for x in (marks, few, wide)], ["passed", "open", "missed"])
        self.assertEqual((session["face"], session["speed"], session["contact"]), ("passed", "passed", "open"))

    def test_2b_not_fooled(self):
        """An all-clear counts only what was looked at; a long day is judged whole; fast swings inside the goal are fine; a doubted or uncalibrated number is left out."""
        got = json.loads(self.c.eval(self.tab["checked"], """(async () => { const { plan } = await import("/coach/engine.js"), { rowOf } = await import("/coach/data.js");
          const goals = { face_tol_deg: 2, tempo_ratio: 3, tempo_tol_pct: 8 }, on = { face: true, contact: true, speed: true, tempo: true }, wob = (i) => ((i * 7) % 5 - 2) / 4;
          const rows = (n, f) => Array.from({ length: n }, (_, i) => ({ day: "2027-01-05", face: null, speed: null, tempo: null, toe: null, high: null, ...f(i) }));
          const id = (r) => { const p = plan(r, { goals, passed: on }); return p.focus && p.focus.id; };
          const x = { board: "v2", day: "2027-01-05", session: "s", swing: 1, v2_face_deg: 3, v2_speed_c_mps: 30, v2_ratio_1ms: 3, v2_aligned: "cal" }, row = (o) => { const r = rowOf({ ...x, ...o }); return [r.face, r.speed && Math.round(r.speed), r.tempo]; };
          return JSON.stringify({ air: plan(rows(30, () => ({})), { goals, passed: on }).counts, up: id(rows(60, (i) => ({ speed: (i < 30 ? 70 : i < 45 ? 80 : 72) + wob(i) }))), down: id(rows(60, (i) => ({ speed: (i < 30 ? 80 : 70) + wob(i) }))),
            fast: id(rows(21, (i) => ({ speed: 70 + i / 2, face: i < 14 ? 0.1 : 1.6 }))), rows: [row({}), row({ v2_aligned: "cad" }), row({ v2_gap_bridged_ms: 4 }), row({ v2_uncertain: "tempo" }), row({ v2_uncertain: "impact" })] }); })()"""))
        self.assertEqual(got["air"], {"face": 0, "contact": 0, "speed": 0, "tempo": 0})
        self.assertEqual((got["up"], got["down"], got["fast"]), (None, "speed-fades", None))
        self.assertEqual(got["rows"], [[3, 67, 3], [None, 67, 3], [None, None, 3], [3, 67, None], [None, None, 3]])

    def test_2c_server(self):
        """GET /api/strike, and the page when the Mac never answers."""
        with urllib.request.urlopen(self.base["checked"] + "/api/strike") as r:
            self.assertEqual(json.load(r), {"marks": 0, "marks_min": 3, "within": None})
        got = self.c.eval(self.tab["checked"], """(async () => { const { read } = await import("/coach/checks.js"), real = window.fetch;
          try { window.fetch = () => new Promise(() => {}); const a = await read("/api/x", 0.2); window.fetch = () => Promise.reject(new TypeError("off")); return [a, await read("/api/x", 5)]; } finally { window.fetch = real; } })()""")
        self.assertEqual(got, [None, None])

    def test_3_page(self):
        text = self.go("off", "#/coach")                         # filmed, but 6 % off: locked, and nothing about what it would have said
        self.assertIn("No tips yet", text)
        self.assertIn("Not close enough", text)
        for w in ("quick for your tempo", "Count to four", "times as long as down"):
            self.assertNotIn(w, text)
        self.assertIn("No tips yet", self.go("off", "#/"))
        text = self.go("checked", "#/coach")                     # checked, but the tempo goal isn't the player's yet
        self.assertIn("needs your tempo goal confirmed", text)
        self.assertNotIn("Your backswing is quick", text)
        self.assertNotIn("Keep swinging the same way", text)
        req = urllib.request.Request(self.base["checked"] + "/api/settings", json.dumps({"goals": {"tempo_confirmed": True}}).encode(), {"Content-Type": "application/json"})
        self.assertTrue(json.load(urllib.request.urlopen(req))["ok"])
        self.c.eval(self.tab["checked"], "location.reload(); true")
        time.sleep(1)
        text = self.go("checked", "#/coach")
        for w in ("Your backswing is quick for your tempo goal", "Count to four", "0 of your last 10", "times as long as down on average"):
            self.assertIn(w, text)
        self.assertEqual(self.c.eval(self.tab["checked"], "document.querySelectorAll('.ten-row a.ten.out').length"), 10)
        self.assertIn("Your backswing is quick for your tempo goal", self.go("checked", "#/"))

    def test_4_examples(self):
        for k, title in (("face", "The face comes in open"), ("contact", "You hit it toward the toe"), ("speed", "You slow down as the session goes on"), ("tempo", "Your backswing is quick for your tempo goal")):
            for w in (1280, 390):
                self.c.viewport(self.tab["off"], w, 844, mobile=w < 800)
                text = self.go("off", "#/coach?example=" + k)
                self.assertIn(title, text)
                self.assertIn("These swings are made up, not yours.", text)
                self.assertLessEqual(self.c.eval(self.tab["off"], f"document.documentElement.scrollWidth - {w}"), 0)
        self.assertEqual([m for m in self.c.console if "EXCEPTION" in m or "rror" in m], [])


if __name__ == "__main__":
    unittest.main(verbosity=2 if "-v" in sys.argv else 1, argv=[a for a in sys.argv if a != "-v"])
