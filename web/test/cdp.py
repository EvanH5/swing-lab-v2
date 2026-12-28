"""
Minimal Chrome DevTools Protocol client over --remote-debugging-pipe (standard library only),
for driving the Swing Lab in headless Google Chrome in tests:

    with Chrome(fake_camera=True) as c:
        tab = c.open("http://127.0.0.1:8765/#/record")
        c.eval(tab, "document.title")
        c.wait(tab, "!!document.querySelector('.cam-dock')", timeout=20)
"""
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


class Chrome:
    def __init__(self, fake_camera=True, headless=True, extra=()):
        self.args = [CHROME, "--remote-debugging-pipe", "--no-first-run", "--no-default-browser-check",
                     "--autoplay-policy=no-user-gesture-required", *extra]
        if headless:
            self.args.append("--headless=new")
        if fake_camera:
            self.args += ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"]
        self.n = 0
        self.pending = {}
        self.lock = threading.Lock()
        self.console = []

    def __enter__(self):
        self.profile = tempfile.mkdtemp(prefix="gpp_cdp_")
        r_in, w_in = os.pipe()          # we write -> chrome reads (fd 3)
        r_out, w_out = os.pipe()        # chrome writes (fd 4) -> we read

        def fds():
            os.dup2(r_in, 3)
            os.dup2(w_out, 4)

        self.p = subprocess.Popen(self.args + [f"--user-data-dir={self.profile}"], preexec_fn=fds, pass_fds=(3, 4),
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        # pass_fds keeps 3/4 open in the child; the dup2 in preexec maps our pipe ends there
        os.close(r_in)
        os.close(w_out)
        self.w = os.fdopen(w_in, "wb", buffering=0)
        self.r = os.fdopen(r_out, "rb", buffering=0)
        threading.Thread(target=self._reader, daemon=True).start()
        return self

    def __exit__(self, *a):
        try:
            self.call("Browser.close", timeout=5)
        except Exception:
            pass
        try:
            self.p.wait(5)
        except subprocess.TimeoutExpired:
            self.p.kill()
        shutil.rmtree(self.profile, ignore_errors=True)

    def _reader(self):
        buf = b""
        while True:
            chunk = self.r.read(1 << 16)
            if not chunk:
                return
            buf += chunk
            while b"\0" in buf:
                msg, buf = buf.split(b"\0", 1)
                m = json.loads(msg)
                if "id" in m:
                    with self.lock:
                        ev = self.pending.get(m["id"])
                    if ev:
                        ev[1] = m
                        ev[0].set()
                elif m.get("method") == "Runtime.consoleAPICalled":
                    args = m["params"].get("args", [])
                    self.console.append(" ".join(str(x.get("value", x.get("description", ""))) for x in args))
                elif m.get("method") == "Runtime.exceptionThrown":
                    self.console.append("EXCEPTION " + json.dumps(m["params"]["exceptionDetails"])[:500])

    def call(self, method, params=None, session=None, timeout=60):
        with self.lock:
            self.n += 1
            i = self.n
            ev = [threading.Event(), None]
            self.pending[i] = ev
        msg = {"id": i, "method": method, "params": params or {}}
        if session:
            msg["sessionId"] = session
        self.w.write(json.dumps(msg).encode() + b"\0")
        if not ev[0].wait(timeout):
            raise TimeoutError(method)
        m = ev[1]
        if "error" in m:
            raise RuntimeError(f"{method}: {m['error']}")
        return m.get("result", {})

    def open(self, url):
        t = self.call("Target.createTarget", {"url": "about:blank"})["targetId"]
        s = self.call("Target.attachToTarget", {"targetId": t, "flatten": True})["sessionId"]
        self.call("Runtime.enable", session=s)
        self.call("Page.enable", session=s)
        # a visible-size window, so the page isn't treated as hidden (vsync plays clips)
        self.call("Emulation.setDeviceMetricsOverride", {"width": 1400, "height": 1000, "deviceScaleFactor": 1, "mobile": False}, session=s)
        self.call("Page.navigate", {"url": url}, session=s)
        return s

    def eval(self, tab, expr, await_promise=True, timeout=600):
        r = self.call("Runtime.evaluate", {"expression": expr, "awaitPromise": await_promise, "returnByValue": True},
                      session=tab, timeout=timeout)
        if r.get("exceptionDetails"):
            raise RuntimeError(json.dumps(r["exceptionDetails"])[:800])
        return r.get("result", {}).get("value")

    def viewport(self, tab, width, height=900, mobile=False, scale=1):
        """Page size in CSS px; mobile=True also emulates touch (phone layouts)."""
        self.call("Emulation.setDeviceMetricsOverride", {"width": width, "height": height, "deviceScaleFactor": scale,
                                                         "mobile": mobile}, session=tab)
        self.call("Emulation.setTouchEmulationEnabled", {"enabled": bool(mobile)}, session=tab)

    def color_scheme(self, tab, mode):
        """mode: "light", "dark" or None (back to the default)."""
        feats = [{"name": "prefers-color-scheme", "value": mode}] if mode else []
        self.call("Emulation.setEmulatedMedia", {"features": feats}, session=tab)

    def screenshot(self, tab, path, full=True):
        """PNG of the page (the whole scrollable page when full)."""
        import base64
        p = {"format": "png", "captureBeyondViewport": bool(full)}
        restore = None
        if full:   # grow the viewport to the page, so fixed bars sit at the bottom, then put it back
            vw, vh, mob = self.eval(tab, "[innerWidth, innerHeight, matchMedia('(pointer: coarse)').matches]")
            hgt = min(self.eval(tab, "Math.max(document.documentElement.scrollHeight, document.body.scrollHeight)"), 12000)
            self.call("Emulation.setDeviceMetricsOverride", {"width": vw, "height": hgt, "deviceScaleFactor": 1, "mobile": mob}, session=tab)
            time.sleep(0.4)
            restore = (vw, vh, mob)
            p = {"format": "png"}
        data = self.call("Page.captureScreenshot", p, session=tab)["data"]
        if restore:
            self.call("Emulation.setDeviceMetricsOverride", {"width": restore[0], "height": restore[1], "deviceScaleFactor": 1,
                                                             "mobile": restore[2]}, session=tab)
        with open(path, "wb") as f:
            f.write(base64.b64decode(data))
        return path

    def wait(self, tab, expr, timeout=30, every=0.25):
        end = time.time() + timeout
        while time.time() < end:
            try:
                v = self.eval(tab, expr, timeout=30)
                if v:
                    return v
            except RuntimeError:
                pass
            time.sleep(every)
        raise TimeoutError(expr)
