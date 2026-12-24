"""12-21 live fault: a helper run inside the turn's own ask_helpers call waited 176 s for the turn it belongs to. own_turn=True skips the
'reply in flight' and whole-reply reasons only. Fake clock, fake gate, fake brain: no port, no brain."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "modules" / "tools"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import helpers_call, quiet_state  # noqa: E402

FLIGHT = "a reply of hers is in flight"


class Clock:
    def __init__(self):
        self.t = 1000.0

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s


@pytest.fixture()
def qs(monkeypatch):
    c = Clock()
    rows = []
    monkeypatch.setattr(quiet_state, "NOW", c.now)
    monkeypatch.setattr(quiet_state, "SLEEP", c.sleep)
    monkeypatch.setattr(quiet_state, "ON_AIR_FN", lambda: False)
    monkeypatch.setattr(quiet_state, "_tasks_first", lambda: False)
    monkeypatch.setattr(quiet_state, "LOG", rows.append)
    for k in ("CRISSA_QUIET_START", "CRISSA_QUIET_OWN_TURN_PASS", "CRISSA_JOB_WAIT_WHOLE_REPLY"):
        monkeypatch.delenv(k, raising=False)
    quiet_state.reset()
    c.rows = rows
    yield c
    quiet_state.reset()


def test_a_own_turn_passes_at_once_and_says_so(qs):
    quiet_state.turn_begin()
    assert quiet_state.wait_quiet("helper:x:1", own_turn=True) == "passed"
    assert {"event": "quiet_own_turn_pass", "label": "helper:x:1", "skipped": FLIGHT} in qs.rows
    assert not [r for r in qs.rows if r["event"] == "quiet_hold"]


def test_b_without_own_turn_it_is_held_as_today(qs):
    quiet_state.turn_begin()
    assert quiet_state.wait_quiet("helper:x:1", max_wait_s=2.0) == "cap"
    assert [r for r in qs.rows if r["event"] == "quiet_hold" and r["why"] == FLIGHT]
    assert not [r for r in qs.rows if r["event"] == "quiet_own_turn_pass"]


def test_c_a_line_still_holds_own_turn_until_it_ends(qs):
    quiet_state.turn_begin()
    quiet_state.line_begin()
    assert quiet_state.why_not(own_turn=True) == "she is on a line"
    quiet_state.line_end()
    assert quiet_state.why_not(own_turn=True) == "her last line has just ended"
    qs.t += quiet_state.settle_s() + 0.1
    assert quiet_state.why_not(own_turn=True) == ""
    # and the wait itself rides out the settle time
    quiet_state.line_begin()
    quiet_state.line_end()
    assert quiet_state.wait_quiet("h", own_turn=True) == "released"


def test_d_he_was_just_heard_still_holds_own_turn(qs):
    quiet_state.turn_begin()
    quiet_state.heard()
    assert quiet_state.why_not(own_turn=True) == "he was just heard"
    assert quiet_state.wait_quiet("h", own_turn=True) == "released"
    assert qs.t - 1000.0 >= quiet_state.heard_s()


def test_e_whole_reply_mode_on(qs, monkeypatch):
    monkeypatch.setenv("CRISSA_JOB_WAIT_WHOLE_REPLY", "1")
    quiet_state.heard()
    qs.t += quiet_state.heard_s() + 0.1                  # past 'just heard', reply still open (cap 30 s)
    assert quiet_state.why_not() == "his words are heard and her reply has not ended"
    assert quiet_state.why_not(own_turn=True) == ""
    assert quiet_state.wait_quiet("h", own_turn=True) == "passed"
    assert [r for r in qs.rows if r["event"] == "quiet_own_turn_pass" and "reply has not ended" in r["skipped"]]


def test_f_kill_switch_makes_own_turn_ignored(qs, monkeypatch):
    monkeypatch.setenv("CRISSA_QUIET_OWN_TURN_PASS", "0")
    quiet_state.turn_begin()
    assert quiet_state.why_not(own_turn=True) == FLIGHT
    assert quiet_state.wait_quiet("h", max_wait_s=2.0, own_turn=True) == "cap"
    assert not [r for r in qs.rows if r["event"] == "quiet_own_turn_pass"]


class _Gate:
    def admit(self, lane="other", label="", **_k):
        return type("A", (), {"outcome": "released"})()


def _setup(monkeypatch, tmp_path):
    d = tmp_path / "documents"
    d.mkdir()
    (d / "memo.txt").write_text("Price: $9,000,000\n", encoding="utf-8")
    monkeypatch.setenv("CRISSA_HELPERS", "1")
    monkeypatch.setenv("CRISSA_HELPERS_CONFIG", str(tmp_path / "none.json"))
    helpers_call.note_asker("bau", True)
    calls = []

    def fake(label, max_wait_s=120.0, poll_s=0.4, *, own_turn=False):
        calls.append((label, own_turn))
        return "passed"
    monkeypatch.setattr(quiet_state, "wait_quiet", fake)
    reply = json.dumps({"facts": [], "calcs": [], "not_found": ["x"]})
    return d, calls, (lambda m: reply)


def test_g_in_turn_road_passes_own_turn_and_the_job_road_does_not(monkeypatch, tmp_path):
    d, calls, ask = _setup(monkeypatch, tmp_path)
    try:
        helpers_call.run(helpers_call.NAME, {"jobs": [{"document": "memo.txt", "brief": "price"}]}, roots=[d], ask=ask,
                         heat=lambda: {"cpu": 50.0, "half": 50.0, "card": 50.0}, gate=_Gate())
        assert calls and all(o is True and l.startswith("helper:memo.txt") for l, o in calls)
        calls.clear()
        helpers_call.run_helpers([{"document": "memo.txt", "brief": "price"}], roots=[d], ask=ask, user=True, gate=_Gate(),
                                 heat=lambda: {"cpu": 50.0, "half": 50.0, "card": 50.0})
        assert calls and all(o is False for _l, o in calls)
    finally:
        helpers_call.note_asker(None, False)
