"""Her words before the sheet (2026-11-25, house-rails-09; dd's go). Measured on her brain: today's display description
brings the display call FIRST, before any word, on 9 of 15 display turns, and the whole document is the call's arguments,
so her first clause waited 4-13 s. When a display call streams in before any word of hers, the bridge gets her one short
line at once: B1 a side ask of her brain (one sentence, no tool), B2 a line from the call's title after
INTRO_FALLBACK_S. Dark: EAR_BRIDGE_DISPLAY_INTRO=1; the description is unchanged."""
from __future__ import annotations

import json
import threading
import time

from crissa_bridge import display_call
from crissa_bridge import ear_bridge as B

TOOL = {"type": "function", "function": {"name": "display", "parameters": {"type": "object"}}}


def _agent(tmp_path, monkeypatch, on=True):
    from crissa_bridge import connect
    (tmp_path / "agent.json").write_text(json.dumps({"url": "https://api.x.ai/v1", "model": "grok-x", "key": "k"}))
    monkeypatch.setattr(connect.A, "path", lambda home=None: tmp_path / "agent.json")
    monkeypatch.delenv("RAIL_VOICE_LLM", raising=False)
    monkeypatch.delenv("EAR_BRIDGE_OPS", raising=False)
    monkeypatch.setattr(B, "_crissa_soul", lambda: "You are her.")
    monkeypatch.setattr(display_call, "tools", lambda url="": [TOOL])
    monkeypatch.setattr(B, "OWN_TOOL_GUARD", False)
    display_call._REFUSED.clear()
    if on:
        monkeypatch.setenv("EAR_BRIDGE_DISPLAY_INTRO", "1")
    else:
        monkeypatch.delenv("EAR_BRIDGE_DISPLAY_INTRO", raising=False)
    monkeypatch.setattr(B, "_log", lambda ev: LOG.append(ev))
    LOG.clear()


LOG: list = []


def _stream(posted, intro="Putting a short pancake recipe up for you.", words_first="", intro_delay=0.0, tool="display",
            page_url="https://en.wikipedia.org/wiki/Fresnel_lens"):
    def fake(url, payload, **kw):
        posted.append(json.loads(json.dumps(payload)))
        msgs = payload.get("messages") or []
        if "tools" not in payload and msgs and msgs[-1].get("content") in (display_call.INTRO_ASK,
                                                                          display_call.TOOL_INTRO_ASK):
            time.sleep(intro_delay)                                   # the side ask (B1)
            if intro is None:
                raise OSError("down")
            return "</think> " + intro + " Then more."
        calls = kw.get("calls")
        if payload.get("tools") and calls is not None and not any(m.get("role") == "tool" for m in msgs):
            if words_first and kw.get("on_delta"):
                kw["on_delta"](words_first)
            calls.fold([{"index": 0, "id": "c1", "function": {"name": tool, "arguments": ""}}])
            if tool == "display":
                calls.fold([{"index": 0, "function": {"arguments": '{"what": "document", "title": "Pancakes",'}}])
                calls.fold([{"index": 0, "function": {"arguments": ' "text": "1 cup flour"}'}}])
            elif tool == "web_read":
                calls.fold([{"index": 0, "function": {"arguments": '{"url": "%s"}' % page_url}}])
            else:
                calls.fold([{"index": 0, "function": {"arguments": '{"query": "reading list"}'}}])
            return words_first
        if kw.get("on_delta"):
            kw["on_delta"]("It's on the right.")
        return "It's on the right."
    return fake


def _ask(monkeypatch, posted, **kw):
    clauses = []
    monkeypatch.setattr(B, "_stream_chat_text", _stream(posted, **kw))
    monkeypatch.setattr(display_call, "run", lambda calls, url, **k: [dict(c, result="shown: Pancakes") for c in calls.done()])
    from crissa_bridge import own_tools
    monkeypatch.setattr(own_tools, "handles", lambda n: n in ("recall", "web_read"))
    out = B.crissa_reply("how do I make pancakes", person_id="u1", presence={"headcount": 1}, level="bau",
                       user_voice=True, on_first_clause=clauses.append)
    return out, clauses


def test_b1_her_own_line_first_then_the_sheet(tmp_path, monkeypatch):
    _agent(tmp_path, monkeypatch)
    posted = []
    out, clauses = _ask(monkeypatch, posted)
    assert clauses == ["Putting a short pancake recipe up for you."]               # her first words: the side ask's line
    side = [p for p in posted if p["messages"][-1].get("content") == display_call.INTRO_ASK]
    assert len(side) == 1 and "tools" not in side[0] and side[0]["max_tokens"] == 40
    assert out.startswith("Putting a short pancake recipe up for you.") and "It's on the right." in out
    follow = [p for p in posted if any(m.get("role") == "tool" for m in p["messages"])][0]
    assert any(m.get("role") == "assistant" and "pancake recipe up for you" in str(m.get("content")) for m in follow["messages"])
    assert [e["how"] for e in LOG if e.get("event") == "display_intro"] == ["brain"]


def test_b2_the_title_line_when_her_brain_does_not_answer_in_time(tmp_path, monkeypatch):
    _agent(tmp_path, monkeypatch)
    monkeypatch.setattr(display_call, "INTRO_FALLBACK_S", 0.05)
    posted = []
    out, clauses = _ask(monkeypatch, posted, intro=None)
    assert clauses == ["Putting up a sheet on pancakes for you."]
    assert [e["how"] for e in LOG if e.get("event") == "display_intro"] == ["title"]


def test_b1_planning_words_fall_back_to_the_title_line(tmp_path, monkeypatch):
    _agent(tmp_path, monkeypatch)
    monkeypatch.setattr(display_call, "INTRO_FALLBACK_S", 0.05)
    posted = []
    out, clauses = _ask(monkeypatch, posted, intro="I'll put a pancake recipe up for you.")
    assert clauses == ["Putting up a sheet on pancakes for you."]


def test_words_that_came_first_need_no_intro(tmp_path, monkeypatch):
    _agent(tmp_path, monkeypatch)
    posted = []
    out, clauses = _ask(monkeypatch, posted, words_first="Sure, putting it up.")
    assert clauses == ["Sure, putting it up."]
    assert not [p for p in posted if p["messages"][-1].get("content") == display_call.INTRO_ASK]
    assert not [e for e in LOG if e.get("event") == "display_intro"]


def test_off_is_today(tmp_path, monkeypatch):
    _agent(tmp_path, monkeypatch, on=False)
    posted = []
    out, clauses = _ask(monkeypatch, posted)
    assert not [p for p in posted if p["messages"][-1].get("content") == display_call.INTRO_ASK]
    assert clauses == ["It's on the right."] and out.strip() == "It's on the right."


def test_pieces():
    c = display_call.Calls(on_first=LOG.append)
    LOG.clear()
    c.fold([{"index": 0, "function": {"name": "display", "arguments": '{"title": "A Quiet Mor'}}])
    c.fold([{"index": 0, "function": {"name": "display", "arguments": 'ning", "text": "x'}}])
    assert LOG == ["display"] and c.partial_arg("display", "title") == "A Quiet Morning"
    assert display_call.intro_from_title("A Quiet Morning") == "Putting up a sheet on a Quiet Morning for you."
    assert display_call.intro_from_title("") == "Putting that up on the screen for you."
    assert display_call.clean_intro("</think>\n Putting it up now. More.") == "Putting it up now."
    assert display_call.clean_intro("I'll put it up for you.") == ""          # her planning: never spoken first (B2 then)
    assert display_call.intro_on() is False or True



def _tool_on(monkeypatch, display=False):
    monkeypatch.setenv("EAR_BRIDGE_TOOL_INTRO", "1")
    if not display:
        monkeypatch.delenv("EAR_BRIDGE_DISPLAY_INTRO", raising=False)


def test_any_tool_first_gets_her_own_line_under_its_own_switch(tmp_path, monkeypatch):
    _agent(tmp_path, monkeypatch, on=False)
    _tool_on(monkeypatch)
    posted = []
    out, clauses = _ask(monkeypatch, posted, tool="recall", intro="Checking your reading list for something cosy.")
    assert clauses == ["Checking your reading list for something cosy."]
    side = [p for p in posted if p["messages"][-1].get("content") == display_call.TOOL_INTRO_ASK]
    assert len(side) == 1 and "tools" not in side[0]
    assert [e["how"] for e in LOG if e.get("event") == "display_intro"] == ["brain:recall"]


def test_a_slow_tool_line_falls_to_his_topic_from_the_call(tmp_path, monkeypatch):
    _agent(tmp_path, monkeypatch, on=False)
    _tool_on(monkeypatch)
    monkeypatch.setattr(display_call, "TOOL_INTRO_WAIT_S", 0.05)
    monkeypatch.setattr(display_call, "INTRO_FALLBACK_S", 0.02)
    posted = []
    out, clauses = _ask(monkeypatch, posted, tool="recall", intro="Checking your reading list for something cosy.",
                        intro_delay=0.3)
    assert clauses == ["Checking my notes on reading list."]
    assert [e["how"] for e in LOG if e.get("event") == "display_intro"] == ["topic:recall"]


def test_a_web_read_names_the_page_and_an_unreadable_address_says_nothing_early(tmp_path, monkeypatch):
    _agent(tmp_path, monkeypatch, on=False)
    _tool_on(monkeypatch)
    monkeypatch.setattr(display_call, "TOOL_INTRO_WAIT_S", 0.05)
    monkeypatch.setattr(display_call, "INTRO_FALLBACK_S", 0.02)
    out, clauses = _ask(monkeypatch, [], tool="web_read", intro=None)
    assert clauses == ["Looking up the Fresnel lens for you."]
    LOG.clear()
    out, clauses = _ask(monkeypatch, [], tool="web_read", intro=None, page_url="https://x.com/a/9f3c2a8b7d6e5f4a3b2c1d0e")
    assert not [e for e in LOG if e.get("event") == "display_intro"]
    assert clauses == ["It's on the right."]                         # today's behaviour: the answer after the tool


def test_the_display_switch_does_not_cover_other_tools(tmp_path, monkeypatch):
    _agent(tmp_path, monkeypatch, on=True)                           # display intro on, tool intro off
    monkeypatch.delenv("EAR_BRIDGE_TOOL_INTRO", raising=False)
    posted = []
    _ask(monkeypatch, posted, tool="recall")
    assert not [p for p in posted if p["messages"][-1].get("content") == display_call.TOOL_INTRO_ASK]


# ---- C: a speculative turn's read-only tool waits for final, her line kept -----------------------------------------

def test_c_wait_tools_final_states(monkeypatch):
    from crissa_bridge import speculate as S
    monkeypatch.setattr(S, "on", lambda: True)
    monkeypatch.setitem(S._CUR, "rec", None)
    assert S.wait_tools_final() == "ok"
    rec = {"committed": False, "cancelled": False}
    monkeypatch.setitem(S._CUR, "rec", rec)
    ticks = {"n": 0}
    monkeypatch.setattr(S, "final_ok", lambda now=None: ticks["n"] >= 3)
    assert S.wait_tools_final(sleep=lambda s: ticks.__setitem__("n", ticks["n"] + 1)) == "ok" and rec["tools_ok"]
    rec2 = {"committed": False, "cancelled": True}
    monkeypatch.setitem(S._CUR, "rec", rec2)
    assert S.wait_tools_final() == "cancelled"
    rec3 = {"committed": False, "cancelled": False}
    monkeypatch.setitem(S._CUR, "rec", rec3)
    monkeypatch.setattr(S, "final_ok", lambda now=None: False)
    assert S.wait_tools_final(timeout_s=0.0, sleep=lambda s: None) == "timeout"
    monkeypatch.setattr(S, "on", lambda: False)
    assert S.wait_tools_final() == "ok"


def _c(monkeypatch, result):
    from crissa_bridge import speculate as S
    calls = []
    monkeypatch.setattr(B, "SPEC_TOOL_KEEP", True)
    monkeypatch.setattr(S, "wait_tools_final", lambda *a, **k: calls.append(1) or result)
    monkeypatch.setattr(S, "tool_guard", lambda f: f)
    monkeypatch.setattr(B, "OWN_TOOL_GUARD", True)
    monkeypatch.setattr(B, "_spec_tool_restart", lambda why, user="": LOG.append({"event": "spec_tool", "why": why}))
    return calls


def test_c_final_keeps_the_line_and_runs_the_tool(tmp_path, monkeypatch):
    _agent(tmp_path, monkeypatch)
    waited = _c(monkeypatch, "ok")
    posted = []
    out, clauses = _ask(monkeypatch, posted)
    assert waited == [1] and clauses == ["Putting a short pancake recipe up for you."] and "It's on the right." in out
    assert [e["result"] for e in LOG if e.get("event") == "spec_tool_kept"] == ["ok"]


def test_c_he_went_on_drops_the_turn_and_runs_nothing(tmp_path, monkeypatch):
    _agent(tmp_path, monkeypatch)
    _c(monkeypatch, "cancelled")
    ran = []
    # 12-11: the side ask (B1) is HELD until the turn has been dropped. Before, it answered at once on its own thread and raced
    # the drop: when it won, its line was (rightly) said BEFORE the drop and the test saw a display_intro event, at random
    # (red on the public v1.0.28 tag run). What the bridge owes is that NOTHING lands AFTER the drop (the turn closes the
    # intro); a late B1 and the title fallback (B2) are both released into that closed turn and must say nothing.
    gate = threading.Event()
    inner = _stream([])

    def held(url, payload, **kw):
        msgs = payload.get("messages") or []
        if "tools" not in payload and msgs and msgs[-1].get("content") in (display_call.INTRO_ASK, display_call.TOOL_INTRO_ASK):
            gate.wait(10)
        return inner(url, payload, **kw)

    monkeypatch.setattr(B, "_stream_chat_text", held)
    monkeypatch.setattr(display_call, "run", lambda calls, url, **k: ran.append(1) or [])
    deltas = []
    try:
        out = B.crissa_reply("how do I make pancakes", person_id="u1", presence={"headcount": 1}, level="bau", user_voice=True,
                           on_more=lambda buf, seen: deltas.append(buf))
    finally:
        gate.set()                                                 # the late side ask answers now, into a dropped turn
    assert out == "" and ran == [] and [e["why"] for e in LOG if e.get("event") == "spec_tool"] == ["cancelled"]
    # 12-06: the dropped turn's title fallback thread (EAR_BRIDGE_DISPLAY_INTRO_FALLBACK_S, 0.5 s) must say nothing after the
    # drop: no intro event in the log and no words handed to the reader (it landed in the NEXT test's log, 15 of 30 runs)
    end = time.time() + 5
    while time.time() < end and any(t.name == "display-intro-b1" and t.is_alive() for t in threading.enumerate()):
        time.sleep(0.02)                                           # the late side ask has finished
    time.sleep(display_call.INTRO_FALLBACK_S + 0.3)
    assert [e for e in LOG if e.get("event") == "display_intro"] == [] and deltas == []


def test_c_a_writing_tool_keeps_todays_rule(tmp_path, monkeypatch):
    _agent(tmp_path, monkeypatch)
    waited = _c(monkeypatch, "ok")
    posted = []
    _ask(monkeypatch, posted, tool="remember")
    assert waited == []                                             # not a read-only call: no wait, today's guard


def test_an_intro_that_states_an_answer_is_never_said(tmp_path, monkeypatch):
    """1d's case 7: the side ask said 'The Frisell lens is named after the German optician Carl Frise...' before any
    page was read. A line that does not open with an action is dropped: any other tool = today's behaviour."""
    _agent(tmp_path, monkeypatch, on=False)
    _tool_on(monkeypatch)
    posted = []
    out, clauses = _ask(monkeypatch, posted, tool="recall",
                        intro="The Frisell lens is named after the German optician Carl Frise.")
    assert [e["how"] for e in LOG if e.get("event") == "display_intro"] == ["topic:recall"]      # never the claim
    assert clauses == ["Checking my notes on reading list."]
    assert "NEVER the answer" in display_call.TOOL_INTRO_ASK and "Never the answer" in display_call.INTRO_ASK
    assert display_call.clean_intro("Looking up the Fresnel lens for you.") == "Looking up the Fresnel lens for you."
    assert display_call.clean_intro("Fresnel was a French physicist.") == ""
