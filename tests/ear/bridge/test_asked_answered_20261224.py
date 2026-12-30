"""b31 K1 part 1 (12-24): a short reply right after Crissa's OWN question is the answer to it, behind
EAR_BRIDGE_ASKED_ANSWERED = report (default) | 1 | 0.

The fault (the owner's try of 12-24 02:26): "Sure." two to three seconds after "Want me to pull it up on the screen?" was skipped
(`session_skip_short`) by a fixed list of listener's words that never looked at whether Crissa had just asked something.
The cure is a FACT the bridge keeps: the last line ended with a question to the listener, N seconds ago. Inside the window the
reply goes to the brain as the answer (mode 1); report writes what would have been decided and changes nothing; 0 = the list as
before, nothing kept. No word list decides whether a reply is an answer.
Stand-ins only: no brain, no audio, no live service."""
from __future__ import annotations

import time
from pathlib import Path

import pytest

from crissa_bridge import ear_bridge as B

ENV = "EAR_BRIDGE_ASKED_ANSWERED"
Q = "It is filled in and saved. Want me to pull it up on the screen?"


def _aa():
    from crissa_bridge import asked_answered
    return asked_answered


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    for k in (ENV, ENV + "_S", ENV + "_NOTE"):
        monkeypatch.delenv(k, raising=False)
    rows = []
    monkeypatch.setattr(B, "_log", rows.append)
    monkeypatch.setattr(B, "_speaking", False)
    try:
        _aa().KEPT.reset()
    except Exception:  # noqa: BLE001 - red run: the module does not exist yet
        pass
    yield rows
    try:
        _aa().KEPT.reset()
    except Exception:  # noqa: BLE001
        pass


# ---- the switch --------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("val,want", [(None, "report"), ("report", "report"), ("banana", "report"), ("1", "1"), ("on", "1"),
                                      ("0", "0"), ("off", "0")])
def test_the_switch_is_report_by_default(monkeypatch, val, want):
    if val is not None:
        monkeypatch.setenv(ENV, val)
    assert _aa().mode() == want


def test_the_window_is_the_bridge_s_own_wait_for_an_answer_unless_set(monkeypatch):
    A = _aa()
    assert A.window_s(45.0) == 45.0
    assert A.window_s(30.0) == 30.0                       # read from the caller, not a second copy
    assert A.window_s(0.0) == A.DEFAULT_WINDOW_S          # the wait switched off: the module's own number
    monkeypatch.setenv(ENV + "_S", "12")
    assert A.window_s(45.0) == 12.0
    monkeypatch.setenv(ENV + "_S", "nonsense")
    assert A.window_s(45.0) == 45.0


# ---- the kept fact (pure) -----------------------------------------------------------------------------------------------
def test_a_line_that_ends_with_a_question_is_kept_with_its_time():
    A = _aa()
    k = A.Kept()
    k.line_ended(Q, at=100.0)
    f = k.fact(103.0, line_end=100.0)
    assert f["asked"] is True and f["age_s"] == 3.0
    assert f["question"] == "Want me to pull it up on the screen?"


@pytest.mark.parametrize("line", ['Is that "the one"?', "Shall I go on?\u201d", "Ready?  ", "Yeah?"])
def test_closing_marks_after_the_question_mark_do_not_hide_it(line):
    k = _aa().Kept()
    k.line_ended(line, at=10.0)
    assert k.fact(11.0, line_end=10.0)["asked"] is True


@pytest.mark.parametrize("line", ["It is filled in and saved.", "Want it on the screen? I can do that now.", "", "Done"])
def test_a_line_that_does_not_end_with_a_question_is_no_question(line):
    k = _aa().Kept()
    k.line_ended(line, at=10.0)
    f = k.fact(11.0, line_end=10.0)
    assert f["asked"] is False and f["why"]


def test_every_later_line_replaces_the_fact():
    k = _aa().Kept()
    k.line_ended(Q, at=10.0)
    k.line_ended("Done. The summary is saved.", at=20.0)
    assert k.fact(21.0, line_end=20.0)["asked"] is False


def test_a_reading_s_own_text_is_not_a_question_to_the_listener():
    k = _aa().Kept()
    k.line_ended("And he said, Who told thee that thou wast naked?", reading=True, at=10.0)
    f = k.fact(11.0, line_end=10.0)
    assert f["asked"] is False and "reading" in f["why"]


def test_a_line_that_was_cut_is_not_a_question_asked():
    k = _aa().Kept()
    k.line_ended(Q, said=False, at=10.0)
    f = k.fact(11.0, line_end=10.0)
    assert f["asked"] is False and "cut" in f["why"]


def test_a_line_on_the_air_now_means_the_last_line_has_not_ended():
    k = _aa().Kept()
    k.line_ended(Q, at=10.0)
    assert k.fact(11.0, speaking=True, line_end=10.0)["asked"] is False


def test_a_later_line_end_the_keeper_did_not_see_voids_the_fact():
    """A cut or a typed line moves the bridge's own line-end clock without a kept row: the question is no longer the last line."""
    k = _aa().Kept()
    k.line_ended(Q, at=10.0)
    assert k.fact(15.0, line_end=14.0)["asked"] is False
    assert k.fact(15.0, line_end=10.0)["asked"] is True


def test_a_dispatched_turn_answers_it_once():
    k = _aa().Kept()
    k.line_ended(Q, at=10.0)
    k.answered()
    f = k.fact(11.0, line_end=10.0)
    assert f["asked"] is False and "answered" in f["why"]


def test_decide_inside_and_outside_the_window():
    A = _aa()
    k = A.Kept()
    k.line_ended(Q, at=100.0)
    assert A.decide(k.fact(103.0, line_end=100.0), 45.0)[0] == "answer"
    assert A.decide(k.fact(145.0, line_end=100.0), 45.0)[0] == "answer"
    would, why = A.decide(k.fact(146.5, line_end=100.0), 45.0)
    assert would == "skip" and "window" in why
    assert A.decide(A.Kept().fact(5.0, line_end=0.0), 45.0)[0] == "skip"


def test_no_word_list_decides_any_reply_counts_inside_the_window():
    """The decision reads the kept fact and the clock only: the reply's words are not an input."""
    import inspect
    A = _aa()
    assert list(inspect.signature(A.decide).parameters) == ["fact", "window"]
    src = Path(A.__file__).read_text(encoding="utf-8")
    for w in ('"yeah"', '"sure"', '"okay"', "frozenset(", "_LISTENER", "_ACK"):
        assert w not in src, w


# ---- the bridge's two hooks ---------------------------------------------------------------------------------------------
def _ask(now=None):
    """Crissa's question left the air one second ago (the bridge's own line-end clock and the keeper agree)."""
    now = time.time() if now is None else now
    B._SPOKE["end"] = now - 1.0
    B._asked_line_end(Q, True, B._cancel_token)
    return now


def test_report_writes_what_would_be_decided_and_the_skip_stands(_clean):
    now = _ask()
    assert B._asked_answered_turn("Sure.", now) is None
    row = [r for r in _clean if r.get("event") == "asked_answered"][-1]
    assert row["mode"] == "report" and row["would"] == "answer" and row["act"] == "skip"
    assert row["question"] == "Want me to pull it up on the screen?" and 0.5 <= row["age_s"] <= 2.0


def test_mode_1_the_reply_goes_on_as_the_answer(_clean, monkeypatch):
    monkeypatch.setenv(ENV, "1")
    now = _ask()
    got = B._asked_answered_turn("Sure.", now)
    assert got and got["question"] == "Want me to pull it up on the screen?" and got["age_s"] >= 0.5
    row = [r for r in _clean if r.get("event") == "asked_answered"][-1]
    assert row["mode"] == "1" and row["would"] == "answer" and row["act"] == "answer"


@pytest.mark.parametrize("word", ["Sure.", "Yes.", "Okay", "Mm-hmm.", "Right.", "Yep!"])
def test_mode_1_every_word_of_the_old_list_is_an_answer_after_a_question(monkeypatch, word):
    monkeypatch.setenv(ENV, "1")
    now = _ask()
    assert B._asked_answered_turn(word, now)


def test_mode_1_with_no_question_open_the_skip_stands(_clean, monkeypatch):
    monkeypatch.setenv(ENV, "1")
    now = time.time()
    B._SPOKE["end"] = now - 1.0
    B._asked_line_end("It is filled in and saved.", True, B._cancel_token)
    assert B._asked_answered_turn("Sure.", now) is None
    row = [r for r in _clean if r.get("event") == "asked_answered"][-1]
    assert row["would"] == "skip" and row["act"] == "skip" and row["why"]


def test_mode_1_past_the_window_the_skip_stands(monkeypatch):
    monkeypatch.setenv(ENV, "1")
    monkeypatch.setenv(ENV + "_S", "5")
    now = time.time()
    B._SPOKE["end"] = now - 9.0
    B._asked_line_end(Q, True, B._cancel_token)
    assert B._asked_answered_turn("Sure.", now) is None


def test_mode_1_while_a_line_is_on_the_air_the_skip_stands(monkeypatch):
    monkeypatch.setenv(ENV, "1")
    now = _ask()
    monkeypatch.setattr(B, "_speaking", True)
    assert B._asked_answered_turn("Yeah.", now) is None


def test_mode_0_keeps_nothing_and_writes_nothing(_clean, monkeypatch):
    monkeypatch.setenv(ENV, "0")
    now = _ask()
    assert B._asked_answered_turn("Sure.", now) is None
    assert not [r for r in _clean if str(r.get("event") or "").startswith("asked_answered")]
    assert _aa().KEPT.fact(now, line_end=B._SPOKE["end"])["asked"] is False


def test_a_reading_turn_s_line_is_not_kept_as_a_question_but_the_go_on_question_is(monkeypatch):
    monkeypatch.setenv(ENV, "1")
    tok = B._cancel_token
    monkeypatch.setitem(B._TURN_READING, "token", tok)
    monkeypatch.setitem(B._TURN_READING, "on", True)
    now = time.time()
    B._SPOKE["end"] = now - 1.0
    B._asked_line_end("And he said, Who told thee that thou wast naked?", True, tok)
    assert B._asked_answered_turn("Yes.", now) is None
    B._asked_line_end(B.GO_ON_ASK, True, tok)
    assert B._asked_answered_turn("Yes.", now)


def test_a_dispatched_turn_closes_the_question(monkeypatch):
    monkeypatch.setenv(ENV, "1")
    now = _ask()
    B.note_turn_answered()
    assert B._asked_answered_turn("Sure.", now) is None


def test_a_failure_in_the_keeper_never_costs_a_line_or_a_turn(monkeypatch):
    A = _aa()
    monkeypatch.setenv(ENV, "1")

    def boom(*a, **k):
        raise RuntimeError("x")
    monkeypatch.setattr(A.KEPT, "line_ended", boom)
    monkeypatch.setattr(A.KEPT, "fact", boom)
    B._asked_line_end(Q, True, B._cancel_token)                # swallowed
    assert B._asked_answered_turn("Sure.", time.time()) is None  # the skip stands


# ---- the note the brain reads (mode 1 only) -----------------------------------------------------------------------------
NOTE = (' Your last spoken line ended with a question to the person you are talking with: "Want me to pull it up on the '
        'screen?". The words of this turn were heard 3 seconds after it. Take them as the answer to that question when they fit it.')


def test_the_note_states_the_fact_and_the_seconds():
    A = _aa()
    assert A.note({"question": "Want me to pull it up on the screen?", "age_s": 2.7}) == NOTE
    assert "1 second after" in A.note({"question": "Ready?", "age_s": 0.2})
    assert A.note({}) == "" and A.note(None) == ""


def test_the_note_rides_a_turn_only_in_mode_1(_clean, monkeypatch):
    meta = {"answers_question": {"question": "Want me to pull it up on the screen?", "age_s": 2.7}}
    assert B._asked_answered_note(meta) == ""                  # report
    monkeypatch.setenv(ENV, "0")
    assert B._asked_answered_note(meta) == ""
    monkeypatch.setenv(ENV, "1")
    assert B._asked_answered_note(meta) == NOTE
    assert B._asked_answered_note({}) == ""
    assert [r for r in _clean if r.get("event") == "asked_answered_note"]
    monkeypatch.setenv(ENV + "_NOTE", "0")
    assert B._asked_answered_note(meta) == ""                  # the reply still goes on; only the note is held back


# ---- where the hooks sit in the bridge (source pins, as the 11-29 one-word test does) -----------------------------------
SRC = Path(B.__file__).read_text(encoding="utf-8")


def test_the_fixed_list_no_longer_skips_before_the_fact_is_asked():
    branch = SRC.split("if (session_live(now) or line_in_window) and not gather_until:")[1].split("_barge_aside(_bt, \"no turn for her\")")[0]
    hook = branch.index("_asked_answered_turn(text, now)")
    assert hook < branch.index('_log({"event": "session_skip_short"')
    assert '"answers_question": _aa' in branch                 # the fact rides the turn's meta to the dispatch


def test_every_line_that_leaves_the_air_is_noted_and_the_dispatch_reads_the_note():
    speak = SRC.split("def speak_blocking(")[1].split("\ndef ")[0]
    assert "_asked_line_end(text" in speak
    disp = SRC.split("\ndef dispatch(user: str, meta: dict) -> None:")[1].split("\ndef ")[0]
    assert "_asked_answered_note(meta)" in disp
    ans = SRC.split("def note_turn_answered() -> None:")[1].split("\ndef ")[0]
    assert "asked_answered.KEPT.answered()" in ans


def test_an_office_close_drops_the_kept_question(monkeypatch, tmp_path, _clean):
    """The kept question is Crissa's own last sentence and may quote an open document: a real Office close (the bridge's own
    privacy_close, on a scratch home as tests/test_office_close_clean_20261213.py runs it) empties it and names the step."""
    import json
    import crissa_privacy_mode as pm
    from crissa_bridge import cancels, heard_roll, her_words, office_clean, privacy_calls
    monkeypatch.setenv("CRISSA_PRIVACY_MODE", "1")
    for m in (privacy_calls, pm, heard_roll, her_words, cancels):
        if hasattr(m, "HOME"):
            monkeypatch.setattr(m, "HOME", tmp_path, raising=False)
    monkeypatch.setattr(B, "clear_session_board", lambda: None)
    office_clean.forget_cache()
    office_clean._SPAN["since"] = 0.0
    aa = _aa()
    aa.KEPT.reset()
    aa.KEPT.line_ended("Shall I read clause four, the indemnity?", at=time.time())
    assert aa.KEPT.fact(time.time())["asked"] is True
    monkeypatch.setattr(privacy_calls, "close", lambda why: {"closed": ["/d/a.pdf"], "mode": "office", "buffer": "none"})
    (tmp_path / "privacy_mode.json").write_text(json.dumps({"mode": "home", "docs": []}))
    try:
        B.privacy_close("test", board=False)
    finally:
        office_clean.forget_cache()
    ev = [e for e in _clean if e["event"] == "office_close_cleared"][0]
    assert "asked question" in ev["cleared"], ev["cleared"]
    f = aa.KEPT.fact(time.time())
    assert f["asked"] is False and not f["question"]
