"""Fault (ff), 2026-12-05 (his Wall 11:40:31, his words "one repeat at the end maybe check on it"): a reply with a tool
call was spoken TWICE. Built from the two recorded rounds of that turn (brain-requests 0007 and 0008, copied here):
round 1 wrote THANKS and called display {what: clear}; the ask after "cleared: the sheet is down" (tool_choice none)
wrote THANKS again, and _display_round joined both. Model-free: the brain is a fake that streams the recorded text."""
from __future__ import annotations

import json

from crissa_bridge import display_call
from crissa_bridge import ear_bridge as B
from crissa_bridge import tool_round_dedup as D

THANKS = ("You're welcome. I'm glad it worked out. If you'd like me to keep going with Genesis or anything else, "
          "just say the word.")
ROUND2 = THANKS + "\n"                                   # 0008's reply, as recorded (a trailing newline)
CLEARED = "cleared: the sheet is down"
ASKED = "Okay, that's good. Thanks, Mr."

LOG: list = []


def _round(monkeypatch, said, answer, *, switch=None):
    """One _display_round with a fake brain that streams `answer` word by word; returns (reply, the deltas)."""
    if switch is None:
        monkeypatch.delenv(D.ENV, raising=False)
    else:
        monkeypatch.setenv(D.ENV, switch)
    monkeypatch.setattr(B, "_log", lambda ev: LOG.append(ev))
    monkeypatch.setattr(B, "OWN_TOOL_GUARD", False)
    monkeypatch.setattr(B, "board_pin", lambda on: None)
    monkeypatch.setattr(B, "board_pin_new_page", lambda *a, **k: None)
    LOG.clear()
    ran = [{"id": "call_693c1d0bed644a458535cea6", "name": "display", "args": json.dumps({"what": "clear"}),
            "result": CLEARED}]
    monkeypatch.setattr(display_call, "run", lambda calls, url, **kw: [dict(c) for c in ran])

    def fake(url, payload, *, on_delta=None, **kw):
        acc = ""
        for w in answer.split(" "):
            acc = (acc + " " + w) if acc else w
            if on_delta:
                on_delta(acc)
        return answer
    monkeypatch.setattr(B, "_stream_chat_text", fake)
    deltas: list[str] = []
    payload = {"model": "ops", "max_tokens": 4096,
               "messages": [{"role": "system", "content": "You are her."}, {"role": "user", "content": ASKED}],
               "tools": [{"type": "function", "function": {"name": "display"}}]}
    out = B._display_round(payload, said, display_call.Calls(), {"url": "http://x/v1", "key": "", "profile": "crissa"},
                           None, {"first_clause_said": "You're welcome."}, None, deltas.append)
    return out, deltas


def test_the_recorded_turn_says_its_answer_once(monkeypatch):
    out, deltas = _round(monkeypatch, THANKS, ROUND2)
    assert out.strip() == THANKS
    assert out.count("You're welcome.") == 1
    assert all(d.count("You're welcome.") == 1 for d in deltas)      # the voice never saw the second copy
    assert any(ev.get("event") == "tool_round_dedup" and ev.get("dropped") == 3 for ev in LOG)


def test_a_new_sentence_after_the_tool_is_still_said(monkeypatch):
    out, deltas = _round(monkeypatch, THANKS, "You're welcome! I've taken the page down. I'm glad it worked out.")
    # 95 12-05: only the LEADING run drops; the later repeat is kept as written and logged
    assert out == THANKS + " I've taken the page down. I'm glad it worked out."
    assert deltas[-1] == out
    assert any(ev.get("event") == "tool_round_repeat_kept" and ev.get("count") == 1 for ev in LOG)
    for a, b in zip(deltas, deltas[1:]):                              # what goes to her voice only ever grows
        assert b.startswith(a), (a, b)


def test_switch_off_is_as_before(monkeypatch):
    out, _ = _round(monkeypatch, THANKS, ROUND2, switch="0")
    assert out == (THANKS + " " + ROUND2).strip()
    assert out.count("You're welcome.") == 2


def test_normalized_sentences_case_space_punctuation():
    t, n = D.drop_said("You're welcome.  I'm glad it worked out.", "you’re WELCOME!  I'm glad, it worked out")
    assert (t, n) == ("", 2)
    t, n = D.drop_said("Done.", "Here is the page.\n\nIt has two parts.")
    assert (t, n) == ("Here is the page.\n\nIt has two parts.", 0)       # nothing said again: byte for byte


def test_streaming_holds_only_a_start_of_a_said_sentence():
    assert D.drop_said(THANKS, "You're welc", final=False) == ("", 0)
    assert D.drop_said(THANKS, "You're welcome. The pa", final=False) == ("The pa", 1)
    assert D.drop_said(THANKS, "Sure", final=False) == ("Sure", 0)


def test_a_reading_drops_only_the_leading_repeat():
    said = "Here it is. And God saw that it was good."
    text = "Here it is. And God said, Let there be light. And God saw that it was good."
    assert D.drop_said(said, text, leading_only=True)[0] == "And God said, Let there be light. And God saw that it was good."


# ---- 95 12-05 12:06: a full stop inside a number, a title or a name is not a sentence end; only a LEADING run drops ----
def test_a_number_is_never_cut_into_sentences():
    t = "Build 2.0.1 is next."
    assert D.drop_said("You are on version 1.0.25.", t) == (t, 0)
    t = "The total is 2.5 dollars."
    assert D.drop_said("It costs 3.5 dollars.", t) == (t, 0)
    t = "Mr. Smith is here."
    assert D.drop_said("Mr. Jones is here.", t) == (t, 0)


def test_only_a_leading_run_drops_and_a_kept_repeat_is_counted():
    st = {}
    assert D.drop_said(THANKS, "You're welcome! I've taken the page down.", stats=st) == ("I've taken the page down.", 1)
    st = {}
    t, n = D.drop_said("It is done. I'm glad.", "Here it is. It is done.", stats=st)
    assert (t, n) == ("Here it is. It is done.", 0) and st.get("kept_repeats") == 1


def test_a_streamed_version_is_not_held_forever():
    said = "You are on version 1.0.25."
    assert D.drop_said(said, "You are on version 1.0.2", final=False)[0] == ""          # may still be the repeat
    assert D.drop_said(said, "You are on version 1.0.2", final=True) == ("You are on version 1.0.2", 0)
    assert D.drop_said(said, "You are on version 1.0.2 now. Next", final=False)[0].startswith("You are on version 1.0.2 now.")
