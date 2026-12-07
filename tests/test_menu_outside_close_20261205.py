"""The menu closes on a click outside it (2026-12-05, his words: "can you make menu hide when anywhere else is clicked? Now
it required x out"). lib/wall_qt_menu_v2.py (HOUSE_WALL_QT_MENU_OUTSIDE_CLOSE, kill 0) and the browser Wall's menu
(display/crissa-wall.html, with the new page). Window cases run on the offscreen platform only, on the menu V2 harness."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "tests"))

import wall_qt_menu_v2 as v2  # noqa: E402


def test_the_switch_is_on_by_default_and_has_a_kill():
    assert v2.outside_close_on({}) is True
    assert v2.outside_close_on({"HOUSE_WALL_QT_MENU_OUTSIDE_CLOSE": "0"}) is False


def test_only_a_press_outside_the_panel_and_its_key_closes():
    assert v2.press_closes(False, False) is True
    assert v2.press_closes(True, False) is False
    assert v2.press_closes(False, True) is False


def test_the_active_window_is_read_from_xprop():
    assert v2.active_window_of("_NET_ACTIVE_WINDOW(WINDOW): window id # 0x3a00007") == 0x3a00007
    assert v2.active_window_of("_NET_ACTIVE_WINDOW(WINDOW): window id # 0x0") == 0      # a Wayland window has it
    assert v2.active_window_of("") is None


def test_focus_counts_only_when_another_programs_window_takes_it():
    assert v2.focus_left(1, 2, [1, 3]) is True
    assert v2.focus_left(1, 3, [1, 3]) is False          # one of ours (a typed field made the panel focusable)
    assert v2.focus_left(1, 1, [1]) is False
    assert v2.focus_left(1, None, [1]) is False          # no answer: nothing closes
    assert v2.focus_left(1, 0, [1]) is True              # his terminal (native Wayland) took the focus
    assert v2.focus_left(0, 0, [1]) is False             # no X focus before or after: no change
    assert v2.focus_left(None, 5, [1]) is False          # no start read: nothing closes


def test_a_press_never_closes_while_a_popup_or_dialog_is_up():
    assert v2.press_closes(False, False, popup_open=True) is False


def test_a_press_on_a_window_the_panel_owns_counts_as_inside():
    class W:
        def __init__(self, parent=None):
            self.p = parent
        def window(self):
            w = self
            while w.p is not None and getattr(w, "child", False):
                w = w.p
            return w
        def parentWidget(self):
            return self.p
    panel, key, stranger = W(), W(), W()
    lst = W(panel)                      # a list window whose parent is the panel
    item = W(lst); item.child = True    # a row inside that list
    assert v2.owned_by(item, (panel, key)) and v2.owned_by(panel, (panel, key))
    assert not v2.owned_by(stranger, (panel, key)) and not v2.owned_by(None, (panel, key))


def test_the_browser_walls_menu_closes_when_its_window_loses_the_focus():
    page = (ROOT / "display" / "crissa-wall.html").read_text(encoding="utf-8")
    i = page.index('window.addEventListener("blur"')
    seg = page[i:i + 160]
    assert "W.pageV2" in seg and "menuClose()" in seg and "ZW_V2.held" in seg
    assert 'ev.key === "Escape" && !$("cmenu").hidden' in page       # Escape, as before


# ---- the real panel, on no screen (the menu V2 harness) ----------------------------------------------------------------

def _harness():
    pytest.importorskip("PySide6")
    import test_wall_qt_menu_v2_20261204 as t
    return t


def _press(widget, pos=None):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    QTest.mousePress(widget, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                     pos or QPoint(widget.width() // 2, widget.height() // 2))
    QTest.mouseRelease(widget, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                       pos or QPoint(widget.width() // 2, widget.height() // 2))


def test_a_click_on_her_window_closes_the_open_menu(tmp_path):
    t = _harness()
    t._app()
    from PySide6.QtWidgets import QWidget
    with t.Harness(t.VIEW, v2=True, prefs_path=tmp_path / "p.json") as h:
        her = QWidget()                     # her floating window: another window of this program
        her.resize(200, 120)
        her.move(1500, 900)
        her.show()
        h.open()
        assert h.host.open
        _press(her)
        h.pump()
        assert not h.host.open
        her.close()


def test_a_click_on_a_slider_keeps_it_open_and_so_does_a_drag_that_ends_outside(tmp_path):
    t = _harness()
    t._app()
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    with t.Harness(t.VIEW, v2=True, prefs_path=tmp_path / "p.json") as h:
        h.open()
        s = h.widget("flourish")
        _press(s)
        h.pump()
        assert h.host.open
        s = h.widget("flourish")                 # a click redraws the panel's rows: the slider is a new widget
        y = s.height() // 2
        QTest.mousePress(s, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(5, y))
        QTest.mouseMove(s, QPoint(s.width() + 400, y))
        QTest.mouseRelease(s, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(s.width() + 400, y))
        h.pump()
        assert h.host.open


def test_escape_closes_it_and_the_x_still_does(tmp_path):
    t = _harness()
    t._app()
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    with t.Harness(t.VIEW, v2=True, prefs_path=tmp_path / "p.json") as h:
        h.open()
        QTest.keyClick(h.host.panel, Qt.Key.Key_Escape)
        h.pump()
        assert not h.host.open
        h.open()
        h.click("hdr:close")
        h.pump()
        assert not h.host.open


def test_another_window_taking_the_focus_closes_it(tmp_path, monkeypatch):
    t = _harness()
    t._app()
    with t.Harness(t.VIEW, v2=True, prefs_path=tmp_path / "p.json") as h:
        h.open()
        h.host._outside_seen(0x111)                         # the worker's first answer is the start
        assert h.host.open and h.host._out_start == 0x111
        h.host._outside_seen(None)                          # unreadable: nothing
        assert h.host.open
        h.host._outside_seen(0x222)                         # a window that is not this program's
        h.pump()
        assert not h.host.open
        h.open()
        h.host._outside_seen(0x111)
        h.host._outside_seen(0)                             # a native Wayland window took it
        h.pump()
        assert not h.host.open


def test_the_focus_read_never_runs_on_the_pictures_thread(tmp_path, monkeypatch):
    import threading
    t = _harness()
    t._app()
    seen = []
    monkeypatch.setattr(v2, "_active_window", lambda: seen.append(threading.current_thread().name) or 0x111)
    monkeypatch.setattr(v2, "_focus_readable", lambda: True)
    with t.Harness(t.VIEW, v2=True, prefs_path=tmp_path / "p.json") as h:
        h.open()
        for _ in range(50):
            if seen:
                break
            h.pump(0.05)
        assert seen and threading.main_thread().name not in seen


def test_one_press_closes_once(tmp_path):
    t = _harness()
    t._app()
    from PySide6.QtWidgets import QWidget
    with t.Harness(t.VIEW, v2=True, prefs_path=tmp_path / "p.json") as h:
        her = QWidget()
        inner = QWidget(her)                 # the press climbs from the child to her window
        her.resize(200, 120); inner.resize(100, 60)
        her.show()
        h.open()
        closes = []
        real = h.host.close
        h.host.close = lambda: (closes.append(1), real())
        _press(inner)
        h.pump()
        assert closes == [1] and not h.host.open
        her.close()


def test_a_pick_from_a_list_and_a_popup_past_the_panels_edge_keep_it_open(tmp_path):
    t = _harness()
    t._app()
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QMenu
    with t.Harness(t.VIEW, v2=True, prefs_path=tmp_path / "p.json") as h:
        h.open()
        h.click("look")
        last = h.widget("look:list").options[-1]["id"]
        h.click("look:list:" + last)          # the list's last row
        h.pump()
        assert h.host.open
        m = QMenu(h.host.panel)               # a popup of the menu's own, hanging past the panel's right edge
        m.addAction("a row")
        g = h.host.panel.mapToGlobal(QPoint(h.host.panel.width() + 40, 10))
        m.popup(g)
        h.pump()
        _press(m, m.actionGeometry(m.actions()[0]).center())
        h.pump()
        assert h.host.open
        m.close()


def test_no_focus_read_off_an_x11_glass(tmp_path, monkeypatch):
    t = _harness()
    t._app()
    calls = []
    monkeypatch.setattr(v2, "_active_window", lambda: calls.append(1) or 1)
    with t.Harness(t.VIEW, v2=True, prefs_path=tmp_path / "p.json") as h:
        h.open()
        h.pump(0.3)
        h.host._outside_tick()
        assert calls == []                           # offscreen: no xprop, presses and Escape still close it


def test_off_nothing_new_watches(tmp_path):
    t = _harness()
    t._app()
    from PySide6.QtWidgets import QWidget
    with t.Harness(t.VIEW, v2=True, prefs_path=tmp_path / "p.json", env={"HOUSE_WALL_QT_MENU_OUTSIDE_CLOSE": "0"}) as h:
        her = QWidget()
        her.resize(200, 120)
        her.show()
        h.open()
        assert getattr(h.host, "_out_filter", None) is None
        _press(her)
        h.pump()
        assert h.host.open
        her.close()
