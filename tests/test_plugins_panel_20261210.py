"""A10 step 4: the Crissa Kit tab lists every installed plug-in (R5): one row each after the built-in row, from
lib/crissa_plugins.installed(); a plug-in with an error shows its sentence. The tools pack keeps its own line unchanged."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import crissa_panel_v2 as v2  # noqa: E402

CFG = json.loads((ROOT / "config" / "crissa-panel-v2.json").read_text())


def R(pid, name, version="", tiles=0, tools=(), documents=False, board=None, error=""):
    r = {"id": pid, "name": name, "version": version, "tiles": tiles, "tools": list(tools), "documents": documents,
         "board": board, "source": []}
    if error:
        r["error"] = error
    return r


KREW = R("krew", "Krew", "1.0.27", 2, board={"unit": "krew-dashboard.service", "url": "http://127.0.0.1:9129/"})
SAMPLE = R("sample", "Sample Pack", "0.1", 3, ["a", "b"], True, {"unit": "s-dashboard.service", "url": "http://127.0.0.1:9300/"})
TOOLS = R("tools", "Crissa Tools", "v1.2.3", 0, ["a", "b", "c"])
BAD = R("bad", "bad", error="The manifest panel.d/bad.json cannot be read.")


def _kit(plugins):
    out = v2.view(CFG, [], plugins=plugins)
    return [t for t in out["tabs"] if t.get("loaded_by") == "crissa-tools"][0], out


def _lines(plugins):
    return [p["line"] for p in _kit(plugins)[0].get("plugins", [])]


def test_no_plugins_no_rows_and_the_view_is_as_before():
    kit, out = _kit(None)
    assert "plugins" not in kit and out["ok"] is True
    assert "plugins" not in _kit([])[0]


def test_one_plugin():
    assert _lines([KREW]) == ["Krew 1.0.27: 2 panel tiles, a board."]


def test_two_plugins_in_order_given():
    assert _lines([KREW, SAMPLE]) == ["Krew 1.0.27: 2 panel tiles, a board.",
                                      "Sample Pack 0.1: 3 panel tiles, 2 tools, documents, a board."]


def test_three_plugins_one_with_an_error_and_the_tools_pack_is_not_doubled():
    got = _lines([KREW, TOOLS, BAD, SAMPLE])
    assert got == ["Krew 1.0.27: 2 panel tiles, a board.", "bad: The manifest panel.d/bad.json cannot be read.",
                   "Sample Pack 0.1: 3 panel tiles, 2 tools, documents, a board."]


def test_other_tabs_carry_no_plugins():
    out = v2.view(CFG, [], plugins=[KREW])
    assert all("plugins" not in t for t in out["tabs"] if t.get("loaded_by") != "crissa-tools")


def test_the_page_renders_rows_from_the_list_and_keeps_the_pack_line():
    js = (ROOT / "display" / "crissa-panel-v2.js").read_text(encoding="utf-8")
    assert "T.pack.line" in js and "T.plugins" in js and "data-plugin" in js
    assert "Crissa Tools: not here (a wall-only install). Download it below." in (ROOT / "lib" / "crissa_panel_v2.py").read_text()


def test_the_server_passes_the_list():
    src = (ROOT / "scripts" / "crissa-panel-server.py").read_text(encoding="utf-8")
    assert "plugins=" in src and "crissa_plugins" in src
