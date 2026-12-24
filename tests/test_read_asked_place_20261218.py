"""b30 12-18 A READING STARTS WHERE HE ASKED (CRISSA_READ_ASKED_PLACE, default 1): his 'read me the first chapter of Pride and
Prejudice' began at the book's preface. Fixture text only (an INVENTED Gutenberg-shaped book: licence header, preface, a contents
list naming Chapter I..III, then the chapters); no network."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modules" / "ear"))
from crissa_bridge import reading_source as R  # noqa: E402

P = ("The lamps along the quiet road were lit one by one while the neighbours talked of weather and of wedding plans, "
     "and nobody thought it strange that the stranger knew every name. ")


def para(tag: str) -> str:
    return (tag + " " + P * 3).strip()


BOOK = "\n".join([
    "The Project Gutenberg eBook of A Quiet Road", "", "*** START OF THE PROJECT GUTENBERG EBOOK 99999 ***", "",
    "A QUIET ROAD", "", "by Nobody Real", "", "PREFACE", "", para("This preface was written long after the book."), "",
    "CONTENTS", "", "Chapter I.", "Chapter II.", "Chapter III.", "", "",
    "Chapter I.", "", para("First chapter text."), "",
    "Chapter II.", "", para("Second chapter text."), "",
    "Chapter III.", "", para("Third chapter text."), "",
    "BOOK TWO", "", "*** END OF THE PROJECT GUTENBERG EBOOK 99999 ***", ""])


def doc(text=BOOK, ref="https://www.gutenberg.org/ebooks/99999"):
    return {"text": text, "ref": ref, "title": "A Quiet Road"}


def test_parse_place_forms():
    pp = R.parse_place
    assert pp("read me the first chapter of Pride and Prejudice") == {"kind": "chapter", "n": 1}
    assert pp("read chapter three of Emma") == {"kind": "chapter", "n": 3}
    assert pp("read chapter 12 of Emma") == {"kind": "chapter", "n": 12}
    assert pp("read Emma chapter IV") == {"kind": "chapter", "n": 4}
    assert pp("read chapter one of Emma") == {"kind": "chapter", "n": 1}
    assert pp("read me book two of the Iliad") == {"kind": "book", "n": 2}
    assert pp("read the second chapter of Emma") == {"kind": "chapter", "n": 2}
    assert pp("read the preface of Emma")["kind"] == "preface"
    assert pp("read Emma from the beginning")["kind"] == "beginning"
    assert pp("read me Pride and Prejudice") is None


def test_first_chapter_skips_preface_and_contents():
    d = R.apply_place(doc(), R.parse_place("read me the first chapter of A Quiet Road"))
    assert d["text"].startswith("Chapter I.") and "First chapter text" in d["text"][:80]
    assert "PREFACE" not in d["text"] and "place_note" not in d


def test_chapter_two_and_three():
    d = R.apply_place(doc(), {"kind": "chapter", "n": 2})
    assert d["text"].startswith("Chapter II.\n\nSecond chapter text")
    d = R.apply_place(doc(), R.parse_place("read chapter III of A Quiet Road"))
    assert d["text"].startswith("Chapter III.")


def test_not_found_starts_at_chapter_one_with_a_line():
    d = R.apply_place(doc(), {"kind": "chapter", "n": 9})
    assert d["text"].startswith("Chapter I.\n") and "First chapter" in d["text"][:80]
    assert d["place_note"] == "I couldn't find chapter 9, so I'm starting at chapter 1."


def test_no_ask_on_gutenberg_starts_at_first_chapter():
    d = R.apply_place(doc(), None)
    assert d["text"].startswith("Chapter I.") and "PREFACE" not in d["text"]


def test_beginning_keeps_everything():
    d = R.apply_place(doc(), R.parse_place("read A Quiet Road from the beginning"))
    assert d["text"] == BOOK


def test_preface_ask_starts_at_the_preface():
    d = R.apply_place(doc(), R.parse_place("read me the preface of A Quiet Road"))
    assert d["text"].startswith("PREFACE") and "preface was written" in d["text"][:80]


def test_book_heading_found():
    t = "Intro\n\nBOOK ONE\n\n" + para("Book one text.") + "\n\nBOOK TWO\n\n" + para("Book two text.") + "\n"
    d = R.apply_place(doc(t, "https://example.org/x"), {"kind": "book", "n": 2})
    assert d["text"].startswith("BOOK TWO")


def test_non_book_and_scripture_untouched():
    t = "A short poem page.\n\n" + para("Some lines of verse.")
    assert R.apply_place(doc(t, "https://example.org/p"), {"kind": "chapter", "n": 4})["text"] == t
    assert "place_note" not in R.apply_place(doc(t, "https://example.org/p"), {"kind": "chapter", "n": 4})
    b = doc(BOOK, "https://bible-api.com/genesis%201")
    assert R.apply_place(b, {"kind": "chapter", "n": 2})["text"] == BOOK


def test_resolve_applies_and_switch_off(monkeypatch):
    monkeypatch.setattr(R, "named_for", lambda a, t="", p=False: R.Named(title="A Quiet Road", chapter=None, book="", author=""))
    monkeypatch.setattr(R, "step_web", lambda n, dl, search=True: doc())
    monkeypatch.setattr(R, "_library_on", lambda: False)
    got, rec = R.resolve("read me the first chapter of A Quiet Road", private=False, cap_chars=20000)
    assert got["text"].startswith("Chapter I.")
    monkeypatch.setenv("CRISSA_READ_ASKED_PLACE", "0")
    got, rec = R.resolve("read me the first chapter of A Quiet Road", private=False, cap_chars=20000)
    assert got["text"] == BOOK


# ---- R1 / R2 (b30 12-18): the place is found in the WHOLE text, then the reading is cut; one number reader for every kind -----------------

def _long_work(kind="BOOK", sep="\n\n", filler=40):
    """An invented work whose second / twenty-first part sits far past 20,000 characters."""
    parts = []
    for i in range(1, 23):
        words = {1: "ONE", 2: "TWO", 21: "TWENTY-ONE", 22: "TWENTY-TWO"}.get(i, "NUMBER %d" % i)
        parts.append("%s %s%s%s" % (kind, words, sep, para("Part %d text." % i) * filler))
    return "A Long Work\n\n" + "\n\n".join(parts) + "\n"


def test_number_reader_words_ordinals_digits_roman():
    pn = R._place_num
    assert [pn(x) for x in ("21", "twenty-one", "twenty one", "twenty-first", "twenty first", "21st", "ninety-nine", "ninety-ninth",
                            "thirtieth", "fortieth", "first", "second", "nineteenth", "twentieth", "XXI", "xiv", "three")] == \
        [21, 21, 21, 21, 21, 21, 99, 99, 30, 40, 1, 2, 19, 20, 21, 14, 3]
    assert pn("banana") is None


def test_parse_place_numbers_above_twenty_and_every_kind():
    pp = R.parse_place
    assert pp("read me the twenty-first chapter of Emma") == {"kind": "chapter", "n": 21}
    assert pp("read the twenty first chapter of Emma") == {"kind": "chapter", "n": 21}
    assert pp("read the 21st chapter of Emma") == {"kind": "chapter", "n": 21}
    assert pp("read chapter twenty-one of Emma") == {"kind": "chapter", "n": 21}
    assert pp("read chapter 21 of Emma") == {"kind": "chapter", "n": 21}
    assert pp("read the thirty-second chapter of Emma") == {"kind": "chapter", "n": 32}
    assert pp("read the ninety-ninth chapter of Emma") == {"kind": "chapter", "n": 99}
    assert pp("read the twenty-first book of Emma") == {"kind": "book", "n": 21}
    assert pp("read part twenty two of War and Peace") == {"kind": "part", "n": 22}
    assert pp("read act three of Hamlet") == {"kind": "act", "n": 3}
    assert pp("read the second scene of Hamlet") == {"kind": "scene", "n": 2}
    assert pp("read canto XXI of the Inferno") == {"kind": "canto", "n": 21}
    assert pp("read the first chapter of Emma") == {"kind": "chapter", "n": 1}      # still one


def test_place_found_in_the_whole_text_past_twenty_thousand():
    t = _long_work()
    assert len(t) > 60000
    for kind, n, head in (("book", 2, "BOOK TWO"), ("book", 21, "BOOK TWENTY-ONE")):
        at = R.find_place(t, {"kind": kind, "n": n})
        assert at is not None and t[at:].startswith(head)
    assert R.find_place(_long_work("ACT"), {"kind": "act", "n": 21}) is not None
    assert R.find_place(_long_work("PART"), {"kind": "part", "n": 22}) is not None
    assert R.find_place(_long_work("CANTO"), {"kind": "canto", "n": 2}) is not None
    assert R.find_place(_long_work("SCENE"), {"kind": "scene", "n": 2}) is not None


def test_a_book_heading_followed_by_a_chapter_heading_is_a_heading():
    t = ("War and Peace\n\nBOOK ONE\n\nCHAPTER I\n\n" + para("Opening of book one.") + "\n\n"
         "BOOK TWO\n\nCHAPTER I\n\n" + para("Opening of book two.") + "\n")
    at = R.find_place(t, {"kind": "book", "n": 2})
    assert at is not None and t[at:].startswith("BOOK TWO")


def test_resolve_finds_the_place_before_the_cut(monkeypatch):
    t = _long_work()
    monkeypatch.setattr(R, "named_for", lambda a, tt="", p=False: R.Named(title="A Long Work", chapter=None, book="", author=""))
    monkeypatch.setattr(R, "step_web", lambda n, dl, search=True: {"text": t, "ref": "https://example.org/w", "title": "A Long Work"})
    monkeypatch.setattr(R, "_library_on", lambda: False)
    got, rec = R.resolve("read me book twenty-one of A Long Work", private=False, cap_chars=20000)
    assert got["text"].startswith("BOOK TWENTY-ONE") and len(got["text"]) <= 20000 and "place_note" not in got
    got, rec = R.resolve("read me the twenty-first book of A Long Work", private=False, cap_chars=20000)
    assert got["text"].startswith("BOOK TWENTY-ONE")


def test_web_read_doc_finds_the_place_before_its_own_cut(monkeypatch):
    ot = R._ot()
    t = _long_work()
    monkeypatch.setattr(ot, "_fetch", lambda url: t)
    fail, d = ot.web_read_doc("https://example.org/w", title="A Long Work", place={"kind": "book", "n": 21})
    assert fail == "" and d["text"].startswith("BOOK TWENTY-ONE") and len(d["text"]) <= ot.SHOW_DOC_CHARS
    fail, d = ot.web_read_doc("https://example.org/w", title="A Long Work")           # no place: as before, the top
    assert d["text"].startswith("A Long Work")


def test_a_local_file_is_searched_whole_then_cut(monkeypatch, tmp_path):
    ot = R._ot()
    (tmp_path / "long-work.txt").write_text(_long_work())
    monkeypatch.setattr(ot, "DOCS", tmp_path)
    monkeypatch.setattr(R, "_lane_hits", lambda n, source, timeout: None)             # the lane is down: the folder road
    n = R.Named(title="Long Work", chapter=None, book="", author="")
    n["place"] = {"kind": "book", "n": 21}
    got = R.step_workspace(n, 1.0, 20000)
    assert got["text"].startswith("BOOK TWENTY-ONE") and len(got["text"]) <= 20000
