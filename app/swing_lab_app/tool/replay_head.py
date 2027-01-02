#!/usr/bin/env python3
"""Writes replay/head.mesh and replay/head.json: the clubhead for the app's 3D replay, a light copy of the CAD with what the
replay needs to know about it (web/headmodel.py, as Swing Lab draws it). Run it when the club gets another head, then
node replay/build.mjs.

    python3 app/swing_lab_app/tool/replay_head.py ["v2.2 mockup/head_7iron_v2.2_B.json"]     (needs GPP_PROJECT with hardware/cad)
"""
import json
import sys
import tempfile
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(APP.parents[1] / "web"), str(APP.parents[1] / "logger")]
import headmodel  # noqa: E402
import project_paths  # noqa: E402


def main():
    cad = project_paths.PROJECT / "hardware" / "cad"
    head = sys.argv[1] if len(sys.argv) > 1 else "v2.2 mockup/head_7iron_v2.2_B.json"
    m = headmodel.meta(cad, head)
    pose = headmodel.pose_of_head(cad, m["sensor"]["head"])["in_sensor_axes"]
    with tempfile.TemporaryDirectory() as tmp:
        mesh = headmodel.mesh_file(cad, tmp, head).read_bytes()
    (APP / "replay" / "head.mesh").write_bytes(mesh)
    keep = {k: m[k] for k in ("name", "face_centre", "sensor")}
    (APP / "replay" / "head.json").write_text(json.dumps(dict(keep, mount=dict(shaft=pose["shaft"], face=pose["face"])), indent=1) + "\n", encoding="utf-8")
    print(f"{m['name']}: {len(mesh) // 1024} KB")


if __name__ == "__main__":
    main()
