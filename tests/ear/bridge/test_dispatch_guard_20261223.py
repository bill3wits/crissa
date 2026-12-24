"""b30 12-23 (row 9): one crashed turn must not leave the bridge deaf. EAR_BRIDGE_DISPATCH_GUARD (default 1; 0 = the bare thread).
Fakes only: the turn's thread is run on the spot, no ports, no brain, no ~/.crissa."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import ear_bridge as eb  # noqa: E402


class SyncThread:
    """Runs the target at start() on the caller's thread (swallowing a raise, as a real thread's death would)."""
    def __init__(self, *a, **k):
        self.target, self.args = k.get("target"), k.get("args", ())

    def start(self):
        if getattr(self.target, "__name__", "") == "_consider_run":
            return
        try:
            self.target(*self.args)
        except BaseException:
            pass


@pytest.fixture
def rig(monkeypatch):
    rows, finished, calls = [], [], []
    monkeypatch.setattr(eb, "_log", lambda ev: rows.append(dict(ev)))
    monkeypatch.setattr(eb, "_dispatch_busy", False)
    monkeypatch.setattr(eb, "_pending", None)

    def fake_finish(*, reply=""):
        finished.append(1)
        eb._dispatch_busy = False
    monkeypatch.setattr(eb, "_finish_dispatch", fake_finish)
    monkeypatch.setattr(eb.threading, "Thread", SyncThread)
    monkeypatch.setattr(eb, "_get", lambda *a, **k: {})
    monkeypatch.setattr(eb, "try_handle_utterance", lambda *a, **k: False)
    monkeypatch.setattr(eb, "wake_match", lambda u: {"hit": False}, raising=False)
    monkeypatch.setattr(eb.job_hold, "on", lambda: False, raising=False)
    monkeypatch.setattr(eb.consider, "mode", lambda: "off", raising=False)
    return rows, finished, calls


def _fake_dispatch(calls, boom=False):
    def d(user, meta):
        calls.append(user)
        if boom:
            raise ValueError("a crashed turn")
    return d


def test_crashing_turn_clears_busy_logs_once_and_the_next_turn_is_taken(rig, monkeypatch):
    rows, finished, calls = rig
    monkeypatch.setattr(eb, "DISPATCH_GUARD_ON", True)
    monkeypatch.setattr(eb, "dispatch", _fake_dispatch(calls, boom=True))
    eb.schedule_dispatch("first turn of the day", {})
    assert eb._dispatch_busy is False and len(finished) == 1
    crashed = [r for r in rows if r.get("event") == "dispatch_crashed"]
    assert len(crashed) == 1 and crashed[0]["type"] == "ValueError" and "d:" in crashed[0]["where"]
    assert crashed[0]["user"] == "first turn of the day"[:60]
    monkeypatch.setattr(eb, "dispatch", _fake_dispatch(calls))
    eb.schedule_dispatch("second turn", {})
    assert calls == ["first turn of the day", "second turn"]


def test_switch_off_is_the_bare_thread_busy_stays_set(rig, monkeypatch):
    rows, finished, calls = rig
    monkeypatch.setattr(eb, "DISPATCH_GUARD_ON", False)
    monkeypatch.setattr(eb, "dispatch", _fake_dispatch(calls, boom=True))
    eb.schedule_dispatch("a turn", {})
    assert eb._dispatch_busy is True and finished == []
    assert not [r for r in rows if r.get("event") == "dispatch_crashed"]


def test_normal_end_writes_no_row_and_no_second_clean_up(rig, monkeypatch):
    rows, finished, calls = rig
    monkeypatch.setattr(eb, "DISPATCH_GUARD_ON", True)

    def d(user, meta):
        calls.append(user)
        eb._finish_dispatch()          # a finished turn cleans up itself
    monkeypatch.setattr(eb, "dispatch", d)
    eb.schedule_dispatch("a fine turn", {})
    assert finished == [1] and not [r for r in rows if r.get("event") == "dispatch_crashed"]


def test_crash_after_its_own_clean_up_is_not_cleaned_twice(rig, monkeypatch):
    rows, finished, calls = rig
    monkeypatch.setattr(eb, "DISPATCH_GUARD_ON", True)

    def d(user, meta):
        eb._finish_dispatch()
        raise RuntimeError("late")
    monkeypatch.setattr(eb, "dispatch", d)
    eb.schedule_dispatch("t", {})
    assert finished == [1]
    assert len([r for r in rows if r.get("event") == "dispatch_crashed"]) == 1


def test_guard_never_raises_even_when_the_clean_up_fails(rig, monkeypatch):
    rows, finished, calls = rig
    monkeypatch.setattr(eb, "dispatch", _fake_dispatch(calls, boom=True))
    monkeypatch.setattr(eb, "_finish_dispatch", lambda **k: 1 / 0)
    monkeypatch.setattr(eb, "_dispatch_busy", True)
    eb._dispatch_guarded("x", {})      # no raise
