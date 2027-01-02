"""The phone app's test day (its Lab tab): which test each swing was made in and what the player read off the Rapsodo, the
angle gauge or the marker print, beside what the club said.

One sheet per test day in data/lab_tests/: <id>.json as the phone sent it, and <id>.csv for the notebook, one row per
swing. The app sends the whole sheet again after every change; the newest one is kept, and the one before it as .bak.
A sheet names each swing by its recording's SHA-256, so it finds the swing whichever session it was saved in."""
from datetime import datetime
from pathlib import Path
import csv
import json
import re
import threading

from .common import ROOT
from .recorder import RECORDER, phone_sync
from . import strike
import importer

KIND = "swing_lab_phone_tests"
DIR = ROOT / "data" / "lab_tests"
ID_RE = re.compile(r"\d{8}T\d{6}")
SHA_RE = re.compile(r"[0-9a-f]{64}")
WORD_RE = re.compile(r"[a-z0-9_]{1,20}")
MAX_SWINGS, MAX_FILE = 2000, 4 << 20
READ = {"mph": (0, 200), "loft": (-20, 90), "lie": (0, 100), "toe": (-90, 60), "high": (-60, 60)}
SETUP = {"tape_line_in": (6, 200), "mat_length_in": (6, 400), "mat_width_in": (6, 400), "club_length_in": (20, 60), "phone_ft": (3, 60), "lens_ft": (.5, 10), "net_in": (12, 600)}       # measured once for a test
CLUB = ("speed_mph", "loft", "lie", "tempo", "back_ms", "down_ms", "toe", "high")
COLS = ["test", "kind", "number", "counts", "time", "time_source", "session", "swing", "videos", "note", "no_reading",
        "rapsodo_mph", "club_mph", "gauge_loft_deg", "club_loft_deg", "gauge_lie_deg", "club_lie_deg",
        "print_toe_mm", "print_high_mm", "club_toe_mm", "club_high_mm", "club_tempo", "club_backswing_ms", "club_downswing_ms",
        "club_felt_hit", "club_felt_what", "sha256"]
_LOCK = threading.Lock()


class SheetError(ValueError):
    pass


def _line(v, most):
    """One plain line; a spreadsheet must not take it for a formula."""
    s = re.sub(r"[\x00-\x1f\x7f|]+", " ", str(v or "")).strip()[:most]
    return "'" + s if s[:1] in "=+-@" and s else s


def _n(v, lo=-1e15, hi=1e15):
    ok = isinstance(v, (int, float)) and not isinstance(v, bool) and lo <= v <= hi     # NaN fails both
    return v if ok else None


def checked(sheet):
    """The sheet with only what belongs in it. Raises SheetError."""
    if not isinstance(sheet, dict) or sheet.get("kind") != KIND:
        raise SheetError("not a test sheet from the phone app")
    if sheet.get("version") != 1:
        raise SheetError("this test sheet is from a newer app: update Swing Lab on the Mac")
    if not ID_RE.fullmatch(str(sheet.get("id") or "")):
        raise SheetError("the test sheet has no valid id")
    tests, swings, seen = [], [], set()
    if not isinstance(sheet.get("tests"), list) or not isinstance(sheet.get("swings"), list) or len(sheet["swings"]) > MAX_SWINGS:
        raise SheetError("the test sheet has no list of tests and swings")
    for t in sheet["tests"][:50]:
        if isinstance(t, dict) and WORD_RE.fullmatch(str(t.get("id") or "")):
            tests.append({"id": t["id"], "title": _line(t.get("title"), 60) or t["id"], "planned": int(_n(t.get("planned"), 0, 1000) or 0)})
    for s in sheet["swings"]:
        sha = str(s.get("sha256") or "").lower() if isinstance(s, dict) else ""
        if not SHA_RE.fullmatch(sha) or sha in seen or not WORD_RE.fullmatch(str(s.get("test") or "")):
            raise SheetError("a swing in the test sheet can't be read")
        seen.add(sha)
        read, club = (s.get(k) if isinstance(s.get(k), dict) else {} for k in ("read", "club"))
        swings.append({
            "sha256": sha, "test": s["test"], "kind": _line(s.get("kind"), 20), "n": int(_n(s.get("n"), 0, 1e6) or 0),
            "counts": s.get("counts") is not False, "no_reading": s.get("no_reading") is True, "note": _line(s.get("note"), 300),
            "made_ms": _n(s.get("made_ms")), "time_source": _line(s.get("time_source"), 20), "videos": int(_n(s.get("videos"), 0, 100) or 0),
            "board_swing_id": _n(s.get("board_swing_id"), 0),
            "read": {k: read[k] for k, (lo, hi) in READ.items() if _n(read.get(k), lo, hi) is not None},
            "club": {**{k: club[k] for k in CLUB if _n(club.get(k)) is not None},
                     "hit": club.get("hit") if isinstance(club.get("hit"), bool) else None, "what": _line(club.get("what"), 10)}})
    setup = {}
    for t, given in (sheet["setup"] if isinstance(sheet.get("setup"), dict) else {}).items():
        have = {k: given[k] for k, (lo, hi) in SETUP.items() if _n(given.get(k), lo, hi) is not None} if isinstance(given, dict) else {}
        if have and WORD_RE.fullmatch(t):
            setup[t] = have
    return {"kind": KIND, "version": 1, "id": sheet["id"], "started_ms": _n(sheet.get("started_ms")), "rev": int(_n(sheet.get("rev"), 0) or 0),
            "phone": _line(sheet.get("phone"), 40) or "Phone", "tests": tests, "setup": setup, "swings": swings}


def _iso(ms):
    try:
        return datetime.fromtimestamp(ms / 1000).isoformat(timespec="seconds") if ms else ""
    except (OverflowError, OSError, ValueError):
        return ""


def _write(path, text):
    """Whole or not at all; what was there stays as .bak."""
    tmp = path.with_name(path.name + ".part")
    tmp.write_text(text, encoding="utf-8")
    if path.exists():
        path.replace(path.with_name(path.name + ".bak"))
    tmp.replace(path)


def _csv(path, sheet, places):
    title = {t["id"]: t["title"] for t in sheet["tests"]}
    tmp = path.with_name(path.name + ".part")
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(COLS)
        for s in sheet["swings"]:
            at, r, c = places.get(s["sha256"]) or {}, s["read"], s["club"]
            yes = {True: "yes", False: "no"}
            w.writerow([title.get(s["test"], s["test"]), s["kind"], s["n"], yes[s["counts"]], _iso(s["made_ms"]), s["time_source"],
                        at.get("session", ""), at.get("swing", ""), s["videos"], s["note"], yes[s["no_reading"]],
                        *(("" if v is None else round(v, 3)) for v in (
                            r.get("mph"), c.get("speed_mph"), r.get("loft"), c.get("loft"), r.get("lie"), c.get("lie"),
                            r.get("toe"), r.get("high"), c.get("toe"), c.get("high"), c.get("tempo"), c.get("back_ms"), c.get("down_ms"))),
                        yes.get(c["hit"], ""), c["what"], s["sha256"]])
    tmp.replace(path)


def _known(sheet):
    known = phone_sync().known()
    return {s["sha256"]: known[s["sha256"]] for s in sheet["swings"] if s["sha256"] in known}


def receive(sheet):
    """Keeps a sheet. {"ok", "id", "placed", "missing", "marks"}: swings found in the sessions, swings that aren't here
    (yet), marker prints on the contact map, and the change kept (the phone sees when that is a later one). Raises SheetError."""
    sheet = checked(sheet)
    with _LOCK:
        DIR.mkdir(parents=True, exist_ok=True)
        path = DIR / f"{sheet['id']}.json"
        old = _load(path)
        # an AirDropped copy, or a send that was held up, can come in after a newer one
        if old and old["rev"] > sheet["rev"]:
            sheet = old
        elif old != sheet:
            _write(path, json.dumps(sheet, indent=1, allow_nan=False))
        places = _known(sheet)
        _csv(DIR / f"{sheet['id']}.csv", sheet, places)
        marks = _marks(sheet, places, old)
    return {"ok": True, "id": sheet["id"], "placed": len(places), "missing": len(sheet["swings"]) - len(places), "marks": marks, "rev": sheet["rev"], "setup": True}


def _prints(sheet):
    return {s["sha256"]: (round(float(s["read"]["toe"]), 1), round(float(s["read"]["high"]), 1))
            for s in (sheet or {}).get("swings", []) if s["counts"] and "toe" in s["read"] and "high" in s["read"]}


def _marks(sheet, places, old=None):
    """Marker prints go where a mark made on the swing's own page goes, so the contact map learns from them. Only what the
    phone changed since [old] is touched: a mark corrected here stays, and one the phone took back goes."""
    have = {(m.get("session"), str(m.get("swing"))): (float(m["toe_mm"]), float(m["high_mm"])) for m in strike.read_csv(strike.MARKS)}
    now, before, done = _prints(sheet), _prints(old), 0
    for sha in {**before, **now}:
        at = places.get(sha)
        if not at:
            continue
        key, new = (at["session"], str(at["swing"])), now.get(sha)
        body = {"session": at["session"], "swing": at["swing"]}
        try:
            if new is None:
                if have.get(key) == before[sha]:
                    strike.save_mark(dict(body, remove=True))
            elif have.get(key) == new or (key in have and before.get(sha) == new):
                done += 1
            elif strike.save_mark(dict(body, toe=new[0], high=new[1])).get("ok"):
                done += 1
        except Exception as e:                      # one odd swing must not keep the sheet from being saved
            RECORDER.emit("logger", f"Marker print of {at['session']} swing {at['swing']} not used: {e}")
    return done


def swings_arrived():
    """Swings came in from the inbox: the sheets that name them get their places (tables and marker prints) now."""
    with _LOCK:
        for path in DIR.glob("*.json") if DIR.is_dir() else []:
            sheet = _load(path) if ID_RE.fullmatch(path.stem) else None
            if sheet:
                places = _known(sheet)
                _csv(path.with_suffix(".csv"), sheet, places)
                _marks(sheet, places, sheet)


def _load(path):
    for p in (path, path.with_name(path.name + ".bak")):
        try:
            return checked(json.loads(p.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return None


def from_phone(sheet):
    """POST /api/phone/tests (the app's LabSync). (answer, http code)"""
    try:
        out = receive(sheet)
    except SheetError as e:
        return {"error": str(e)}, 400
    RECORDER.emit("phone_sync", f"Test sheet from the phone: {out['placed']} swing(s) placed, {out['missing']} not here yet")
    return out, 200


def api_lab_tests(q):
    """GET /api/lab_tests: every test day, newest first, each swing with its session; and sheets waiting in the inbox."""
    days = []
    for p in sorted(DIR.glob("*.json"), reverse=True) if DIR.is_dir() else []:
        sheet = _load(p) if ID_RE.fullmatch(p.stem) else None
        if sheet:
            places = _known(sheet)
            for s in sheet["swings"]:
                s["place"] = places.get(s["sha256"])
            days.append(dict(sheet, started=_iso(sheet["started_ms"]), csv=f"data/lab_tests/{sheet['id']}.csv"))
    have = {d["id"]: d["rev"] for d in days}
    return {"days": days, "inbox": [{"name": n, "id": s["id"], "swings": len(s["swings"]), "phone": s["phone"]}
                                    for n, s in _inbox() if have.get(s["id"], -1) < s["rev"]]}


def _inbox():
    try:
        files = sorted(Path(importer.inbox_path()).glob("swing_lab_tests_*.json"))
    except OSError:
        return []
    out = []
    for p in files:
        try:
            if p.stat().st_size <= MAX_FILE:
                out.append((p.name, checked(json.loads(p.read_text(encoding="utf-8")))))
        except (OSError, ValueError):
            pass
    return out


def import_sheet(body):
    """POST /api/lab_tests/import {name}: a sheet shared by AirDrop, from the inbox (the file stays there)."""
    sheet = dict(_inbox()).get(str(body.get("name") or ""))
    if not sheet:
        return {"ok": False, "error": "no such test sheet in the inbox"}
    return receive(sheet)
