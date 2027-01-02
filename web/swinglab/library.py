"""Sessions and swings as read from data/raw/: rate profiles, session and swing rows, the hand-picked videos."""
import json
import re

from .tee import tee_of
from .common import RAW, VIDEO, _address, apply_corr, num, read_csv, version_of


# The gyro reads at most ±2000 °/s per axis, so the rate magnitude can't pass 2000·√3 ≈ 3464 °/s.
# Anything above that is a garbled serial line (e.g. 2026-11-12_ApproachWedge_01 swing 3: 141 730 °/s
# at 1710 ms); it's hidden from the charts and the video sync. The file on disk is left as it is.
# v2 (LSM6DSV320X at +/-4000 dps per axis) can really reach 4000*sqrt(3) ~ 6930 dps, so its
# limit is that plus a margin; v1 keeps 3500.
MAX_RATE_DPS = 3500
MAX_RATE_DPS_V2 = 7700
BIN_MS_PROFILE = 5                                  # the swing report's profile: one row per 5 ms


def read_profile(path, max_dps=MAX_RATE_DPS):
    out = []
    for r in read_csv(path):           # rows cut by a serial drop-out are skipped
        t, v = num(r.get("t_ms")), num(r.get("rate_dps"))
        if t is not None and v is not None and 0 <= v <= max_dps:
            out.append((int(t), v))
    return out


def safe_session(name):
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", name or ""):
        return None
    d = RAW / name
    return d if d.is_dir() else None


def session_meta(d, corr, versions):
    try:
        js = json.loads((d / "session.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        js = {"name": d.name}
    js.setdefault("name", d.name)
    apply_corr(corr, d.name, js)
    v = version_of(js.get("start", ""), versions) if versions else None
    js["version"] = v["version"] if v else None
    swings = read_csv(d / "swings.csv")
    statics = read_csv(d / "statics.csv")
    js["n_swings"] = len(swings)
    js["n_statics"] = len(statics)
    js["n_tempo"] = sum(1 for s in swings if num(s.get("tempo_ratio")))
    js["has_video"] = (VIDEO / d.name).is_dir()
    return js


def board_of(r, who_am_i=None):
    """'v2' for prototype v2.0 (swing_lab_v2 firmware, LSM6DSV320X), else 'v1'."""
    if str(r.get("fw") or "").startswith("swing_lab_v2") or r.get("raw_file"):
        return "v2"
    return "v2" if str(who_am_i or "").upper() == "0X73" else "v1"


def session_who(d):
    try:
        return json.loads((d / "session.json").read_text(encoding="utf-8")).get("who_am_i")
    except (OSError, ValueError):
        return None


LEAN = 1.5      # deg the club's path reads too far in to out (swingpath.py says from what): taken off every path from that address, one right-handed player's. 0 turns it off


def from_address(r):
    """The face and path at impact of a v2 row, measured from where the face pointed at address, as the replay and swing_path() do: the row's
    changed columns. The club measures both from square to the shaft at address. That line turns with the hands: on 2026-12-30 the face read
    10 and 17 deg "closed" there with the hands set forward and 16 "open" with them back. Face to path is the same from either line, but for
    LEAN, which swing_path() takes off the path and not off the face: the ball's flight showed no such lean in the face (5 clean and 4 thin hits, 2026-12-31)."""
    at = num(r.get("v2_address_face_deg"))
    if at is None:
        return {}
    out = {"v2_face_deg": -at, "v2_path_deg_experimental": at - LEAN}
    return {k: round(num(r[k]) + v, 2) for k, v in out.items() if num(r.get(k)) is not None}


def swing_row(name, r, corr, who_am_i=None):
    apply_corr(corr, name, r, r.get("swing"))
    out = dict(r)
    out["board"] = board_of(r, who_am_i)
    try:   # the v1 accel calibration and mounting (MPU-6050 on the Uno) only apply to v1
        out["address"] = _address(r) if out["board"] == "v1" else None
    except (KeyError, TypeError, ValueError):
        out["address"] = None
    for k, v in r.items():
        f = num(v)
        if f is not None and k not in ("swing", "time", "club", "notes", "profile_file", "raw_file", "fw"):
            out[k] = f
    out.update(from_address(out))
    out["swing"] = int(num(r.get("swing")) or 0)
    out["session"] = name
    out["tee_in"] = tee_of(name, out["swing"])          # what the player said, in from the mat to the ball: 0 = on the mat, None = not known
    # not golf swings, so the Player pages, goals and progress leave them out (the Lab still lists them, and Swings
    # shows them on request): a synthetic swing sent through the board's pipeline (v2 'S', 0.5.2+), and anything
    # recorded with the board on the bench. A club set in session_corrections.csv makes a bench swing count again.
    out["dry_run"] = bool(re.search(r"dry[ -]?run", f"{r.get('fw') or ''} {r.get('notes') or ''}", re.I))
    club = str(r.get("club") or "").strip().lower()
    bench = club == "bench" or (not club and re.search(r"_bench(_|$)", name, re.I))
    out["test"] = "dry run" if out["dry_run"] else "bench" if bench else None
    mx = [num(r.get(f"max_abs_gyro_dps_{a}")) for a in "xyz"]
    mx = [m for m in mx if m is not None]
    out["max_axis_dps"] = max(mx) if mx else None
    return out


def video_picks():
    return read_csv(VIDEO / "video_tempo.csv")
