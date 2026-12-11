"""(b28 E3) Setup page: a poll that redraws a box must not erase what a person is typing.
 - the weather box ("Town or postcode") kept the saved place, so a typed town vanished when a failed lookup redrew it;
 - the Ready box's login password was wiped whenever the redraw signature changed;
The first is run in node on the page's own `el` / `$` / weatherBox with a minimal stand-in for the document; the password is a source pin on the same file.
NOT changed: act() still drops a call made while another post is in flight (tests/test_heard_retry_20261029.py pins that drop: the
automatic 'heard' retry relies on it); a visible notice for a person's own tap is a separate design."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PAGE = (ROOT / "display" / "crissa-init.html").read_text(encoding="utf-8")


def _grab(name: str) -> str:
    m = re.search(r"^(?:async )?function %s\(.*?^}\n" % re.escape(name), PAGE, re.S | re.M)
    assert m, name
    return m.group(0)


HARNESS = r"""
const mounted = [];
class E { constructor(t){this.tag=t;this.attrs={};this.kids=[];this._v=undefined;this.text=""}
  setAttribute(k,v){this.attrs[k]=String(v)} getAttribute(k){return k in this.attrs?this.attrs[k]:null}
  addEventListener(){} appendChild(c){this.kids.push(c);return c}
  get value(){return this._v!==undefined?this._v:(this.attrs.value||"")} set value(x){this._v=x}
  set textContent(x){this.text=x} get id(){return this.attrs.id} }
global.document = {createElement:t=>new E(t),createTextNode:t=>({text:t}),getElementById:id=>mounted.find(e=>e&&e.attrs.id===id)||null,activeElement:null};
global.window = {};
const $ = (id)=>document.getElementById(id);
%(el)s
%(weather)s
function find(n,id){ if(!n||!n.attrs) return null; if(n.attrs.id===id) return n; for(const k of n.kids){const f=find(k,id); if(f) return f;} return null; }
const out = {};
// 1. nothing typed: the saved place shows
let b = weatherBox({weather:{on:true,state:"saved",place:"Leeds"}});
out.plain = find(b,"rm-weather-in").value;
mounted.push(find(b,"rm-weather-in"));
// 2. the person types a town; a failed lookup redraws (no place saved, an error)
find(b,"rm-weather-in").value = "Sprinfield";
let b2 = weatherBox({weather:{on:true,state:"error",place:"",error:"Not found"}});
out.typed_kept = find(b2,"rm-weather-in").value;
// 3. typed text equal to the saved place does not pin an old value: a changed saved place shows
mounted.length = 0; mounted.push(find(b,"rm-weather-in")); find(b,"rm-weather-in").value = "Leeds";
let b3 = weatherBox({weather:{on:true,state:"saved",place:"York"}});
out.changed_saved = find(b3,"rm-weather-in").value;
console.log(JSON.stringify(out));
"""


@pytest.mark.skipif(subprocess.run(["which", "node"], capture_output=True).returncode != 0, reason="no node")
def test_a_typed_town_survives_a_redraw_after_a_failed_lookup():
    script = HARNESS % {"el": _grab("el"), "weather": _grab("weatherBox")}
    r = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    got = json.loads(r.stdout)
    assert got["plain"] == "Leeds"
    assert got["typed_kept"] == "Sprinfield", got
    assert got["changed_saved"] == "York", got


def test_the_ready_box_keeps_a_typed_password_across_a_redraw():
    body = _grab("idsPlate")
    assert 'const typedPw = ($("op-ids-pw") || {}).value || "";' in body
    assert "if (typedPw) pw.value = typedPw;" in body
    assert body.index("typedPw =") < body.index('box.textContent = "";')
