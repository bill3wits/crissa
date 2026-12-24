"""THE HOMOGRAPHS, 12-23 (his ear on the live Wall 07:36: "the source is CNBC's live market updates page" came out with
'live' as the verb). 'live' right after a determiner or a possessive is the describing word (rhymes with five), whatever
noun follows: the next-word list (long_before) could never name every noun. Same table, same code, same switch."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import speakable as S  # noqa: E402

TABLE = json.loads((ROOT / "config" / "speak-homographs.json").read_text())["words"]

LONG = [
    ("I have to correct myself, and the source is CNBC's live market updates page from this morning.",
     "I have to correct myself, and the source is CNBC's lyve market updates page from this morning."),
    ("the live market updates page", "the lyve market updates page"),
    ("It is on a live blog.", "It is on a lyve blog."),
    ("Their live numbers changed.", "Their lyve numbers changed."),
    ("Reuters's live page says so.", "Reuters's lyve page says so."),
    ("This live figure is from the exchange.", "This lyve figure is from the exchange."),
    ("There is no live data yet.", "There is no lyve data yet."),
]
KEPT = [
    # the verb stays the verb
    ("They live in Austin.", "They liv in Austin."),
    ("We live and learn.", "We liv and learn."),
    ("Let's live a little.", None),                 # never the long i by the possessive rule
    ("People that live there know.", None),         # 'that' and 'some' can lead the verb: not determiners here
    ("Some live in tents.", None),
    ("Is it live?", "Is it lyve?"),
    ("their lives", None),                          # another word of the table, untouched by this rule
]


@pytest.mark.parametrize("text,want", LONG)
def test_live_after_a_determiner_or_possessive_is_the_long_i(text, want):
    assert S.apply_homographs(text, TABLE) == want


@pytest.mark.parametrize("text,want", KEPT)
def test_the_verb_and_the_other_words_are_as_before(text, want):
    got = S.apply_homographs(text, TABLE)
    if want is None:
        assert "lyve " not in got + " " and "lyve." not in got
    else:
        assert got == want


def test_the_rule_is_data_and_an_empty_list_is_as_before():
    t = json.loads(json.dumps(TABLE))
    t["live"].pop("long_after_determiners", None)
    t["live"].pop("long_after_possessive", None)
    assert S.apply_homographs("the live market updates page", t) == "the live market updates page"
