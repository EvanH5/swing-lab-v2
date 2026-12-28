#!/usr/bin/env python3
"""v1 unchanged: the Swing Lab's API for the real (v1) data, before and after a change.

    python3 web/test/compare_v1_api.py [REV]        (REV default HEAD)

Runs web/server.py from a temporary git worktree at REV and from the working tree, both
against the real project folder (GET requests only: nothing is written), and compares
/api/sessions, /api/swings, /api/videos, /api/raw/captures, every /api/session/<name> and
every /api/profile/<name>/<n> for v1 swings. Keys added for v2 (board, sketch_1ms) are left
out of the comparison; anything else that differs is printed. Exit code 1 on a difference.
"""
import json
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
NEW_KEYS = {"board", "sketch_1ms", "board_how", "link",
            # 2026-11-23 video work: clip list per swing, clip source and live-clip clock fields
            "videos", "n_videos", "source", "camera", "clock_offset_ms", "rough_lag_ms",
            # 2026-11-26: v2 dry runs (synthetic swings) flagged so the Player pages can leave them out
            "dry_run"}


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def start(server):
    port = free_port()
    p = subprocess.Popen([sys.executable, str(server), "--port", str(port), "--no-browser"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(150):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/version", timeout=5)
            return p, port
        except OSError:
            time.sleep(0.1)
    raise RuntimeError(f"{server} didn't start")


def get(port, path):
    with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=120) as r:
        return json.loads(r.read())


def strip(x):
    if isinstance(x, dict):
        return {k: strip(v) for k, v in x.items() if k not in NEW_KEYS}
    if isinstance(x, list):
        return [strip(v) for v in x]
    return x


def main():
    rev = sys.argv[1] if len(sys.argv) > 1 else "HEAD"
    wt = Path(tempfile.mkdtemp(prefix="gpp_wt_")) / "repo"
    subprocess.run(["git", "-C", str(REPO), "worktree", "add", "--detach", str(wt), rev], check=True, capture_output=True)
    procs = []
    try:
        a, pa = start(wt / "web" / "server.py")
        b, pb = start(REPO / "web" / "server.py")
        procs = [a, b]
        paths = ["/api/sessions", "/api/swings", "/api/videos", "/api/raw/captures"]
        sessions = [s["name"] for s in get(pa, "/api/sessions")["sessions"]]
        for name in sessions:
            paths.append(f"/api/session/{name}")
            for sw in get(pb, f"/api/session/{name}").get("swings", []):
                if sw.get("board") == "v1":
                    paths.append(f"/api/profile/{name}/{sw['swing']}")
        diffs = 0
        for p in paths:
            old, new = strip(get(pa, p)), strip(get(pb, p))
            if p == "/api/sessions":
                old.pop("recording", None), new.pop("recording", None)
            if old != new:
                diffs += 1
                print(f"DIFF {p}")
                if isinstance(old, dict):
                    for k in sorted(set(old) | set(new)):
                        if old.get(k) != new.get(k):
                            print(f"   {k}: {json.dumps(old.get(k))[:200]} -> {json.dumps(new.get(k))[:200]}")
        print(f"{len(paths)} API responses compared ({len(sessions)} sessions): "
              + ("identical apart from the new v2 keys" if not diffs else f"{diffs} differ"))
        sys.exit(1 if diffs else 0)
    finally:
        for p in procs:
            p.terminate()
            p.wait()
        subprocess.run(["git", "-C", str(REPO), "worktree", "remove", "--force", str(wt)], capture_output=True)


if __name__ == "__main__":
    main()
