"""Cut 10 (2026-11-11) reading path: no guessed Gutenberg numbers, find matches whole numbers, the opening skips the licence and contents."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "modules" / "ear"))
from crissa_bridge import own_tools as o  # noqa: E402

BOOK = ("*** START OF THE PROJECT GUTENBERG EBOOK X ***\nTHE BOOK\nCONTENTS\nCHAPTER 1. One.\nCHAPTER 10. Ten.\nCHAPTER 11. Eleven.\n"
        + "x " * 300 + "\nCHAPTER 1. One.\nCall me Ishmael.\nCHAPTER 10. Ten.\nlater\n")


def test_gb_open_skips_header_and_contents():
    assert o._gb_open(BOOK).startswith("CHAPTER 1. One. Call me Ishmael.")


def test_find_chapter_1_is_not_chapter_10(monkeypatch):
    monkeypatch.setattr(o, "_fetch", lambda u: BOOK)
    assert "Call me Ishmael" in o.web_read("https://example.org/x.txt", "CHAPTER 1")[:80]


def test_guessed_gutenberg_number_is_refused(monkeypatch):
    o._GB_SEEN.clear()
    assert o._fetch("https://www.gutenberg.org/ebooks/135").startswith("NOT DONE: do not guess")
    o._GB_SEEN.add("2701")
    assert "was not in the search results" in o._fetch("https://www.gutenberg.org/ebooks/135")
    o._GB_SEEN.clear()
