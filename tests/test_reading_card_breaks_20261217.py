"""A card put up for reading keeps the page's line breaks (his 12-17 09:03: web_read show=true with a `find` put Anna Karenina
up as ONE line, so the sheet had one block and no page to turn), and a text with no blank lines is cut at sentence ends."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "modules" / "ear"))

import crissa_doc_follow as F  # noqa: E402
from crissa_bridge import own_tools  # noqa: E402

BOOK = ("*** START OF THE PROJECT GUTENBERG EBOOK ANNA KARENINA ***\n\nCONTENTS\n\nChapter 1\nChapter 2\n\n"
        "Chapter 1\r\n\r\nHappy families are all alike; every unhappy family is unhappy in its\r\nown way.\r\n\r\n"
        "Everything was in confusion in the Oblonskys' house.\r\n\r\nChapter 2\r\n\r\nStepan Arkadyevitch woke early.\r\n")


def test_a_find_keeps_the_page_line_breaks_for_the_sheet(monkeypatch):
    monkeypatch.setattr(own_tools, "_fetch", lambda url: BOOK)
    fail, doc = own_tools.web_read_doc("https://www.gutenberg.org/cache/epub/1399/pg1399.txt",
                                       find="Happy families are all alike", title="Anna")
    assert fail == "" and doc["text"].startswith("Happy families are all alike;")
    assert "\n\n" in doc["text"] and len(doc["text"].splitlines()) >= 5          # not one line
    assert len(F.blocks(doc["text"], plain=True)) >= 3


def test_from_find_finds_the_same_place_with_or_without_breaks():
    flat = own_tools._from_find(BOOK, "Everything was in confusion")
    kept = own_tools._from_find(BOOK, "Everything was in confusion", keep_breaks=True)
    assert " ".join(kept.split()) == flat and "\n" in kept and "\n" not in flat
    assert own_tools._from_find(BOOK, "not in the page at all", keep_breaks=True) is None


def test_a_flat_text_is_cut_at_sentence_ends():
    t = " ".join("Sentence number %d goes on for a while with many words in it." % i for i in range(300))
    sp = F.blocks(t, plain=True)
    assert 20 <= len(sp) <= 40
    for a, b in sp:
        assert 300 <= b - a <= F.LONG_BLOCK or (a, b) == sp[-1]
        assert t[a:b] == t[a:b].strip()
    assert all(t[a:b].rstrip().endswith(".") for a, b in sp)            # every cut at a sentence end
    assert sp[0][0] == 0 and sp[-1][1] == len(t.rstrip())


def test_a_flat_text_without_stops_is_still_cut_and_short_blocks_are_not():
    assert [b - a for a, b in F.blocks("x " * 1500, plain=True)][0] <= F.LONG_BLOCK
    assert len(F.blocks("A short paragraph here.\n\nAnother one follows it.", plain=True)) == 2


def test_the_reading_in_a_flat_text_lands_in_a_small_block_with_its_span():
    t = " ".join("Sentence number %d goes on for a while with many words in it." % i for i in range(300))
    piece = " ".join("Sentence number %d goes on for a while with many words in it." % i for i in range(120, 124))
    hit = F.locate(t, piece, plain=True)
    sp = F.blocks(t, plain=True)
    assert hit["block"] == hit["block_end"] or hit["block_end"] == hit["block"] + 1
    a, b = sp[hit["block"]]
    assert hit["start"] >= a and (hit["end"] - hit["start"]) <= 400


def test_the_screen_carries_the_span_in_the_pages_offsets():
    src = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
    a, b = src.index("_LETTER_FOLLOW = "), src.index("def doc_read_ask")
    ns = {"crissa_doc_follow": F}
    exec(compile(src[a:b], "x", "exec"), ns)  # noqa: S102
    doc = "\U0001F600 " + "Sentence number %d goes on for a while with many words in it. " * 1 % 1
    t = "\U0001F600 first line here for the test.\n\nThe second block carries the words being read now."
    import json, time, tempfile, os
    g = Path(tempfile.mkdtemp()) / "g.json"
    g.write_text(json.dumps({"speaking": True, "who": "crissa", "updated_ts": time.time(), "air_until": None,
                             "last_reply": "The second block carries the words being read now."}))
    os.environ["HOUSE_TTS_GATE"] = str(g)
    try:
        out = ns["screen_follow"]({"up": True, "doc": t, "at": 1})
    finally:
        os.environ.pop("HOUSE_TTS_GATE")
    r = out["reading"]
    assert r["start16"] == r["start"] + 1 and r["end16"] == r["end"] + 1
