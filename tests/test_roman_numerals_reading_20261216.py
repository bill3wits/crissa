"""b30, his 12-16 16:03 reading of Great Expectations from gutenberg.org: 'Chapter I' was read as the letter / the word 'I'
and the first 753 characters she read were the book's contents list, as letters, for 83 s.

CRISSA_ROMAN_NUMERALS (lib/speakable.py, default 1; spoken only): a valid Roman numeral after Chapter / Book / Part / ... is
read as the number, a numeral heading on its own as the number, a numeral after a name as 'the Eighth'; the pronoun I, a
single letter mid-sentence, acronyms and words are never touched.
CRISSA_READING_SKIP_CONTENTS (crissa_bridge/own_tools.py, default 1): a chapter asked for starts at its own heading in the
body (the one followed by prose), never a contents entry; a Gutenberg book read from its top starts at its first chapter;
its [Illustration] lines are dropped. 0 = today for both."""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "modules" / "ear"))
import speakable as S  # noqa: E402
from crissa_bridge import own_tools as o  # noqa: E402


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    for k in ("CRISSA_ROMAN_NUMERALS", "CRISSA_READING_SKIP_CONTENTS", "HOUSE_SPEAK_HOMOGRAPHS"):
        monkeypatch.delenv(k, raising=False)


# ---- the spoken rule: real lines -----------------------------------------------------------------------------------
@pytest.mark.parametrize("said,want", [
    # his reading's first piece (the Great Expectations contents, as the bridge joins it)
    ("Contents Chapter I. Chapter II. Chapter III. Chapter IV. Chapter IX. Chapter XIV. Chapter XLVIII. Chapter XLIX. "
     "Chapter L. Chapter LIX.",
     "Contents Chapter One. Chapter Two. Chapter Three. Chapter Four. Chapter Nine. Chapter Fourteen. "
     "Chapter Forty-eight. Chapter Forty-nine. Chapter Fifty. Chapter Fifty-nine."),
    ("Chapter I. My father's family name being Pirrip, and my Christian name Philip, I called myself Pip.",
     "Chapter One. My father's family name being Pirrip, and my Christian name Philip, I called myself Pip."),
    ("CHAPTER XIV.", "CHAPTER Fourteen."),
    ("Book I, Chapter II", "Book One, Chapter Two"),
    ("Part I of the series.", "Part One of the series."),
    ("Volume III and Vol. IV", "Volume Three and Vol. Four"),
    ("Act iv, scene ii.", "Act Four, scene Two."),
    ("Act V, Scene I.", "Act Five, Scene One."),
    ("Psalm XXIII.", "Psalm Twenty-three."),
    ("Section IX, Article V and Appendix IV, Canto XXXIV.", "Section Nine, Article Five and Appendix Four, Canto Thirty-four."),
    ("World War I and World War II.", "World War One and World War Two."),
    ("Type I diabetes; a Phase II trial; Stage IV; Fund III; Title IX.",
     "Type One diabetes; a Phase Two trial; Stage Four; Fund Three; Title Nine."),
    ("Super Bowl LVII.", "Super Bowl Fifty-seven."),
    # a heading on its own
    ("XIV.\n\nIt was a dark night.", "Fourteen.\n\nIt was a dark night."),
    ("I.\nThe Period", "One.\nThe Period"),
    ("XVIII\n\nShall I compare thee to a summer's day?", "Eighteen\n\nShall I compare thee to a summer's day?"),
    ("on the marshes. XIV. It was cold.", "on the marshes. Fourteen. It was cold."),
    ("end of the first. I. My father", "end of the first. One. My father"),
    # names
    ("Henry VIII had six wives.", "Henry the Eighth had six wives."),
    ("Henry VIII's wives", "Henry the Eighth's wives"),
    ("Louis XIV built Versailles.", "Louis the Fourteenth built Versailles."),
    ("Pope John XXIII opened the council.", "Pope John the Twenty-third opened the council."),
    ("Queen Elizabeth II and King Charles III.", "Queen Elizabeth the Second and King Charles the Third."),
    ("Queen Elizabeth I was crowned in 1559.", "Queen Elizabeth the First was crowned in 1559."),
    ("the reign of Elizabeth I.", "the reign of Elizabeth the First."),
    ("Henry V and Charles V.", "Henry the Fifth and Charles the Fifth."),
    ("Thurston Howell III", "Thurston Howell the Third"),
    ("Pope Leo XIII wrote it.", "Pope Leo the Thirteenth wrote it."),
])
def test_a_numeral_is_read_as_its_number(said, want):
    assert S.spoken_roman_numerals(said) == want


@pytest.mark.parametrize("said", [
    # the pronoun I
    "I give Pirrip as my father's family name.",
    "Pip and I went down to the marshes.",
    "So, I called myself Pip, and came to be called Pip.",
    "That's the part I like best.",
    "In this section I will show the totals.",
    "The book I read last week.",
    "Tell George I said hello.",
    "Who did it? I. Then he ran.",
    "I'm here and I'll stay, I've said, I'd go.",
    "Joe and I, Pip, Mrs. Joe Gargery.",
    "I\nwent home",
    # a single letter mid-sentence
    "Take vitamin C and Vitamin D.",
    "Medicare Part D covers it; see Appendix C and Part C.",
    "Malcolm X spoke. The Model X and the Xbox Series X.",
    "Draw a V shape; the letter X marks it; size L.",
    "V. S. Naipaul and I. M. Pei.",
    "Mr. V. Smith arrived.",
    # words and acronyms
    "DID he say CIVIL or LIVID? MIX it, MILD.",
    "Washington DC, John Smith MD, Studio MIX, Apple ML, the CD, my CV.",
    "the chapter mix and Part mix",
    "Chapter Mix and Book Civil",
    "XL t-shirt, an X-ray, a V-neck.",
])
def test_the_pronoun_letters_and_words_are_never_touched(said):
    assert S.spoken_roman_numerals(said) == said


def test_switch_off_is_today():
    import os
    os.environ["CRISSA_ROMAN_NUMERALS"] = "0"
    try:
        assert S.spoken_roman_numerals("Chapter XIV. Henry VIII.") == "Chapter XIV. Henry VIII."
        assert "Chapter XIV" in S.for_speech("Chapter XIV.")
    finally:
        del os.environ["CRISSA_ROMAN_NUMERALS"]


def test_voice_and_mouth_read_the_same_words_the_screen_keeps_the_numeral():
    line = "Chapter I. My father's family name being Pirrip."
    assert S.for_speech(line).startswith("Chapter One.")
    assert S.for_mouth(line).startswith("Chapter One.")                      # the mouth sheet: the same text as the voice
    assert S.for_turbo_tts(line)[0].startswith("Chapter One.")
    assert "Chapter I." in S.for_display(line)                               # the screen as written


def test_roman_value():
    assert [S.roman_value(x) for x in ("I", "iv", "XIV", "XLIX", "LIX", "MCMXCIX", "MIX")] == [1, 4, 14, 49, 59, 1999, 1009]
    assert [S.roman_value(x) for x in ("DID", "IIII", "VX", "MILL", "CIVIL", "LIVID", "")] == [None] * 7


# ---- the reading path: the contents list is skipped ----------------------------------------------------------------
BODY = ("Lorem ipsum dolor sit amet, consectetur adipiscing elit, sed do eiusmod tempor incididunt ut labore et dolore "
        "magna aliqua. ") * 6
GE = ("*** START OF THE PROJECT GUTENBERG EBOOK GREAT EXPECTATIONS ***\n\n\n\n\n[Illustration]\n\nGreat Expectations\n\n"
      "[1867 Edition]\n\nby Charles Dickens\n\n\nContents\n\n"
      + "".join(" Chapter %s.\n" % r for r in ("I", "II", "III", "IV", "V"))
      + "\n\n[Illustration]\n\nChapter I.\n\nMy father's family name being Pirrip, and my Christian name Philip. " + BODY
      + "\n\n[Illustration: The churchyard]\n\n" + BODY
      + "\n\nChapter II.\n\nMy sister, Mrs. Joe Gargery, was more than twenty years older than I. " + BODY
      + "\n\nChapter III.\n\nIt was a rimy morning, and very damp. " + BODY
      + "\n\nChapter IV.\n\nI fully expected to find a Constable in the kitchen. " + BODY
      + "\n\nChapter V.\n\nThe apparition of a file of soldiers. " + BODY)


@pytest.mark.parametrize("form", [
    "lines",                                      # the Gutenberg text as it comes: one contents entry a line
    "joined",                                     # the contents on one line (as his 16:01 reading's known text held it)
    "flat",                                       # every line joined
])
def test_chapter_starts_at_its_own_heading_not_the_contents(form):
    text = GE
    if form == "joined":
        text = text.replace(".\n Chapter", ". Chapter")
    elif form == "flat":
        text = " ".join(text.split())
    for n, opens in ((1, "My father's family"), (2, "My sister"), (3, "It was a rimy"), (5, "The apparition")):
        at = o.chapter_at(text, n)
        assert at is not None, (form, n)
        assert text[at:at + 200].split(".", 1)[1].strip().startswith(opens), (form, n, text[at:at + 80])
    assert o.chapter_at(text, 9) is None


def test_web_read_doc_and_web_read_start_at_the_chapter(monkeypatch):
    monkeypatch.setattr(o, "_fetch", lambda url: GE)
    monkeypatch.setattr(o, "_note_turn", lambda *a, **k: None)
    fail, doc = o.web_read_doc("https://www.gutenberg.org/ebooks/1400", find="CHAPTER 1", title="Great Expectations")
    assert fail == "" and doc["text"].startswith("Chapter I.\n\nMy father's family name")
    assert "Illustration" not in doc["text"] and "Contents" not in doc["text"]
    _f, doc2 = o.web_read_doc("https://www.gutenberg.org/ebooks/1400", find="CHAPTER 2")
    assert doc2["text"].startswith("Chapter II.\n\nMy sister")
    out = o.web_read("https://www.gutenberg.org/ebooks/1400", find="chapter 3")
    assert "\nChapter III.\n\nIt was a rimy" in out and "Contents" not in out
    # read from the top (no chapter): past the contents, at chapter one's own heading
    _f, top = o.web_read_doc("https://www.gutenberg.org/ebooks/1400")
    assert top["text"].startswith("Chapter I.\n\nMy father's")


def test_the_heading_then_reads_as_chapter_one(monkeypatch):
    monkeypatch.setattr(o, "_fetch", lambda url: GE)
    monkeypatch.setattr(o, "_note_turn", lambda *a, **k: None)
    _f, doc = o.web_read_doc("https://www.gutenberg.org/ebooks/1400", find="CHAPTER 1")
    assert re.match(r"Chapter One\.+ My father.s family name", S.for_speech(doc["text"][:200]))


def test_skip_contents_off_is_today(monkeypatch):
    monkeypatch.setenv("CRISSA_READING_SKIP_CONTENTS", "0")
    monkeypatch.setattr(o, "_fetch", lambda url: GE)
    monkeypatch.setattr(o, "_note_turn", lambda *a, **k: None)
    fail, doc = o.web_read_doc("https://www.gutenberg.org/ebooks/1400", find="CHAPTER 1")
    assert doc is None and "not on that page" in fail                         # today: 'CHAPTER 1' is not in a book of I, II
    _f, top = o.web_read_doc("https://www.gutenberg.org/ebooks/1400")
    assert top["text"].startswith("[Illustration]")                           # today: the contents list was read


def test_a_book_with_digit_or_word_headings():
    book = ("CONTENTS\n\nCHAPTER 1. Loomings\nCHAPTER 2. The Carpet-Bag\n\n\nCHAPTER 1. Loomings.\n\nCall me Ishmael. " + BODY
            + "\n\nCHAPTER 2. The Carpet-Bag.\n\nI stuffed a shirt or two. " + BODY)
    at = o.chapter_at(book, 1)
    assert book[at:].startswith("CHAPTER 1. Loomings.\n\nCall me Ishmael")
    words = "Contents\nChapter One\nChapter Two\n\nChapter One\n\nIt began. " + BODY + "\n\nChapter Two\n\nThen. " + BODY
    assert words[o.chapter_at(words, 2):].startswith("Chapter Two\n\nThen.")
