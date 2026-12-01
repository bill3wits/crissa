"""(builder S for foreman ff, 2026-11-29) THE STALL PROGRAM. Candidate B's round 2 ran the stored notice end to end twice
(r65828-3-p5, need 3.36 s; r65828-3-p7, need 4.48 s) and each time the wait became 9.52 s: "Hang on for me.", a stall and
"Okay, thanks." in the middle of an answer. Now house-speak picks the LONGEST program that ends within the wait +
HOUSE_SPEAK_STALL_OVERRUN_S (1.0): P3 notice + stall + thanks (its real length, 9.49 s by the arithmetic for round 2's lines
of 1.68 / 1.60 s and a 4.625 s stall), P2 notice + thanks with no clip (only from HOUSE_SPEAK_NOTICE_MIN_S, now 6.0), P1 the
stall alone, P0 a plain pause; logged stall_program / stall_program_why. Never the words without their close."""
from __future__ import annotations

import importlib.util
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_s = importlib.util.spec_from_file_location("house_speak_stall_program", ROOT / "scripts" / "house-speak.py")
hs = importlib.util.module_from_spec(_s)
_s.loader.exec_module(hs)

NOTICE = {"name": "stored:lib/hang-on", "text": "Hang on for me.", "sound_s": 1.68, "wav": "n.wav", "sheet": "/no"}
BACK = {"name": "stored:lib/okay-thanks", "text": "Okay, thanks.", "sound_s": 1.60, "wav": "b.wav", "sheet": "/no"}
CLIP_S = 0.5 + 99 / 24.0


@pytest.fixture(autouse=True)
def env(monkeypatch):
    hs._LINE.clear()
    monkeypatch.setitem(hs._WALL, "d", {"flashhead": {"loop": {"key": "listen-screen", "frame": 3, "at": 0.0, "fps": 24.0,
                                                               "frames": 240}}})
    for k, v in (("HOUSE_SPEAK_STALL_POST", "1"), ("HOUSE_SPEAK_STALL_OFF_AIR", "1"), ("HOUSE_SPEAK_STORED_NOTICE", "1"),
                 ("HOUSE_SPEAK_ANNOUNCED", "1"), ("HOUSE_SPEAK_STALL_SOUND", "0"), ("HOUSE_FLASHHEAD_STALL_REDRAW", "0")):
        monkeypatch.setenv(k, v)
    for k in ("HOUSE_SPEAK_NOTICE_MIN_S", "HOUSE_SPEAK_STALL_OVERRUN_S"):
        monkeypatch.delenv(k, raising=False)
    yield
    hs._LINE.clear()


class World:
    def __init__(self, monkeypatch, need):
        self.t, self.posts, self.said, self.reserved = {"now": 0.0}, [], [], None
        t = self.t
        ns = types.SimpleNamespace(line="r65828-3-p5", refused="", retry=lambda: False, declined="", full_chunks=None)

        def state(_p):
            if t["now"] < need:
                return {"line": ns.line, "in_hand": True, "sound_s": 40.0, "lead_chunks": 0, "shown_drawn_s": 0.0,
                        "hold_s": 4.2, "hold_n": 3, "hold_per_s": 1.1, "hold_wait_s": round(max(0.0, need - t["now"]), 3)}
            return {"line": ns.line, "in_hand": True, "sound_s": 40.0, "lead_chunks": 0, "shown_drawn_s": 4.48}
        ns._get = state
        ns.recue = lambda body: ({"ok": True, "recuable": True} if body.get("pin") else
                                 {"ok": True, "recued": True} if body.get("loop_clock") else {"ok": True})
        ns.shown_s = lambda: hs._Prepared.shown_s(ns)
        self.prep = ns
        monkeypatch.setattr(hs, "_stall_post", self.player)
        monkeypatch.setattr(hs, "_stored_pair", lambda: ((NOTICE, BACK), ""))
        monkeypatch.setattr(hs, "_announce", lambda *a, **k: True)
        monkeypatch.setattr(hs, "_stored_sheet_post", lambda items: None)
        monkeypatch.setattr(hs, "_stored_gate", lambda *a: None)
        monkeypatch.setattr(hs, "_stored_audio", self.audio)

    def player(self, body):
        self.posts.append(dict(body, at=round(self.t["now"], 3)))
        op = body.get("op") or "plain"
        if op == "plan":
            if self.reserved:
                return {"ok": False, "why": "a stall is reserved (%s) for 5 s more" % self.reserved}
            self.reserved = "v2-stall-keys"
            return {"ok": True, "pick": self.reserved, "frames": 99, "fps": 24, "lands_in_s": round(CLIP_S, 3)}
        if op == "plate":
            return {"ok": True, "lands_at": self.t["now"] + 0.5}
        if op == "play":
            return {"ok": True, "played": body.get("pick"), "lands_at": self.t["now"] + CLIP_S}
        return {"ok": True, "played": None, "why": "plain"}

    def audio(self, wav):
        self.said.append((wav, round(self.t["now"], 3)))
        self.t["now"] += {"n.wav": NOTICE["sound_s"], "b.wav": BACK["sound_s"]}[wav]

    def run(self):
        t = self.t
        return hs._wait_drawn(self.prep, cap_s=3.0, chunk_s=1.12, busy=lambda: 0, clock=lambda: t["now"],
                              sleep=lambda dt: t.__setitem__("now", t["now"] + dt))

    def plays(self):
        return [p for p in self.posts if p.get("op") == "play"]


def test_a_2_s_wait_is_a_plain_pause(monkeypatch):
    # (round 3's rule: the clip's 4.6 s pause against the plain wait + 2.5 s)
    w = World(monkeypatch, 2.0)
    waited = w.run()
    assert hs._LINE["stall_program"] == "P0" and w.plays() == [] and w.said == []
    assert waited == pytest.approx(2.0, abs=0.06)


def test_round2_a_4_48_s_wait_is_the_stall_alone(monkeypatch):
    w = World(monkeypatch, 4.48)
    w.run()
    assert hs._LINE["stall_program"] == "P1" and len(w.plays()) == 1 and w.said == []


def test_a_6_5_s_wait_is_the_notice_and_thanks_with_no_clip_ending_at_the_release(monkeypatch):
    w = World(monkeypatch, 6.5)
    waited = w.run()
    assert hs._LINE["stall_program"] == "P2" and "P3 is 9.5 s" in hs._LINE["stall_program_why"]
    assert [s[0] for s in w.said] == ["n.wav", "b.wav"] and w.plays() == []           # never the words without their close
    assert waited == pytest.approx(6.5, abs=0.08)                                     # her thanks ends at the release


def test_a_9_s_wait_is_the_whole_sequence(monkeypatch):
    w = World(monkeypatch, 9.0)
    w.run()
    assert hs._LINE["stall_program"] == "P3" and len(w.plays()) == 1
    assert [s[0] for s in w.said] == ["n.wav", "b.wav"]
    assert hs._LINE["stored_sequence_s"] == pytest.approx(9.49, abs=0.1)              # round 2 measured 9.52


def test_the_notice_now_waits_for_six_seconds():
    assert hs.notice_min_s() == 6.0
