"""12-07, 02:48:10: 'Why did you stop?' over her reading cut her itself (cancel barge_turn) while the picture had fallen behind; the brain, given the
record, said 'You stopped me, so I stopped.' A question ABOUT a stop or pause, within seconds of the cut, is not a stop request: the note says so
and asks for one short line and the reading resumed at the start of the sentence. Kill EAR_BRIDGE_STOP_QUESTION=0."""
import time

import pytest

from crissa_bridge import cancels


REC = {"ts": 1000.0, "why": "barge_turn", "request": "Crissa, read Genesis chapter two, please.", "said": "x", "last_sentence": "and man became a living soul."}


@pytest.mark.parametrize("q", ["Why did you stop?", "Why'd you stop?", "why did you pause", "What happened?", "And why did you stop reading?"])
def test_a_question_about_the_stop_is_recognised(q):
    assert cancels.stop_question(q, REC, now=1003.0)


@pytest.mark.parametrize("q", ["Stop.", "Read it again", "Why is the sky blue?", "Hey Crissa, stop reading", "Go on"])
def test_other_things_are_not(q):
    assert not cancels.stop_question(q, REC, now=1003.0)


def test_only_when_that_very_utterance_cut_her_and_soon():
    assert not cancels.stop_question("Why did you stop?", dict(REC, why="name"), now=1003.0)
    assert not cancels.stop_question("Why did you stop?", REC, now=1000.0 + cancels.STOP_QUESTION_WITHIN_S + 1)
    assert not cancels.stop_question("Why did you stop?", None)


def test_the_note_says_he_did_not_ask_her_to_stop(monkeypatch, tmp_path):
    monkeypatch.setattr(cancels, "HOME", tmp_path)
    cancels._NOTE.update(pending=True, rec=dict(REC, ts=time.time()))
    n = cancels.context_note(user="Why did you stop?")
    assert "did NOT ask you to stop" in n and "start of the sentence" in n and "otherwise answer only this turn" not in n
    cancels._NOTE.update(pending=True, rec=dict(REC, ts=time.time()))
    assert "otherwise answer only this turn" in cancels.context_note(user="Read it again")


def test_the_kill(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_STOP_QUESTION", "0")
    assert not cancels.stop_question("Why did you stop?", dict(REC, ts=time.time()))
