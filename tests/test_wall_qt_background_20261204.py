"""The background glass (2026-12-04, his words: clicking the desktop must not front the glass; her window just moves).

HOUSE_WALL_QT_BACKGROUND=1 with the --wallpaper start: an X11 desktop-type glass that takes clicks everywhere, is never
fullscreen, has no upper-edge bump and no 'Full screen' row. OFF unless the switch is 1: the fullscreen glass is unchanged.
The real window-manager proof (stacking unchanged after real clicks) is the record test's row, not this file.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VIEW = {"ok": True, "composer": {"url": "https://x.example/", "label": "Store"},
        "panel": {"url": "http://127.0.0.1:8097/", "label": "Control Panel"}}


def test_the_switch_is_off_unless_set(monkeypatch):
    import wall_backend as B
    import wall_qt_glass as G
    monkeypatch.delenv("HOUSE_WALL_QT_BACKGROUND", raising=False)
    assert G.background_on() is False and B.background_glass() is False
    monkeypatch.setenv("HOUSE_WALL_QT_BACKGROUND", "1")
    assert G.background_on() is True and B.background_glass() is True


def test_the_full_screen_row_is_gone_only_when_background(monkeypatch):
    import wall_qt_menu as m
    monkeypatch.delenv("HOUSE_WALL_QT_BACKGROUND", raising=False)
    assert "fullscreen" in [r[2] for r in m.rows_for(VIEW, fullscreen=False, display=None)]
    monkeypatch.setenv("HOUSE_WALL_QT_BACKGROUND", "1")
    assert "fullscreen" not in [r[2] for r in m.rows_for(VIEW, fullscreen=False, display=None)]


def test_the_upper_edge_bump_is_off_when_background(monkeypatch):
    import wall_qt_top as top
    logs = []
    monkeypatch.setenv("HOUSE_WALL_QT_BACKGROUND", "1")
    assert top.attach(object(), logs.append) is None


def test_the_desktop_glass_takes_clicks_and_keeps_its_pin():
    back = (ROOT / "lib" / "wall_backend.py").read_text(encoding="utf-8")
    assert "if not background_glass():" in back          # no click-through mask on the background glass
    assert "self._pin_prepared = False        # the window is made again" in back   # set_focusable re-pins
