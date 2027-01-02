"""The recorder: a session over USB or Bluetooth, raw capture, and the phone app's sync store."""
from collections import deque
import math
import re
import sys
import threading
import time

from .common import HERE, RAW, ROOT, VAULT, num, session_logger
from .clubs import board_settings
from . import tee
from .library import BIN_MS_PROFILE, MAX_RATE_DPS_V2, read_profile
from board_link import BoardDetector, SerialLink
from stream_logger import extract_packets  # same packet parser as the raw launcher
import bench
import blerec
import phonelink
import phonesync


# ---------------------------------------------------------------- recorder
RAW_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 _.-]{0,80}")
RAW_HEADER = "n,btn,ax,ay,az,temp,gx,gy,gz\n"   # same columns as logger/stream_logger.py


class RawCapture:
    """One raw 1 kHz capture ('r' mode of swing_lab) written to data/raw/<name>.csv."""

    def __init__(self, path, standalone):
        self.path, self.standalone = path, standalone
        self.f = open(path, "w")
        self.f.write(RAW_HEADER)
        self.rows = self.wraps = self.gaps = 0
        self.last = self.prev_n = None
        self.btn = 0
        self.t0 = time.time()
        self.buf = bytearray()
        self.stopping = False
        self.recent = deque(maxlen=400)          # (n, gyro magnitude dps), every 5th sample = last 2 s

    def write(self, pkts):
        for pk in pkts:
            c = pk[0]
            if self.last is not None and c < self.last - 30000:
                self.wraps += 1
            self.last = c
            n = c + 65536 * self.wraps
            if self.prev_n is not None and n > self.prev_n + 1:
                self.gaps += n - self.prev_n - 1       # a gap in the counter = a failed sensor read
            self.prev_n = n
            self.f.write(",".join(str(v) for v in ((n,) + pk[1:])) + "\n")
            self.rows += 1
            self.btn = pk[1]
            if n % 5 == 0:
                gx, gy, gz = pk[6], pk[7], pk[8]
                self.recent.append((n, round(math.sqrt(gx * gx + gy * gy + gz * gz) / 16.4)))

    def info(self):
        secs = time.time() - self.t0
        return {"active": True, "name": self.path.stem, "file": f"data/raw/{self.path.name}", "rows": self.rows,
                "seconds": round(secs, 1), "rate_hz": round(self.rows / secs) if secs > 0.5 else None,
                "gaps": self.gaps, "btn": self.btn, "stopping": self.stopping, "standalone": self.standalone,
                "trace": list(self.recent)}


# The board's arming lines (swing_lab.ino; swing_lab_v2 prints the same at G1). A live clip starts
# at the button press ('# Hold still...', so the still address is in it) and is thrown away when
# the arming ends without a swing.
ARMING_LINES = (("# Hold still", "arming"), ("# ARMED", "armed"), ("# Cancelled", "arm_abort"),
                ("# Timed out", "arm_abort"), ("# Not still enough", "arm_abort"), ("# Calibration failed", "arm_abort"))


def arming_kind(line):
    for prefix, kind in ARMING_LINES:
        if line.startswith(prefix):
            return kind
    return None


# Board commands the Record page may send (logger/session_logger.py passes the same letters).
V1_COMMANDS = {"n": "static test", "h": "help", "x": "cancel arming"}
V2_COMMANDS = {"n": "still test 20 s", "N": "still test 5 min", "a": "arm / cancel, like the button",
               "S": "dry run: a synthetic swing through the board", "x": "sensor self-test", "b": "battery",
               "l": "list stored swings", "h": "help", "m": "memory left", "i": "sensor start and settings",
               "f": "flash check", "k": "show the stored calibration"}


# Recording over Bluetooth (v2 board, web/blerec.py): the Record page's port "ble". Tests set
# SWINGLAB_BLE_SIM to a board_sim binary (web/test/blesim.py) instead of the radio.
BLE_PORT = "ble"
BLE_CONNECT = [None]
if __import__("os").environ.get("SWINGLAB_BLE_SIM"):
    sys.path.insert(0, str(HERE / "test"))
    import blesim  # noqa: E402
    BLE_CONNECT[0] = blesim.connect_from_env()


class Recorder:
    """Runs one session_logger.Session against the serial port (or over Bluetooth), from the website."""

    def __init__(self):
        self.lock = threading.RLock()
        self.cond = threading.Condition(self.lock)
        self.events = []         # {"i", "t", "kind", "text", ...}
        self.sess = None
        self.ser = None
        self.thread = None
        self.stop_flag = False
        self.base = 0            # index of events[0] (events are trimmed)
        self.first_event = 0     # index of the current session's "start" event (the page replays from here)
        self.raw = None          # RawCapture while the board streams raw 1 kHz data
        self.raw_ser = None      # port opened just for a raw capture (no session running)
        self.detect = None       # BoardDetector: v1 / v2 from the lines the board sends
        self.anchors = {}        # (session, swing) -> wall-clock ms of SWING_BEGIN and the estimated impact
        self._swing_begin_ms = None

    # session_logger prints its messages; route them into the event list instead
    def _print(self, *args, **kw):
        text = " ".join(str(a) for a in args)
        for line in text.split("\n"):
            self.emit("logger", line)

    def emit(self, kind, text="", **extra):
        if kind == "swing":                                 # recorded and saved, over USB or Bluetooth
            try:
                tee.recorded(extra["session"], extra["swing"], extra.get("impact_wall_ms"))
            except Exception as e:                          # never in the way of recording
                self.emit("logger", f"The tee height wasn't kept for this swing: {e}")
        with self.cond:
            ev = {"i": self.base + len(self.events), "t": time.time(), "kind": kind, "text": text}
            ev.update(extra)
            self.events.append(ev)
            if len(self.events) > 5000:
                drop = len(self.events) - 4000
                self.events = self.events[drop:]
                self.base += drop
            self.cond.notify_all()

    def status(self):
        with self.lock:
            s = self.sess
            return {"active": bool(s), "session": s.name if s else None, "club": s.club if s else None,
                    "notes": s.notes if s else None, "port": s.port if s else None,
                    "swings": len(s.swings) if s else 0, "statics": len(s.statics) if s else 0,
                    "who_am_i": s.who_am_i if s else None, "next_event": self.base + len(self.events),
                    "board": self.detect.board if (s and self.detect) else None,
                    "board_how": self.detect.how if (s and self.detect) else None,
                    "link": getattr(self.ser, "kind", None) if s else None,
                    "first_event": self.first_event if s else self.base + len(self.events),
                    "raw": self.raw.info() if self.raw else {"active": False}}

    def wait_events(self, since, timeout=15):
        with self.cond:
            end = time.time() + timeout
            while self.base + len(self.events) <= since and time.time() < end:
                self.cond.wait(max(0.0, end - time.time()))
            start = max(0, since - self.base)
            return self.events[start:]

    def start(self, port, club, notes, vault=True, test_log=True):
        with self.lock:
            if self.sess:
                return {"ok": False, "error": f"Already recording {self.sess.name}."}
            if self.raw:
                return {"ok": False, "error": "A raw capture is running. Stop it first."}
        session_logger.print = self._print
        if port == BLE_PORT:
            return self._start_ble(club, notes, vault, test_log)
        mark = self.base + len(self.events)
        try:
            link = SerialLink(port)                 # = session_logger.open_port (prints its own error message)
            ser = link if link.open() else None
        except Exception as e:                      # e.g. OSError from a device that isn't a serial port
            return {"ok": False, "error": f"Can't open {port}: {e}"}
        if ser is None:
            msg = " ".join(e["text"] for e in self.events[max(0, mark - self.base):]
                           if e["kind"] == "logger" and e["text"]) or "Could not open the port." 
            return {"ok": False, "error": msg}
        v = VAULT if (vault and VAULT.is_dir()) else None
        with self.lock:
            try:
                self.sess = session_logger.Session(club or "club", notes or "", "live", port, v, test_log)
            except Exception as e:
                ser.close()
                return {"ok": False, "error": f"Could not start the session: {e}"}
            self.ser, self.stop_flag = ser, False
            self.detect = BoardDetector()
            self._seen_swings = 0
            self._seen_statics = 0
            self._asked_help = False
        with self.lock:
            self.first_event = self.base + len(self.events)
            self.emit("start", f"Session {self.sess.name} - logging. Press the club button to arm.",
                      session=self.sess.name)
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()
        return {"ok": True, "session": self.sess.name}

    def _start_ble(self, club, notes, vault, test_log):
        """A session over Bluetooth (v2 board): blerec.BleLink fetches each swing the board stores and
        feeds it to the same Session, so the files are the same as over USB."""
        try:
            import bleak  # noqa: F401
        except ImportError:
            return {"ok": False, "error": "Bluetooth needs bleak for this Python: pip3 install bleak, then restart Swing Lab."}
        v = VAULT if (vault and VAULT.is_dir()) else None
        settings = board_settings(club)                    # before the session exists: a failure leaves nothing behind
        with self.lock:
            try:
                self.sess = session_logger.Session(club or "club", notes or "", "ble", blerec.bl.DEVICE_NAME, v, test_log)
            except Exception as e:
                return {"ok": False, "error": f"Could not start the session: {e}"}
            self.detect = BoardDetector()
            self.detect.board, self.detect.how = "v2", "Bluetooth link (only swing_lab_v2 boards have one)"
            self._seen_swings = self._seen_statics = 0
            self.stop_flag = False
            self.ser = blerec.BleLink(self.sess, self.emit, self.lock, settings, connect=BLE_CONNECT[0],
                                      anchors=self.anchors, known_hash=lambda h: h in phone_sync().known(),
                                      usb_ids=bench.usb_ids(RAW) if bench.NOTE.match(notes or "") else None,
                                      usb_copy=None if bench.NOTE.match(notes or "") else lambda lines: bench.usb_copy(RAW, lines))
            self.first_event = self.base + len(self.events)
            self.emit("start", f"Session {self.sess.name} - logging over Bluetooth. Press the club button to arm.",
                      session=self.sess.name, link="ble")
        self.ser.start()
        return {"ok": True, "session": self.sess.name, "link": "ble"}

    def _run(self):
        buf = b""
        err = None
        try:
            while not self.stop_flag:
                chunk = self.ser.read(512)
                if not chunk:
                    if self.detect and self.detect.tick():
                        self.emit("board_id", self.detect.how, board=self.detect.board)
                        # a quiet board is probably a v2 (the XIAO doesn't reset when the port opens):
                        # ask once for its help line, which names the firmware and identifies it
                        if self.detect.board == "v2?" and not self._asked_help:
                            self._asked_help = True
                            try:
                                self.ser.write(b"h\n")
                            except Exception:
                                pass
                    continue
                if self.raw:                       # board is streaming binary packets
                    chunk = self._raw_feed(chunk)  # returns any text after '# STREAM END'
                    if not chunk:
                        continue
                buf += chunk
                while b"\n" in buf:
                    raw, buf = buf.split(b"\n", 1)
                    line = raw.decode("ascii", "replace").rstrip("\r")
                    if self.detect and self.detect.feed(line):
                        self.emit("board_id", self.detect.how, board=self.detect.board)
                    with self.lock:
                        in_block = self.sess.block is not None
                        self.sess.feed(line)
                        new_sw = len(self.sess.swings) > self._seen_swings
                        new_st = len(self.sess.statics) > self._seen_statics
                        self._seen_swings, self._seen_statics = len(self.sess.swings), len(self.sess.statics)
                    # the logger already echoes '#' status lines; skip the report's data rows
                    kind = None if in_block else arming_kind(line)
                    if kind:                       # text left empty: the logger already echoes the line
                        self.emit(kind, "", line=line, wall_ms=time.time() * 1000)
                    if line == "SWING_BEGIN":
                        self._swing_begin_ms = time.time() * 1000
                        self.emit("swing_begin", "", wall_ms=self._swing_begin_ms)
                    if line in ("SWING_BEGIN", "STATIC_BEGIN"):
                        self.emit("board", "receiving " + ("swing report" if line[0] == "S" and line[1] == "W" else "static test") + "...")
                    elif line and not in_block and not line.startswith("#") and not line.endswith("_END"):
                        self.emit("board", line)
                    if new_sw:
                        anchor = self._anchor(self.sess, self._seen_swings)
                        self.emit("swing", "", session=self.sess.name, swing=self._seen_swings, **anchor)
                    if new_st:
                        self.emit("static", "", session=self.sess.name, test=self._seen_statics)
        except Exception as e:  # port unplugged etc. - keep what was saved
            err = str(e)
            self.emit("error", f"Serial port stopped: {e}. The session was closed and everything so far is saved.")
        finally:
            if err:
                self._finish()

    def _anchor(self, sess, n):
        """Wall-clock time of the swing's impact, roughly: the report starts when the board stops
        recording, which is (profile end - peak) after the peak (250 ms on v1, 300 on v2), plus the
        moment it takes to analyse. Good to ~0.1-0.3 s; vsync.js does the exact sync from the video."""
        begin = self._swing_begin_ms
        out = {"swing_begin_wall_ms": begin}
        try:
            rec = sess.swings[n - 1]
            prof = read_profile(sess.dir / rec["profile_file"], MAX_RATE_DPS_V2)
            peak = num(rec.get("tempo_peak_ms"))
            if begin and prof and peak is not None:
                out["impact_wall_ms"] = begin - (prof[-1][0] + BIN_MS_PROFILE - peak)
                out["sensor_peak_ms"] = peak
        except (IndexError, KeyError, OSError):
            pass
        if begin and "impact_wall_ms" not in out:
            out["impact_wall_ms"] = begin - 300
        self.anchors[(sess.name, n)] = out
        return out

    def command(self, cmd):
        """A board command from the Record page (the logger's own :note / :club first)."""
        cmd = (cmd or "").strip()
        with self.lock:
            if not self.sess:
                return {"ok": False, "error": "Not recording."}
            self.emit("cmd", cmd)
            ble = getattr(self.ser, "kind", None) == "ble"
            if self.sess.command(cmd):
                if ble and cmd.startswith(":club "):
                    self.ser.set_club(board_settings(cmd[6:].strip()))
                return {"ok": True}
            if ble:
                link = self.ser
        if ble:                                            # outside the lock: the link saves swings under it
            if cmd != "a":
                return {"ok": False, "error": "Over Bluetooth: a (arm / cancel, like the button), :note and :club."}
            r = link.command("a")
            if r.get("ok"):
                self.emit("board", "armed over Bluetooth" if r.get("did") == "arm" else "arming cancelled over Bluetooth")
            return r
        with self.lock:
            v1 = bool(self.detect and self.detect.board == "v1")
            allowed = V1_COMMANDS if v1 else V2_COMMANDS
            if cmd not in allowed:
                return {"ok": False, "error": "This board takes: " + ", ".join(f"{k} ({v})" for k, v in allowed.items()) + ", :note and :club."}
            try:
                self.ser.write(cmd.encode() + b"\n")
            except Exception as e:
                return {"ok": False, "error": str(e)}
        return {"ok": True}

    def battery(self):
        """The board's own battery reading, now, over Bluetooth (bench test 12a). Also logged in the session."""
        with self.lock:
            link = self.ser if self.sess and getattr(self.ser, "kind", None) == "ble" else None
        if not link:
            return {"ok": False, "error": "Start a Bluetooth part first."}
        r = link.command("status")
        if r.get("ok"):
            st = r["status"]
            with self.lock:
                if self.sess:
                    self.sess.log_line(blerec.bl.status_line(st))
            if not st.get("battery_mv"):
                return {"ok": False, "error": "The board gave no battery reading."}
            return {"ok": True, "mv": st["battery_mv"], "pct": st.get("battery_pct"), "charging": bool(st.get("charging"))}
        return r

    def settings_changed(self):
        """Settings > Clubs changed the head while recording over Bluetooth: tell the board."""
        with self.lock:
            if self.sess and getattr(self.ser, "kind", None) == "ble":
                self.ser.set_club(board_settings(self.sess.club))

    def stop(self):
        if not self.sess:
            return {"ok": False, "error": "Not recording."}
        if self.raw:
            self.raw_stop()
        self.stop_flag = True
        if self.thread and self.thread is not threading.current_thread():
            self.thread.join(timeout=2)
        name = self._finish()
        return {"ok": True, "session": name}

    def _finish(self):
        with self.lock:
            sess, ser = self.sess, self.ser
            self.sess, self.ser = None, None
        if not sess:
            return None
        try:
            if ser:
                ser.close()
        except Exception:
            pass
        sess.close()              # writes session.json end, vault Session log, Swing tests, test-log row
        self.emit("stop", f"Session {sess.name} finished.", session=sess.name)
        return sess.name

    # ---------------- raw capture ----------------
    def _raw_feed(self, data):
        """Bytes from the port while streaming. Writes complete packets; returns text that follows the end marker."""
        with self.lock:
            r = self.raw
            if not r:
                return data
            r.buf += data
            rest, end = b"", (r.buf.find(b"# STREAM END") if r.stopping else -1)
            if end >= 0:
                nl = r.buf.find(b"\n", end)
                rest = bytes(r.buf[nl + 1:]) if nl >= 0 else b""
                del r.buf[end:]
            r.write(extract_packets(r.buf))
        if end >= 0:
            self._raw_close()
        return rest

    def raw_start(self, name, port=None):
        name = (name or "").strip()
        if not RAW_NAME.fullmatch(name):
            return {"ok": False, "error": "Use a file name of letters, numbers, spaces, - _ or . (no slashes)."}
        path = session_logger.RAW_DIR / (name[:-4] if name.lower().endswith(".csv") else name)
        path = path.with_name(path.name + ".csv")
        with self.lock:
            if self.raw:
                return {"ok": False, "error": "A raw capture is already running."}
            if path.exists():
                return {"ok": False, "error": f"data/raw/{path.name} already exists. Pick another name."}
            if self.sess and self.sess.block:
                return {"ok": False, "error": "The board is sending a report. Wait a moment, then try again."}
        if self.sess and getattr(self.ser, "kind", None) == "ble":
            return {"ok": False, "error": "Raw capture needs the USB cable (v1's r mode); this session runs over Bluetooth."}
        if self.sess:                                   # use the session's open port
            with self.lock:
                self.raw = RawCapture(path, standalone=False)
                self.sess.log_line(f">> r (raw capture to data/raw/{path.name})")
                self.ser.write(b"r")
        else:
            try:
                session_logger.print = self._print
                ser = SerialLink(port, timeout=0.05)     # waits 2 s: the Uno resets when the port opens
                opened = ser.open()
            except Exception as e:
                opened, err = False, e
            else:
                err = None
            if not opened:
                return {"ok": False, "error": f"Can't open {port}" + (f": {err}" if err else "") +
                        ". Is the Serial Monitor or another program using it?"}
            if "raw_stream" not in ser.caps:
                ser.close()
                return {"ok": False, "error": "This board link has no raw stream."}
            ser.reset_input()
            with self.lock:
                self.raw, self.raw_ser = RawCapture(path, standalone=True), ser
            ser.write(b"r")
            threading.Thread(target=self._run_raw_only, args=(ser,), daemon=True).start()
        self.emit("raw_start", f"Raw capture to data/raw/{path.name} (1 kHz, every axis). "
                  "Press the club button at address to mark it in the btn column.", file=path.name)
        threading.Thread(target=self._raw_watchdog, args=(self.raw,), daemon=True).start()
        return {"ok": True, "file": f"data/raw/{path.name}"}

    def _raw_watchdog(self, r):
        time.sleep(2.5)
        if self.raw is r and r.rows == 0 and not r.stopping:
            self.emit("error", "No raw data yet. If the club's LED is solid (armed), cancel the arming "
                               "(or swing once), then stop and start the raw capture again.")

    def _run_raw_only(self, ser):
        try:
            while self.raw and self.raw_ser is ser:
                chunk = ser.read(4096)
                if chunk:
                    self._raw_feed(chunk)
        except Exception as e:
            self.emit("error", f"Serial port stopped during the raw capture: {e}. Samples so far are saved.")
            self._raw_close()

    def raw_stop(self):
        r = self.raw
        if not r:
            return {"ok": False, "error": "No raw capture is running."}
        r.stopping = True
        try:
            (self.ser if not r.standalone else self.raw_ser).write(b"x")
        except Exception:
            pass
        end = time.time() + 3
        while self.raw is r and time.time() < end:     # the reader closes it at '# STREAM END'
            time.sleep(0.05)
        if self.raw is r:
            self._raw_close()
        return {"ok": True, "file": f"data/raw/{r.path.name}", "rows": r.rows}

    def _raw_close(self):
        with self.lock:
            r, ser = self.raw, self.raw_ser
            if not r:
                return
            self.raw, self.raw_ser = None, None
            r.f.close()
            if self.sess and not r.standalone:
                self.sess.log_line(f">> x (raw capture ended: {r.rows} samples)")
        if ser:
            try:
                ser.close()
            except Exception:
                pass
        secs = time.time() - r.t0
        msg = (f"Saved {r.rows} samples to data/raw/{r.path.name} ({secs:.1f} s"
               + (f", {r.gaps} missed samples" if r.gaps else "") + ").")
        self.emit("raw_stop", msg, file=r.path.name, rows=r.rows, gaps=r.gaps)
        if VAULT.is_dir():                              # same as the Raw stream capture launcher
            try:
                import vault_tables
                vault_tables.rebuild(ROOT, VAULT)
                self.emit("logger", "Updated the vault's Swing tests table (raw captures list).")
            except Exception as e:
                self.emit("error", f"Could not update Swing tests ({e}). Run: python3 tools/vault_tables.py")


RECORDER = Recorder()
_SYNC = []


def phone_sync():
    """The phone app's swings -> new sessions (phonesync.py); staged records wait in the Mac's app folder."""
    if not _SYNC:
        _SYNC.append(phonesync.PhoneSync(phonelink.APP_DIR / "phone_inbox", log=lambda m: RECORDER.emit("logger", m)))
    _SYNC[0].vault = VAULT if VAULT.is_dir() else None
    return _SYNC[0]
