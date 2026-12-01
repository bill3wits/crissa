"""(builder S for foreman ff, 2026-11-29) HER RELEASE FOLLOWS THE REAL LANDING (HOUSE_SPEAK_STALL_FOLLOW_LANDING). Round 3:
every stall landed 0.88 s after the play reply's lands_at; house-speak released her sound at lands_at, so her voice and her
drawn mouth began before she was back on her plate. With the switch on, house-speak asks {op: status} from 0.3 s before
lands_at every 50 ms and releases when landed_at is set (capped at lands_at + 1.5 s); stall_landing_true_s is logged. A fake
player that lands 0.9 s late and one that lands on time; a player that cannot say; off = today."""
from __future__ import annotations

import importlib.util
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_s = importlib.util.spec_from_file_location("house_speak_stall_landing", ROOT / "scripts" / "house-speak.py")
hs = importlib.util.module_from_spec(_s)
_s.loader.exec_module(hs)
CLIP = 0.5 + 99 / 24.0


@pytest.fixture(autouse=True)
def env(monkeypatch):
    hs._LINE.clear()
    monkeypatch.setitem(hs._WALL, "d", {"flashhead": {"loop": {"key": "listen-screen", "frame": 3, "at": 0.0, "fps": 24.0,
                                                               "frames": 240}}})
    for k, v in (("HOUSE_SPEAK_STALL_POST", "1"), ("HOUSE_SPEAK_STALL_OFF_AIR", "1"), ("HOUSE_SPEAK_STORED_NOTICE", "0"),
                 ("HOUSE_SPEAK_STALL_SOUND", "0"), ("HOUSE_FLASHHEAD_STALL_REDRAW", "0"),
                 ("HOUSE_SPEAK_STALL_FOLLOW_LANDING", "1")):
        monkeypatch.setenv(k, v)
    yield
    hs._LINE.clear()


class Player:
    def __init__(self, late=0.9, says=True, never=False):
        self.t, self.late, self.says, self.never, self.posts, self.lands = {"now": 0.0}, late, says, never, [], None

    def __call__(self, body):
        op = body.get("op") or "plain"
        self.posts.append((op, round(self.t["now"], 3)))
        if op == "plan":
            return {"ok": True, "pick": "v2-stall-keys", "frames": 99, "fps": 24, "lands_in_s": round(CLIP, 3)}
        if op == "play":
            self.lands = self.t["now"] + CLIP
            return {"ok": True, "played": "v2-stall-keys", "lands_at": round(self.lands, 3)}
        if op == "status":
            if not self.says:
                return {"ok": True, "playing": None}
            real = self.lands + self.late
            landed = (not self.never) and self.t["now"] >= real
            return {"ok": True, "landed_at": round(real, 3) if landed else None, "lands_at_now": round(real, 3)}
        return {"ok": True}


def _run(monkeypatch, player, need=4.48):
    monkeypatch.setattr(hs, "_stall_post", player)
    t = player.t
    ns = types.SimpleNamespace(line="r69905-2-p7", refused="", retry=lambda: False, declined="", full_chunks=None)

    def state(_p):
        if t["now"] < 1.0:
            return {"line": ns.line, "in_hand": True, "sound_s": 40.0, "lead_chunks": 0, "shown_drawn_s": 0.0,
                    "hold_s": 4.2, "hold_n": 3, "hold_per_s": 1.1, "hold_wait_s": need}
        return {"line": ns.line, "in_hand": True, "sound_s": 40.0, "lead_chunks": 0, "shown_drawn_s": 4.48}
    ns._get = state
    ns.recue = lambda body: {"ok": True, "recuable": True} if body.get("pin") else {"ok": True, "recued": True}
    ns.shown_s = lambda: hs._Prepared.shown_s(ns)
    return hs._wait_drawn(ns, cap_s=3.0, chunk_s=1.12, busy=lambda: 0, clock=lambda: t["now"],
                          sleep=lambda dt: t.__setitem__("now", t["now"] + dt))


def test_a_stall_that_lands_0_9_s_late_holds_her_sound_until_it_lands(monkeypatch):
    p = Player(late=0.9)
    waited = _run(monkeypatch, p)
    assert waited == pytest.approx(p.lands + 0.9, abs=0.06)
    assert hs._LINE["stall_landing_true_s"] == pytest.approx(0.9, abs=0.01)
    first_status = [t for op, t in p.posts if op == "status"][0]
    assert first_status == pytest.approx(p.lands - 0.3, abs=0.02)                       # polled from 0.3 s before


def test_a_stall_on_time_releases_at_its_landing(monkeypatch):
    p = Player(late=0.0)
    waited = _run(monkeypatch, p)
    assert waited == pytest.approx(p.lands, abs=0.06) and hs._LINE["stall_landing_true_s"] == 0.0


def test_no_landing_seen_releases_at_the_cap(monkeypatch):
    p = Player(late=3.0, never=True)
    waited = _run(monkeypatch, p)
    assert waited == pytest.approx(p.lands + hs.STALL_LANDING_CAP_S, abs=0.06) and "stall_landing_cap" in hs._LINE


def test_a_player_that_cannot_say_releases_at_lands_at(monkeypatch):
    p = Player(says=False)
    waited = _run(monkeypatch, p)
    assert waited == pytest.approx(p.lands, abs=0.06) and "stall_landing_true_s" not in hs._LINE


def test_off_is_today(monkeypatch):
    monkeypatch.setenv("HOUSE_SPEAK_STALL_FOLLOW_LANDING", "0")
    p = Player(late=0.9)
    waited = _run(monkeypatch, p)
    assert waited == pytest.approx(p.lands, abs=0.06) and not [op for op, _ in p.posts if op == "status"]
