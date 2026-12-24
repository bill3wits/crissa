"""b30 12-17 READ FROM HERE (EAR_BRIDGE_READ_FROM_HERE, default 1): the letter sheet's button sends 'Read from here: "<words>"
(the page on screen: <title>)'; the bridge reads the shown document from the line holding those words, with no brain ask.
Before: she read from the top."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "modules" / "ear"))
import crissa_doc_follow  # noqa: E402
from crissa_bridge import ear_bridge as eb  # noqa: E402
from crissa_bridge import read_from_here as R  # noqa: E402

DOC = ("The Lamp Keeper\n\nChapter 1\n\nThe hall was cold when the keeper came in, and the lamps along the wall were dark.\n\n"
       "Chapter 2\n\nBy morning the town had heard of it. “Who lit them?” asked the baker, and nobody knew.\n\n"
       "Chapter 3\n\nThe keeper said nothing at all, and went home to sleep through the day.\n")


def test_the_buttons_own_turn_is_read_back_into_words_and_found():
    ask = crissa_doc_follow.read_request(DOC, "The Lamp Keeper", 4, plain=True)
    assert ask.startswith('Read from here: "')
    w = R.words(ask)
    assert w and DOC[R.locate(DOC, w):].startswith("By morning the town had heard of it.")


def test_words_and_locate_are_free_of_case_spacing_and_punctuation():
    assert R.words('read from here: “Who lit them? asked”') == "Who lit them? asked"
    assert R.words("Read from the top please") == "" and R.words('Read: "x"') == ""
    at = R.locate(DOC, "who LIT   them asked the baker")
    assert DOC[at:].startswith("“Who lit them?” asked")          # mid-line: from the words themselves
    assert R.locate(DOC, "the keeper came") == DOC.index("the keeper came")    # mid-line: from the words
    assert R.locate(DOC, "the hall was cold when") == DOC.index("The hall was cold")      # a line's first words: its start
    assert R.locate(DOC, "not on this page") is None and R.locate("", "x") is None


def _turn(monkeypatch, screen, text):
    logs, said = [], []
    monkeypatch.setattr(eb, "_log", logs.append)
    monkeypatch.setattr(eb, "valve_known_note", lambda *a, **k: False)
    monkeypatch.setattr(eb.sheet_down, "opened_for_reading", lambda t: None)
    rm = {}
    out = eb._read_from_here_turn(text, rm, said.append, screen=lambda: screen)
    return out, rm, logs, said


def test_the_bridge_reads_the_shown_document_from_that_spot(monkeypatch):
    sc = {"up": True, "doc": DOC, "doc_title": "The Lamp Keeper"}
    out, rm, logs, said = _turn(monkeypatch, sc, 'Read from here: "Chapter 3 The keeper said nothing" (the page on screen: The Lamp Keeper)')
    assert out.startswith("Chapter 3\n\nThe keeper said nothing at all") and "hall was cold" not in out
    assert said == [out] and rm["read_from_shown"] and rm["read_from_here"] and rm["finish_reason"] == "stop"
    assert logs[-1]["event"] == "read_from_here" and logs[-1]["at"] == DOC.index("Chapter 3")


def test_no_page_or_words_not_found_is_todays_road(monkeypatch):
    out, rm, logs, said = _turn(monkeypatch, {"up": False}, 'Read from here: "The keeper said"')
    assert out is None and rm == {} and said == [] and logs[-1]["why"] == "no document on the Wall"
    out, rm, logs, _s = _turn(monkeypatch, {"up": True, "doc": DOC}, 'Read from here: "a dragon flew"')
    assert out is None and logs[-1]["why"] == "the words are not on the page"


def test_the_switch_and_the_hook():
    assert R.on({}) and not R.on({"EAR_BRIDGE_READ_FROM_HERE": "0"})
    src = (ROOT / "modules" / "ear" / "crissa_bridge" / "ear_bridge.py").read_text()
    assert "if read_from_here.on() and read_from_here.words(user_text):" in src
    assert "if _rs_out is None and reading_source.on() and _read_first:" in src     # the source road never runs after it


def test_a_clicked_spot_is_read_clean_too(monkeypatch):
    """(b30 12-17, the owed line) the reading from a clicked spot goes through reading_source.voice_text: no [n] markers."""
    monkeypatch.delenv("CRISSA_READING_CLEAN", raising=False)
    doc = DOC.replace("The keeper said nothing", "[33]\u00a0The keeper said nothing")
    sc = {"up": True, "doc": doc, "doc_title": "The Lamp Keeper"}
    out, rm, logs, _said = _turn(monkeypatch, sc, 'Read from here: "By morning the town had heard of it"')
    assert out.startswith("By morning the town had heard of it.") and "[33]" not in out and "The keeper said nothing" in out
    assert any(r.get("event") == "reading_clean" and r.get("from_here") for r in logs)
