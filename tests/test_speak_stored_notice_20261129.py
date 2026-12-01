"""(builder S for foreman ff, 2026-11-29) HER STORED NOTICE AROUND THE STALL (HOUSE_SPEAK_STORED_NOTICE; share
DESIGN-20261129-stored-lines.md). His words: "Can the out of compute give notice to get one last 'hang on for me' in there
before stall clip?" / "just 'okay thanks' from her". For a held piece with nothing drawn and a forecast wait of
HOUSE_SPEAK_NOTICE_MIN_S (3.0) or more, with valid stored lines:
  plan -> re-cue the held piece (the card is never held idle) -> plate -> NOTICE -> play -> at the landing BACK -> release.
Plan refused: the S4 stall path. Play refused after the notice: BACK after a plain wait, logged notice_without_stall. Under
3.0 s, no stored lines, or the switch off: the S4 stall exactly. A fake player speaks B1's interface; nothing plays."""
from __future__ import annotations

import importlib.util
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_s = importlib.util.spec_from_file_location("house_speak_stored_notice", ROOT / "scripts" / "house-speak.py")
hs = importlib.util.module_from_spec(_s)
_s.loader.exec_module(hs)

LOOP = {"key": "listen-screen", "frame": 37, "at": 0.0, "fps": 24.0, "frames": 240}
NOTICE = {"name": "stored:lib/hang-on-for-me-1", "text": "Hang on for me.", "sound_s": 1.1, "wav": "n.wav", "sheet": "/no"}
BACK = {"name": "stored:lib/okay-thanks-2", "text": "Okay, thanks.", "sound_s": 0.9, "wav": "b.wav", "sheet": "/no"}


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    hs._LINE.clear()
    monkeypatch.setitem(hs._WALL, "d", {"flashhead": {"loop": dict(LOOP)}})
    monkeypatch.setenv("HOUSE_SPEAK_STALL_POST", "1")
    monkeypatch.setenv("HOUSE_SPEAK_STORED_NOTICE", "1")
    monkeypatch.setenv("HOUSE_SPEAK_ANNOUNCED", "1")
    monkeypatch.delenv("HOUSE_SPEAK_NOTICE_MIN_S", raising=False)
    yield
    hs._LINE.clear()


class World:
    """One clock for the fake prep, the fake player and her fake sound card; every call in the order it happened."""

    def __init__(self, monkeypatch, hold_wait=9.5, drawn_at=2.0, plan=None, play=True, pair=(NOTICE, BACK)):
        self.t = 0.0
        self.calls = []
        self.plan = {"ok": True, "pick": "stall-a", "frames": 99, "fps": 24, "why": "ok"} if plan is None else plan
        self.play = play
        ns = types.SimpleNamespace(line="r1-0-p4", refused="", retry=lambda: False, declined="", full_chunks=None)

        def state(_path):
            if self.t < drawn_at:
                return {"line": ns.line, "in_hand": True, "sound_s": 40.0, "lead_chunks": 0, "shown_drawn_s": 0.0,
                        "hold_s": 4.2, "hold_n": 3, "hold_wait_s": hold_wait}
            return {"line": ns.line, "in_hand": True, "sound_s": 40.0, "lead_chunks": 0, "shown_drawn_s": 4.48}

        def recue(body):
            self.calls.append(("recue", dict(body)))
            if body.get("pin"):
                return {"ok": True, "recuable": True, "pinned": True}
            if body.get("loop_clock"):
                return {"ok": True, "recued": True, "anchor": "ro048"}
            return {"ok": True, "recuable": True, "unpinned": True}
        ns._get, ns.recue = state, recue
        ns.shown_s = lambda: hs._Prepared.shown_s(ns)
        self.prep = ns
        monkeypatch.setattr(hs, "_stall_post", self.stall)
        monkeypatch.setattr(hs, "_announce", lambda line, state, t0=None, post=None, end=None:
                            self.calls.append(("announce", line, round(self.t, 3), t0, end)) or True)
        monkeypatch.setattr(hs, "_stored_audio", self.audio)
        monkeypatch.setattr(hs, "_stored_sheet_post", lambda items: self.calls.append(("sheet", len(items))))
        monkeypatch.setattr(hs, "_stored_gate", lambda text, a, u, on: self.calls.append(("gate", text, on)))
        monkeypatch.setattr(hs, "_stored_pair", lambda: (pair, "") if pair else (None, "no valid stored notice line"))
        self.sounds = {NOTICE["wav"]: NOTICE["sound_s"], BACK["wav"]: BACK["sound_s"]}

    def stall(self, body):
        op = body.get("op")
        self.calls.append(("stall", op or "s4", dict(body), round(self.t, 3)))
        if op == "plan":
            return dict(self.plan)
        if op == "plate":
            return {"ok": True, "lands_at": self.t + 0.5}
        if op == "play":
            if not self.play:
                return {"ok": True, "played": None, "lands_at": None, "why": "a move is running on the glass"}
            self.landed = self.t + 0.5 + 99 / 24.0
            return {"ok": True, "played": body["pick"], "lands_at": self.landed, "why": "ok"}
        return {"ok": True, "played": "stall-s4", "lands_at": self.t + 4.6, "why": "s4"}

    def audio(self, wav):
        self.calls.append(("audio", wav, round(self.t, 3)))
        self.t += self.sounds[wav]

    def wait(self):
        return hs._wait_drawn(self.prep, cap_s=3.0, chunk_s=1.12, busy=lambda: 0, clock=lambda: self.t,
                              sleep=lambda dt: setattr(self, "t", self.t + dt))

    def kinds(self):
        return [c[0] if c[0] != "stall" else "stall:" + c[1] for c in self.calls]


def test_the_whole_sequence_notice_stall_back_then_release(monkeypatch):
    w = World(monkeypatch)
    waited = w.wait()
    k = [x for x in w.kinds() if x not in ("sheet", "gate")]
    assert k == ["recue", "stall:plan", "recue", "stall:plate", "announce", "audio", "stall:play", "announce", "audio"]
    # the held piece's start is fixed BEFORE the notice (the card goes on drawing it), from the plan's frame count
    moved = [c[1] for c in w.calls if c[0] == "recue" and c[1].get("loop_clock")][0]
    plan = hs._LINE["stored_plan"]
    assert moved["loop_clock"]["frame"] == 0 and moved["loop_clock"]["key"] == "listen-screen"
    assert moved["loop_clock"]["at"] == pytest.approx(plan["lands_pred"], abs=1e-3)
    lat, lead = hs.MOUTH_LATENCY_MS / 1000.0, hs.LEAD_SILENCE_MS / 1000.0
    assert moved["expected_t0"] == pytest.approx(plan["lands_pred"] + hs.STORED_PAD_S + lat + BACK["sound_s"] + lead
                                                 - hs.sheet_lead_s(), abs=1e-3)
    # the notice after the plate's landing (0.5 s), the stall after the notice, the back line at the stall's landing
    ann = [c for c in w.calls if c[0] == "announce"]
    assert ann[0][1] == NOTICE["name"] and ann[1][1] == BACK["name"]
    assert ann[0][2] >= 0.5 - 1e-6
    play_t = [c[3] for c in w.calls if c[0] == "stall" and c[1] == "play"][0]
    notice_audio = [c for c in w.calls if c[0] == "audio" and c[1] == NOTICE["wav"]][0]
    assert play_t >= notice_audio[2] + NOTICE["sound_s"] + hs.STORED_GAP_S - 1e-6
    back_audio = [c for c in w.calls if c[0] == "audio" and c[1] == BACK["wav"]][0]
    assert back_audio[2] >= w.landed - 1e-6
    assert waited == pytest.approx(back_audio[2] + BACK["sound_s"], abs=0.05)     # released right after "Okay, thanks."
    # her own words reach her ear's gate, both lines; no S4 post of its own
    assert [c[1] for c in w.calls if c[0] == "gate" and c[2]] == ["Hang on for me.", "Okay, thanks."]
    assert not [c for c in w.calls if c[0] == "stall" and c[1] == "s4"]
    assert hs._LINE["stall_played"] == "stall-a" and "notice_without_stall" not in hs._LINE


def test_a_refused_play_after_the_notice_says_back_after_a_plain_wait(monkeypatch):
    w = World(monkeypatch, play=False)
    w.wait()
    k = [x for x in w.kinds() if x not in ("sheet", "gate")]
    assert k[-3:] == ["stall:play", "announce", "audio"]
    assert "a move is running" in hs._LINE["notice_without_stall"]
    back_audio = [c for c in w.calls if c[0] == "audio" and c[1] == BACK["wav"]][0]
    assert back_audio[2] >= hs._LINE["stored_plan"]["lands_pred"] - 1e-6      # the plain wait lasts what the stall would have


def test_a_plan_with_no_pick_is_the_notice_and_thanks_without_a_clip(monkeypatch):
    # (round 2's program rule: no clip can play, the wait is a real one: P2, both lines, never the words without the close)
    w = World(monkeypatch, plan={"ok": True, "pick": None, "why": "the last stall ended 3 s ago"})
    w.wait()
    k = w.kinds()
    assert hs._LINE["stall_program"] == "P2" and "stall:play" not in k and "stall:s4" not in k
    assert [c[1] for c in w.calls if c[0] == "audio"] == ["n.wav", "b.wav"]


def test_a_plan_with_no_pick_under_six_seconds_falls_back_to_the_s4_stall(monkeypatch):
    w = World(monkeypatch, hold_wait=4.48, plan={"ok": True, "pick": None, "why": "the last stall ended 3 s ago"})
    w.wait()
    k = w.kinds()
    assert "announce" not in k and "audio" not in k and "stall:s4" in k               # the stall alone (S4)


def test_a_wait_under_three_seconds_is_the_stall_alone(monkeypatch):
    w = World(monkeypatch, hold_wait=2.5)
    w.wait()
    k = w.kinds()
    assert "stall:plan" not in k and "announce" not in k and "stall:s4" in k


def test_no_valid_stored_lines_is_the_stall_alone(monkeypatch):
    w = World(monkeypatch, pair=None)
    w.wait()
    k = w.kinds()
    assert "stall:plan" not in k and "stall:s4" in k and "no valid" in hs._LINE["stored_skipped"]


def test_off_is_the_merged_s4_exactly(monkeypatch):
    monkeypatch.setenv("HOUSE_SPEAK_STORED_NOTICE", "0")
    w = World(monkeypatch)
    w.wait()
    assert [x for x in w.kinds()] == ["recue", "stall:s4", "recue"]
    assert not [k for k in hs._LINE if k.startswith("stored") or k == "notice_without_stall"]


def test_the_stored_line_is_announced_with_its_sheet_restamped(monkeypatch, tmp_path):
    sheet = tmp_path / "sheet.json"
    sheet.write_text('[{"pts0_rel": 0.0, "rms": [0.1], "visemes": [3], "hop_ms": 20}, {"pts0_rel": 0.5, "rms": [0.2]}]')
    rec = dict(NOTICE, sheet=str(sheet))
    posted, ann = [], []
    t = {"now": 100.0}
    monkeypatch.setattr(hs, "_stored_sheet_post", lambda items: posted.extend(items))
    monkeypatch.setattr(hs, "_announce", lambda line, state, t0=None, post=None, end=None: ann.append((line, t0, end)) or True)
    monkeypatch.setattr(hs, "_stored_gate", lambda *a: None)
    monkeypatch.setattr(hs, "_stored_audio", lambda wav: t.__setitem__("now", t["now"] + 1.1))
    hs._play_stored(rec, clock=lambda: t["now"], sleep=lambda dt: t.__setitem__("now", t["now"] + dt))
    t0 = 100.0 + hs.STORED_PAD_S + hs.MOUTH_LATENCY_MS / 1000.0 - hs.sheet_lead_s()
    assert ann == [(NOTICE["name"], pytest.approx(t0), pytest.approx(t0 + 1.1))]
    assert [p["pts0"] for p in posted] == [pytest.approx(t0, abs=1e-3), pytest.approx(t0 + 0.5, abs=1e-3)]
    assert all("pts0_rel" not in p and "pcm16" not in p for p in posted)
