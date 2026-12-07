"""Control Panel V2, round 5 (12-05; his words "camera red and ASR red", "give me a container please with a scroll bar
to it", "nothing on CP Crissa Kit is clickable but for knowledge"). Failing first on 3fc5cd8af."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import crissa_panel_v2 as v2  # noqa: E402

CFG = json.loads((ROOT / "config" / "crissa-panel-v2.json").read_text())
JS = (ROOT / "display" / "crissa-panel-v2.js").read_text()


def _items(rows):
    return {i["unit"]: i for t in v2.view(CFG, rows)["tabs"] for i in t["items"] if i["kind"] == "service"}


def test_a_row_the_attention_rule_calls_quiet_is_never_a_red_lamp():
    rows = [{"unit": "crissa-camera", "health": "ok"},
            {"unit": "rail-camera", "health": "bad", "attn": "quiet", "attn_why": "stopped - nothing failed"},
            {"unit": "crissa-asr", "health": "bad"}]
    it = _items(rows)
    assert it["rail-camera"]["health"] == "off"
    assert "Off now, nothing failed" in it["rail-camera"]["hover"]["sentence"]
    assert "stopped - nothing failed" in it["rail-camera"]["hover"]["sentence"]
    # a real failure that the rule does not call quiet stays red
    assert it["crissa-asr"]["health"] == "bad"


def test_a_quiet_row_never_makes_its_station_or_unit_worse():
    assert v2._RANK["off"] == 0


def test_krew_twins_sit_on_the_krew_tab_not_core():
    it = _items([{"unit": u, "health": "ok"} for u in ("rail-camera", "audio8-asr", "crissa-camera", "crissa-asr")])
    assert it["rail-camera"]["tab"] == "krew" and it["audio8-asr"]["tab"] == "krew"
    assert it["crissa-camera"]["tab"] == "core" and it["crissa-asr"]["tab"] == "core"
    # still described and claimed, never 'not sorted'
    assert it["rail-camera"]["sorted"] and it["audio8-asr"]["sorted"]
    assert it["rail-camera"]["hover"]["sentence"]


def test_the_docked_box_log_is_a_flex_child_that_scrolls():
    assert 'el("div","v2body")' in JS
    m = re.search(r"#v2box\.docked \.v2body\{([^}]*)\}", JS)
    assert m and "flex:1 1 auto" in m.group(1) and "min-height:0" in m.group(1) and "flex-direction:column" in m.group(1)
    m = re.search(r"#v2box\.docked \.v2body>pre[^{]*\{([^}]*)\}", JS)
    assert m and "overflow:auto" in m.group(1) and "min-height:0" in m.group(1)


def test_a_tool_row_opens_the_box_of_the_service_it_runs_in_with_its_log_filtered():
    assert "function openTool(" in JS
    # click, right-click and the row key all reach openTool for a tool row
    assert 'it.kind==="tool"){ openTool(it); }' in JS
    assert 'if(it.kind==="tool"){ e.preventDefault()' in JS
    assert 'data-v2","toolfilter"' in JS
    # every tool on the Kit tab names a service station it runs in, and that station exists
    stations = {s["id"] for s in CFG["stations"]}
    for t in CFG.get("tools") or []:
        assert t.get("depends"), t["id"]
        assert any(d in stations for d in t["depends"]), t["id"]


def test_a_tool_whose_service_is_absent_is_not_a_dead_row():
    # found by the drive 12-05: with no bridge on the machine every tool row did nothing
    body = JS[JS.index("function openTool("):JS.index("function openBox(")]
    assert "return false" not in body
    assert "not on this machine" in body


def test_the_docked_box_ends_inside_the_window():
    # found by the drive 12-05: at 1440x900 the docked box ran 184 px below the window
    assert "function fitDock(" in JS and "innerHeight-t" in JS
    assert 'addEventListener("scroll",fitDock' in JS


def test_the_twins_alone_do_not_mean_krew_is_loaded():
    out = v2.view(CFG, [{"unit": "rail-camera", "health": "bad", "attn": "quiet"}, {"unit": "audio8-asr", "health": "bad", "attn": "quiet"}])
    krew = [t for t in out["tabs"] if t["id"] == "krew"][0]
    assert krew["state"] == "not loaded"
    assert {i["unit"] for i in krew["items"] if i["kind"] == "service"} == {"rail-camera", "audio8-asr"}
    out = v2.view(CFG, [{"unit": "rail-camera"}, {"unit": "krew-dashboard"}])
    assert [t for t in out["tabs"] if t["id"] == "krew"][0]["state"] == "ok"
