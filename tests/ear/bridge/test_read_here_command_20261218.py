"""b30 12-18 READ FROM HERE IS A COMMAND (EAR_BRIDGE_READ_HERE_STOPS, default 1; his 09:59 'does it simply queue behind her
current message? Maybe it should cue her to stop and start from new spot'). Found: while she spoke or read, the typed road
answered 409 'She is answering' and wrote no row, so a click on the sheet was lost without a trace. Now a 'Read from here'
line stops her first (the stop a spoken 'stop' makes: abort_mouth), waits for that turn to end, then takes the turn (whose
road reads from that spot with no brain ask, read_from_here.py). Every busy refusal is logged. Fakes only."""
from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from crissa_bridge import ear_bridge as eb  # noqa: E402
from crissa_bridge import read_from_here, typed_turn  # noqa: E402

LINE = 'Read from here: "PREFACE." (the page on screen: An Invented Book)'


@pytest.fixture
def rig(monkeypatch):
    events, aborts, started = [], [], []
    monkeypatch.setattr(eb, "_log", lambda ev: events.append(ev))
    monkeypatch.setattr(eb, "_dispatch_busy", False)
    monkeypatch.setattr(eb, "_speaking", False)
    monkeypatch.setattr(eb, "_speak_proc", None)
    monkeypatch.delenv("EAR_BRIDGE_READ_HERE_STOPS", raising=False)
    monkeypatch.delenv("EAR_BRIDGE_READ_FROM_HERE", raising=False)
    # the typed road up to the busy check: his turn, no hunt, no strike
    monkeypatch.setattr(typed_turn, "by_allowed", lambda by: True)
    monkeypatch.setattr(typed_turn, "decide", lambda presence, gating: {"level": "bau", "strike": False})
    monkeypatch.setattr(typed_turn, "wants_hunt", lambda d, g, p: False)
    monkeypatch.setattr(eb.id_gate, "gating", lambda: False)
    monkeypatch.setattr(eb, "_reply_begin", lambda: None)
    monkeypatch.setattr(eb, "_ff_turn", lambda on: None)
    monkeypatch.setattr(eb.typed_turn.TURN, "begin", lambda token, speak: None)
    monkeypatch.setattr(eb.typed_turn.TURN, "wait", lambda s: "reading from the preface")
    monkeypatch.setattr(eb.asr_barge.AIR, "answer_begin", lambda: None)
    monkeypatch.setattr(eb, "dispatch", lambda text, meta: started.append(text))

    def abort(reason="interrupt"):
        aborts.append(reason)
        eb._speaking = False

        def _end():                                    # her running turn notices the cut and ends a little later
            time.sleep(0.2)
            eb._dispatch_busy = False
        threading.Thread(target=_end, daemon=True).start()
    monkeypatch.setattr(eb, "abort_mouth", abort)
    return events, aborts, started


def _ev(events, name):
    return [e for e in events if e.get("event") == name]


def test_switch_default_on_and_kill():
    assert read_from_here.stops_on({}) is True
    assert read_from_here.stops_on({"EAR_BRIDGE_READ_HERE_STOPS": "0"}) is False


def test_a_click_while_she_reads_stops_her_then_reads_from_there(rig):
    events, aborts, started = rig
    eb._dispatch_busy, eb._speaking = True, True
    code, out = eb.typed_turn_start(LINE, "glass", presence={"headcount": 1, "people": []})
    time.sleep(0.05)
    assert aborts == ["read_from_here"]                               # the stop a spoken 'stop' makes
    assert code == 200 and out["sent"] is True and started == [LINE]   # then the turn: its road reads from that spot
    row = _ev(events, "read_from_here_stop")[0]
    assert row["was_busy"] and row["was_talking"] and row["free"] and row["ms"] >= 150
    assert not _ev(events, "typed_turn_busy")


def test_a_click_when_she_is_quiet_stops_nothing(rig):
    events, aborts, started = rig
    code, out = eb.typed_turn_start(LINE, "glass", presence={"headcount": 1, "people": []})
    time.sleep(0.05)
    assert code == 200 and not aborts and started == [LINE] and not _ev(events, "read_from_here_stop")


def test_a_turn_that_never_ends_is_refused_and_logged(rig, monkeypatch):
    events, aborts, started = rig
    monkeypatch.setattr(eb, "abort_mouth", lambda reason="interrupt": aborts.append(reason))   # the turn never ends
    eb._dispatch_busy, eb._speaking = True, True
    assert eb._read_here_stop_first("glass", wait_s=0.2) is False
    monkeypatch.setattr(read_from_here, "FREE_WAIT_S", 0.2)
    code, out = eb.typed_turn_start(LINE, "glass", presence={"headcount": 1, "people": []})
    assert code == 409 and out["busy"] and not started
    busy = _ev(events, "typed_turn_busy")[-1]
    assert busy["read_from_here"] is True and busy["by"] == "glass"


def test_the_kill_keeps_the_old_409_but_logs_it(rig, monkeypatch):
    events, aborts, started = rig
    monkeypatch.setenv("EAR_BRIDGE_READ_HERE_STOPS", "0")
    eb._dispatch_busy, eb._speaking = True, True
    code, out = eb.typed_turn_start(LINE, "glass", presence={"headcount": 1, "people": []})
    assert code == 409 and not aborts and not started
    assert _ev(events, "typed_turn_busy")[0]["read_from_here"] is True


def test_any_other_typed_line_still_waits_its_turn(rig):
    events, aborts, started = rig
    eb._dispatch_busy, eb._speaking = True, True
    code, out = eb.typed_turn_start("what time is it", "glass", presence={"headcount": 1, "people": []})
    assert code == 409 and not aborts and not started                 # only the command stops her
    assert _ev(events, "typed_turn_busy")[0]["read_from_here"] is False
