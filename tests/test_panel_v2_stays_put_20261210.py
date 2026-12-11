"""(b28 E4) The second-look Control Panel redraws every 5 s. A fold a person opened must stay open across a redraw; a poll whose
answer is the same as the last one draws nothing; the lamp legend key answers a tap. node runs the page's own functions
with a stand-in for the document (no browser, no drive: the panel drive stamp is stale and must be rerun before the cut)."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / "display" / "crissa-panel-v2.js").read_text(encoding="utf-8")
needs_node = pytest.mark.skipif(not shutil.which("node"), reason="node not installed")


def _slice() -> str:
    a = JS.index("var openFolds={};")
    b = JS.index("function sameAsLast(d)")
    b = JS.index("\n", b)
    return JS[a:b]


HARNESS = r"""
class El { constructor(t,c,tx){this.tag=t;this.className=c||"";this.children=[];this.attrs={};this.hidden=false;this.onclick=null;if(tx)this.children.push({text:tx});}
  setAttribute(k,v){this.attrs[k]=String(v);} appendChild(k){this.children.push(k);return k;} }
function el(t,c,tx){ return new El(t,c,tx); }
const document = { createTextNode:(s)=>({text:String(s)}) };
function icon(){ return new El("svg"); }
var tab = "core";
%(code)s
const out = {};
function build(){ const root = new El("div"); moreFold(root, [{u:1},{u:2}], tab, function(box,it){ box.appendChild(new El("row")); });
  return {root, head: root.children[0], body: root.children[1]}; }
let a = build(); out.closed_first = a.body.hidden;
a.head.onclick(); out.open_after_click = a.body.hidden;
let b = build(); out.open_after_redraw = b.body.hidden;      // the next poll draws a new tree
b.head.onclick(); let c = build(); out.closed_again = c.body.hidden;
tab = "krew"; out.other_tab_closed = build().body.hidden;
tab = "core";
out.none = (function(){ const r = new El("div"); moreFold(r, [], "core", function(){}); return r.children.length; })();
out.same1 = sameAsLast({a:1}); out.same2 = sameAsLast({a:1}); out.changed = sameAsLast({a:2});
tab = "krew"; out.tab_changed = sameAsLast({a:2}); out.same_after = sameAsLast({a:2});
console.log(JSON.stringify(out));
"""


@needs_node
def test_a_fold_stays_open_across_a_redraw_and_an_unchanged_poll_draws_nothing(tmp_path):
    f = tmp_path / "h.js"
    f.write_text(HARNESS % {"code": _slice()}, encoding="utf-8")
    r = subprocess.run(["node", str(f)], capture_output=True, text=True, timeout=20)
    assert r.returncode == 0, r.stderr
    o = json.loads(r.stdout)
    assert o["closed_first"] is True and o["open_after_click"] is False
    assert o["open_after_redraw"] is False, "the fold closed itself on the redraw"
    assert o["closed_again"] is True and o["other_tab_closed"] is True and o["none"] == 0
    assert (o["same1"], o["same2"], o["changed"]) == (False, True, False)
    assert (o["tab_changed"], o["same_after"]) == (False, True)


def test_the_load_loop_skips_a_repaint_when_nothing_changed():
    assert "layout(); if(!sameAsLast(d)) render(); homeBox();" in JS


def test_the_lamp_legend_key_has_a_handler_and_shows_its_words_under_the_bar():
    assert 'var lg=ibtn("info",LEGEND,function(){ legendOpen=!legendOpen; render(); });' in JS
    assert 'data-legend-note' in JS and "var LEGEND=" in JS
