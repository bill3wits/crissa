"""Build 28 (lander 4, item 1): THE LOG'S X STAYS CLOSED. In the two-column layout closeBox() ended in homeBox(), so pressing the
box's X put the home box (and the log) straight back. An explicit close by a press (closePress) leaves the box closed through
refreshes and resizes; only a press that opens a box re-opens one. The page's own functions run under node on stand-ins."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / "display" / "crissa-panel-v2.js").read_text(encoding="utf-8")
needs_node = pytest.mark.skipif(not shutil.which("node"), reason="node not installed")


def _line(start: str) -> str:
    return next(l for l in JS.splitlines() if l.startswith(start))


HARNESS = r"""
var host="page", outWin=null, boxMsg="", boxTool=null, boxHome=null, boxUnit=null, boxView="", seq=0, unloading=false, opened=0;
var box={style:{display:"none"}};
var V={layout:{two_columns:true,home:{station:"bridge",view:"diagram"}}};
function two(){return true;} function wideNow(){return true;} function stInfo(){return {};}
function applyDock(){} function paintBox(){} function backInPage(){ outWin=null; }
%(code)s
const out={};
homeBox(); out.home_open = shown();
closePress(); out.after_x = shown();
homeBox(); out.after_refresh = shown();           // a refresh or a resize runs homeBox
openBox("u1","logs"); out.after_press = shown();   // a press opens a box again
closeBox(); out.after_plain_close_open = shown();  // the page-leaving path keeps its old ending
console.log(JSON.stringify(out));
"""


@needs_node
def test_the_x_leaves_the_box_closed_until_a_press_opens_one(tmp_path):
    code = "\n".join([_line("var atHome=false;"), _line("function homeBox()"), _line("function openBox("),
                      _line("function closeBox()"), _line("function shown()"), _line("function closePress()")])
    assert "closePress" in JS
    f = tmp_path / "h.js"
    f.write_text(HARNESS % {"code": code}, encoding="utf-8")
    r = subprocess.run(["node", str(f)], capture_output=True, text=True, timeout=20)
    assert r.returncode == 0, r.stderr
    o = json.loads(r.stdout)
    assert o["home_open"] is True
    assert o["after_x"] is False, "the X put the box back"
    assert o["after_refresh"] is False, "a refresh re-opened the box the person closed"
    assert o["after_press"] is True


def test_the_header_x_is_wired_to_the_press_close():
    assert 'ibtn("close","close",closePress)' in JS and 'ibtn("close","close",closeBox)' not in JS
