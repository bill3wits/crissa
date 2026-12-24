"""b30 12-17 A READING STARTS AT THE TEXT (CRISSA_READING_CLEAN, default 1): his Iliad from a library site read the page's notes and
its CONTENTS list for ~2.5 min before the poem, said '[1]' '[8]' line markers and read an ALL-CAPS heading as capitals.
The page is tests/data/reading/lamp-library-iliad-1-invented.txt: an INVENTED library page of the same shape as his (a site
menu, notes, a CONTENTS list, bracketed line numbers, a link-list tail; every word ours) around the public-domain 1924 Murray
translation of Book 1."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modules" / "ear"))
from crissa_bridge import reading_source as R  # noqa: E402
from crissa_bridge import todo_carry  # noqa: E402

PAGE = (ROOT / "tests" / "data" / "reading" / "lamp-library-iliad-1-invented.txt").read_text(encoding="utf-8")
ASK = "Will you read for me from the Iliad? Chapter One."
PROSE = ("It was a bright cold day in the hall, and the clocks were striking thirteen while the guests came in, "
         "each of them carrying a lamp and a long story about the road. ") * 12


def test_the_iliad_page_starts_at_the_poem_and_ends_with_it(monkeypatch):
    monkeypatch.delenv("CRISSA_READING_CLEAN", raising=False)
    v, did = R.voice_text(PAGE, ASK)
    assert v.lstrip().startswith("The Iliad Book 1, Translated by A. T. Murray")
    assert "CONTENTS" not in v and "The Gathering of the Host" not in v and "invented reading room" not in v
    assert "[1]" not in v and "[8]" not in v and "[605]" not in v
    assert v.rstrip().endswith("Hera of the golden throne.")
    assert "NEW IN THE READING ROOM" not in v and "An Old Epic" not in v
    assert did["line_marks"] >= 40 and did["front_chars"] > 1500 and did["tail_chars"] > 1000 and did["caps_lines"] == 1
    voice, _n = todo_carry.text_for_voice(v, "Homer, Iliad - Book One")
    first, second = voice.split("\n\n")[:2]
    assert first == "The Iliad Book 1, Translated by A. T. Murray"
    assert second.startswith("The wrath sing, goddess, of Peleus' son, Achilles")


def test_off_is_today_byte_for_byte(monkeypatch):
    monkeypatch.setenv("CRISSA_READING_CLEAN", "0")
    assert R.voice_text(PAGE, ASK) == (PAGE, {})


def test_his_ask_for_the_contents_keeps_them():
    v, did = R.voice_text(PAGE, "Read me the table of contents of the Iliad")
    assert did.get("contents_asked") and "The Iliad Contents" in v and "The Gathering of the Host" in v


def test_a_list_whose_first_entry_comes_again_starts_at_that_heading():
    text = "My Book\n\nContents\n\nChapter 1\nChapter 2\nChapter 3\nChapter 4\n\nChapter 1\n\n" + PROSE
    v, did = R.voice_text(text)
    assert v.startswith("Chapter 1\n\nIt was a bright cold day") and did["front_chars"] > 0


def test_no_list_or_too_little_after_it_reads_as_today():
    plain = "A Letter\n\n" + PROSE
    assert R.voice_text(plain)[0] == plain
    short = "Contents\n\nOne\nTwo\nThree\n\nIt was a short note about the hall, and nothing more was said that day at all."
    v, did = R.voice_text(short)
    assert "front_chars" not in did and v.startswith("Contents")


def test_line_markers_go_from_the_voice_mid_text_too():
    v, did = R.voice_text("[1] Sing of the wrath. [8] Who then of the gods? And [22] then all shouted.")
    assert v.strip() == "Sing of the wrath. Who then of the gods? And then all shouted." and did["line_marks"] == 3
    assert R.voice_text("He paid [sic] the price in 1924.")[0] == "He paid [sic] the price in 1924."


def test_caps_headings_as_words_roman_numerals_and_initials_kept():
    assert R.caps_line_as_words("BOOK IV: THE WAR OF THE GODS") == "Book IV: The War of the Gods"
    assert R.caps_line_as_words("THE ILIAD BOOK 1, TRANSLATED BY A. T. MURRAY") == "The Iliad Book 1, Translated by A. T. Murray"
    assert R.caps_line_as_words("Homer, ILIAD Book 1 - Theoi Classical Texts") == "Homer, ILIAD Book 1 - Theoi Classical Texts"
    assert R.caps_line_as_words("NASA") == "NASA"                     # one word: an acronym, as written


def test_a_link_list_after_a_short_reading_is_dropped_but_a_poem_of_short_lines_is_kept():
    links = "\n\n".join("Author %d, Work" % i for i in range(8))
    v, did = R.voice_text(PROSE + "\n\n" + links)
    assert "Author" not in v and did["tail_chars"] > 0
    poem = PROSE + "\n\nThe end of all our day,\nthe lamps are low"           # under 6 short lines: kept
    assert R.voice_text(poem)[0].rstrip().endswith("the lamps are low")


def test_the_bridge_cleans_at_both_reading_roads():
    src = (ROOT / "modules" / "ear" / "crissa_bridge" / "ear_bridge.py").read_text()
    assert src.count("reading_source.voice_text(_text,") == 2
