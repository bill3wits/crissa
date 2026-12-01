"""(builder S for foreman ff, 2026-11-29) Candidate B's round 2 on a real player (scratch logs):
  1. r65828-1-p2, 10:33: the stored-notice road's PLAN timed out on house-speak's side, but the player HAD reserved
     v2-stall-smile; the off-air road then planned again, was refused "a stall is reserved (v2-stall-smile) for 5.3 s
     more", posted a plain stall, was refused the same, and gave up. A plan answered "a stall is reserved (<key>)" now
     counts as granted with that key, and the reserved pick is PLAYED.
  2. 10:36:04: a 2.24 s wait became 4.63 s (the clip with its fade). A planned stall plays only when its lands_in_s is at
     most the wait + HOUSE_SPEAK_STALL_OVERRUN_S (1.0); with the redraw the wait compared is the redrawn one.
A fake player speaks B1's plan / play; no port."""
from __future__ import annotations

import importlib.util
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_s = importlib.util.spec_from_file_location("house_speak_stall_rules", ROOT / "scripts" / "house-speak.py")
hs = importlib.util.module_from_spec(_s)
_s.loader.exec_module(hs)


@pytest.fixture(autouse=True)
def env(monkeypatch):
    hs._LINE.clear()
    monkeypatch.setitem(hs._WALL, "d", {"flashhead": {"loop": {"key": "listen-screen", "frame": 3, "at": 0.0, "fps": 24.0,
                                                               "frames": 240}}})
    for k, v in (("HOUSE_SPEAK_STALL_POST", "1"), ("HOUSE_SPEAK_STALL_OFF_AIR", "1"), ("HOUSE_SPEAK_STORED_NOTICE", "0"),
                 ("HOUSE_SPEAK_STALL_SOUND", "0"), ("HOUSE_FLASHHEAD_STALL_REDRAW", "0")):
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("HOUSE_SPEAK_STALL_OVERRUN_S", raising=False)
    yield
    hs._LINE.clear()


class Case:
    def __init__(self, monkeypatch, need, lands_in=4.63, reserved_before=None, redraw=False, hold_n=3, per=1.2):
        self.t, self.posts = {"now": 0.0}, []
        self.reserved = reserved_before                     # a plan the player granted but house-speak never heard
        self.lands_in = lands_in
        t = self.t
        ns = types.SimpleNamespace(line="r65828-1-p2", refused="", retry=lambda: False, declined="", full_chunks=None)

        def state(_p):
            if t["now"] < need:
                return {"line": ns.line, "in_hand": True, "sound_s": 40.0, "lead_chunks": 0, "shown_drawn_s": 0.0,
                        "hold_s": 4.2, "hold_n": hold_n, "hold_per_s": per, "hold_wait_s": round(max(0.0, need - t["now"]), 3)}
            return {"line": ns.line, "in_hand": True, "sound_s": 40.0, "lead_chunks": 0, "shown_drawn_s": 4.48}
        ns._get = state
        ns.recue = lambda body: ({"ok": True, "recuable": True, **({"redraw": True} if redraw and body.get("redraw") else {})}
                                 if body.get("pin") else {"ok": True, "recued": True} if body.get("loop_clock") else {"ok": True})
        ns.shown_s = lambda: hs._Prepared.shown_s(ns)
        self.prep = ns
        monkeypatch.setattr(hs, "_stall_post", self.player)

    def player(self, body):
        self.posts.append(dict(body))
        op = body.get("op") or "plain"
        if op == "plan":
            if self.reserved:
                return {"ok": False, "pick": None, "why": "a stall is reserved (%s) for 5.3 s more" % self.reserved}
            self.reserved = "v2-stall-smile"
            return {"ok": True, "pick": self.reserved, "frames": 99, "fps": 24, "lands_in_s": self.lands_in}
        if op == "play" and body.get("pick") == self.reserved:
            return {"ok": True, "played": self.reserved, "lands_at": self.t["now"] + self.lands_in}
        return {"ok": True, "played": None, "lands_at": None, "why": "a stall is reserved (%s) for 5.3 s more" % self.reserved}

    def wait(self):
        t = self.t
        return hs._wait_drawn(self.prep, cap_s=3.0, chunk_s=1.12, busy=lambda: 0, clock=lambda: t["now"],
                              sleep=lambda dt: t.__setitem__("now", t["now"] + dt))


def test_1_a_plan_lost_on_our_side_is_played_by_its_reserved_key(monkeypatch):
    c = Case(monkeypatch, need=4.48, reserved_before="v2-stall-smile")
    c.wait()
    assert [p.get("op") for p in c.posts if p.get("op") in ("plan", "play")] == ["plan", "play"]
    assert hs._LINE["stall_played"] == "v2-stall-smile" and hs._LINE["stall_plan_reserved_before"] == "v2-stall-smile"
    assert not [p for p in c.posts if "need_s" in p and "op" not in p]                 # never a plain ask on top


def test_2_round3_a_2_24_s_hold_that_needs_the_redraw_is_a_plain_pause(monkeypatch):
    # r69905-1-p2: a 2.24 s hold became a 5.55 s pause with the stall and its redraw
    monkeypatch.setenv("HOUSE_FLASHHEAD_STALL_REDRAW", "1")
    c = Case(monkeypatch, need=2.24, lands_in=4.625, redraw=True, hold_n=3, per=1.12)
    waited = c.wait()
    assert not [p for p in c.posts if p.get("op") == "play"]
    assert hs._LINE["stall_total_pred_s"] == pytest.approx(5.6) and hs._LINE["stall_plain_wait_s"] == 2.24
    assert "longer than the plain wait (2.2 s) by more than 2.5 s" in hs._LINE["stall_skipped"]
    assert waited == pytest.approx(2.24, abs=0.06)


def test_2b_round3_a_3_36_s_hold_with_the_redraw_gets_the_stall(monkeypatch):
    monkeypatch.setenv("HOUSE_FLASHHEAD_STALL_REDRAW", "1")
    c = Case(monkeypatch, need=3.36, lands_in=4.625, redraw=True, hold_n=3, per=1.12)
    c.wait()
    assert hs._LINE["stall_played"] == "v2-stall-smile" and hs._LINE["stall_total_pred_s"] == pytest.approx(5.6)


def test_2c_round3_a_4_48_s_hold_gets_the_stall(monkeypatch):
    c = Case(monkeypatch, need=4.48, lands_in=4.625)
    c.wait()
    assert hs._LINE["stall_played"] == "v2-stall-smile" and hs._LINE["stall_total_pred_s"] == pytest.approx(4.625)


def test_2d_without_a_redraw_a_short_hold_still_pauses_plainly_below_the_line(monkeypatch):
    monkeypatch.setenv("HOUSE_SPEAK_STALL_MIN_S", "1.2")                  # (the default is 2.0 since the land op)
    c = Case(monkeypatch, need=1.8, lands_in=4.625)                       # 4.6 > 1.8 + 2.5
    c.wait()
    assert hs._LINE["stall_program"] == "P0" and not [p for p in c.posts if p.get("op") == "play"]


def test_2e_the_dial(monkeypatch):
    monkeypatch.setenv("HOUSE_SPEAK_STALL_OVERRUN_S", "1.0")
    c = Case(monkeypatch, need=3.36, lands_in=4.625)
    c.wait()
    assert hs._LINE["stall_program"] == "P0"
    assert hs.stall_overrun_s() == 1.0


def test_off_air_off_is_today(monkeypatch):
    monkeypatch.setenv("HOUSE_SPEAK_STALL_OFF_AIR", "0")
    c = Case(monkeypatch, need=2.24, lands_in=4.63)
    c.wait()
    assert [p for p in c.posts if "need_s" in p and "op" not in p] and "stall_total_pred_s" not in hs._LINE
