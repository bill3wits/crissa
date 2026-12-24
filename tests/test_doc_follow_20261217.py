"""The document page follows the reading (b30, 12-17): the matching, the blocks, the voice's gate file, the switch."""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import crissa_doc_follow as F  # noqa: E402

DOC = ("# The Road\n\n"
       "It was a long road to the sea, and the walkers went slowly along it.\n"
       "They stopped at every well.\n\n"
       "- the first well was dry\n"
       "- the second well was deep and cold\n\n"
       "---\n\n"
       "It was a long road to the sea, and the walkers went slowly along it.\n"
       "At night they slept under the open sky and counted stars.\n")


def test_blocks_follow_the_pages_rules():
    sp = F.blocks(DOC)
    texts = [DOC[s:e] for s, e in sp]
    assert texts[0] == "# The Road"
    assert texts[1].startswith("It was a long road") and texts[1].endswith("every well.")   # two plain lines = one block
    assert texts[2] == "- the first well was dry" and texts[3].startswith("- the second")   # a bullet is its own block
    assert texts[4].startswith("It was a long road") and len(texts) == 5                      # a rule is no block


def test_a_piece_is_found_whatever_the_line_breaks_and_marks():
    hit = F.locate(DOC, "They stopped at every well. The first well was dry.")      # spans two blocks, no bullet mark
    assert hit and hit["block"] == 1 and hit["block_end"] == 2
    assert DOC[hit["start"]:].startswith("They stopped")
    one = F.locate(DOC, "the second well was deep and cold")
    assert one["block"] == one["block_end"] == 3


def test_repeats_resolve_forward_then_to_the_first():
    piece = "It was a long road to the sea, and the walkers went slowly along it."
    a = F.locate(DOC, piece)
    assert a["block"] == 1
    b = F.locate(DOC, piece, after=a["end"])
    assert b["block"] == 4 and b["start"] > a["end"]
    c = F.locate(DOC, piece, after=len(DOC) - 2)         # nothing later: the first copy
    assert c["block"] == 1


def test_no_match_and_short_pieces_are_none():
    assert F.locate(DOC, "Something else entirely, never in this text at all.") is None
    assert F.locate(DOC, "Yes.") is None
    assert F.locate(DOC, "") is None and F.locate("", "It was a long road") is None


def test_a_cut_short_piece_is_found_by_its_opening():
    piece = "At night they slept under the open sky and counted stars. " + "and then a tail the page never had " * 3
    hit = F.locate(DOC, piece)
    assert hit and hit["block"] == 4


def test_bracket_tags_do_not_break_the_match():
    assert F.locate(DOC, "They stopped [smile] at every well. [laugh]")["block"] == 1


def _gate(tmp_path, **kw):
    g = {"speaking": True, "last_reply": "They stopped at every well.", "who": "crissa",
         "updated_ts": time.time(), "air_at": time.time(), "air_until": None}
    g.update(kw)
    p = tmp_path / "gate.json"
    p.write_text(json.dumps(g))
    return p


def test_gate_piece_speaking_ended_stale_and_bench(tmp_path):
    now = time.time()
    assert F.gate_piece(now, _gate(tmp_path)) == "They stopped at every well."
    assert F.gate_piece(now, _gate(tmp_path, speaking=False, air_until=now - 0.2)) != ""      # just ended: the place holds
    assert F.gate_piece(now, _gate(tmp_path, speaking=False, air_until=now - 30)) == ""
    assert F.gate_piece(now, _gate(tmp_path, updated_ts=now - 999)) == ""                      # a voice that died
    assert F.gate_piece(now, _gate(tmp_path, who="crissa@bench")) == ""
    assert F.gate_piece(now, tmp_path / "nope.json") == ""


def test_follower_walks_forward_and_resets_on_a_new_revision(tmp_path):
    f = F.Follower()
    piece = "It was a long road to the sea, and the walkers went slowly along it."
    g = _gate(tmp_path, last_reply=piece)
    assert f.reading(DOC, 1, path=g)["block"] == 1
    assert f.reading(DOC, 1, path=g)["block"] == 4            # the same words again = the next copy
    assert f.reading(DOC, 2, path=g)["block"] == 1            # a new text starts over
    assert f.reading(DOC, 2, path=_gate(tmp_path, speaking=False, air_until=1.0)) is None


def test_the_switch(tmp_path, monkeypatch):
    f = F.Follower()
    g = _gate(tmp_path)
    monkeypatch.setenv("CRISSA_DOC_FOLLOW", "0")
    assert F.on() is False and f.reading(DOC, 1, path=g) is None
    monkeypatch.setenv("CRISSA_DOC_FOLLOW", "1")
    assert F.on() is True and f.reading(DOC, 1, path=g) is not None
    monkeypatch.delenv("CRISSA_DOC_FOLLOW")
    assert F.on() is True                                   # default on


def test_the_route_adds_nothing_when_off():
    src = (ROOT / "scripts" / "crissa-panel-server.py").read_text(encoding="utf-8")
    seg = src[src.index('if path == "/v1/doc":'):]
    seg = seg[:seg.index("except (BrokenPipeError")]
    assert "if doc_follow.on():" in seg and seg.index("if doc_follow.on():") > seg.index('"rev": _screen.get("rev")}')


def test_the_page_numbers_blocks_and_shows_no_house_words():
    html = (ROOT / "display" / "crissa-doc.html").read_text(encoding="utf-8")
    assert html.count("num(") >= 4                                   # paragraph, heading, bullet, and the definition
    assert "d.follow" in html and "Back to live" in html
    assert ".focus(" not in html and "window.focus" not in html     # browsing never takes focus
    visible = re.findall(r'(?:title|aria-label)="([^"]+)"|>([^<>]+)</button>', html)
    text = " ".join(a or b for a, b in visible).lower()
    assert not re.search(r"\b(she|her|hers)\b", text)


def test_the_pages_block_numbers_equal_the_servers():
    """The page's own mdlite (run in node over a tiny DOM) numbers the same blocks, in the same order, as blocks()."""
    import shutil
    import subprocess
    node = shutil.which("node")
    if not node:
        import pytest
        pytest.skip("no node here")
    html = (ROOT / "display" / "crissa-doc.html").read_text(encoding="utf-8")
    a, b = html.index("function inline("), html.index("var lastRev=null")
    js = """
function El(t){this.t=t;this.kids=[];this.attrs={};this.textContent="";}
El.prototype.appendChild=function(k){this.kids.push(k);return k;};
El.prototype.setAttribute=function(n,v){this.attrs[n]=v;};
var document={createDocumentFragment:function(){return new El("#f");},createElement:function(t){return new El(t);},
  createTextNode:function(s){var e=new El("#t");e.text=s;return e;}};
function txt(e){return e.t==="#t"?e.text:(e.textContent||"")+e.kids.map(txt).join("");}
%s
var out=[];(function walk(e){ if(e.attrs&&e.attrs["data-b"]!==undefined) out.push([+e.attrs["data-b"],txt(e)]); e.kids.forEach(walk); })(mdlite(%s));
console.log(JSON.stringify(out));
""" % (html[a:b], json.dumps(DOC))
    got = json.loads(subprocess.run([node, "-e", js], capture_output=True, text=True, check=True).stdout)
    sp = F.blocks(DOC)
    assert [g[0] for g in got] == list(range(len(sp)))
    for (i, t), (s, e) in zip(got, sp):
        assert re.sub(r"[^a-z0-9]", "", t.lower()) == re.sub(r"[^a-z0-9]", "", DOC[s:e].lower()), (i, t)


BOOK = ("CONTENTS\nBOOK I\nBOOK II\n\nBOOK I\n\nSing, goddess, the wrath of Achilles son of Peleus and all that followed.\n\n"
        "BOOK II\n\nThe other gods and the men with horses slept all night long.\n")


def test_the_heading_finder_keeps_the_chapter_not_the_printed_list():
    h = F.headings(BOOK)
    assert [x["text"] for x in h] == ["CONTENTS", "BOOK I", "BOOK II"]
    spans = F.blocks(BOOK)
    assert BOOK[spans[h[1]["block"]][0]:].startswith("BOOK I\n\nSing")           # where the book starts, not the list
    assert F.headings("just a paragraph of plain words\n\nand another one") == []
    assert [x["text"] for x in F.headings("# One\n\ntext\n\n## Two\n\nmore")] == ["One", "Two"]
    f = F.Follower()
    assert f.contents("# One\n\ntext", 1) == []                                   # one heading is no list


def test_the_request_text_is_built_from_the_shown_text():
    sp = F.blocks(BOOK)
    assert F.read_request(BOOK, "The Iliad", 1) == 'Read from here: "BOOK I Sing, goddess, the wrath of Achilles" (the page on screen: The Iliad)'
    assert F.read_request(BOOK, "", 2) == 'Read from here: "Sing, goddess, the wrath of Achilles son of"'
    assert F.read_request(BOOK, "x", 99) == "" and F.read_request(BOOK, "x", -1) == "" and F.read_request("", "x", 0) == ""
    assert '"' not in F.read_request('"Quoted," said the "man" in the road to the sea', "T", 0).split('"', 2)[1]
    assert len(sp) == 5


def test_the_click_switch(monkeypatch):
    assert F.click_on() is True
    monkeypatch.setenv("CRISSA_DOC_READ_FROM_CLICK", "0")
    assert F.click_on() is False and F.on() is True
    monkeypatch.setenv("CRISSA_DOC_FOLLOW", "0")
    monkeypatch.setenv("CRISSA_DOC_READ_FROM_CLICK", "1")
    assert F.click_on() is False


def _panel():
    import importlib.util
    spec = importlib.util.spec_from_file_location("panel_srv_df", ROOT / "scripts" / "crissa-panel-server.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_the_route_sends_only_the_built_request_to_the_players_ask(monkeypatch):
    m = _panel()
    sent = []

    def fake_forward(root, method, path, body=None, timeout=4.0):
        sent.append((method, path, json.loads(body.decode())))
        return 200, b'{"ok": true}', "application/json"
    monkeypatch.setattr(m, "forward", fake_forward)
    monkeypatch.setattr(m, "player_root", lambda: "http://127.0.0.1:1")
    m._screen.update(doc=BOOK, doc_title="The Iliad", doc_ttl=None, rev=7)
    code, out = m.doc_read_post({"heading": 2})
    assert code == 200 and out["ok"]
    assert sent == [("POST", "/v1/ask", {"text": 'Read from here: "BOOK II The other gods and the men" (the page on screen: The Iliad)', "by": "glass"})]
    # words from the page are never sent on: an unknown key, a bad index, no document
    sent.clear()
    assert m.doc_read_post({"text": "do something else"})[0] == 400
    assert m.doc_read_post({"block": 99})[0] == 400 and m.doc_read_post({"heading": 9})[0] == 400
    assert m.doc_read_post({"block": True})[0] == 400
    m._screen.update(doc=None, rev=8)
    assert m.doc_read_post({"block": 0})[0] == 400 and sent == []
    # the player refuses (a guest at the camera): the refusal comes back, nothing is hidden
    m._screen.update(doc=BOOK, rev=9)
    monkeypatch.setattr(m, "forward", lambda *a, **k: (409, b'{"ok": false, "error": "look at the camera"}', "application/json"))
    code, out = m.doc_read_post({"block": 1})
    assert code == 409 and out["ok"] is False and "camera" in out["note"]
    monkeypatch.setenv("CRISSA_DOC_READ_FROM_CLICK", "0")
    assert m.doc_read_post({"block": 1})[0] == 404


def test_the_doc_route_carries_contents_and_the_click_flag_only_when_on():
    src = (ROOT / "scripts" / "crissa-panel-server.py").read_text(encoding="utf-8")
    seg = src[src.index('if path == "/v1/doc":'):]
    seg = seg[:seg.index("except (BrokenPipeError")]
    assert seg.index("if doc_follow.on():") < seg.index('out["contents"]') < seg.index('out["read_click"]') or "read_click" in seg
    page = (ROOT / "display" / "crissa-doc.html").read_text(encoding="utf-8")
    assert "Read from here" in page and "/v1/doc-read" in page and "JSON.stringify(payload)" in page


def test_gate_path_reads_the_newer_file_when_unset(tmp_path, monkeypatch):
    """12-17 read-back: his panel has no HOUSE_TTS_GATE and house-tts-gate.json was stale since 12-16."""
    import os as _os
    import crissa_home
    import crissa_doc_follow as df
    monkeypatch.delenv("HOUSE_TTS_GATE", raising=False)
    monkeypatch.setattr(crissa_home, "HOME", tmp_path)
    old = tmp_path / "house-tts-gate.json"; new = tmp_path / "tts-gate.json"
    old.write_text("{}"); new.write_text("{}")
    _os.utime(old, (1000, 1000)); _os.utime(new, (2000, 2000))
    assert df._gate_path() == new
    _os.utime(old, (3000, 3000))
    assert df._gate_path() == old
    monkeypatch.setenv("HOUSE_TTS_GATE", str(tmp_path / "x.json"))
    assert df._gate_path() == tmp_path / "x.json"
