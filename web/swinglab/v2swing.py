"""A v2 swing's raw recording: in units, and at 1 ms."""
import math

from .common import num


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


def calibrated_mount(row):
    """(shaft, face) in the sensor's axes from the swing's alignment calibration, or None (none, or not unit vectors)."""
    if row.get("v2_aligned") != "cal":
        return None
    v = [tuple(num(row.get(f"v2_align_{k}_{a}")) for a in "xyz") for k in ("shaft", "face")]
    if any(x is None for d in v for x in d) or any(abs(sum(x * x for x in d) - 1) > 0.01 for d in v):
        return None
    return tuple(v)
