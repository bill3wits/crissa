"""THE PEG FROM HER OWN 3-D DOTS (house-rails-opus 2026-11-17, df's method): HOUSE_PEG_FACE3D is dark; with a library face3d.json the peg's angles
are the solve of the frame's 2-D dots against her 3-D dots, absolute to the camera, in the reader's sign convention."""
import importlib
import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))


def _rot(p, y, r):
    a, b, c = (math.radians(v) for v in (p, y, r))
    Rx = np.array([[1, 0, 0], [0, math.cos(a), -math.sin(a)], [0, math.sin(a), math.cos(a)]])
    Ry = np.array([[math.cos(b), 0, math.sin(b)], [0, 1, 0], [-math.sin(b), 0, math.cos(b)]])
    Rz = np.array([[math.cos(c), -math.sin(c), 0], [math.sin(c), math.cos(c), 0], [0, 0, 1]])
    return Rz @ Ry @ Rx


def test_face3d_is_dark_and_reads_a_known_turn(tmp_path, monkeypatch):
    import pose_peg as PG
    rng = np.random.default_rng(3)
    L = rng.normal(0, 40, (478, 3))
    rig = list(range(0, 468, 2))
    f, W, H = 2000.0, 720, 1280
    R0, t0 = np.eye(3), np.array([0.0, 0.0, 900.0])
    json.dump({"schema": "face3d/1", "L3D": L.tolist(), "rig": rig, "focal_720": f, "ref_R": R0.tolist(), "ref_t": t0.tolist(), "signs": [1, 1, 1]},
              open(tmp_path / "face3d.json", "w"))
    K = np.array([[f, 0, W / 2], [0, f, H / 2], [0, 0, 1.0]])
    Rt = _rot(12.0, 25.0, 3.0)
    pr = (K @ (Rt @ L.T + t0.reshape(3, 1))).T
    pts = np.hstack([pr[:, :2] / pr[:, 2:3], np.zeros((478, 1))])
    json.dump({"wh": [W, H], "frames": [{"i": 0, "pts": pts.tolist()}]}, open(tmp_path / "clip-x.mesh478.json", "w"))
    json.dump({"frames": [{"i": 0, "ok": True, "pitch": -3.0, "yaw": 20.0, "roll": 1.0}]}, open(tmp_path / "clip-x.pose.json", "w"))
    monkeypatch.setattr(PG, "_FACE3D_ON", False)
    p = PG.peg(tmp_path, "clip-x", 0)
    assert (p["pitch"], p["yaw"], p["roll"]) == (-3.0, 20.0, 1.0)              # off: the reader, byte for byte
    monkeypatch.setattr(PG, "_FACE3D_ON", True)
    p = PG.peg(tmp_path, "clip-x", 0)
    assert abs(p["pitch"] - 12.0) < 0.3 and abs(p["yaw"] - 25.0) < 0.3 and abs(p["roll"] - 3.0) < 0.3
    assert p["angles_from"].startswith("face3d")
    src = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
    assert 'PEG_FACE3D = _front3d_lib_line("HOUSE_PEG_FACE3D", "0")' in src and "PEG_FACE3D_DIGEST" in src
