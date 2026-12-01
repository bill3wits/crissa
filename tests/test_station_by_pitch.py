"""HOUSE_STATION_BY_PITCH (house-rails-opus 2026-11-16): a clip whose desk row came only from its hub's NAME takes its row from its own
median pitch; off = station_of byte for byte. MOUTH-JAW-PINS §8 compound angle."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import mouth_playlist as MP  # noqa: E402

ROW = {"file": "clip-v2r-fl-settle-room-1.mp4", "role": "flourish", "start": "down", "end": "down"}


def _pose(d: Path, stem: str, pitch: float, n: int = 60, yaw: float = 2.0):
    (d / (stem + ".pose.json")).write_text(json.dumps({"frames": [{"i": i, "ok": True, "pitch": pitch, "yaw": yaw} for i in range(n)]}))


def _tilt(d: Path, stem: str, pitch: float, n: int = 60):
    (d / (stem + ".tilt.json")).write_text(json.dumps({"pitch": [pitch] * n}))


def test_off_is_station_of(tmp_path, monkeypatch):
    monkeypatch.delenv("HOUSE_STATION_BY_PITCH", raising=False)
    _pose(tmp_path, "clip-v2r-fl-settle-room-1", -12.5)
    assert MP.station_by_own_pitch(ROW, ROW["file"], tmp_path) == (MP.station_of(ROW, ROW["file"]), "")
    assert MP.station_of(ROW, ROW["file"]) == "desk"


def test_hub_name_desk_upright_is_forward(tmp_path, monkeypatch):
    monkeypatch.setenv("HOUSE_STATION_BY_PITCH", "1")
    monkeypatch.delenv("HOUSE_POSE_FOLD_OUT", raising=False)
    _pose(tmp_path, "clip-v2r-fl-settle-room-1", -12.5)
    st, why = MP.station_by_own_pitch(ROW, ROW["file"], tmp_path)
    assert st == "forward" and "-12.5" in why


def test_library_line_arms_it(tmp_path, monkeypatch):
    monkeypatch.delenv("HOUSE_STATION_BY_PITCH", raising=False)
    (tmp_path / "turn-fill.env").write_text("HOUSE_STATION_BY_PITCH=1\nHOUSE_POSE_FOLD_OUT=-13\n")
    _pose(tmp_path, "clip-v2r-fl-settle-room-1", -12.5)
    assert MP.station_by_own_pitch(ROW, ROW["file"], tmp_path)[0] == "forward"
    _pose(tmp_path, "clip-v2r-fl-settle-room-1", -14.0)
    assert MP.station_by_own_pitch(ROW, ROW["file"], tmp_path)[0] == "desk"


def test_down_by_its_own_pitch_stays_down(tmp_path, monkeypatch):
    monkeypatch.setenv("HOUSE_STATION_BY_PITCH", "1")
    _pose(tmp_path, "clip-v2r-fl-settle-room-1", -27.9)
    assert MP.station_by_own_pitch(ROW, ROW["file"], tmp_path) == ("desk", "")


def test_pose_class_and_telling_name_stand(tmp_path, monkeypatch):
    monkeypatch.setenv("HOUSE_STATION_BY_PITCH", "1")
    _pose(tmp_path, "clip-v2-work-a", -12.0)
    work = {"file": "clip-v2-work-a.mp4", "role": "loop", "start": "down", "end": "down"}
    assert MP.station_by_own_pitch(work, work["file"], tmp_path) == ("desk", "")      # "-work" names the desk: his word owed
    _pose(tmp_path, "clip-v2r-down-words-1", -12.0)
    take = {"file": "clip-v2r-down-words-1.mp4", "role": "oneshot", "pose_class": "down"}
    assert MP.station_by_own_pitch(take, take["file"], tmp_path) == ("desk", "")


def test_tilt_fallback_and_too_few_frames(tmp_path, monkeypatch):
    monkeypatch.setenv("HOUSE_STATION_BY_PITCH", "1")
    monkeypatch.delenv("HOUSE_PITCH_FOLD_OUT", raising=False)
    _tilt(tmp_path, "clip-v2r-fl-settle-room-1", -2.3)
    st, why = MP.station_by_own_pitch(ROW, ROW["file"], tmp_path)
    assert st == "forward" and "tilt" in why
    _tilt(tmp_path, "clip-v2r-fl-settle-room-1", -2.3, n=5)
    assert MP.station_by_own_pitch(ROW, ROW["file"], tmp_path) == ("desk", "")


def test_turned_frames_do_not_vote(tmp_path, monkeypatch):
    monkeypatch.setenv("HOUSE_STATION_BY_PITCH", "1")
    d = tmp_path
    fr = [{"i": i, "ok": True, "pitch": -12.5, "yaw": 1.0} for i in range(30)] + \
         [{"i": 30 + i, "ok": True, "pitch": -30.0, "yaw": 50.0} for i in range(90)]
    (d / "clip-v2r-fl-settle-room-1.pose.json").write_text(json.dumps({"frames": fr}))
    assert MP.station_by_own_pitch(ROW, ROW["file"], d)[0] == "forward"
