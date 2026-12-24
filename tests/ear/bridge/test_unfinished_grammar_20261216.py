"""b30 EAR_BRIDGE_UNFINISHED_GRAMMAR (default on): the ear's decoder puts '?' / '.' on a cut fragment, so the last sentence's
own words are read. The table is his real turns from bridge.log 12-09..12-16: CUT = a dispatched turn his next words finished
within seconds; WHOLE = turns that must keep today's wait. No model, network, microphone or sound."""
from __future__ import annotations

import pytest

import crissa_home
from crissa_bridge import speculate as S

ENV = ("CRISSA_EAR_SPECULATE", "CRISSA_SPEAK_GAP_S", "CRISSA_TURN_FINAL_S", "CRISSA_DIALS_AT_MIN",
       "EAR_BRIDGE_UNFINISHED_WAIT", "EAR_BRIDGE_UNFINISHED_WAIT_S", "EAR_BRIDGE_UNFINISHED_CAP_S",
       "EAR_BRIDGE_UNFINISHED_NO_END", "EAR_BRIDGE_UNFINISHED_EXTRA_S", "EAR_BRIDGE_UNFINISHED_GRAMMAR")

CUT = [  # (his words as dispatched, why) - the merged rule missed every one of these
    ("I'm trying to find it. Hang on, it's on my.", "hanging"),               # 12-14 13:23, then 'Notepad, but I can't find it.'
    ("Put it on our.", "hanging"),                                             # 12-14 13:26
    ("Hey, can you?", "no verb"),                                              # 12-14 14:53, then 'Can you review the Pacific Palms...'
    ("Yeah, how do you?", "no verb"),                                          # 12-16 13:04
    ("What I was going to say was, how do we make it so that you?", "no verb"),  # 12-16 13:05, then 'Have a tools index.'
    ("I was going to ask if you have a new tool to be able to create docs in HTML, like in bullet format, like when.", "hanging"),
    ("Could you read for me?", "no object"),                                   # the talk-over bench's Q.wav cut
    ("Hey, could you please read for me?", "no object"),
    ("Can you read for me from?", "hanging"),
    ("Can you check your?", "hanging"),
    ("Do you know anything about?", "hanging"),
    ("It might be in your.", "hanging"),
    ("Yeah, please, and then.", "joining"),
    ("Well, can you look up?", "no object"),
    ("I think it's.", "hanging"),
]
WHOLE = [  # his whole turns the grammar must not touch
    "Keep going.", "No, I wasn't talking to you. Keep going.", "How's it going?", "Which model are you?",
    "so where are you from?", "Yes, that's what I'm just talking about.", "Put it on our. Is this cloud oh, that's what I'm looking for.",
    "what can you do?", "Hey, what can you make?", "Go ahead and read.", "Do you have one of those?", "Are you not amazed at this?",
    "Did that fail to go through?", "I'm like, oh my!", "Just give me an opinion then.", "Look it up, then.",
    "Can you run that analysis tool?", "Can you run an analysis?", "You have no control over it.", "Let me show you the most recent.",
    "Thank you.", "I love you.", "Fill in the template for me.", "What is the cap rate?", "Can you read Genesis chapter two for me?",
]


@pytest.fixture(autouse=True)
def pack(monkeypatch, tmp_path):
    monkeypatch.setattr(crissa_home, "is_house", lambda manifest=None: False)
    for k in ENV:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(S, "HOME", tmp_path)
    S.reset()
    S.finished()
    yield tmp_path
    S.finished()
    S.reset()


@pytest.mark.parametrize("text,kind", CUT)
def test_his_cut_fragments_read_unfinished_and_the_merged_rule_missed_them(text, kind, monkeypatch):
    why = S.unfinished_why(text)
    assert S.unfinished(text) is True and why
    assert {"hanging": "hanging word", "no verb": "no verb", "no object": "no object", "joining": "joining word"}[kind] in why
    monkeypatch.setenv("EAR_BRIDGE_UNFINISHED_GRAMMAR", "0")
    assert S.unfinished(text) is False                     # today's rule: the decoder's mark wins


@pytest.mark.parametrize("text", WHOLE)
def test_his_whole_turns_keep_todays_wait(text):
    assert S.unfinished(text) is False, S.unfinished_why(text)


def test_the_wait_rides_on_his_dial(monkeypatch):
    monkeypatch.setenv("CRISSA_TURN_FINAL_S", "2.0")      # his Wall's talk.json all of 12-16
    assert S.final_s() == 2.0
    assert S.turn_final_s("Could you read for me?") == 3.0
    assert S.turn_final_s("Could you read Genesis for me?") == 2.0
    monkeypatch.setenv("EAR_BRIDGE_UNFINISHED_GRAMMAR", "0")
    assert S.turn_final_s("Could you read for me?") == 2.0


def test_held_through_his_pause_after_a_fragment_with_a_question_mark(monkeypatch):
    monkeypatch.setenv("CRISSA_TURN_FINAL_S", "2.0")
    now = 1000.0
    st = {"in_utterance": False, "decoding": False, "speech_at": now - 2.5}      # quiet 2.5 s after 'Hey, can you?'
    S.begin("Hey, can you?", {}, 1)
    assert S.held(now, st) is True
    assert S.held(now + 0.6, st) is False                  # 3.0 s: she goes
    S.begin("Can you run that analysis tool?", {}, 2)
    assert S.held(now, st) is False
