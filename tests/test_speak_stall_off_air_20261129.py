"""(builder S for foreman ff, 2026-11-29) THE STALL WHEN SHE IS OFF THE AIR (HOUSE_SPEAK_STALL_OFF_AIR). Candidate A's cut-in
case: piece r60652-0-p2 (717 characters) was held 4.48 s for pictures; that was known while the piece before it was still
speaking, the one ask was refused "she is on the air", and nothing asked again: she stood in a 4.6 s plain pause. Now the
stall is planned at once (the pick reserved) and played the moment she is off the air, while the piece is still held; one
stall per held piece; a reservation older than 5.5 s is planned again; a player without op plan gets the plain ask again.
A fake player and a fake service; no port is opened."""
from __future__ import annotations

import importlib.util
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_s = importlib.util.spec_from_file_location("house_speak_off_air", ROOT / "scripts" / "house-speak.py")
hs = importlib.util.module_from_spec(_s)
_s.loader.exec_module(hs)

LOOP = {"key": "listen-screen", "frame": 37, "at": 0.0, "fps": 24.0, "frames": 240}
NEED = 4.48                    # the cut-in case's held piece


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    hs._LINE.clear()
    monkeypatch.setitem(hs._WALL, "d", {"flashhead": {"loop": dict(LOOP)}})
    monkeypatch.setenv("HOUSE_SPEAK_STALL_POST", "1")
    monkeypatch.setenv("HOUSE_SPEAK_STALL_OFF_AIR", "1")
    monkeypatch.setenv("HOUSE_SPEAK_STORED_NOTICE", "0")
    monkeypatch.setenv("HOUSE_FLASHHEAD_STALL_REDRAW", "0")
    yield
    hs._LINE.clear()


class Case:
    """The held piece (its hold known at t = 0, NEED seconds forecast, counting down) and the player: the piece before is
    on the air until off_at."""

    def __init__(self, monkeypatch, off_at=0.6, plan=True, drawn_at=NEED):
        self.t, self.off_at, self.plan, self.posts = 0.0, off_at, plan, []
        ns = types.SimpleNamespace(line="r60652-0-p2", refused="", retry=lambda: False, declined="", full_chunks=None)

        def state(_path):
            if self.t < drawn_at:
                return {"line": ns.line, "in_hand": True, "sound_s": 43.0, "lead_chunks": 0, "shown_drawn_s": 0.0,
                        "hold_s": 4.2, "hold_n": 3, "hold_wait_s": round(max(0.0, NEED - self.t), 3)}
            return {"line": ns.line, "in_hand": True, "sound_s": 43.0, "lead_chunks": 0, "shown_drawn_s": 4.48}
        ns._get = state
        ns.recue = lambda body: ({"ok": True, "recuable": True, "pinned": True} if body.get("pin") else
                                 {"ok": True, "recued": True, "anchor": "ro000"} if body.get("loop_clock") else
                                 {"ok": True, "unpinned": True})
        ns.shown_s = lambda: hs._Prepared.shown_s(ns)
        self.prep = ns
        monkeypatch.setattr(hs, "_stall_post", self.player)

    def player(self, body):
        self.posts.append(dict(body, at=round(self.t, 3)))
        op = body.get("op") or "play"
        if op == "plan":
            return {"ok": True, "pick": "stall-a", "frames": 99, "fps": 24, "why": "reserved"} if self.plan else {"ok": True}
        if self.t < self.off_at:
            return {"ok": True, "played": None, "lands_at": None, "why": "she is on the air"}
        return {"ok": True, "played": body.get("pick") or "stall-x", "lands_at": self.t + 0.5 + 99 / 24.0, "why": "ok"}

    def wait(self):
        return hs._wait_drawn(self.prep, cap_s=3.0, chunk_s=1.12, busy=lambda: 0, clock=lambda: self.t,
                              sleep=lambda dt: setattr(self, "t", self.t + dt))

    def ops(self):
        return [p.get("op") or "plain" for p in self.posts]


def test_the_cut_in_case_the_stall_plays_once_she_is_off_the_air(monkeypatch):
    c = Case(monkeypatch)
    c.wait()
    plays = [p for p in c.posts if p.get("op") == "play" or "need_s" in p and "op" not in p]
    granted = [p for p in plays if p["at"] >= c.off_at]
    assert c.ops()[0] == "plan" and plays[0]["pick"] == "stall-a"                     # planned at once, its pick played
    assert len(granted) == 1 and granted[0]["at"] < c.off_at + hs.STALL_RETRY_S + 0.05  # played as she went off the air
    assert hs._LINE["stall_played"] == "stall-a" and hs._LINE["stall_off_air_tries"] >= 1
    assert hs._LINE["stall_off_air_waited_s"] == pytest.approx(c.off_at, abs=hs.STALL_RETRY_S + 0.05)
    assert len([p for p in c.posts if p.get("op") == "plan"]) == 1                      # one reservation was enough


def test_a_reservation_older_than_its_life_is_planned_again(monkeypatch):
    c = Case(monkeypatch, off_at=6.2, drawn_at=99.0)
    global NEED
    old, NEED = NEED, 9.0                                    # a longer hold, so the piece is still held at 6.2 s
    try:
        c.wait()
    finally:
        NEED = old
    plans = [p for p in c.posts if p.get("op") == "plan"]
    assert len(plans) == 2 and plans[1]["at"] > hs.STALL_PLAN_TTL_S
    assert hs._LINE["stall_played"] == "stall-a"


def test_a_player_without_plan_gets_the_plain_ask_again(monkeypatch):
    c = Case(monkeypatch, plan=False)
    c.wait()
    plain = [p for p in c.posts if "need_s" in p and "op" not in p]
    assert len(plain) >= 2 and hs._LINE["stall_played"] == "stall-x"
    assert plain[-1]["need_s"] < NEED                                                  # the wait left, as it was then


def test_on_the_air_until_the_wait_is_nearly_over_no_stall(monkeypatch):
    c = Case(monkeypatch, off_at=9.0)
    c.wait()
    assert not [p for p in c.posts if p["at"] > NEED - hs.stall_min_s() + 0.05 and p.get("op") != "plan"]
    assert "on the air until the wait was nearly over" in hs._LINE["stall_skipped"]
    assert hs._LINE.get("stall_played") is None


def test_off_is_today_one_ask_refused_on_the_air_and_never_again(monkeypatch):
    monkeypatch.setenv("HOUSE_SPEAK_STALL_OFF_AIR", "0")
    c = Case(monkeypatch)
    c.wait()
    assert c.ops() == ["plain"] and hs._LINE["stall_why"] == "she is on the air"
    assert "stall_off_air_tries" not in hs._LINE and "stall_planned" not in hs._LINE
