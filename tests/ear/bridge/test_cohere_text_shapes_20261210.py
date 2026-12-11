"""Build 28, A12 step 3: what the new ear's TEXT changes downstream. Every sentence below is what Cohere Transcribe 2.0 nano
wrote for the owner's recorded clips and the wake corpus (the helper's study, share STUDY-20261210-b28-a12-cohere-ear.md), or
a close form of it. No model, no sound, no network. The interrupt-word list itself is NOT loosened here."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from crissa_bridge import consider, own_voice, reading_source as rs, wake
from crissa_ear import barge as EB
from crissa_ear import self_echo

ROOT = Path(__file__).resolve().parents[3]


# ---- (a) her name as the model writes it: Chrissa, Krissa, Krista ---------------------------------------------------------
@pytest.mark.parametrize("text,residual", [
    ("Hey, Chrissa!", ""),
    ("Hey, Krissa! Can you read from Genesis again for me?", "Can you read from Genesis again for me?"),
    ("Chrissa, what can you do?", "what can you do?"),
    ("Krissa, what time is it?", "what time is it?"),
    ("Hey, Krista.", ""),
    ("Krista, what time is it?", "what time is it?"),
    ("Hey Chris, stop.", "stop"),
    ("Chris, what time is it?", "what time is it?"),
])
def test_each_spelling_the_model_writes_wakes_her_as_a_call(text, residual):
    m = wake.wake_match(text)
    assert m["hit"] and m["profile"] == "crissa", (text, m)
    assert m["residual"].strip(" ,.-!?") == residual.strip(" ,.-!?"), (text, m)


@pytest.mark.parametrize("text", [
    "Hello, this is Krissa speaking one short line so the face can move.",
    "Thanks, Krista.",
    "Thanks, Chrissa.",
    "I told Chrissa about it.",
    "Krista is coming over.",
])
def test_a_mention_or_a_closing_still_does_not_wake_her(text):
    assert wake.wake_match(text)["hit"] is False, text


@pytest.mark.parametrize("name", ["chrissa", "krissa", "krista"])
def test_every_copy_of_the_barge_names_holds_the_three_spellings(name):
    assert name in self_echo.BARGE_NAMES and name in own_voice.BARGE_NAMES, name
    assert name in EB.her_names(), name


@pytest.mark.parametrize("text", ["Chrissa, stop.", "Krissa, wait one second.", "Krista, stop...", "Hey Chrissa, hold on."])
def test_over_her_line_a_named_stop_is_a_barge(text):
    m = wake.barge_match(text)
    assert m["hit"], (text, m)
    assert wake.stop_only(m["residual"]), (text, m)


@pytest.mark.parametrize("text", ["Krissa, what time is it.", "Krista, how are you.", "Chrissa, what do you think.",
                                  "Hey Krissa, can you read it.", "Chris, where is it."])
def test_a_whole_question_after_the_name_is_done_whichever_spelling(text):
    assert consider.whole_question(text) is True, text


# ---- (b) a leading "Okay" is dropped by the model: the rules need no greeting that is not there ---------------------------
@pytest.mark.parametrize("with_okay,without", [
    ("Okay, Chrissa, what time is it?", "Chrissa, what time is it?"),
    ("Okay Krissa, read Genesis.", "Krissa, read Genesis."),
    ("Okay, Krista, read it again.", "Krista, read it again."),
    ("Okay, Chrissa.", "Chrissa."),
    ("Okay, thanks Crissa.", "Thanks, Krista."),
])
def test_a_dropped_okay_changes_neither_the_wake_nor_the_ask(with_okay, without):
    a, b = wake.wake_match(with_okay), wake.wake_match(without)
    assert a["hit"] == b["hit"], (a, b)
    if a["hit"]:
        assert a["residual"].strip(" ,.-").lower() == b["residual"].strip(" ,.-").lower()
        assert a["profile"] == b["profile"]


def test_a_barge_name_alone_after_okay_or_not_is_the_same_call():
    assert wake.barge_match("Chrissa.")["hit"] and wake.barge_match("Okay, Chrissa.")["hit"]


# ---- (c) digits and number words are one thing for MATCHING ---------------------------------------------------------------
@pytest.mark.parametrize("heard,spoken", [
    ("Here is Genesis 1 from the web page.", "Here is Genesis one from the web page."),
    ("Genesis chapter 1", "Genesis chapter one"),
    ("verse 12 and 20", "verse twelve and twenty"),
    ("the 3rd day", "the third day"),
    ("chapter 21", "chapter twenty one"),
    ("the first of 10", "the 1st of ten"),
])
def test_the_echo_matcher_reads_digits_and_words_alike(heard, spoken):
    assert self_echo.text_match(heard, spoken) == 1.0, (heard, spoken)
    assert own_voice.text_match(heard, spoken) == 1.0, (heard, spoken)
    assert self_echo.text_match(spoken, heard) == 1.0


def test_the_echo_matcher_still_tells_different_numbers_apart():
    assert self_echo.text_match("Genesis 2 now", "Genesis one now") < 1.0
    assert own_voice.text_match("chapter 7", "chapter eight") < 1.0


def test_her_own_words_are_taken_out_of_a_heard_turn_with_digits():
    spoken = "Here is Genesis one from the web page and it begins in the beginning"
    kept, gone = self_echo.residue("Here is Genesis 1 from the web page", spoken)
    assert gone >= 6 and kept == "", (kept, gone)
    kept2, gone2 = self_echo.residue("Chrissa, stop. Here is Genesis 1 from the web", spoken)
    assert "stop" in kept2.lower() and gone2 >= 5
    assert own_voice.strip_her_words("Here is Genesis 1 from the web page", spoken) == ""


@pytest.mark.parametrize("ask,title,chapter", [
    ("Could you read for me from Genesis 1?", "Genesis", 1),
    ("Could you read for me from Genesis one?", "Genesis", 1),
    ("I'll maybe read from Genesis chapter 1.", "Genesis", 1),
    ("Please read Genesis chapter twenty one", "Genesis", 21),
    ("Please read Genesis chapter twenty-one", "Genesis", 21),
    ("Read Genesis chapter 21", "Genesis", 21),
    ("read Psalm 23", "Psalms", 23),
    ("read psalm twenty three", "Psalms", 23),
    ("read first corinthians chapter thirteen", "1 Corinthians", 13),
    ("read 1 corinthians 13", "1 Corinthians", 13),
])
def test_the_reading_parser_takes_digits_and_words_alike(ask, title, chapter):
    n = rs.named_text(ask)
    assert n is not None and (n["title"], n["chapter"]) == (title, chapter), (ask, n)


def test_a_title_matches_a_document_whether_its_number_is_a_digit_or_a_word():
    n = rs.Named(title="Catch twenty two", chapter=None, book="", author="")
    assert rs.title_match(n, "Catch-22", "")
    n2 = rs.Named(title="Catch 22", chapter=None, book="", author="")
    assert rs.title_match(n2, "Catch twenty-two", "")
    assert not rs.title_match(rs.Named(title="Catch 23", chapter=None, book="", author=""), "Catch-22", "")


def test_the_two_number_helpers_are_byte_equal():
    a = (ROOT / "modules/ear/crissa_ear/numwords.py").read_bytes()
    b = (ROOT / "modules/ear/crissa_bridge/numwords.py").read_bytes()
    assert a == b


# ---- (d) a trailing "..." on an unfinished phrase breaks neither the interrupt words nor the wake ------------------------
@pytest.mark.parametrize("text", ["Chris, I'm...", "Tell me what you...", "Hey Chrissa...", "Chrissa...", "Hey, Krista...",
                                  "Chrissa, wait…", "Krissa, stop..."])
def test_a_trailing_ellipsis_leaves_the_wake_as_it_was(text):
    plain = re.sub(r"(\.\.\.|…)\s*$", ".", text)
    a, b = wake.wake_match(text), wake.wake_match(plain)
    assert a["hit"] == b["hit"] and a["profile"] == b["profile"], (text, a, b)
    assert a["residual"].strip(" ,.-…") == b["residual"].strip(" ,.-…"), (text, a, b)


@pytest.fixture
def words_only(monkeypatch):
    """The pack's own rule (a kit, not the house): only an interrupt word or her name cuts her."""
    monkeypatch.setattr(EB, "_is_house", lambda: False)
    monkeypatch.setenv("CRISSA_BARGE_WORDS_ONLY", "1")


@pytest.mark.parametrize("text", ["Stop...", "Wait...", "Hold on...", "One second...", "Hang on…", "Stop talking...",
                                  "Never mind...", "Excuse me..."])
def test_a_trailing_ellipsis_leaves_the_interrupt_words_as_they_were(words_only, text):
    plain = re.sub(r"(\.\.\.|…)\s*$", ".", text)
    a = EB.judge_words(text, "")
    b = EB.judge_words(plain, "")
    assert a["strength"] == b["strength"] == 2, (text, a, b)
    if not text.startswith("Excuse"):
        assert wake.stop_only(text) == wake.stop_only(plain) is True


def test_the_interrupt_word_list_itself_is_not_loosened(words_only):
    """A bare 'So...' or 'What's up?' (what the model wrote for 'Stop!' on synthetic voices) is still no interrupt."""
    for t in ("So...", "What's up?", "Foxtop.", "Wyatt."):
        assert EB.judge_words(t, "")["strength"] == 0, t
    assert tuple(EB.DEFAULT_WORDS) == ("stop", "wait", "hold on", "hang on", "one second", "one sec", "pause", "quiet",
                                      "enough", "cancel", "never mind", "excuse me")
