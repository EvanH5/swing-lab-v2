"""
Swing Lab: swings the phone app fetched from the club, taken into data/raw/ exactly like swings the Mac
fetched itself over Bluetooth (web/blerec.py): the same session_logger.Session and ble_logger.save_swing,
so the files, the vault Session log section, the Swing tests rebuild and the test-log row are the same.

Two steps, both safe to repeat (a record is known by its SHA-256):
  stage(sha256, bytes)   one record as the club sent it: the length, the hash and the record's own CRC are
                         checked before it is kept (phone_inbox/<sha>.rec, temp file + rename), so a cut-off
                         upload is never kept. The same record again changes nothing.
  commit(swings, ...)    the staged records become NEW sessions: one per practice day (the Mac's local date
                         of each swing), club changes inside it as ':club' (user, 2026-11-30). Each session is
                         built in data/.phone_staging/ and moved into data/raw/<name>/ by one rename, onto an
                         empty folder made just before (so an existing name is never written over); only then
                         the vault, Swing Tests and test-log. Records already in Swing Lab are answered with
                         where they are and skipped.

"Already in Swing Lab" = a '# record board_swing_id=<id> swing=<n> sha256=<hex>' line in a session's
serial.log, which ble_logger.save_swing writes after each swing's files (Mac Bluetooth and phone alike).

Times: the Mac works each swing's time out from the board's own clock or uptime, as ble_logger.swing_time
does. The board's clock was set by the phone, and the Status read pairing uptime with a clock was made on
the phone, so those are shifted by the phone's offset to this Mac (offset_ms = Mac clock - phone clock,
measured by the app with /api/phone/ping; whole seconds for the board clock, which counts seconds).
"""
import datetime as dt
import json
import math
import os
import re
import secrets
import shutil
import struct
import threading
import time
from pathlib import Path

import ble_logger as bl
import session_logger as sl
import swing_record as sr

MAX_RECORD = 512 * 1024             # a 3.5 s capture is ~130 KB
MAX_BATCH = 2000
SHA_RE = re.compile(r"^[0-9a-f]{64}$")
# exactly the line save_swing writes through Session.log_line ("<time> <text>")
KNOWN_RE = re.compile(r"^\S+ # record board_swing_id=(\d+) swing=(\d+) sha256=([0-9a-f]{64})\s*$")
STAGING_RE = re.compile(r"^[0-9a-f]{12}$")
UNIX_MIN, UNIX_MAX = 946684800, 4102444800      # 2000-01-01 .. 2100-01-01: anything else isn't a swing's time


class SyncError(ValueError):
    def __init__(self, msg, code=400, **extra):
        super().__init__(msg)
        self.code = code
        self.extra = extra


def _naive_iso(unix):
    """Local time like session_logger.now_iso (a session's start / end)."""
    return dt.datetime.fromtimestamp(unix).isoformat(timespec="milliseconds")


def _num(v):
    """A finite number, else None (JSON from the phone: no NaN / Infinity / strings)."""
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


def _plausible(unix):
    return unix is not None and UNIX_MIN <= unix <= UNIX_MAX


def check_record(data):
    """The record, if it is one Swing Lab can save (CRC, header, a whole SWING report); else SyncError."""
    try:
        rec = sr.parse_record(data)
    except (ValueError, struct.error) as e:          # RecordError, a summary that isn't UTF-8, a short header
        raise SyncError(f"not a sound swing record: {e}")
    lines = rec["summary"].splitlines()
    if "SWING_BEGIN" not in lines or "SWING_END" not in lines or lines.index("SWING_BEGIN") > lines.index("SWING_END"):
        raise SyncError("the record's report isn't a whole swing report")
    if any(bl.RECORD_TAG in l for l in lines):
        raise SyncError("the record's report contains a Swing Lab bookkeeping line")
    return rec


class PhoneSync:
    def __init__(self, inbox_dir, vault=None, test_log=True, log=None):
        self.inbox = Path(inbox_dir)
        self.vault = vault
        self.test_log = test_log
        self.log = log or (lambda m: None)
        self.lock = threading.Lock()
        self._scan = {}               # session folder -> (mtime_ns, size, {sha: (session, swing)})
        self._scan_lock = threading.Lock()
        self._sweep()

    def _sweep(self):
        """Leftovers of a crash: half-written uploads, and sessions half-built in the staging folder (an hour old)."""
        try:
            for f in self.inbox.glob(".*.part"):
                f.unlink(missing_ok=True)
        except OSError:
            pass
        root = sl.RAW_DIR.parent / ".phone_staging"
        try:
            for d in root.iterdir():
                if d.is_dir() and STAGING_RE.match(d.name) and time.time() - d.stat().st_mtime > 3600:
                    shutil.rmtree(d, ignore_errors=True)
        except OSError:
            pass

    # ------------------------------------------------------------ what Swing Lab has
    def known(self):
        """{sha256: {"session", "swing"}} for every record in data/raw/ (re-reads only changed serial.logs)."""
        with self._scan_lock:
            return self._known()

    def _known(self):
        out, seen = {}, set()
        try:
            dirs = [e for e in os.scandir(sl.RAW_DIR) if e.is_dir()]
        except OSError:
            dirs = []
        for d in dirs:
            seen.add(d.name)
            log = Path(d.path) / "serial.log"
            try:
                st = log.stat()
            except OSError:
                continue
            c = self._scan.get(d.name)
            if not c or c[0] != st.st_mtime_ns or c[1] != st.st_size:
                found = {}
                try:
                    with open(log, encoding="utf-8", errors="replace") as f:
                        for line in f:
                            if " # record " in line:
                                m = KNOWN_RE.match(line)
                                if m:
                                    found[m.group(3)] = {"session": d.name, "swing": int(m.group(2))}
                except OSError:
                    continue
                c = self._scan[d.name] = (st.st_mtime_ns, st.st_size, found)
            out.update(c[2])
        for k in set(self._scan) - seen:
            del self._scan[k]
        return out

    def lookup(self, hashes):
        k = self.known()
        return {h: k.get(h) for h in hashes}

    # ------------------------------------------------------------ step 1: one record
    def staged(self, sha):
        return (self.inbox / f"{sha}.rec").is_file()

    def stage(self, sha, data):
        """Keeps one record if it is whole and sound. Returns {"have": bool} (True: it was there already)."""
        sha = str(sha or "").lower()
        if not SHA_RE.match(sha):
            raise SyncError("sha256 must be 64 hex digits")
        if not data or len(data) > MAX_RECORD:
            raise SyncError("empty or too large for a swing record")
        if bl.record_hash(data) != sha:
            raise SyncError("the record doesn't match its sha256 (cut off or changed on the way)")
        try:
            check_record(data)
        except SyncError as e:           # its bytes arrived as sent (hash) but can't be saved: 422, don't send again
            raise SyncError(str(e), 422)
        if self.staged(sha) or sha in self.known():
            return {"have": True}
        self.inbox.mkdir(parents=True, exist_ok=True)
        tmp = self.inbox / f".{sha}.{secrets.token_hex(4)}.part"
        tmp.write_bytes(data)
        os.replace(tmp, self.inbox / f"{sha}.rec")
        return {"have": False}

    # ------------------------------------------------------------ step 2: sessions
    def commit(self, swings, phone="Phone", offset_ms=0, rtt_ms=None, notes=None, test=None):
        """swings: [{sha256, club, time_ms, time_source, status: {boot_id, uptime_ms, read_at_ms}}] (phone clock).
        Returns {sha256: {"session", "swing", "new"}, or {"error": why} for a record Swing Lab can't save (it is
        dropped, the others go on)}. Raises SyncError (code 409 + missing=[...] when a record hasn't been staged)."""
        if not isinstance(swings, list) or len(swings) > MAX_BATCH:
            raise SyncError("swings must be a list")
        offset_ms = _num(offset_ms) or 0.0
        if abs(offset_ms) > 366 * 86400e3:
            raise SyncError("clock offset out of range")
        # the phone's name goes into serial.log and the vault's tables: one plain line, no table bars
        phone = re.sub(r"[\x00-\x1f|]+", " ", str(phone or "")).strip()[:40] or "Phone"
        if test:                                           # a batch from one of the app's Lab tests
            test = re.sub(r"[\x00-\x1f|]+", " ", str(test)).strip()[:60]
            notes = f"{test}, from the phone app ({phone})"
        items, order = {}, []
        for s in swings:
            if not isinstance(s, dict):
                raise SyncError("each swing must be an object")
            sha = str(s.get("sha256") or "").lower()
            if not SHA_RE.match(sha):
                raise SyncError("sha256 must be 64 hex digits")
            if sha not in items:
                order.append(sha)
            items[sha] = s
        with self.lock:
            known = self.known()
            out = {h: dict(known[h], new=False) for h in order if h in known}
            for h in out:
                (self.inbox / f"{h}.rec").unlink(missing_ok=True)   # saved before, its answer lost
            todo = [h for h in order if h not in known]
            missing = [h for h in todo if not self.staged(h)]
            if missing:
                raise SyncError(f"{len(missing)} swing record(s) not uploaded yet", 409, missing=missing)
            prepared = []
            for h in todo:
                data = (self.inbox / f"{h}.rec").read_bytes()
                if bl.record_hash(data) != h:            # the staged file was damaged on disk
                    (self.inbox / f"{h}.rec").unlink(missing_ok=True)
                    raise SyncError("a staged record was damaged: send it again", 409, missing=[h])
                try:
                    rec = check_record(data)
                except SyncError as e:                     # can't be saved: drop it, say why, keep going
                    (self.inbox / f"{h}.rec").unlink(missing_ok=True)
                    out[h] = {"error": str(e)}
                    continue
                unix, src, status = self._time(rec, items[h], offset_ms)
                club = re.sub(r"[\x00-\x1f|]+", " ", str(items[h].get("club") or "")).strip()[:40] or "club"
                prepared.append({"sha": h, "data": data, "rec": rec, "unix": unix, "src": src, "status": status, "club": club})
            prepared.sort(key=lambda p: (p["unix"], p["rec"]["swing_id"]))
            days = {}
            for p in prepared:
                days.setdefault(dt.datetime.fromtimestamp(p["unix"]).date(), []).append(p)
            for day in sorted(days):
                group = days[day]
                while group:
                    try:
                        name, numbers = self._build(group, phone, offset_ms, rtt_ms, notes)
                    except SyncError as e:
                        if e.code != 422:
                            raise
                        bad = set(e.extra.get("bad") or [])   # a swing whose report can't be saved: the day without it
                        for h in bad:
                            (self.inbox / f"{h}.rec").unlink(missing_ok=True)
                            out[h] = {"error": str(e)}
                        group = [p for p in group if p["sha"] not in bad]
                        continue
                    for p, n in zip(group, numbers):
                        out[p["sha"]] = {"session": name, "swing": n, "new": True}
                        (self.inbox / f"{p['sha']}.rec").unlink(missing_ok=True)
                    break
            return out

    def _time(self, rec, item, offset_ms):
        """(unix time on this Mac's clock, time_source, status for save_swing)."""
        st = item.get("status") if isinstance(item.get("status"), dict) else {}
        status = None
        b, u, r = (_num(st.get(k)) for k in ("boot_id", "uptime_ms", "read_at_ms"))
        if b is not None and u is not None and r is not None and 0 <= b < 2 ** 32 and 0 <= u < 2 ** 32 \
                and _plausible((r + offset_ms) / 1000):
            status = {"boot_id": int(b), "uptime_ms": int(u), "read_at": (r + offset_ms) / 1000}
        if rec["unix_time"]:
            # the board's clock counts seconds and was set by the phone: shift by the offset in whole seconds
            unix = rec["unix_time"] + round(offset_ms / 1000)
            if _plausible(unix):
                return unix, "board clock", status
        unix, src = bl.swing_time(rec, status)
        if _plausible(unix):
            return unix, src, status
        t = _num(item.get("time_ms"))
        t = (t + offset_ms) / 1000 if t is not None else None
        return (t if _plausible(t) else time.time()), "received", status

    def _build(self, day, phone, offset_ms, rtt_ms, notes):
        """One new session in data/raw/ from a day's swings (in time order). Returns (name, swing numbers)."""
        root = sl.RAW_DIR.parent / ".phone_staging"
        for _attempt in range(50):
            tmp = root / secrets.token_hex(6)
            tmp.mkdir(parents=True)
            target = None
            try:
                sess = sl.Session(day[0]["club"], notes or f"from the phone app ({phone})", "phone", phone,
                                  self.vault, self.test_log, start=_naive_iso(day[0]["unix"]), raw_dir=tmp)
                try:
                    rtt = f" (rtt {rtt_ms:.0f} ms)" if _num(rtt_ms) is not None else ""
                    sess.log_line(f"# phone sync: {phone}, clock offset {offset_ms:.0f} ms{rtt}, {len(day)} swing(s)")
                    numbers = []
                    for p in day:
                        if p["club"] != sess.club:
                            sess.command(":club " + p["club"])
                        try:
                            n = bl.save_swing(sess, p["data"], p["status"])
                        except (sr.RecordError, ValueError, KeyError) as e:
                            raise SyncError(f"board swing {p['rec']['swing_id']}: its report can't be read ({e})",
                                            422, bad=[p["sha"]])
                        s = sess.swings[n - 1]
                        s["time"], s["time_source"] = bl.iso_local(p["unix"]), p["src"]
                        numbers.append(n)
                    sess.write_swings()
                finally:
                    sess.close_files(end=_naive_iso(day[-1]["unix"]))
                target = sl.RAW_DIR / sess.name
                try:
                    os.mkdir(target)              # claims the name; fails if it exists (never written over)
                except FileExistsError:
                    target = None
                    continue                      # someone took the name meanwhile: build again under the next one
                os.rename(tmp / sess.name, target)  # replaces only the empty folder just made
                target = None                     # from here on it's a real session: never removed
                sess.dir = sl.RAW_DIR / sess.name
                self.log(f"Phone sync: {len(day)} swing(s) from {phone} saved as {sess.name}")
                sess.publish()                    # vault Session log, Swing tests, test-log row
                return sess.name, numbers
            except Exception:
                if target is not None:
                    try:
                        target.rmdir()            # only ever the empty claim
                    except OSError:
                        pass
                raise
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
        raise SyncError("could not find a free session name", 500)


# ---------------------------------------------------------------- fallback: AirDrop / Files
# The app's "Share swings…" sends the unsent swing_<id>.rec files plus a manifest
# (swing_lab_swings_<time>.json: {"kind": MANIFEST_KIND, "phone", "swings": [commit items + "file"]}).
# AirDrop puts them in ~/Downloads, Swing Lab's inbox (the video inbox). Lab > Import lists the records
# Swing Lab doesn't have yet; importing goes through stage() + commit() like the phone link (clock offset 0:
# both clocks keep network time). The files in the inbox are left as they are.
MANIFEST_KIND = "swing_lab_phone_swings"
MAX_MANIFEST = 4 << 20


def _manifests(folder):
    """{sha256: (commit item, phone)} from the app's manifests in the folder."""
    out = {}
    for p in sorted(Path(folder).glob("*.json")):
        try:
            if p.stat().st_size > MAX_MANIFEST:
                continue
            j = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(j, dict) or j.get("kind") != MANIFEST_KIND or not isinstance(j.get("swings"), list):
            continue
        for s in j["swings"]:
            if isinstance(s, dict) and SHA_RE.match(str(s.get("sha256") or "")):
                out[s["sha256"]] = (s, str(j.get("phone") or "Phone")[:40])
    return out


def scan_inbox(sync, folder):
    """The swing records in the inbox: [{name, sha256, board_swing_id, time, club, phone, known, error}]."""
    folder = Path(folder)
    res = {"inbox": str(folder), "swings": [], "error": None}
    try:
        files = sorted((p for p in folder.iterdir() if p.is_file() and p.suffix.lower() == ".rec"), key=lambda p: p.name)
    except PermissionError:
        res["error"] = (f"macOS didn't let Swing Lab read {folder}. Allow it: System Settings > Privacy & Security > "
                        "Files and Folders.")
        return res
    except OSError:
        res["error"] = f"The inbox {folder} doesn't exist. Pick another folder."
        return res
    man, known = _manifests(folder), sync.known()
    for p in files:
        row = {"name": p.name}
        try:
            data = p.read_bytes() if p.stat().st_size <= MAX_RECORD else b""
            sha = bl.record_hash(data)
            rec = check_record(data)
        except (OSError, SyncError) as e:
            row["error"] = str(e) or "not a swing record"
            res["swings"].append(row)
            continue
        item, phone = man.get(sha, ({}, None))
        unix = rec["unix_time"] or (_num(item.get("time_ms")) or 0) / 1000 or None
        row.update(sha256=sha, board_swing_id=rec["swing_id"], club=item.get("club") or None, phone=phone,
                   time=bl.iso_local(unix) if _plausible(unix) else None, known=known.get(sha))
        res["swings"].append(row)
    return res


def import_inbox(sync, folder, names, club=None):
    """Imports the named records from the inbox as new sessions. Returns {name: {session, swing, new} | {error}}."""
    folder = Path(folder)
    man, out, items, by_sha, phones = _manifests(folder), {}, [], {}, set()
    for n in names:
        n = str(n)
        p = folder / n
        if "\x00" in n or p.parent != folder or p.suffix.lower() != ".rec":   # only files directly in the inbox
            out[n] = {"error": "not a swing record in the inbox"}
            continue
        try:
            if p.stat().st_size > MAX_RECORD:
                raise SyncError("too large for a swing record")
            data = p.read_bytes()
            sha = bl.record_hash(data)
            sync.stage(sha, data)
        except (OSError, SyncError) as e:
            out[n] = {"error": str(e)}
            continue
        item, phone = man.get(sha, ({}, None))
        item = dict(item, sha256=sha)
        if not item.get("club"):
            item["club"] = club or "club"
        phones.add(phone or "AirDrop")
        items.append(item)
        by_sha.setdefault(sha, []).append(n)
    if items:
        phone = phones.pop() if len(phones) == 1 else "Phone (AirDrop)"
        res = sync.commit(items, phone=phone, offset_ms=0, notes=f"from the phone app via AirDrop ({phone})")
        for sha, names_ in by_sha.items():
            for n in names_:
                out[n] = res.get(sha, {"error": "not saved"})
    return out
