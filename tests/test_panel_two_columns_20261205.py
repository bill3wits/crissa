"""Control Panel V2, two fixed columns (12-05; his words "Logical groups fine nobheadings", after "Maybe fix those into two
and let the heighth expand those. Width should allow the log box to grow vs adding cols"). Failing first on 5cfc04eb7."""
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


def _cols(lay):
    out = {}
    for g in lay["groups"]:
        out.setdefault(g["col"], []).extend(g["boxes"])
    return out


def test_the_groups_keep_the_order_in_two_columns():
    lay = CFG["layout"]
    cols = _cols(lay)
    assert sorted(cols) == [1, 2]
    assert cols[1][:4] == ["hear", "who", "think", "keep"]
    assert cols[2] == ["speak", "draw", "show"]
    # every box the Core tab can draw is in exactly one group: nothing is dropped
    every = [c["id"] for c in CFG["columns"]] + ["keep", "other"]
    placed = cols[1] + cols[2]
    assert sorted(placed) == sorted(every)


def test_no_group_headings_by_default_and_a_key_brings_them_back():
    assert CFG["layout"]["labels"] is False
    assert all(g.get("title") for g in CFG["layout"]["groups"])        # the words stay in the file for the day they return
    assert "V.layout.labels" in JS


def test_the_switch_is_on_by_default_and_zero_kills_it():
    assert v2.two_columns({}) is True
    assert v2.two_columns({"CRISSA_PANEL_TWO_COLUMNS": "0"}) is False
    assert v2.two_columns({"CRISSA_PANEL_TWO_COLUMNS": "1"}) is True


def test_the_view_carries_the_layout_and_the_switch():
    on = v2.view(CFG, [], env={})["layout"]
    assert on["two_columns"] is True and on["labels"] is False
    assert _cols(on)[2] == ["speak", "draw", "show"]
    assert on["home"] == {"station": "bridge", "view": "diagram"}
    off = v2.view(CFG, [], env={"CRISSA_PANEL_TWO_COLUMNS": "0"})["layout"]
    assert off["two_columns"] is False


def test_the_page_draws_the_columns_from_the_groups_not_from_its_own_list():
    assert "function two()" in JS
    assert "V.layout.groups" in JS
    assert 'el("div","v2col")' in JS
    # the order lives in the config only
    assert '"speak","draw","show"' not in JS and "'speak','draw','show'" not in JS


def test_the_log_box_takes_all_the_width_left_and_has_no_grip():
    m = re.search(r"body\.v2two #v2dock\{([^}]*)\}", JS)
    assert m and "flex:1 1 auto" in m.group(1)
    m = re.search(r"body\.v2two #v2left\{([^}]*)\}", JS)
    assert m and "flex:0 0 auto" in m.group(1)
    m = re.search(r"\.v2grid\.v2two\{([^}]*)\}", JS)
    assert m and "grid-template-columns:19em 19em" in m.group(1)
    # the grip is made only without the switch; with it the dock's width is never set in pixels
    assert "if(!two()){ var grip=" in JS
    assert 'dock.style.width=two()?"":dockW()+"px"' in JS


def test_nothing_open_shows_the_bridge_diagram():
    assert "function homeBox()" in JS
    m = re.search(r"function homeBox\(\)\{(.*?)\n", JS)
    assert m and "V.layout.home" in m.group(1) and "openBox(" in m.group(1)
    # closing the box on a wide window goes back to the home view; the load does it once nothing is open
    assert "homeBox();" in JS.split("function closeBox()")[1].split("\n")[0]
    assert "homeBox();" in JS.split("function load()")[1].split("\n")[0]
    # the home view opened by itself goes away on a narrow window (it would float over the list) and comes back when wide
    assert "atHome=true; }" in m.group(1)
    assert 'if(atHome){ box.style.display="none"; boxUnit=null; atHome=false; }' in JS.split("function applyDock()")[1].split("\nwindow.")[0]
    assert "homeBox(); });" in JS.split('window.addEventListener("resize"')[1].split("\n")[0]


def test_the_small_flow_sits_in_the_title_row():
    assert "function miniHome(" in JS
    m = re.search(r"function miniHome\(mm\)\{(.*?)\n", JS)
    assert m and 'header.crown' in m.group(1)
    assert "header.crown #v2mini{" in JS


def test_no_her_or_she_in_new_words():
    new = CFG["layout"]["_note"] + " ".join(g["title"] for g in CFG["layout"]["groups"])
    assert not re.search(r"\b(her|she)\b", new, re.I)


def test_settings_on_top_switch_part_w_20261213():
    """Part W: the gear's settings start on the first screen in the two-column look; CRISSA_PANEL_SETTINGS_ON_TOP=0 = before."""
    assert v2.settings_on_top({}) is True
    assert v2.settings_on_top({"CRISSA_PANEL_SETTINGS_ON_TOP": "0"}) is False
    assert v2.view(CFG, [], env={})["layout"]["settings_on_top"] is True
    assert v2.view(CFG, [], env={"CRISSA_PANEL_SETTINGS_ON_TOP": "0"})["layout"]["settings_on_top"] is False
    assert 'body.v2two.v2set #v2dock{display:none!important}' in JS and "settings_on_top===false" in JS
