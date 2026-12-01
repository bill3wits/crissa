"""(builder S for foreman ff, 2026-11-29) house-speak's side of the long-reading cure for build 23:
  R1  with HOUSE_FLASHHEAD_SIZED_HOLD=1 the first feed of a prepared piece carries est_s (characters / 16.5);
  S4  HOUSE_SPEAK_STALL_POST=1: a piece the service says will be held HOUSE_SPEAK_STALL_MIN_S (1.2 s) or more before air
      (/line/state hold_wait_s) asks the player ONCE: POST /v1/stall {"need_s", "line"}. With "lands_at" her sound is not
      released before it (ceiling: the call + need_s + 4 s) and the piece's start is moved onto her listening plate
      (/line/recue: frame 0 of the loop at lands_at); its first chunk is pinned while the player is asked; a piece whose
      start is fixed already is not stalled; any error is logged and ignored; off = today.
A fake player and a fake service; no port is opened."""
from __future__ import annotations

import importlib.util
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_s = importlib.util.spec_from_file_location("house_speak_stall_post", ROOT / "scripts" / "house-speak.py")
hs = importlib.util.module_from_spec(_s)
_s.loader.exec_module(hs)

LOOP = {"key": "listen-screen", "frame": 37, "at": 0.0, "fps": 24.0, "frames": 240}


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    hs._LINE.clear()
    monkeypatch.setitem(hs._WALL, "d", {"flashhead": {"loop": dict(LOOP)}})
    monkeypatch.setenv("HOUSE_SPEAK_STALL_POST", "1")
    monkeypatch.delenv("HOUSE_SPEAK_STALL_MIN_S", raising=False)
    yield
    hs._LINE.clear()


def _prep(drawn_at=2.0, hold_wait=3.0, recuable=True):
    """A held piece: shown 0 and a hold until drawn_at, then one chunk shown and no hold. recue() answers like the service."""
    t = {"now": 0.0}
    calls = []
    ns = types.SimpleNamespace(line="r1-0-p4", refused="", retry=lambda: False, declined="", full_chunks=None)

    def state(_path):
        if t["now"] < drawn_at:
            return {"line": ns.line, "in_hand": True, "sound_s": 40.0, "lead_chunks": 0, "shown_drawn_s": 0.0,
                    "hold_s": 2.8, "hold_n": 2, "hold_wait_s": hold_wait}
        return {"line": ns.line, "in_hand": True, "sound_s": 40.0, "lead_chunks": 0, "shown_drawn_s": 3.36}

    def recue(body):
        calls.append(dict(body))
        if body.get("pin"):
            return {"ok": True, "recuable": recuable, "pinned": recuable,
                    **({} if recuable else {"why": "its first chunk is drawn: its start is fixed"})}
        if body.get("loop_clock"):
            return {"ok": True, "recued": True, "anchor": "ro000"}
        return {"ok": True, "recuable": True, "unpinned": True}
    ns._get = state
    ns.recue = recue
    ns.shown_s = lambda: hs._Prepared.shown_s(ns)
    return ns, t, calls


def _wait(ns, t):
    return hs._wait_drawn(ns, cap_s=3.0, chunk_s=1.12, busy=lambda: 0, clock=lambda: t["now"],
                          sleep=lambda dt: t.__setitem__("now", t["now"] + dt))


def _player(monkeypatch, answer):
    posts = []

    def post(body):
        posts.append(dict(body))
        if isinstance(answer, Exception):
            raise answer
        return answer
    monkeypatch.setattr(hs, "_stall_post", post)
    return posts


def test_a_held_piece_asks_once_and_waits_for_the_stall_to_land_on_the_plate(monkeypatch):
    posts = _player(monkeypatch, {"ok": True, "played": "stall-a", "lands_at": 4.5, "why": "played"})
    ns, t, calls = _prep()
    waited = _wait(ns, t)
    assert posts == [{"need_s": 3.0, "line": "r1-0-p4"}]                 # once, with the line's name
    assert waited == pytest.approx(4.5, abs=0.05)                        # drawn at 2.0, released at lands_at
    assert calls[0] == {"pin": True}
    moved = [c for c in calls if c.get("loop_clock")]
    assert len(moved) == 1 and moved[0]["loop_clock"]["frame"] == 0 and moved[0]["loop_clock"]["at"] == 4.5
    assert moved[0]["loop_clock"]["key"] == "listen-screen" and moved[0]["loop_clock"]["frames"] == 240
    exp = 4.5 + hs.LEAD_SILENCE_MS / 1000.0 + hs.MOUTH_LATENCY_MS / 1000.0 - hs.sheet_lead_s()
    assert moved[0]["expected_t0"] == pytest.approx(exp, abs=1e-3)
    assert hs._LINE["stall_played"] == "stall-a" and hs._LINE["stall_recued"] is True
    assert "stall" in hs._LINE["drawn_wait_why"]


def test_a_late_landing_is_capped_at_the_call_plus_need_plus_four(monkeypatch):
    _player(monkeypatch, {"ok": True, "played": "stall-a", "lands_at": 60.0})
    ns, t, _ = _prep()
    waited = _wait(ns, t)
    assert waited == pytest.approx(0.0 + 3.0 + 4.0, abs=0.05)
    assert hs._LINE["stall_floor"] == pytest.approx(7.0)


def test_no_landing_means_released_as_drawn_and_the_pin_is_lifted(monkeypatch):
    posts = _player(monkeypatch, {"ok": True, "played": None, "lands_at": None, "why": "no stall clip here"})
    ns, t, calls = _prep()
    waited = _wait(ns, t)
    assert len(posts) == 1 and waited == pytest.approx(2.0, abs=0.05)
    assert calls[-1] == {"unpin": True} and not [c for c in calls if c.get("loop_clock")]


def test_a_piece_whose_start_is_fixed_is_not_stalled(monkeypatch):
    posts = _player(monkeypatch, {"ok": True, "played": "stall-a", "lands_at": 4.5})
    ns, t, _ = _prep(recuable=False)
    waited = _wait(ns, t)
    assert posts == [] and waited == pytest.approx(2.0, abs=0.05)
    assert "start is fixed" in hs._LINE["stall_skipped"]


def test_a_short_wait_asks_nothing(monkeypatch):
    posts = _player(monkeypatch, {"ok": True, "played": "stall-a", "lands_at": 4.5})
    ns, t, calls = _prep(hold_wait=0.8)
    _wait(ns, t)
    assert posts == [] and calls == []


def test_a_player_error_is_logged_and_ignored(monkeypatch):
    _player(monkeypatch, OSError("connection refused"))
    ns, t, calls = _prep()
    waited = _wait(ns, t)
    assert waited == pytest.approx(2.0, abs=0.05) and "OSError" in hs._LINE["stall_failed"]
    assert calls[-1] == {"unpin": True}


def test_off_is_today(monkeypatch):
    monkeypatch.setenv("HOUSE_SPEAK_STALL_POST", "0")
    posts = _player(monkeypatch, {"ok": True, "played": "stall-a", "lands_at": 4.5})
    ns, t, calls = _prep()
    waited = _wait(ns, t)
    assert posts == [] and calls == [] and waited == pytest.approx(2.0, abs=0.05)
    assert not [k for k in hs._LINE if k.startswith("stall")]


def test_the_stall_goes_to_the_player_at_the_mouth_sheets_base(monkeypatch):
    monkeypatch.setattr(hs, "MOUTH_URL", "http://127.0.0.1:9999/v1/mouth")
    assert hs.stall_url() == "http://127.0.0.1:9999/v1/stall"


def test_the_first_feed_carries_est_s_only_with_the_sized_hold(monkeypatch):
    monkeypatch.setenv("HOUSE_FLASHHEAD_URL", "http://127.0.0.1:9")
    monkeypatch.setitem(hs._FLASHHEAD, "ready", True)
    monkeypatch.setattr(hs, "loop_start_fields", lambda now=None: {})
    text = "x" * 330
    monkeypatch.setenv("HOUSE_FLASHHEAD_SIZED_HOLD", "1")
    assert hs._prepared_for(24000, text).extra == {"est_s": 20.0}
    monkeypatch.setenv("HOUSE_FLASHHEAD_SIZED_HOLD", "0")
    assert hs._prepared_for(24000, text).extra == {}
