"""Build 28: two faults a person could hit on the panel's second look, found by the panel drive's --v2 and --two modes.
1. The Krew tab's one-time note was a full-screen curtain (position fixed, inset 0): until its OK was pressed no tab could be clicked.
   It is a note in front of the page now: the curtain lets presses through, a press anywhere else or Esc closes it.
2. Nothing open = the bridge's Diagram is shown by the page itself. A row press then kept that Diagram view (the tab-stay rule is for a view
   the person chose), so the row's log never opened. A view the person chose still stays; the page's own home view does not."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / "display" / "crissa-panel-v2.js").read_text(encoding="utf-8")
needs_node = pytest.mark.skipif(not shutil.which("node"), reason="node not installed")


def _line(start: str) -> str:
    return next(l for l in JS.splitlines() if l.startswith(start))


def test_the_note_is_not_a_curtain():
    body = JS.split("function krewPopup", 1)[1].split("\nfunction ", 1)[0]
    assert "data-brain-popup" in body
    assert "inset:0" not in body and "rgba(0,0,0,.45)" not in body, "a full-screen dim again"
    assert "pointer-events:none" in body, "the layer lets presses through"
    assert '"pointerdown"' in body and "Escape" in body, "a press elsewhere or Esc closes it"
    assert "stopPropagation" not in body and "preventDefault" not in body, "the press must reach what is under it"


HARNESS = r"""
var host="page", outWin=null, boxMsg="", boxTool=null, boxHome=null, boxUnit=null, boxView="", seq=0, unloading=false;
var box={style:{display:"none"}};
var V={layout:{two_columns:true,home:{station:"bridge",view:"diagram"}}};
function two(){return true;} function wideNow(){return true;} function stInfo(){return {};}
function applyDock(){} function paintBox(){} function backInPage(){ outWin=null; }
%(code)s
const out={};
homeBox(); out.home_view = boxView;
openBox("u1","logs"); out.row_after_home = boxView;       // the page's own home view: a row press opens the row's log
boxView="script"; openBox("u3","logs"); out.row_after_chosen = boxView;   // the person chose Script: it stays across rows (tab-stay)
console.log(JSON.stringify(out));
"""


@needs_node
def test_a_row_press_after_the_home_view_opens_its_log(tmp_path):
    code = "\n".join([_line("var atHome=false;"), _line("function homeBox()"), _line("function openBox("),
                      _line("function closeBox()"), _line("function shown()")])
    f = tmp_path / "h.js"
    f.write_text(HARNESS % {"code": code}, encoding="utf-8")
    r = subprocess.run(["node", str(f)], capture_output=True, text=True, timeout=20)
    assert r.returncode == 0, r.stderr
    o = json.loads(r.stdout)
    assert o["home_view"] == "diagram"
    assert o["row_after_home"] == "logs", "the home Diagram was kept for the row"
    assert o["row_after_chosen"] == "script", "a chosen view no longer stays"
