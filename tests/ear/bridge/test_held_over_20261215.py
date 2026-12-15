"""12-15 FAULT 2: what he said over her that took no turn (visibility; the open rule is untouched)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import held_over as H, own_voice  # noqa: E402

NOW = 1000.0
SAY = [{"start": NOW - 3, "end": None, "text": "Scrupulous. Meaning very careful about right and wrong. Is that a word you know?"}]
KW = dict(session_open=True, office_active=False, say_rows=SAY, match=own_voice.text_match)


@pytest.fixture(autouse=True)
def _clean():
    H.clear()
    yield
    H.clear()


def test_kept_shown_once_and_marked():
    assert H.note("Correct.", now=NOW, **KW)
    assert H.note("Correct.", now=NOW + 1, **KW) is None                  # the same look twice is one row
    rows = H.log_rows(NOW + 2)
    assert len(rows) == 1 and rows[0]["who"] == "you" and rows[0]["note"] is True
    assert rows[0]["text"].startswith(H.HEARD_MARK) and "Correct." in rows[0]["text"]
    assert H.log_rows(NOW + 3)[0]["ts"] == rows[0]["ts"]                   # same key: the roll shows it once



def test_outside_a_session_or_when_she_was_quiet_nothing():
    assert H.note("Correct.", now=NOW, **dict(KW, session_open=False)) is None
    assert H.note("Correct.", now=NOW, **dict(KW, say_rows=[])) is None
    assert H.note("Correct.", now=NOW, **dict(KW, say_rows=[{"start": 1, "end": 5, "text": "x"}])) is None
    assert H.log_rows(NOW) == []


def test_office_with_a_document_open_keeps_no_text():
    assert H.note("Correct.", now=NOW, **dict(KW, office_active=True)) is None
    assert H.log_rows(NOW) == []


def test_switches_off(monkeypatch):
    monkeypatch.setenv("CRISSA_HELD_LOG_LINE", "0")
    H.note("Correct.", now=NOW, **KW)
    assert H.log_rows(NOW) == []
    monkeypatch.setenv("EAR_BRIDGE_HELD_EVAL", "0")
    assert H.note("Correct again.", now=NOW + 9, **KW) is None            # both off: nothing kept






def test_session_end_drops_everything():
    H.note("Correct.", now=NOW, **KW)
    H.clear()
    assert H.log_rows(NOW) == []


def test_pause_bounds():
    st = {}
    k = dict(session_open=True, office_active=False, line_key=5.0, state=st)
    assert not H.pause_plan(5.0, 3, **k)                                   # default off
    import os
    os.environ["EAR_BRIDGE_HELD_PAUSE"] = "1"
    try:
        assert not H.pause_plan(1.0, 3, **k)                               # too short
        assert not H.pause_plan(5.0, 1, **k)                               # one word
        assert not H.pause_plan(5.0, 3, **dict(k, session_open=False))
        assert not H.pause_plan(5.0, 3, **dict(k, office_active=True))
        assert H.pause_plan(5.0, 3, **k)
        assert not H.pause_plan(6.0, 3, **k)                               # one pause per line
        assert H.pause_plan(6.0, 3, **dict(k, line_key=9.0))               # a new line may pause again
    finally:
        del os.environ["EAR_BRIDGE_HELD_PAUSE"]
    assert H.resume_wait(0.0) == H.PAUSE_QUIET_S and H.resume_wait(H.PAUSE_MAX_S) == 0.0


def test_open_rule_is_not_touched():
    src = (ROOT / "modules/ear/crissa_ear/ear_loop.py").read_text()
    assert "def on_air_open_window" in src and "_tell_heard_over(" in src
    ear = src.split("def _tell_heard_over")[1].split("def _held_no_open_row_on")[0]
    assert "OnsetHold" not in ear and "push(" not in ear



def _bridge():
    from crissa_bridge import ear_bridge
    return ear_bridge




def test_eval_during_her_reply_rides_the_next_piece_not_a_new_turn(monkeypatch):
    B = _bridge()
    H.note("Correct.", now=NOW, **KW)
    sent = []
    monkeypatch.setattr(B.over_line, "decide", lambda *a, **k: {"action": "CONTINUE", "by": "model"})
    monkeypatch.setattr(B, "_dispatch_busy", True)
    monkeypatch.setattr(B.time, "sleep", lambda s: H.context_line())    # the next piece's prompt takes it
    monkeypatch.setattr(B, "schedule_dispatch", lambda u, m: sent.append(u))
    B._held_over_eval("Correct.")
    assert sent == []


def test_held_long_pause_off_by_default_and_never_without_session(monkeypatch):
    B = _bridge()
    monkeypatch.setattr(B, "hear_session_open", lambda: True)
    assert B._held_long({"held_s": 5, "words": 4}, 1.0)["paused"] is False   # switch off



def test_office_document_open_prints_nothing_over_the_wire():
    b = (ROOT / "modules/ear/crissa_bridge/ear_bridge.py").read_text()
    g = b.split('if path == "/v1/heard_over":')[1][:420]
    assert "office_clean.active()" in g and '"rows": [] if quiet' in g


def test_ask_plan_bounds():
    st = {}
    assert not H.ask_plan(True, True, 4, st)                 # to her: never
    assert not H.ask_plan(None, True, 4, st)                 # not judged: never
    assert not H.ask_plan(False, True, 1, st)                # a one-word look: never
    assert not H.ask_plan(False, False, 4, st)               # she was not paused
    assert H.ask_plan(False, True, 4, st, now=1000.0)
    assert not H.ask_plan(False, True, 4, st, now=1100.0)    # once per session
    assert H.ask_plan(False, True, 4, st, now=1000.0 + H.ASK_AGAIN_S + 1)   # the noise stopped and started again
    assert " she " not in H.ASK_LINE.lower() and " her " not in H.ASK_LINE.lower()


def _long_setup(monkeypatch, B, action):
    monkeypatch.setenv("EAR_BRIDGE_HELD_PAUSE", "1")
    B._HELD_PAUSE.clear(); H.PAUSE_STATE.clear()
    spoken = []
    monkeypatch.setattr(B, "barge_scope", lambda: (True, "her_line"))
    monkeypatch.setattr(B, "hear_session_open", lambda: True)
    monkeypatch.setattr(B, "_SAY", type("S", (), {"rows": lambda self: SAY})())
    monkeypatch.setattr(B, "abort_mouth", lambda *a, **k: None)
    monkeypatch.setattr(B, "_barge_keep_session", lambda *a, **k: None)
    monkeypatch.setattr(B.asr_barge.STATE, "cut", lambda *a, **k: None)
    monkeypatch.setattr(B.asr_barge.STATE, "aside", lambda *a, **k: True)
    monkeypatch.setattr(B.asr_barge.STATE, "took", lambda *a, **k: None)
    monkeypatch.setattr(B, "_held_over_ask", lambda msgs: {"CONTINUE": "TO", "IGNORE": "NOT"}.get(action, action))
    monkeypatch.setattr(B, "speak_blocking", lambda t, **k: spoken.append(t))
    monkeypatch.setattr(B.threading, "Thread", lambda target, args=(), **k: type("T", (), {"start": lambda s: target(*args)})())
    return spoken


def test_long_talk_not_to_her_pauses_and_asks_once(monkeypatch):
    B = _bridge(); sp = _long_setup(monkeypatch, B, "IGNORE")
    body = {"held_s": 3.0, "words": 6, "text": "and then the senator said the budget", "id": "a"}
    assert B._held_long(body, NOW)["paused"] is True
    assert sp == [H.ASK_LINE]
    assert B._held_long(dict(body, id="b"), NOW)["paused"] is False         # one pause per line, one ask per session
    assert sp == [H.ASK_LINE]


def test_long_talk_to_her_is_not_asked_about(monkeypatch):
    B = _bridge(); sp = _long_setup(monkeypatch, B, "CONTINUE")
    B._held_long({"held_s": 3.0, "words": 6, "text": "Correct, that is a word I know", "id": "a"}, NOW)
    assert sp == []


def test_one_word_or_short_talk_never_pauses_or_asks(monkeypatch):
    B = _bridge(); sp = _long_setup(monkeypatch, B, "IGNORE")
    assert B._held_long({"held_s": 3.0, "words": 1, "text": "Correct.", "id": "a"}, NOW)["paused"] is False
    assert B._held_long({"held_s": 1.0, "words": 5, "text": "one two three four five", "id": "b"}, NOW)["paused"] is False
    assert sp == []


def test_her_own_line_never_counts_as_talk_over(monkeypatch):
    B = _bridge(); sp = _long_setup(monkeypatch, B, "IGNORE")
    got = B._held_long({"held_s": 4.0, "words": 8, "text": "Meaning very careful about right and wrong", "id": "a"}, NOW)
    assert got["paused"] is False and sp == []


def _ask(monkeypatch, B, word):
    monkeypatch.setattr(B, "_held_over_ask", lambda msgs: word)


def test_echo_rule_long_near_identical_only():
    m = own_voice.text_match
    long_echo = "Meaning very careful about right and wrong"
    assert H.note(long_echo, now=NOW, **KW) is None                          # long and near-identical: her echo
    assert H.note("Yes, got it.", now=NOW, **dict(KW, say_rows=[{"start": NOW - 3, "end": None, "text": "Have you got it?"}]))
    assert H.note("A word you know", now=NOW + 9, **KW) is not None   # short (under 5 words): kept, left to the judge
    assert H.note("Anything at all", now=NOW + 20, ear_says_echo=True, **KW) is None   # the ear's own evidence wins


def test_ask_parse_and_prompt():
    assert [H.parse_ask(x) for x in ("TO", "to.", "NOT", "Not", "UNSURE", "maybe", None, "")] == ["TO", "TO", "NOT", "NOT", "UNSURE", "UNSURE", "UNSURE", "UNSURE"]
    msgs = H.ask_messages("Correct.", ["the line before", "Scrupulous. Is that a word you know?"])
    assert "Scrupulous" in msgs[1]["content"] and "the line before" in msgs[1]["content"] and "Correct." in msgs[1]["content"]
    assert "TO, NOT or UNSURE" in msgs[0]["content"]


def test_unsure_is_shown_as_heard_with_no_note_and_no_acknowledgement():
    H.note("Hmm, maybe.", now=NOW, **KW)
    H.judge("Hmm, maybe.", "UNSURE")
    assert [r["text"] for r in H.log_rows(NOW)] == [H.HEARD_MARK + "Hmm, maybe."]
    assert H.prefix_user("Next, please.") == "Next, please." and H.take_alone("Hmm, maybe.") == ""


def test_to_her_rides_the_next_user_text_once_in_his_voice():
    H.note("Correct.", now=NOW, **KW)
    assert H.prefix_user("Next word, please.") == "Next word, please."        # not judged yet
    H.judge("Correct.", "TO")
    u = H.prefix_user("Next word, please.")
    assert u.startswith('(said while you were speaking: "Correct."') and u.endswith("Next word, please.") and "take his answer first" in u
    assert H.prefix_user("And again.") == "And again."                          # each once


def test_not_to_her_gives_her_nothing():
    H.note("Did you feed the dog?", now=NOW, **KW)
    H.judge("Did you feed the dog?", "NOT")
    assert H.prefix_user("Go on.") == "Go on." and H.take_alone("Did you feed the dog?") == ""


def test_three_line_cap_on_the_turn_text():
    for i, w in enumerate(["one one", "two two", "three three", "four four"]):
        H.note(w, now=NOW + i * 7, **KW)
        H.judge(w, "TO")
    u = H.prefix_user("Go.")
    assert "one one" not in u and all(x in u for x in ("two two", "three three", "four four"))
    assert H.prefix_user("Go.") == "Go."


def test_alone_after_reply_ends_is_given_once_and_not_twice_with_a_turn():
    H.note("Correct.", now=NOW, **KW)
    H.judge("Correct.", "TO")
    assert H.followup_pending("Correct.") and H.take_alone("Correct.") == "Correct."
    assert H.take_alone("Correct.") == "" and H.prefix_user("x") == "x"


def test_eval_to_her_goes_alone_as_his_plain_words_after_the_dial(monkeypatch):
    B = _bridge(); H.note("Correct.", now=NOW, **KW)
    sent = []
    _ask(monkeypatch, B, "TO")
    monkeypatch.setattr(H, "ALONE_S", 0.0)
    for k, v in (("_speaking", False), ("_speak_proc", None), ("_dispatch_busy", False)):
        monkeypatch.setattr(B, k, v)
    monkeypatch.setattr(B, "hear_session_open", lambda: True)
    monkeypatch.setattr(B, "schedule_dispatch", lambda u, m: sent.append((u, m)))
    B._held_over_eval("Correct.")
    assert len(sent) == 1 and sent[0][0] == "Correct." and sent[0][1].get("held_over")


def test_eval_during_her_reply_rides_the_next_turn_not_a_new_one(monkeypatch):
    B = _bridge(); H.note("Correct.", now=NOW, **KW)
    sent = []
    _ask(monkeypatch, B, "TO")
    monkeypatch.setattr(B, "_dispatch_busy", True)
    monkeypatch.setattr(B.time, "sleep", lambda s: H.prefix_user("x"))        # the next turn's user text takes it
    monkeypatch.setattr(B, "schedule_dispatch", lambda u, m: sent.append(u))
    B._held_over_eval("Correct.")
    assert sent == []


def test_not_to_her_one_log_line_one_quiet_note_nothing_spoken_no_dispatch(monkeypatch):
    B = _bridge(); H.note("Did you feed the dog?", now=NOW, **KW)
    assert len(H.log_rows(NOW)) == 1
    sent = []
    _ask(monkeypatch, B, "NOT")
    monkeypatch.setattr(B, "schedule_dispatch", lambda u, m: sent.append(u))
    monkeypatch.setattr(B, "abort_mouth", lambda *a, **k: sent.append("abort"))
    monkeypatch.setattr(B, "speak_blocking", lambda *a, **k: sent.append("spoke"))
    B._held_over_eval("Did you feed the dog?")
    rows = H.log_rows(NOW)
    assert [r["text"] for r in rows] == [H.HEARD_MARK + "Did you feed the dog?", H.NOT_TO_ME]
    assert rows[1]["who"] == H.HER_KEY and sent == []


def test_a_timeout_or_garbage_is_unsure_not_a_verdict(monkeypatch):
    B = _bridge(); H.note("Right.", now=NOW, **KW)
    _ask(monkeypatch, B, None)
    B._held_over_eval("Right.")
    assert [r["text"] for r in H.log_rows(NOW)] == [H.HEARD_MARK + "Right."]
    assert H.prefix_user("x") == "x"


def test_bridge_wires_it_without_a_dispatch_for_the_held_look():
    b = (ROOT / "modules/ear/crissa_bridge/ear_bridge.py").read_text()
    h = b.split('if phase == "heard_over":')[1].split('if phase == "held_long"')[0]
    assert "schedule_dispatch" not in h and "abort_mouth" not in h
    assert "held_over.clear()" in b and "held_over.prefix_user(user_text)" in b


def test_focus_front_road_of_the_feed_gives_back(monkeypatch):
    """the Brave kiosk front (scripts/voiceonly-home-server.py): read the active window BEFORE hers is raised, give it back after."""
    import re
    src = (ROOT / "scripts/voiceonly-home-server.py").read_text()
    fn = src[src.index("def _focus_give_back"):src.index("def _raise_crissa_window")]
    ns = {"time": __import__("time"), "_x11_active_window": lambda: "", "_x11_activate": lambda w: None}
    exec(fn, ns)
    acts = []
    gb = ns["_focus_give_back"]
    assert gb("", sleep=lambda s: None) == "focus: not kept"
    assert gb("0x1", active=lambda: "0x1", activate=acts.append, sleep=lambda s: None) == "focus: his" and acts == []
    assert gb("0x1", active=lambda: "0x2", activate=acts.append, sleep=lambda s: None) == "focus: given back" and acts == ["0x1"]
    body = src[src.index("def _kiosk_show_window"):src.index("def kiosk_pin_register")]
    assert body.index("_focus_before()") < body.index("_x_raise_crissa_window()") < body.index("_focus_give_back(prev)")


def test_a_scrap_that_is_not_words_is_dropped_before_the_log_and_the_judge():
    """12-15 live drill on his Wall: her own voice came back to the ear as a non-Latin scrap and rolled through the log
    as his line with '(not to me)'. Such a look is noise: nothing kept."""
    for scrap in ("\u90a3\u3002", "\u3002", "a", "\u0434\u0430 ok"):
        assert H.is_noise(scrap), scrap
    for words in ("Correct.", "Yes, got it.", "No.", "Caf\u00e9 is right."):
        assert not H.is_noise(words), words


def test_the_log_mark_names_no_one_by_a_pronoun():
    low = (H.HEARD_MARK + H.NOT_TO_ME).lower()
    assert " she " not in low and " her " not in low
