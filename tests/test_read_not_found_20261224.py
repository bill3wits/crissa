"""b31 12-24 A READING THAT IS NOT FOUND SAYS SO (CRISSA_READ_NOT_FOUND_PLAIN, default 1). The record: a reading ask whose text was not
found asked the brain with no tools, the reply emptied, and Crissa said 'I heard you, but I have nothing useful to say.' Now the miss
line says what was looked for and where (and the book's chapter count when it is known), and offers the next step. Stubs only; no network."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(os.environ.get("HOUSE_TEST_BRIDGE_ROOT") or Path(__file__).resolve().parents[1])
for p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from crissa_bridge import ear_bridge as eb  # noqa: E402
from crissa_bridge import own_tools  # noqa: E402

rs = pytest.importorskip("crissa_bridge.reading_source")
EMPTY = "I heard you, but I have nothing useful to say."
TOOLS = [{"type": "function", "function": {"name": n, "description": "Does %s." % n}} for n in ("display", "web_read")]
RECITAL = ("In the beginning, God created the heavens and the earth. The earth was formless and empty. ") * 8


@pytest.fixture
def rig(monkeypatch):
    st = {"logs": [], "asks": [], "reply": ""}

    def brain(url, payload, **kw):
        st["asks"].append(payload)
        out = st["reply"](payload) if callable(st["reply"]) else st["reply"]
        if kw.get("on_delta") and out:
            kw["on_delta"](out)
        return out
    monkeypatch.setattr(eb, "_stream_chat_text_raw", brain)
    monkeypatch.setattr(eb, "_log", st["logs"].append)
    monkeypatch.setattr(eb.display_call, "tools", lambda url: TOOLS)
    monkeypatch.setattr(eb, "_gateway", lambda p: {"profile": "crissa", "url": "http://127.0.0.1:9/v1", "key": "",
                                                   "model": "m", "voice": "crissa", "session_header": ""})
    monkeypatch.setattr(own_tools, "web_read_doc", lambda url, find="", title="": ("NOT DONE: the page answered 404", None))
    monkeypatch.setattr(own_tools, "_fetch", lambda url: "NOT DONE: the page answered 404")
    monkeypatch.setattr(own_tools, "search_url", lambda env=None: "")
    monkeypatch.setattr(own_tools, "_lane_get", lambda path, timeout=0, opener=None: {"ok": True, "hits": []})
    monkeypatch.setattr(own_tools, "DOCS", Path("/nonexistent-reading-source-docs"))
    monkeypatch.setenv("EAR_BRIDGE_READ_SOURCE", "1")
    monkeypatch.delenv("EAR_BRIDGE_READ_SOURCE_NO_GRANT", raising=False)
    monkeypatch.delenv("CRISSA_READ_NOT_FOUND_PLAIN", raising=False)
    rs.recital_clear()
    return st


def _turn(ask: str):
    rm: dict = {}
    out = eb.crissa_reply(ask, person_id="u", presence={"headcount": 1, "people": []}, level="bau",
                        user_voice=True, reply_meta=rm, on_more=lambda b, s: None,
                        system_note=eb.READ_ASK_NOTE + eb.READ_SCRIPTURE_NOTE)
    return out, rm


def test_chapter_past_the_end_says_the_book_length(rig):
    out, _ = _turn("Read me Genesis chapter 51")
    assert out != EMPTY and out.strip()
    assert "Genesis chapter 51" in out and "50 chapters" in out and "1 to 50" in out
    assert any(e.get("event") == "read_not_found" for e in rig["logs"])


def test_unknown_title_names_what_it_understood_and_where_it_looked(rig):
    out, _ = _turn("Read me The Tale of Zorbo Flarn")
    assert out != EMPTY and "Zorbo Flarn" in out
    assert "files" in out and "web" in out and "title" in out.lower()      # the next step: say the title again


def test_a_short_brain_line_still_gets_the_places(rig):
    rig["reply"] = "I could not find it."
    out, _ = _turn("Read me The Tale of Zorbo Flarn")
    assert "Zorbo Flarn" in out and "web" in out


def test_a_recital_that_opens_from_memory_is_still_read(rig):
    rig["reply"] = "From memory, here it is. " + RECITAL
    out, _ = _turn("Read me The Tale of Zorbo Flarn")
    assert out.startswith("From memory")


def test_switch_off_is_the_old_empty_line(rig, monkeypatch):
    monkeypatch.setenv("CRISSA_READ_NOT_FOUND_PLAIN", "0")
    out, _ = _turn("Read me The Tale of Zorbo Flarn")
    assert out == EMPTY


def test_guest_miss_line_names_the_web_only():
    line = rs.not_found_line("Genesis chapter 51", rs.named_text("Read me Genesis chapter 51"), {"tried": [{"step": "web", "why": "miss"}]})
    assert "50 chapters" in line and "files" not in line


def test_chapter_counts_are_the_whole_bible():
    assert len(rs.BIBLE_CHAPTERS) == len(rs.BIBLE_BOOKS) == 66 and sum(rs.BIBLE_CHAPTERS.values()) == 1189
    assert rs.BIBLE_CHAPTERS["genesis"] == 50 and rs.BIBLE_CHAPTERS["psalms"] == 150 and rs.BIBLE_CHAPTERS["jude"] == 1


def test_an_empty_reply_logs_its_cause(rig):
    rig["reply"] = "<think>hmm</think>"
    out, _ = eb.crissa_reply("how is the weather in the garden", person_id="u", presence={"headcount": 1, "people": []},
                           level="bau", user_voice=True, reply_meta={}, on_more=lambda b, s: None), None
    from crissa_bridge import empty_reply          # b31 12-24: no words twice ends in the plain line; the row keeps its cause
    assert out == empty_reply.NO_ANSWER_LINE
    rows = [e for e in rig["logs"] if e.get("event") == "empty_reply"]
    assert rows and rows[-1]["cause"] == "thinking_only"


def test_web_closed_is_said_and_no_search_is_claimed():
    """(foreman 12-24) Office mode with a document open: the web step is refused, so the line must not say the web was searched."""
    n = rs.named_text("Read me The Tale of Zorbo Flarn")
    rec = {"tried": [{"step": "workspace", "why": "miss"}, {"step": "web", "why": "miss"}], "web_closed": True}
    line = rs.not_found_line("The Tale of Zorbo Flarn", n, rec)
    assert "your files" in line and "did not look on the web" in line and "Office mode" in line
    assert "libraries on the web" not in line and "(" not in line


def test_a_place_not_tried_is_not_named():
    line = rs.not_found_line("The Tale of Zorbo Flarn", rs.named_text("Read me The Tale of Zorbo Flarn"), {"tried": [{"step": "workspace", "why": "miss"}]})
    assert "your files" in line and "web" not in line.split("I looked in")[1].split(".")[0]
