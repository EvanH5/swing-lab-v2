"""Reading raw 1 kHz captures: the sketch's swing pipeline replayed on them, and their video picks."""
from urllib.parse import unquote
import csv
import math
import re

from .common import RAW, VIDEO, read_csv


# ---------------------------------------------------------------- raw 1 kHz captures (step 8)
# The sketch's swing-mode pipeline replayed on a raw capture (same as analysis/raw_tempo.py, kept
# here so the site needs nothing outside web/ and logger/): gyro bias from the stillest 500 ms,
# bias removal -> 3-point median per axis -> magnitude -> EMA 0.5 -> max per 5 ms bin, trigger at
# 600 dps, stop 250 ms after the peak, then analyzeTempo() (new valley rule) on the last 2.5 s.
RAW_FILE = re.compile(r"[A-Za-z0-9][A-Za-z0-9 _.-]{0,80}\.csv", re.I)
RAW_LSB_G, RAW_LSB_A, RAW_CLIP = 16.4, 2048.0, 32700
_RAWC = {}


def raw_file(name):
    name = unquote(name or "")
    if not name.lower().endswith(".csv"):
        name += ".csv"
    if not RAW_FILE.fullmatch(name):
        return None
    p = RAW / name
    return p if p.is_file() else None


def _tempo_bins(prof, start_dps=20):
    """analyzeTempo() of the sketch (new valley rule). Returns (start, top, peak) bin indices or a reason."""
    n = len(prof)
    if n < 40:
        return "buffer too short"

    def sm(i):
        vals = [prof[j] for j in (i - 1, i, i + 1) if 0 <= j < n]
        return sum(vals) // len(vals)
    pv, pk = -1, 0
    for i in range(n):
        v = sm(i)
        if v > pv:
            pv, pk = v, i
    hyst = max(pv // 20, 30)
    mn, mi = pv, pk
    for i in range(pk - 1, -1, -1):
        v = sm(i)
        if v < mn:
            mn, mi = v, i
        elif v > mn + hyst and mn < pv // 4:
            break
    top = mi
    if pk - top < 20 or pk - top > 160:
        return "top of swing not found"
    mx, mxi = sm(top), top
    for i in range(top - 1, -1, -1):
        v = sm(i)
        if v > mx:
            mx, mxi = v, i
        elif v < mx - hyst:
            break
    if mx < 2 * start_dps:
        return "no backswing found"
    i = mxi
    while i > 0 and sm(i) > start_dps:
        i -= 1
    if i == 0 and sm(0) > start_dps:
        return "takeaway start is before the buffer"
    return i, top, pk


def raw_video_picks():
    out = {}
    for r in read_csv(VIDEO / "raw_video.csv"):
        name = (r.get("raw") or "").strip()
        if name:
            out.setdefault(name.lower(), []).append(r)
    return out


def analyse_raw(p):
    key = (str(p), p.stat().st_mtime)
    if key in _RAWC:
        return _RAWC[key]
    rows = []
    with open(p, newline="") as f:
        for r in csv.reader(f):
            if len(r) != 9 or r[0] == "n":
                continue
            try:
                rows.append([int(x) for x in r])
            except ValueError:
                pass
    if not rows:
        return None
    n0 = rows[0][0]
    t = [r[0] - n0 for r in rows]
    lost = sum(max(0, b - a - 1) for a, b in zip(t, t[1:]))
    gaps = sum(1 for a, b in zip(t, t[1:]) if b - a != 1)
    # gyro bias: stillest 500 samples (the sketch calibrates on 500 still samples at arming)
    best = None
    for s0 in range(0, max(1, len(rows) - 500), 50):
        seg = rows[s0:s0 + 500]
        spread = max(max(r[k] for r in seg) - min(r[k] for r in seg) for k in (6, 7, 8)) / RAW_LSB_G
        if best is None or spread < best[0]:
            best = (spread, [sum(r[k] for r in seg) / len(seg) for k in (6, 7, 8)], t[s0])
    wobble, bias, bias_at = best
    g = [[(r[6 + k] - bias[k]) / RAW_LSB_G for k in range(3)] for r in rows]
    gm = [math.sqrt(a * a + b * b + c * c) for a, b, c in g]
    am = [math.sqrt(r[2] ** 2 + r[3] ** 2 + r[4] ** 2) / RAW_LSB_A for r in rows]
    # sketch pipeline, swing by swing (after a swing it waits for 0.5 s below 100 dps, like re-arming)
    hist = [[0.0, 0.0, 0.0] for _ in range(3)]
    ema, bins, bmax, cnt = 0.0, [], 0.0, 0
    swings, armed, quiet = [], True, 0
    swinging, pk_v, pk_t = False, 0.0, 0
    emas = []
    for i, r in enumerate(rows):
        ss = 0.0
        for k in range(3):
            hh = hist[k]
            hh[2], hh[1] = hh[1], hh[0]
            hh[0] = r[6 + k] - bias[k]
            ss += sorted(hh)[1] ** 2
        ema += 0.5 * (math.sqrt(ss) / RAW_LSB_G - ema)
        emas.append(ema)
        bmax, cnt = max(bmax, ema), cnt + 1
        if cnt == 5:
            bins.append((t[i] - 4, int(bmax + 0.5)))
            bmax, cnt = 0.0, 0
        if not armed:
            quiet = quiet + 1 if ema < 100 else 0
            if quiet >= 500:
                armed, bins = True, bins[-500:]
            continue
        if not swinging:
            if ema > 600:
                swinging, pk_v, pk_t = True, ema, t[i]
        else:
            if ema > pk_v:
                pk_v, pk_t = ema, t[i]
            if t[i] - pk_t >= 250:
                prof = bins[-500:]
                res = _tempo_bins([v for _, v in prof])
                sw = {"n": len(swings) + 1, "peak_dps": round(pk_v), "peak_ms": pk_t}
                if isinstance(res, str):
                    sw["error"] = res
                else:
                    st_, tp, pk = (prof[j][0] for j in res)
                    sw.update(takeaway_ms=st_, top_ms=tp, impact_ms=pk, back=tp - st_, down=pk - tp,
                              ratio=(tp - st_) / (pk - tp) if pk > tp else None)
                lo = sw.get("takeaway_ms", pk_t - 2000) - 300
                hi = pk_t + 300
                idx = [j for j in range(len(t)) if lo <= t[j] <= hi]
                sw["max_axis_dps"] = round(max(max(abs(x) for x in g[j]) for j in idx)) if idx else None
                sw["accel_clip_samples"] = sum(1 for j in idx if any(abs(rows[j][k]) >= RAW_CLIP for k in (2, 3, 4)))
                sw["lost_samples"] = sum(max(0, t[j + 1] - t[j] - 1) for j in idx[:-1])
                swings.append(sw)
                swinging, armed, quiet = False, False, 0
    if swinging:   # file ended during a swing (USB drop at impact)
        swings.append({"n": len(swings) + 1, "peak_dps": round(pk_v), "peak_ms": pk_t,
                       "error": f"capture ends {t[-1] - pk_t} ms after the peak (cut off)"})
    btn = [t[i] for i in range(1, len(rows)) if rows[i][1] and not rows[i - 1][1]]
    res = dict(rows=len(rows), duration_ms=t[-1], lost=lost, gaps=gaps, bias_dps=[round(b / RAW_LSB_G, 2) for b in bias],
               bias_wobble_dps=round(wobble, 1), bias_at_ms=bias_at, btn_presses=btn, swings=swings,
               peak_dps=round(max(gm)), max_axis_dps=round(max(max(abs(x) for x in v) for v in g)),
               accel_clip_samples=sum(1 for r in rows if any(abs(r[k]) >= RAW_CLIP for k in (2, 3, 4))),
               _t=t, _g=g, _gm=gm, _am=am, _ema=emas, _btn=[r[1] for r in rows])
    if len(_RAWC) > 6:
        _RAWC.clear()
    _RAWC[key] = res
    return res


def _raw_public(a):
    return {k: v for k, v in a.items() if not k.startswith("_")}
