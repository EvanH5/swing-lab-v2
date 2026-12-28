#!/usr/bin/env python3
"""
Fake swing_lab board on a pseudo-terminal, for testing the Swing Lab and the loggers
without the club. It prints the port to open (e.g. /dev/ttys012); give that port to the
Swing Lab's Record page or to session_logger.py. Stdlib only.

Replay a recorded session (same lines, same gaps between them):
    python3 web/test/fake_board.py replay data/raw/2026-11-08_ApproachWedge_01/serial.log
    python3 web/test/fake_board.py replay FILE --speed 4      (4x faster)  --fast  (no gaps)

Scripted armings with the swing reports of a recorded session or a v2 report file
(v2_cli --report output, RAW blocks included):
    python3 web/test/fake_board.py script FILE --steps "wait:4,arm,swing,arm,cancel,arm,calfail,arm,timeout"
    python3 web/test/fake_board.py script FILE              (no --steps: type steps, one per line)

Steps: wait:S (seconds), boot (WHO_AM_I + banner), arm ('# Hold still...', then
'# ARMED' after --settle s), swing (the next report from FILE after --swing-delay s;
reports are used in turn and repeat), cancel ('# Cancelled.'), calfail ('# Not still
enough ...'), timeout ('# Timed out ...'), static (the next static test from FILE), quit.
While armed, an 'x' from the Swing Lab cancels the arming as the sketch does; 'h' prints
a help line, 'n' sends the next static test.

pyserial empties the input when it opens a port, so lines sent before the Swing Lab opens
the port are lost (like a real Uno, which resets on open): start a script with wait:S.
Open the port through web/test/serve_test.py (pyserial can't set 250000 baud on a pty).
"""
import argparse
import datetime as dt
import os
import re
import select
import sys
import threading
import time
import tty

TS = re.compile(r"^(\d{4}-\d\d-\d\dT[\d:.]+)\S*\s(.*)$")


def parse_log(path):
    """(seconds since the first line or None, text) for every line, without '>> ' commands."""
    out, t0 = [], None
    for raw in open(path, encoding="utf-8", errors="replace").read().splitlines():
        m = TS.match(raw)
        t, text = (None, raw)
        if m:
            try:
                ts = dt.datetime.fromisoformat(m.group(1)).timestamp()
                t0 = ts if t0 is None else t0
                t, text = ts - t0, m.group(2)
            except ValueError:
                pass
        if text.startswith(">> "):
            continue
        out.append((t, text))
    return out


def blocks(lines):
    """Boot lines, swing reports (SWING block + an optional RAW block after it) and static tests."""
    boot, swings, statics, cur, kind = [], [], [], None, None
    for _, text in lines:
        if text in ("SWING_BEGIN", "STATIC_BEGIN"):
            cur, kind = [text], text
            continue
        if cur is not None:
            cur.append(text)
            if text == "SWING_END":
                swings.append(cur)
                cur = None
            elif text == "STATIC_END":
                statics.append(cur)
                cur = None
            continue
        if text.startswith("RAW_BEGIN") and swings:
            cur = None
            swings[-1] = swings[-1] + [text]
            kind = "RAW"
            continue
        if kind == "RAW":
            swings[-1].append(text)
            if text == "RAW_END":
                kind = None
            continue
        if "WHO_AM_I" in text or text.startswith("# swing_lab") or text.startswith("# sensor"):
            boot.append(text)
    return boot, swings, statics


class Board:
    def __init__(self, settle=2.0, swing_delay=1.5, fast=False):
        self.master, slave = os.openpty()
        tty.setraw(slave)
        self.slave = slave                       # kept open so the pty lives while nobody has it open
        self.port = os.ttyname(slave)
        self.settle, self.swing_delay = settle, swing_delay
        self.armed = False
        self.cancelled = threading.Event()
        self.lock = threading.Lock()
        self.static_q = []
        self.boot = []
        threading.Thread(target=self._reader, daemon=True).start()

    def send(self, text):
        with self.lock:
            data = (text + "\r\n").encode("ascii", "replace")
            while data:
                n = os.write(self.master, data)
                data = data[n:]

    def _reader(self):
        while True:
            r, _, _ = select.select([self.master], [], [], 0.2)
            if not r:
                continue
            try:
                data = os.read(self.master, 256)
            except OSError:
                return
            for ch in data.decode("ascii", "replace"):
                if ch == "x" and self.armed:
                    self.armed = False
                    self.cancelled.set()
                    self.send("# Cancelled.")
                    self.send("# i2c_read_failures: 0")
                    self.send("# timing_overruns: 0")
                    self.send("# Press the button to arm again.")
                    print("   board: cancelled by the Swing Lab (x)")
                elif ch == "h":
                    self.send("# Swing mode: press the button, hold still, LED solid = armed, then swing.")
                elif ch == "n" and self.static_q:
                    for line in self.static_q[0]:
                        self.send(line)
                    self.static_q.append(self.static_q.pop(0))

    def sleep(self, s):
        """Sleeps s seconds; returns False if the arming was cancelled meanwhile."""
        return not self.cancelled.wait(s)


def run_replay(b, lines, speed, fast):
    last = None
    for t, text in lines:
        if not fast and t is not None and last is not None and t > last:
            time.sleep((t - last) / speed)
        if t is not None:
            last = t
        b.send(text)
    print("replay done")


def run_steps(b, steps, swings):
    k = 0
    for step in steps:
        step = step.strip()
        if not step:
            continue
        print(f"-> {step}")
        if step.startswith("wait:"):
            time.sleep(float(step[5:]))
        elif step == "boot":
            for line in b.boot or ["# WHO_AM_I=0x68"]:
                b.send(line)
            b.send("# Swing mode: press the button, hold still, LED solid = armed, then swing.")
        elif step == "arm":
            b.cancelled.clear()
            b.send("# Hold still...")
            if b.sleep(b.settle):
                b.armed = True
                b.send("# ARMED - swing when ready.")
        elif step == "swing":
            if not b.armed:
                print("   (not armed: arm first, or it was cancelled)")
                continue
            if not b.sleep(b.swing_delay):
                continue
            b.armed = False
            rep = swings[k % len(swings)]
            k += 1
            for line in rep:
                b.send(line)
            b.send("# Press the button to arm again.")
        elif step == "cancel":
            b.armed = False
            b.send("# Cancelled.")
            b.send("# Press the button to arm again.")
        elif step == "calfail":
            b.armed = False
            b.send("# Not still enough (axis 1, wobble 14.2 dps) - press the button to try again.")
        elif step == "timeout":
            b.armed = False
            b.send("# Timed out - no swing detected. Press the button to arm again.")
        elif step == "static":
            if b.static_q:
                for line in b.static_q[0]:
                    b.send(line)
                b.static_q.append(b.static_q.pop(0))
        elif step == "quit":
            return False
        else:
            print(f"   unknown step {step!r}")
    return True


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["replay", "script"])
    ap.add_argument("file", help="a serial.log or a v2 report file")
    ap.add_argument("--speed", type=float, default=1.0)
    ap.add_argument("--fast", action="store_true", help="replay without the recorded gaps")
    ap.add_argument("--steps", help="comma-separated steps (script mode); without it, read steps from stdin")
    ap.add_argument("--settle", type=float, default=2.0, help="s from 'Hold still' to 'ARMED'")
    ap.add_argument("--swing-delay", type=float, default=1.5, help="s from a swing step to its report")
    ap.add_argument("--port-file", help="also write the port name to this file")
    ap.add_argument("--hold", type=float, default=3600, help="s to keep the port open after the end")
    a = ap.parse_args()

    lines = parse_log(a.file)
    b = Board(a.settle, a.swing_delay)
    boot, swings, statics = blocks(lines)
    b.boot, b.static_q = boot, statics
    print(f"Fake board on {b.port}  ({len(swings)} swing report(s), {len(statics)} static test(s) in {a.file})",
          flush=True)
    if a.port_file:
        open(a.port_file, "w").write(b.port)
    try:
        if a.mode == "replay":
            run_replay(b, lines, a.speed, a.fast)
        else:
            if not swings:
                sys.exit("no SWING_BEGIN..SWING_END report in that file")
            if a.steps:
                run_steps(b, a.steps.split(","), swings)
            else:
                print("Type steps (arm, swing, cancel, calfail, timeout, static, boot, wait:S, quit):", flush=True)
                for line in sys.stdin:
                    if not run_steps(b, line.replace(",", " ").split(), swings):
                        break
        time.sleep(a.hold)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
