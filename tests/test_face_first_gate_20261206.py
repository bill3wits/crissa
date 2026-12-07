"""HER FACE FIRST: the gate on OTHER work in front of her brain (lib/face_first_gate.py, 2026-12-06, job 5; dark, off by default).

One rule per test, with a fake clock and a fake state: no network, no card, no sleeping. Design: share DESIGN-20261206-her-face-first.md.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("face_first_gate", ROOT / "lib" / "face_first_gate.py")
G = importlib.util.module_from_spec(_spec)
import sys; sys.modules["face_first_gate"] = G
_spec.loader.exec_module(G)


@pytest.fixture(autouse=True)
def _own_priority_file(tmp_path, monkeypatch):
    monkeypatch.setenv("HOUSE_FACE_FIRST_PRIORITY_FILE", str(tmp_path / "prefs.json"))      # never his real setting


class Rig:
    """A fake clock whose sleep advances it, a scripted state (a function of the time), and the log lines."""
    def __init__(self, state_at, **kw):
        self.t = 1000.0
        self.lines = []
        self.state_at = state_at
        kw.setdefault("enabled", True)
        self.gate = G.Gate(state_fn=lambda: self.state_at(self.t - 1000.0), clock=lambda: self.t, sleep=self._sleep,
                           log=self.lines.append, poll_s=0.5, **kw)

    def _sleep(self, s):
        self.t += s


ON_AIR = {"on_air": True, "in_pause": False}
PAUSE = {"on_air": True, "in_pause": True}          # a pause INSIDE her reading (a planned hold, a paragraph break)
IDLE = {"on_air": False, "in_pause": False}        # she is not speaking at all


def test_off_by_default_is_a_pass_with_no_log():
    r = Rig(lambda t: ON_AIR, enabled=False)
    a = r.gate.admit(lane="other")
    assert a.outcome == "off" and a.held_s == 0 and r.lines == [] and r.t == 1000.0


def test_default_switch_is_off(monkeypatch):
    monkeypatch.delenv("HOUSE_FACE_FIRST", raising=False)
    assert G.enabled_from_env() is False
    monkeypatch.setenv("HOUSE_FACE_FIRST", "1")
    assert G.enabled_from_env() is True


def test_her_lane_is_never_held_while_on_air():
    r = Rig(lambda t: ON_AIR)
    a = r.gate.admit(lane="her")
    assert a.outcome == "her" and a.held_s == 0 and r.t == 1000.0


def test_tool_rounds_of_her_own_reply_are_never_held_even_when_labeled_other():
    r = Rig(lambda t: ON_AIR)
    a = r.gate.admit(lane="other", tool_round=True)
    assert a.outcome == "her" and r.t == 1000.0


def test_unlabeled_caller_is_treated_as_her_and_listed_once():
    r = Rig(lambda t: ON_AIR)
    for _ in range(3):
        assert r.gate.admit(lane=None, label="mystery-caller").outcome == "her"
    unl = [json.loads(x) for x in r.lines if "face_first_unlabeled" in x]
    assert len(unl) == 1 and unl[0]["label"] == "mystery-caller"


def test_lane_read_from_the_header_case_insensitive():
    assert G.lane_of({"X-House-Lane": "other"}) == ("other", True)
    assert G.lane_of({"x-house-lane": "HER"}) == ("her", True)
    assert G.lane_of({}) == ("her", False)
    assert G.lane_of({"x-house-lane": "weird"}) == ("her", False)


def test_other_is_not_held_when_she_is_not_on_the_air():
    r = Rig(lambda t: IDLE)
    a = r.gate.admit(lane="other")
    assert a.outcome == "passed" and a.held_s == 0 and r.lines == []


def test_other_is_held_while_on_air_then_released_into_her_pause_with_the_seconds_waited():
    r = Rig(lambda t: ON_AIR if t < 7.0 else PAUSE)
    a = r.gate.admit(lane="other", label="crew")
    assert a.outcome == "released" and 7.0 <= a.held_s < 8.0
    ev = [json.loads(x) for x in r.lines]
    assert [e["event"] for e in ev] == ["face_first_hold", "face_first_release"]
    assert ev[0]["label"] == "crew" and ev[1]["waited_s"] == a.held_s and ev[1]["outcome"] == "released"


def test_released_only_when_the_bank_is_over_the_floor():
    r = Rig(lambda t: dict(PAUSE, bank_s=0.4, floor_s=1.0) if t < 5 else dict(PAUSE, bank_s=1.6, floor_s=1.0))
    a = r.gate.admit(lane="other")
    assert a.outcome == "released" and 5.0 <= a.held_s < 6.0


def test_a_pause_without_bank_numbers_releases_on_the_pause_alone():
    r = Rig(lambda t: PAUSE if t > 2 else ON_AIR)
    assert r.gate.admit(lane="other").outcome == "released"


def test_one_release_per_pause_the_second_waits_for_the_next_pause():
    # pause A at 2..4, on air 4..9, pause B from 9
    def st(t):
        return PAUSE if (2 <= t < 4 or t >= 9) else ON_AIR
    r = Rig(st, release_n=1)
    r.t = 1002.0
    first = r.gate.admit(lane="other")
    second = r.gate.admit(lane="other")                       # same pause (t=2.0): no budget left
    assert first.held_s == 0 and first.outcome == "passed"
    assert second.outcome == "released" and second.held_s >= 6.5 and r.t - 1000.0 >= 9.0


def test_release_n_two_lets_two_through_one_pause():
    r = Rig(lambda t: PAUSE if t >= 2 else ON_AIR, release_n=2)
    r.t = 1003.0
    assert r.gate.admit(lane="other").held_s == 0
    assert r.gate.admit(lane="other").held_s == 0


def test_the_cap_lets_it_through_whatever_she_is_doing():
    r = Rig(lambda t: ON_AIR, max_wait_s=120.0)
    a = r.gate.admit(lane="other")
    assert a.outcome == "cap" and 120.0 <= a.held_s < 121.0
    ev = [json.loads(x) for x in r.lines]
    assert ev[-1]["event"] == "face_first_release" and ev[-1]["outcome"] == "cap"


def test_cap_default_is_120_and_comes_from_the_env(monkeypatch):
    monkeypatch.delenv("HOUSE_FACE_FIRST_MAX_WAIT_S", raising=False)
    assert G.max_wait_from_env() == 120.0
    monkeypatch.setenv("HOUSE_FACE_FIRST_MAX_WAIT_S", "30")
    assert G.max_wait_from_env() == 30.0
    monkeypatch.setenv("HOUSE_FACE_FIRST_MAX_WAIT_S", "garbage")
    assert G.max_wait_from_env() == 120.0


def test_urgent_skips_the_gate():
    r = Rig(lambda t: ON_AIR)
    a = r.gate.admit(lane="other", urgent=True)
    assert a.outcome == "urgent" and a.held_s == 0 and r.t == 1000.0


def test_an_unreadable_state_never_blocks_work():
    def boom():
        raise OSError("no signal")
    g = G.Gate(state_fn=boom, clock=lambda: 1.0, sleep=lambda s: None, log=lambda x: None, enabled=True)
    a = g.admit(lane="other")
    assert a.outcome == "passed" and a.held_s == 0


def test_the_hold_is_logged_once_not_every_poll():
    r = Rig(lambda t: ON_AIR if t < 10 else PAUSE)
    r.gate.admit(lane="other")
    assert sum(1 for x in r.lines if "face_first_hold" in x) == 1


def test_a_request_already_running_is_never_cancelled_the_gate_has_no_cancel():
    assert not any(n in dir(G.Gate) for n in ("cancel", "abort", "kill"))


def test_http_state_reads_on_air_from_the_wall_state_and_fails_open():
    class R:
        def __init__(self, body): self.body = body
        def read(self): return json.dumps(self.body).encode()
        def __enter__(self): return self
        def __exit__(self, *a): return False
    s = G.state_from_http("http://x", opener=lambda url, timeout: R({"on_air": True}))
    assert s["on_air"] is True and s["in_pause"] is False        # the wall state has no pause field: held until she is off the air
    s = G.state_from_http("http://x", opener=lambda url, timeout: R({"on_air": False}))
    assert s["on_air"] is False and s["in_pause"] is False
    def bad(url, timeout): raise OSError("down")
    assert G.state_from_http("http://x", opener=bad)["on_air"] is False
