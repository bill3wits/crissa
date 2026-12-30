"""b28 A2 (R6), the heart of it: the tool loader may be ON by default only if she loses no tool she has today.

The tool list the bridge offers (display_call.tools) is built with the loader OFF and ON, under
(a) an env where every need is met: the two lists must be IDENTICAL (same ids, same order, same schemas);
(b) the kit's stock env (config/crissa-wall-defaults.json applied to an empty environment, a laptop with no card and no
    camera, no search server): the ids that differ are listed here with a reason each. A tool that works today and is
    withheld by the loader is a manifest bug: fix the manifest, never this list.
And: the bridge asks for the list on every turn and the loader reads the folders each time, so a manifest that lands
(a pack download) is offered on the next turn with no restart. No network, no card, nothing real touched."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]

from crissa_bridge import display_call, tool_loader as L  # noqa: E402

DEFAULTS = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text(encoding="utf-8"))

# a machine where every need is met
EVERYTHING = {"CRISSA_DISPLAY_TOOL": "1", "CRISSA_OWN_TOOLS": "1", "CRISSA_TEAM": "1", "CRISSA_TEAM_URL": "http://127.0.0.1:9",
              "CRISSA_TODO": "1", "CRISSA_SKILLS": "1", "CRISSA_SEARCH_URL": "http://127.0.0.1:9",
              "CRISSA_FIRECRAWL_URL": "http://127.0.0.1:9", "CRISSA_RENDER_PAGE": "1",
              "CRISSA_AGENT_UPDATES": "1"}          # B3 (build 28, ON PURPOSE): the one new tool, update_item, joins the list

# (b) the ids the loader withholds in the stock kit although they are offered with it OFF. Each needs a reason line.
WITHHELD_IN_STOCK: set = set()
# nothing: every tool a stock kit offers today (display, recall, read_source, remember, add_document, web_read, skill,
# render) needs only things a stock kit has (the display window file, the network, the page switch). The tools whose needs
# a stock kit does not meet are not offered today either, so greying them changes nothing:
GREYED_AND_NOT_OFFERED_TODAY = {
    "light-board": "needs CRISSA_TEAM_URL set (no team server in a stock kit; the skill is not in her tool list)",
    "team": "needs CRISSA_TEAM_URL set; its own switch CRISSA_TEAM is off in a stock kit",
    "web_read_deep": "needs CRISSA_FIRECRAWL_URL set (no Firecrawl; the tool already offers nothing without it)",
    "web_search": "needs CRISSA_SEARCH_URL set (no SearXNG; the tool already offers nothing without it)",
    "look": "needs a camera (none on the test machine) and its own switch CRISSA_CAMERA_TOOL, which ships 0: never offered in a stock kit (b31 12-27)",
}


def _names(tools):
    return [((t or {}).get("function") or {}).get("name") for t in tools]


@pytest.fixture
def clean(monkeypatch, tmp_path):
    for k in list(os.environ):
        if k.startswith(("CRISSA_", "EAR_BRIDGE_", "HOUSE_", "CRISSA_")):
            monkeypatch.delenv(k)
    monkeypatch.setattr(L, "HOME", tmp_path / "home")            # the egress switch and tools.d are read from here
    import crissa_capability as cap
    monkeypatch.setenv("CRISSA_CAPABILITY", "1")
    return monkeypatch, cap


def _facts(mp, cap, **f):
    base = {"house": False, "nvidia": True, "krew": True, "camera": True, "coach": False}
    base.update(f)
    mp.setattr(cap, "facts", lambda home=None, env=None, now=None: dict(base))


def _both(mp):
    mp.setenv("CRISSA_TOOL_LOADER", "0")
    off = display_call.tools("")
    mp.setenv("CRISSA_TOOL_LOADER", "1")
    on = display_call.tools("")
    return off, on


def test_a_every_need_met_the_two_lists_are_identical(clean):
    mp, cap = clean
    _facts(mp, cap)
    for k, v in EVERYTHING.items():
        mp.setenv(k, v)
    off, on = _both(mp)
    assert _names(off) == ["display", "recall", "read_source", "remember", "add_document", "web_read", "web_search",
                           "web_read_deep", "team", "todo", "skill", "render", "update_item", "board", "project", "make_practice_deal", "desk"]   # (b31 12-24; an older red since b30) + project, make_practice_deal (ship on since b30), + desk (ships on in 2.0.1)
    assert _names(on) == _names(off)
    assert json.dumps(on, sort_keys=False) == json.dumps(off, sort_keys=False)       # every schema, in order
    assert all(s["status"] == "ok" for s in L.statuses() if s["id"] not in ("light-board",)), \
        [s for s in L.statuses() if s["status"] != "ok"]


def test_b_the_stock_kit_loses_nothing(clean):
    mp, cap = clean
    _facts(mp, cap, nvidia=False, camera=False)                                     # a plain laptop
    for k, v in DEFAULTS["env"].items():
        if k != "CRISSA_TOOL_LOADER":
            mp.setenv(k, str(v))
    off, on = _both(mp)
    assert "recall" in _names(off) and "web_read" in _names(off) and "render" in _names(off)     # the stock list is not empty
    withheld = set(_names(off)) - set(_names(on))
    assert withheld == WITHHELD_IN_STOCK, withheld
    assert _names(on) == _names(off) and json.dumps(on) == json.dumps(off)
    greyed = {s["id"]: s["reason"] for s in L.statuses() if s["status"] != "ok"}
    assert set(greyed) == set(GREYED_AND_NOT_OFFERED_TODAY), greyed
    assert not set(greyed) & set(_names(off))             # greying one of them changes no list: it was never offered


def test_c_the_kit_default_is_on_and_zero_is_today(clean):
    on_by_default = DEFAULTS["env"].get("CRISSA_TOOL_LOADER")
    assert on_by_default == "1", on_by_default
    assert "CRISSA_TOOL_LOADER" in DEFAULTS["why"] and DEFAULTS["why"]["CRISSA_TOOL_LOADER"].strip()
    mp, cap = clean
    _facts(mp, cap)
    mp.setenv("CRISSA_TOOL_LOADER", "0")
    mp.setenv("CRISSA_OWN_TOOLS", "1")
    assert "recall" in _names(display_call.tools(""))
    mp.setattr(L, "offered", lambda *a, **k: (_ for _ in ()).throw(AssertionError("the loader ran with =0")))
    assert "recall" in _names(display_call.tools(""))


def test_d_a_manifest_that_lands_is_offered_on_the_next_turn_with_no_restart(clean, tmp_path):
    mp, cap = clean
    _facts(mp, cap)
    mp.setenv("CRISSA_OWN_TOOLS", "1")
    mp.setenv("CRISSA_TOOL_LOADER", "1")
    before = _names(display_call.tools(""))
    assert "recall" in before
    # a download puts a manifest in <home>/tools.d (the same id wins over the kit's own): here one that needs a thing not set
    m = json.loads((ROOT / "modules" / "tools" / "recall" / "tool.json").read_text())
    m["needs"]["env"] = ["CRISSA_NOT_SET_ANYWHERE"]
    d = tmp_path / "home" / "tools.d" / "recall"
    d.mkdir(parents=True)
    (d / "tool.json").write_text(json.dumps(m))
    assert "recall" not in _names(display_call.tools(""))          # the very next call: no reload, no restart
    (d / "tool.json").unlink()
    assert "recall" in _names(display_call.tools(""))
