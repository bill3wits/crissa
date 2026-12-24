"""16 Dec, his words (screenshot): her face window has square corners and closes at once; he remembers rounded corners and a
slow close. HOUSE_WALL_QT_ROUND_WINDOW (default 1, radius HOUSE_WALL_QT_ROUND_PX) and HOUSE_WALL_QT_CLOSE_FADE_MS (250; 0 = off)."""
import os
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
if os.environ.get("WALL_QT_PYSIDE_PATH"):
    sys.path.insert(0, os.environ["WALL_QT_PYSIDE_PATH"])

import wall_qt_black as B  # noqa: E402

SHOTS = Path(os.environ.get("ROUND_WINDOW_SHOTS", "/tmp/claude-1000/s/216432272724/scratchpad/round-window"))


def test_radius_math():
    assert B.round_radius(1080) == 14
    assert B.round_radius(2160) == 28                        # scales with the glass
    assert B.round_radius(540) == 7
    assert B.round_radius(1080, win_h=20) == 5               # never more than a quarter of the window
    assert B.round_radius(1080, env={"HOUSE_WALL_QT_ROUND_PX": "20"}) == 20
    assert B.round_radius(1080, env={"HOUSE_WALL_QT_ROUND_PX": "0"}) == 0
    assert B.round_radius(1080, env={"HOUSE_WALL_QT_ROUND_PX": "junk"}) == 14


def test_corner_rows_are_a_quarter_circle():
    rows = B.corner_mask_rows(400, 300, 14)
    assert len(rows) == 14 and rows[0] > rows[-1] >= 0 and rows == sorted(rows, reverse=True)
    assert rows[0] <= 14 and rows[0] >= 8
    assert B.corner_mask_rows(400, 300, 0) == []
    assert len(B.corner_mask_rows(10, 10, 14)) == 5          # a tiny window stays inside itself


def test_switches():
    assert B.round_window_on({}) is True
    assert B.round_window_on({"HOUSE_WALL_QT_ROUND_WINDOW": "0"}) is False
    assert B.close_fade_ms({}) == 250 and B.open_fade_ms({}) == 150
    assert B.close_fade_ms({"HOUSE_WALL_QT_CLOSE_FADE_MS": "0"}) == 0
    assert B.open_fade_ms({"HOUSE_WALL_QT_CLOSE_FADE_MS": "0"}) == 0
    assert B.close_fade_ms({"HOUSE_WALL_QT_CLOSE_FADE_MS": "x"}) == 250


def test_fade_schedule_fake_clock():
    f = B.fade_opacity
    assert f(1.0, 0.0, 10.0, 250, 10.0) == 1.0
    assert abs(f(1.0, 0.0, 10.0, 250, 10.125) - 0.5) < 1e-9
    assert f(1.0, 0.0, 10.0, 250, 10.25) == 0.0
    assert f(1.0, 0.0, 10.0, 250, 99.0) == 0.0               # past the end stays at the end
    assert f(0.0, 1.0, 10.0, 150, 9.0) == 0.0                # before the start stays at the start
    assert f(1.0, 0.0, 10.0, 0, 10.0) == 0.0                 # 0 ms = at once


def _host(monkeypatch, tmp_path, **env):
    pytest.importorskip("PySide6")
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("HOUSE_WALL_QT_BLACK_MODES", "1")
    monkeypatch.setenv("HOUSE_WALL_QT_BACKGROUND", "1")
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QApplication, QWidget
    app = QApplication.instance() or QApplication([])
    import wall_qt_glass as G
    monkeypatch.setattr(B, "panel_pos_path", lambda: tmp_path / "p.json")

    class Win(QWidget):
        LAYER_ORDER = ("bg", "hud", "ft", "chrome")
        layers = {"ft": (QImage(300, 170, QImage.Format.Format_RGBA8888), 0, 0)}
        _tile_active = False

    class St:
        frame_event = threading.Event()

    class Ui(G.Corner):
        def run_click(self, st, name, pref=None):
            pass

    win = Win()
    win.resize(1920, 1080)
    win.show()
    ui = Ui()
    host = B.BlackHost(win, ui, St(), lambda *_a: None, None)
    host.pref = lambda: {}
    ui.black = host
    return app, win, ui, host


class Clock:
    t = 100.0

    def __call__(self):
        return self.t


def test_mask_is_set_once_per_size_and_round(monkeypatch, tmp_path):
    app, win, ui, host = _host(monkeypatch, tmp_path)
    p = host.panel
    assert p.floating
    p.resize(500, 300)
    p.show()
    assert p.mask().boundingRect().width() == 500
    from PySide6.QtCore import QPoint
    assert not p.mask().contains(QPoint(0, 0))
    assert p.mask().contains(QPoint(250, 150)) and p.mask().contains(QPoint(14, 14))
    assert not p.mask().contains(QPoint(499, 299)) and not p.mask().contains(QPoint(0, 299))
    n = {"c": 0}
    real = p.setMask
    p.setMask = lambda r: (n.__setitem__("c", n["c"] + 1), real(r))
    p._apply_mask()
    p._apply_mask()
    assert n["c"] == 0                                       # same size: nothing set again
    p.resize(520, 300)
    assert n["c"] == 1


def test_switch_off_is_square_and_instant(monkeypatch, tmp_path):
    app, win, ui, host = _host(monkeypatch, tmp_path, HOUSE_WALL_QT_ROUND_WINDOW="0", HOUSE_WALL_QT_CLOSE_FADE_MS="0")
    p = host.panel
    p.resize(500, 300)
    assert p.mask().isEmpty()
    host.press("face")
    assert p.isVisible()
    host.panel_press("wall_off")
    assert not p.isVisible() and p.windowOpacity() == 1.0    # gone at once, as today


def test_close_fades_then_hides_and_reopen_fades_in(monkeypatch, tmp_path):
    app, win, ui, host = _host(monkeypatch, tmp_path)
    p = host.panel
    p.clock = Clock()
    host.press("face")
    p.clock.t = 200.0
    p._finish_fade()                                         # the open fade is done
    assert p.isVisible() and p.windowOpacity() == 1.0
    host.panel_press("wall_off")                             # her window closes
    assert p.isVisible() and p._fade is not None             # not at once
    p.clock.t += 0.125
    p._fade_step()
    assert 0.4 < p.windowOpacity() < 0.6
    p.clock.t += 0.2
    p._fade_step()
    assert not p.isVisible() and p.windowOpacity() == 1.0    # hidden, opacity reset for the next open
    host.press("face")
    assert p.isVisible() and p.windowOpacity() == 0.0 and p._fade[3] == 150


def test_a_second_request_during_a_fade_completes_it_at_once(monkeypatch, tmp_path):
    app, win, ui, host = _host(monkeypatch, tmp_path)
    p = host.panel
    p.clock = Clock()
    host.press("face")
    p._finish_fade()
    p.hide_soft()
    assert p._fade is not None
    p.hide()                                                 # the Render full-screen hide: at once
    assert not p.isVisible() and p._fade is None and p.windowOpacity() == 1.0
    p.show_soft()
    p.hide_soft()                                            # a close during the open fade: that fade completes, close begins
    assert p.windowOpacity() == 1.0 and p._fade is not None and p._fade[4] is True


def test_picture_of_the_window_shape(monkeypatch, tmp_path):
    """The real Panel's own paint, cut by its mask, over a grey desktop: for the foreman's look (a filter, not a pass)."""
    app, win, ui, host = _host(monkeypatch, tmp_path)
    from PySide6.QtGui import QColor, QImage, QPainter, QRegion
    p = host.panel
    SHOTS.mkdir(parents=True, exist_ok=True)
    for name, env in (("on", {}), ("off", {"HOUSE_WALL_QT_ROUND_WINDOW": "0"})):
        for k, v in env.items():
            monkeypatch.setenv(k, v)
        p._mask_for = None
        p.resize(570, 320)
        p._apply_mask()
        pix = p.grab()
        img = QImage(570 + 40, 320 + 40, QImage.Format.Format_ARGB32)
        img.fill(QColor("#7a8794"))
        pa = QPainter(img)
        pa.setClipRegion(p.mask().translated(20, 20) if not p.mask().isEmpty() else QRegion(20, 20, 570, 320))
        pa.drawPixmap(20, 20, pix)
        pa.end()
        img.save(str(SHOTS / ("window-shape-1080p-round-%s.png" % name)))
        assert (SHOTS / ("window-shape-1080p-round-%s.png" % name)).exists()
    monkeypatch.delenv("HOUSE_WALL_QT_ROUND_WINDOW", raising=False)
