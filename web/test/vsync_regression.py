#!/usr/bin/env python3
"""
Re-analyses every hand-picked filmed clip with the automatic video sync (vsync.js) in headless
Google Chrome, exactly as Video vs sensor > "Re-analyse all" does, and compares the result with
a reference auto_video.csv (default: the real one, as it is before the run):

    python3 web/test/vsync_regression.py [--ref auto_video.csv] [--rev GIT_REV] [--headful] [--out FILE]

--rev runs the Swing Lab code of an older commit (a temporary git worktree) for an A/B check;
--out keeps the new auto_video.csv. vsync times frames from what playback presents (and seeks to
the rest), so two runs of the same code can differ by a frame or more on some clips, and a
headless browser drops more frames than a visible one: compare like with like.

Runs against a TEMPORARY copy of the project: data/raw and the pick tables are copied, the video
files are hard-linked (same disk, no copy; the server never writes into an existing video), so the
real auto_video.csv is not touched. Prints automatic - hand per event and phase (the numbers in
web/README.md) and every pick that differs from the reference. Exit code 1 on a difference.
"""
import csv
import json
import os
import shutil
import socket
import statistics as st
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "logger"))
from cdp import Chrome  # noqa: E402
from project_paths import PROJECT as REAL  # noqa: E402

TOL_MS = 0.15            # picks are written with 0.1 ms resolution


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def build(tmp):
    proj = tmp / "project"
    shutil.copytree(REAL / "data" / "raw", proj / "data" / "raw")
    rec = REAL / "data" / "processed" / "recovered"
    if rec.is_dir():
        shutil.copytree(rec, proj / "data" / "processed" / "recovered")
    if (REAL / "data" / "session_corrections.csv").exists():
        shutil.copyfile(REAL / "data" / "session_corrections.csv", proj / "data" / "session_corrections.csv")
    vsrc, vdst = REAL / "data" / "video", proj / "data" / "video"
    for p in vsrc.rglob("*"):
        q = vdst / p.relative_to(vsrc)
        if p.is_dir():
            q.mkdir(parents=True, exist_ok=True)
        elif p.suffix.lower() in (".mov", ".mp4", ".m4v", ".webm"):
            q.parent.mkdir(parents=True, exist_ok=True)
            os.link(p, q)
        elif p.suffix.lower() in (".csv", ".txt"):
            q.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(p, q)
    for sub in ("tools", "analysis"):
        (proj / sub).symlink_to(REAL / sub, target_is_directory=True)
    for p in proj.rglob("*"):
        if p.is_file() and not p.is_symlink() and p.suffix.lower() not in (".mov", ".mp4", ".m4v", ".webm"):
            os.chmod(p, 0o644)
    return proj


FLAGS = ("--disable-background-timer-throttling", "--disable-renderer-backgrounding",
         "--disable-backgrounding-occluded-windows", "--disable-background-media-suspend")


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref", type=Path, default=REAL / "data" / "video" / "auto_video.csv")
    ap.add_argument("--rev", help="git revision of the Swing Lab code to run (default: the working tree)")
    ap.add_argument("--headful", action="store_true")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    ref_path = a.ref
    ref = {r["video"]: r for r in csv.DictReader(open(ref_path, newline=""))}
    tmp = Path(tempfile.mkdtemp(prefix="gpp_vsync_"))
    try:
        proj = build(tmp)
        port = free_port()
        env = dict(os.environ, GPP_PROJECT=str(proj), GPP_VAULT=str(tmp / "vault"), SWINGLAB_APP_DIR=str(tmp / "app"))
        (tmp / "vault").mkdir()
        code = HERE
        if a.rev:
            wt = tmp / "worktree"
            subprocess.run(["git", "-C", str(HERE.parents[1]), "worktree", "add", "--detach", str(wt), a.rev],
                           check=True, capture_output=True)
            code = wt / "web" / "test"
        srv = subprocess.Popen([sys.executable, str(code / "serve_test.py"), "--port", str(port), "--no-browser"],
                               env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(100):
                try:
                    urllib.request.urlopen(f"http://127.0.0.1:{port}/api/version", timeout=5)
                    break
                except OSError:
                    time.sleep(0.1)
            t0 = time.time()
            with Chrome(fake_camera=False, headless=not a.headful, extra=FLAGS) as c:
                tab = c.open(f"http://127.0.0.1:{port}/#/video")
                c.wait(tab, "typeof runAuto === 'function' && document.querySelectorAll('h2').length > 0", timeout=60)
                res = c.eval(tab, """(async () => {
                  const d = await api('/api/video/auto'); const out = [];
                  for (const f of d.filmed) {
                    const target = f.raw ? { raw: f.raw, swing: f.swing } : { session: f.session, swing: f.swing };
                    try { await runAuto(target, f.video, f.fps || 240, () => {}); out.push({ video: f.video, ok: true }); }
                    catch (e) { out.push({ video: f.video, ok: false, error: String(e.message || e) }); }
                  }
                  return out; })()""", timeout=3600)
                auto = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/api/video/auto", timeout=60).read())
            print(f"{len(res)} clips analysed in {time.time() - t0:.0f} s ({sum(1 for r in res if not r['ok'])} errors)")
            for r in res:
                if not r["ok"]:
                    print("  ERROR", r["video"], r["error"])
        finally:
            srv.terminate()
            srv.wait(10)
        new = {r["video"]: r for r in csv.DictReader(open(proj / "data" / "video" / "auto_video.csv", newline=""))}
        if a.out:
            shutil.copyfile(proj / "data" / "video" / "auto_video.csv", a.out)
        # 1. identical picks to the reference
        diffs = []
        for v, r in new.items():
            o = ref.get(v)
            if not o:
                diffs.append(f"{v}: not in the reference")
                continue
            for k in ("takeaway_ms", "top_ms", "impact_ms"):
                now, was = float(r[k] or "nan"), float(o[k] or "nan")
                if not abs(now - was) <= TOL_MS:
                    diffs.append(f"{v}: {k} {was} -> {now}")
            if (r.get("warnings") or "") != (o.get("warnings") or ""):
                diffs.append(f"{v}: warnings {o.get('warnings')!r} -> {r.get('warnings')!r}")
        missing = [v for v in ref if v not in new and any(x["video"] == v for x in res)]
        # 2. the README's summary: automatic - hand
        errs = [x["err_hand"] for x in auto["auto"] if x.get("err_hand")]
        print(f"\nautomatic - hand on {len(errs)} hand-picked clips (README, auto-2, 2026-12-21: impact 4.5/9, top 1.8/10, "
              "takeaway 4.8/31, ratio median 2.1 % / worst 3.6 %, 18/18 within 8 %):")
        for k, unit in (("impact", "ms"), ("top", "ms"), ("takeaway", "ms"), ("back", "ms"), ("down", "ms"), ("ratio_pct", "%")):
            off = [abs(e[k]) for e in errs if e.get(k) is not None]
            if off:
                extra = f", {sum(1 for x in off if x <= 8)}/{len(off)} within 8 %" if k == "ratio_pct" else \
                        f", {sum(1 for x in off if x <= 25)}/{len(off)} within 25 ms"
                mean = st.mean(e[k] for e in errs if e.get(k) is not None)
                print(f"  {k:10s} median {st.median(off):5.1f} {unit}, worst {max(off):5.1f} {unit}, mean {mean:+.1f}{extra}")
        print(f"\nPicks vs {ref_path.name}: " + ("identical (within 0.15 ms), same warnings" if not diffs and not missing
                                               else f"{len(diffs)} difference(s)"))
        for d in diffs + [f"{v}: missing" for v in missing]:
            print("  " + d)
        sys.exit(1 if diffs or missing or any(not r["ok"] for r in res) else 0)
    finally:
        if a.rev:
            subprocess.run(["git", "-C", str(HERE.parents[1]), "worktree", "remove", "--force", str(tmp / "worktree")],
                           capture_output=True)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
