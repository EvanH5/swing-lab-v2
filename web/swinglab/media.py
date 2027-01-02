"""Video files under data/video/: safe paths and frame times."""
from urllib.parse import unquote
import struct
import traceback

from .common import VIDEO
import mediatimes


# ---------------------------------------------------------------- mp4/mov frame times
def _boxes(buf, start, end):
    i = start
    while i + 8 <= end:
        size, typ = struct.unpack(">I4s", buf[i:i + 8])
        hdr = 8
        if size == 1:
            size = struct.unpack(">Q", buf[i + 8:i + 16])[0]
            hdr = 16
        elif size == 0:
            size = end - i
        if size < hdr:
            return
        yield typ.decode("latin-1"), i + hdr, i + size
        i += size


def _child(buf, s, e, typ):
    for t, a, b in _boxes(buf, s, e):
        if t == typ:
            return a, b
    return None


def _read_moov(path):
    """Returns the bytes of the moov box (without reading the whole file)."""
    with open(path, "rb") as f:
        pos = 0
        size_total = path.stat().st_size
        while pos + 8 <= size_total:
            f.seek(pos)
            hdr = f.read(16)
            size, typ = struct.unpack(">I4s", hdr[:8])
            h = 8
            if size == 1:
                size, h = struct.unpack(">Q", hdr[8:16])[0], 16
            elif size == 0:
                size = size_total - pos
            if typ == b"moov":
                f.seek(pos)
                return f.read(size)
            if size < h:
                return None
            pos += size
    return None


def frame_times(path):
    """Presentation time (s) of every displayed video frame, in display order.

    Mirrors analysis/video_tempo_compare.py: pts = dts + ctts - edit-list start,
    frames with negative pts are hidden by the edit list and are not counted.
    """
    moov = _read_moov(path)
    if not moov:
        return None
    for t, a, b in _boxes(moov, 8, len(moov)):
        if t != "trak":
            continue
        mdia = _child(moov, a, b, "mdia")
        if not mdia:
            continue
        hdlr = _child(moov, *mdia, "hdlr")
        if not hdlr or moov[hdlr[0] + 8:hdlr[0] + 12] != b"vide":
            continue
        mdhd = _child(moov, *mdia, "mdhd")
        ver = moov[mdhd[0]]
        timescale = struct.unpack(">I", moov[mdhd[0] + (20 if ver == 1 else 12):][:4])[0]
        media_time = 0
        edts = _child(moov, a, b, "edts")
        if edts:
            elst = _child(moov, *edts, "elst")
            if elst:
                ev = moov[elst[0]]
                n = struct.unpack(">I", moov[elst[0] + 4:elst[0] + 8])[0]
                p = elst[0] + 8
                for _ in range(n):  # first non-empty edit
                    if ev == 1:
                        _, mt = struct.unpack(">Qq", moov[p:p + 16])
                        p += 20
                    else:
                        _, mt = struct.unpack(">Ii", moov[p:p + 8])
                        p += 12
                    if mt != -1:
                        media_time = mt
                        break
        minf = _child(moov, *mdia, "minf")
        stbl = _child(moov, *minf, "stbl")
        stts = _child(moov, *stbl, "stts")
        n = struct.unpack(">I", moov[stts[0] + 4:stts[0] + 8])[0]
        dts, t0, p = [], 0, stts[0] + 8
        for _ in range(n):
            cnt, delta = struct.unpack(">II", moov[p:p + 8])
            p += 8
            for _ in range(cnt):
                dts.append(t0)
                t0 += delta
        offs = [0] * len(dts)
        ctts = _child(moov, *stbl, "ctts")
        if ctts:
            n = struct.unpack(">I", moov[ctts[0] + 4:ctts[0] + 8])[0]
            p, k = ctts[0] + 8, 0
            for _ in range(n):
                cnt, off = struct.unpack(">Ii", moov[p:p + 8])   # signed in practice, even in v0
                p += 8
                for _ in range(cnt):
                    if k < len(offs):
                        offs[k] = off
                    k += 1
        pts = sorted(d + o - media_time for d, o in zip(dts, offs))
        pts = [x for x in pts if x >= 0]
        return [round(x / timescale, 6) for x in pts]
    return None


def rotation(path):
    """How far a .mov/.mp4 is turned to be shown upright: 0, 90, 180 or 270 degrees clockwise (its track header's matrix)."""
    moov = _read_moov(path)
    for t, a, b in _boxes(moov, 8, len(moov)) if moov else ():
        if t != "trak":
            continue
        mdia, tkhd = _child(moov, a, b, "mdia"), _child(moov, a, b, "tkhd")
        hdlr = mdia and _child(moov, *mdia, "hdlr")
        if not tkhd or not hdlr or moov[hdlr[0] + 8:hdlr[0] + 12] != b"vide":
            continue
        at = tkhd[0] + (52 if moov[tkhd[0]] == 1 else 40)
        m = struct.unpack(">4i", moov[at:at + 8] + moov[at + 12:at + 20])           # a b (u) c d
        return {(1, 0): 0, (0, 1): 90, (-1, 0): 180, (0, -1): 270}.get(tuple((v > 0) - (v < 0) for v in m[:2]), 0)
    return 0


_FT_CACHE = {}


def frame_times_cached(path):
    key = (str(path), path.stat().st_mtime)
    if key not in _FT_CACHE:
        try:
            _FT_CACHE[key] = mediatimes.frame_times(path, fallback=frame_times)   # fMP4/WebM, else mov/mp4 tables
        except Exception:
            traceback.print_exc()
            _FT_CACHE[key] = None
    return _FT_CACHE[key]


def media_path(rel):
    rel = unquote(rel)
    if rel.startswith("data/video/"):
        rel = rel[len("data/video/"):]
    p = (VIDEO / rel).resolve()
    try:
        p.relative_to(VIDEO.resolve())
    except ValueError:
        return None
    return p if p.is_file() else None
