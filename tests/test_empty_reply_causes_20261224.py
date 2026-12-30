"""b31 12-24 THE EMPTY-REPLY LINE, CAUSE BY CAUSE (CRISSA_EMPTY_REPLY_CURES, default 1; empty_reply.py).

'I heard you, but I have nothing useful to say.' was one line for five different things. The record of one installed Wall
(11-08 to 12-24, 51 logged rows): 46 were turns the listener's own next words had already stopped (never spoken, but the line
was built, logged as the reply and could be collected into the cut to-do), 4 were tool turns that ended with no words (the job
hold asked again), 1 was spoken: the brain worked 14 s and sent no word and no call ('Yes, please.', 12-16 16:09).

Each case below reproduces one road to that line with a stand-in brain (no network), then proves its cure:
  STOPPED       a stopped turn with no words owes nothing: '' (no line, nothing collected)
  NO WORDS      the brain sent no word and no call: asked ONCE more, the same request; silent twice = a plain line
  AFTER A TOOL  the words written after the last tool round are the answer even when they begin 'I'll' / 'Let me'
  WRITTEN FORM  a reply that is only a table or a code block: asked once to say it in sentences; else a plain line
  AFTER WORK    tools ran, the job hold asked again, still no words: a plain line that says so
The callout trim (the second `return` site) cannot empty a reply on this road: shown at the end."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(os.environ.get("HOUSE_TEST_BRIDGE_ROOT") or Path(__file__).resolve().parents[1])
for p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from crissa_bridge import display_call  # noqa: E402
from crissa_bridge import ear_bridge as eb  # noqa: E402
from crissa_bridge import own_tools  # noqa: E402

EMPTY = "I heard you, but I have nothing useful to say."
TOOL = {"type": "function", "function": {"name": "display", "description": "Shows a page.", "parameters": {"type": "object"}}}
TABLE = "| Item | Value |\n|---|---|\n| Net operating income | 1,200,000 |\n| Cap rate | 5.5% |"
CODE = "```json\n{\"noi\": 1200000, \"cap_rate\": 0.055}\n```"
SWITCH = "CRISSA_EMPTY_REPLY_CURES"


def _er():
    from crissa_bridge import empty_reply
    return empty_reply


@pytest.fixture
def rig(monkeypatch):
    """A stand-in brain: st['script'] is a list of replies, one per ask (the last repeats); a reply is text, or a dict
    {text, call: tool name, finish: finish_reason}. Every request body is kept in st['asks']."""
    st = {"logs": [], "asks": [], "script": [""], "kw": []}

    def brain(url, payload, **kw):
        if payload.get("max_tokens") == 40 and "tools" not in payload:
            return ""                                       # a short side ask for a lead-in line: not a step of the script
        st["asks"].append(json.loads(json.dumps(payload, default=str)))
        st["kw"].append(kw)
        step = st["script"][min(len(st["asks"]), len(st["script"])) - 1]
        step = step if isinstance(step, dict) else {"text": step}
        text = step.get("text", "")
        if kw.get("meta") is not None:
            kw["meta"]["finish_reason"] = step.get("finish", "stop")
        if step.get("call") and kw.get("calls") is not None:
            kw["calls"].fold([{"index": 0, "id": "c%d" % len(st["asks"]),
                               "function": {"name": step["call"], "arguments": '{"what": "document", "title": "Rent roll", "text": "x"}'}}])
        if kw.get("on_delta") and text:
            kw["on_delta"](text)
        return text
    monkeypatch.setattr(eb, "_stream_chat_text_raw", brain)
    monkeypatch.setattr(eb, "_log", st["logs"].append)
    monkeypatch.setattr(eb, "_crissa_soul", lambda: "You are the agent.")
    monkeypatch.setattr(eb, "OWN_TOOL_GUARD", False)
    monkeypatch.setattr(eb, "NEVER_EMPTIED", True)                 # the shipped value (config/crissa-wall-defaults.json)
    monkeypatch.setattr(eb, "SAY_KEEPS", True)
    monkeypatch.setattr(display_call, "tools", lambda url="": [TOOL])
    monkeypatch.setattr(display_call, "run", lambda calls, url, **k: [dict(c, result="shown: Rent roll") for c in calls.done()])
    monkeypatch.setattr(own_tools, "handles", lambda n: False)
    monkeypatch.setattr(eb, "_gateway", lambda p: {"profile": "crissa", "url": "http://127.0.0.1:9/v1", "key": "",
                                                   "model": "m", "voice": "v", "session_header": ""})
    display_call._REFUSED.clear()
    for name in (SWITCH, "EAR_BRIDGE_JOB_HOLD", "EAR_BRIDGE_DISPLAY_INTRO", "EAR_BRIDGE_TOOL_INTRO"):
        monkeypatch.delenv(name, raising=False)
    return st


def _turn(ask="What is the cap rate?", **kw):
    rm: dict = {}
    out = eb.crissa_reply(ask, person_id="u", presence={"headcount": 1, "people": []}, level="bau", user_voice=True,
                        reply_meta=rm, on_more=lambda b, s: None, **kw)
    return out, rm


def _rows(rig, event):
    return [e for e in rig["logs"] if e.get("event") == event]


# ---- STOPPED: the listener's own words ended the turn before a word came -----------------------------------------------
def test_a_stopped_turn_with_no_words_says_nothing(rig):
    out, _ = _turn(stop=lambda: True)
    assert out != EMPTY                                     # the record: 46 of 47 logged rows were this, built then thrown away
    assert out == ""
    assert len(rig["asks"]) == 1                            # and it is not asked again
    row = _rows(rig, "empty_reply")[-1]
    assert row["cause"] == "stopped" and row["how"] == "nothing_owed"


def test_a_turn_stopped_after_its_lead_in_says_nothing(rig, monkeypatch):
    """12-21 09:25:40: 'Let me check what is in the folder first.', a tool round, then the listener's voice: the line was built for a dead turn."""
    rig["script"] = [{"text": "Let me check what is in the folder first.", "call": "display"}, ""]
    stopped = {"v": False}

    def run(calls, url, **k):
        stopped["v"] = True                                 # the listener's words arrive while the tool runs
        return [dict(c, result="shown: Rent roll") for c in calls.done()]
    monkeypatch.setattr(display_call, "run", run)
    out, _ = _turn(stop=lambda: stopped["v"])
    assert out != EMPTY and out == ""


# ---- NO WORDS: the brain sent no word and no call ----------------------------------------------------------------------
def test_no_words_from_the_brain_is_asked_once_more_the_same_request(rig):
    rig["script"] = [{"text": "", "finish": "length"}, "The cap rate is five and a half percent."]
    out, _ = _turn()
    assert out != EMPTY                                     # 12-16 16:09 'Yes, please.': 14 s of work, then the empty line aloud
    assert out == "The cap rate is five and a half percent."
    assert len(rig["asks"]) == 2 and rig["asks"][0] == rig["asks"][1]       # the same request: no new words to the brain
    row = _rows(rig, "empty_reply_reask")[-1]
    assert row["finish"] == "length" and row["got"] == "words"
    assert not _rows(rig, "empty_reply")


def test_a_think_block_alone_is_no_words(rig):
    rig["script"] = ["<think>the user wants the cap rate</think>", "It is five and a half percent."]
    out, _ = _turn()
    assert out == "It is five and a half percent."


def test_the_second_ask_may_call_a_tool(rig):
    rig["script"] = ["", {"text": "", "call": "display"}, "It is on the screen."]
    out, rm = _turn()
    assert "It is on the screen." in str(out) and rm.get("tools_ran") == ["display"]


def test_silent_twice_is_one_plain_line_and_never_a_third_ask(rig):
    rig["script"] = [""]
    out, _ = _turn()
    assert out != EMPTY
    assert out == _er().NO_ANSWER_LINE
    assert len(rig["asks"]) == 2
    row = _rows(rig, "empty_reply")[-1]
    assert row["cause"] == "no_output" and row["how"] == "no_answer_line" and row["asked_again"] is True


def test_a_refusal_in_the_stream_is_not_asked_again(rig, monkeypatch):
    monkeypatch.setattr(eb, "finish_refused", lambda meta: (meta or {}).get("finish_reason") == "content_filter")
    rig["script"] = [{"text": "", "finish": "content_filter"}]
    out, _ = _turn()
    assert len(rig["asks"]) == 1 and out == eb.declined_reply(None)         # the declined line, as before


# ---- AFTER A TOOL: the words after the last tool round are the answer ---------------------------------------------------
def test_the_answer_after_a_tool_is_spoken_even_when_it_begins_i_will(rig):
    rig["script"] = [{"text": "", "call": "display"}, "I'll leave it up while you read."]
    out, _ = _turn("Put the rent roll on the screen.")
    assert out != EMPTY                                     # the planning rule took the whole answer for a lead-in
    assert str(out) == "I'll leave it up while you read."
    row = _rows(rig, "empty_reply_cured")[-1]
    assert row["cause"] == "planning_dropped" and row["how"] == "after_tool_words"


def test_a_lead_in_before_the_tool_is_still_dropped(rig):
    """The rule this cure narrows keeps its purpose: 'Let me pull that up.' before the call is never said again as the answer."""
    rig["script"] = [{"text": "Let me pull that up.", "call": "display"}, "It is on the right."]
    out, _ = _turn("Put the rent roll on the screen.")
    assert str(out) == "It is on the right."


def test_with_the_job_hold_the_brain_is_asked_to_go_on_first(rig, monkeypatch):
    """A tool turn of an open job that ends in 'Let me check the next one.' is still asked to go on (part S item 5): the brain's
    own words are spoken only when that ask brought nothing else."""
    monkeypatch.setenv("EAR_BRIDGE_JOB_HOLD", "1")
    rig["script"] = [{"text": "", "call": "display"}, "Let me check the next one.", "The rent roll shows forty units."]
    out, _ = _turn("Put the rent roll on the screen.")
    assert str(out) == "The rent roll shows forty units." and _rows(rig, "job_continue")
    rig["asks"].clear()
    rig["logs"].clear()
    rig["script"] = [{"text": "", "call": "display"}, "I'll leave it up while you read."]
    out, _ = _turn("Put the rent roll on the screen.")
    assert str(out) == "I'll leave it up while you read."


def test_a_reading_ask_keeps_its_own_filter(rig):
    """On a reading ask the reading filter drops the brain's self-talk on purpose: those words are never brought back as the answer."""
    rm = {"last_round_words": "I'll read it now.", "tools_ran": ["display"]}
    args = ("empty", "I'll read it now.", "I'll read it now.", rm, {"profile": "crissa"}, None)
    assert eb._empty_reply_end(*args, tools=True, after_tool=False, reading=True) == (_er().AFTER_WORK_LINE, "after_work_line")
    assert eb._empty_reply_end(*args, tools=True, after_tool=False) == ("I'll read it now.", "after_tool_words")


# ---- WRITTEN FORM: a table or a code block is not speech ---------------------------------------------------------------
def test_a_table_only_reply_is_asked_once_for_sentences(rig):
    rig["script"] = [TABLE, "Net operating income is 1.2 million and the cap rate is 5.5 percent."]
    out, _ = _turn()
    assert out != EMPTY                                     # the display clean removed every character of the table
    assert out.startswith("Net operating income is")
    again = rig["asks"][1]
    assert again["messages"][-1] == {"role": "user", "content": _er().SAY_IT_NOTE}
    assert again["messages"][-2] == {"role": "assistant", "content": TABLE}
    assert again.get("tool_choice") == "none" and len(rig["asks"]) == 2
    assert _rows(rig, "empty_reply_cured")[-1]["how"] == "said_in_sentences"


def test_a_table_twice_is_a_plain_line_that_names_it(rig):
    rig["script"] = [TABLE]
    out, _ = _turn()
    assert out != EMPTY and out == _er().WRITTEN_LINE % "a table"
    assert len(rig["asks"]) == 2
    row = _rows(rig, "empty_reply")[-1]
    assert row["cause"] == "written_form" and row["how"] == "written_line"


def test_plain_value_sends_the_brain_no_new_words(rig, monkeypatch):
    """CRISSA_EMPTY_REPLY_CURES=plain: every cure but the ask that carries SAY_IT_NOTE; the same request may still be asked again."""
    monkeypatch.setenv(SWITCH, "plain")
    rig["script"] = [TABLE, "Net operating income is 1.2 million."]
    out, _ = _turn()
    assert out == _er().WRITTEN_LINE % "a table" and len(rig["asks"]) == 1
    rig["asks"].clear()
    rig["script"] = ["", "The cap rate is five and a half percent."]
    out, _ = _turn()
    assert out == "The cap rate is five and a half percent." and rig["asks"][0] == rig["asks"][1]


def test_a_code_block_only_reply_names_code(rig):
    rig["script"] = [CODE]
    out, _ = _turn()
    assert out == _er().WRITTEN_LINE % "code"


# ---- AFTER WORK: tools ran, and no words followed even when asked to go on -----------------------------------------------
def test_tools_ran_and_no_words_followed_says_so(rig, monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_JOB_HOLD", "1")
    rig["script"] = [{"text": "", "call": "display"}, ""]
    out, _ = _turn("Put the rent roll on the screen.")
    assert out != EMPTY                                     # 12-13 04:51, twice aloud, before the job hold; still the end of that road
    assert str(out) == _er().AFTER_WORK_LINE
    assert len(_rows(rig, "job_continue")) == eb.job_hold.CONTINUE_MAX      # the hold's own asks ran first
    row = _rows(rig, "empty_reply")[-1]
    assert row["cause"] == "no_words_after_tools" and row["how"] == "after_work_line"


# ---- the switch, and what is left alone --------------------------------------------------------------------------------
@pytest.mark.parametrize("script, kw", [
    ([""], {}),
    ([""], {"stop": lambda: True}),
    ([TABLE], {}),
    ([{"text": "", "call": "display"}, "I'll leave it up while you read."], {}),
])
def test_switch_off_is_the_old_line_and_one_ask(rig, monkeypatch, script, kw):
    monkeypatch.setenv(SWITCH, "0")
    rig["script"] = script
    out, _ = _turn(**kw)
    assert str(out) == EMPTY
    assert len(rig["asks"]) == (2 if isinstance(script[0], dict) else 1)
    assert not _rows(rig, "empty_reply_reask") and not _rows(rig, "empty_reply_cured")


def test_a_whole_planning_reply_with_the_owner_switch_off_keeps_the_old_line(rig, monkeypatch):
    """EAR_BRIDGE_NEVER_EMPTIED=0 is the owner's own choice for a no-tool turn: this build does not overrule it."""
    monkeypatch.setattr(eb, "NEVER_EMPTIED", False)
    rig["script"] = ["I'll keep that in mind."]
    out, _ = _turn("Thanks, that is all.")
    assert out == EMPTY and len(rig["asks"]) == 1


def test_an_ordinary_answer_is_untouched_and_asked_once(rig):
    rig["script"] = ["The cap rate is five and a half percent."]
    out, _ = _turn()
    assert out == "The cap rate is five and a half percent." and len(rig["asks"]) == 1
    assert not [e for e in rig["logs"] if str(e.get("event", "")).startswith("empty_reply")]


def test_the_callout_trim_cannot_empty_a_reply_on_this_road():
    """Cause 5 of the scan (the second `return` site): crissa_reply calls the trim without callout=True, so it only strips the ends;
    every stage before it hands on '' or stripped text. Not reproducible: left as it is."""
    for text in ("Let me check the board.", "Want me to walk through it?", "at a link", "Okay.", TABLE):
        assert eb._spoken_tool_callout(text) == text.strip()
    src = Path(eb.__file__).read_text(encoding="utf-8")
    assert "content = _spoken_tool_callout(content)\n" in src


# ---- the facts module by itself ----------------------------------------------------------------------------------------
def test_pieces():
    er = _er()
    assert er.on({}) and not er.on({SWITCH: "0"}) and not er.on({SWITCH: "off"})
    assert er.say_it_on({}) and er.on({SWITCH: "plain"}) and not er.say_it_on({SWITCH: "plain"}) and not er.say_it_on({SWITCH: "0"})
    assert er.no_words("") and er.no_words("  \n") and er.no_words("<think>plan</think>") and er.no_words("<think>never closed")
    assert not er.no_words("Yes.") and not er.no_words("<think>x</think> 42")
    assert er.written_kind(TABLE) == "a table" and er.written_kind(CODE) == "code" and er.written_kind("**") == "marks"
    assert er.after_tool_words("I'll leave it up.", last_round="I'll leave it up.", after_tool=False) == "I'll leave it up."
    assert er.after_tool_words("Let me pull that up.", last_round="", after_tool=False) == ""        # a lead-in, nothing after
    assert er.after_tool_words("Let me pull that up. I'll leave it up.", last_round="I'll leave it up.", after_tool=False) == "I'll leave it up."
    assert er.after_tool_words("I'll leave it up.", last_round="", after_tool=True) == "I'll leave it up."   # a gateway's tool event
    for line in (er.NO_ANSWER_LINE, er.AFTER_WORK_LINE, er.WRITTEN_LINE % "a table"):
        assert line != EMPTY and line[-1] in ".?" and " her " not in (" " + line.lower()) and " she " not in (" " + line.lower())
