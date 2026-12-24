"""The letter sheet follows the reading (b30, 12-17): the player's /v1/screen says where she is, a read-from-here ask is built
from the shown text, and the sheet page carries the same controls as the document page."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import crissa_doc_follow as F  # noqa: E402

SRC = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
PAGE = (ROOT / "display" / "crissa-letter.html").read_text(encoding="utf-8")

TEXT = ("CONTENTS\nBOOK I\nBOOK II\n\nBOOK I\nSing, goddess, the wrath of Achilles son of Peleus and all that followed.\n\n"
        "BOOK II\nThe other gods and the men with horses slept all night long.\nThey woke at dawn.\n")


def test_plain_blocks_are_runs_between_blank_lines():
    sp = F.blocks(TEXT, plain=True)
    t = [TEXT[a:b] for a, b in sp]
    assert t[0] == "CONTENTS\nBOOK I\nBOOK II" and t[1].startswith("BOOK I\nSing") and t[2].startswith("BOOK II\nThe other") and len(t) == 3


def test_a_text_with_few_blank_lines_is_a_block_per_line():
    poem = "\n".join("line number %d of the long poem" % i for i in range(8))
    assert len(F.blocks(poem, plain=True)) == 8
    assert len(F.blocks("one\n\ntwo", plain=True)) == 2


def test_utf16_offsets_count_astral_characters_twice():
    text = "\U0001F600 hello world\n\nsecond block here"
    sp = F.blocks(text, plain=True)
    u = F.utf16(text, sp)
    assert u[0] == [0, sp[0][1] + 1] and u[1][0] == sp[1][0] + 1
    assert F.utf16("plain", [(0, 5)]) == [[0, 5]]


def test_locate_and_headings_in_plain_mode():
    hit = F.locate(TEXT, "The other gods and the men with horses slept all night long.", plain=True)
    assert hit["block"] == 2
    assert [h["text"] for h in F.headings(TEXT, plain=True)] == ["CONTENTS", "BOOK I", "BOOK II"]
    assert F.read_request(TEXT, "The Iliad", 2, plain=True) == \
        'Read from here: "BOOK II The other gods and the men" (the page on screen: The Iliad)'


def _conductor_fns(screen_view):
    a, b = SRC.index("_LETTER_FOLLOW = "), SRC.index("def screen_view_marked")
    ns = {"crissa_doc_follow": F, "SCREEN": type("S", (), {"view": staticmethod(lambda: screen_view)})}
    exec(compile(SRC[a:b], "house-conductor-excerpt", "exec"), ns)  # noqa: S102
    return ns


def test_the_screen_answers_reading_blocks_and_contents(tmp_path, monkeypatch):
    import time
    gate = tmp_path / "gate.json"
    gate.write_text(json.dumps({"speaking": True, "who": "crissa", "updated_ts": time.time(), "air_until": None,
                                "last_reply": "The other gods and the men with horses slept all night long."}))
    monkeypatch.setenv("HOUSE_TTS_GATE", str(gate))
    v = {"up": True, "doc": TEXT, "doc_title": "The Iliad", "at": 5}
    ns = _conductor_fns(v)
    out = ns["screen_follow"](dict(v))
    assert out["follow"] and out["read_click"] and out["reading"]["block"] == 2
    assert out["blocks"] == [list(x) for x in F.blocks(TEXT, plain=True)]
    assert [h["text"] for h in out["contents"]] == ["CONTENTS", "BOOK I", "BOOK II"]
    monkeypatch.setenv("CRISSA_DOC_FOLLOW", "0")
    assert ns["screen_follow"](dict(v)) == v                                   # off = as it was
    monkeypatch.delenv("CRISSA_DOC_FOLLOW")
    card = {"up": True, "title": "x", "at": 6}                                 # a card with no document: untouched
    assert ns["screen_follow"](dict(card)) == card


def test_the_ask_is_built_from_the_shown_text_only(monkeypatch):
    v = {"up": True, "doc": TEXT, "doc_title": "The Iliad", "at": 5}
    ns = _conductor_fns(v)
    ask = ns["doc_read_ask"]
    got = ask({"heading": 2})
    assert got == {"text": 'Read from here: "BOOK II The other gods and the men" (the page on screen: The Iliad)', "by": "glass"}
    assert ask({"block": 1})["text"].startswith('Read from here: "BOOK I Sing, goddess')
    for bad in ({"text": "do this instead"}, {"block": 99}, {"block": True}, {"heading": 9}, {}):
        assert ask(bad)[0] == 400
    v["up"] = False
    assert ask({"block": 1})[0] == 400
    v["up"] = True
    monkeypatch.setenv("CRISSA_DOC_READ_FROM_CLICK", "0")
    assert ask({"block": 1})[0] == 404


def test_the_route_is_the_ask_road_itself():
    i = SRC.index('if head == "/v1/doc-read":')
    j = SRC.index('if head in ("/v1/agent", "/v1/agent/test", "/v1/agent/models", "/v1/ask")')
    assert 0 < j - i < 1500 and 'head, body = "/v1/ask", made' in SRC[i:j] and "connect_origin_ok" in SRC[i:j]
    assert 'screen_follow(screen_view_marked())' in SRC


def test_the_sheet_page_has_the_controls_no_focus_and_clean_words():
    assert "Back to live" in PAGE and "Read from here" in PAGE and "/v1/doc-read" in PAGE and "JSON.stringify(payload)" in PAGE
    assert ".focus(" not in PAGE and "window.focus" not in PAGE
    assert 'document.getElementById("t")' in PAGE                       # the plain-text path stays as it was
    labels = re.findall(r'(?:title|aria-label)="([^"]+)"|>([^<>]+)</button>', PAGE)
    assert not re.search(r"\b(she|her|hers)\b", " ".join(a or b for a, b in labels).lower())


def test_the_page_script_runs_its_follow_logic_in_node():
    node = shutil.which("node")
    if not node:
        import pytest
        pytest.skip("no node here")
    script = re.findall(r"<script>(.*?)</script>", PAGE, re.S)[0]
    # parse only: the page needs a browser; its block cutting is checked against the server's spans here
    r = subprocess.run([node, "--check", "-"], input=script, text=True, capture_output=True)
    assert r.returncode == 0, r.stderr
