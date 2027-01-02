"""Whether the ball was teed up, and how high: what the player says, kept in data/tee_heights.csv (never in data/raw/).

tee_in is inches from the mat to the bottom of the ball: 0 = on the mat, no row = not known. The height set for the next balls
(settings.json ui.tee_in) is put on each swing made from then on that the Mac records; the phone app sends its own along with its swings. Whether a swing
hit anything doesn't matter here: a height on one that didn't is simply not used.
"""
import csv
import threading
import time
from datetime import datetime

from .common import ROOT, num, read_csv
import importer

TEES = ROOT / "data" / "tee_heights.csv"
COLS = ["session", "swing", "tee_in", "set"]
MOST = 4.0                                              # in
_LOCK = threading.Lock()
_kept = (None, {})


def _good(v):
    """A height as it is kept, or None: not a height."""
    v = None if isinstance(v, bool) else num(v)
    return None if v is None or not 0 <= v <= MOST else round(v, 2)


def _rows():
    """The file as it is. A spreadsheet program puts a byte order mark before the first column's name."""
    return [{k.lstrip("\ufeff").strip('"') if k else k: v for k, v in r.items()} for r in read_csv(TEES)]


def _all():
    global _kept
    try:
        st = TEES.stat()
        key = (st.st_mtime_ns, st.st_size)
    except OSError:
        return {}
    was = _kept
    if was[0] != key:
        rows = {(r["session"], str(r["swing"])): _good(r.get("tee_in")) for r in _rows() if r.get("session") and r.get("swing")}
        was = _kept = (key, {k: v for k, v in rows.items() if v is not None})
    return was[1]


def tee_of(session, swing):
    """Inches from the mat to the bottom of the ball (0: on the mat), or None: not known."""
    return _all().get((str(session), str(swing)))


def set_tees(new):
    """new: {(session, swing): inches, or None to forget it}."""
    global _kept
    new = {(str(s), str(n)): v for (s, n), v in new.items()}
    if not new:
        return
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    with _LOCK:
        rows = _rows()
        if rows and "session" not in rows[0]:
            raise ValueError(f"{TEES.name} has no session column any more")      # not written over
        keep = [r for r in rows if (r.get("session"), str(r.get("swing"))) not in new]
        TEES.parent.mkdir(parents=True, exist_ok=True)
        tmp = TEES.with_suffix(".tmp")
        with open(tmp, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=COLS, extrasaction="ignore")
            w.writeheader()
            w.writerows(keep + [dict(session=s, swing=n, tee_in=f"{v:g}", set=now) for (s, n), v in new.items() if v is not None])
        tmp.replace(TEES)
        _kept = (None, {})


def noted(log, inches):
    """The heights set for the next balls, each with when (settings.json tee_log: [[ms, inches], ...], the last 20), with this one added."""
    return [*(log or []), [round(time.time() * 1000), _good(inches)]][-20:]


def recorded(session, swing, hit_ms):
    """A swing the Mac has just recorded: it gets the height that was set for the next balls when it was made (hit_ms, on the Mac's clock).
    None for one made before any was set, or at a time nobody knows (it waited on the club)."""
    was = [v for since, v in importer.load_settings().get("tee_log") or [] if hit_ms is not None and since <= hit_ms]
    if was and _good(was[-1]) is not None:
        set_tees({(session, swing): _good(was[-1])})


def api_tee(body):
    """POST /api/tee {tee_in: inches | null, swings: [{session, swing}, ...]}."""
    from .strike import _row
    v, swings = body.get("tee_in"), body.get("swings")
    if v is not None and _good(v) is None:
        return {"ok": False, "error": f"the height must be between 0 and {MOST:g} in"}
    if not isinstance(swings, list) or not 0 < len(swings) <= 1000:
        return {"ok": False, "error": "swings must be a list"}
    keys = [(str(s.get("session") or ""), str(s.get("swing") or "")) for s in swings if isinstance(s, dict)]
    if len(keys) != len(swings) or not all(_row(*k)[1] for k in keys):
        return {"ok": False, "error": "no such swing"}
    try:
        set_tees({k: _good(v) for k in keys})
    except (OSError, ValueError) as e:
        return {"ok": False, "error": str(e)}
    return {"ok": True, "tee_in": _good(v), "swings": len(keys)}


def from_phone(body, known):
    """POST /api/phone/tees {tees: {sha256: inches | null}}: the phone's heights, by each swing's recording. known: {sha256: {session, swing}}.
    -> (answer, http code); the answer's saved lists the recordings the Mac has."""
    tees = body.get("tees")
    if not isinstance(tees, dict) or len(tees) > 5000 or any(v is not None and _good(v) is None for v in tees.values()):
        return {"error": f"tees must be heights between 0 and {MOST:g} in"}, 400
    have = {h: known[h] for h in tees if h in known}
    try:
        set_tees({(p["session"], p["swing"]): _good(tees[h]) for h, p in have.items()})
    except (OSError, ValueError) as e:
        return {"error": str(e)}, 500                   # the phone keeps them due
    return {"ok": True, "saved": sorted(have)}, 200
