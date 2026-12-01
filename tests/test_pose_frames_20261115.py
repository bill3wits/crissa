"""Per-frame pose from the mesh sidecars (house-rails-20, 2026-11-15): numbers on the gate's scale; the fold reads them only under HOUSE_POSE_PER_FRAME."""
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))
import front3d as F  # noqa: E402
import pose_frames as PF  # noqa: E402


def _rot_x(deg):
    t = math.radians(deg)
    return np.array([[1, 0, 0], [0, math.cos(t), -math.sin(t)], [0, math.sin(t), math.cos(t)]])


def test_build_recovers_the_pitch_on_the_gate_scale():
    rng = np.random.default_rng(1)
    S = rng.normal(0, 40, (478, 3))
    ref_mm = {"pitch": -8.8, "yaw": 1.1, "roll": 1.4}
    mesh = [S.copy(), (_rot_x(-6.0) @ S.T).T + np.array([5.0, 7.0, 0.0]), None]
    out = PF.build(mesh, S, ref_mm, F.UPPER)
    assert out[0]["ok"] and abs(out[0]["pitch"] - (-8.8)) < 0.05               # the reference frame reads its own mobile_measure pitch
    assert abs((out[1]["pitch"] - out[0]["pitch"]) - (-6.0)) < 0.2 or abs((out[1]["pitch"] - out[0]["pitch"]) - 6.0) < 0.2    # a 6 deg rotation about x moves pitch 6 deg
    assert out[2] == {"i": 2, "ok": False}


def test_write_and_load_roundtrip_and_absent(tmp_path):
    fr = [{"i": 0, "ok": True, "pitch": -12.5, "yaw": 0.0, "roll": 0.0}, {"i": 1, "ok": False}]
    PF.write(tmp_path, "clip-x", fr, {"take": "t", "frame": 1, "mm": {}})
    assert PF.load(tmp_path, "clip-x") == [-12.5, None]
    assert PF.load(tmp_path, "clip-none") == []


def test_conductor_hook_is_dark_and_keeps_todays_source_when_off():
    s = (ROOT / "scripts" / "house-conductor.py").read_text()
    assert '_front3d_lib_line("HOUSE_POSE_PER_FRAME", "0")' in s
    assert "if POSE_PER_FRAME:" in s and "_pose_v is not None" in s
    i = s.index("_now_f = pitch_fold(_was, _pose_v, POSE_FOLD_IN, POSE_FOLD_OUT)")
    assert "elif _mv is not None:" in s[i:i + 220]                              # the old sources follow, unchanged


def test_intake_writes_pose_only_when_asked_and_script_reads_its_saved_reference():
    s = (ROOT / "lib" / "pose_intake.py").read_text()
    assert 'HOUSE_INTAKE_POSE", "0"' in s and '"pose-frames.py"' in s
    t = (ROOT / "scripts" / "pose-frames.py").read_text()
    assert "pose-reference.json" in t and "--write-ref" in t


def test_auto_reference_is_in_the_script_and_intake_asks_for_it():
    t = (ROOT / "scripts" / "pose-frames.py").read_text()
    assert "def auto_reference(" in t and "--auto-ref" in t and "calibrated_on" in t
    assert '"--auto-ref", "--measure", "--only"' in (ROOT / "lib" / "pose_intake.py").read_text()
    assert "def measure_take(" in t and "--measure" in t


def test_build_take_per_take_offset_and_turned_frames():
    rng = np.random.default_rng(2)
    S = rng.normal(0, 40, (478, 3))
    ref_mm = {"pitch": -8.0, "yaw": 0.0, "roll": 0.0}
    t = math.radians(60.0)
    Ry = np.array([[math.cos(t), 0, math.sin(t)], [0, 1, 0], [-math.sin(t), 0, math.cos(t)]])      # a ~60 deg turn
    mesh = [(_rot_x(-3.0 * (i % 5)) @ S.T).T for i in range(40)] + [(Ry @ S.T).T]
    base = PF.build(mesh, S, ref_mm, F.UPPER)
    gate = [{"i": f["i"], "pitch": f["pitch"] + 2.0, "yaw": f["yaw"]} for f in base[:40] if f.get("ok")] + [{"i": 40, "pitch": -30.0, "yaw": 60.0}]
    frames, calib = PF.build_take(mesh, S, ref_mm, F.UPPER, gate)
    assert calib["source"] == "gate rows" and abs(calib["offset"] - 2.0) < 0.05       # the take's own gate rows set the offset
    assert abs(frames[3]["pitch"] - (base[3]["pitch"] + 2.0)) < 0.05
    assert frames[40].get("src") == "gate" and frames[40]["pitch"] == -30.0              # a turned frame takes the gate's pitch
    frames2, calib2 = PF.build_take(mesh, S, ref_mm, F.UPPER, None)
    assert calib2["source"] == "reference" and frames2[40] == {"i": 40, "ok": False, "why": "turned"}   # no gate rows: a turned frame has no number
