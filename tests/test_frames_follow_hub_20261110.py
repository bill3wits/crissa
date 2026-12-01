"""Down rows (2026-11-10): a loop's frames follow its hub station; the installer re-syncs them (DARK: HOUSE_FRAMES_STATION=1 arms)."""
import importlib, json, os, subprocess, sys
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import mouth_playlist as M


@pytest.fixture(autouse=True)
def _armed(monkeypatch):
    monkeypatch.setattr(M, "FRAMES_STATION", True)


def _pl(frame_bin, bins=("desk/0", "forward/0")):
    return {"schema": M.SCHEMA, "bins": list(bins), "index": {b + "/EE": ["t/%s.png" % b.split("/")[0]] for b in bins},
            "frames": [{"i": i, "pitch": -5.0, "yaw": 0.0, "pitch_bin": frame_bin, "yaw_bin": "0", "open": 0.1 * (i % 3 + 1)} for i in range(6)], "n": 6}


HEAD = [{"pose": [-12.0, 0.0], "open": 0.2 + 0.1 * (i % 3), "s": 1} for i in range(6)]
ROW = {"pose_class": "down", "file": "clip-x.mp4"}


def test_hub_not_first_bin():
    pl = _pl("forward", bins=("forward/0", "desk/0"))
    assert M.playlist_station(pl, ROW, "clip-x.mp4") == "desk"


def test_mislabelled_frames_are_stale_and_sync_fixes_them():
    pl = _pl("forward")
    st = M.playlist_station(pl, ROW, "clip-x.mp4")
    why = M.frames_stale(pl, 6, st)
    assert "forward x6" in why and "desk" in why
    assert M.sync_frames(pl, HEAD, 6, st, why=why)
    assert {r["pitch_bin"] for r in pl["frames"]} == {"desk"}
    assert M.frames_stale(pl, 6, st) == ""                      # idempotent
    assert set(pl["index"]) == {"desk/0/EE", "forward/0/EE"}    # the index (his eye) untouched


def test_profile_frames_and_missing_bin_are_not_stale():
    pl = _pl("desk"); pl["frames"][0]["pitch_bin"] = "profile"
    assert M.frames_stale(pl, 6, "desk") == ""
    assert M.frames_stale(_pl("forward", bins=("forward/0",)), 6, "desk") == ""   # no desk bin: nothing to follow
    assert M.frames_stale(_pl("forward"), 6, "") == ""                            # no station given = old test


def test_dark_by_default(monkeypatch):
    monkeypatch.setattr(M, "FRAMES_STATION", False)
    assert M.frames_stale(_pl("forward"), 6, "desk") == ""
    assert M.playlist_station(_pl("forward", bins=("forward/0", "desk/0")), ROW, "clip-x.mp4") == "forward"   # old first-bin station


def test_env_default_is_off():
    r = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0,%r); import mouth_playlist as M; print(M.FRAMES_STATION)" % str(ROOT / "lib")],
                       env={k: v for k, v in os.environ.items() if k != "HOUSE_FRAMES_STATION"}, capture_output=True, text=True)
    assert r.stdout.strip() == "False"


def test_installer_resyncs_a_fresh_library(tmp_path):
    """Fresh-library: scroll-like loop (hub down, forward-labelled frames, a desk bin holding the picks) -> install -> every frame resolves to the desk tile."""
    pose = tmp_path / "pose"; (pose / "visemes" / "phoneme-map" / "tiles").mkdir(parents=True)
    pl = _pl("forward")
    (pose / "clip-x.playlist.json").write_text(json.dumps(pl))
    (pose / "clip-x.head.json").write_text(json.dumps({"frames": HEAD}))
    (pose / "inventory.json").write_text(json.dumps({"clips": {"x": {"file": "clip-x.mp4", "element": True, "role": "loop", "pose_class": "down"}}}))
    (pose / "visemes" / "picks").mkdir(parents=True)
    (pose / "visemes" / "phoneme-map" / "map.json").write_text(json.dumps({"clips": {}}))
    (pose / "visemes" / "picks" / "map-best-x.json").write_text(json.dumps({"clips": [], "map": {}, "pose": {}, "library": "x"}))
    env = dict(os.environ, HOUSE_POSE_DIR=str(pose), HOUSE_FRAMES_STATION="1")
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "pose-install-picks.py"), "--pose-dir", str(pose), "--picks", "all", "--cores", "x"], env=env, capture_output=True, text=True)
    out = json.loads((pose / "clip-x.playlist.json").read_text())
    assert "frames re-synced" in r.stdout, r.stdout + r.stderr
    assert {f["pitch_bin"] for f in out["frames"]} == {"desk"}
    assert out["index"] == pl["index"]                           # his eye untouched
