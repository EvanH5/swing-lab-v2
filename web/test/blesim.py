"""
board_sim (firmware/swing_lab_v2/test/build/board_sim: the board's real Bluetooth protocol + swing
store in C++, no radio) behind the transport interface of logger/ble_logger.py, for testing the
Swing Lab's recording over Bluetooth (web/blerec.py) without a board or macOS Bluetooth permission.

server.py uses it when SWINGLAB_BLE_SIM is set:
  SWINGLAB_BLE_SIM       path of the board_sim binary
  SWINGLAB_BLE_SIM_CMDS  a text file; every line appended to it is sent to board_sim while Swing Lab
                         is connected (e.g. "store <record file>" = a new swing, "state 1" = armed,
                         "cut 0" = the connection drops). Lines starting with "#" are ignored. "offline store <file>" runs
                         before the next connection: a swing made while no Mac was there.
Adapted from firmware/swing_lab_v2/test/run_tests.py (SimTransport).
"""
import asyncio
import os
import subprocess
from pathlib import Path


class SimTransport:
    def __init__(self, binary):
        self.p = subprocess.Popen([str(binary)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.on_notify = None
        self.connected = False
        self.mtu = 247
        self.log = []

    def cmd(self, line):
        self.p.stdin.write(line + "\n")
        self.p.stdin.flush()
        out = []
        while True:
            l = self.p.stdout.readline().rstrip("\n")
            if l == "OK" or (not l and self.p.poll() is not None):
                return out
            out.append(l)
            if l.startswith("N "):
                _, ch, hx = l.split(" ")
                if self.on_notify:
                    self.on_notify({"1": "status", "2": "control", "3": "data"}[ch], bytes.fromhex(hx))
            elif l == "DISCONNECTED":
                self.connected = False

    def connect(self, mtu=247):
        self.mtu = mtu
        self.cmd(f"mtu {mtu}")
        self.connected = True
        self.cmd("connect")

    async def write_control(self, b):
        import ble_logger as bl
        if not self.connected:
            raise bl.Disconnected("not connected")
        self.log.append(b.hex())
        out = self.cmd("write " + b.hex())
        while any(l.startswith("N ") for l in out) and self.connected:   # the board's loop keeps pumping
            out = self.cmd("pump")

    async def read_status(self):
        return bytes.fromhex([l for l in self.cmd("read_status") if l.startswith("R ")][0][2:])

    async def read_info(self):
        return "fw=board_sim;proto=1;sensor=sim;board=sim"


def connect_from_env():
    """A BleLink connect= coroutine function on board_sim (one simulated board for the server's life)."""
    binary = os.environ["SWINGLAB_BLE_SIM"]
    cmds = os.environ.get("SWINGLAB_BLE_SIM_CMDS")
    state = {"t": None, "pos": 0}

    async def feed(t):
        while t.connected:
            if cmds and Path(cmds).exists():
                lines = Path(cmds).read_text().splitlines()
                for line in lines[state["pos"]:]:
                    state["pos"] += 1
                    if line.strip() and not line.startswith("#"):
                        t.cmd(line.strip())
                        if line.startswith("store"):
                            t.cmd("pump")
            await asyncio.sleep(0.1)

    async def connect():
        if state["t"] is None:
            state["t"] = SimTransport(binary)
        t = state["t"]
        lines = Path(cmds).read_text().splitlines() if cmds and Path(cmds).exists() else []
        while state["pos"] < len(lines) and lines[state["pos"]].startswith(("#", "offline ")):
            if lines[state["pos"]].startswith("offline "):
                t.cmd(lines[state["pos"]][8:].strip())
            state["pos"] += 1
        t.connect(247)
        task = asyncio.ensure_future(feed(t))

        async def close():
            task.cancel()
            if t.connected:
                t.cmd("disconnect")
                t.connected = False
        return t, "GPP Club sim fw=board_sim", close

    return connect
