"""12-06, his live test: 'Genesis again for me, chapter 1' read PARADISE LOST (relief-valve-known.json: title 'Genesis again for me, chapter 1',
source gutenberg.org/ebooks/26). Two faults, one test each (failing before the fix):
 (1) the TITLE kept the filler of the ask ('again for me') when it sat before the chapter number, so Genesis was not a scripture key and went to a
     Gutenberg search for the whole phrase;
 (2) that search's first hit was accepted because 'genesis' and 'again' both occurred in the first 3000 characters of the landing page, though its own
     title is another work: a page that does not name the work is refused and the next step is tried.
The web is a stub; no network, model or sound."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(os.environ.get("HOUSE_TEST_BRIDGE_ROOT") or Path(__file__).resolve().parents[1])
for p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from crissa_bridge import own_tools  # noqa: E402

rs = pytest.importorskip("crissa_bridge.reading_source")

PARADISE = ("Paradise Lost by John Milton | Project Gutenberg\n\nDownload; Genesis of the poem, edited by Dr. Joseph Raben. "
            "Read it again online. Book I. Of Man's first disobedience, and the fruit of that forbidden tree ...")


@pytest.mark.parametrize("ask,title,chapter,book", [
    ("read Genesis again for me, chapter 1", "Genesis", 1, "genesis"),
    ("Genesis again for me, chapter 1", "Genesis", 1, "genesis"),        # the brain's own title argument, as named_for() gets it
    ("read Genesis chapter 1 again for me", "Genesis", 1, "genesis"),
    ("read Walden again for me", "Walden", None, ""),
    ("read Psalm 23, please", "Psalms", 23, "psalms"),
    ("read Moby Dick out loud again", "Moby Dick", None, ""),
])
def test_filler_words_are_not_part_of_the_title(ask, title, chapter, book):
    n = rs.named_text(ask) if ask.startswith("read ") else rs.named_for("", ask)
    assert (n["title"], n["chapter"], n["book"]) == (title, chapter, book)


def test_a_genesis_ask_with_filler_goes_to_the_bible_api(monkeypatch):
    web = []
    monkeypatch.setattr(own_tools, "web_read_doc", lambda url, find="", title="": (web.append(url), ("", {"title": "Genesis 1", "text": "Genesis 1\n\n1 In the beginning"}))[1])
    monkeypatch.setattr(own_tools, "_fetch", lambda url: (web.append(url), "NOT DONE: 404")[1])
    monkeypatch.setattr(own_tools, "search_url", lambda env=None: "")
    monkeypatch.setattr(own_tools, "DOCS", Path("/nonexistent-reading-source-docs"))
    monkeypatch.setattr(own_tools, "_lane_get", lambda path, timeout=0, opener=None: None)
    doc, rec = rs.resolve("read " + "Genesis again for me, chapter 1", private=True)
    assert doc and doc["ref"] == "https://bible-api.com/genesis%201"
    assert not [u for u in web if "gutenberg" in u]


def test_a_page_that_does_not_name_the_work_is_refused_and_the_next_step_is_tried(monkeypatch):
    web = []

    def web_doc(url, find="", title=""):
        web.append(url)
        if "gutenberg.org/ebooks/26" in url:
            return "", {"title": "Paradise Lost by John Milton", "text": PARADISE.replace("Genesis", "Zorbax").replace("again", "Zorbax")}
        return "NOT DONE: the page answered 404", None
    monkeypatch.setattr(own_tools, "web_read_doc", web_doc)
    monkeypatch.setattr(own_tools, "_fetch", lambda url: (web.append(url), '<a href="/ebooks/26">Paradise Lost</a>')[1] if "ebooks/search" in url else (web.append(url), "NOT DONE: 404")[1])
    monkeypatch.setattr(own_tools, "search_url", lambda env=None: "")
    monkeypatch.setattr(own_tools, "DOCS", Path("/nonexistent-reading-source-docs"))
    monkeypatch.setattr(own_tools, "_lane_get", lambda path, timeout=0, opener=None: None)
    doc, rec = rs.resolve("read Zorbax", private=True)
    assert doc is None, "the Paradise Lost page was accepted for 'Zorbax'"
    assert any("gutenberg.org/ebooks/26" in u for u in web)            # it WAS tried and refused
    assert any("wikisource" in u for u in web)                         # then the next step ran


def test_a_page_whose_own_title_names_the_work_is_still_read(monkeypatch):
    monkeypatch.setattr(own_tools, "web_read_doc", lambda url, find="", title="": ("", {"title": "Walden, and On The Duty Of Civil Disobedience by Henry David Thoreau", "text": "WALDEN\n\nWhen I wrote the following pages"}) if "ebooks/205" in url else ("NOT DONE: 404", None))
    monkeypatch.setattr(own_tools, "_fetch", lambda url: '<a href="/ebooks/205">Walden</a>' if "ebooks/search" in url else "NOT DONE: 404")
    monkeypatch.setattr(own_tools, "search_url", lambda env=None: "")
    monkeypatch.setattr(own_tools, "DOCS", Path("/nonexistent-reading-source-docs"))
    monkeypatch.setattr(own_tools, "_lane_get", lambda path, timeout=0, opener=None: None)
    doc, rec = rs.resolve("read Walden to me", private=True)
    assert doc and "ebooks/205" in doc["ref"]
