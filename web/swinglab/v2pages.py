"""The pages' API for one v2 swing: its raw data at 1 ms, and the club's turning and place through it for the replay."""
import re

from .common import CAD, apply_corr, load_corr, num, read_csv
from .clubs import club_spec, head_meta
from .library import safe_session
from .pathvideo import with_video
from .after import after
from .tee import tee_of
from .reread import end_ms, path_of, reread
from .swingpath import moved
from .v2swing import V2_EVENTS, calibrated_mount, read_raw_v2, v2raw
import headmodel
import importer
import orient


def api_v2raw(q, name, swing):
    """GET /api/v2raw/<session>/<swing>: a v2 swing's raw_NN.csv at 1 ms with its events and ranges."""
    d = safe_session(name)
    if not d:
        return None
    row = next((r for r in read_csv(d / "swings.csv") if str(r.get("swing")) == str(swing)), None)
    fname = (row or {}).get("raw_file") or ""
    if not row or not re.fullmatch(r"raw_\d+\.csv", fname) or not (d / fname).exists():
        return {"available": False}
    path, row = path_of(d, row), reread(d, row)
    bias = tuple(num(row.get(f"gyro_bias_dps_{a}")) or 0.0 for a in "xyz")
    r = v2raw(d / fname, bias)
    sc = r["scales"]
    fs = {"gyro_dps": num(row.get("cfg_gyro_fs_dps")) or 4000, "lowg_g": num(row.get("cfg_xl_fs_g")) or 16,
          "highg_g": num(row.get("cfg_hg_fs_g")) or 320}
    # the largest count each channel can give (gyro +/-4000 dps = +/-28 571 counts at 140 mdps)
    lsb = {"gyro_dps": sc.get("gyro_mdps_per_lsb", 140.0) / 1000, "lowg_g": sc.get("xl_mg_per_lsb", 0.488) / 1000,
           "highg_g": sc.get("hg_mg_per_lsb", 10.417) / 1000}
    clip = {k: min(fs[k], 32767 * lsb[k]) for k in fs}
    events = {}
    for k in V2_EVENTS:      # -1 = not found (e.g. the finish after the capture's 300 ms past the peak)
        v = num(row.get(f"v2_{k}_ms"))
        events[k] = v if v is not None and v >= 0 else None
    return {"available": True, "file": fname, "rows": r["rows"], "odr_hz": sc.get("odr_hz"),
            "sample_ms": r.get("sample_ms"), "gaps": r["gaps"], "fs": fs, "clip": clip, "lsb": lsb,
            "events": events, "end_ms": end_ms(d, row), "after_ms": ((api_v2orient(q, name, swing) or {}).get("after") or {"t_ms": [None]})["t_ms"][-1], "profile_t0_ms": num(row.get("v2_profile_t0_ms")),
            "cols": ["t_ms", "gx", "gy", "gz", "rate", "filtered", "lowg", "highg"], "points": r["points"]}


def _move(o, path, end):
    """Adds the clubhead's measured place to orientation()'s track (head_at: metres from its place at address, one per time) and where a hit or knock ended it."""
    if not o.get("available"):
        return
    if end is not None:
        o["end_ms"] = end
    if not path or not path["available"]:
        return
    P, k, at = path["points"], 0, []
    for t in o["t_ms"]:
        while k < len(P) - 2 and P[k + 1][0] < t:
            k += 1
        a, b = P[k], P[k + 1]
        u = max(0.0, min(1.0, (t - a[0]) / (b[0] - a[0])))
        at.append([round(a[j] + (b[j] - a[j]) * u, 4) for j in (1, 2, 3)])
    o["head_at"] = at
    o.update({k: path[k] for k in ("contact_ms", "hit", "path_deg", "lean_off_deg", "plane_deg", "plane_way_deg", "descent_deg", "low_point_in", "rise_m", "place", "place_from", "from_ms")})


_V2ORIENT = {}


def api_v2orient(q, name, swing):
    """GET /api/v2orient/<session>/<swing>: the club's orientation through a v2 swing (quaternions every
    ~2 ms from raw_NN.csv's gyro, bias at arming removed), for the replay. See web/orient.py."""
    d = safe_session(name)
    if not d:
        return None
    row = next((r for r in read_csv(d / "swings.csv") if str(r.get("swing")) == str(swing)), None)
    fname = (row or {}).get("raw_file") or ""
    if not row or not re.fullmatch(r"raw_\d+\.csv", fname) or not (d / fname).exists():
        return {"available": False}
    place, row = path_of(d, row), reread(d, row)
    path = d / fname
    bias = tuple(num(row.get(f"gyro_bias_dps_{a}")) or 0.0 for a in "xyz")
    events = {}
    for k in V2_EVENTS:
        v = num(row.get(f"v2_{k}_ms"))
        events[k] = v if v is not None and v >= 0 else None
    apply_corr(load_corr(), name, row, row.get("swing"))
    settings = importer.load_settings()
    club = club_spec(row.get("club"), settings)
    pose = headmodel.pose_of_head(CAD, row.get("v2_head"))      # the swing's sensor sat in a printed head
    mount = pose and (tuple(pose["in_sensor_axes"]["shaft"]), tuple(pose["in_sensor_axes"]["face"]))
    measured = calibrated_mount(row)                             # sketch 0.8.0 on: the board's alignment calibration
    mount, source = (measured, "cal") if measured else (mount, "cad")   # measured: needs no CAD file
    key = (str(path), path.stat().st_mtime, bias, club["lie_deg"], mount, source, tuple(events.values()), tee_of(name, swing))
    if key not in _V2ORIENT:
        scales, rows = read_raw_v2(path)
        end, whole = end_ms(d, row), rows
        if end is not None:
            rows = [r for r in rows if r[0] <= end + 0.01]            # from there on the gyro is upset
        if len(_V2ORIENT) > 32:
            _V2ORIENT.clear()
        o = orient.orientation(rows, events, bias, lie_deg=club["lie_deg"], odr_hz=scales.get("odr_hz"), mount=mount, source=source)
        _move(o, place, end)
        if o.get("head_at") and place["hit"]:                         # how it probably went on: only to look at
            try:
                o["after"] = after(o, place, whole, bias, row.get("v2_head"))
            except (ArithmeticError, LookupError, ValueError):
                o["after"] = None
        _V2ORIENT[key] = o                                            # whole: another request may read it at once
    out = dict(_V2ORIENT[key])
    if out.get("head_at"):                                            # the path as the card shows it: from the video if there is one
        shown = with_video(place, name, swing)
        out.update({k: shown[k] for k in ("path_deg", "lean_off_deg", "plane_way_deg", "path_from")})
        if shown["place_from"] == "video":                            # and the club passes where the video saw it
            out["head_at"] = [[round(a + b, 4) for a, b in zip(h, moved(place, t, shown["place"]))] for t, h in zip(out["t_ms"], out["head_at"])]
            out.update({k: shown[k] for k in ("place", "place_from")})
        out["video"] = shown["video"]
    if out.get("available"):
        out["club"] = club
    out["events"] = events
    out["tee_in"] = tee_of(name, swing)                               # the ball is drawn at that height
    out["measured"] = {"lie_deg": num(row.get("v2_address_lie_deg")), "loft_deg": num(row.get("v2_address_loft_deg"))}
    out["head"] = head_meta(settings, pose and pose["head"])
    out["align"] = {"source": row.get("v2_aligned") or None, "head": row.get("v2_head") or None,
                    "warning": row.get("v2_align_warning") or None}
    if row.get("v2_motion"):
        out["missing"] = "Too many sensor samples are missing before impact: from there on the drawn club is a guess."
    if row.get("v2_head") and not mount:
        out["align"]["warning"] = (f"the files of head {row['v2_head']} can't be read from hardware/cad, so the club may be "
                                   "drawn turned the wrong way")
    return out
