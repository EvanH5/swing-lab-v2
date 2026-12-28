#!/usr/bin/env python3
"""A simulated club for running the app in the iPhone simulator (which has no Bluetooth).

    make -C firmware/swing_lab_v2/test test                      once: builds board_sim and the simulated swings
    python3 app/swing_lab_app/tool/sim_club.py [--stored 2] [--swing-after 6]
    flutter run --dart-define=SWINGLAB_SIM_CLUB=127.0.0.1:8790

It is firmware/swing_lab_v2/test/build/board_sim (the board's real Bluetooth protocol and swing store) behind a local
socket. When the app arms the club, a simulated swing follows after --swing-after seconds and is sent like a real one.
Commands typed here: swing | drop (the connection breaks) | away / back (out of range) | quit.
Listens on this Mac only. Stdlib only.
"""
import argparse
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

BUILD = Path(__file__).resolve().parents[3] / "firmware" / "swing_lab_v2" / "test" / "build"
SWINGS = ["ble_v2_ball_closed.bin.rec", "ble_v2_ball_tilted.bin.rec", "ble_v2_air_fast.bin.rec"]
ARM, CANCEL, SLEEP = "08", "09", "0c"


class Club:
    def __init__(self, swing_after):
        self.p = subprocess.Popen([str(BUILD / "board_sim")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
        self.lock, self.app, self.away, self.n, self.after = threading.RLock(), None, False, 0, swing_after
        self.arming, self.t = 0, time.monotonic()

    def cmd(self, line, forward=True):
        """One board_sim command; the board's notifications go to the app. Returns its other lines."""
        with self.lock:
            now = time.monotonic()                   # the board's clock runs along with the real one
            passed, self.t = int((now - self.t) * 1000), now
            if passed > 0 and not line.startswith("ms "):
                self.cmd(f"ms {passed}")
            self.p.stdin.write(line + "\n")
            self.p.stdin.flush()
            out = []
            while True:
                r = self.p.stdout.readline()
                if not r:
                    raise SystemExit("board_sim stopped")
                r = r.strip()
                if r == "OK":
                    return out
                if r.startswith("N ") and forward:
                    self.send(r)
                else:
                    out.append(r)

    def send(self, line):
        if self.app:
            try:
                self.app.sendall((line + "\n").encode())
            except OSError:
                self.app = None

    def pump(self):
        """Keep sending until the board has nothing more, like its main loop."""
        while True:
            with self.lock:
                self.sent = 0
                before = self.send
                self.send = lambda l: (before(l), setattr(self, "sent", self.sent + 1))
                try:
                    self.cmd("pump")
                finally:
                    self.send = before
            if not self.sent:
                return

    def swing(self):
        f = BUILD / SWINGS[self.n % len(SWINGS)]
        self.n += 1
        self.cmd(f"store {f}")
        self.pump()
        print(f"swing: {f.name}", flush=True)

    def armed(self, token):
        time.sleep(self.after)
        if token != self.arming:
            return                                   # cancelled or armed again
        self.cmd("state 2")
        self.pump()
        time.sleep(1.5)
        self.cmd("state 0")
        self.swing()

    def serve(self, s):
        self.app = s
        self.cmd("mtu 247")
        self.cmd("connect")
        print("app connected", flush=True)
        try:
            for line in s.makefile("r"):
                line = line.strip()
                with self.lock:
                    for r in self.cmd(line):
                        self.send(r)
                    self.pump()
                    self.send("OK")
                op = line.split(" ")[-1][:2] if line.startswith("write ") else ""
                if op in (ARM, CANCEL, SLEEP):
                    self.arming += 1
                    print({ARM: "armed", CANCEL: "cancelled", SLEEP: "told to sleep"}[op], flush=True)
                if op == ARM:
                    threading.Thread(target=self.armed, args=(self.arming,), daemon=True).start()
        except OSError:
            pass
        self.app = None
        self.cmd("disconnect")
        print("app disconnected", flush=True)

    def drop(self):
        if self.app:
            self.app.shutdown(socket.SHUT_RDWR)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8790)
    ap.add_argument("--stored", type=int, default=2, help="swings already in the club's memory")
    ap.add_argument("--swing-after", type=float, default=6, help="seconds from arming to the swing")
    a = ap.parse_args()
    if not (BUILD / "board_sim").exists():
        sys.exit("run `make -C firmware/swing_lab_v2/test test` first")
    club = Club(a.swing_after)
    for _ in range(a.stored):
        club.swing()
    srv = socket.create_server(("127.0.0.1", a.port))
    print(f"simulated club on 127.0.0.1:{a.port}", flush=True)

    def accept():
        while True:
            s, _ = srv.accept()
            if club.away or club.app:
                s.close()
            else:
                threading.Thread(target=club.serve, args=(s,), daemon=True).start()
    threading.Thread(target=accept, daemon=True).start()
    for line in sys.stdin:
        w = line.strip()
        if w == "swing":
            club.swing()
        elif w in ("drop", "away"):
            club.away = w == "away"
            club.drop()
        elif w == "back":
            club.away = False
        elif w == "quit":
            break
    else:
        threading.Event().wait()                     # no terminal: run until stopped
    club.p.kill()


if __name__ == "__main__":
    main()
