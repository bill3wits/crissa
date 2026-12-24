"""b30 12-22 afternoon: a low print NEARER THE PLAYED VOICE than any person is NOBODY whatever its level (EAR_OWN_NEARER_PLAYED).

The User, live 15:28:28: as the line "...the news, or something new?" ended the ear picked up "I'm in." (print 0.063 against
him, 0.187 against the played voice, 9.8 dB over the learned echo level). Step A's NOBODY needed the echo level, so it was
UNMATCHED, went on as his and was answered ("I'm in for what, though?"). His word: phantom. The rows below are every pickup
over the played voice of 12-22 with a verdict (the bridge's own_verdict rows), his voice and the leaks.
"""
from __future__ import annotations

import pytest

from crissa_bridge import own_verdict as BV
from crissa_ear import own_verdict as OV

#        text                                   person  played  over_dB
LEAKS = [("I'm in.",                             0.063, 0.1865,  9.8),
         ("Said.",                               0.101, 0.1487, 19.9),
         ("Yeah.",                               0.137, 0.193,  13.5)]
HIS_UNSTAMPED = [("Yeah, that's right.",         0.302, 0.0158, 16.9),
                 ("All right, we'll do.",        0.399, 0.0815, 18.8)]
HIS_STAMPED = [("What did it? What was the message?", 0.478, 0.1341, 27.9),
               ("I think they just caught the ship.", 0.555, 0.1045, 30.1),
               ("Oh no, that's okay. You did a good job. Thank you.", 0.618, 0.0442, 32.7)]


def _cls(person, played, over, *, stamped=False, nearer=True, on_air=True):
    return OV.classify(stamped=stamped, print_computed=True, print_why=None, sim_person=person, sim_played=played,
                       level_db=-52.0 + over, floor_db=-52.0, on_air=on_air, margin=6.0, low=0.15, agree=None, nearer=nearer)


@pytest.mark.parametrize("row", LEAKS, ids=[r[0] for r in LEAKS])
def test_a_leak_above_the_echo_level_is_nobody(row):
    _t, person, played, over = row
    got = _cls(person, played, over)
    assert got["class"] == OV.NOBODY and got["why"] == "low_print_and_nearer_the_played_voice"
    assert BV.decide(got) == ("refuse", "low_print_and_nearer_the_played_voice")
    assert BV.decide(got, exempt=True) == ("none", "name_or_stop_word_kept")       # the name, a stop word: kept, always


@pytest.mark.parametrize("row", LEAKS, ids=[r[0] for r in LEAKS])
def test_switch_off_is_step_a(row):
    _t, person, played, over = row
    got = _cls(person, played, over, nearer=False)
    assert got["class"] == OV.UNMATCHED and got["why"] == "level_above_echo"


@pytest.mark.parametrize("row", HIS_UNSTAMPED + HIS_STAMPED, ids=[r[0][:20] for r in HIS_UNSTAMPED + HIS_STAMPED])
def test_his_voice_is_never_nobody(row):
    _t, person, played, over = row
    assert _cls(person, played, over)["class"] == OV.UNMATCHED
    assert _cls(person, played, over, stamped=True)["class"] == OV.HIS


def test_a_low_print_unlike_the_played_voice_is_an_unknown_person():
    got = _cls(0.09, 0.03, 18.0)                 # low against him, lower still against the played voice: a guest in the room
    assert got["class"] == OV.UNMATCHED and BV.decide(got)[0] == "no_inherit"


def test_no_played_score_falls_back_to_the_level_rule():
    assert _cls(0.06, None, 3.0)["class"] == OV.NOBODY and _cls(0.06, None, 3.0)["why"] == "low_print_and_echo_level"
    assert _cls(0.06, None, 12.0)["class"] == OV.UNMATCHED


def test_off_the_air_nothing_is_nobody():
    assert _cls(0.063, 0.1865, 9.8, on_air=False)["class"] == OV.UNMATCHED


def test_the_switch_reads_the_environment():
    assert OV.nearer_played({}) is True and OV.nearer_played({"EAR_OWN_NEARER_PLAYED": "0"}) is False
