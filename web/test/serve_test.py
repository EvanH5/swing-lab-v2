#!/usr/bin/env python3
"""
Runs the Swing Lab for tests against web/test/fake_board.py.

pyserial sets 250000 baud on macOS with a special ioctl that a pseudo-terminal refuses
(OSError 25), so this runner skips that one call and then starts web/server.py unchanged.
Use it with a temporary project folder so nothing lands in the real data/raw/:

    GPP_PROJECT=/tmp/gpp_test GPP_VAULT=/tmp/gpp_test/vault python3 web/test/serve_test.py --no-browser

Real boards are unaffected (this file is never used for them).
"""
import runpy
import sys
from pathlib import Path

import serial.serialposix as sp

_orig = sp.Serial._set_special_baudrate


def _special(self, baud):
    try:
        _orig(self, baud)
    except OSError:          # a pty: baud rates mean nothing there
        pass


sp.Serial._set_special_baudrate = _special
server = Path(__file__).resolve().parents[1] / "server.py"
sys.argv[0] = str(server)
runpy.run_path(str(server), run_name="__main__")
