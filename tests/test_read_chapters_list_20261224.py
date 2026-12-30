"""b31 12-24 A LIST OR RANGE OF CHAPTERS (CRISSA_READ_CHAPTER_SPAN, default 1): 'Read me Genesis chapters one, two and three' was
titled 'Genesis chapters 1, 2, and' (chapter 3), nothing was found and the reply was the empty-reply line. Fixture text only; no network."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modules" / "ear"))
from crissa_bridge import reading_source as R  # noqa: E402


def test_the_exact_sentence():
    n = R.named_text("Read me Genesis chapters one, two and three")
    assert n["book"] == "genesis" and n["title"] == "Genesis"
    assert n["chapters"] == [1, 2, 3] and n["chapter"] == 1


def test_list_and_range_forms():
    f = lambda s: R.named_text(s)["chapters"]  # noqa: E731
    assert f("Read me Genesis chapters 1 to 3") == [1, 2, 3]
    assert f("read Genesis chapters one through three") == [1, 2, 3]
    assert f("read Genesis chapter 2 and 3") == [2, 3]
    assert f("read Genesis chapters 1-3 please") == [1, 2, 3]
    assert f("read Genesis chapters 1, 2, and 3 out loud") == [1, 2, 3]
    assert f("read Genesis chapters one and three") == [1, 3]
    assert f("read Genesis chapters twenty one to twenty three") == [21, 22, 23]
    assert f("read Emma chapters I, II and III") == [1, 2, 3]


def test_single_chapter_is_unchanged():
    n = R.named_text("read Genesis chapter two")
    assert n["chapter"] == 2 and not n.get("chapters")
    n = R.named_text("read Genesis 1")
    assert n["chapter"] == 1 and not n.get("chapters")


def test_switch_off_is_the_old_reading(monkeypatch):
    monkeypatch.setenv("CRISSA_READ_CHAPTER_SPAN", "0")
    n = R.named_text("Read me Genesis chapters one, two and three")
    assert not n.get("chapters") and n["book"] == ""


def test_display_title():
    n = R.named_text("Read me Genesis chapters one, two and three")
    assert R.display_title(n) == "Genesis 1-3"
    n = R.named_text("read Genesis chapters one and three")
    assert R.display_title(n) == "Genesis 1, 3"
    n = R.named_text("read Emma chapters 2 to 4")
    assert R.display_title(n) == "Emma, chapters 2-4"


def test_bare_span_follows_the_last_reading():
    R.note_last(R.named_text("read Emma"), False)
    n = R.named_for("read chapters 2 and 3", "", False)
    assert n["title"] == "Emma" and n["chapters"] == [2, 3]


def test_scripture_reads_each_chapter_in_order(monkeypatch):
    seen = []

    def fake(url, title, **kw):
        seen.append(url)
        ch = url.rsplit("%20", 1)[-1]
        return {"step": "web", "title": title, "text": "text of chapter " + ch, "ref": url, "where": "x"}
    monkeypatch.setattr(R, "_web_doc", fake)
    n = R.named_text("Read me Genesis chapters one, two and three")
    d = R.step_web(n, __import__("time").time() + 30, search=False)
    assert [u.rsplit("%20", 1)[-1] for u in seen] == ["1", "2", "3"]
    t = d["text"]
    assert t.index("chapter 1") < t.index("chapter 2") < t.index("chapter 3")
    assert not d.get("place_note")


def test_scripture_partial_says_the_rest_follows(monkeypatch):
    def fake(url, title, **kw):
        if url.endswith("%203"):
            return None
        return {"step": "web", "title": title, "text": "words " + url[-1], "ref": url, "where": "x"}
    monkeypatch.setattr(R, "_web_doc", fake)
    n = R.named_text("Read me Genesis chapters one, two and three")
    d = R.step_web(n, __import__("time").time() + 30, search=False)
    assert d is not None and "words 1" in d["text"] and "words 2" in d["text"]
    assert "chapter 3" in d["place_note"] and "go on" in d["place_note"]


BOOK = "\n".join(["A QUIET ROAD", ""] + sum([["Chapter %s." % r, "", ("Quiet BODY%d words walk on. " % i) * 20, ""]
                                              for i, r in enumerate(["I", "II", "III", "IV"], 1)], []))


def test_slice_chapters_of_a_text():
    out = R.slice_chapters(BOOK, [2, 3])
    assert "BODY2" in out and "BODY3" in out
    assert "BODY1" not in out and "BODY4" not in out
    assert out.index("BODY2") < out.index("BODY3")
    out = R.slice_chapters(BOOK, [1, 3])
    assert "BODY2" not in out and "BODY3" in out
