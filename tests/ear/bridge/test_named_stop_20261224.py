"""Build 31 (12-24): a named request that ENDS a sentence waits the owner's dial, not the dial + 1.0 s.
The wake matcher takes the name off and strips the sentence's own full stop; the quiet wait then read 'no sentence end'
(7 of 7 named full-stop requests in the 2.0.0 record test waited 2.2 s on a 1.0 dial). The fact 'the heard words ended a
sentence' rides on the turn's meta (the raw heard text) and is read by speculate. Kill: EAR_BRIDGE_NAMED_STOP=0."""
from __future__ import annotations

import pytest

import crissa_home
from crissa_bridge import speculate as S
from crissa_bridge import wake

ENV = ("CRISSA_EAR_SPECULATE", "CRISSA_SPEAK_GAP_S", "CRISSA_TURN_FINAL_S", "CRISSA_DIALS_AT_MIN",
       "EAR_BRIDGE_UNFINISHED_WAIT", "EAR_BRIDGE_UNFINISHED_WAIT_S", "EAR_BRIDGE_UNFINISHED_CAP_S",
       "EAR_BRIDGE_UNFINISHED_NO_END", "EAR_BRIDGE_UNFINISHED_EXTRA_S", "EAR_BRIDGE_UNFINISHED_GRAMMAR",
       "EAR_BRIDGE_NAMED_STOP")


@pytest.fixture(autouse=True)
def pack(monkeypatch, tmp_path):
    monkeypatch.setattr(crissa_home, "is_house", lambda manifest=None: False)
    for k in ENV:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("CRISSA_TURN_FINAL_S", "1.0")
    monkeypatch.setattr(S, "HOME", tmp_path)
    S.reset()
    S.finished()
    yield
    S.finished()
    S.reset()


def _turn(raw: str) -> tuple[str, dict]:
    """What the bridge does: the wake matcher's residual is the turn's words; the meta carries the raw heard text."""
    wm = wake.wake_match(raw)
    assert wm["hit"], raw
    return wm["residual"], {"kind": wm["kind"], "text": raw}


@pytest.mark.parametrize("raw", [
    "Crissa, read me Genesis one.",
    "Krista, read me Genesis one.",
    "Hey Crissa, pull up the rent roll for Pacific Palms.",
    "Crissa, what time is it?",
    "Crissa, stop talking!",
    "Crissa, open the lease.",
])
def test_a_named_sentence_waits_the_dial(raw):
    user, meta = _turn(raw)
    S.begin(user, meta, 1)
    assert S.turn_final_s() == 1.0
    assert S.unfinished_why(S.judged_text(S._CUR["rec"])) == ""


@pytest.mark.parametrize("raw", [
    "Crissa, could you",
    "Crissa, could you.",                  # a stray stop after a hanging word is still unfinished
    "Crissa, pull up the rent roll and",
    "Crissa, pull up the rent roll for the,",
    "Crissa, read me Genesis one",         # no mark at all
])
def test_a_named_turn_that_stops_mid_sentence_still_waits_longer(raw):
    user, meta = _turn(raw)
    S.begin(user, meta, 1)
    assert S.turn_final_s() == 2.2


def test_later_words_without_a_mark_are_not_lifted_by_the_first_chunk():
    user, meta = _turn("Crissa, read me Genesis one.")
    S.begin(user + " and then the", meta, 1)          # the gather appended an unfinished chunk
    assert S.turn_final_s() == 2.2


def test_the_kill_switch_gives_back_todays_wait(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_NAMED_STOP", "0")
    user, meta = _turn("Crissa, read me Genesis one.")
    S.begin(user, meta, 1)
    assert S.turn_final_s() == 2.2


def test_the_residual_text_is_unchanged():
    assert wake.wake_match("Crissa, read me Genesis one.")["residual"] == "read me Genesis one"


# ── L10 (b31 wave 3): the name-interrupt road rebuilds "Hey Crissa, " + residual and used to lose the end mark ──
def _rebuilt(raw: str) -> tuple[str, dict]:
    """What the bridge's name-interrupt road does when the ear wrote her name as 'Chris': barge_match's residual, rebuilt."""
    bm = wake.barge_match(raw)
    assert bm["hit"] and bm["via"] == "barge", (raw, bm)
    text = S.carry_end_mark(raw, "Hey Crissa, " + str(bm["residual"]).strip())
    wm = wake.wake_match(text)
    assert wm["hit"], text
    return wm["residual"], {"kind": wm["kind"], "text": text}


@pytest.mark.parametrize("raw", ["Christmas, read me Genesis one.", "Christmas, open the lease.", "Christmas, what time is it?"])
def test_name_interrupt_rebuild_keeps_the_end_mark(raw):
    assert S.carry_end_mark(raw, "Hey Crissa, " + wake.barge_match(raw)["residual"].strip())[-1] in ".?"
    user, meta = _rebuilt(raw)
    S.begin(user, meta, 1)
    assert S.turn_final_s() == pytest.approx(1.0)


def test_name_interrupt_rebuild_without_the_fix_waits_longer():
    raw = "Christmas, read me Genesis one."
    bm = wake.barge_match(raw)
    wm = wake.wake_match("Hey Crissa, " + str(bm["residual"]).strip())
    S.begin(wm["residual"], {"kind": wm["kind"], "text": "Hey Crissa, " + str(bm["residual"]).strip()}, 1)
    assert S.turn_final_s() > 1.0          # the fault: no mark on the rebuilt text


def test_carry_end_mark_only_when_the_residual_is_the_tail():
    assert S.carry_end_mark("Chris, stop.", "Hey Crissa, stop") == "Hey Crissa, stop."
    assert S.carry_end_mark("Chris, stop.", "Hey Crissa, stop.") == "Hey Crissa, stop."
    assert S.carry_end_mark("Chris, could you", "Hey Crissa, could you") == "Hey Crissa, could you"
    assert S.carry_end_mark("Now one. Chris, read it.", "Hey Crissa, something else") == "Hey Crissa, something else"


def test_carry_end_mark_off_with_the_switch(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_NAMED_STOP", "0")
    assert S.carry_end_mark("Chris, stop.", "Hey Crissa, stop") == "Hey Crissa, stop"
