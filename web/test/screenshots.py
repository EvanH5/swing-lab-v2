#!/usr/bin/env python3
"""Screenshots of every Swing Lab page at several widths, light and dark, in headless Chrome.

    python3 web/test/screenshots.py OUT [--project DIR] [--widths 1440,390] [--schemes light,dark] [--only today,swing-v2]
                                        [--detail simple,standard,full]  (swing pages at each detail level)

Without --project it builds a demo project in OUT/project: the simulated v2 sessions of
make_v2_sessions.py, plus SYMLINKS to the real v1 sessions, raw captures and videos (read only:
the server never writes to them for GET requests, and this script only opens pages).
Also reports, per page and width: console errors and horizontal overflow (page wider than the screen).
Stdlib only.
"""
import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "logger"))
sys.path.insert(0, str(HERE))
from cdp import Chrome  # noqa: E402
from project_paths import PROJECT  # noqa: E402


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def link_videos(src, dst):
    """Videos as HARD links (the server only serves media that resolves inside the project, so no symlinks);
    the CSVs as copies (a server could append to them). Falls back to a copy across volumes."""
    dst.mkdir(parents=True, exist_ok=True)
    for p in sorted(src.iterdir()):
        q = dst / p.name
        if q.is_symlink():
            q.unlink()
        if p.is_dir():
            link_videos(p, q)
        elif p.suffix == ".csv":
            shutil.copy2(p, q)
        elif not q.exists():
            try:
                os.link(p, q)
            except OSError:
                shutil.copy2(p, q)


def build_demo(proj):
    if (proj / "v2_sessions.json").exists():
        return
    subprocess.run([sys.executable, str(HERE / "make_v2_sessions.py"), str(proj)], check=True, capture_output=True)
    raw, vid = proj / "data" / "raw", proj / "data" / "video"
    raw.mkdir(parents=True, exist_ok=True)
    vid.mkdir(parents=True, exist_ok=True)
    for p in sorted((PROJECT / "data" / "raw").iterdir()):
        if not (raw / p.name).exists():
            (raw / p.name).symlink_to(p)
    link_videos(PROJECT / "data" / "video", vid)
    corr = PROJECT / "data" / "session_corrections.csv"
    if corr.exists():
        shutil.copy2(corr, proj / "data" / corr.name)


def pages(base):
    sw = json.load(urllib.request.urlopen(base + "/api/swings"))["swings"]
    v2 = [x for x in sw if x.get("board") == "v2"]
    v1 = [x for x in sw if x.get("board") != "v2"]
    v1v = [x for x in v1 if x.get("video")] or v1
    caps = json.load(urllib.request.urlopen(base + "/api/raw/captures"))["captures"]
    out = [("today", "#/"), ("swings", "#/swings")]
    if v1:
        out.append(("day", f"#/d/{v1v[-1]['day']}"))
    if v2:
        out.append(("swing-v2", f"#/s/{v2[0]['session']}/{v2[0]['swing']}"))
    if v2:
        out.append(("lab-swing-v2", f"#/lab/s/{v2[0]['session']}/{v2[0]['swing']}"))
    if v1v:
        out.append(("swing-v1", f"#/s/{v1v[-1]['session']}/{v1v[-1]['swing']}"))
        out.append(("session", f"#/s/{v1v[-1]['session']}"))
    k = ",".join(f"{x['session']}:{x['swing']}" for x in (v2[:2] + v1v[-2:]))
    out += [("progress", "#/progress"), ("coach", "#/coach"), ("coach-example", "#/coach?example=face"), ("compare", f"#/compare?k={k}"),
            ("lab-record", "#/lab/record"), ("lab-import", "#/lab/import"), ("lab-video", "#/lab/video"),
            ("lab-raw", "#/lab/raw")]
    if caps:
        out.append(("lab-raw-capture", f"#/lab/raw/{urllib.request.quote(caps[0]['name'])}"))
    out += [("lab-sessions", "#/lab/sessions"), ("lab-health", "#/lab/health"), ("lab-bench", "#/lab/bench"), ("lab-bench-9", "#/lab/bench/9"), ("lab-bench-12a", "#/lab/bench/12a"), ("lab-bench-13", "#/lab/bench/13"), ("settings", "#/settings")]
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", type=Path)
    ap.add_argument("--project", type=Path)
    ap.add_argument("--widths", default="1440,390")
    ap.add_argument("--schemes", default="light,dark")
    ap.add_argument("--only", default="")
    ap.add_argument("--detail", default="", help="detail levels to shoot the detail pages at (default: the device default)")
    ap.add_argument("--detail-pages", default="swing-v2", help="pages shot at every --detail level")
    ap.add_argument("--port", type=int)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    proj = a.project or a.out / "project"
    if not a.project:
        build_demo(proj)
    elif (proj / "v2_sessions.json").exists():
        link_videos(PROJECT / "data" / "video", proj / "data" / "video")
    port = a.port or free_port()
    base = f"http://127.0.0.1:{port}"
    srv = None
    if not a.port:
        env = dict(os.environ, GPP_PROJECT=str(proj), GPP_VAULT=str(proj / "vault"), SWINGLAB_APP_DIR=str(a.out / "app"))
        srv = subprocess.Popen([sys.executable, str(HERE / "serve_test.py"), "--port", str(port), "--no-browser"],
                               env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(base + "/api/version")
                break
            except OSError:
                time.sleep(0.1)
        todo = pages(base)
        if a.only:
            want = a.only.split(",")
            todo = [p for p in todo if p[0] in want]
        report = []
        with Chrome(fake_camera=True) as c:
            tab = c.open(base + "/#/")
            for scheme in a.schemes.split(","):
                c.color_scheme(tab, scheme)
                for w in [int(x) for x in a.widths.split(",")]:
                    c.viewport(tab, w, 900 if w > 800 else 844, mobile=w < 800, scale=1)
                    runs = []
                    for name, h in todo:
                        if a.detail and name in a.detail_pages.split(","):
                            runs += [(f"{name}-{lv}", h, lv) for lv in a.detail.split(",")]
                        else:
                            runs.append((name, h, None))
                    for name, h, lv in runs:
                        c.viewport(tab, w, 900 if w > 800 else 844, mobile=w < 800, scale=1)
                        c.eval(tab, "try { %s } catch (e) {} true" % (f"localStorage.setItem('swinglab_detail', '{lv}')" if lv else "localStorage.removeItem('swinglab_detail')"))
                        c.eval(tab, "location.hash = '#/blank-for-reload'; true")
                        n0 = len(c.console)
                        c.eval(tab, f"location.hash = {json.dumps(h)}; true")
                        try:
                            c.wait(tab, "!document.querySelector('#main > p.pad') && !!document.querySelector('#main > .page')", timeout=30)
                        except TimeoutError:
                            pass
                        time.sleep(1.2)
                        if name.startswith("swing-v2"):     # scrub to the top of the backswing, so the replay shows a swing
                            c.eval(tab, """(() => { const cv = document.querySelector('.thin-curve'); if (!cv) return;
                              const r = cv.getBoundingClientRect(); const x = r.left + r.width * 0.62;
                              cv.dispatchEvent(new PointerEvent('pointerdown', { clientX: x, clientY: r.top + 5, bubbles: true }));
                              cv.dispatchEvent(new PointerEvent('pointerup', { clientX: x, clientY: r.top + 5, bubbles: true })); })(); true""")
                            time.sleep(0.4)
                        over = c.eval(tab, f"Math.max(document.documentElement.scrollWidth, document.body.scrollWidth) - {w}")
                        wide = c.eval(tab, """[...document.querySelectorAll('#main *')].filter(e => {
                            const r = e.getBoundingClientRect(); return r.right > WIDTH + 1 && r.width > 0 &&
                            !e.closest('.tbl-wrap,.seg,.nav-lab,.picker,.console');}).slice(0, 3).map(e => e.tagName + '.' + e.className).join(' | ')""".replace("WIDTH", str(w)))
                        f = a.out / f"{name}_{w}_{scheme}.png"
                        c.screenshot(tab, str(f))
                        errs = [m for m in c.console[n0:] if "EXCEPTION" in m or "rror" in m]
                        report.append({"page": name, "width": w, "scheme": scheme, "overflow_px": over, "wide": wide, "errors": errs})
                        flag = ("  OVERFLOW %dpx %s" % (over, wide) if over > 0 else "") + ("  ERRORS %s" % errs if errs else "")
                        print(f"{f.name}{flag}")
        (a.out / "report.json").write_text(json.dumps(report, indent=1))
    finally:
        if srv:
            srv.terminate()
            srv.wait()


if __name__ == "__main__":
    main()
