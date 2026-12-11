"""D3: five faults on the Render page, each confirmed in the code first (b28 report RESULT-20261210-b28-a5-a6-d3-d4).
(1) Back and Close ran one handler; (2) Change wiped the typed critique even when refused; (3) a key pressed while a job was
busy was dropped without a word; (4) a failed load of the page's data was swallowed; (5) the Control Panel's Render tab
offered the page link with the Render switch off. The page is read as text (no browser here)."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
PAGE = (ROOT / "display" / "crissa-render.html").read_text(encoding="utf-8")


def test_back_and_close_are_not_one_handler():
    assert '$("back").onclick = $("close").onclick' not in PAGE
    m = re.search(r'\$\("back"\)\.onclick = (.*?)\n\$\("close"\)', PAGE, re.S)
    assert m, "Back has its own handler"
    body = m.group(1)
    assert "R.pinned" in body                       # one step back inside the page: the pinned older version
    assert "exitFullscreen" in body                 # or leave full screen
    assert "leavePage()" in body                  # and only then leave for the Wall
    assert '$("close").onclick = leavePage;' in PAGE


def test_a_refused_change_keeps_the_critique():
    m = re.search(r'\$\("change"\)\.onclick = (.*?)\n', PAGE)
    assert m
    line = m.group(1)
    assert "await act(" in line and "got.ok" in line and '$("crit").value = ""' in line
    assert line.index("got.ok") < line.index('$("crit").value = ""')
    assert "return got" in PAGE                      # act hands its answer back


def test_a_key_pressed_while_busy_says_why():
    m = re.search(r"async function act\(action, extra\) \{\n(.*?)\n  R\.busy = true", PAGE, re.S)
    assert m
    head = m.group(1)
    assert "R.busy" in head and "$(\"say\").textContent" in head
    assert "Wait" in head                            # the one short line


def test_a_failed_load_shows_a_line_and_retry():
    m = re.search(r"async function getView\(\) \{\n(.*?)\n\}\nasync function act", PAGE, re.S)
    assert m
    body = m.group(1)
    assert "catch (e) {}" not in body
    assert "Retry" in PAGE and 'id="retry"' in PAGE
    assert "The page's data did not load" in body
    assert '$("retry").hidden = true' in body or "retry" in body
    assert '$("retry").onclick' in PAGE


def test_the_render_tab_has_no_page_link_with_the_switch_off(monkeypatch):
    import crissa_panel_v2 as v2
    cfg = json.loads((ROOT / "config" / "crissa-panel-v2.json").read_text())
    for val, want in (("0", False), ("1", True)):
        monkeypatch.setenv("CRISSA_RENDER_PAGE", val)
        out = v2.view(cfg, [])
        tab = [t for t in out["tabs"] if t["id"] == "render"][0]
        assert ("page" in tab) is want, val
