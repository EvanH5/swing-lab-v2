"""Shared by every part: where the code and data are, the helpers that live next to the data, and small readers."""
from pathlib import Path
import csv
import math
import sys


HERE = Path(__file__).resolve().parent.parent       # web/
CODE = HERE.parent                                  # this Git repository
sys.path.insert(0, str(CODE / "logger"))
from project_paths import PROJECT as ROOT, VAULT  # noqa: E402  (data + vault may be outside the repo)
RAW = ROOT / "data" / "raw"
VIDEO = ROOT / "data" / "video"
CAD = ROOT / "hardware" / "cad"                     # clubhead models for the 3D replay (headmodel.py)
STATIC = HERE / "static"

for sub in ("tools", "analysis"):                   # local-only scripts next to the data
    sys.path.append(str(ROOT / sub))

import session_logger  # noqa: E402
sys.path.insert(0, str(HERE))
from session_corrections import load as load_corr, apply as apply_corr  # noqa: E402

try:
    from prototype_versions import load_versions, version_of  # noqa: E402
except ImportError:  # vault tools are local-only
    load_versions = lambda vault: []          # noqa: E731
    version_of = lambda start, versions: None  # noqa: E731

# Same calibration and address maths as analysis/swing_set.py (kept in one place there).
try:
    from swing_set import address as _address  # noqa: E402
except Exception:
    _OFF, _SC = (0.010, 0.011, 0.157), (0.999, 1.002, 1.006)

    def _address(r):
        a = [float(r[f"address_accel_g_{c}"]) for c in "xyz"]
        x, y = (a[0] - _OFF[0]) / _SC[0], (a[1] - _OFF[1]) / _SC[1]
        z = math.sqrt(max(0.0, 1 - x * x - y * y))
        return dict(x_g=x, y_g=y, z_g=z, roll_deg=math.degrees(math.asin(x)),
                    loft_deg=math.degrees(math.atan2(z, math.hypot(x, y))), z_offset_g=a[2] - z * _SC[2])

try:
    from tempo_consistency import start_at  # noqa: E402
except ImportError:
    start_at = None

THRESH = [20, 40, 60, 80, 100, 150, 200]          # as in analysis/video_tempo_compare.py
GOAL = dict(ratio=(4, 8), back=(10, 25), down=(10, 25))   # ratio in % of the video ratio (2026-11-11)
GYRO_RANGE = 2000
MOVE_G = 0.02                                       # X/Y change between armings that means the board moved


# ---------------------------------------------------------------- data helpers
def num(v):
    try:
        f = float(v)
        return None if math.isnan(f) else f
    except (TypeError, ValueError):
        return None


def read_csv(path):
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8", errors="replace") as f:
        return list(csv.DictReader(f))
