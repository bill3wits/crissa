"""Fault (d), 12-05: on his kit's Control Panel V2, Mic, Brain and Vet drew GREY (= down) while she was up: Mic has no
unit of its own (lamp_from "stt" was never read), the kit lists no unit for her brain, and the kit carries no question
vetter. Now: a station with lamp_from wears that station's lamp; a station lamp the server reads itself (Brain = the
bridge's agent_connected) is drawn; a station with no row and no lamp is ABSENT (dashed, "not in this kit"), never down.
The flow's own stInfo runs here under node."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import crissa_panel_v2 as v2  # noqa: E402

JS = (ROOT / "display" / "crissa-panel-v2.js").read_text()
NODE = shutil.which("node")


def _fn(name):
    a = JS.index("function %s(" % name)
    return JS[a:JS.index("return info; }", a) + 15]


def _st_info(view):
    prog = ("var V=%s;\n%s\n%s\nconsole.log(JSON.stringify((function(){var i=stInfo(),o={};"
            "Object.keys(i).forEach(function(k){o[k]={health:i[k].health,absent:!!i[k].absent};});return o;})()));"
            % (json.dumps(view), JS[JS.index("var COL="):JS.index("\n", JS.index("var COL="))], _fn("stInfo")))
    return json.loads(subprocess.run([NODE, "-e", prog], capture_output=True, text=True, check=True).stdout)


VIEW = {"stations": [{"id": "mic", "lamp_from": "stt"}, {"id": "stt"}, {"id": "brain"}, {"id": "vetter"}],
        "tabs": [{"items": [{"kind": "service", "station": "stt", "health": "ok", "hover": {}}]}],
        "lamps": {"brain": "ok"}}


@pytest.mark.skipif(not NODE, reason="no node")
def test_mic_follows_the_ear_brain_its_lamp_vet_is_absent():
    got = _st_info(VIEW)
    assert got["mic"]["health"] == "ok" and got["brain"]["health"] == "ok"
    assert got["vetter"]["absent"] is True and got["stt"]["absent"] is False


@pytest.mark.skipif(not NODE, reason="no node")
def test_a_brain_that_does_not_answer_is_red_not_grey():
    got = _st_info(dict(VIEW, lamps={"brain": "bad"}))
    assert got["brain"]["health"] == "bad"


def test_the_view_carries_the_lamps_it_is_given():
    out = v2.view({"stations": [], "tabs": []}, [], lamps={"brain": "ok"})
    assert out["lamps"] == {"brain": "ok"}


def test_the_server_reads_the_brain_from_the_bridge():
    src = (ROOT / "scripts" / "crissa-panel-server.py").read_text()
    body = src[src.index("def v2_view()"):src.index("class Handler")]
    assert "lamps=v2_lamps()" in body and "agent_connected" in src[src.index("def v2_lamps"):]


def test_an_absent_station_is_drawn_dashed():
    assert "stroke-dasharray" in JS and "not in this kit" in JS
