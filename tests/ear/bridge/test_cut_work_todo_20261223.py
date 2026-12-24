"""b30 Priority stage 1, JOB 3 (12-23): work that his words cut is marked unfinished on the to-do.
EAR_BRIDGE_CUT_WORK_TODO = report (default) | 1 | 0. No server, no brain: the bridge's real abort_mouth with its neighbours stubbed."""
from __future__ import annotations

import time

import pytest

from crissa_bridge import cut_rework
from crissa_bridge import todo_carry
from crissa_bridge import work_warning as ww

ASKED = "look up the lease terms on the web and tell me"


@pytest.fixture()
def eb(monkeypatch):
    from crissa_bridge import ear_bridge as B
    rows = []
    monkeypatch.setattr(B, "_log", rows.append)
    monkeypatch.setattr(B, "_test_rows", rows, raising=False)
    monkeypatch.setattr(B, "_speaking", False)
    monkeypatch.setattr(B, "_speak_proc", None)
    monkeypatch.setattr(B, "_write_tts_gate", lambda **k: None)
    monkeypatch.setattr(B, "announced_on", lambda: False)
    monkeypatch.setattr(B.urllib.request, "urlopen", lambda *a, **k: None)
    monkeypatch.setattr(B.heard_roll, "note", lambda *a, **k: None)
    monkeypatch.setenv("EAR_BRIDGE_CARRY_TODO", "1")
    monkeypatch.delenv("EAR_BRIDGE_CUT_WORK_TODO", raising=False)
    monkeypatch.setattr(todo_carry, "CARRY", todo_carry.Carry())
    monkeypatch.setattr(B.todo_carry, "CARRY", todo_carry.CARRY)
    monkeypatch.setattr(B, "_TURN_OWN", {"token": None, "owner": False}, raising=False)
    d = ww.Desk()
    monkeypatch.setattr(ww, "STATE", d)
    monkeypatch.setattr(B.work_warning, "STATE", d)
    yield B
    cut_rework.clear()


def _turn(B, *, round_open=True, owner=True, token=None):
    d = ww.STATE
    tok = B._cancel_token if token is None else token
    d.turn_start(ASKED, tok)
    d.clause_kicked()
    d.lead_in_said("Looking that up.")
    if round_open:
        d.tool("web_search")
    B._TURN_OWN.update(token=tok, owner=owner)
    return d


def _rows(B):
    return [r for r in B._test_rows if r.get("event") == "cut_work_todo"]


def _note():
    return todo_carry.CARRY.note_for("and that search?", now=time.time() + 1)


def test_a_cut_with_a_round_open_marks_it_paused(eb, monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_CUT_WORK_TODO", "1")
    _turn(eb)
    eb.abort_mouth("name_interrupt")
    last = todo_carry.CARRY.peek()
    assert last and last["paused"] and todo_carry.PAUSED_DID in last["did"]
    r = _rows(eb)[0]
    assert r["carried"] is True and r["mode"] == "1" and r["reason"] == "name_interrupt" and r["rounds"] == 1
    assert r["lead_in_said"] is True and r["asked"] == ASKED[:80] and r["why_not"] == ""


def test_the_next_turns_note_names_it_unfinished(eb, monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_CUT_WORK_TODO", "1")
    _turn(eb)
    eb.abort_mouth("barge_turn")
    assert todo_carry.PAUSED_DID in _note()


@pytest.mark.parametrize("mode", ["1", "report"])
def test_a_cut_with_no_round_open_changes_nothing(eb, monkeypatch, mode):
    monkeypatch.setenv("EAR_BRIDGE_CUT_WORK_TODO", mode)
    _turn(eb, round_open=False)
    eb.abort_mouth("name_interrupt")
    assert todo_carry.CARRY.peek() is None and _rows(eb) == []


@pytest.mark.parametrize("why", ["take_down", "impress_stop", "house-mode", "speak_timeout", "mic_hold_pause_max",
                                 "read_from_here", "job_cut", "wind_down", "work_warning_yes", "over_line_pause"])
def test_a_timer_or_tool_cut_changes_nothing(eb, monkeypatch, why):
    monkeypatch.setenv("EAR_BRIDGE_CUT_WORK_TODO", "1")
    _turn(eb)
    eb.abort_mouth(why)
    assert todo_carry.CARRY.peek() is None
    r = _rows(eb)[0]
    assert r["carried"] is False and r["why_not"] == "not his cut"


@pytest.mark.parametrize("why", ["priority_line_yes", "speech_wins_work", "over_line_stop", "mic_hold", "barge_asr",
                                 "continuation_yield", "sentence_yield_stop"])
def test_his_cuts_include_the_two_new_reasons_in_the_one_list(eb, monkeypatch, why):
    monkeypatch.setenv("EAR_BRIDGE_CUT_WORK_TODO", "1")
    _turn(eb)
    eb.abort_mouth(why)
    assert _rows(eb)[0]["carried"] is True
    assert "priority_line_yes" in cut_rework.HIS_CUTS and "speech_wins_work" in cut_rework.HIS_CUTS


def test_report_only_logs(eb):
    _turn(eb)                                    # the shipped default is report
    eb.abort_mouth("name_interrupt")
    assert todo_carry.CARRY.peek() is None
    r = _rows(eb)[0]
    assert r["mode"] == "report" and r["carried"] is False and r["why_not"] == "report only"


def test_mode_0_writes_no_row(eb, monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_CUT_WORK_TODO", "0")
    _turn(eb)
    eb.abort_mouth("name_interrupt")
    assert todo_carry.CARRY.peek() is None and _rows(eb) == []


def test_the_old_yes_path_does_not_carry_twice(eb, monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_CUT_WORK_TODO", "1")
    _turn(eb)
    calls = []
    real = todo_carry.CARRY.paused
    monkeypatch.setattr(todo_carry.CARRY, "paused", lambda *a, **k: (calls.append(a), real(*a, **k)))
    todo_carry.CARRY.paused(ASKED, "Looking that up.")        # the old yes path's own call
    eb.abort_mouth("work_warning_yes")                          # its cut: not his-cut, no second carry
    eb.abort_mouth("priority_line_yes")                         # a later yes road after a carry: already marked
    assert len(calls) == 1
    assert _rows(eb)[-1]["why_not"] == "already marked"


def test_an_office_close_still_forgets_it(eb, monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_CUT_WORK_TODO", "1")
    _turn(eb)
    eb.abort_mouth("name_interrupt")
    assert todo_carry.CARRY.peek() is not None
    todo_carry.CARRY.forget()
    assert todo_carry.CARRY.peek() is None and _note() == ""


def test_a_guest_turn_is_not_marked(eb, monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_CUT_WORK_TODO", "1")
    _turn(eb, owner=False)
    eb.abort_mouth("name_interrupt")
    assert todo_carry.CARRY.peek() is None
    assert _rows(eb)[0]["why_not"] == "not the owner's turn"


def test_carry_off_logs_why_not(eb, monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_CUT_WORK_TODO", "1")
    monkeypatch.setenv("EAR_BRIDGE_CARRY_TODO", "0")
    _turn(eb)
    eb.abort_mouth("name_interrupt")
    assert todo_carry.CARRY.peek() is None
    r = _rows(eb)[0]
    assert r["carried"] is False and r["why_not"] == "carry off"


def test_the_mark_is_set_before_the_token_moves(eb, monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_CUT_WORK_TODO", "1")
    _turn(eb)
    seen = {}
    real = todo_carry.CARRY.paused
    monkeypatch.setattr(todo_carry.CARRY, "paused", lambda *a, **k: (seen.setdefault("tok", eb._cancel_token), real(*a, **k)))
    t0 = eb._cancel_token
    eb.abort_mouth("name_interrupt")
    assert seen["tok"] == t0 and eb._cancel_token == t0 + 1
