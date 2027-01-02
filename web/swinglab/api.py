"""The pages' read-only API: sessions, swings, raw captures, ports and the running version."""
from pathlib import Path
import re
import time
import traceback

from .common import GOAL, HERE, MOVE_G, RAW, STATIC, VAULT, load_corr, load_versions, num, read_csv, session_logger
from .clips import auto_pick, autos_by_swing, clip_list, session_clip_files
from .library import (MAX_RATE_DPS, MAX_RATE_DPS_V2, board_of, read_profile, safe_session, session_meta,
    session_who, swing_row, video_picks)
from .rawcapture import _raw_public, analyse_raw, raw_file, raw_video_picks
from .reread import end_ms, swing_rows
from .recorder import BLE_CONNECT, BLE_PORT, RECORDER
from .videoapi import _raw_video
import bench
import blerec


# ---------------------------------------------------------------- API handlers
def api_sessions(q):
    corr, versions = load_corr(), (load_versions(VAULT) if VAULT.is_dir() else [])
    out = [session_meta(d, corr, versions) for d in sorted(RAW.iterdir()) if d.is_dir()] if RAW.is_dir() else []
    out.sort(key=lambda s: s.get("start") or s["name"], reverse=True)
    return {"sessions": out, "recording": RECORDER.status()["active"]}


def api_session(q, name):
    d = safe_session(name)
    if not d:
        return None
    corr, versions = load_corr(), (load_versions(VAULT) if VAULT.is_dir() else [])
    meta = session_meta(d, corr, versions)
    who = meta.get("who_am_i")
    swings = [swing_row(name, r, corr, who) for r in swing_rows(d)]
    statics = []
    for r in read_csv(d / "statics.csv"):
        statics.append({k: (num(v) if num(v) is not None and k not in ("time", "windows_file") else v)
                        for k, v in r.items()})
    vids = {int(num(v["swing"]) or 0): v for v in video_picks() if v.get("session") == name}
    groups = autos_by_swing(name)
    files = session_clip_files(name)
    for s in swings:
        al = groups.get((name, s["swing"]), [])
        a = al[0] if al else None              # 240 fps clip before a live one (auto_rank)
        hand = vids.get(s["swing"])
        s["video"] = (hand or {}).get("video") or (a or {}).get("video") or None
        s["auto"] = auto_pick(a) if a else None
        s["videos"] = clip_list(hand, al, files.get(s["swing"], []))
    # movement between armings (CLAUDE.md: > ~0.02 g on X/Y means the board moved)
    prev = None
    for s in swings:
        a = s.get("address")
        if a and prev:
            s["address_change_g"] = max(abs(a["x_g"] - prev["x_g"]), abs(a["y_g"] - prev["y_g"]))
        prev = a or prev
    return {"session": meta, "swings": swings, "statics": statics, "move_g": MOVE_G}


def api_profile(q, name, swing):
    d = safe_session(name)
    if not d:
        return None
    row = next((r for r in read_csv(d / "swings.csv") if str(r.get("swing")) == str(swing)), None)
    if not row:
        return None
    fname = row.get("profile_file") or f"swing_{int(swing):02d}.csv"
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", fname):
        return None
    lim = MAX_RATE_DPS_V2 if board_of(row, session_who(d)) == "v2" else MAX_RATE_DPS
    pts, end, t0 = read_profile(d / fname, lim), end_ms(d, row), num(row.get("v2_profile_t0_ms"))
    if end is not None and t0 is not None:                  # a v2 swing's hit shakes the gyro: the curve ends there
        pts = [p for p in pts if p[0] + t0 <= end]
    return {"points": pts}


def api_all_swings(q):
    corr = load_corr()
    out = []
    if RAW.is_dir():
        for d in sorted(RAW.iterdir()):
            rows = swing_rows(d)
            who = session_who(d) if rows else None
            for r in rows:
                out.append(swing_row(d.name, r, corr, who))
    out.sort(key=lambda s: s.get("time") or "")
    vids = {(v.get("session"), int(num(v.get("swing")) or 0)): v.get("video") for v in video_picks()}
    groups = autos_by_swing()
    for key, al in groups.items():
        vids.setdefault(key, al[0].get("video"))
    count = {}
    for i, s in enumerate(out, 1):
        s["n"] = i
        s["video"] = vids.get((s["session"], s["swing"])) or None
        s["n_videos"] = len({x for x in [s["video"]] + [r.get("video") for r in groups.get((s["session"], s["swing"]), [])] if x})
        # Swing number within the day, across the sessions a USB unplug split it into, in time order,
        # so "Nov 11 · Swing 7" matches the 7th clip filmed that day.
        d = (s.get("time") or s["session"])[:10]
        # Tests are counted on their own ("Test 3").
        k = (d, bool(s["test"]))
        count[k] = count.get(k, 0) + 1
        s["day"], s["day_n"] = d, count[k]
    return {"swings": out}


def api_raw_captures(q):
    files = sorted(RAW.glob("*.csv"), key=lambda p: p.stat().st_mtime, reverse=True) if RAW.is_dir() else []
    picks = raw_video_picks()
    out = []
    for p in files:
        rec = {"name": p.stem, "file": f"data/raw/{p.name}", "kb": round(p.stat().st_size / 1024),
               "modified": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(p.stat().st_mtime)),
               "video": p.stem.lower() in picks}
        if RECORDER.raw and RECORDER.raw.path == p:
            rec["recording"] = True
        else:
            try:
                a = analyse_raw(p)
                if a:
                    rec.update({k: a[k] for k in ("rows", "duration_ms", "lost", "peak_dps", "max_axis_dps", "accel_clip_samples")})
                    rec["swings"] = [{k: x.get(k) for k in ("n", "ratio", "error", "peak_dps")} for x in a["swings"]]
                    rec["btn"] = len(a["btn_presses"])
            except Exception as e:
                traceback.print_exc()
                rec["error"] = str(e)
        out.append(rec)
    return {"captures": out, "goals": GOAL}


def api_raw_capture(q, name):
    p = raw_file(name)
    if not p:
        return None
    if RECORDER.raw and RECORDER.raw.path == p:
        return {"error": "This capture is still recording."}
    a = analyse_raw(p)
    if not a:
        return {"name": p.stem, "error": "No data rows in this file."}
    t, g, gm, am, ema = a["_t"], a["_g"], a["_gm"], a["_am"], a["_ema"]
    # whole-file overview, 20 ms bins (max rate, max accel)
    ov, i = [], 0
    while i < len(t):
        j = i
        while j < len(t) and t[j] < t[i] + 20:
            j += 1
        ov.append([t[i], round(max(gm[i:j]), 1), round(max(am[i:j]), 2)])
        i = j
    swings = []
    for sw in a["swings"]:
        lo = (sw.get("takeaway_ms") if "takeaway_ms" in sw else sw["peak_ms"] - 1800) - 700
        hi = sw["peak_ms"] + 700
        pts = [[t[j], round(g[j][0], 1), round(g[j][1], 1), round(g[j][2], 1), round(gm[j], 1), round(am[j], 2), round(ema[j], 1)]
               for j in range(len(t)) if lo <= t[j] <= hi]
        swings.append(dict(sw, window=pts))
    return dict(_raw_public(a), name=p.stem, file=f"data/raw/{p.name}", overview=ov, swings=swings,
                videos=_raw_video(p.stem, a), goals=GOAL)


def code_version():
    """Fingerprint of the site's own files, to spot a server started before the files changed."""
    files = ([HERE / "server.py", Path(bench.__file__), Path(blerec.__file__)] + sorted((HERE / "swinglab").glob("*.py"))
             + sorted(p for p in STATIC.rglob("*") if "__pycache__" not in p.parts and p.name != ".DS_Store"))
    return "-".join(f"{int(p.stat().st_mtime)}" for p in files if p.is_file())


RUNNING_VERSION = code_version()


def api_version(q):
    return {"running": RUNNING_VERSION, "on_disk": code_version(), "recording": bool(RECORDER.sess or RECORDER.raw)}


def api_raw_files(q):
    raw = session_logger.RAW_DIR
    files = sorted((p for p in raw.glob("*.csv")), key=lambda p: p.stat().st_mtime, reverse=True) if raw.is_dir() else []
    return {"files": [{"name": p.name, "kb": round(p.stat().st_size / 1024), "modified": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(p.stat().st_mtime))} for p in files[:20]]}


def api_ports(q):
    ports = sorted(str(p) for p in Path("/dev").glob("cu.usbmodem*"))
    try:
        from serial.tools import list_ports
        extra = [p.device for p in list_ports.comports() if "usb" in p.device.lower()]
        ports = sorted(set(ports) | set(extra))
    except Exception:
        pass
    default = "/dev/cu.usbmodem24101"
    pick = default if default in ports else (ports[0] if ports else "")
    try:
        import serial  # noqa: F401
        has_serial = True
    except ImportError:
        has_serial = False
    try:
        import bleak  # noqa: F401
        has_bleak = True
    except ImportError:
        has_bleak = False
    return {"ports": ports, "default": pick, "pyserial": has_serial, "vault": VAULT.is_dir(),
            "ble": {"port": BLE_PORT, "available": has_bleak or bool(BLE_CONNECT[0]), "name": blerec.bl.DEVICE_NAME}}
