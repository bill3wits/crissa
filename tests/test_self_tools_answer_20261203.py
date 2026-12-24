"""A question about her own tools is answered from THIS turn's tool table, not from recall (foreman 02, 2026-12-03;
on unless CRISSA_SELF_TOOLS_ANSWER=0). 12-02 12:41 'What are your tools?' went to recall, which found a docs page with no
tool list, and she read a 1,092-character paraphrase of it aloud. No model, network service or sound."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from crissa_bridge import self_tools  # noqa: E402
from crissa_bridge import own_tools  # noqa: E402

ASKED = ["What are your tools?", "what tools do you have", "Hey, do you know what your lightboard skill is?",
         "Do you have a light board skill?", "What can you do?", "what are your abilities", "Tell me about your skills.",
         "which tools can you use", "what's your recall tool", "List your tools please", "What are you capable of?"]
NOT_ASKED = ["what can you do with it", "What can you do about the lights?", "read me Genesis", "what is the weather",
             "what tools does krew have", "what are the tools in the shed", "tell me about the light board",
             "what can you do for me today with the calendar", "search for tool shops"]


@pytest.mark.parametrize("text", ASKED)
def test_a_question_about_her_own_tools_is_seen(text):
    assert self_tools.asks_about_own_tools(text)


@pytest.mark.parametrize("text", NOT_ASKED)
def test_a_follow_up_about_a_thing_is_not(text):
    assert not self_tools.asks_about_own_tools(text)


TOOLS = [{"type": "function", "function": {"name": n, "description": "Does %s. More words." % n}}
         for n in ("display", "recall", "web_read", "no_such_tool_here")]


def test_the_note_lists_this_turns_tools_and_keeps_recall_out_of_it():
    n = self_tools.note(TOOLS, own_tools.TOOL_GLOSS)
    assert own_tools.TOOL_GLOSS["display"] in n and own_tools.TOOL_GLOSS["web_read"] in n
    assert "no_such_tool_here (Does no_such_tool_here)" in n                          # no gloss: the schema's own first sentence
    assert "do not call recall" in n and "not on the list" in n
    assert "web_search" not in n                                    # only what she has this turn


def test_no_tools_this_turn_says_so():
    assert "no tools on this turn" in self_tools.note([], own_tools.TOOL_GLOSS)


def test_on_unless_set_off(monkeypatch):
    monkeypatch.delenv("CRISSA_SELF_TOOLS_ANSWER", raising=False)
    assert self_tools.on()
    monkeypatch.setenv("CRISSA_SELF_TOOLS_ANSWER", "0")
    assert not self_tools.on()
    monkeypatch.setenv("CRISSA_SELF_TOOLS_ANSWER", "1")
    assert self_tools.on()


@pytest.mark.parametrize("armed", [False, True])
def test_the_turn_carries_the_note_only_when_armed_and_asked(monkeypatch, armed):
    from crissa_bridge import ear_bridge as eb
    if armed:
        monkeypatch.delenv("CRISSA_SELF_TOOLS_ANSWER", raising=False)
    else:
        monkeypatch.setenv("CRISSA_SELF_TOOLS_ANSWER", "0")
    got = {}

    class Captured(Exception):
        pass

    def cap(url, payload, **kw):
        got["p"] = payload
        raise Captured()
    monkeypatch.setattr(eb, "_stream_chat_text_raw", cap)
    monkeypatch.setattr(eb, "_log", lambda ev: None)
    monkeypatch.setattr(eb.display_call, "tools", lambda url: TOOLS)
    monkeypatch.setattr(eb, "_gateway", lambda p: {"profile": "crissa", "url": "http://127.0.0.1:9/v1", "key": "",
                                                   "model": "m", "voice": "crissa", "session_header": ""})
    for words in ("What are your tools?", "what can you do with it"):
        got.clear()
        try:
            eb.crissa_reply(words, person_id="u", presence={"headcount": 1, "people": []}, level="bau", user_voice=True)
        except Captured:
            pass
        except Exception:  # noqa: BLE001 - the reply path may swallow it; the captured request is what is checked
            pass
        sysx = got["p"]["messages"][0]["content"]
        want = armed and words == "What are your tools?"
        assert ("THIS TURN asks about your own tools" in sysx) is want
