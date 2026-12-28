"""A v2 swing's 1 ms raw data and the club's orientation through it."""
import math
import re

from .common import CAD, apply_corr, load_corr, num, read_csv
from .clubs import club_spec, head_meta
from .library import safe_session
import headmodel
import importer
import orient


def read_raw_v2(path):
    """A v2 raw swing (raw_NN.csv: '# odr_hz=.. gyro_mdps_per_lsb=..' header, counts) in units:
    rows of t_ms, gyro dps (x, y, z), low-g g (x, y, z), high-g g (x, y, z); and the header scales."""
    scales, rows = {}, []
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if line.startswith("#"):
                for kv in line[1:].split():
                    k, _, v = kv.partition("=")
                    if num(v) is not None:
                        scales[k] = float(v)
                continue
            if not line[:1].isdigit():
                continue
            try:
                rows.append([int(x) for x in line.split(",")[:10]])
            except ValueError:
                continue
    g = scales.get("gyro_mdps_per_lsb", 140.0) / 1000      # board-written; defaults = swingcore/config.h
    a = scales.get("xl_mg_per_lsb", 0.488) / 1000
    hg = scales.get("hg_mg_per_lsb", 10.417) / 1000
    out = [[r[0] / 1000, r[1] * g, r[2] * g, r[3] * g, r[4] * a, r[5] * a, r[6] * a, r[7] * hg, r[8] * hg, r[9] * hg]
           for r in rows]
    return scales, out


_V2RAW = {}
V2_EVENTS = ("address_start", "takeaway", "top", "top_valley", "impact", "finish")


def v2raw(path, bias=(0.0, 0.0, 0.0)):
    """raw_NN.csv at 1 ms: per ms the mean of each axis and the largest magnitude, plus the
    detector's filtered rate (bias removed, 3-point median per axis, magnitude, EMA 0.5 per sample,
    as swingcore/detector does) and the sample gaps. Cached by file time."""
    key = (str(path), path.stat().st_mtime, tuple(bias))
    if key in _V2RAW:
        return _V2RAW[key]
    scales, rows = read_raw_v2(path)
    out = {"scales": scales, "rows": len(rows), "gaps": 0, "points": []}
    if not rows:
        return out
    dt = sorted(rows[i + 1][0] - rows[i][0] for i in range(len(rows) - 1)) or [1]
    nominal = dt[len(dt) // 2]
    out["gaps"] = sum(1 for i in range(len(rows) - 1) if rows[i + 1][0] - rows[i][0] > 1.5 * nominal)
    out["sample_ms"] = nominal
    ema, hist = None, []
    bins = {}
    for r in rows:
        w = [r[1] - bias[0], r[2] - bias[1], r[3] - bias[2]]
        hist = (hist + [w])[-3:]
        med = [sorted(x[k] for x in hist)[len(hist) // 2] for k in range(3)]
        m = math.sqrt(sum(v * v for v in med))
        ema = m if ema is None else ema + 0.5 * (m - ema)
        b = int(r[0] // 1)
        e = bins.setdefault(b, [0, [0.0] * 3, 0.0, 0.0, 0.0, 0.0])
        e[0] += 1
        for k in range(3):
            e[1][k] += w[k]
        e[2] = max(e[2], math.sqrt(sum(v * v for v in w)))
        e[3] = max(e[3], ema)
        e[4] = max(e[4], math.sqrt(r[4] ** 2 + r[5] ** 2 + r[6] ** 2))
        e[5] = max(e[5], math.sqrt(r[7] ** 2 + r[8] ** 2 + r[9] ** 2))
    for b in sorted(bins):
        n, sm, rate, filt, lo, hi = bins[b]
        out["points"].append([b, round(sm[0] / n, 1), round(sm[1] / n, 1), round(sm[2] / n, 1), round(rate, 1),
                              round(filt, 1), round(lo, 3), round(hi, 2)])
    if len(_V2RAW) > 64:
        _V2RAW.clear()
    _V2RAW[key] = out
    return out


def api_v2raw(q, name, swing):
    """GET /api/v2raw/<session>/<swing>: a v2 swing's raw_NN.csv at 1 ms with its events and ranges."""
    d = safe_session(name)
    if not d:
        return None
    row = next((r for r in read_csv(d / "swings.csv") if str(r.get("swing")) == str(swing)), None)
    fname = (row or {}).get("raw_file") or ""
    if not row or not re.fullmatch(r"raw_\d+\.csv", fname) or not (d / fname).exists():
        return {"available": False}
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
            "events": events, "profile_t0_ms": num(row.get("v2_profile_t0_ms")),
            "cols": ["t_ms", "gx", "gy", "gz", "rate", "filtered", "lowg", "highg"], "points": r["points"]}


_V2ORIENT = {}


def calibrated_mount(row):
    """(shaft, face) in the sensor's axes from the swing's alignment calibration, or None (none, or not unit vectors)."""
    if row.get("v2_aligned") != "cal":
        return None
    v = [tuple(num(row.get(f"v2_align_{k}_{a}")) for a in "xyz") for k in ("shaft", "face")]
    if any(x is None for d in v for x in d) or any(abs(sum(x * x for x in d) - 1) > 0.01 for d in v):
        return None
    return tuple(v)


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
    key = (str(path), path.stat().st_mtime, bias, club["lie_deg"], mount, source)
    if key not in _V2ORIENT:
        scales, rows = read_raw_v2(path)
        if len(_V2ORIENT) > 32:
            _V2ORIENT.clear()
        _V2ORIENT[key] = orient.orientation(rows, events, bias, lie_deg=club["lie_deg"], odr_hz=scales.get("odr_hz"), mount=mount,
                                            source=source)
    out = dict(_V2ORIENT[key])
    if out.get("available"):
        out["club"] = club
    out["events"] = events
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
