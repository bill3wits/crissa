"""Reader notes and the window by columns (b30, 12-17)."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import crissa_doc_follow as F  # noqa: E402
import crissa_window as W  # noqa: E402

DOC = "# The Road\n\nIt was a long road to the sea.\nThey stopped at every well.\n\n- the first well was dry\n"
PAGE = (ROOT / "display" / "crissa-letter.html").read_text("utf-8")
COND = (ROOT / "scripts" / "house-conductor.py").read_text("utf-8")


def env(tmp_path, **kw):
    return {"CRISSA_READER_NOTES_DIR": str(tmp_path), **kw}


def test_a_note_is_kept_per_document_and_shown_again(tmp_path):
    e = env(tmp_path)
    got = F.notes_apply(DOC, "Road", {"op": "add", "block": 1, "text": "why the sea?"}, e)
    assert got["ok"] and got["notes"][0]["quote"].startswith("It was a long road") and got["notes"][0]["id"] == "n1"
    assert F.notes_load(DOC, "Road", e)["notes"][0]["text"] == "why the sea?"
    assert F.notes_load(DOC + "x", "Road", e)["notes"] == []                  # another document: none
    nid = got["notes"][0]["id"]
    assert F.notes_apply(DOC, "Road", {"op": "edit", "id": nid, "text": "who walked?"}, e)["notes"][0]["text"] == "who walked?"
    assert F.notes_apply(DOC, "Road", {"op": "delete", "id": nid}, e)["notes"] == []
    assert not F.notes_apply(DOC, "Road", {"op": "add", "block": 1, "text": ""}, e)["ok"]
    assert not F.notes_apply("", "Road", {"op": "add", "block": 0, "text": "x"}, e)["ok"]


def test_the_review_line_never_comes_while_a_reading_is_on_the_air(tmp_path):
    e = env(tmp_path)
    F.notes_apply(DOC, "Road", {"op": "add", "block": 1, "text": "why the sea?"}, e)
    F.notes_apply(DOC, "Road", {"op": "add", "block": 3, "text": "dry how?"}, e)
    assert F.review_line(DOC, "Road", reading_now=True, env=e) == ""
    assert F.review_line(DOC, "Road", reading_now=True, force=False, env=e) == ""
    line = F.review_line(DOC, "Road", reading_now=False, env=e)
    assert "2 notes" in line and "paragraph 2" in line and "why the sea?" in line
    assert F.review_line(DOC, "Road", env=e) == ""                             # told once
    assert "2 notes" in F.review_line(DOC, "Road", force=True, env=e)         # his ask: again
    F.notes_apply(DOC, "Road", {"op": "add", "block": 0, "text": "title?"}, e)
    assert "3 notes" in F.review_line(DOC, "Road", env=e)                      # a new one is told


def test_kill_switch(tmp_path):
    e = env(tmp_path, CRISSA_READER_NOTES="0")
    assert not F.notes_on(e)
    F.notes_apply(DOC, "Road", {"op": "add", "block": 1, "text": "x"}, env(tmp_path))
    assert F.review_line(DOC, "Road", env=e) == ""


def test_window_by_columns_top_to_bottom():
    one, two = W.columns_rect(1, (3440, 1440)), W.columns_rect(2, (3440, 1440))
    assert one["w"] == W.letter_rect((3440, 1440))["w"] and two["w"] == W.reader_rect((3440, 1440))["w"]
    assert one["w"] < two["w"]
    for r in (one, two):
        assert r["y"] == 0 and r["h"] == 1440 and r["x"] + r["w"] <= 3440
    assert W.columns_rect(1, (3440, 1440), {"CRISSA_SHEET_EDGE_PX": "30"})["h"] == 1380
    assert not W.by_columns_on({"CRISSA_SHEET_BY_COLUMNS": "0"})
    assert W.sheet_resize(one, {"CRISSA_OWN_WINDOW": "0"})["ok"] is False


def test_page_and_conductor_wiring():
    assert "/v1/sheet/columns" in PAGE and "/v1/sheet/columns" in COND and "/v1/reader-notes" in COND
    assert 'addEventListener("contextmenu"' in PAGE and "Add note" in PAGE and "Read from here" in PAGE
    # saving a note posts to the notes route only: it never calls ask() (the read road) and never the bridge
    seg = PAGE[PAGE.index("function postNote"):PAGE.index("function loadNotes")]
    assert "/v1/reader-notes" in seg and "ask(" not in seg and "/v1/ask" not in seg
    assert COND.count("connect_origin_ok(self.headers)") > 10
    i = COND.index('head == "/v1/sheet/columns"')
    assert "connect_origin_ok" in COND[i:i + 300]
    i = COND.index('if head == "/v1/reader-notes":\n            if not connect_origin_ok')
    assert "notes_apply" in COND[i:i + 700]
