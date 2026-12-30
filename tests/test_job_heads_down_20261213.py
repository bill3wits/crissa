"""Part S3b: a document job plays heads down from its first tool call, and no late "Hang on." is spoken (EAR_BRIDGE_JOB_HOLD).
Her face fills the wait. An ordinary turn and the switch off are as before. No model, network or sound."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "modules" / "ear"))

from crissa_bridge import job_hold, tool_work as tw, wake_state  # noqa: E402


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.delenv("EAR_BRIDGE_JOB_HOLD", raising=False)
    monkeypatch.setenv("EAR_BRIDGE_WAKE_HANG_ON_SPOKEN", "1")   # S26: these rows test the spoken line
    job_hold.reset()
    job_hold.turn_begin()
    yield
    tw.TURN = None
    job_hold.reset()


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_JOB_HOLD", "1")


def _hang(job, *, wait_s=2.0):
    t = {"now": 100.0}
    said, logs = [], []
    got = wake_state.request_hang_on(t0=100.0, speaking=lambda: False, say=said.append, log=logs.append, wait_s=wait_s,
                                     clock=lambda: t["now"], sleep=lambda s: t.__setitem__("now", t["now"] + s), job=job)
    return got, said, logs


def test_a_late_first_clause_still_says_hang_on_for_an_ordinary_turn(on):
    got, said, _ = _hang(job_hold.job_streaming)
    assert got == "said" and said == ["Hang on."]


def test_switch_off_hang_on_is_as_before():
    job_hold.first_call("read_document")                       # off: nothing is noted
    got, said, _ = _hang(None)
    assert said == ["Hang on."] and job_hold.job_streaming() is False


@pytest.mark.parametrize("name", ["list_documents", "read_document", "calculate", "fill_template", "skill"])
def test_a_job_tool_call_holds_the_late_line_back(on, name):
    assert job_hold.first_call(name) is True
    got, said, logs = _hang(job_hold.job_streaming)
    assert got == "clause" and said == []
    assert any(e.get("why") == "job" for e in logs)


@pytest.mark.parametrize("name", ["display", "recall", "web_search", ""])
def test_another_tool_does_not(on, name):
    assert job_hold.first_call(name) is False
    got, said, _ = _hang(job_hold.job_streaming)
    assert said == ["Hang on."]


def test_a_new_turn_forgets_the_last_jobs_call(on):
    job_hold.first_call("read_document")
    job_hold.turn_begin()
    assert job_hold.job_streaming() is False


class World:
    def __init__(self):
        self.t, self.posts = 100.0, []
        self.turn = tw.Turn(post=lambda b: self.posts.append((round(self.t - 100.0, 2), dict(b))) or {"ok": True},
                            hearing=lambda: False, log=lambda e: None, clock=lambda: self.t, sleep=self._sleep, spawn=False,
                            air=None, blocked=None)

    def _sleep(self, s):
        self.t += s
        if self.t - 100.0 > 10:
            self.turn.end("test over")                         # the waiter after a DOWN waits for an UP: end the turn


def test_a_job_round_goes_down_at_once_not_after_the_lead_wait(on):
    w = World()
    tw.TURN = w.turn
    tw.job_round()
    w.turn.tool("read_document")
    downs = [(t, b) for t, b in w.posts if b["op"] == "down"]
    assert downs and downs[0][0] <= 0.4


def test_an_ordinary_round_still_waits_for_a_lead_in():
    w = World()
    tw.TURN = w.turn
    w.turn.tool("recall")
    downs = [(t, b) for t, b in w.posts if b["op"] == "down"]
    assert downs and downs[0][0] >= 1.4


def test_the_bridge_wires_the_hooks():
    src = (ROOT / "modules/ear/crissa_bridge/ear_bridge.py").read_text()
    assert "job=job_hold.job_streaming if job_hold.on() else None" in src
    assert "if job_hold.first_call(name):" in src and "tool_work.job_round()" in src
