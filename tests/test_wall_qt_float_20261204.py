"""Her window and the opened menu float above other windows on the background glass (2026-12-04, his words: 'press menu
should front everything' / 'her window ... fronts everything always'). HOUSE_WALL_QT_FLOAT, on in the kit's defaults, kill 0.
The real window-manager proof is scripts/wall-qt-float-drive.py (xfwm4) and the record test's row."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "lib"


def test_float_needs_the_background_glass_and_has_a_kill(monkeypatch):
    import wall_qt_glass as G
    monkeypatch.setenv("HOUSE_WALL_QT_BACKGROUND", "0")
    monkeypatch.delenv("HOUSE_WALL_QT_FLOAT", raising=False)
    assert G.float_on() is False                                   # the fullscreen glass keeps her window a child
    monkeypatch.delenv("HOUSE_WALL_QT_BACKGROUND", raising=False)
    assert G.float_on() is True
    monkeypatch.setenv("HOUSE_WALL_QT_FLOAT", "0")
    assert G.float_on() is False


def test_her_window_and_the_menu_are_made_top_level_only_when_floating():
    black = (LIB / "wall_qt_black.py").read_text(encoding="utf-8")
    menu = (LIB / "wall_qt_menu.py").read_text(encoding="utf-8")
    glass = (LIB / "wall_qt_glass.py").read_text(encoding="utf-8")
    assert "super().__init__(None if self.floating else win)" in black
    assert "QWidget(None if self.floating else win)" in menu
    assert "WindowStaysOnTopHint" in glass and "WindowDoesNotAcceptFocus" in glass
    assert "self.mapToGlobal(pt) if self.floating else self.mapToParent(pt)" in black   # the drag runs in screen coordinates


def test_the_menu_takes_the_keyboard_only_for_a_typed_field():
    menu = (LIB / "wall_qt_menu.py").read_text(encoding="utf-8")
    assert "wall_qt_glass.make_float(self.panel, focus=bool(on))" in menu


def test_float_is_on_in_the_shipped_defaults_with_its_row():
    d = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text(encoding="utf-8"))
    assert d["env"]["HOUSE_WALL_QT_FLOAT"] == "1"
    assert "HOUSE_WALL_QT_FLOAT" in (ROOT / "config/crissa-public-templates/crissa/docs/CONFIGURATION.md").read_text(encoding="utf-8")
