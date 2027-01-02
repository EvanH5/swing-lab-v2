#!/usr/bin/env python3
"""Redesigned Swing Lab shell, in headless Chrome against a throwaway project (make_v2_sessions.py).

    python3 web/test/test_redesign_ui.py [-v]

Checks: old routes redirect to their new home, the Player/Lab switch, the phone layout at 390 px
(no sideways scrolling, bottom tab bar shown), no console errors on any page, /api/settings
round-trips without touching video_inbox, and a missing script is a 404 (not index.html).
Never touches the real data/raw/.
"""
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
import warnings
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "logger"))
from cdp import Chrome  # noqa: E402
from project_paths import PROJECT as REAL  # noqa: E402


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class Redesign(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        warnings.simplefilter("ignore", ResourceWarning)
        cls.tmp = Path(tempfile.mkdtemp(prefix="gpp_redesign_"))
        subprocess.run([sys.executable, str(HERE / "make_v2_sessions.py"), str(cls.tmp)], check=True, capture_output=True)
        cls.port = free_port()
        cls.base = f"http://127.0.0.1:{cls.port}"
        cls.phone_ports = (free_port(), free_port())
        env = dict(os.environ, GPP_PROJECT=str(cls.tmp), GPP_VAULT=str(cls.tmp / "vault"), SWINGLAB_APP_DIR=str(cls.tmp / "app"),
                   SWINGLAB_PHONE_PORTS="%d,%d" % cls.phone_ports)
        cls.srv = subprocess.Popen([sys.executable, str(HERE / "serve_test.py"), "--port", str(cls.port), "--no-browser"],
                                   env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                cls.get("/api/version")
                break
            except OSError:
                time.sleep(0.1)
        cls.swings = cls.get("/api/swings")["swings"]
        cls.chrome = Chrome(fake_camera=True).__enter__()
        cls.tab = cls.chrome.open(cls.base + "/#/")
        cls.chrome.wait(cls.tab, "!!document.querySelector('#main > .page')")

    @classmethod
    def tearDownClass(cls):
        cls.chrome.__exit__(None, None, None)
        if getattr(cls, "board", None):
            cls.board.terminate()
        cls.srv.terminate()
        cls.srv.wait()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def get(cls, path):
        return json.load(urllib.request.urlopen(cls.base + path, timeout=30))

    def post(self, path, body):
        req = urllib.request.Request(self.base + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
        return json.load(urllib.request.urlopen(req, timeout=30))

    def go(self, h, settle=0.6):
        c = self.chrome
        c.eval(self.tab, f"location.hash = {json.dumps(h)}; true")
        c.wait(self.tab, "!!document.querySelector('#main > .page')")
        time.sleep(settle)
        return c.eval(self.tab, "location.hash")

    def test_1_redirects(self):
        for old, new in [("#/record", "#/lab/record"), ("#/import", "#/lab/import"), ("#/video", "#/lab/video"),
                         ("#/raw", "#/lab/raw"), ("#/raw/Raw%208/1", "#/lab/raw/Raw%208/1"), ("#/lab", "#/lab/record")]:
            self.assertEqual(self.go(old, 0.2), new, old)
        self.assertEqual(self.go("#/swings", 0.2), "#/swings")
        self.assertEqual(self.go("#/lab/settings", 0.2), "#/settings")
        self.assertEqual(self.go("#/goals", 0.2), "#/settings")
        sw = self.swings[0]
        self.assertEqual(self.go(f"#/s/{sw['session']}/{sw['swing']}", 0.2), f"#/s/{sw['session']}/{sw['swing']}")

    def test_2_lab_switch(self):
        c, t = self.chrome, self.tab
        self.go("#/swings")
        self.assertEqual(c.eval(t, "document.body.dataset.mode"), "player")
        self.assertEqual(c.eval(t, "document.querySelector('[data-switch]').textContent"), "Lab")
        self.go("#/lab/video")
        self.assertEqual(c.eval(t, "document.body.dataset.mode"), "lab")
        sw = c.eval(t, "[document.querySelector('[data-switch]').textContent, document.querySelector('[data-switch]').getAttribute('href')]")
        self.assertEqual(sw, ["Player", "#/swings"])          # back to the last Player page
        c.eval(t, "document.querySelector('[data-switch]').click(); true")
        time.sleep(0.5)
        self.assertEqual(c.eval(t, "location.hash"), "#/swings")
        self.assertEqual(c.eval(t, "document.querySelector('[data-switch]').getAttribute('href')"), "#/lab/video")
        self.go("#/lab/video")
        self.go("#/settings")                                  # Settings keeps the Player's look, also from the Lab
        self.assertEqual(c.eval(t, "document.body.dataset.mode"), "player")
        self.assertEqual(c.eval(t, "document.querySelector('[data-switch]').getAttribute('href')"), "#/lab/video")

    def test_3_pages_phone_and_errors(self):
        c, t = self.chrome, self.tab
        v2 = next(x for x in self.swings if x.get("board") == "v2")
        v1 = next(x for x in self.swings if x.get("board") != "v2")
        pages = ["#/", "#/swings", f"#/d/{v1['day']}", f"#/s/{v2['session']}/{v2['swing']}", f"#/s/{v1['session']}/{v1['swing']}",
                 f"#/s/{v1['session']}", f"#/lab/s/{v2['session']}/{v2['swing']}", "#/progress", "#/coach", "#/coach?example=face", f"#/compare?k={v2['session']}:{v2['swing']},{v1['session']}:{v1['swing']}",
                 "#/lab/record", "#/lab/import", "#/lab/video", "#/lab/shot", "#/lab/raw", "#/lab/sessions", "#/lab/health", "#/lab/bench", "#/lab/bench/10", "#/settings", "#/progress?range=7"]
        for w, mobile in [(1440, False), (390, True)]:
            c.viewport(t, w, 844, mobile=mobile)
            for p in pages:
                c.viewport(t, w, 844, mobile=mobile)
                n0 = len(c.console)
                self.go(p)
                errs = [m for m in c.console[n0:] if "EXCEPTION" in m or "rror" in m]
                self.assertEqual(errs, [], f"{p} at {w}px")
                if p != "#/lab/import":   # the inbox (~/Downloads) may not be readable here: an expected message
                    self.assertFalse(c.eval(t, "!![...document.querySelectorAll('#main .note.bad')].some(e => e.offsetParent)"), f"{p} at {w}px shows an error")
                over = c.eval(t, f"document.documentElement.scrollWidth - {w}")
                self.assertLessEqual(over, 0, f"{p} scrolls sideways at {w}px")
                tab_shown = c.eval(t, "getComputedStyle(document.querySelector('.tabbar')).display !== 'none'")
                self.assertEqual(tab_shown, mobile, p)
        c.viewport(t, 1400, 1000)

    def test_6_swing_page(self):
        c, t = self.chrome, self.tab
        v2 = next(x for x in self.swings if x.get("board") == "v2")
        v1 = next(x for x in self.swings if x.get("board") != "v2")
        c.eval(t, "localStorage.setItem('swinglab_detail', 'standard'); true")
        self.go(f"#/s/{v2['session']}/{v2['swing']}", 1.0)
        q = lambda e: c.eval(t, e)
        self.assertTrue(q("!!document.querySelector('.media-frame .media') && !!document.querySelector('.thin-curve')"))
        self.assertTrue(q("document.querySelector('.verdict').textContent.length > 5"))
        self.assertEqual(q("[...document.querySelectorAll('.verdict-card [data-metric]')].map(e => e.dataset.metric)"), ["speed", "face", "tempo", "strike"])
        self.assertTrue(q("!!document.querySelector('.tipbox')"))
        self.assertEqual(q("document.querySelectorAll('.mini-row .card.mini').length"), 3)     # Address · Impact · Tempo
        # v2 without a video opens on the replay (Video · 3D); the Simple replay draws the club
        c.wait(t, "!!document.querySelector('.media-3d canvas, .media-3d svg.simple-replay .sr-shaft')", timeout=20)
        self.assertTrue(q("!!document.querySelector('.replay-tools .replay-bar')"))   # 3D | Simple and the camera presets
        self.assertEqual(q("document.querySelector('.media').dataset.mode"), "3d")
        # detail: Simple for this page only, then Full as the default
        q("[...document.querySelectorAll('.detail-seg button')].find(b => b.textContent === 'Simple').click(); true")
        time.sleep(1.0)
        self.assertEqual(q("document.querySelectorAll('.mini-row').length"), 0)
        self.assertEqual(q("localStorage.getItem('swinglab_detail')"), "standard")     # page only
        q("[...document.querySelectorAll('.detail-seg button')].find(b => b.textContent === 'Full').click(); true")
        time.sleep(1.0)
        q("[...document.querySelectorAll('.detail button.link')].find(b => b.textContent === 'Make default').click(); true")
        time.sleep(1.0)
        self.assertEqual(q("localStorage.getItem('swinglab_detail')"), "full")
        self.assertTrue(q("!!document.querySelector('.media-controls')"))
        # v1 rows
        self.go(f"#/s/{v1['session']}/{v1['swing']}", 1.0)
        c.wait(t, "!document.querySelector('.verdict-card [data-metric=speed]') && !!document.querySelector('.verdict-card [data-metric]')", timeout=20)   # a busy machine still shows the page before
        self.assertEqual(q("[...document.querySelectorAll('.verdict-card [data-metric]')].map(e => e.dataset.metric)"), ["tempo", "backswing", "downswing", "peak"])
        # the engineering view
        self.go(f"#/lab/s/{v2['session']}/{v2['swing']}", 1.0)
        self.assertEqual(q("document.body.dataset.mode"), "lab")
        self.assertTrue(q("[...document.querySelectorAll('.fold h2')].some(e => e.textContent.includes('Sensor health'))"))
        c.eval(t, "localStorage.removeItem('swinglab_detail'); true")

    def test_7_phone_tabbar(self):
        c, t = self.chrome, self.tab
        c.viewport(t, 390, 844, mobile=True)
        self.go("#/", 0.5)
        self.assertEqual(c.eval(t, "[...document.querySelectorAll('.tabbar a span')].map(e => e.textContent)"), ["Today", "Swings", "Progress", "Lab"])
        c.viewport(t, 1400, 1000)

    def test_8_v2orient(self):
        v2 = next(x for x in self.swings if x.get("board") == "v2")
        d = self.get(f"/api/v2orient/{v2['session']}/{v2['swing']}")
        self.assertTrue(d["available"])
        ts = d["t_ms"]
        self.assertGreater(len(ts), 300)
        self.assertTrue(all(b > a for a, b in zip(ts, ts[1:])))
        self.assertTrue(all(abs(sum(x * x for x in q) - 1) < 1e-3 for q in d["q"]))
        self.assertIn(d["quality"]["flag"], ("good", "fair", "poor", "unknown"))
        self.assertTrue(d["club"]["assumed"])
        self.assertFalse(self.get(f"/api/v2orient/{v2['session']}/999").get("available", False))

    def test_9_live_view(self):
        """Today becomes the live view while recording: board state, the last swing's big number, two-click finish."""
        c, t = self.chrome, self.tab
        log = next((self.tmp / "data" / "raw").glob("*ApproachWedge*/serial.log"))
        port_file = self.tmp / "board_port"
        type(self).board = subprocess.Popen([sys.executable, str(HERE / "fake_board.py"), "script", str(log),
                                             "--steps", "wait:3,arm,wait:2,swing", "--settle", "1.5", "--swing-delay", "1",
                                             "--port-file", str(port_file), "--hold", "120"],
                                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(50):
            if port_file.exists() and port_file.read_text():
                break
            time.sleep(0.1)
        # the Start recording sheet opens (its port list only shows USB boards, so start through the API)
        self.go("#/", 0.5)
        c.eval(t, "[...document.querySelectorAll('button')].find(b => b.textContent.includes('Start recording')).click(); true")
        c.wait(t, "!!document.querySelector('dialog.sheet[open]')", timeout=10)
        c.eval(t, "document.querySelector('dialog.sheet .sheet-head button').click(); true")
        r = self.post("/api/record/start", {"port": port_file.read_text(), "club": "Live test", "notes": "", "vault": False, "test_log": False})
        self.assertTrue(r["ok"], r)
        c.eval(t, "route(); true")                       # already on #/: render it again
        c.wait(t, "!!document.querySelector('.live-card')", timeout=20)
        self.assertFalse(c.eval(t, "document.querySelector('.live-pill').hidden"))
        c.wait(t, "/Hold still|Armed/.test(document.querySelector('.live-state').textContent)", timeout=30)
        c.wait(t, "document.querySelector('.hero-num').textContent !== '–'", timeout=40)
        self.assertIn("SWING 1", c.eval(t, "document.querySelector('.live-card .overline').textContent"))
        self.assertEqual(c.eval(t, "document.querySelectorAll('.live-card .grow').length"), 2)
        # board commands follow the board (v1: n h x; v2: a n N S x b l h); r (v1's raw stream) never goes
        # through the Record page. This fake board is quiet at open, so it counts as "v2?"
        board = self.get("/api/record/status")["board"]
        r = self.post("/api/record/cmd", {"cmd": "r"})
        self.assertFalse(r["ok"])
        self.assertIn("x (cancel arming)" if board == "v1" else "a (arm / cancel", r["error"])
        self.assertTrue(self.post("/api/record/cmd", {"cmd": ":note board command test"})["ok"])
        # two clicks finish (no pop-up)
        js = "[...document.querySelectorAll('button')].find(b => /Finish session|Click again/.test(b.textContent))"
        c.eval(t, js + ".click(); true")
        self.assertEqual(c.eval(t, js + ".textContent"), "Click again to finish")
        c.eval(t, js + ".click(); true")
        c.wait(t, "[...document.querySelectorAll('.note')].some(e => e.textContent.includes('saved'))", timeout=30)
        self.assertFalse(self.get("/api/record/status")["active"])

    def test_10_phone_access(self):
        """The full app over the HTTPS phone link: only for a paired phone (cookie) with Phone access on."""
        import ssl
        ctx = ssl._create_unverified_context()
        base = f"https://127.0.0.1:{self.phone_ports[1]}"

        def req(path, body=None, cookie=None):
            hd = {"Content-Type": "application/json"}
            if cookie:
                hd["Cookie"] = cookie
            rq = urllib.request.Request(base + path, json.dumps(body).encode() if body is not None else None, hd)
            try:
                with urllib.request.urlopen(rq, context=ctx, timeout=20) as r:
                    return r.status, r.headers, r.read()
            except urllib.error.HTTPError as e:
                return e.code, e.headers, e.read()
        r = self.post("/api/settings", {"phone_access": True})
        self.assertTrue(r["ok"], r)
        st = self.get("/api/phone/status")
        self.assertTrue(st["on"], st)
        self.assertEqual(req("/api/sessions")[0], 403)                      # not paired
        self.assertIn(b"Swing Lab camera", req("/")[2])                     # unpaired: the pairing page
        code = self.post("/api/phone/code", {})["code"]["code"]
        s, hd, body = req("/api/phone/pair", {"code": code, "name": "Test phone"})
        self.assertEqual(s, 200, body)
        ck = hd["Set-Cookie"]
        for flag in ("Secure", "HttpOnly", "SameSite=Strict"):
            self.assertIn(flag, ck)
        cookie = ck.split(";")[0]
        s, _, body = req("/api/sessions", cookie=cookie)
        self.assertEqual(s, 200)
        self.assertIn(b"sessions", body)
        self.assertIn(b'type="module"', req("/", cookie=cookie)[2])        # paired: the full app
        self.assertEqual(req("/api/sessions", cookie="sl_phone=wrong")[0], 403)
        self.post("/api/settings", {"phone_access": False})
        time.sleep(2.2)                                                      # the server re-reads the setting every 2 s
        self.assertEqual(req("/api/sessions", cookie=cookie)[0], 403)
        self.assertIn(b"Swing Lab camera", req("/", cookie=cookie)[2])

    def test_11_progress_day_goals(self):
        c, t = self.chrome, self.tab
        q = lambda e: c.eval(t, e)
        q("localStorage.setItem('swinglab_detail', 'standard'); true")
        self.go("#/progress", 1.0)
        self.assertGreaterEqual(q("document.querySelectorAll('svg.trend').length"), 2)          # tempo + club speed (+ face, strike)
        self.assertTrue(q("[...document.querySelectorAll('.trend-sum')].every(e => e.textContent.length > 10)"))   # text summaries
        club = q("document.querySelector('.filters select').options[1].value")
        q(f"const s = document.querySelector('.filters select'); s.value = {json.dumps(club)}; s.dispatchEvent(new Event('change')); true")
        time.sleep(1.0)
        self.assertIn(f"club={club}", q("location.hash"))
        day = self.swings[-1]["day"]
        self.go(f"#/d/{day}", 1.0)
        n = sum(1 for x in self.swings if x["day"] == day and not x.get("test"))
        self.assertEqual(q("document.querySelectorAll('.scorecard thead a').length"), n)       # a column per swing
        # what the player looks at first (user, 2026-12-30): no backswing and downswing times
        self.assertEqual(q("[...document.querySelectorAll('.scorecard.last tbody th')].map((x) => x.firstChild.textContent).slice(0, 5).join()"), "Speed,Tempo,Face,Path,Face to path")
        c.wait(t, "![...document.querySelectorAll('.scorecard .mark')].some((m) => m.textContent === '…')", timeout=30)
        q("[...document.querySelectorAll('button')].find(b => b.textContent === 'Edit goals').click(); true")
        c.wait(t, "!!document.querySelector('dialog.sheet[open] form.goals-form')", timeout=10)
        q("document.querySelector('dialog.sheet .sheet-head button').click(); true")
        q("localStorage.removeItem('swinglab_detail'); true")

    def test_11b_swings_compare_lab(self):
        """The calendar and scorecards on Swings, Compare's pair, picker and lining up, the goals drawn as they're typed."""
        c, t = self.chrome, self.tab
        q = lambda e: c.eval(t, e)
        real = [x for x in self.swings if not x.get("test")]
        days = sorted({x["day"] for x in real})
        self.go("#/swings", 1.0)
        self.assertGreater(q("document.querySelectorAll('a.cal-day').length"), 0)
        self.assertEqual(q("document.querySelectorAll('.dayg').length") >= len(days), True)
        self.assertGreater(q("document.querySelectorAll('.dayg[open] .scorecard thead a').length"), 0)     # the newest day is open
        # a scrubbed chart says which day it's on, and gives the average back afterwards
        self.go("#/progress", 1.0)
        if q("document.querySelectorAll('.trend-big .trend-day').length") > 1:
            q("const w = document.querySelector('.trend-big'); w.focus(); w.dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowLeft', bubbles: true})); true")
            self.assertTrue(q("!!document.querySelector('.read-when a')"))
        if q("document.querySelectorAll('.metric-tabs button').length") > 1:
            q("document.querySelectorAll('.metric-tabs button')[1].click(); true")
            time.sleep(0.5)                                    # the old chart must not write its number back
            self.assertEqual(q("document.querySelector('.read-val b').textContent"), q("document.querySelector('.metric-tabs button.on .tab-val b').textContent"))
            self.assertIn(q("document.querySelector('.metric-tabs button.on .tab-name').textContent"), q("document.querySelector('.read-name').textContent"))
        # Compare opens on a pair by itself; picking, swapping and clearing keep the address in step
        self.go("#/compare", 1.5)
        c.wait(t, "document.querySelectorAll('.pick-one.on').length === 2 && !!document.querySelector('.cmp-scene .thin-curve')", timeout=20)
        self.assertEqual(q("[...document.querySelectorAll('.pick-one.on b')].map((b) => b.textContent).sort().join('')"), "AB")
        q("document.querySelector('.pick-one:not(.on)').click(); true")
        self.assertEqual(q("decodeURIComponent(location.hash.split('k=')[1]).split(',').length"), 3)
        before = q("location.hash")
        q("document.querySelector('.swap').click(); true")
        self.assertNotEqual(q("location.hash"), before)
        c.wait(t, "!!document.querySelector('.cmp-scene .lined button')", timeout=20)
        q("document.querySelector('.cmp-scene .lined [data-v=takeaway]').click(); true")
        self.assertIn("align=takeaway", q("location.hash"))
        q("[...document.querySelectorAll('#pick button')].find((b) => b.textContent === 'Clear').click(); true")
        time.sleep(0.5)
        self.assertEqual((q("location.hash"), q("document.querySelectorAll('.pick-one.on').length")), ("#/compare?align=takeaway", 0))
        # the goals' picture follows the numbers before they're saved
        self.go("#/settings", 1.0)
        was = q("document.querySelector('.gp-wedge').getAttribute('d')")
        q("const f = document.querySelector('form.goals-form').elements.face_tol_deg; f.value = 5; f.dispatchEvent(new Event('input', {bubbles: true})); true")
        self.assertNotEqual(q("document.querySelector('.gp-wedge').getAttribute('d')"), was)
        self.assertGreater(q("document.querySelectorAll('.bag-club').length"), 10)
        self.assertEqual([m for m in c.console if "EXCEPTION" in m], [])

    def test_11c_lab_strip_charts(self):
        """The Lab's strip charts: one column per swing, moved and opened with the keyboard, on Sessions and Sensor health."""
        c, t = self.chrome, self.tab
        q = lambda e: c.eval(t, e)
        key = lambda k: q("document.querySelector('.strip-plot').dispatchEvent(new KeyboardEvent('keydown', {key: '%s', bubbles: true})); true" % k)
        for page in ("#/lab/sessions", "#/lab/health"):
            self.go(page, 1.0)
            c.wait(t, "!!document.querySelector('.strip-plot svg')", timeout=20)
            self.assertFalse(q("[...document.querySelectorAll('.strip-plot rect')].some((r) => +r.getAttribute('width') < 0)"))
            newest = q("document.querySelector('.strip-chart').textContent")
            key("ArrowLeft")
            self.assertNotEqual(q("document.querySelector('.strip-chart').textContent"), newest)
            self.assertNotIn("null", q("document.querySelector('.strip-read').textContent"))
            href = q("document.querySelector('.strip-chart a').getAttribute('href')")
            self.assertTrue(href.startswith("#/lab/s/"), href)      # the Lab opens the engineering view
            key("Enter")
            time.sleep(0.6)
            self.assertEqual(q("location.hash"), href)
        self.assertEqual([m for m in c.console if "EXCEPTION" in m], [])

    def test_12_three_lazy_and_fallback(self):
        v2 = next(x for x in self.swings if x.get("board") == "v2")
        url = f"{self.base}/#/progress"
        three = "performance.getEntriesByType('resource').some(e => e.name.includes('/vendor/three/'))"
        with Chrome(fake_camera=False) as c:
            t = c.open(url)
            c.wait(t, "!!document.querySelector('#main > .page')")
            for h_ in ("#/swings", "#/progress", "#/lab/record"):
                c.eval(t, f"location.hash = {json.dumps(h_)}; true")
                time.sleep(0.8)
            self.assertFalse(c.eval(t, three), "three.js must only load with a replay or the 3D club on Today")
            c.eval(t, "localStorage.removeItem('swinglab_replay'); localStorage.removeItem('swinglab_media'); true")
            c.eval(t, f"location.hash = '#/s/{v2['session']}/{v2['swing']}'; true")
            c.wait(t, "!!document.querySelector('.media-3d canvas, .media-3d svg.simple-replay')", timeout=30)
            if c.eval(t, "!!document.querySelector('.media-3d canvas')"):
                self.assertTrue(c.eval(t, three))
        # no WebGL: the 3D view falls back to the Simple view, with a note
        with Chrome(fake_camera=False, extra=("--disable-3d-apis", "--disable-webgl", "--disable-gpu")) as c:
            t = c.open(f"{self.base}/#/s/{v2['session']}/{v2['swing']}")
            c.wait(t, "!!document.querySelector('.media-3d svg.simple-replay')", timeout=30)
            self.assertIn("3D view unavailable", c.eval(t, "document.querySelector('.media-caption').textContent"))
            self.assertFalse(c.eval(t, "!!document.querySelector('.media-3d canvas')"))

    def test_12b_looks_and_the_club(self):
        """The switch in the top bar changes the look at once and is remembered; Today draws the club in 3D."""
        with Chrome(fake_camera=False) as c:
            t = c.open(f"{self.base}/#/progress")
            c.wait(t, "!!document.querySelector('#main > .page')")
            look = "document.documentElement.dataset.theme"
            first = c.eval(t, look)
            self.assertIn(first, ("light", "dark"))              # "match device" is worked out, never left empty
            other = "dark" if first == "light" else "light"
            bg = c.eval(t, "getComputedStyle(document.body).backgroundColor")
            c.eval(t, "document.querySelector('[data-look-switch]').click(); true")
            self.assertEqual([c.eval(t, look), c.eval(t, "localStorage.getItem('swinglab_theme')")], [other, other])
            self.assertNotEqual(c.eval(t, "getComputedStyle(document.body).backgroundColor"), bg)
            self.assertEqual(c.eval(t, "document.querySelector('[data-look-switch]').getAttribute('aria-checked')"), str(other == "dark").lower())
            # no real GPU here: Today keeps the still of the club, unless told to draw it anyway
            c.eval(t, "localStorage.removeItem('swinglab_hero3d'); location.hash = '#/'; true")
            c.wait(t, "!!document.querySelector('.home-hero .hero-still')")
            self.assertGreater(c.eval(t, "document.querySelectorAll('.gauges [data-metric]').length"), 2)
            if not c.eval(t, "!!document.createElement('canvas').getContext('webgl')"):
                return
            c.eval(t, "localStorage.setItem('swinglab_hero3d', '1'); location.hash = '#/swings'; true")
            time.sleep(0.5)
            c.eval(t, "location.hash = '#/'; true")
            c.wait(t, "!!document.querySelector('.club3d.on canvas')", timeout=40)
            c.eval(t, "document.querySelector('.apart button').click(); true")
            self.assertEqual(c.eval(t, "document.querySelector('.apart button').textContent"), "Put it back")
            c.eval(t, "location.hash = '#/swings'; true")         # leaving frees it
            c.wait(t, "!!document.querySelector('.page-swings')")
            self.assertEqual([m for m in c.console if "EXCEPTION" in m or "rror" in m], [])

    def test_12c_swing_stage(self):
        """Leaving a swing while it loads, the look changing under a loading replay, the tiles as buttons, slow at impact."""
        v2 = next(x for x in self.swings if x.get("board") == "v2")
        page = f"#/s/{v2['session']}/{v2['swing']}"
        with Chrome(fake_camera=False) as c:
            t = c.open(f"{self.base}/#/swings")
            c.wait(t, "!!document.querySelector('.page-swings')")
            c.eval(t, "localStorage.setItem('swinglab_replay', '3d'); true")
            # left at once: the address bar and the page stay where the player went
            c.eval(t, f"location.hash = '{page}?play=1'; setTimeout(() => {{ location.hash = '#/progress'; }}, 30); true")
            time.sleep(2.5)
            self.assertEqual(c.eval(t, "location.hash"), "#/progress")
            self.assertEqual(c.eval(t, "document.querySelectorAll('.page-progress').length + ',' + document.querySelectorAll('.stage').length"), "1,0")
            # the look switched while the replay loads
            c.eval(t, f"location.hash = '{page}'; true")
            c.wait(t, "!!document.querySelector('.stage')")
            c.eval(t, "document.querySelector('[data-look-switch]').click(); true")
            c.wait(t, "!!document.querySelector('.replay3d canvas, .replay-simple, .media-3d svg')", timeout=40)
            # a tile shows its moment in the replay
            c.eval(t, "document.querySelector('.gauges [data-metric=face]').click(); true")
            c.wait(t, "document.querySelector('.curve-labels button:last-child').classList.contains('on')", timeout=40)
            self.assertEqual(c.eval(t, "document.querySelector('.slow-btn').getAttribute('aria-pressed')"), "true")
            c.eval(t, "document.querySelector('.slow-btn').click(); true")
            self.assertEqual(c.eval(t, "document.querySelector('.slow-btn').getAttribute('aria-pressed') + localStorage.getItem('swinglab_slow')"), "false0")
            # another level of detail keeps the place on the page
            c.eval(t, "window.scrollTo(0, 500); true")
            c.eval(t, "[...document.querySelectorAll('.detail-seg button')].find((b) => !b.classList.contains('on')).click(); true")
            time.sleep(2)
            self.assertGreater(c.eval(t, "window.scrollY"), 300)
            # a goal faster than the swing still fits on the dial
            top = c.eval(t, """import('/ui/gauges.js').then((g) => { const el = g.gaugeTile('speed', {board: 'v2', v2_speed_c_mps: 30},
                {goals: {speed_target_mph: 90, face_tol_deg: 2, tempo_ratio: 3, tempo_tol_pct: 8}, day: []});
                return [...el.querySelectorAll('text')].pop().textContent; })""")
            self.assertEqual(top, "140")
            self.assertEqual([m for m in c.console if "EXCEPTION" in m or "rror" in m], [])

    def test_12d_real_ball(self):
        """The ball flight: in the open under the player's own label, for a real ball and with its ±. The replay flies it."""
        v2 = next(x for x in self.swings if x.get("board") == "v2")
        with Chrome(fake_camera=False) as c:
            t = c.open(f"{self.base}/#/swings")
            c.wait(t, "!!document.querySelector('.page-swings')")
            c.eval(t, "localStorage.setItem('swinglab_replay', '3d'); true")
            c.eval(t, f"location.hash = '#/s/{v2['session']}/{v2['swing']}'; true")
            c.wait(t, "!!document.querySelector('.shot-card [data-shot=yes]')", timeout=40)
            c.wait(t, "document.querySelectorAll('.replay-bar [data-v=impact]').length > 0", timeout=60)
            c.wait(t, "document.querySelector('.contact').dataset.contact !== 'loading'", timeout=20)
            self.assertEqual(c.eval(t, "document.querySelector('.shot-card .band-head').innerText.replace(/\\s+/g, ' ')"), "Ball flight predicted based on swing data")
            c.wait(t, "!!document.querySelector('.replay-bar [data-v=shot]')", timeout=20)
            num = lambda k: float(c.eval(t, f"document.querySelector('[data-num={k}] b').textContent.replace(',', '')"))
            self.assertRegex(c.eval(t, "document.querySelector('.shot-lead').textContent"), r"real golf ball .*not the foam or plastic one.*weighs 82 g.*your \d+ mph counts as the \d+ mph.*No launch monitor")
            # no speed to speak of: nothing to watch; a swing without a replay has no button at all; a face the board lost: no shot
            low = c.eval(t, f"""Promise.all([import('/ui/shotcard.js'), fetch('/api/swings').then((r) => r.json())]).then(async ([m, d]) => {{
                const sw = d.swings.find((x) => x.session === '{v2['session']}' && x.swing === {v2['swing']}), metal = {{...sw, v2_head: 'c-steel'}};
                const slow = m.shotCard({{...metal, v2_speed_c_mps: 5, v2_dyn_loft_deg: -5, v2_attack_deg_experimental: -8}}, {{onwatch() {{}}}});
                return [slow.el.querySelector('button').disabled, !m.shotCard(metal, {{onwatch: null}}).el.querySelector('button'), !!m.shotCard({{...sw, v2_face_deg: 81}}, {{}}).el.querySelector('[data-shot=none]')].join(); }})""")
            self.assertEqual(low, "true,true,true")
            # a compared swing's club stays in the picture at Impact
            apart = c.eval(t, f"""(async () => {{
                const {{makeReplay3D}} = await import('/replay/replay3d.js'), o = await (await fetch('/api/v2orient/{v2['session']}/{v2['swing']}')).json();
                const r = await makeReplay3D(o, {{events: o.events, t: o.events.impact}});
                r.el.style.cssText = 'position:fixed;left:0;top:0;width:480px;height:270px;z-index:99'; document.body.append(r.el);
                const other = {{...o, events: {{...o.events, impact: o.events.impact - 2}}}};
                const shot = async () => {{ await new Promise((f) => setTimeout(f, 1200)); r.draw(o.events.impact); return new Promise((f) => requestAnimationFrame(() => f(r.el.querySelector('canvas').toDataURL()))); }};
                r.preset('impact:above'); const alone = await shot(), again = await shot();
                r.setGhost(other, '#d9a441'); const both = await shot();
                r.dispose(); r.el.remove(); return [alone.length > 5000, alone === again, alone !== both].join(); }})()""")
            self.assertEqual(apart, "true,true,true")
            # a hit still going down takes a divot: there just after it and to the end, the same played or sought, and none for a flat one
            divot = c.eval(t, f"""(async () => {{
                const {{makeReplay3D}} = await import('/replay/replay3d.js'), o = await (await fetch('/api/v2orient/{v2['session']}/{v2['swing']}')).json();
                const n = o.t_ms.filter((x) => x <= o.events.impact).length, T = o.t_ms.slice(0, n), I = T[n - 1], D = Array.from({{length: 125}}, (_, i) => 2 * i + 2);
                const track = {{...o, events: {{...o.events, impact: I}}, t_ms: T, q: o.q.slice(0, n), hit: true, tee_in: 0, path_deg: 5, descent_deg: 3, low_point_in: 3, head_at: T.map((x) => [Math.max(-1, (x - I) * .03), 0, 0]),
                  after: {{t_ms: D.map((d) => I + d), q: D.map(() => o.q[n - 1]), head_at: D.map((d) => [d < 40 ? d * .03 : 1.2 - (d - 40) * .007, 0, d * .002])}}}};
                const run = async (x, times) => {{
                  const r = await makeReplay3D(x, {{t: I}}), out = []; r.el.style.cssText = 'position:fixed;left:0;top:0;width:480px;height:270px;z-index:99'; document.body.append(r.el); r.preset('path'); r.setAddress(false);
                  await new Promise((f) => setTimeout(f, 1200));
                  for (const d of times) {{ r.draw(I + d); out.push(await new Promise((f) => requestAnimationFrame(() => f(r.el.querySelector('canvas').toDataURL())))); }}
                  r.dispose(); r.el.remove(); return out; }};
                const a = await run(track, [6, 245, 6]), b = await run({{...track, descent_deg: 1}}, [6, 245]);
                return [a[0] !== b[0], a[1] !== b[1], a[0] === a[2]].join(); }})()""")
            self.assertEqual(divot, "true,true,true")
            # a ball on a tee is drawn at its height; one said to lie on the mat as before
            tee = c.eval(t, f"""(async () => {{
                const {{makeReplay3D}} = await import('/replay/replay3d.js'), o = await (await fetch('/api/v2orient/{v2['session']}/{v2['swing']}')).json(), out = [];
                for (const tee_in of [null, 0, 1.4]) {{
                  const r = await makeReplay3D({{...o, tee_in}}, {{events: o.events, t: o.events.impact, ball: true}}); r.el.style.cssText = 'position:fixed;left:0;top:0;width:480px;height:270px;z-index:99'; document.body.append(r.el);
                  r.preset('impact:face-on'); await new Promise((f) => setTimeout(f, 1200)); r.draw(o.events.impact - 6);
                  out.push(await new Promise((f) => requestAnimationFrame(() => f(r.el.querySelector('canvas').toDataURL())))); r.dispose(); r.el.remove(); }}
                return [out[0] === out[1], out[1] !== out[2]].join(); }})()""")
            self.assertEqual(tee, "true,true")
            carry = num("carry")
            self.assertGreater(carry, 20)
            self.assertIn("±", c.eval(t, "document.querySelector('[data-num=carry]').textContent"))
            c.eval(t, "[...document.querySelectorAll('.shot button')].find((b) => b.textContent === 'Watch it fly').click(); true")
            c.wait(t, "(document.querySelector('.replay-read') || {}).textContent.startsWith('Carry')", timeout=60)
            self.assertIn(f"Carry {carry:.0f} yd", c.eval(t, "document.querySelector('.replay-read').textContent"))
            c.eval(t, "[...document.querySelectorAll('.replay-bar button')].find((b) => b.dataset.v === 'face-on').click(); true")
            c.wait(t, "document.querySelector('.replay-read').textContent.startsWith('Face')", timeout=20)
            self.assertEqual([m for m in c.console if "EXCEPTION" in m or "rror" in m], [])

    def test_12d2_the_apps_ball_flight(self):
        """The phone app's packed replay flies the same ball as the swing page, and shows another swing beside it."""
        page = Path(__file__).resolve().parents[2] / "app" / "swing_lab_app" / "assets" / "replay" / "index.html"
        v2 = next(x for x in self.swings if x.get("board") == "v2")
        track = self.get(f"/api/v2orient/{v2['session']}/{v2['swing']}")
        with Chrome(fake_camera=False) as c:
            t = c.open(f"{self.base}/#/s/{v2['session']}/{v2['swing']}")
            c.wait(t, "!!document.querySelector('.shot-card [data-shot=yes]')", timeout=40)
            site = c.eval(t, f"import('/flight/shot.js').then(({{simulate}}) => (simulate({json.dumps(v2)}, {{toe: .01, high: -.005}}).flight.carry / .9144).toFixed(0))")
            t = c.open(page.as_uri())
            c.wait(t, "typeof replayOpen === 'function'", timeout=20)
            ask = {"track": {k: x for k, x in track.items() if k != "head"}, "look": "light", "ball": True, "spot": {"toe": 10, "high": -5}, "swing": v2, "view": "shot"}
            c.eval(t, f"window.said = []; window.App = {{postMessage: (x) => said.push(x)}}; replayOpen({json.dumps(ask)}); true")
            c.wait(t, "said.length > 0", timeout=60)
            self.assertEqual(c.eval(t, "said.join()"), "ready")
            self.assertEqual(c.eval(t, "document.querySelector('#shot [data-num=carry] b').textContent"), site)
            self.assertIn("predicted based on swing data", c.eval(t, "document.querySelector('#shot').innerText"))
            c.wait(t, "(document.querySelector('.replay-read') || {}).textContent.startsWith('Carry')", timeout=60)
            c.eval(t, "document.querySelector('#cams [data-v=impact]').click(); document.querySelector('#near [data-v=down-the-line]').click(); true")
            self.assertEqual(c.eval(t, "[document.querySelector('#shot').hidden, document.querySelector('#near').hidden].join()"), "true,false")
            c.eval(t, f"document.querySelector('#other').click(); replayGhost({{track: {json.dumps(ask['track'])}, name: 'swing 2'}}); true")
            self.assertEqual(c.eval(t, "said.join() + document.querySelector('#other').textContent"), "ready,compareCompared with swing 2 (tap to stop)")
            c.eval(t, f"replayOpen({json.dumps(dict(ask, swing=dict(v2, v2_face_deg=81)))}); true")          # a face the club lost: no flight, and it says so
            c.wait(t, "said.length > 2", timeout=60)
            self.assertIn("can't be worked out", c.eval(t, "document.querySelector('#note').textContent"))
            self.assertEqual(c.eval(t, "[!!document.querySelector('#cams [data-v=shot]'), document.querySelector('#near').hidden, document.querySelector('#more').hidden].join()"), "false,true,false")
            self.assertEqual([m for m in c.console if "EXCEPTION" in m], [])

    def test_12e_real_ball_before_the_replay(self):
        """The estimate opens with no replay loaded (a video on show, no recording): setShot must not need one."""
        v2 = next(x for x in self.swings if x.get("board") == "v2")
        with Chrome(fake_camera=False) as c:
            t = c.open(f"{self.base}/#/swings")
            c.wait(t, "!!document.querySelector('.page-swings')")
            said = c.eval(t, f"""(async () => {{
                const [{{shotCard}}, {{makeMedia}}, {{S}}] = await Promise.all([import('/ui/shotcard.js'), import('/ui/media.js'), import('/core/state.js')]);
                const sw = (await (await fetch('/api/swings')).json()).swings.find((x) => x.session === '{v2['session']}' && x.swing === {v2['swing']});
                const m = await makeMedia({{sw, csw: sw, pts: [[0, 1], [1, 2]], v2: false, detail: 'simple', labHref: '#'}});
                const el = shotCard({{...sw, v2_head: 'c-steel'}}, {{onshot: m.setShot}}).el;
                return !!el.querySelector('[data-num=carry]'); }})()""")
            self.assertTrue(said)

    def test_12f_the_mark_follows_the_picture(self):
        """While a video plays the playhead is at the picture on the screen, not at video.currentTime, which runs behind it."""
        with Chrome(fake_camera=False) as c:
            t = c.open(f"{self.base}/#/swings")
            c.wait(t, "!!document.querySelector('.page-swings')")
            got = c.eval(t, """(async () => {
                const { Player } = await import('/ui/player.js');
                let shown = null;
                const video = Object.assign(new EventTarget(), { currentTime: 0, play: async () => {}, pause() {}, cancelVideoFrameCallback() { shown = null; },
                    requestVideoFrameCallback(f) { shown = f; return 1; } });
                const frameTimes = Array.from({ length: 480 }, (_, i) => i / 240);
                const p = new Player({ pts: [[0, 1], [3000, 1]], sw: { tempo_peak_ms: 2200 }, video, pick: { fps: 240, impact_ms: 1000 }, frameTimes });
                const show = (at, late) => { video.currentTime = at - late; const f = shown; shown = null; f(0, { mediaTime: at }); return Math.round(p.t); };
                p.play();
                const out = [show(0.95, .02), show(1, .09)];
                p.pause();                                   // the last picture comes just after the pause, and is the last one asked for
                out.push(show(1.025, .02), shown === null);
                return out; })()""")
            self.assertEqual(got, [2150, 2200, 2225, True])

    def test_13_club_picker(self):
        """Record and Start recording offer the standard clubs; an added club is saved on the Mac and offered again."""
        c, t = self.chrome, self.tab
        c.viewport(t, 1440, 900, mobile=False)
        c.eval(t, "location.reload(); true")              # fresh settings cache
        c.wait(t, "!!document.querySelector('#main > .page')")
        self.go("#/lab/record", 1.0)
        sel = "document.querySelector('#main .field select[aria-label=Club]')"
        opts = c.eval(t, f"[...{sel}.options].map(o => o.value)")
        for club in ["Driver", "3 Wood", "4 Hybrid", "7 Iron", "Pitching Wedge", "Approach Wedge", "Sand Wedge", "Lob Wedge", "Putter"]:
            self.assertIn(club, opts)
        self.assertEqual(opts[-1], "__add__")
        self.assertEqual(len([o for o in opts if "wedge" in o.lower()]), 4)          # no duplicate spellings from old sessions
        c.eval(t, f"const s = {sel}; s.value = '__add__'; s.dispatchEvent(new Event('change')); true")
        self.assertFalse(c.eval(t, f"{sel}.parentElement.querySelector('span.row').hidden"))
        c.eval(t, f"const r = {sel}.parentElement.querySelector('span.row'); r.querySelector('input').value = 'Test 60 Wedge'; r.querySelector('button').click(); true")
        c.wait(t, f"{sel}.value === 'Test 60 Wedge'", timeout=10)
        ui = self.get("/api/settings")["ui"]
        self.assertIn("Test 60 Wedge", ui["clubs"])
        self.assertEqual(ui["last_club"], "Test 60 Wedge")
        # the Player's Start recording sheet offers it too, already selected
        c.eval(t, "location.reload(); true")
        c.wait(t, "!!document.querySelector('#main > .page')")
        self.go("#/", 0.5)
        c.eval(t, "[...document.querySelectorAll('button')].find(b => b.textContent.includes('Start recording')).click(); true")
        c.wait(t, "!!document.querySelector('dialog.sheet[open] select[aria-label=Club]')", timeout=10)
        time.sleep(0.5)
        self.assertEqual(c.eval(t, "document.querySelector('dialog.sheet[open] select[aria-label=Club]').value"), "Test 60 Wedge")
        c.eval(t, "document.querySelector('dialog.sheet .sheet-head button').click(); true")
        # an added club can be removed (two clicks); standard clubs can't
        self.go("#/lab/record", 1.0)
        rm = f"[...{sel}.parentElement.querySelectorAll('button')].find(b => /Remove|remove/.test(b.textContent))"
        self.assertTrue(c.eval(t, f"{rm}.offsetParent !== null"))
        c.eval(t, f"{rm}.click(); true")
        self.assertEqual(c.eval(t, f"{rm}.textContent"), "Click again to remove")
        self.assertIn("Test 60 Wedge", self.get("/api/settings")["ui"]["clubs"])     # not yet
        c.eval(t, f"{rm}.click(); true")
        c.wait(t, f"{sel}.value === 'Approach Wedge'", timeout=10)
        self.assertNotIn("Test 60 Wedge", c.eval(t, f"[...{sel}.options].map(o => o.value)"))
        self.assertTrue(c.eval(t, f"{rm}.offsetParent === null"))
        self.assertEqual(self.get("/api/settings")["ui"]["clubs"], [])
        self.post("/api/settings", {"ui": {"clubs": [], "last_club": None}})

    def test_14_club_specs(self):
        """Settings > Clubs: own length / loft / lie per club, typical values otherwise; the replay uses them."""
        v2 = next(x for x in self.swings if x.get("board") == "v2")
        o = self.get(f"/api/v2orient/{v2['session']}/{v2['swing']}")
        self.assertEqual(o["club"]["source"], "typical")                     # the simulated sessions are "7iron"
        self.assertEqual((o["club"]["name"], o["club"]["length_in"], o["club"]["lie_deg"]), ("7 Iron", 37.0, 62.5))
        self.assertAlmostEqual(o["club"]["length_m"], (37.0 - 4.0) * 0.0254, places=4)
        s = self.get("/api/settings")
        self.assertEqual(len(s["club_typical"]), 16)
        # bad values are refused, nothing saved
        self.assertFalse(self.post("/api/settings", {"club_specs": {"7 Iron": {"length_in": 99}}})["ok"])
        self.assertFalse(self.post("/api/settings", {"hands_in": 40})["ok"])
        self.assertFalse(self.post("/api/settings", {"head_model": "../../etc/passwd"})["ok"])
        self.assertEqual(self.get("/api/settings")["club_specs"], {})
        r = self.post("/api/settings", {"club_specs": {"7 Iron": {"length_in": 36.5, "loft_deg": 33, "lie_deg": 61}}, "hands_in": 3})
        self.assertTrue(r["ok"], r)
        o = self.get(f"/api/v2orient/{v2['session']}/{v2['swing']}")
        self.assertEqual((o["club"]["source"], o["club"]["length_in"], o["club"]["loft_deg"], o["club"]["lie_deg"]), ("yours", 36.5, 33, 61))
        self.assertAlmostEqual(o["club"]["length_m"], 33.5 * 0.0254, places=4)
        # the Settings page asks only for a length (loft, lie and the hands use the standard values);
        # saving there keeps just the length, and emptying it goes back to standard
        c, t = self.chrome, self.tab
        c.viewport(t, 1440, 900, mobile=False)
        c.eval(t, "location.reload(); true")
        c.wait(t, "!!document.querySelector('#main > .page')")
        self.go("#/settings", 1.0)
        c.wait(t, "!!document.querySelector('.spec-table')", timeout=10)
        row = "document.querySelector('.spec-table tr[data-key=\"7iron\"]')"
        self.assertEqual(c.eval(t, f"[...{row}.querySelectorAll('input')].map(i => i.value)"), ["36.5"])
        self.assertEqual(c.eval(t, f"{row}.querySelector('.tag').textContent"), "yours")
        self.assertEqual(c.eval(t, "document.querySelector('.spec-table tr[data-key=\"driver\"] input').placeholder"), "45.5")
        self.assertFalse(c.eval(t, "/Hands from the grip end|Loft \\(|Lie \\(/.test(document.querySelector('form.club-specs').textContent)"))
        c.eval(t, f"{row}.querySelector('input').value = '36'; document.querySelector('form.club-specs').requestSubmit(); true")
        time.sleep(1)
        self.assertEqual(self.get("/api/settings")["club_specs"]["7iron"], {"name": "7 Iron", "length_in": 36.0})
        c.eval(t, f"{row}.querySelector('input').value = ''; document.querySelector('form.club-specs').requestSubmit(); true")
        c.wait(t, f"{row}.querySelector('.tag').textContent === 'standard'", timeout=10)
        self.assertEqual(self.get("/api/settings")["club_specs"], {})
        c.viewport(t, 390, 844, mobile=True)
        time.sleep(0.5)
        self.assertLessEqual(c.eval(t, "document.documentElement.scrollWidth"), 390)
        c.viewport(t, 1400, 1000)
        self.post("/api/settings", {"hands_in": None})

    def test_15_head_model(self):
        """A clubhead STL + frame file in hardware/cad is listed, simplified, served, and drawn by the replay."""
        sys.path.insert(0, str(HERE.parent))
        import headmodel
        cad = self.tmp / "hardware" / "cad" / "vtest"
        cad.mkdir(parents=True, exist_ok=True)
        # a 70 x 8 x 40 mm box standing on the ground, face toward +y (build_head.py's frame)
        x0, x1, y0, y1, z0, z1 = 0, 70, -8, 0, 0, 40
        P = [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
        quads = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
        tris = [t for a, b, c_, d in quads for t in ((a, b, c_), (a, c_, d))]
        import struct
        with open(cad / "head_box.stl", "wb") as f:
            f.write(b"test box".ljust(80, b" ") + struct.pack("<I", len(tris)))
            for t_ in tris:
                f.write(struct.pack("<12fH", 0, 0, 0, *P[t_[0]], *P[t_[1]], *P[t_[2]], 0))
        (cad / "head_box.json").write_text(json.dumps({
            "kind": "clubhead", "name": "Test box", "parts": ["head_box.stl"], "units": "mm",
            "shaft_axis_point": [0, -4, 0], "shaft_axis_dir": [-0.4617, 0, 0.887], "face_normal": [0, 0.848, 0.53],
            "face_centre": [35, 0, 20], "loft_deg": 32, "lie_deg": 62.5}))
        # where the sensor sits: a pose file that names the frame file (chip 10 mm behind the face centre)
        self.assertIsNone(headmodel.meta(cad.parent, "vtest/head_box.json")["sensor"])
        pose = {"kind": "sensor_pose", "head": "test", "heads": ["other.json"], "units": "mm", "chip_centre": [35, -10, 20],
                "in_sensor_axes": {"shaft": [0, 1, 0], "face": [0, 0, -1], "sensor_to_face_m": [0.0, 0.0, -0.010]}}
        (cad / "sensor_pose_test.json").write_text(json.dumps(pose))
        self.assertIsNone(headmodel.sensor_pose(cad.parent, "vtest/head_box.json"))      # names another head
        (cad / "sensor_pose_bad.json").write_text('{"kind": "sensor_pose", "heads": ["head_box.json"]}')
        (cad / "sensor_pose_test.json").write_text(json.dumps(dict(pose, heads=["head_box.json"])))
        for bad in ({"chip_centre": ["x", 0, 0]}, {"chip_centre": [1, 2]}, {"heads": 5}, {"in_sensor_axes": None},
                    {"in_sensor_axes": dict(pose["in_sensor_axes"], sensor_to_face_m=[0, 0, -10])},       # mm, not m
                    {"in_sensor_axes": dict(pose["in_sensor_axes"], face=[0, 0, 0])}):
            (cad / "sensor_pose_bad.json").write_text(json.dumps(dict(pose, heads=["head_box.json"], **{k: v for k, v in bad.items() if k != "heads"})
                                                                 if "heads" not in bad else dict(pose, **bad)))
            self.assertIsNone(headmodel._read_pose(cad / "sensor_pose_bad.json"), bad)
        m = headmodel.meta(cad.parent, "vtest/head_box.json")
        self.assertEqual(m["sensor"]["sensor_to_face_m"], [0.0, 0.0, -0.010])
        self.assertAlmostEqual(sum((a - b) ** 2 for a, b in zip(m["sensor"]["centre"], m["face_centre"])) ** 0.5, 0.010, places=4)
        self.assertLess(m["sensor"]["centre"][2], m["face_centre"][2])                    # behind the face
        r = self.get("/api/headmodels")
        self.assertEqual([m["id"] for m in r["models"]], ["vtest/head_box.json"])
        self.assertTrue(r["models"][0]["sensor"])
        self.assertFalse(r["models"][0]["frame_assumed"])
        raw = urllib.request.urlopen(self.base + "/api/headmodel/mesh?id=vtest/head_box.json").read()
        self.assertEqual(raw[:4], b"GPH1")
        nv, nt = struct.unpack_from("<II", raw, 4)
        self.assertEqual((nv, nt), (8, 12))
        self.assertEqual(len(raw), 12 + nv * 12 + nt * 12)
        # in the club frame the shaft axis point is the origin and the face points along +Z (with loft toward +Y)
        fr = json.loads((cad / "head_box.json").read_text())
        n = headmodel.dir_to_club(fr, fr["face_normal"])
        self.assertAlmostEqual(n[0], 0, places=3)
        self.assertGreater(n[2], 0.8)
        self.assertEqual(headmodel.to_club(fr, fr["shaft_axis_point"]), (0.0, 0.0, 0.0))
        with self.assertRaises(urllib.error.HTTPError):
            urllib.request.urlopen(self.base + "/api/headmodel/mesh?id=vtest/../../x.json")
        # the replay draws it (no "not loaded" note) and shows the readouts
        v2 = next(x for x in self.swings if x.get("board") == "v2")
        self.assertEqual(self.get(f"/api/v2orient/{v2['session']}/{v2['swing']}")["head"]["name"], "Test box")
        with Chrome(fake_camera=False) as c:
            t = c.open(f"{self.base}/#/")
            c.wait(t, "!!document.querySelector('#main > .page')")
            c.eval(t, "localStorage.setItem('swinglab_media', '3d'); localStorage.setItem('swinglab_replay', '3d'); true")
            c.eval(t, f"location.hash = '#/s/{v2['session']}/{v2['swing']}'; true")
            c.wait(t, "!!document.querySelector('.media-3d canvas, .media-3d svg.simple-replay')", timeout=30)
            if c.eval(t, "!!document.querySelector('.media-3d canvas')"):
                c.wait(t, "/Head: Test box/.test(document.querySelector('.media-caption').textContent)", timeout=20)
                cap = c.eval(t, "document.querySelector('.media-caption').textContent")
                self.assertRegex(cap, r"In the head, from the CAD:\s+middle of the face\.")     # no sensor marker:
                self.assertEqual(c.eval(t, "document.querySelectorAll('.media-caption .mark-dot').length"), 1)
                self.assertNotIn("not calibrated", cap)          # this swing's sensor wasn't in a head
                self.assertNotIn("not loaded", c.eval(t, "document.querySelector('.media-caption').textContent"))
                self.assertRegex(c.eval(t, "document.querySelector('.replay-read').textContent"), r"Face .*Loft .*Shaft lean .*Lie")
                for cam in ("Impact", "Down the line", "Above", "Face-on"):
                    c.eval(t, f"[...document.querySelectorAll('.replay-bar button')].find(b => b.textContent === {json.dumps(cam)}).click(); true")
                c.eval(t, "const s = document.querySelector('.replay-tools select'); s.selectedIndex = 1; s.dispatchEvent(new Event('change')); true")
                time.sleep(1.5)
                # 3D and Simple picked in quick succession: the last one counts, not the slowest to load
                c.eval(t, "{ const b = [...document.querySelectorAll('.replay-options button')], p = (n) => b.find(x => x.textContent === n).click(); p('Simple'); p('3D'); p('Simple'); } true")
                time.sleep(3)
                self.assertEqual(c.eval(t, "document.querySelector('.media-3d').children.length + ' ' + document.querySelectorAll('.media-3d .replay3d canvas').length + ' ' + document.querySelector('.replay-options .on').textContent"), "1 0 Simple")
                errs = [m for m in c.console if "EXCEPTION" in m or "rror" in m]
                self.assertEqual(errs, [])

    @unittest.skipUnless((REAL / "hardware" / "cad" / "v2.2 mockup" / "sensor_pose_v2.2.json").exists(), "no v2.2 CAD on this Mac")
    def test_16_swing_in_the_head(self):
        """A simulated swing with the sensor in the v2.2 head: CAD stand-in on the board, drawn face to the target."""
        sys.path.insert(0, str(HERE.parent))
        import make_v2_sessions as mk
        import orient
        src = REAL / "hardware" / "cad" / "v2.2 mockup"
        pose = json.loads((src / "sensor_pose_v2.2.json").read_text())
        cad = self.tmp / "hardware" / "cad" / "v2.2 mockup"
        cad.mkdir(parents=True, exist_ok=True)
        shutil.copy(src / "sensor_pose_v2.2.json", cad)
        (cad / "tri.stl").write_text("solid t\nfacet normal 0 1 0\nouter loop\nvertex 0 0 0\nvertex 80 0 0\nvertex 40 -10 50\nendloop\nendfacet\nendsolid t\n")
        frame = json.loads((src / "head_7iron_v2.2_B.json").read_text())
        (cad / "head_7iron_v2.2_B.json").write_text(json.dumps(dict(frame, parts=["tri.stl"])))
        self.addCleanup(shutil.rmtree, cad, True)
        simdir = self.tmp / "sim"
        env = {k: v for k, v in os.environ.items() if k != "GPP_PROJECT"}
        subprocess.run([sys.executable, str(mk.SIM), "--name", "web_head", "--out", str(simdir), "--head", "v2.2", "--ball", "--seed", "51"],
                       check=True, capture_output=True, env=env)
        xoff = ",".join(str(x) for x in json.loads((simdir / "web_head_truth.json").read_text())["sensor_bias"]["a"])
        rep = simdir / "report_head.txt"
        rep.write_text(subprocess.run([str(mk.V2CLI), "--report", "--capture", "--cad", "--sensor-to-face",
                                       ",".join(str(x) for x in pose["in_sensor_axes"]["sensor_to_face_m"]), "--xl-offset", xoff,
                                       str(simdir / "web_head.csv")], check=True, capture_output=True, text=True).stdout)
        sess = mk.replay(self.tmp, rep, "7iron")
        self.addCleanup(shutil.rmtree, sess, True)
        row = next(x for x in self.get("/api/swings")["swings"] if x["session"] == sess.name)
        self.assertEqual((row["v2_aligned"], row["v2_head"]), ("cad", "v2.2"))
        o = self.get(f"/api/v2orient/{sess.name}/1")
        self.assertEqual((o["axes"]["source"], o["align"]), ("cad", {"source": "cad", "head": "v2.2", "warning": None}))
        s, n = (orient.qrotate(o["q"][0], v) for v in (o["axes"]["shaft"], pose["in_sensor_axes"]["face"]))
        self.assertGreater(n[0], 0.8)                                 # the face toward the target
        self.assertAlmostEqual(orient.DEG * __import__("math").asin(s[2]), 63.0, delta=0.5)
        self.assertAlmostEqual(orient.DEG * __import__("math").asin(n[2]), 31.0, delta=0.5)
        # the same head with its card 2 deg off, aligned by the board's own calibration: the club is drawn with those
        # directions, so it stands at its true lie and loft
        tilt = ["--head", "v2.2", "--mount-tilt-x", "2", "--mount-tilt-y", "2", "--ideal", "--seed", "52"]
        for nm, extra in (("web_tilt", []), ("web_tilt_cal", ["--mode", "v2cal"])):
            subprocess.run([sys.executable, str(mk.SIM), "--name", nm, "--out", str(simdir), *tilt, *extra], check=True, capture_output=True, env=env)
        rep = simdir / "report_tilt.txt"
        rep.write_text(subprocess.run([str(mk.V2CLI), "--report", "--capture", "--cal", str(simdir / "web_tilt_cal.csv"), "--head", "v2.2",
                                       "--board-align", "--sensor-to-face", ",".join(str(x) for x in pose["in_sensor_axes"]["sensor_to_face_m"]),
                                       str(simdir / "web_tilt.csv")], check=True, capture_output=True, text=True).stdout)
        sess2 = mk.replay(self.tmp, rep, "7iron")
        self.addCleanup(shutil.rmtree, sess2, True)
        o2 = self.get(f"/api/v2orient/{sess2.name}/1")
        self.assertEqual((o2["axes"]["source"], o2["align"]), ("cal", {"source": "cal", "head": "v2.2", "warning": None}))
        s, n = (orient.qrotate(o2["q"][0], o2["axes"][k]) for k in ("shaft", "normal"))
        self.assertAlmostEqual(orient.DEG * __import__("math").asin(s[2]), 63.0, delta=0.1)
        self.assertAlmostEqual(orient.DEG * __import__("math").asin(n[2]), 31.0, delta=0.1)
        # the v2.2 head is drawn for it even when another head is the newest
        os.utime(cad / "head_7iron_v2.2_B.json", (1, 1)); os.utime(cad / "tri.stl", (1, 1))
        self.assertEqual(self.get(f"/api/v2orient/{sess.name}/1")["head"]["sensor"]["head"], "v2.2")
        # a wrong club label doesn't change the loft read off the head
        o["club"] = dict(o["club"], loft_deg=50)
        with Chrome(fake_camera=False) as c:
            t = c.open(f"{self.base}/#/lab/s/{sess.name}/1")
            c.wait(t, "!!document.querySelector('[data-align=cad]')", timeout=20)
            self.assertIn("not a calibration", c.eval(t, "document.querySelector('[data-align=cad]').textContent"))
            r = c.eval(t, f"import('/replay/clubgeo.js').then(g => {{ const o = {json.dumps(o)}; return g.readouts(o, o.q[0]); }})")
            self.assertAlmostEqual(r["loft_deg"], 31.0, delta=0.5)
            self.assertAlmostEqual(r["lie_deg"], 63.0, delta=0.5)
            self.assertAlmostEqual(r["face_deg"], 0.0, delta=0.1)
            c.eval(t, "localStorage.setItem('swinglab_media', '3d'); localStorage.setItem('swinglab_replay', '3d'); true")
            c.eval(t, f"location.hash = '#/s/{sess.name}/1'; true")
            c.wait(t, "!!document.querySelector('.media-3d canvas, .media-3d svg.simple-replay')", timeout=30)
            if c.eval(t, "!!document.querySelector('.media-3d canvas')"):
                c.wait(t, "document.querySelectorAll('.media-caption .mark-dot').length === 2", timeout=20)
                cap = c.eval(t, "document.querySelector('.media-caption').textContent")
                self.assertRegex(cap, r"sensor,\s+middle of the face\.")
                self.assertIn("v2.2 head's CAD, not calibrated", cap.split("About this view")[0])      # always in sight
            self.assertEqual([m for m in c.console if "EXCEPTION" in m], [])

    @unittest.skipUnless((REAL / "hardware" / "cad" / "v2.2 mockup" / "sensor_pose_v2.2.json").exists(), "no v2.2 CAD on this Mac")
    def test_18_where_it_hit(self):
        """Hits with the printed head: the page shows where each was felt, takes the player's mark, and the day maps them."""
        sys.path.insert(0, str(HERE))
        import make_v2_sessions as mk
        simdir, text = self.tmp / "sim", ""
        lever = json.loads((REAL / "hardware" / "cad" / "v2.2 mockup" / "sensor_pose_v2.2.json").read_text())["in_sensor_axes"]["sensor_to_face_m"]
        env = {k: v for k, v in os.environ.items() if k != "GPP_PROJECT"} | {"GPP_PROJECT": str(REAL)}
        for i, strike in enumerate(("14,-6,0.4,1.2", "-8,5,0.4,1.0", "3,-10,0.13,1.5", None)):
            nm = f"web_hit{i}"
            subprocess.run([sys.executable, str(mk.SIM), "--name", nm, "--out", str(simdir), "--head", "v2.2", "--seed", str(60 + i),
                            *([f"--strike={strike}"] if strike else [])], check=True, capture_output=True, env=env)
            xoff = ",".join(str(x) for x in json.loads((simdir / f"{nm}_truth.json").read_text())["sensor_bias"]["a"])
            text += subprocess.run([str(mk.V2CLI), "--report", "--capture", "--cad", "--sensor-to-face", ",".join(map(str, lever)), "--xl-offset", xoff,
                                    str(simdir / f"{nm}.csv")], check=True, capture_output=True, text=True).stdout
        rep = simdir / "report_hits.txt"
        rep.write_text(text)
        sess = mk.replay(self.tmp, rep, "7iron")
        self.addCleanup(shutil.rmtree, sess, True)
        self.addCleanup((self.tmp / "data" / "strike_marks.csv").unlink, True)
        r = self.get(f"/api/strike/{sess.name}")["swings"]
        self.assertEqual([r[k]["hit"] for k in "1234"], ["yes"] * 3 + ["no"])
        self.assertEqual([r[k]["what"] for k in "123"], ["foam", "foam", "tee"])
        for k, (toe, high) in {"1": (14, -6), "2": (-8, 5), "3": (3, -10)}.items():
            self.assertAlmostEqual(r[k]["toe"], toe, delta=3)
            self.assertAlmostEqual(r[k]["high"], high, delta=3)
        self.assertEqual(r["4"]["why"], "nothing was hit")
        with Chrome(fake_camera=False) as c:
            t = c.open(f"{self.base}/#/s/{sess.name}/1")
            felt, num = "((document.querySelector('.contact-felt') || {}).textContent || '')", lambda k: c.eval(t, f"document.querySelector('[data-num={k}]').textContent")
            c.wait(t, f"{felt}.startsWith('Felt by the gyro')", timeout=40)
            self.assertRegex(num("middle"), r"From the middle1[2-9]mm1[1-7] mm toward the toe, \d+ mm low \(±9\)")
            self.assertRegex(num("turned"), r"\d\.\d° open")
            self.assertIn("a ball", num("what"))
            self.assertIn("A little off", c.eval(t, "document.querySelector('.contact .strike-say').textContent"))
            self.assertIn("no real hit has checked it", c.eval(t, felt))
            # the ball's tee: set on this hit and, asked for, on the day's others
            row = "((document.querySelector('.tee-row') || {}).textContent || '')"
            self.assertIn("The ball: not set", c.eval(t, row))
            c.eval(t, """(() => { const q = (x) => document.querySelector('.tee-row ' + x); q('button').click();
                q('select').value = 'tee'; q('select').dispatchEvent(new Event('change')); q('input[type=number]').value = '1.4'; q('input[type=checkbox]').checked = true; q('.btn').click(); return true; })()""")
            c.wait(t, f"{row}.includes('on a tee, 1.4 in high')", timeout=40)
            self.assertEqual([x["tee_in"] for x in self.get(f"/api/session/{sess.name}")["swings"]], [1.4, 1.4, 1.4, None])
            c.wait(t, "!!document.querySelector('.tee-row button')", timeout=20)
            c.eval(t, "document.querySelector('.tee-row button').click(); true")
            self.assertNotIn("null", c.eval(t, row))                  # no other hits left to offer
            self.post("/api/tee", {"tee_in": None, "swings": [{"session": sess.name, "swing": i} for i in (1, 2, 3)]})
            c.wait(t, f"{felt}.startsWith('Felt by the gyro')", timeout=40)
            # a hit it couldn't place: no saving until the player has pointed at a spot
            lost = c.eval(t, f"""(async () => {{
                const m = await import('/ui/contactcard.js'), real = window.fetch;
                window.fetch = async () => new Response(JSON.stringify({{available: false, hit: 'yes', mark: null, marks: 0, marks_min: 3, why: 'it is too fast'}}), {{headers: {{'Content-Type': 'application/json'}}}});
                const el = m.contactCard({{board: 'v2', session: 'x', swing: 1}});
                await new Promise((f) => setTimeout(f, 300)); window.fetch = real;
                const b = [...el.querySelectorAll('button')].find((x) => x.textContent === 'It really hit here'), was = b.disabled;
                el.querySelector('.face-dot').dispatchEvent(new KeyboardEvent('keydown', {{key: 'ArrowLeft', bubbles: true}}));
                return [el.dataset.contact, was, b.disabled].join(); }})()""")
            self.assertEqual(lost, "unplaced,true,false")
            # the path of a calibrated club: its own card, and the board's experimental numbers (another zero) stay away
            case = next(x for x in json.loads((HERE / "swingpath_cases.json").read_text()) if not x["out"]["hit"])
            own = {**case["out"], "club_path_deg": case["out"]["path_deg"], "path_from": "club", "video": {"state": "none"}, "plus_minus": {**case["out"]["plus_minus"], "club_path_deg": 2.0}}
            seen = {**own, "path_deg": 3.2, "path_from": "video", "video": {"state": "yes"}, "plus_minus": {**own["plus_minus"], "path_deg": 1.1}}
            path = c.eval(t, f"""(async () => {{
                const m = await import('/ui/pathcard.js'), g = await import('/ui/goalrows.js'), l = await import('/ui/v2.js'), real = window.fetch, out = [];
                const sw = {{board: 'v2', session: 'x', swing: 1, v2_aligned: 'cal', v2_top_ms: {case["in"]["top_ms"]}, v2_path_deg_experimental: 5, v2_face_deg: 3}};
                for (const says of [{json.dumps(own)}, {{available: false, why: 'No start.'}}]) {{
                    window.fetch = async () => new Response(JSON.stringify(says), {{headers: {{'Content-Type': 'application/json'}}}});
                    const el = m.pathCard({{...sw, swing: out.length + 1}});
                    await new Promise((f) => setTimeout(f, 300));
                    out.push(el.dataset.path, el.textContent);
                }}
                // a filmed swing: the club's path until its clip is read, then the video's with the club's beside it; face to path stays
                let says = {json.dumps({**own, "video": {"state": "reading"}})};
                window.fetch = async () => new Response(JSON.stringify(says), {{headers: {{'Content-Type': 'application/json'}}}});
                const film = m.pathCard({{...sw, swing: 77}}); document.body.append(film);
                await new Promise((f) => setTimeout(f, 300)); out.push(film.textContent); says = {json.dumps(seen)};
                await new Promise((f) => setTimeout(f, 3300)); out.push(film.textContent); film.remove();
                window.fetch = real;
                const cad = {{...sw, v2_aligned: 'cad'}}, rows = {{ui: {{goal_rows: ['path', 'tempo']}}}};
                out.push(m.pathCard(cad) === null, g.rowsFor(sw, rows).join(), g.rowsFor(cad, rows).join(),
                    l.v2Card(sw).textContent.includes('Experimental'), l.v2Card(cad).textContent.includes('Club path'));
                return out; }})()""")
            self.assertEqual(path[0], "yes")
            self.assertRegex(path[1], r"Swing path6°in to out \(±4\)Face to path9°closed \(±6\)Swing plane55°from the ground \(±3\)Angle of descent2\.8°coming down \(±4\)Low point4inpast the ball \(±4\)")
            self.assertIn("where the face pointed at address", path[1])
            self.assertEqual((path[2], path[3].endswith("No start.")), ("none", True))
            self.assertIn("Reading the video", path[4])
            self.assertRegex(path[5], r"Swing path3°in to out, from the video \(±2\)Path from the club alone%.0f°in to out \(±4\)Face to path%.0f°closed \(±6\)" % (own["path_deg"], 3 + own["path_deg"]))
            self.assertNotIn("Reading the video", path[5])
            self.assertEqual(path[6:], [True, "tempo", "path,tempo", False, True])
            # the ball flight follows the mark
            c.wait(t, "!!document.querySelector('[data-num=ball]')", timeout=20)
            ball = num("ball")
            key = "document.querySelector('.face-dot').dispatchEvent(new KeyboardEvent('keydown', {key: '%s', bubbles: true})); "
            c.eval(t, key % "ArrowLeft" * 8 + "true")
            self.assertNotEqual(num("ball"), ball)
            c.eval(t, "[...document.querySelectorAll('.contact button')].find((b) => b.textContent.startsWith('Back')).click(); true")
            self.assertEqual(num("ball"), ball)
            c.eval(t, key % "ArrowRight" * 3 + "true")
            c.eval(t, "[...document.querySelectorAll('.contact button')].find((b) => b.textContent === 'It really hit here').click(); true")
            c.wait(t, f"{felt}.startsWith('You marked this spot')", timeout=20)
            mark = self.get(f"/api/strike/{sess.name}/1")
            self.assertAlmostEqual(mark["mark"]["toe"], mark["toe"] - 6, delta=1)
            self.assertEqual(c.eval(t, "document.querySelector('.face-blur').getAttribute('visibility')"), "hidden")
            c.eval(t, "[...document.querySelectorAll('.contact button')].find((b) => b.textContent === 'Remove my mark').click(); true")
            c.wait(t, f"{felt}.startsWith('Felt by the gyro')", timeout=20)
            # an air swing: no face and nothing to mark
            c.eval(t, f"location.hash = '#/s/{sess.name}/4'; true")
            c.wait(t, "(document.querySelector('.contact') || {dataset: {}}).dataset.contact === 'none'", timeout=40)
            self.assertEqual(c.eval(t, "[document.querySelector('.contact-none').textContent, document.querySelector('.contact .strike-in').hidden].join()"), "Nothing was hit on this swing.,true")
            c.eval(t, f"location.hash = '#/d/{sess.name[:10]}'; true")
            c.wait(t, "!!document.querySelector('.strike-band')", timeout=40)
            self.assertEqual(c.eval(t, "[document.querySelectorAll('.strike').length, document.querySelectorAll('.strike.tee').length].join()"), "3,1")
            self.assertRegex(c.eval(t, "document.querySelector('.strike-solid').textContent"), r"^\d of 3 solid")
            self.assertEqual([m for m in c.console if "EXCEPTION" in m or "rror" in m], [])

    def test_4_settings_api(self):
        s = self.get("/api/settings")
        self.assertEqual(s["goals"]["tempo_ratio"], 3.0)
        self.assertFalse(s["goals"]["tempo_confirmed"])
        inbox = s["video_inbox"]
        r = self.post("/api/settings", {"goals": {"tempo_ratio": 2.8, "speed_target_mph": 80}, "ui": {"x": 1}})
        self.assertTrue(r["ok"], r)
        s = self.get("/api/settings")
        self.assertEqual((s["goals"]["tempo_ratio"], s["goals"]["speed_target_mph"], s["ui"]["x"], s["video_inbox"]), (2.8, 80, 1, inbox))
        self.assertFalse(self.post("/api/settings", {"goals": {"tempo_ratio": 99}})["ok"])
        self.assertFalse(self.post("/api/settings", {"goals": {"nope": 1}})["ok"])

    def test_17_error_ranges(self):
        """The same table on the website and in the app, and wider for a swing without an alignment calibration."""
        web = HERE.parent
        js = dict(re.findall(r'^  (\w+): \[([^\]]+)\]', (web / "static/core/ranges.js").read_text(), re.M))
        dart = dict(re.findall(r"^  '(\w+)': \(([^)]+)\)", (web.parent / "app/swing_lab_app/lib/logic/ranges.dart").read_text(), re.M))
        clean = lambda d: {k: re.sub(r"[\"' ]", "", v) for k, v in d.items()}
        self.assertEqual(clean(js), clean(dart))
        self.assertGreaterEqual(len(js), 12)
        got = self.chrome.eval(self.tab, """(async () => { const g = await import("/ui/goalrows.js"); const c = { goals: { tempo_ratio: 3, tempo_tol_pct: 8, face_tol_deg: 2 }, day: [] };
            const x = { board: "v2", v2_face_deg: 3, v2_ratio_1ms: 3, v2_speed_c_mps: 30, v2_aligned: "cal" }, f = (k, y) => g.tagText(g.evalMetric(k, y, c));
            return JSON.stringify([f("face", x), f("face", { ...x, v2_aligned: "cad" }), f("tempo", x), f("speed", x), f("tempo", { board: "v1", tempo_ratio: 3 }), f("strike", { ...x, v2_ball: "yes" }),
              // no range: the 5 ms tempo, uncertain, samples missing, older firmware; the address isn't touched by a gap
              f("tempo", { board: "v2", tempo_ratio: 3 }), f("tempo", { ...x, v2_uncertain: "tempo" }), f("face", { ...x, v2_uncertain: "tempo impact" }),
              f("speed", { ...x, v2_gap_bridged_ms: 3 }), f("tempo", { ...x, fw: "swing_lab_v2 0.9.0" }),
              f("loft", { ...x, v2_address_loft_deg: 31, v2_gap_bridged_ms: 3, fw: "swing_lab_v2 0.10.0" })]); })()""")
        face, cad, tempo, speed, v1, strike, *none, loft = json.loads(got)
        self.assertEqual(none, ["est"] * 5)
        self.assertRegex(loft, r"^est ±")
        self.assertRegex(face, r"^est ±\d\.\d$")
        self.assertGreater(float(cad.split("±")[1]), float(face.split("±")[1]))
        self.assertRegex(tempo, r"^est ±0\.\d\d$")
        self.assertRegex(speed, r"^est ±\d\.\d$")
        self.assertIsNone(v1)
        self.assertEqual(strike, "est")

    def test_4_what_comes_first(self):
        """Face, then club speed, then tempo: the verdict is about the one that matters most (the app's goals.dart too)."""
        got = self.chrome.eval(self.tab, """(async () => { const { verdict } = await import("/tips.js");
            const x = { board: "v2", v2_face_deg: 1, v2_ratio_1ms: 3, v2_speed_c_mps: 36 }, day = [x, x, x];
            const v = (o) => { const r = verdict({ ...x, ...o }, { goals: { tempo_ratio: 3, tempo_tol_pct: 8, face_tol_deg: 2 }, day }); return [r.rule, r.verdict]; };
            return JSON.stringify([v({ v2_ratio_1ms: 4, v2_face_deg: 5, v2_speed_c_mps: 27 }), v({ v2_ratio_1ms: 4, v2_speed_c_mps: 27 }), v({ v2_ratio_1ms: 4 }), v({}),
              v({ v2_ratio_1ms: null }), v({ v2_ratio_1ms: null, v2_face_deg: null })]); })()""")
        got = json.loads(got)
        self.assertEqual([r for r, _ in got], ["face", "speed-drop", "tempo", "on-goal", "on-goal", "no-tempo"])
        self.assertEqual((got[3][1], got[4][1]), ("Face and tempo inside your goals.", "Face inside your goal."))

    def test_5_static(self):
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(self.base + "/pages/missing.js")
        self.assertEqual(e.exception.code, 404)
        self.assertIn(b"<html", urllib.request.urlopen(self.base + "/some/route").read())   # paths without an extension: the app
        self.assertEqual(urllib.request.urlopen(self.base + "/logo.svg").headers["Content-Type"], "image/svg+xml")


from test_bench_ui import BenchPage  # noqa: E402,F401  (runs with these, so the commit check covers it)

if __name__ == "__main__":
    unittest.main(verbosity=2 if "-v" in sys.argv else 1, argv=[a for a in sys.argv if a != "-v"])
