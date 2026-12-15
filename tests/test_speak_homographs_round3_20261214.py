"""HER HOMOGRAPHS, ROUND 3 (12-14 12:01, his ear on the live Wall: 'Right, in that sentence live means broadcast, so it's the one
that rhymes with five, We will go live on Friday.' came out with the first 'live' wrong). Same table (config/speak-homographs.json),
same code (lib/speakable.apply_homographs), same switch HOUSE_SPEAK_HOMOGRAPHS:
 1 be-verb + live ('Is it live or recorded?', 'The show is live.'), a sentence that starts 'Live from / at / on';
 2 be-verb + lead with nothing after it ('The pipes are lead.') = led;
 3 THE WORD NAMED AS A WORD takes the way the same word was respelled in the same sentence or the ones next to it, else it is left."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import speakable as S  # noqa: E402

CASES = [
    # 1 live
    ("Is it live or recorded?", "Is it lyve or recorded?"),
    ("Are they live now?", "Are they lyve now?"),
    ("Was it live?", "Was it lyve?"),
    ("The show is live.", "The show is lyve."),
    ("Live from New York.", "Lyve from New York."),
    ("Live at the garden tonight.", "Lyve at the garden tonight."),
    ("Live on Friday we start.", "Lyve on Friday we start."),
    ("The game was live and recorded.", "The game was lyve and recorded."),
    ("Is it live and in person?", "Is it lyve and in person?"),
    ("We stream live or recorded.", "We stream lyve or recorded."),
    # stays
    ("I live and work in Dallas.", "I liv and work in Dallas."),
    ("They want to live or die free.", "They want to liv or die free."),
    ("Where do you live?", "Where do you liv?"),
    # 2 lead
    ("The pipes are lead.", "The pipes are led."),
    ("The old pipe is lead.", "The old pipe is led."),
    ("The pipes were lead and copper.", "The pipes were led and copper."),
    ("The paint is lead, not zinc.", "The paint is led, not zinc."),
    ("Is the pipe lead?", "Is the pipe led?"),
    ("The roof flashing is lead too.", "The roof flashing is led too."),
    ("The solder was lead-based.", "The solder was led-based."),
    # stays
    ("She is lead on the project.", "She is lead on the project."),
    ("He is lead singer.", "He is lead singer."),
    ("The lead time is long.", "The lead time is long."),
    ("Please lead the way.", "Please lead the way."),
    # 3 the word named as a word
    ("Right, in that sentence live means broadcast, so it's the one that rhymes with five, We will go live on Friday.",
     "Right, in that sentence lyve means broadcast, so it's the one that rhymes with five, We will go lyve on Friday."),
    ("The word live has two sounds. We will go live on Friday.", "The word lyve has two sounds. We will go lyve on Friday."),
    ("We will go live on Friday. The word live there means broadcast.",
     "We will go lyve on Friday. The word lyve there means broadcast."),
    ("The word live has two sounds.", "The word live has two sounds."),                      # nothing to go by: left
    ("I live here and the show is live. The word live is odd.", "I liv here and the show is lyve. The word live is odd."),   # two ways: left
    ("I live here. The show is live. The word live is odd.", "I liv here. The show is lyve. The word lyve is odd."),       # the sentence before wins (a miss if both were meant)
    ("The word read has two sounds. I read it yesterday.", "The word red has two sounds. I red it yesterday."),
    ("The word lead means metal here. The pipes are lead.", "The word led means metal here. The pipes are led."),
]


@pytest.mark.parametrize("src,want", CASES)
def test_round_three(monkeypatch, src, want):
    monkeypatch.setenv("HOUSE_SPEAK_HOMOGRAPHS", "1")
    assert S.for_speech(src) == want


def test_off_is_today(monkeypatch):
    monkeypatch.setenv("HOUSE_SPEAK_HOMOGRAPHS", "0")
    for src, _ in CASES:
        assert S.for_speech(src) == src


def test_a_quoted_word_is_named_too_when_the_quotes_are_still_there():
    """for_speech strips quotes before the table runs, so this holds only where apply_homographs sees the raw text."""
    tab = S._homograph_table()
    out = S.apply_homographs('He said "live" and meant the show. It is live now.', tab)
    assert out == 'He said "lyve" and meant the show. It is lyve now.'
