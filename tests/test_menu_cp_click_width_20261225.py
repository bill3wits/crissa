"""Build 31 (12-25): the glass menu does not change width when the Control Panel key is clicked.

The click puts one line ('Control Panel: Opening that page.') in the header in her name's place. That line is elided to
a width measured in the menu's own font; the label draws in the toolkit's default family, and a label's text width is
the panel window's MINIMUM width, so a line that draws a little wider than it was measured pushed the panel wider for
the six seconds the line stays. The line may never set the panel's width. Offscreen toolkit only; every poster stubbed."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "lib"))
pytest.importorskip("PySide6")
_sp = importlib.util.spec_from_file_location("_v2base", ROOT / "tests" / "test_wall_qt_menu_v2_20261204.py")
base = importlib.util.module_from_spec(_sp)
_sp.loader.exec_module(base)

WIDER = "QLabel#v2Status { font-size: 15px; }"      # a family / size that draws wider than the line was measured


def _widths(h):
    p = h.host.panel
    return p.width(), p.minimumSizeHint().width(), p.minimumWidth()


def test_the_control_panel_click_leaves_the_menu_width_alone():
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    import wall_qt_menu_v2 as v2
    with base.Harness(base.VIEW, v2=True) as h:
        h.open()
        before = _widths(h)
        assert before[0] == v2.V2_W
        said = h.host.v2["hdr:status"]
        said.setStyleSheet(WIDER)                               # the line draws wider than it was measured
        QTest.mouseClick(h.host.v2["hdr:panel"], Qt.MouseButton.LeftButton)
        during = _widths(h)
        assert not said.isHidden() and "Control Panel" in said.text()
        h.pump()
        after = _widths(h)
        assert [x[0] for x in (before, during, after)] == [v2.V2_W] * 3, (before, during, after)
        assert during[1] <= v2.V2_W and during[2] <= v2.V2_W, (during, "the line sets the panel's minimum width")
        assert ("open", "http://127.0.0.1:1/panel") in h.take()  # what the click does is unchanged


def test_a_long_line_never_sets_the_panel_width():
    import wall_qt_menu_v2 as v2
    with base.Harness(base.VIEW, v2=True) as h:
        h.open()
        said = h.host.v2["hdr:status"]
        said.setStyleSheet(WIDER)
        h.host._say("Microphone", "a rather long answer that the player sent back to the glass")
        h.host._title_set()
        h.app.processEvents()
        assert h.host.panel.minimumSizeHint().width() <= v2.V2_W
