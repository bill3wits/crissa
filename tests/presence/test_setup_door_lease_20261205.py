"""Setup's door step holds the camera for its whole length (12-05, his first hands on 25: 'door camera did not work in
init would not control yaw of camera'). Found from his camera.log 01:18 and the code: under Secure, presence's door
dwell (_visit_lamp_hold_door -> _ensure_door_aim(force=True)) released the face lock through camera_call.post, whose
/v1/pause {steal: true} STOLE Setup's named lease; return_door then homed the camera and the camera's own REST OFF
DOOR recovery undid every turn after it. Failing first."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.append(str(ROOT / "lib"))                        # after the package: lib/crissa_presence.py must not shadow it
sys.path.insert(0, str(ROOT / "modules" / "presence"))


@pytest.fixture
def g(monkeypatch):
    from crissa_presence import grabber
    monkeypatch.delenv("RAIL_CAMERA_LEASE_KEEP", raising=False)
    grabber.resume_watchdogs(force=True)
    with grabber._lease_lock:
        grabber._lease = None
    yield grabber
    with grabber._lease_lock:
        grabber._lease = None
    grabber.resume_watchdogs(force=True)


def test_a_steal_pause_never_takes_setups_door_lease(g):
    got = g.acquire_lease("setup-door", 600)
    assert got["ok"]
    out = g.pause_watchdogs("auth", 3, reason="/v1/facelock", steal=True)
    assert out.get("stole_lease") is None and out.get("kept_lease") == "setup-door"
    assert (g.lease_state() or {}).get("owner") == "setup-door"
    assert g._recover_rest_to_door() is None          # the camera's own recovery stands down while it is held


def test_another_owners_lease_is_still_stolen_by_auth(g):
    assert g.acquire_lease("room_sweep", 30)["ok"]
    assert g.pause_watchdogs("auth", 15, reason="ensure", steal=True).get("stole_lease") == "room_sweep"


def test_the_kill_switch_gives_back_the_old_steal(g, monkeypatch):
    monkeypatch.setenv("RAIL_CAMERA_LEASE_KEEP", "")
    assert g.acquire_lease("setup-door", 600)["ok"]
    assert g.pause_watchdogs("auth", 3, steal=True).get("stole_lease") == "setup-door"


class _Cam:
    mode = "http"
    last_error = None

    def grab(self):
        return None

    def grab_buffer(self, **kw):
        return []


def test_presence_does_not_home_the_camera_during_setups_door_step_even_forced(tmp_path, monkeypatch):
    from crissa_presence import ports as _ports
    from crissa_presence.service import PresenceService
    monkeypatch.delenv("RAIL_CAMERA_LEASE_KEEP", raising=False)
    monkeypatch.setattr(_ports, "camera_off", lambda: False)
    svc = PresenceService(camera=_Cam())
    calls = []
    monkeypatch.setattr(svc, "cam_holder", lambda: None)
    monkeypatch.setattr(svc, "_poll_grabber", lambda: {"ok": True, "at_door": False,
                                                       "lease": {"owner": "setup-door", "remaining_sec": 90.0}})
    monkeypatch.setattr(svc, "_grabber_post", lambda url, body, timeout=0: calls.append(url) or {"ok": True})
    out = svc._ensure_door_aim(release_facelock=True, force=True)
    assert out.get("skipped") == "setup-door" and calls == []
    # another owner's lease does not stop a forced door rest (Secure outranks a look: Law 2)
    monkeypatch.setattr(svc, "_poll_grabber", lambda: {"ok": True, "at_door": False,
                                                       "lease": {"owner": "room_sweep", "remaining_sec": 9.0}})
    svc._ensure_door_aim(release_facelock=True, force=True)
    assert calls


def test_setup_renews_its_lease_on_every_turn(monkeypatch):
    import crissa_init as zi
    sent = []
    monkeypatch.setattr(zi, "_camera_call", lambda path, body=None, timeout=6.0: sent.append((path, dict(body or {})))
                        or {"ok": True, "pan": 0, "lease_id": "L1"})
    monkeypatch.setattr(zi, "door_aim_clamp_on", lambda: False)

    class IO:
        m = {"state": "aim", "aim": {"lease_id": "L1", "tilt": 0, "deg": 0.0}}

        def get(self):
            return dict(self.m)

        def put(self, **kw):
            self.m.update(kw)
    zi._door_aim_to(IO(), IO.m, 15.0)
    leases = [b for p, b in sent if p == "/lease"]
    assert leases and leases[0].get("lease_id") == "L1" and leases[0].get("owner") == "setup-door"


# (u) 12-05 (his test 10:4x: Setup's face step lost the camera while presence logged "[cam-token] - -> register"): the
# multi-stop face look's own clean-up posted /v1/return_door with force DIRECTLY, past the holders _ensure_door_aim
# spares (register, the joystick) and Setup's kept lease. Both roads now ask _door_rest_held() first. Failing first.
def _svc(monkeypatch, holder=None, lease_owner=""):
    from crissa_presence import ports as _ports
    from crissa_presence.service import PresenceService
    monkeypatch.delenv("RAIL_CAMERA_LEASE_KEEP", raising=False)
    monkeypatch.setattr(_ports, "camera_off", lambda: False)
    svc = PresenceService(camera=_Cam())
    monkeypatch.setattr(svc, "cam_holder", lambda: holder)
    monkeypatch.setattr(svc, "_poll_grabber", lambda: {"ok": True, "lease": ({"owner": lease_owner} if lease_owner else None)})
    return svc


def test_the_door_rest_names_who_holds_the_camera(monkeypatch):
    from crissa_presence import camera_token as ct
    monkeypatch.setattr(ct, "register_on", lambda: True)
    assert _svc(monkeypatch, holder="register")._door_rest_held() == "register"
    assert _svc(monkeypatch, lease_owner="setup-door")._door_rest_held() == "setup-door"
    assert _svc(monkeypatch, holder="user_joystick")._door_rest_held() == "user_joystick"
    assert _svc(monkeypatch, holder="look_around", lease_owner="room_sweep")._door_rest_held() == ""


def test_the_multi_stop_look_asks_before_its_direct_return_door():
    src = (ROOT / "modules" / "presence" / "crissa_presence" / "service.py").read_text()
    i = src.index("# Always force door home twice so we never rest looking at the desk.")
    block = src[i:i + 1400]
    assert "_door_rest_held()" in block and block.index("_door_rest_held()") < block.index('"/v1/return_door"')
