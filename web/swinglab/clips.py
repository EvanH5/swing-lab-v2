"""A swing's video clips: the automatic picks (auto_video.csv), where an upload goes, live clips' frame logs."""
from pathlib import Path
from urllib.parse import unquote
import csv
import re
import threading
import time

from .common import VIDEO, num, read_csv
from .library import safe_session
from .media import media_path
from .rawcapture import raw_file


# ---------------------------------------------------------------- dropped videos + automatic picks
# A video dropped on a swing (or raw capture) page is saved under data/video/ (never over an
# existing file) and analysed in the browser (static/vsync.js). The automatic picks go to
# data/video/auto_video.csv, separate from the hand picks in video_tempo.csv / raw_video.csv.
AUTO_CSV = VIDEO / "auto_video.csv"
AUTO_COLS = ["video", "session", "swing", "raw", "fps", "takeaway_ms", "top_ms", "impact_ms", "back_ms", "down_ms",
             "ratio", "sync_r", "shape_lag_ms", "warnings", "method", "analysed",
             # 2026-11-23: where the clip came from (drop = dropped on a page, import = 240 fps inbox import,
             # live = recorded by Swing Lab), the phone/Mac clock offset and the clock-based placement
             "source", "clock_offset_ms", "rough_lag_ms", "camera"]
SOURCES = ("drop", "import", "live")
VIDEO_EXT = (".mov", ".mp4", ".m4v", ".webm")
MAX_UPLOAD = 4 << 30
_AUTO_LOCK = threading.Lock()


def auto_rows():
    return read_csv(AUTO_CSV)


def auto_for(session=None, swing=None, raw=None):
    for r in auto_rows():
        if raw is not None:
            if (r.get("raw") or "").lower() == raw.lower() and int(num(r.get("swing")) or 1) == int(swing or 1):
                return r
        elif r.get("session") == session and str(int(num(r.get("swing")) or 0)) == str(swing):
            return r
    return None


def auto_pick(r):
    """An auto_video.csv row in the same shape as a hand pick (real ms on the video clock)."""
    if not r:
        return None
    out = {"video": r.get("video"), "fps": num(r.get("fps")) or 240, "auto": True,
           "method": r.get("method"), "picked_by": "Swing Lab (automatic)", "analysed": r.get("analysed"),
           "warnings": [w for w in (r.get("warnings") or "").split(" | ") if w],
           "sync_r": num(r.get("sync_r")), "shape_lag_ms": num(r.get("shape_lag_ms")),
           "source": r.get("source") or "drop", "camera": r.get("camera") or None,
           "clock_offset_ms": num(r.get("clock_offset_ms")), "rough_lag_ms": num(r.get("rough_lag_ms"))}
    for k in ("takeaway_ms", "top_ms", "impact_ms"):
        out[k] = num(r.get(k))
    return out


def auto_rank(r):
    """Which automatic pick scores a swing: 240 fps clips (dropped or imported) before live clips.
    Hand picks (video_tempo.csv) always win over both; that is decided by the callers."""
    return 1 if (r.get("source") or "drop") == "live" else 0


def autos_by_swing(session=None):
    """{(session, swing): [auto_video.csv rows, best first]} for clips that still exist."""
    rows = [r for r in auto_rows() if r.get("session") and (not session or r.get("session") == session)
            and media_path(r.get("video") or "")]
    rows.sort(key=lambda r: r.get("analysed") or "", reverse=True)    # newest first within a rank
    rows.sort(key=auto_rank)
    out = {}
    for r in rows:
        out.setdefault((r["session"], int(num(r.get("swing")) or 0)), []).append(r)
    return out


def session_clip_files(session):
    """{swing: [data/video paths]} of the clip files saved for a session (swing_NN.ext, swing_NN_2.ext, ...)."""
    d = VIDEO / session
    out = {}
    if d.is_dir():
        for p in sorted(d.iterdir()):
            m = re.fullmatch(r"swing_(\d+)(?:_\d+)?(\.[A-Za-z0-9]+)", p.name)
            if m and m.group(2).lower() in VIDEO_EXT:
                out.setdefault(int(m.group(1)), []).append(f"data/video/{session}/{p.name}")
    return out


def clip_list(hand, autos, files=()):
    """Every clip of a swing for the page's clip tabs: the hand-picked clip first, then the automatic ones,
    then clips saved but not analysed yet (a live clip has a frame log next to it)."""
    out, seen = [], set()
    if hand and hand.get("video"):
        out.append({"video": hand["video"], "source": "hand", "fps": num(hand.get("fps")) or 240, "scored": True})
        seen.add(hand["video"])
    for i, r in enumerate(autos):
        a = auto_pick(r)
        if r.get("video") in seen:              # the hand-picked clip, also analysed automatically
            out[0]["auto"] = a
            continue
        out.append({"video": r.get("video"), "source": a["source"], "fps": a["fps"], "camera": a.get("camera"),
                    "auto": a, "scored": not out and i == 0})
        seen.add(r.get("video"))
    for v in files:
        if v not in seen:
            fl = read_frames_log(v)
            out.append({"video": v, "source": "live" if fl else "drop", "auto": None, "scored": False,
                        "fps": num((fl or {}).get("meta", {}).get("fps_measured")) if fl else None,
                        "camera": (fl or {}).get("meta", {}).get("camera") if fl else None})
            seen.add(v)
    return out


def save_auto(body):
    video = str(body.get("video") or "")
    if not media_path(video):
        return {"error": "video not found under data/video/"}
    row = {k: "" for k in AUTO_COLS}
    row["video"] = "data/video/" + video[len("data/video/"):] if video.startswith("data/video/") else "data/video/" + video
    sess = body.get("session")
    if sess:
        if not safe_session(sess):
            return {"error": "unknown session"}
        row["session"] = sess
    if body.get("raw"):
        if not raw_file(body["raw"]):
            return {"error": "unknown raw capture"}
        row["raw"] = body["raw"]
    row["swing"] = str(int(num(body.get("swing")) or 1))
    for k in ("fps", "takeaway_ms", "top_ms", "impact_ms", "back_ms", "down_ms", "ratio", "sync_r", "shape_lag_ms",
              "clock_offset_ms", "rough_lag_ms"):
        f = num(body.get(k))
        row[k] = "" if f is None else (f"{f:.4f}" if k in ("ratio", "sync_r") else f"{f:.1f}")
    row["warnings"] = " | ".join(str(w) for w in (body.get("warnings") or []))[:500]
    row["method"] = str(body.get("method") or "")[:120]
    row["source"] = body.get("source") if body.get("source") in SOURCES else "drop"
    row["camera"] = str(body.get("camera") or "")[:80].replace("\n", " ")
    row["analysed"] = time.strftime("%Y-%m-%d %H:%M")
    with _AUTO_LOCK:
        rows = [r for r in auto_rows() if r.get("video") != row["video"]]
        rows.append(row)
        AUTO_CSV.parent.mkdir(parents=True, exist_ok=True)
        tmp = AUTO_CSV.with_suffix(".tmp")
        with open(tmp, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=AUTO_COLS, extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)
        tmp.replace(AUTO_CSV)
    return {"ok": True, "row": row}


def upload_target(q):
    """Where a dropped video goes: data/video/<session>/swing_NN.ext or data/video/raw/<capture>.ext."""
    fname = unquote((q.get("filename") or [""])[0])
    ext = Path(fname).suffix.lower()
    if ext not in VIDEO_EXT:
        return None, "Only .mov, .mp4 or .m4v videos."
    sess, raw = (q.get("session") or [""])[0], (q.get("raw") or [""])[0]
    swing = int(num((q.get("swing") or ["1"])[0]) or 1)
    if sess:
        if not safe_session(sess):
            return None, "unknown session"
        base = VIDEO / sess / f"swing_{swing:02d}"
    elif raw:
        p = raw_file(raw)
        if not p:
            return None, "unknown raw capture"
        base = VIDEO / "raw" / (p.stem.replace(" ", "_") + ("" if swing == 1 else f"_swing{swing}"))
    elif q.get("shot"):                          # a shot with any club, for the shot video (shotvideo.py)
        from .shotvideo import shot_target
        return shot_target(ext), None
    else:
        return None, "no swing given"
    target, n = base.with_suffix(ext), 2
    while target.exists():                      # never overwrite a video that is already there
        target = base.parent / f"{base.name}_{n}{ext}"
        n += 1
    return target, None


# ---------------------------------------------------------------- live clips, phone cameras, 240 fps import
# Live clips (Record page camera or a paired phone) are saved like dropped videos
# (data/video/<session>/swing_NN.<mp4|webm>, never over a file) with a frame log next to them
# (swing_NN.frames.csv: one row per camera frame with its wall-clock time, and '# key=value' lines on
# top: the clock offset to this Mac, the swing's impact time on this Mac's clock, the measured fps).
# The page then runs vsync.js with the clocks' rough placement (live_prior) and saves the picks with
# method "live". 240 fps clips from the video inbox are copied in and analysed with fps 240.
FRAMES_MAX = 20 << 20
FRAME_COLS = "presented,media_time_s,capture_time_ms,expected_display_ms,wall_ms"


def frames_path(video_rel):
    p = media_path(video_rel or "")
    if not p or p.suffix.lower() not in VIDEO_EXT:
        return None
    return p.with_name(p.stem + ".frames.csv")


def save_frames(video_rel, data, extra=None):
    """Writes the frame log of a live clip (new file only), with extra '# key=value' lines on top."""
    fp = frames_path(video_rel)
    if not fp:
        return {"error": "video not found under data/video/"}
    if fp.exists():
        return {"error": f"{fp.name} already exists"}
    lines = data.decode("utf-8", "replace").splitlines()
    if FRAME_COLS not in lines:
        return {"error": "not a frame log"}
    head = [f"# {k}={str(v).replace(chr(10), ' ').replace(' ', '_')}" for k, v in (extra or {}).items() if v not in (None, "")]
    fp.write_text("\n".join(head + lines) + "\n", encoding="utf-8")
    return {"ok": True, "frames_log": "data/video/" + fp.relative_to(VIDEO.resolve()).as_posix()}   # media_path resolves


def read_frames_log(video_rel):
    fp = frames_path(video_rel)
    if not fp or not fp.exists():
        return None
    meta, rows, cols = {}, [], None
    for line in fp.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("#"):
            k, _, v = line[1:].strip().partition("=")
            meta[k.strip()] = v.strip()
        elif line == FRAME_COLS:
            cols = line.split(",")
        elif cols and line[:1].isdigit():
            rows.append(dict(zip(cols, line.split(","))))
    return {"meta": meta, "wall_ms": [num(r.get("wall_ms")) for r in rows if num(r.get("wall_ms")) is not None]}
