"""b30 12-23: a turn that leaves the normal road must lose no words and leave no flag set (review findings 6, 7, 8, 11).
R6 EAR_BRIDGE_CUT_KEEPS_QUEUE, R7 the typed turn and the held resend are guarded, R8 EAR_BRIDGE_HOLD_SETTLE_ON_ASIDE,
R11 CRISSA_CONSIDER defaults to off. Fakes only: no brain port, no live ear, no ~/.crissa."""
from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import consider, ear_bridge as eb, mic_hold  # noqa: E402


class SyncThread:
    """Runs the target at start() on the caller's thread (a raise is swallowed, as a real thread's death would be)."""
    def __init__(self, *a, **k):
        self.target, self.args = k.get("target"), k.get("args", ())

    def start(self):
        try:
            self.target(*self.args)
        except BaseException:
            pass


@pytest.fixture
def rig(monkeypatch):
    rows = []
    monkeypatch.setattr(eb, "_log", lambda ev: rows.append(dict(ev)))
    monkeypatch.setattr(eb, "_dispatch_busy", False)
    monkeypatch.setattr(eb, "_pending", None)
    monkeypatch.setattr(eb, "_speaking", False)
    monkeypatch.setattr(eb, "_speak_proc", None)
    monkeypatch.setattr(eb, "_write_tts_gate", lambda **k: None)
    monkeypatch.delenv("EAR_BRIDGE_CUT_KEEPS_QUEUE", raising=False)
    return rows


def _queue_words(text="and what about the second one"):
    """Words queued while a turn is answered, by the bridge's own queue helper."""
    eb._dispatch_busy = True
    eb._keep_queue(text, {"person_id": "u1"})
    assert eb._pending and eb._pending[0].startswith("and what")


# ---- R6 ----
def test_r6_report_logs_a_pending_drop_with_would_keep_and_wipes_as_today(rig):
    _queue_words()
    eb.abort_mouth("mic_hold")
    drops = [r for r in rig if r.get("event") == "pending_drop"]
    assert len(drops) == 1 and drops[0]["would_keep"] is True and drops[0]["reason"] == "mic_hold"
    assert drops[0]["chars"] == len("and what about the second one") and len(drops[0]["head"]) <= 60
    assert eb._pending is None


def test_r6_mode_1_keeps_the_queue_and_finish_sends_it_on(rig, monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_CUT_KEEPS_QUEUE", "1")
    sent = []
    monkeypatch.setattr(eb, "schedule_dispatch", lambda u, m: sent.append(u))
    monkeypatch.setattr(eb, "wake_match", lambda u: {"hit": True}, raising=False)
    _queue_words()
    eb.abort_mouth("mic_hold")
    assert [r for r in rig if r.get("event") == "pending_kept" and r["reason"] == "mic_hold"]
    assert eb._pending is not None
    eb._finish_dispatch()
    assert sent and sent[0].startswith("and what about")


@pytest.mark.parametrize("reason", sorted(eb.CUT_OWN_STOPS) if hasattr(eb, "CUT_OWN_STOPS") else ["name_interrupt"])
def test_r6_mode_1_a_persons_own_stop_wipes_and_logs(rig, monkeypatch, reason):
    monkeypatch.setenv("EAR_BRIDGE_CUT_KEEPS_QUEUE", "1")
    _queue_words()
    eb.abort_mouth(reason)
    assert eb._pending is None
    drops = [r for r in rig if r.get("event") == "pending_drop"]
    assert len(drops) == 1 and drops[0]["would_keep"] is False and drops[0]["reason"] == reason


def test_r6_the_table_names_the_persons_own_stops():
    want = {"name_interrupt", "job_cut", "take_down", "impress_stop", "house-mode", "over_line_stop", "sentence_yield_stop",
            "priority_line_yes", "work_warning_yes", "read_from_here", "barge_asr", "barge_turn"}
    assert want <= set(eb.CUT_OWN_STOPS)


def test_r6_mode_0_writes_no_row_and_wipes(rig, monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_CUT_KEEPS_QUEUE", "0")
    _queue_words()
    eb.abort_mouth("mic_hold")
    assert eb._pending is None
    assert not [r for r in rig if r.get("event") in ("pending_drop", "pending_kept")]


def test_r6_nothing_queued_writes_no_row(rig):
    eb.abort_mouth("mic_hold")
    assert not [r for r in rig if r.get("event") in ("pending_drop", "pending_kept")]


# ---- R7 ----
def _crash(user, meta):
    raise ValueError("a crashed turn")


def test_r7_typed_turn_crash_leaves_busy_clear(rig, monkeypatch):
    monkeypatch.setattr(eb, "DISPATCH_GUARD_ON", True)
    monkeypatch.setattr(eb.threading, "Thread", SyncThread)
    monkeypatch.setattr(eb, "dispatch", _crash)
    monkeypatch.setattr(eb, "_get", lambda *a, **k: {"headcount": 1, "people": []})
    monkeypatch.setattr(eb.typed_turn, "by_allowed", lambda by: True)
    monkeypatch.setattr(eb.typed_turn.TURN, "wait", lambda *a, **k: "")
    monkeypatch.setattr(eb, "_ff_turn", lambda *a, **k: None)
    try:
        eb.typed_turn_start("hello there", by="typed", speak=False, presence={"headcount": 1, "people": []}, wait_s=0.01)
    except Exception:
        pass            # a refusal further on is not the point: the thread's end is
    assert eb._dispatch_busy is False
    assert [r for r in rig if r.get("event") == "dispatch_crashed"]


def test_r7_held_resend_crash_leaves_busy_clear(rig, monkeypatch):
    monkeypatch.setattr(eb, "DISPATCH_GUARD_ON", True)
    monkeypatch.setattr(eb.threading, "Thread", SyncThread)
    monkeypatch.setattr(eb, "dispatch", _crash)
    monkeypatch.setattr(eb.speculate, "begin", lambda *a, **k: None)
    monkeypatch.setattr(eb.wake_state.ARRIVAL, "resend_done", lambda *a, **k: None)
    assert eb._arrival_resend("a kept request", {}, "guest", {}) is True
    assert eb._dispatch_busy is False
    assert [r for r in rig if r.get("event") == "dispatch_crashed"]


def test_r7_switch_off_is_the_bare_thread(rig, monkeypatch):
    monkeypatch.setattr(eb, "DISPATCH_GUARD_ON", False)
    monkeypatch.setattr(eb.threading, "Thread", SyncThread)
    monkeypatch.setattr(eb, "dispatch", _crash)
    monkeypatch.setattr(eb.speculate, "begin", lambda *a, **k: None)
    monkeypatch.setattr(eb.wake_state.ARRIVAL, "resend_done", lambda *a, **k: None)
    eb._arrival_resend("a kept request", {}, "guest", {})
    assert eb._dispatch_busy is True


# ---- R8 ----
def _start_hold(age=0.0):
    mic_hold.HOLD.start("h1", onset_ts=time.time() - age, at=time.time() - age, answer={"first": 1.0}, turn={})


@pytest.fixture
def hold_rig(rig, monkeypatch):
    monkeypatch.setattr(mic_hold, "HOLD", mic_hold.Holds())
    monkeypatch.setattr(eb.asr_barge.STATE, "aside", lambda why: False)
    return rig


def test_r8_an_own_voice_drop_settles_the_hold(hold_rig, monkeypatch):
    monkeypatch.setattr(eb, "HOLD_SETTLE_ON_ASIDE", True, raising=False)
    _start_hold()
    eb._barge_aside(True, "her own voice (mouth echo)")
    assert mic_hold.HOLD.current()["state"] != "held"


def test_r8_kill_switch_zero_keeps_it_held(hold_rig, monkeypatch):
    monkeypatch.setattr(eb, "HOLD_SETTLE_ON_ASIDE", False, raising=False)
    _start_hold()
    eb._barge_aside(True, "her own voice (mouth echo)")
    assert mic_hold.HOLD.current()["state"] == "held"


def test_r8_an_old_hold_does_not_read_as_held(hold_rig):
    _start_hold(age=mic_hold.HELD_MAX_S + 5)
    assert mic_hold.holds_now() is False
    _start_hold()
    assert mic_hold.holds_now() is True


def test_r8_the_two_bare_tests_use_the_age_rule(hold_rig, monkeypatch):
    src = (ROOT / "modules/ear/crissa_bridge/ear_bridge.py").read_text(encoding="utf-8")
    assert 'HOLD.current().get("state") == "held"' not in src


# ---- R11 ----
def test_r11_shipped_default_is_off_and_report_stays_a_value(monkeypatch):
    monkeypatch.delenv("CRISSA_CONSIDER", raising=False)
    assert consider.mode() == "off"
    for v in ("report", "on", "off"):
        monkeypatch.setenv("CRISSA_CONSIDER", v)
        assert consider.mode() == v


@pytest.mark.parametrize("setting,want", [(None, 1), ("report", 2)])
def test_r11_one_dispatched_turn_makes_one_brain_request_by_default(rig, monkeypatch, setting, want):
    if setting is None:
        monkeypatch.delenv("CRISSA_CONSIDER", raising=False)
    else:
        monkeypatch.setenv("CRISSA_CONSIDER", setting)
    asks = []
    monkeypatch.setattr(eb, "DISPATCH_GUARD_ON", True)
    monkeypatch.setattr(eb.threading, "Thread", SyncThread)
    monkeypatch.setattr(eb, "_get", lambda *a, **k: {})
    monkeypatch.setattr(eb, "wake_match", lambda u: {"hit": False}, raising=False)
    monkeypatch.setattr(eb, "try_handle_utterance", lambda *a, **k: False)
    monkeypatch.setattr(eb.job_hold, "on", lambda: False, raising=False)
    monkeypatch.setattr(eb, "_finish_dispatch", lambda **k: setattr(eb, "_dispatch_busy", False))
    monkeypatch.setattr(eb, "_gateway", lambda who: {"url": "http://stand-in.invalid/v1", "model": "m", "key": ""})
    monkeypatch.setattr(eb, "_stream_chat_text", lambda *a, **k: asks.append("consider") or "{}")
    monkeypatch.setattr(eb.reasoning_first, "side_ask", lambda fn, payload, *a, **k: fn(payload))
    monkeypatch.setattr(eb, "dispatch", lambda u, m: asks.append("answer"))
    eb.schedule_dispatch("what is the plan for today", {})
    assert len(asks) == want
