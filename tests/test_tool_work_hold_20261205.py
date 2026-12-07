"""THE HOLD OP (build 26, 2026-12-05; house-rails-28 on 95's queue): "Go to text" sends her heads-down and she STAYS
there until told (his words: "Can it send her to down working and no mouths? Makes sense for text comms."). On 1.0.25
/v1/tool-work had no hold: a DOWN let her up by itself after HOUSE_TOOL_WORK_MAX_S (60 s), and a second DOWN while down
returned "already down" without renewing its clock. Dark switch HOUSE_TOOL_WORK_HOLD (default 0).
  {"op": "hold"}    = down, and no time-out while held; the bridge's own "up" (a tool round ending) does not lift it;
  {"op": "release"} = the hold ends and she comes up through the plate;
  her voice on the air still brings her up (she never speaks from the working film); once off the air she goes back down,
  unless a conversation is open. status says "hold_op" when the switch is on (the glass shows its heads-down part then).
Model-free: the real lib/conductor Graph and Sequencer under test_tool_work_down_20261129's stand-in playhead."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
_spec = importlib.util.spec_from_file_location("twd_harness_hold", ROOT / "tests" / "test_tool_work_down_20261129.py")
TW = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(TW)
T = TW.T
A = TW.ANCHORS


@pytest.fixture(autouse=True)
def _dials(monkeypatch):
    for k in ("HOUSE_TOOL_WORK_HOLD", "HOUSE_TOOL_WORK_MAX_S"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("HOUSE_TOOL_WORK_DOWN", "1")


def _held_down(monkeypatch, conversation=False):
    monkeypatch.setenv("HOUSE_TOOL_WORK_HOLD", "1")
    tw, ph, clock, notes = TW._world(conversation=conversation)
    tw.ask_hold("glass")
    tw.tick(ph, anchors=A)
    clock.t += 0.31
    tw.tick(ph, anchors=A)
    assert ph._cam and ph._cam["to"] in TW.WORKS, tw.status()
    clock.t += 0.5
    ph.cam_done()
    tw.tick(ph, anchors=A)
    return tw, ph, clock


def _run(tw, ph, clock, secs, step=0.5):
    for _ in range(int(secs / step)):
        clock.t += step
        tw.tick(ph, anchors=A)
        if ph._cam and clock.t >= ph._cam["t0"] + ph._cam["dur"]:
            ph.cam_done()


def test_held_she_stays_down_past_the_60_s_let_go(monkeypatch):
    tw, ph, clock = _held_down(monkeypatch)
    _run(tw, ph, clock, 180)
    assert ph.key in TW.WORKS and tw.status()["held"] is True


def test_without_the_hold_she_comes_up_at_60_s_as_on_1_0_25(monkeypatch):
    tw, ph, clock, notes = TW._world(conversation=False)
    TW._go_down(tw, ph, clock)
    _run(tw, ph, clock, 70)
    assert tw.status()["land"] is not None or ph.key not in TW.WORKS


def test_the_bridges_own_up_does_not_lift_a_hold_but_release_does(monkeypatch):
    tw, ph, clock = _held_down(monkeypatch)
    out = tw.ask_up(ph, "answer", A)
    assert out.get("why") == "held" and ph.key in TW.WORKS
    tw.ask_release(ph, "go to text off", A)
    _run(tw, ph, clock, 3)
    assert ph.key not in TW.WORKS and tw.status()["held"] is False


def test_her_voice_brings_her_up_then_she_goes_back_down(monkeypatch):
    tw, ph, clock = _held_down(monkeypatch)
    ph.mouth.on = True                      # a line on the air
    _run(tw, ph, clock, 2)
    assert ph.key not in TW.WORKS
    ph.mouth.on = False
    _run(tw, ph, clock, 3)
    assert ph.key in TW.WORKS


def test_a_conversation_open_is_never_pulled_back_down(monkeypatch):
    tw, ph, clock = _held_down(monkeypatch)
    ph.mouth.on = True
    _run(tw, ph, clock, 2)
    ph.mouth.on = False
    ph.seq.conversation = True
    _run(tw, ph, clock, 5)
    assert ph.key not in TW.WORKS


def test_switch_off_hold_is_refused_and_status_does_not_offer_it(monkeypatch):
    tw, ph, clock, notes = TW._world(conversation=False)
    out = tw.ask_hold("glass")
    assert out.get("why") == "no hold op" and tw.status().get("hold_op") is False and tw.want is False


def test_the_route_takes_hold_and_release():
    src = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
    blk = src[src.index('if head == "/v1/tool-work":'):src.index('if head == "/v1/stall":')]
    assert 'op == "hold"' in blk and 'op == "release"' in blk
