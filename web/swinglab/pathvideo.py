"""The swing path from the swing's own clip, when it was filmed from behind, down the target line (tools/path_video.py does the reading).

Reading one clip takes a good ten seconds, so it is done once, one clip at a time and at low priority, when a page first asks for the swing,
and kept in data/video/path_video.json. Until then, and for a clip it can't read, the pages have the club's own path.
"""
import importlib.util
import json
import subprocess
import sys
import threading

from .clips import session_clip_files
from .common import HERE, VIDEO
from .library import safe_session
from .media import media_path

VERSION = 3                                             # of the reading: a new one reads every clip again
NEEDS = ("cv2", "numpy", "scipy")                       # what only the reading needs: without them the club's path stands alone
LONGEST = 240                                           # s for one clip
KEPT = VIDEO / "path_video.json"
_lock, _waiting, _failed = threading.Condition(), [], {}
_kept, _worker = None, None


def _read(clip, session, swing):
    """One clip read in a process of its own: the tool's answer, or None when it broke."""
    try:
        out = subprocess.run([sys.executable, str(HERE / "tools" / "path_video.py"), str(clip), str(session), str(swing)], capture_output=True, text=True, timeout=LONGEST)
        got = json.loads((out.stdout.strip().splitlines() or ["{}"])[-1])
        if "path_deg" in got or "why" in got:
            return got
        said = out.stderr.strip().splitlines()[-3:] or [f"stopped with {out.returncode}"]
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        said = [str(e)]
    print(f"The path couldn't be read from {clip}:", *said, sep="\n  ")       # in Swing Lab's window
    return None


def _all():
    global _kept
    if _kept is None:
        try:
            _kept = json.loads(KEPT.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _kept = {}
    return _kept


def _work():
    while True:
        with _lock:
            while not _waiting:
                _lock.wait()
            key, job = _waiting[-1]                          # the last one asked for is the one being looked at
        got = _read(*job)
        with _lock:
            _waiting[:] = [w for w in _waiting if w[0] != key]
            if got is None:
                _failed[key] = {"why": "reading it went wrong"}        # not kept: tried again when Swing Lab starts again
                continue
            _all()[key] = got
            try:
                new = KEPT.with_suffix(".new")
                new.write_text(json.dumps(_kept, indent=0), encoding="utf-8")
                new.replace(KEPT)
            except OSError:
                pass                                         # still there until Swing Lab stops


def video_path(session, swing):
    """{"state": "none" (no clip) | "reading" | "no" (with why) | "yes" (with path_deg, error_deg)}.
    When the club met the ball or passed its place, ms into the clip: contact_ms with "yes", front_ms with "no" if the clip was filmed from the front."""
    global _worker
    d = safe_session(session)
    clips = session_clip_files(session).get(int(swing), []) if d else []
    if not clips:
        return {"state": "none"}
    if not all(importlib.util.find_spec(m) for m in NEEDS):
        return {"state": "no", "why": "this computer needs numpy, scipy and opencv-python-headless for it first"}
    why = None
    for rel in clips:
        p = media_path(rel)
        if not p:
            continue
        st = p.stat()
        key = f"{VERSION} {rel} {st.st_size} {st.st_mtime_ns}"
        with _lock:
            got = _all().get(key) or _failed.get(key)
            if got is None:
                _waiting[:] = [w for w in _waiting if w[0] != key] + [(key, (p, d, int(swing)))]      # an open page keeps asking: its swing is next
                if _worker is None:
                    _worker = threading.Thread(target=_work, daemon=True, name="path-video")
                    _worker.start()
                _lock.notify_all()
                return {"state": "reading"}
        if "path_deg" in got:
            return {**got, "state": "yes"}
        why = why or got
    return {"state": "no", **{k: why[k] for k in ("why", "front_ms") if k in why}} if why else {"state": "none"}


MOST = 200                                              # swings a phone asks for at once


def for_phone(body, known):
    """POST /api/phone/paths {sha256: [...]}: what the videos say of a phone's swings, by each one's recording. known: {sha256: {session, swing}}.
    -> (answer, http code); the answer's paths has video_path()'s answer for every swing the Mac has."""
    hashes = body.get("sha256")
    if not isinstance(hashes, list) or len(hashes) > MOST or not all(isinstance(h, str) for h in hashes):
        return {"error": f"sha256 must be a list of at most {MOST}"}, 400
    out = {}
    for h in hashes:
        if h in known:
            v = video_path(known[h]["session"], known[h]["swing"])
            if not all(importlib.util.find_spec(m) for m in NEEDS) and v["state"] == "no":
                v = {"state": "no", "why": "it needs numpy, scipy and opencv-python-headless for it first"}      # "this computer" would be the phone
            out[h] = {k: v[k] for k in ("state", "why", "path_deg", "error_deg", "place", "contact_ms", "front_ms") if k in v}
    return {"ok": True, "paths": out}, 200


def with_video(p, session, swing):
    """swing_path()'s answer with the path the pages show: from the video when it could be read, else the club's own. The club's stays in club_path_deg:
    the face is measured from the same line as that one, so face to path is worked out from it."""
    if not p or not p.get("available"):
        return p
    v, own = video_path(session, swing), p["path_deg"]
    out = {**p, "club_path_deg": own, "path_from": "club", "video": {k: v[k] for k in ("state", "why") if k in v}, "plus_minus": {**p["plus_minus"], "club_path_deg": p["plus_minus"]["path_deg"]}}
    if v["state"] == "yes":
        more = own - v["path_deg"]                            # the target line in the club's world is turned by this much more
        out.update(path_deg=v["path_deg"], path_from="video", lean_off_deg=round(p["lean_off_deg"] + more, 2),
                   plane_way_deg=None if p["plane_way_deg"] is None else round(p["plane_way_deg"] - more, 2))
        out["plus_minus"]["path_deg"] = v["error_deg"]
        if v.get("place") and not p["hit"]:                  # where the head really passed: the points go there
            from .swingpath import moved
            out.update(place=v["place"], place_from="video",
                       points=[[s[0]] + [round(a + b, 4) for a, b in zip(s[1:4], moved(p, s[0], v["place"]))] + s[4:] for s in p["points"]])
    return out
