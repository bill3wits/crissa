"""Her sound held back for the drawn head (2026-11-24, FlashHead wall mode slice 2, piece A).

Pinned: house-speak adds HOUSE_SPEAK_FLASHHEAD_LEAD_MS (default 1300) to the line's silence pad ONLY when the player's
/v1/mouth-tune answer says the FlashHead slot is on and its service answers; the pad, air_at and the player's sound
buffer all grow by the same amount; no answer, slot off, service down or the setting at 0 = exactly as before. On the
player side the `flashhead` block appears only when the switch names FlashHead, never waits, and the slot reports
`answering` only from a recent, warm answer of its service. HOUSE_PIP_W2L=flashhead is refused in plain words."""
from __future__ import annotations

import ast
import importlib.util
import sys
import time
import types
import urllib.error
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("house_speak_fh_lead", ROOT / "scripts" / "house-speak.py")
hs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(hs)
SPEAK = (ROOT / "scripts" / "house-speak.py").read_text()
COND = (ROOT / "scripts" / "house-conductor.py").read_text()

ON = {"flashhead": {"on": True, "answering": True}}


def _never():
    raise AssertionError("must not ask the player")


# ---- house-speak: the decision ---------------------------------------------------------------------------------------

def test_the_lead_only_when_the_slot_is_on_and_its_service_answers():
    assert hs.resolve_flashhead_lead_ms({}, wall=ON, ask=_never)[0] == 1300.0
    assert hs.resolve_flashhead_lead_ms({}, wall={"flashhead": {"on": True, "answering": False}}, ask=_never) == \
        (0.0, "no extra lead: the drawing service is not answering or still warming up")
    assert hs.resolve_flashhead_lead_ms({}, wall={"flashhead": {"on": False, "answering": True}}, ask=_never)[0] == 0.0
    assert hs.resolve_flashhead_lead_ms({}, wall={"sheet_lead_ms": 200}, ask=_never)[0] == 0.0   # slot off: no block
    assert hs.resolve_flashhead_lead_ms({}, wall=None, ask=_never)[0] == 0.0                     # the player was silent


def test_the_setting_and_its_kill():
    assert hs.resolve_flashhead_lead_ms({"HOUSE_SPEAK_FLASHHEAD_LEAD_MS": "1200"}, wall=ON)[0] == 1200.0
    assert hs.resolve_flashhead_lead_ms({"HOUSE_SPEAK_FLASHHEAD_LEAD_MS": "0"}, wall=ON) == \
        (0.0, "off (HOUSE_SPEAK_FLASHHEAD_LEAD_MS=0)")
    assert hs.resolve_flashhead_lead_ms({"HOUSE_SPEAK_FLASHHEAD_LEAD_MS": "9000"}, wall=ON)[0] == 3000.0
    assert hs.resolve_flashhead_lead_ms({"HOUSE_SPEAK_FLASHHEAD_LEAD_MS": "x"}, wall=ON)[0] == 1300.0


def test_a_conductors_own_say_asks_once_and_a_silent_player_costs_nothing():
    asked = []
    got = hs.resolve_flashhead_lead_ms({"HOUSE_MOUTH_LEAD_SRC": "explicit"}, wall=None,
                                       ask=lambda: asked.append(1) or ON)
    assert got[0] == 1300.0 and asked == [1]

    def down():
        raise urllib.error.URLError("refused")

    assert hs.resolve_flashhead_lead_ms({"HOUSE_MOUTH_LEAD_SRC": "explicit"}, wall=None, ask=down)[0] == 0.0


def test_prime_grows_the_pad_only_when_on(monkeypatch):
    monkeypatch.setattr(hs, "LEAD_SILENCE_MS", 400)
    monkeypatch.setattr(hs, "_FLASHHEAD", {})
    monkeypatch.delenv("HOUSE_SPEAK_FLASHHEAD_LEAD_MS", raising=False)
    monkeypatch.delenv("HOUSE_MOUTH_LEAD_SRC", raising=False)
    monkeypatch.setattr(hs, "_WALL", {"d": {"sheet_lead_ms": 200}})
    assert hs.prime_flashhead_lead() == 0.0 and hs.LEAD_SILENCE_MS == 400 and hs.flashhead_lead_ms() == 0.0
    monkeypatch.setattr(hs, "_WALL", {})                    # the player did not answer: no new wait, no lead
    assert hs.prime_flashhead_lead() == 0.0 and hs.LEAD_SILENCE_MS == 400
    monkeypatch.setattr(hs, "_WALL", {"d": dict(ON)})
    assert hs.prime_flashhead_lead() == 1300.0
    assert hs.LEAD_SILENCE_MS == 1700 and hs.flashhead_lead_ms() == 1300.0


def test_the_pad_air_at_and_the_sound_buffer_move_together():
    """The streamed path's pad and its air_at are both LEAD_SILENCE_MS (which prime grows), and the player's sound
    buffer grows by the same lead, so the sheet, the sound rows and her sound stay in step."""
    body = SPEAK.split("def voice_stream_play(", 1)[1].split("\ndef ", 1)[0]
    # (11-25: the pad is lead_s = LEAD_SILENCE_MS unless a joined rest (b) cuts it to its time)
    assert "lead_s = LEAD_SILENCE_MS / 1000.0" in body and 'pad = b"\\x00" * (2 * int(sr * lead_s))' in body
    assert "air_at = t_pad + lead_s + MOUTH_LATENCY_MS / 1000.0" in body
    assert "latency_ms=max(100, prebuf_ms) + int(flashhead_lead_ms())" in body
    assert 'f"--latency-msec={max(100, prebuf_ms) + int(flashhead_lead_ms())}"' in body
    # the prefill wait is NOT lengthened: her first word is not held for more sound
    assert "prefill_need = 2 * int(sr * prebuf_ms / 1000.0)" in body
    # primed once per line, after the sheet lead and the tune (off the same answer)
    main = SPEAK.split("    prime_sheet_lead()   #", 1)[1]
    assert main.index("prime_tune()") < main.index("prime_flashhead_lead()")


# ---- the player: the read-only field -----------------------------------------------------------------------------------

def _lift(names: set, ns: dict) -> dict:
    tree = ast.parse(COND)
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
    assert {n.name for n in nodes} == names
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "house-conductor.py", "exec"), ns)  # noqa: S102
    return ns


class _Slot:
    is_flashhead = True
    provider, ok, err, fps = "flashhead (CUDA)", True, "", 24.0
    sess = types.SimpleNamespace(load_s=0.0)

    def __init__(self, ready=True):
        self.ready = ready

    def lead_ready(self):
        if isinstance(self.ready, Exception):
            raise self.ready
        return self.ready


def _field_ns(mode, occupancy="", slot=None, monkeypatch=None):
    fh = types.ModuleType("flashhead_live")
    fh.Live = lambda **kw: slot
    monkeypatch.setitem(sys.modules, "flashhead_live", fh)
    ns = {"W2L_MODE": mode, "_W2L_LIVE": None, "_W2L_TRIED": 0.0, "W2L_RETRY_S": 60.0, "W2L_FPS": 24.0, "POSE_SET": False,
          "POSE_DIR": Path("/nowhere"), "time": time, "_occupancy_mode": lambda: occupancy,
          "os": __import__("os"), "STATE": {},                     # (11-25) the loop clock: off unless its switch is on
          # (12-14, cf0f0107a b29 knees) the loop clock asks the knees' landing clock first; this test is not about the pose, so the lifted
          # namespace answers "no melt in flight" (None) instead of lifting the helper and its whole pose machinery
          "_knees_landing_clock": lambda ph: None}
    return _lift({"_flashhead_field", "_w2l_device", "_w2l_live", "_flashhead_loop_clock"}, ns)


def test_the_field_is_absent_when_the_switch_is_off(monkeypatch):
    ns = _field_ns("off", monkeypatch=monkeypatch)
    assert ns["_flashhead_field"]() == {}
    assert _field_ns("gpu", monkeypatch=monkeypatch)["_flashhead_field"]() == {}


def test_the_field_says_on_and_answering_from_the_slot(monkeypatch):
    assert _field_ns("flashhead", slot=_Slot(True), monkeypatch=monkeypatch)["_flashhead_field"]() == ON
    assert _field_ns("flashhead", slot=_Slot(False), monkeypatch=monkeypatch)["_flashhead_field"]() == \
        {"flashhead": {"on": True, "answering": False}}
    assert _field_ns("flashhead", slot=_Slot(RuntimeError("x")), monkeypatch=monkeypatch)["_flashhead_field"]() == \
        {"flashhead": {"on": True, "answering": False}}
    # a render holds the card: the slot is off, so no lead
    assert _field_ns("flashhead", occupancy="render", slot=_Slot(True), monkeypatch=monkeypatch)["_flashhead_field"]() \
        == {"flashhead": {"on": False, "answering": False}}


def test_the_field_rides_the_existing_tune_answer():
    assert '"class": mouth.force_class, **_flashhead_field()})' in COND
    assert COND.count("**_flashhead_field()") == 1


# ---- the slot: answering only from a recent, warm answer ----------------------------------------------------------------

class _Health:
    def __init__(self, ready=True, down=False):
        self.ready, self.down, self.asked = ready, down, 0

    def get(self, path):
        self.asked += 1
        if self.down:
            raise urllib.error.URLError("refused")
        return {"ok": True, "ready": self.ready}

    def post(self, path, body):
        return {"ok": True}


def test_lead_ready_needs_a_recent_warm_answer():
    import flashhead_live as FL

    now = {"t": 100.0}
    svc = _Health(ready=False)
    live = FL.Live(transport=svc, start=False, clock=lambda: now["t"])
    assert live.lead_ready() is False                       # never asked
    live.ping()
    assert live.lead_ready() is False                       # answering but still warming up
    svc.ready = True
    live.ping()                                             # too soon: not asked again
    assert svc.asked == 1 and live.lead_ready() is False
    now["t"] += FL.HEALTH_EVERY_S
    live.ping()
    assert live.lead_ready() is True
    now["t"] += 3 * FL.HEALTH_EVERY_S + 1                   # no answer for a while: not trusted
    assert live.lead_ready() is False
    svc.down = True
    live.ping()                                             # never raises
    assert live.lead_ready() is False and live.state()["answering"] is False


# ---- the PIP window -----------------------------------------------------------------------------------------------------

def test_pip_flashhead_is_refused_in_plain_words(monkeypatch, capsys):
    built = []
    w2l = types.ModuleType("w2l")
    w2l.Live = lambda **kw: built.append(kw)
    monkeypatch.setitem(sys.modules, "w2l", w2l)
    import threading
    ns = _lift({"_pip_live"}, {"PIP_W2L": "flashhead", "_PIP_LIVE": None, "_PIP_LOCK": threading.Lock(),
                               "W2L_FPS": 24.0})
    assert ns["_pip_live"]() is None and ns["_pip_live"]() is None
    assert built == []
    out = capsys.readouterr().out
    assert out.count("HOUSE_PIP_W2L=flashhead is not supported") == 1



def test_the_loop_clock_rides_the_field_only_with_its_switch(monkeypatch):
    class _PH:
        key, i, i_at = "v2-listen-screen", 37, 1000.25
        lib = types.SimpleNamespace(frames=lambda key: [0] * 259)
    ns = _field_ns("flashhead", slot=_Slot(True), monkeypatch=monkeypatch)
    ns["STATE"]["playhead"] = _PH()
    monkeypatch.delenv("HOUSE_FLASHHEAD_LOOP_ANCHORS", raising=False)
    assert "loop" not in ns["_flashhead_field"]()["flashhead"]
    monkeypatch.setenv("HOUSE_FLASHHEAD_LOOP_ANCHORS", "1")
    assert ns["_flashhead_field"]()["flashhead"]["loop"] == {"key": "v2-listen-screen", "frame": 37, "at": 1000.25,
                                                             "fps": 24.0, "frames": 259}
