"""The import inbox: 240 fps clips and the phone app's swing files."""
from pathlib import Path
from urllib.parse import unquote

from .common import RAW, ROOT, VIDEO, num, read_csv
from .clips import upload_target
from .media import frame_times_cached
from .recorder import RECORDER, phone_sync
from . import labtests, tee
import importer
import movmeta
import phonesync


# ---- 240 fps import from the video inbox
def _inbox_file(name):
    inbox = importer.inbox_path()
    name = Path(unquote(name or "")).name
    try:
        names = {p.name for p in importer.list_clips(inbox)}
    except OSError:
        return None
    return inbox / name if name in names else None


def api_import_scan(q):
    s = importer.load_settings()
    swings = importer.swing_times([RAW, ROOT / "data" / "processed" / "recovered"], read_csv)
    res = importer.scan(importer.inbox_path(s), swings, VIDEO, frame_times_cached)
    res["setting"] = s["video_inbox"]
    return res


def api_import_swings(q):
    """Lab > Import: swing records from the phone app (AirDrop / Files) in the inbox."""
    s = importer.load_settings()
    return phonesync.scan_inbox(phone_sync(), importer.inbox_path(s))


def _tees(names, res):
    """The heights the phone app sent along with its files (its manifest), for the swings that are new here."""
    said, new = phonesync._manifests(importer.inbox_path()), {}
    for r in phonesync.scan_inbox(phone_sync(), importer.inbox_path())["swings"]:
        got = res.get(r["name"]) or {}
        v = tee._good((said.get(r.get("sha256")) or ({}, None))[0].get("tee_in"))
        if got.get("new") and v is not None:
            new[got["session"], got["swing"]] = v
    tee.set_tees(new)


def import_swings(body):
    names = body.get("names")
    if not isinstance(names, list) or not names or len(names) > phonesync.MAX_BATCH:
        return {"ok": False, "error": "names must be a list of files in the inbox"}
    try:
        res = phonesync.import_inbox(phone_sync(), importer.inbox_path(), [str(n) for n in names],
                                     club=str(body.get("club") or "").strip()[:40] or None)
    except phonesync.SyncError as e:
        return {"ok": False, "error": str(e)}
    new = sorted({v["session"] for v in res.values() if v.get("new")})
    if new:
        labtests.swings_arrived()
        try:
            _tees(names, res)
        except Exception as e:                              # the swings are in already
            RECORDER.emit("logger", f"The tee heights weren't kept: {e}")
        RECORDER.emit("phone_sync", f"Imported {sum(1 for v in res.values() if v.get('new'))} swing(s) from the inbox: "
                      f"{', '.join(new)}", sessions=new)
    return {"ok": True, "imported": res, "sessions": new}


def import_settings(body):
    p = Path(str(body.get("video_inbox") or "")).expanduser()
    if not p.is_absolute() or not p.is_dir():
        return {"ok": False, "error": f"{p} is not a folder on this Mac"}
    return {"ok": True, "settings": importer.save_settings(video_inbox=str(body.get("video_inbox")))}


def import_confirm(body):
    out = []
    for it in body.get("items") or []:
        name, sess, sw = it.get("name"), str(it.get("session") or ""), int(num(it.get("swing")) or 0)
        src = _inbox_file(name)
        if not src:
            out.append({"name": name, "error": "not in the video inbox any more"})
            continue
        target, err = upload_target({"session": [sess], "swing": [str(sw)], "filename": [src.name]})
        if err:
            out.append({"name": name, "error": err})
            continue
        try:
            info = movmeta.clip_info(src, frame_times_cached)
            importer.copy_in(src, target, info)
        except Exception as e:
            out.append({"name": name, "error": str(e)})
            continue
        rel = "data/video/" + target.relative_to(VIDEO).as_posix()
        importer.record_import(VIDEO, src, rel, sess, sw, info)
        out.append({"name": name, "video": rel, "session": sess, "swing": sw, "fps": 240})
    return {"ok": True, "imported": out}
