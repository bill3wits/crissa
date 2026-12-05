"""A floating menu closes without the glass (2026-12-04): a click outside it lands on another program."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import wall_qt_menu as m  # noqa: E402

SRC = (Path(__file__).resolve().parents[1] / "lib" / "wall_qt_menu.py").read_text()


def test_idle_default_and_kill():
    assert m.close_idle_s({}) == 30.0
    assert m.close_idle_s({"HOUSE_WALL_QT_MENU_IDLE_S": "0"}) == 0.0
    assert m.close_idle_s({"HOUSE_WALL_QT_MENU_IDLE_S": "x"}) == 30.0


def test_idle_closes_only_when_unused():
    assert m.idle_should_close("main", 31, 30, False, False)
    assert not m.idle_should_close("main", 29, 30, False, False)
    assert not m.idle_should_close("main", 99, 0, False, False)       # switched off
    assert not m.idle_should_close("main", 99, 30, False, True)       # pointer on it
    assert not m.idle_should_close("main", 99, 30, True, False)       # a field is up
    assert not m.idle_should_close("confirm", 99, 30, False, False)   # an ask is up
    assert not m.idle_should_close("secret", 99, 30, False, False)    # the password page


def test_panel_has_close_row_escape_and_idle_check():
    assert "Close menu" in SRC and "QShortcut" in SRC and "_idle_check" in SRC
