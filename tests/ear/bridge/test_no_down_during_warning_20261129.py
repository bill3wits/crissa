"""NEVER HEADS-DOWN WHILE SHE WARNS (builder B2 for foreman ff, 2026-11-29). Candidate B's pre-check round 2, warn-yes,
the scratch kit's bridge.log: 11:05:26 DOWN (round 1, the 9 s web_search); 11:05:30 UP "he speaks" (his remark begins);
11:05:31 work_warning start; 11:05:31 the search returns and round 2 (web_read) begins: DOWN posted (W3) in the middle of
her warning; 11:05:32 her warning line on the air brings her UP ('warning'). The same in warn-no, warn-silence, warn-stop.
With the warning holding no new DOWN goes out; his NO / silence decides (redown)."""
from __future__ import annotations

from crissa_bridge import tool_work as tw
from crissa_bridge import work_warning as ww


class World:
    def __init__(self, blocked, hearing_from=None, events=None):
        self.t, self.posts, self.logs = 100.0, [], []
        self.events = dict(events or {})
        self.hearing_from = hearing_from
        self.turn = tw.Turn(post=self.post, hearing=self.hearing, log=self.logs.append, clock=lambda: self.t,
                            sleep=self.sleep, spawn=False, air=None, blocked=blocked)

    def post(self, body):
        self.posts.append((round(self.t - 100.0, 2), dict(body)))
        return {"ok": True}

    def hearing(self):
        return self.hearing_from is not None and self.hearing_from[0] <= self.t - 100.0 < self.hearing_from[1]

    def sleep(self, s):
        self.t += s
        for at in sorted(k for k in self.events if self.t - 100.0 >= k):
            self.events.pop(at)(self.turn)
        if self.t - 100.0 > 120:
            raise AssertionError("the waiter never finished")


def _ops(w):
    return [(b["op"], b.get("tool") if b["op"] == "down" else b.get("why")) for _, b in w.posts]


def test_the_log_sequence_today_a_later_round_goes_down_in_the_middle_of_her_warning():
    warning = {"on": False}
    w = World(blocked=None, hearing_from=(4.0, 5.0))           # base: nothing tells the turn about the warning
    w.turn.clause_done()
    w.turn.tool("web_search")                                  # 0.0 DOWN; 4.0 he speaks -> UP; the waiter ends
    w.t += 1.0                                                 # his remark ends
    warning["on"] = True                                       # 5.0 work_warning start
    w.events = {10.0: lambda t: t.end("done")}
    w.turn.tool("web_read", new_round=True)                    # 5.0 round 2 begins
    assert _ops(w)[:3] == [("down", "web_search"), ("up", "he speaks"), ("down", "web_read")]


def test_on_no_down_while_her_warning_holds_and_his_no_brings_it_back():
    warning = {"on": False}
    w = World(blocked=lambda: warning["on"], hearing_from=(4.0, 5.0))
    w.turn.clause_done()
    w.turn.tool("web_search")
    w.t += 1.0                                                 # his remark ends
    warning["on"] = True
    w.turn.tool("web_read", new_round=True)                    # round 2 during the warning: nothing moves
    assert _ops(w) == [("down", "web_search"), ("up", "he speaks")]
    assert w.logs[-1] == {"event": "tool_work_skipped", "why": "her warning holds", "tool": "web_read"}
    w.events = {20.0: lambda t: t.end("done")}
    # (Desk.run calls redown while the warning still holds: its own reason passes the hold)
    assert w.turn.redown("work warning: no") is True           # his NO (or silence): down again for the running round
    assert _ops(w)[2] == ("down", "web_read") and w.posts[2][1]["reason"] == "work warning: no"
    assert _ops(w)[-1] == ("up", "done")


def test_the_bridge_tells_the_turn_about_the_warning():
    from pathlib import Path
    src = (Path(tw.__file__).with_name("ear_bridge.py")).read_text(encoding="utf-8")
    assert "blocked=lambda: work_warning.STATE.listening()" in src
    d = ww.Desk()
    d.turn_start("x", 1)
    assert d.listening() is False
    d.tool("web_search")
    d.lead_in_said("Searching.")
    assert d.fire() and d.listening() is True
