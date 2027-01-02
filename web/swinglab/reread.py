"""Swings of a calibrated club, read again from their raw recording where the club itself was late.

Club software before 0.9.6 took the fastest turn as contact when it felt no hit. That is 6 to 30 ms after the club was back at the
ball, so face, loft, lean and speed "at impact" came from the follow-through, and at the 11 hits it missed from the shaking of
the gyro. Contact here is swing_path()'s: the hit itself, or without one the moment the club is back where it was at address.
swing_path() then gives the club's angles by the board's own rules: over the 52 swings of 2026-12-30 within 1 deg of what
software 0.9.6 makes of the same recordings. At three of the missed hits it took so much of the shaking for the swing that it found
no top and gave no numbers at all: found() looks for the start and the top before the hit. The files in data/raw/ stay as they are; only what the pages show changes.
"""
import math
import re

from .common import num, read_csv
from .swingpath import find_swing, swing_path
from .tee import tee_of
from .v2swing import calibrated_mount, read_raw_v2

RIGHT_FROM = (0, 9, 6)                                  # the club finds contact itself from this software on
MOVED = 1.0                                             # ms: closer to the club's own moment than this, its numbers stand
NO_TOP = "top of swing not found"                       # what the club says of such a swing
JOLT, LATEST = 3.0, 1000.0                              # g between two readings (41 swings that hit nothing: 1.4 at the most); a recording ends 300 to 500 ms after the ball
_DONE = {}


def raw_of(d, row):
    """The swing's raw recording, or None."""
    fname = (row or {}).get("raw_file") or ""
    return d / fname if re.fullmatch(r"raw_\d+\.csv", fname) and (d / fname).exists() else None


def _once(key, work):
    if key not in _DONE:
        while len(_DONE) >= 5000:
            _DONE.pop(next(iter(_DONE)), None)              # the oldest
        out = _DONE[key] = work()
        return out
    return _DONE.get(key)


def _bias(row):
    return tuple(num(row.get(f"gyro_bias_dps_{a}")) or 0.0 for a in "xyz")


def found(d, row):
    """The row with the start and the top of the swing, if club software before RIGHT_FROM found no top in a swing with a hit; else the row itself."""
    fw, raw = _software(row or {}), raw_of(d, row)
    if not raw or not fw or fw >= RIGHT_FROM or row.get("v2_status") != NO_TOP or any(num(row.get(f"v2_{k}_ms")) is not None for k in ("takeaway", "top", "impact")) or not calibrated_mount(row):
        return row
    f = _once((str(raw), raw.stat().st_mtime, "found", _bias(row)), lambda: find_swing(read_raw_v2(raw)[1], _bias(row)))
    return {**row, "v2_address_start_ms": f"{f['address_ms']:.2f}", "v2_takeaway_ms": f"{f['takeaway_ms']:.2f}", "v2_top_ms": f"{f['top_ms']:.2f}",
            "v2_top_valley_ms": f"{f['valley_ms']:.2f}"} if f else row


def path_of(d, row):
    """swing_path() for a row of swings.csv as it was recorded, or None: not a calibrated v2 swing with a raw recording. Kept while the server runs."""
    row = found(d, row)
    raw, mount = raw_of(d, row), calibrated_mount(row or {})
    if not raw or not mount:
        return None
    args = (mount, _bias(row), num(row.get("v2_takeaway_ms")), num(row.get("v2_top_ms")),
            num(row.get("v2_impact_ms")) if row.get("v2_ball") == "yes" else None, num(row.get("v2_address_start_ms")))
    (shaft, face), *rest = args
    tee = tee_of(d.name, row.get("swing"))
    return _once((str(raw), raw.stat().st_mtime, args, tee), lambda: swing_path(read_raw_v2(raw)[1], shaft, face, *rest, tee_in=tee))


def end_ms(d, row):
    """The last reading the club can be followed to (ms), or None: the end of the recording. A real hit, or a knock on the mat, shakes the
    gyro for up to 0.2 s: it then reads turns the club never made. Without a calibrated path the first jolt after the top counts, also one too
    soft or too slow to be a hit (bench taps); without a top, the first in the recording's last LATEST ms."""
    p = path_of(d, row)
    if p and p["available"]:
        return p["end_ms"]
    raw, top = raw_of(d, row), num((row or {}).get("v2_top_ms"))
    if not raw:
        return None

    def work():
        rows = read_raw_v2(raw)[1]
        since = top if top is not None and top >= 0 else rows[-1][0] - LATEST if rows else 0
        return next((a[0] for a, b in zip(rows, rows[1:]) if a[0] > since and math.dist(a[7:10], b[7:10]) > JOLT), None)
    return _once((str(raw), raw.stat().st_mtime, top, row.get("v2_ball"), row.get("v2_impact_ms")), work)


def _numbers(p):
    """The columns of swings.csv that a path gives."""
    c = p["club"]
    return {"v2_impact_ms": f"{p['contact_ms']:.2f}", "v2_ball": "yes" if p["hit"] else "no",
            "v2_face_deg": c["face_deg"], "v2_shaft_lean_deg": c["lean_deg"], "v2_dyn_loft_deg": c["loft_deg"], "v2_dyn_lie_deg": c["lie_deg"],
            "v2_face_rate_dps": c["face_rate_dps"], "v2_path_deg_experimental": c["path_deg"], "v2_attack_deg_experimental": c["attack_deg"],
            "v2_speed_c_mps": round(p["speed_mph"] / 2.2369363, 2), "v2_speed_c_peak_mps": round(p["top_speed_mph"] / 2.2369363, 2),
            "v2_speed_c_peak_ms": "", "v2_speed_a_mps": "", "v2_speed_b_mps": ""}       # the last two aren't worked out here


def _from_nothing(d, row):
    """reread() for a swing the club gave no numbers for."""
    r, p = found(d, row), path_of(d, row)
    if r is row or not p or not p["available"] or not p["hit"]:
        return row
    start, top, hit, a = float(r["v2_takeaway_ms"]), float(r["v2_top_ms"]), p["contact_ms"], p["address"]
    back, down, t0 = top - start, hit - top, num(row.get("v2_profile_t0_ms"))
    out = {**r, **_numbers(p), "reread_from": NO_TOP, "v2_status": "ok, read again from the recording", "tempo_note": "",
           "v2_backswing_1ms": f"{back:.1f}", "v2_downswing_1ms": f"{down:.1f}", "v2_ratio_1ms": f"{back / down:.3f}", "v2_peak_dps": p["peak_dps"], "peak_rate_dps": p["peak_dps"],
           "v2_address_face_deg": a["face_deg"], "v2_address_loft_deg": a["loft_deg"], "v2_address_lie_deg": a["lie_deg"],
           "backswing_ms": round(back), "downswing_ms": round(down), "tempo_ratio": round(back / down, 2)}
    if t0 is not None:
        out.update(tempo_start_ms=round(start - t0), tempo_top_ms=round(top - t0), tempo_peak_ms=round(hit - t0))
    return {k: v if v is None else str(v) for k, v in out.items()}


def _software(row):
    m = re.search(r"swing_lab_v2 (\d+)\.(\d+)\.(\d+)", row.get("fw") or "")
    return tuple(int(x) for x in m.groups()) if m else None


def reread(d, row):
    """The row with its numbers at impact read again, if the club's software was too old to find contact and was off by over MOVED; else the row itself.
    reread_ms says how much later than contact the club had put it (- = earlier); reread_from what it said where it gave no numbers."""
    fw, was = _software(row), num(row.get("v2_impact_ms"))
    if not fw or fw >= RIGHT_FROM:
        return row
    if was is None:
        return _from_nothing(d, row)
    p = path_of(d, row)
    if not p or not p["available"]:
        return row
    late = was - p["contact_ms"]
    if abs(late) <= MOVED:
        return row
    out = {**row, "reread_ms": f"{late:.1f}", **_numbers(p)}
    back, down = num(row.get("v2_backswing_1ms")), num(row.get("v2_downswing_1ms"))
    if back and down and down > late:
        out.update(v2_downswing_1ms=f"{down - late:.1f}", v2_ratio_1ms=f"{back / (down - late):.3f}")
    if p["hit"] and row.get("v2_ball") != "yes":             # the club took the shaking for the swing: its fastest turn and 5 ms tempo too
        out.update(v2_impact_shock_g="", v2_peak_dps=p["peak_dps"], peak_rate_dps=p["peak_dps"], v2_peak_ms="")
        t0, top, back = (num(row.get(k)) for k in ("v2_profile_t0_ms", "tempo_top_ms", "backswing_ms"))
        if None not in (t0, top, back) and p["contact_ms"] - t0 > top:
            down = p["contact_ms"] - t0 - top
            out.update(tempo_peak_ms=round(top + down), downswing_ms=round(down), tempo_ratio=round(back / down, 2))
    return {k: v if v is None else str(v) for k, v in out.items()}


def swing_rows(d):
    """The rows of a session's swings.csv, read again where that is needed."""
    return [reread(d, r) for r in read_csv(d / "swings.csv")]
