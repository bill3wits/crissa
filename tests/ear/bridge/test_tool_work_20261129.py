"""HEADS DOWN WHILE SHE WORKS A TOOL, the ear bridge's half (2026-11-29, modules/ear/crissa_bridge/tool_work.py): DOWN
once a tool call has started and her lead-in has been said, never while he speaks; UP at the answer's first words, the
turn's end or his voice; off = no thread, no post, the same callback. No server, no brain: a fake clock and a fake post."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from crissa_bridge import tool_work as tw

ROOT = Path(__file__).resolve().parents[3]
BRIDGE = (ROOT / "modules" / "ear" / "crissa_bridge" / "ear_bridge.py").read_text(encoding="utf-8")
_spec = importlib.util.spec_from_file_location("display_intro_harness", Path(__file__).with_name("test_display_intro_20261125.py"))
H = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(H)


class World:
    """A turn on a fake clock. `events` = {time: callable} fired as the waiter sleeps (the clause said, the answer...)."""

    def __init__(self, hearing_from=None, events=None):
        self.t, self.posts, self.logs = 100.0, [], []
        self.hearing_from = hearing_from
        self.events = dict(events or {})
        self.turn = tw.Turn(post=self.post, hearing=self.hearing, log=self.logs.append,
                            clock=lambda: self.t, sleep=self.sleep, spawn=False)

    def post(self, body):
        self.posts.append((round(self.t - 100.0, 2), dict(body)))
        return {"ok": True}

    def hearing(self):
        return self.hearing_from is not None and self.t - 100.0 >= self.hearing_from

    def sleep(self, s):
        self.t += s
        for at in sorted(k for k in self.events if self.t - 100.0 >= k):
            self.events.pop(at)(self.turn)
        if self.t - 100.0 > 120:
            raise AssertionError("the waiter never finished")


@pytest.fixture(autouse=True)
def _dials(monkeypatch):
    for k in ("HOUSE_TOOL_WORK_LEAD_WAIT_S", "HOUSE_TOOL_WORK_LEAD_MAX_S", "HOUSE_TOOL_WORK_POLL_S"):
        monkeypatch.delenv(k, raising=False)
    # these cases pin the base's UP at the answer's first TEXT (W1's kill); W1's UP at air is pinned in
    # test_wait_bridge_b2_20261129.py (builder B2, 2026-11-29)
    monkeypatch.setenv("EAR_BRIDGE_TOOL_WORK_UP_AT_AIR", "0")


def _ops(w):
    return [(at, b["op"], b.get("why") or b.get("tool")) for at, b in w.posts]


def test_her_lead_in_is_said_first_then_she_goes_down_then_up_at_the_answer():
    # "show me Genesis 1 and read it": the call starts streaming at 0, her lead-in is in hand at 0.6 and said by 3.2,
    # the page's text comes back at 9.4
    w = World(events={0.6: lambda t: t.clause_kicked(), 3.2: lambda t: t.clause_done(), 9.4: lambda t: t.answer()})
    assert w.turn.tool("display") is True
    ops = _ops(w)
    assert ops[0][1:] == ("down", "display") and 3.2 <= ops[0][0] < 3.3      # after the lead-in, not before
    assert ops[1][1:] == ("up", "answer") and 9.4 <= ops[1][0] < 9.7
    assert len(ops) == 2


def test_no_lead_in_in_hand_she_goes_down_after_the_lead_wait():
    w = World(events={6.0: lambda t: t.answer()})
    w.turn.tool("web_read")
    ops = _ops(w)
    assert ops[0][1] == "down" and 1.5 <= ops[0][0] < 1.6
    assert ops[1][1:] == ("up", "answer")


def test_words_before_the_tool_already_said_she_goes_down_at_once():
    w = World(events={4.0: lambda t: t.end("done")})
    w.turn.clause_kicked()
    w.turn.clause_done()
    w.turn.tool("display")
    ops = _ops(w)
    assert ops[0][0] < 0.1 and ops[0][1] == "down" and ops[1][1:] == ("up", "done")


def test_a_tool_call_while_he_is_talking_does_not_move_her():
    w = World(hearing_from=0.0, events={5.0: lambda t: t.answer()})
    w.turn.tool("display")
    assert w.posts == []
    assert w.logs[-1] == {"event": "tool_work_skipped", "why": "he is speaking", "tool": "display"}


def test_he_speaks_while_she_is_down_she_comes_up_at_once():
    # "Crissa, stop" over her working film: the ear hears him at 5.0
    w = World(hearing_from=5.0, events={30.0: lambda t: t.answer()})
    w.turn.tool("display")
    ops = _ops(w)
    assert [o[1] for o in ops] == ["down", "up"] and ops[1][2] == "he speaks" and 5.0 <= ops[1][0] < 5.3
    w.turn.answer()
    w.turn.end("done")
    assert len(w.posts) == 2                                   # one up only


def test_the_answer_before_the_lead_in_ends_means_she_never_went_down():
    w = World(events={0.2: lambda t: t.clause_kicked(), 1.0: lambda t: t.answer(), 2.0: lambda t: t.clause_done()})
    w.turn.tool("display")
    assert w.posts == []


def test_one_down_per_round():
    # (W3, 2026-11-29: was one DOWN per turn; a later round now goes down again, test_wait_bridge_b2_20261129.py)
    w = World(events={1.0: lambda t: t.tool("web_read"), 3.0: lambda t: t.answer()})
    w.turn.tool("display")                                     # a second call inside the same round: nothing more
    assert [b["op"] for _, b in w.posts] == ["down", "up"]


def test_a_missing_player_is_no_fault_of_the_turn():
    def boom(body):
        raise OSError("refused")
    t = tw.Turn(post=boom, hearing=lambda: False, log=lambda ev: None, clock=lambda: 0.0, sleep=lambda s: None, spawn=False)
    t.clause_done()
    t.answered = False
    t.ended = True                                             # ended at once: the waiter returns
    t.tool("display")


# ---- the switch off = today ------------------------------------------------------------------------------------------------
def test_off_no_turn_no_thread_no_post_and_the_same_callback(monkeypatch):
    monkeypatch.delenv("HOUSE_TOOL_WORK_DOWN", raising=False)
    made = []
    tw.configure(lambda: made.append(1) or tw.Turn(post=lambda b: made.append(b)))
    assert tw.turn_start() is None and tw.TURN is None and made == []

    def cb(buf):
        return buf
    assert tw.on_answer(cb) is cb
    tw.tool("display")
    tw.clause_kicked()
    tw.clause_done()
    tw.turn_end("done")
    assert made == []


def test_on_the_hooks_drive_one_turn(monkeypatch):
    monkeypatch.setenv("HOUSE_TOOL_WORK_DOWN", "1")
    posts = []
    tw.configure(lambda: tw.Turn(post=lambda b: posts.append(b["op"]) or {}, hearing=lambda: False,
                                 clock=lambda: 0.0, sleep=lambda s: None, spawn=False))
    t = tw.turn_start()
    assert isinstance(t, tw.Turn)
    tw.clause_kicked()
    tw.clause_done()
    t.ended = False

    calls = []
    wrapped = tw.on_answer(lambda buf: calls.append(buf))
    # the waiter runs in the tool() call (spawn False) until the answer: answer from another "thread" is simulated by
    # ending the poll at once through the fake sleep
    t.sleep = lambda s: t.answer()
    tw.tool("display")
    assert posts == ["down", "up"]
    wrapped("Genesis 1. In the beginning")
    wrapped("Genesis 1. In the beginning God")
    assert calls == ["Genesis 1. In the beginning", "Genesis 1. In the beginning God"] and posts == ["down", "up"]
    tw.turn_end("done")
    assert tw.TURN is None
    tw.configure(None)


def test_the_bridge_calls_each_hook_once_where_the_turn_says_so():
    assert BRIDGE.count("tool_work.turn_start()") == 1 and BRIDGE.count('tool_work.turn_end("done")') == 1
    assert BRIDGE.count("tool_work.tool(name)") == 1 and BRIDGE.count("tool_work.clause_kicked()") == 1
    assert BRIDGE.count("tool_work.clause_done()") == 1 and BRIDGE.count("tool_work.on_answer(_delta)") == 1
    i = BRIDGE.index("        def _display_first(name: str) -> None:")
    assert BRIDGE.index("tool_work.tool(name)", i) < BRIDGE.index('            if kicked["v"]:\n                return', i)
    assert '_PLAYER + "/v1/tool-work"' in BRIDGE


class _Recorder:
    """Stands in for this turn's Turn inside a real crissa_reply: what the turn told it, in order."""

    def __init__(self):
        self.seen = []

    def tool(self, name):
        self.seen.append(("tool", name))

    def clause_kicked(self):
        self.seen.append(("kicked",))

    def clause_done(self):
        self.seen.append(("done",))

    def answer(self):
        self.seen.append(("answer",))

    def end(self, why="done"):
        self.seen.append(("end", why))


def test_a_real_display_turn_tells_the_turn_the_tool_and_then_the_answer(tmp_path, monkeypatch):
    """crissa_reply on the display intro test's fake stream: the display call streams in first, her lead-in is made, the
    page goes up, the answer's words come: the turn hears 'tool' before 'answer', once each."""
    H._agent(tmp_path, monkeypatch)
    monkeypatch.setenv("HOUSE_TOOL_WORK_DOWN", "1")
    rec = _Recorder()
    monkeypatch.setattr(tw, "TURN", rec)
    out, clauses = H._ask(monkeypatch, [])
    assert clauses == ["Putting a short pancake recipe up for you."] and "It's on the right." in out
    assert rec.seen == [("tool", "display"), ("answer",)]


def test_off_a_real_display_turn_is_todays(tmp_path, monkeypatch):
    H._agent(tmp_path, monkeypatch)
    monkeypatch.delenv("HOUSE_TOOL_WORK_DOWN", raising=False)
    monkeypatch.setattr(tw, "TURN", None)
    out, clauses = H._ask(monkeypatch, [])
    assert clauses == ["Putting a short pancake recipe up for you."] and "It's on the right." in out
