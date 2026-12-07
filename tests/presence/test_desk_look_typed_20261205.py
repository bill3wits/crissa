"""Fault (v), 12-05 10:40 on his kit: the typed hunt's desk look left no verdict of its own in the log (the only sims
were the door-buffer tick's), and the bridge's 10 s cap ran out while the camera went home. The look prints its sim,
threshold, face count and names on a hit and a miss; a typed hunt answers before the camera's trip home, and the camera
still goes home (logged)."""
from __future__ import annotations

import os
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.dirname(__file__))

from test_auth_from_guest import _svc  # noqa: E402


def _rig(monkeypatch, svc, sim, home_delay=0.0, homes=None):
    monkeypatch.setattr(svc, "_match_user_in_jpegs", lambda *a, **k: sim)
    monkeypatch.setattr(svc, "_identify_all_in_jpegs",
                        lambda *a, **k: {"unmatched": [], "names": {"user": sim}, "n_faces": 1})

    def home(**k):
        time.sleep(home_delay)
        if homes is not None:
            homes.append(time.time())
        return {"ok": True}
    monkeypatch.setattr(svc, "_ensure_door_aim", home)
    monkeypatch.setattr("crissa_presence.seat_shot.shot_at",
                        lambda *a, **k: {"ok": True, "aim_ok": True, "frames": [b"\xff\xd8"], "home": {}})


def test_the_desk_look_prints_its_own_sim_on_a_miss_and_a_hit(tmp_path, monkeypatch, capsys):
    svc = _svc(tmp_path, monkeypatch)
    _rig(monkeypatch, svc, 0.581)
    out = svc._desk_look_once("user", force=True, owner="visit_lamp_click")
    assert out.get("found") is not True
    _rig(monkeypatch, svc, 0.712)
    svc._ensure_auth_pan_ts = 0
    out = svc._desk_look_once("user", force=True, owner="visit_lamp_click")
    assert out.get("found") is True
    log = capsys.readouterr().out
    assert "desk look sim=0.581 thr=0.60 faces=1" in log and "found=False" in log
    assert "desk look sim=0.712" in log and "found=True" in log


def test_a_typed_hunt_answers_before_the_camera_is_home_and_the_camera_still_goes_home(tmp_path, monkeypatch, capsys):
    svc = _svc(tmp_path, monkeypatch)
    homes: list = []
    _rig(monkeypatch, svc, 0.581, home_delay=1.5, homes=homes)
    t0 = time.time()
    out = svc._desk_look_once("user", force=True, owner="typed", home_async=True)
    assert time.time() - t0 < 1.0 and out.get("home_async") is True
    deadline = time.time() + 4
    while not homes and time.time() < deadline:
        time.sleep(0.05)
    assert homes, "the camera never went home"
    time.sleep(0.1)
    assert "home after the answer returned_door=True" in capsys.readouterr().out


def test_home_async_off_waits_for_home(tmp_path, monkeypatch):
    svc = _svc(tmp_path, monkeypatch)
    monkeypatch.setenv("RAIL_DESK_HOME_ASYNC", "0")
    _rig(monkeypatch, svc, 0.581, home_delay=0.8)
    t0 = time.time()
    out = svc._desk_look_once("user", force=True, owner="typed", home_async=True)
    assert time.time() - t0 >= 0.7 and not out.get("home_async")


def test_only_the_typed_turn_reason_answers_early():
    src = open(os.path.join(os.path.dirname(__file__), "..", "..", "modules/presence/crissa_presence/service.py")).read()
    assert 'home_async=str(reason or "") == "typed_turn"' in src


def test_shot_at_home_later_hands_back_the_trip_home_and_runs_it_once(monkeypatch):
    """(a), 12-05: the seat shot's own go-home waits for the caller; an ordinary call still goes home itself."""
    from crissa_presence import room_sweep as rs, seat_shot as ss
    calls = []

    def post(path, body=None, timeout=0):
        calls.append(path)
        return {"ok": True, "lease_id": "L1"} if path == "/v1/lease" else {"ok": True}
    monkeypatch.setattr(rs, "_post", post)
    monkeypatch.setattr(rs, "_snapshot", lambda: b"\xff\xd8")
    monkeypatch.setattr(ss, "_picture", lambda rs_: None)
    monkeypatch.setattr(ss, "SETTLE_SEC", 0.0)
    monkeypatch.setattr(ss.time, "sleep", lambda s: None)
    out = ss.shot_at(0, 0, owner="typed", engage=0.0, n=2, home_later=True)
    assert len(out["frames"]) == 2 and "/v1/return_door" not in calls and "/v1/lease/release" not in calls
    assert set(out["t"]) >= {"lease", "aim", "settle", "engaged", "frame1", "frame2"}
    out["finish"]()
    out["finish"]()
    assert calls.count("/v1/return_door") == 1 and calls.count("/v1/lease/release") == 1 and out["lease_released"]
    calls.clear()
    plain = ss.shot_at(0, 0, owner="x", engage=0.0, n=2)
    assert "finish" not in plain and calls.count("/v1/return_door") == 1


def test_the_typed_look_answers_before_the_seat_shot_goes_home(tmp_path, monkeypatch, capsys):
    svc = _svc(tmp_path, monkeypatch)
    _rig(monkeypatch, svc, 0.581)
    order = []

    def shot(*a, **k):
        assert k.get("home_later") is True
        return {"ok": True, "aim_ok": True, "frames": [b"\xff\xd8", b"\xff\xd8"], "home": {}, "t": {"lease": 0.1},
                "finish": lambda: (time.sleep(0.6), order.append("home"))}
    monkeypatch.setattr("crissa_presence.seat_shot.shot_at", shot)
    t0 = time.time()
    out = svc._desk_look_once("user", force=True, owner="typed", home_async=True)
    order.append("answer")
    assert time.time() - t0 < 0.5 and out["steps"] == {"lease": 0.1}
    deadline = time.time() + 3
    while "home" not in order and time.time() < deadline:
        time.sleep(0.05)
    assert order == ["answer", "home"]
    log = capsys.readouterr().out
    assert "steps={'lease': 0.1}" in log and "per_frame=" in log


def test_an_ordinary_desk_look_keeps_shot_at_going_home_itself(tmp_path, monkeypatch):
    svc = _svc(tmp_path, monkeypatch)
    _rig(monkeypatch, svc, 0.581)
    seen = {}

    def shot(*a, **k):
        seen.update(k)
        return {"ok": True, "aim_ok": True, "frames": [b"\xff\xd8"], "home": {"home": True}}
    monkeypatch.setattr("crissa_presence.seat_shot.shot_at", shot)
    svc._desk_look_once("user", force=True, owner="visit_lamp_click")
    assert "home_later" not in seen
