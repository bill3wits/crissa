"""B30 live faults F1 / F2 / F3 / F4 (his closing test 12-16 11:24-11:31): background brain work starts only when she is quiet;
one helper chat at a time while a conversation is open; one step per helpers job; a cut answer keeps its complete facts; the
reply log says how long the reply was. Fake clock and fake brain only: no port, no brain."""
from __future__ import annotations

import json
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "modules" / "tools"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import helpers_call, job_queue, quiet_state  # noqa: E402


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
    monkeypatch.setattr(quiet_state, "NOW", c.now)
    monkeypatch.setattr(quiet_state, "SLEEP", c.sleep)
    monkeypatch.setattr(quiet_state, "ON_AIR_FN", lambda: False)
    monkeypatch.setattr(quiet_state, "_tasks_first", lambda: False)
    monkeypatch.delenv("CRISSA_QUIET_START", raising=False)
    quiet_state.reset()
    yield c
    quiet_state.reset()


def test_quiet_when_nothing_was_fed(qs):
    assert quiet_state.why_not() == ""
    assert quiet_state.wait_quiet("x") == "passed"


def test_never_starts_between_two_lines_of_one_reply(qs):
    """The live fault: the reply is in flight, she is between line 3 and line 4, the Wall says on_air False: nothing may start."""
    quiet_state.turn_begin()
    quiet_state.line_begin(); quiet_state.line_end()       # line 3 ended; line 4 is drawing; the Wall is silent
    qs.t += 3                                               # past the settle: only the open reply holds now
    assert "in flight" in quiet_state.why_not()
    assert quiet_state.wait_quiet("helper", max_wait_s=20) == "cap"        # held to the cap, never released into the gap
    quiet_state.line_begin(); quiet_state.line_end()       # her last line ends
    quiet_state.turn_end()                                  # the reply is done ...
    assert "just ended" in quiet_state.why_not()            # ... and the last line has only just ended
    qs.t += 2.5
    assert quiet_state.why_not() == ""


def test_a_line_on_the_air_holds(qs):
    quiet_state.line_begin()
    assert quiet_state.why_not() == "she is on a line"
    quiet_state.line_end()


def test_he_was_just_heard_holds_a_few_seconds(qs):
    quiet_state.heard()
    assert quiet_state.why_not() == "he was just heard"
    qs.t += 5.5
    assert quiet_state.why_not() == ""


def test_the_walls_on_air_holds_too(qs, monkeypatch):
    monkeypatch.setattr(quiet_state, "ON_AIR_FN", lambda: True)
    assert quiet_state.why_not() == "she is on the air"


def test_released_when_the_reply_ends(qs):
    quiet_state.turn_begin()
    seen = []
    orig = qs.sleep

    def sleep(s):
        orig(s)
        if qs.t > 1003:
            quiet_state.turn_end()
        seen.append(qs.t)
    quiet_state.SLEEP = sleep
    assert quiet_state.wait_quiet("helper", max_wait_s=60) == "released"


def test_a_lost_turn_end_never_blocks_forever(qs):
    quiet_state.turn_begin()
    qs.t += 181
    assert quiet_state.why_not() == ""


def test_kill_switch(qs, monkeypatch):
    monkeypatch.setenv("CRISSA_QUIET_START", "0")
    quiet_state.turn_begin()
    assert quiet_state.why_not() == ""
    assert quiet_state.wait_quiet("x") == "off"
    assert quiet_state.width_for(3) == 3


def test_priority_tasks_skips(qs, monkeypatch):
    monkeypatch.setattr(quiet_state, "_tasks_first", lambda: True)
    quiet_state.turn_begin()
    assert quiet_state.wait_quiet("x") == "off"


def test_one_chat_at_a_time_while_a_conversation_is_open(qs):
    assert quiet_state.width_for(3) == 3                    # quiet session: helpers_max
    quiet_state.heard()
    assert quiet_state.width_for(3) == 1                    # a conversation is open
    qs.t += 91
    assert quiet_state.width_for(3) == 3                    # he has been quiet 90 s
    quiet_state.turn_begin()
    assert quiet_state.width_for(3) == 1


def test_helpers_run_one_at_a_time_in_an_open_session(qs, tmp_path, monkeypatch):
    """Three documents, helpers_max 3, a conversation open: never two chats at the same moment."""
    d = tmp_path / "documents"
    d.mkdir()
    for n in "abc":
        (d / ("%s.txt" % n)).write_text("Purchase price: $9,600,000\n", encoding="utf-8")
    monkeypatch.setenv("CRISSA_HELPERS", "1")
    monkeypatch.setattr(job_queue, "HELPERS_MAX_FALLBACK", 3, raising=False)
    quiet_state.heard()
    live, peak, lock = [0], [0], threading.Lock()

    def ask(msgs):
        with lock:
            live[0] += 1
            peak[0] = max(peak[0], live[0])
        import time as _t
        _t.sleep(0.05)
        with lock:
            live[0] -= 1
        return json.dumps({"facts": [], "not_found": ["x"]})
    jobs = [{"document": str(d / ("%s.txt" % n)), "brief": "price"} for n in "abc"]
    cfg = helpers_call.config()
    cfg["helpers_max"] = 3
    r = helpers_call.run_helpers(jobs, roots=[d], ask=ask, cfg=cfg, user=True, gate=None, heat=lambda: {})
    assert r["ok"] and peak[0] == 1
    quiet_state.reset()
    live[0] = peak[0] = 0
    r = helpers_call.run_helpers(jobs, roots=[d], ask=ask, cfg=cfg, user=True, gate=None, heat=lambda: {})
    assert peak[0] > 1                                      # a quiet session fans out


def test_helper_chat_waits_on_the_quiet_gate(qs, tmp_path, monkeypatch):
    """The gate object passes at once (the old gate saw 'not on the air'); the quiet state still holds the chat."""
    d = tmp_path / "documents"
    d.mkdir()
    (d / "m.txt").write_text("Purchase price: $9,600,000\n", encoding="utf-8")
    monkeypatch.setenv("CRISSA_HELPERS", "1")
    quiet_state.turn_begin()
    asked = []

    class Pass:
        def admit(self, **k):
            return type("A", (), {"outcome": "passed"})()

    def ask(msgs):
        asked.append(quiet_state.why_not())
        return json.dumps({"facts": [], "not_found": ["x"]})
    orig = qs.sleep

    def sleep(s):
        orig(s)
        if qs.t > 1010:
            quiet_state.turn_end()
    quiet_state.SLEEP = sleep
    cfg = helpers_call.config()
    r = helpers_call.run_helper("price", str(d / "m.txt"), roots=[d], ask=ask, cfg=cfg, user=True, gate=Pass())
    assert r["ok"] and len(asked) == 1
    assert qs.t > 1010                                      # it waited for the reply to end


def test_job_queue_gate_wait_uses_the_quiet_state(qs, monkeypatch):
    quiet_state.turn_begin()
    monkeypatch.setattr(job_queue, "_gate", lambda: type("G", (), {"admit": lambda self, **k: None})())
    monkeypatch.setenv("CRISSA_JOB_QUIET_MAX_WAIT_S", "6")
    job_queue.gate_wait("helpers-job-1")
    assert qs.t >= 1006                                     # held to the cap (the turn never ended)


# ---- F2: one step ------------------------------------------------------------------------------------------------
def test_helpers_job_is_one_step_whatever_the_brain_lists(tmp_path, monkeypatch):
    monkeypatch.setattr(job_queue, "HOME", tmp_path)
    monkeypatch.setenv("CRISSA_JOB_QUEUE", "1")
    job_queue.reset_for_tests()
    runs = []
    job_queue.register_kind("helpers", lambda job, i, t: runs.append(i) or "ok", default_steps=lambda a: ["Helpers read all"],
                            uses_brain=False, one_step=True)
    jid = job_queue.enqueue("helpers", {"jobs": []}, ["a", "b", "c", "d", "e", "f"])
    assert [s["title"] for s in job_queue.status(jid)["steps"]] == ["Helpers read all"]
    job_queue.drain()
    assert runs == [0]
    monkeypatch.setenv("CRISSA_JOB_ONE_STEP", "0")                       # the undo
    jid = job_queue.enqueue("helpers", {"jobs": []}, ["a", "b"])
    assert len(job_queue.status(jid)["steps"]) == 2
    job_queue.reset_for_tests()


def test_helpers_kind_is_registered_one_step(tmp_path, monkeypatch):
    monkeypatch.setattr(job_queue, "HOME", tmp_path)
    monkeypatch.setenv("CRISSA_JOB_QUEUE", "1")
    job_queue.reset_for_tests()
    assert helpers_call.register_on(job_queue)
    assert job_queue._KINDS["helpers"]["one_step"] is True
    job_queue.reset_for_tests()


# ---- F3: a cut answer keeps its complete facts -------------------------------------------------------------------------
CUT = ('{"facts": [{"fact": "Price", "figure": "$9,600,000", "place": "line 1", "quote": "Purchase price: $9,600,000"},\n'
       '{"fact": "NOI", "figure": "$624,000", "place": "line 2", "quote": "Net operating income: $624,000"},\n'
       '{"fact": "Occupancy", "figure": "94')


def test_a_cut_answer_keeps_its_complete_facts():
    o = helpers_call._json_obj(CUT)
    assert o and o["salvaged"] and [f["fact"] for f in o["facts"]] == ["Price", "NOI"]
    assert helpers_call._json_obj("```json\n" + CUT) ["salvaged"]
    assert helpers_call._json_obj('{"facts": [], "not_found": []}') == {"facts": [], "not_found": []}
    assert helpers_call._json_obj("no json here") is None


def test_salvage_off_switch(monkeypatch):
    monkeypatch.setenv("CRISSA_HELPERS_SALVAGE", "0")
    assert helpers_call._json_obj(CUT) is None


def test_run_helper_keeps_the_facts_of_a_cut_answer_and_says_so(tmp_path, monkeypatch):
    d = tmp_path / "documents"
    d.mkdir()
    (d / "m.txt").write_text("Purchase price: $9,600,000\nNet operating income: $624,000\nOccupancy: 94.5%\n", encoding="utf-8")
    monkeypatch.setenv("CRISSA_HELPERS", "1")
    r = helpers_call.run_helper("price", str(d / "m.txt"), roots=[d], ask=lambda m: CUT, cfg=helpers_call.config(), user=True, gate=None)
    assert r["ok"] and len(r["facts"]) == 2 and r["cut"] and any("cut at the token limit" in n for n in r["notes"])


def test_calculate_given_as_text_false_is_false(tmp_path, monkeypatch):
    d = tmp_path / "documents"
    d.mkdir()
    (d / "m.txt").write_text("Purchase price: $9,600,000\n", encoding="utf-8")
    monkeypatch.setenv("CRISSA_HELPERS", "1")
    seen = []
    monkeypatch.setattr(helpers_call, "run_helper", lambda brief, doc, **k: seen.append(k["tools"]) or {
        "ok": True, "facts": [], "unverified": [], "calcs": [], "not_found": [], "file": "m.txt", "document": doc, "cut": False,
        "seconds": 0, "waited_s": 0, "notes": [], "error": "", "parts": 1})
    helpers_call.run_helpers([{"document": "m.txt", "brief": "x", "calculate": "False"},
                              {"document": "m.txt", "brief": "x", "calculate": "True"}], cfg=helpers_call.config(), user=True, gate=None,
                             heat=lambda: {})
    assert sorted(len(t) for t in seen) == [1, 2]


# ---- F4: the log keeps 240 chars of a reply; it now says the whole length ----------------------------------------------
def test_reply_event_carries_the_whole_length():
    src = (ROOT / "modules" / "ear" / "crissa_bridge" / "ear_bridge.py").read_text(encoding="utf-8")
    assert '"reply": reply[:240],\n            "reply_chars": len(reply)' in src


def test_bridge_feeds_the_quiet_state():
    src = (ROOT / "modules" / "ear" / "crissa_bridge" / "ear_bridge.py").read_text(encoding="utf-8")
    for needle in ("quiet_state.turn_begin()", "quiet_state.turn_end()", "quiet_state.line_begin()", "quiet_state.line_end()",
                   "quiet_state.heard()", "quiet_state.LOG = _log"):
        assert src.count(needle) == 1, needle
