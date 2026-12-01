"""The swivel's conversation look lasts the conversation (the User 2026-11-12: "swivel camera that BAU requires constant
facefinder ID mode during conversation ... It swinging to the door is for paused and or Secure mode conversations").

11-12 04:54:28: the look's 180 s cap (`session_cap`) sent the camera to the door mid-talk; his AUTH and session_held
went with it and every later turn was judged by voice alone. Now the look ends when the ear says the conversation
closed; only an ear that cannot be read falls back to the cap, counted from his last sign. Kill
CRISSA_SESSION_LOOK_HOLDS=0."""
from __future__ import annotations

import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "modules", "presence"))

from crissa_presence.service import PresenceService


class _FakeCam:
    mode = "dir"
    last_error = None

    def grab(self):
        return None

    def grab_buffer(self, **kw):
        return []


def _svc(monkeypatch, *, ear, started_ago=400.0):
    svc = PresenceService(camera=_FakeCam())
    calls = []
    monkeypatch.setattr(svc, "_visit_is_secure", lambda: False)
    monkeypatch.setattr(svc, "cam_renew", lambda owner: {"ok": True})
    monkeypatch.setattr(svc, "_ear_session_open", lambda: ear)
    monkeypatch.setattr(svc, "set_f2f", lambda on, **kw: calls.append((on, kw.get("reason"))) or {"ok": True})
    monkeypatch.setattr(svc, "_beam_rest", lambda: calls.append(("rest", None)))
    svc._f2f = True
    svc._f2f_looking = False
    svc._f2f_reason = "session_open"
    svc._f2f_since = time.time() - started_ago
    svc._last_user_voice = {}
    svc._face_auth_hold = {}
    svc._beam_speech_ts = None
    return svc, calls


def test_open_conversation_keeps_the_look_past_180_s(monkeypatch):
    svc, calls = _svc(monkeypatch, ear=True, started_ago=400.0)
    svc._beam_maybe_rest()
    assert calls == []


def test_closed_conversation_ends_the_look(monkeypatch):
    svc, calls = _svc(monkeypatch, ear=False, started_ago=5.0)
    svc._beam_maybe_rest()
    assert calls == [(False, "session_closed")]


def test_unreadable_ear_counts_the_cap_from_his_last_sign(monkeypatch):
    svc, calls = _svc(monkeypatch, ear=None, started_ago=400.0)
    svc._last_user_voice = {"match": True, "ts": time.time() - 10.0}
    svc._beam_maybe_rest()
    assert calls == []                      # he spoke 10 s ago: the look holds


def test_unreadable_ear_and_no_sign_for_the_cap_ends_it(monkeypatch):
    svc, calls = _svc(monkeypatch, ear=None, started_ago=400.0)
    svc._face_auth_hold = {svc._user_id(): {"ts": time.time() - 300.0}}
    svc._beam_maybe_rest()
    assert calls == [(False, "session_cap")]


def test_kill_switch_is_the_old_cap(monkeypatch):
    monkeypatch.setenv("CRISSA_SESSION_LOOK_HOLDS", "0")
    svc, calls = _svc(monkeypatch, ear=True, started_ago=400.0)
    svc._beam_maybe_rest()
    assert calls == [(False, "session_cap")]


def test_kill_switch_keeps_a_young_look(monkeypatch):
    monkeypatch.setenv("CRISSA_SESSION_LOOK_HOLDS", "0")
    svc, calls = _svc(monkeypatch, ear=True, started_ago=60.0)
    svc._beam_maybe_rest()
    assert calls == []


def test_ear_session_open_reads_health(monkeypatch):
    import io
    import json as _json
    import urllib.request

    svc = PresenceService(camera=_FakeCam())
    monkeypatch.setenv("RAIL_EAR_HEALTH_URL", "http://127.0.0.1:1/health")

    class _R(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(urllib.request, "urlopen", lambda url, timeout=0: _R(_json.dumps({"session_open": True}).encode()))
    assert svc._ear_session_open() is True
    svc._ear_session_cache = None

    def _boom(*a, **k):
        raise OSError("down")

    monkeypatch.setattr(urllib.request, "urlopen", _boom)
    assert svc._ear_session_open() is None
