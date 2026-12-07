"""Item (j), 12-05 (his words: "All menus should front everything else as click anywhere should close them"; seen on his
screen: the menu behind his focused terminal). The floating panel is made ONCE and never re-flagged on a shown window;
it is raised and activated by his click (open, every page); a name box takes the keyboard; outside-close and Escape
still close. The cause is NOT proven (X11 against X11 did not reproduce it); his eye on his screen is the proof.
Offscreen, on the menu V2 harness (tests/test_wall_qt_menu_v2_20261204.py)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "tests"))
pytest.importorskip("PySide6")

import test_wall_qt_menu_v2_20261204 as t  # noqa: E402


def _watch(h):
    """Record every setWindowFlags made while the panel is shown, and every front() call."""
    import wall_qt_glass
    panel, bad, fronts = h.host.panel, [], []
    real_set = panel.setWindowFlags

    def set_flags(flags):
        if panel.isVisible():
            bad.append(h.host.page)
        real_set(flags)
    panel.setWindowFlags = set_flags
    real_front = wall_qt_glass.front

    def front(w, keyboard=True):
        fronts.append((w is panel, h.host.page))
        real_front(w, keyboard)
    h._setattr(wall_qt_glass, "front", front)
    return bad, fronts


def test_no_code_path_reflags_the_shown_panel_and_each_page_comes_forward():
    from PySide6.QtCore import Qt
    t._app()
    with t.Harness(t.VIEW, v2=True) as h:
        bad, fronts = _watch(h)
        h.open()
        panel = h.host.panel
        flags = panel.windowFlags()
        assert flags & Qt.WindowType.WindowStaysOnTopHint and flags & Qt.WindowType.FramelessWindowHint
        assert not (flags & Qt.WindowType.WindowDoesNotAcceptFocus)        # made focus-capable once
        assert fronts and fronts[0][0], "the open comes forward on his click"
        n = len(fronts)
        h.click("ids_add")                                                 # a page with a name box
        assert h.host._typing is True and len(fronts) > n
        h.press("Back")
        assert h.host.page == "main" and h.host._typing is False
        h.click("hdr:close")
        assert h.host.open is False
        assert bad == [], "setWindowFlags on the shown panel (re-maps it): %r" % bad
        assert panel.windowFlags() == flags


def test_escape_and_a_press_outside_still_close():
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    t._app()
    with t.Harness(t.VIEW, v2=True) as h:
        h.open()
        QTest.keyClick(h.host.panel, Qt.Key.Key_Escape)
        h.pump()
        assert h.host.open is False
        h.open()
        QTest.mouseClick(h.win, Qt.MouseButton.LeftButton, pos=QPoint(5, 5))
        h.pump()
        assert h.host.open is False


def test_once_the_panel_holds_the_focus_leaving_it_closes():
    t._app()
    with t.Harness(t.VIEW, v2=True) as h:
        h.open()
        host = h.host
        ours = int(host.panel.winId())
        host._out_closing = False
        host._out_start = 0                      # read before his click activated it: a Wayland window had it
        host._outside_seen(ours)                 # the panel took the focus: not a leave
        assert host.open and host._out_start == ours
        host._outside_seen(0)                    # his click back in the Wayland terminal
        assert host.open is False


def test_the_kill_gives_back_the_old_flags():
    from PySide6.QtCore import Qt
    t._app()
    with t.Harness(t.VIEW, v2=True, env={"HOUSE_WALL_QT_FLOAT_ONCE": "0"}) as h:
        h.open()
        assert h.host.panel.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus


def test_an_active_panel_with_the_pointer_off_still_closes_when_idle():
    import time
    t._app()
    with t.Harness(t.VIEW, v2=True) as h:
        h.open()
        p = h.host.panel
        p.isActiveWindow = lambda: True            # (j): the opened panel holds the focus
        p.underMouse = lambda: False
        h.host._idle_at = time.time() - 999
        h.host._idle_check()
        assert h.host.open is False
