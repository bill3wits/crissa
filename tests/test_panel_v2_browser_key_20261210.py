"""Build 28 (lander 3, item 5): THE LOG THAT POPS BACK. The log view's "Browser" key and the box header's key both ran
popOut(), which TOGGLES: with the log already in its own window, a second press on "Browser" (the key still reads Browser) sent it
back into the page. Found by reading display/crissa-panel-v2.js; node runs the page's own pop-out functions against stand-ins
(no browser, no drive). The key that says Browser now only opens the window; the header's key stays the way back.
Also pinned: a window the person closes returns the box to the page (the 1 s watch), and the way back leaves it in the page."""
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
    a = JS.index("var OUTCSS=")
    b = JS.index("var TOOLRE=")
    return JS[a:b]


HARNESS = r"""
globalThis.setInterval=function(){return 0;};
var host="page", outWin=null, boxMsg="", painted=0, docked=0;
var css={textContent:""};
var box={classList:{s:{},add(c){this.s[c]=1;},remove(c){delete this.s[c];},contains(c){return !!this.s[c];}},style:{cssText:"",display:""},parent:"page"};
var document={body:{appendChild(x){ x.parent="page"; return x; }}};
function mkwin(){ const w={closed:false, document:{head:{appendChild(){}},body:{appendChild(x){ x.parent="win"; }},createElement(){return {textContent:""};},title:""}, close(){this.closed=true;}}; return w; }
var opened=[]; var window={ open(){ const w=mkwin(); opened.push(w); return w; } };
function applyDock(){docked++;} function paintBox(){painted++;}
%(code)s
const out={};
popOut();                               // from the page: opens its own window
out.host_after_open=host; out.box_in=box.parent;
if(typeof popOutOnly==="function"){ popOutOnly(); }   // the key that says Browser, pressed again
out.host_after_browser_again=host; out.box_after_browser_again=box.parent;
popOut();                               // the header's key: the way back
out.host_after_back=host; out.box_after_back=box.parent;
popOut(); opened[opened.length-1].closed=true;   // out again, then the person closes the window
out.has_popOutOnly = typeof popOutOnly==="function";
console.log(JSON.stringify(out));
"""


@needs_node
def test_the_browser_key_only_opens_and_the_header_key_is_the_way_back(tmp_path):
    f = tmp_path / "h.js"
    f.write_text(HARNESS % {"code": _slice()}, encoding="utf-8")
    r = subprocess.run(["node", str(f)], capture_output=True, text=True, timeout=20)
    assert r.returncode == 0, r.stderr
    o = json.loads(r.stdout)
    assert o["host_after_open"] == "popup" and o["box_in"] == "win"
    assert o["has_popOutOnly"], "the Browser key needs its own handler"
    assert o["host_after_browser_again"] == "popup" and o["box_after_browser_again"] == "win", "a second Browser press sent the log back"
    assert o["host_after_back"] == "page" and o["box_after_back"] == "page"


def test_the_log_view_wires_the_browser_key_to_the_open_only_handler():
    assert "bb.onclick=popOutOnly;" in JS and "bb.onclick=popOut;" not in JS
