"""A document job is done at the screen (14 Dec; CRISSA_JOB_AT_SCREEN, default 1, 0 = as before). The identified User's
document job (list_documents, read_document, fill_template; a lone calculate is not one) takes her heads-down with the
player's HOLD op and keeps her there until her answer begins; no working line is spoken for it (the line brought her up and
fell behind the drawing); a cap lets her up; his words end it; a guest never. A fake clock and a fake post, no server."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "lib"))

from crissa_bridge import tool_work as tw  # noqa: E402
from crissa_bridge import turn_lines  # noqa: E402


class World:
    def __init__(self, user=True, hold_op=True, hearing_from=None, events=None):
        self.t, self.posts, self.logs, self.hold_op = 100.0, [], [], hold_op
        self.hearing_from, self.events = hearing_from, dict(events or {})
        self.turn = tw.Turn(post=self.post, hearing=self.hearing, log=self.logs.append, clock=lambda: self.t,
                            sleep=self.sleep, spawn=False, is_user=lambda: user)

    def post(self, body):
        self.posts.append((round(self.t - 100.0, 2), dict(body)))
        if body.get("op") == "hold" and not self.hold_op:
            return {"ok": True, "why": "no hold op", "hold_op": False}
        return {"ok": True, "hold_op": True}

    def hearing(self):
        return self.hearing_from is not None and self.t - 100.0 >= self.hearing_from

    def sleep(self, s):
        self.t += s
        for at in sorted(k for k in self.events if self.t - 100.0 >= k):
            self.events.pop(at)(self.turn)
        if self.t - 100.0 > 400:
            raise AssertionError("the waiter never finished")

    def ops(self):
        return [(b["op"], b.get("by") or b.get("why")) for _, b in self.posts]


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    for k in ("CRISSA_JOB_AT_SCREEN", "CRISSA_JOB_AT_SCREEN_MAX_S", "HOUSE_TOOL_WORK_LEAD_WAIT_S"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("EAR_BRIDGE_TOOL_WORK_UP_AT_AIR", "0")


def _job(w, name="list_documents"):
    assert w.turn.note_names([name]) is True
    w.turn.tool(name)


def test_a_document_job_holds_her_down_and_the_answer_releases_it():
    w = World(events={9.0: lambda t: t.answer()})
    _job(w)
    assert w.ops() == [("hold", "document job"), ("release", "answer")]
    assert w.turn.job is True and w.turn.held is False


def test_a_lone_calculate_is_not_a_document_job_and_keeps_the_plain_down():
    w = World(events={6.0: lambda t: t.answer()})
    assert w.turn.note_names(["calculate", "calculate"]) is False
    w.turn.tool("calculate")
    assert w.ops() == [("down", "tool call"), ("up", "answer")] and not w.turn.job


def test_a_guest_never_gets_the_hold():
    w = World(user=False, events={6.0: lambda t: t.answer()})
    assert w.turn.note_names(["read_document"]) is False
    w.turn.tool("read_document")
    assert [o for o, _ in w.ops()] == ["down", "up"]


def test_the_kill_value_is_today(monkeypatch):
    monkeypatch.setenv("CRISSA_JOB_AT_SCREEN", "0")
    w = World(events={6.0: lambda t: t.answer()})
    assert w.turn.note_names(["read_document"]) is False
    w.turn.tool("read_document")
    assert [o for o, _ in w.ops()] == ["down", "up"]


def test_a_player_without_the_hold_op_gets_the_plain_down():
    w = World(hold_op=False, events={6.0: lambda t: t.answer()})
    _job(w)
    assert [o for o, _ in w.ops()] == ["hold", "down", "up"] and w.turn.held is False


def test_a_job_that_hangs_lets_her_up_at_the_cap():
    w = World()
    w.turn.job_cap_s = 60.0
    _job(w)
    assert w.ops()[0][0] == "hold" and w.ops()[-1] == ("release", "job cap")
    assert 160.0 <= w.t < 161.0 + 1 and any(e.get("event") == "job_at_screen_cap" for e in w.logs)
    assert w.turn.job is False                       # then the old rules for the rest of the turn


def test_his_words_end_the_hold_at_once():
    w = World(hearing_from=8.0)
    _job(w)
    assert w.ops() == [("hold", "document job"), ("release", "he speaks")]
    assert w.t - 100.0 < 8.5


def test_a_skill_first_then_a_document_tool_turns_the_plain_down_into_a_hold():
    w = World(events={3.0: lambda t: t.note_names(["read_document"]), 6.0: lambda t: t.end("done")})
    w.turn.tool("skill")                              # a skill look-up opens the job: the plain down goes out first
    assert [o for o, _ in w.ops()] == ["down", "hold", "release"]
    assert w.ops()[-1] == ("release", "done")


def test_the_turns_end_releases_a_held_job():
    w = World(events={5.0: lambda t: t.end("cancelled")})
    _job(w)
    assert w.ops() == [("hold", "document job"), ("release", "cancelled")]


def test_no_working_line_for_a_job_the_callout_stays_for_other_tools():
    t = turn_lines.WorkTurn("tok", eligible=True)
    assert t.tool() is True
    turn_lines.TURN = t
    try:
        turn_lines.quiet()
        assert t.take() is False and t.why_not() == "once"
    finally:
        turn_lines.TURN = None
    t2 = turn_lines.WorkTurn("tok2", eligible=True)
    assert t2.tool() is True and t2.take() is True


def test_the_bridge_binds_the_user_check_and_silences_the_line_for_a_job():
    src = (ROOT / "modules" / "ear" / "crissa_bridge" / "ear_bridge.py").read_text(encoding="utf-8")
    assert "is_user=lambda: _is_identified_user()" in src
    assert src.count("turn_lines.quiet()") == 2 and "tool_work.job_now()" in src


def test_the_player_logs_each_move_with_a_clock_and_a_job_hold_has_its_own_ceiling(capsys, monkeypatch):
    import tool_work_down as twd
    monkeypatch.delenv("HOUSE_TOOL_WORK_LOG", raising=False)
    st = twd.ToolWork()
    st.note("tool-work", "down: v2-listen-screen -> v2-work-a (tool call)")
    out = capsys.readouterr().out
    assert out.startswith("[tool-work] ") and "down: v2-listen-screen" in out and ":" in out.split()[1]
    monkeypatch.setenv("HOUSE_TOOL_WORK_LOG", "0")
    st.note("tool-work", "silent")
    assert capsys.readouterr().out == ""
    assert twd.JOB_HOLD_BY == "document job" and twd.JOB_HOLD_MAX_S > tw.at_screen_cap_s({})
