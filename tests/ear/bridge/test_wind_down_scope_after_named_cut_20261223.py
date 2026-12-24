"""THE WIND-DOWN'S SCOPE AFTER A NAME-LED INTERRUPT (build 30, 12-23).

LIVE 12-23 06:12-06:15 on the User's Wall (report mode): 06:12:26 "Hey, <name>. Can you ...?" cut the reading by name; that
turn went the wake road, which never tells the cut's record it was taken, so the record stayed 'heard'. 06:14:55 the User
spoke about three seconds over the next reading, 29 dB over the learned echo: NO wind_down row. `_wd_scope` read the
old 'heard' as "a cut in flight" with no age limit, so the rule was out of scope until the next cut.
RULING: a cut still waiting for its words ('cut') is in flight; 'heard' is in flight only for
EAR_BRIDGE_WIND_DOWN_HEARD_S (2.0 s) after the words came (a large value = as before)."""
from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import ear_bridge as eb, mic_hold, mouth_pause, wind_down as wd  # noqa: E402
from crissa_bridge import barge as asr_barge  # noqa: E402

ECHO = -50.0


def flag(now, db=ECHO + 28.8):
    return {"in_use": True, "db": db, "echo_db": ECHO, "basis": "learned", "updated_ts": now}


def drive(secs=2.0, t0=1000.0):
    for i in range(int(secs / 0.05) + 1):
        now = t0 + i * 0.05
        eb._wind_down_tick(now, flag(now))


class FakeProc:
    pid = 5151


@pytest.fixture
def br(monkeypatch):
    rows = []
    monkeypatch.setattr(eb, "_log", lambda ev: rows.append(dict(ev)))
    monkeypatch.setattr(eb, "_speak_proc", FakeProc())
    monkeypatch.setattr(eb, "_speaking", True)
    monkeypatch.setattr(eb, "_dispatch_busy", True)
    monkeypatch.setattr(eb, "barge_scope", lambda: (True, "her_line"))
    monkeypatch.setattr(eb, "hear_session_open", lambda: True)
    monkeypatch.setattr(eb, "_wd_facing_poll", lambda now: None)
    monkeypatch.setattr(eb, "_WD", wd.Watch())
    monkeypatch.delenv("EAR_BRIDGE_WIND_DOWN", raising=False)            # the shipped default: report
    monkeypatch.delenv("EAR_BRIDGE_WIND_DOWN_HEARD_S", raising=False)
    mic_hold.HOLD.clear()
    mouth_pause.PAUSE.clear()
    asr_barge.STATE.cur = {}
    yield rows
    asr_barge.STATE.cur = {}
    mic_hold.HOLD.clear()
    mouth_pause.PAUSE.clear()


def would(rows):
    return [r for r in rows if r.get("event") == "wind_down" and r.get("act") == "would"]


def named_cut_heard(age_s):
    """The live sequence: the name cut the line, its words came (the ring turn marks it heard), nothing ever said 'took'."""
    asr_barge.STATE.cut("b-named", partial="Hey, Chris. Can you?", answering=True, cut_why="named")
    assert asr_barge.STATE.is_turn({"barge_id": "b-named"}) is True
    assert asr_barge.STATE.snapshot().get("state") == "heard"
    asr_barge.STATE.cur["heard_at"] = time.time() - age_s
    asr_barge.STATE.cur["at"] = time.time() - age_s - 2.0


def test_no_cut_ever_the_rule_writes_its_row(br):
    drive()
    assert len(would(br)) == 1


def test_the_live_case_a_name_cut_heard_147_s_ago_does_not_silence_the_rule(br):
    named_cut_heard(147.0)
    assert eb._wd_scope()[0] is True
    drive()
    w = would(br)
    assert len(w) == 1 and w[0]["over_db"] == 28.8 and w[0]["line"] == "answer"


def test_is_turn_stamps_when_the_words_came(br):
    asr_barge.STATE.cut("b-2", answering=True)
    t0 = time.time()
    asr_barge.STATE.is_turn({"barge_id": "b-2"})
    assert t0 - 0.5 <= float(asr_barge.STATE.snapshot().get("heard_at")) <= time.time() + 0.5


def test_a_cut_still_waiting_for_its_words_keeps_the_rule_out(br):
    asr_barge.STATE.cut("b-3", answering=True)
    assert eb._wd_scope()[0] is False
    drive()
    assert would(br) == []


def test_words_that_came_just_now_keep_the_rule_out(br):
    named_cut_heard(0.5)
    assert eb._wd_scope()[0] is False
    drive()
    assert would(br) == []


def test_past_the_window_the_rule_is_back(br):
    named_cut_heard(2.5)
    assert eb._wd_scope()[0] is True


def test_a_record_with_no_stamp_is_old(br):
    asr_barge.STATE.cur = {"id": "b-old", "state": "heard", "at": time.time() - 300.0}
    assert eb._wd_scope()[0] is True


def test_the_dial_a_large_value_is_as_before(br, monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_WIND_DOWN_HEARD_S", "1000000")
    named_cut_heard(147.0)
    assert eb._wd_scope()[0] is False
    drive()
    assert would(br) == []


def test_the_dial_default():
    assert wd.heard_s({}) == 2.0
    assert wd.heard_s({"EAR_BRIDGE_WIND_DOWN_HEARD_S": "5"}) == 5.0
