"""Face only sits against her page (12-19, his words: 'her frame stayed lower right. Should attach to right end.').
The glass is built offscreen; the window-tree read is a stand-in (no screen, no port, no xwininfo)."""
import json
import os
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
if os.environ.get("WALL_QT_PYSIDE_PATH"):
    sys.path.insert(0, os.environ["WALL_QT_PYSIDE_PATH"])
pytest.importorskip("PySide6", reason="PySide6 is not installed: the Qt glass tests are skipped")

import wall_qt_glass as G  # noqa: E402

PAGE = 900          # the page's left edge on a 1280 x 720 glass


def _host(monkeypatch, tmp_path):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("HOUSE_WALL_QT_BLACK_MODES", "1")
    monkeypatch.setenv("HOUSE_WALL_QT_BACKGROUND", "1")
    monkeypatch.setenv("HOUSE_WALL_QT_CLOSE_FADE_MS", "0")
    monkeypatch.delenv("HOUSE_WALL_QT_FACE_DOC_EDGE", raising=False)
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QApplication, QWidget
    QApplication.instance() or QApplication([])
    import wall_qt_black as B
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
    win.resize(1280, 720)
    win.show()
    ui = Ui()
    log = []
    host = B.BlackHost(win, ui, St(), log.append, None)
    host.pref = lambda: {}
    ui.black = host
    B.save_pos(1000, 400, bottom=700)           # her kept Face only place: lower right
    host.press("face")
    return B, win, host, log


def _kept(tmp_path):
    return json.loads((tmp_path / "p.json").read_text())


def _lower(p):
    return p.y() + p.height()


def test_page_appears_right_edge_on_page_lower_edge_kept(monkeypatch, tmp_path):
    B, win, host, log = _host(monkeypatch, tmp_path)
    p = host.panel
    assert p.slot == "face"
    low = _lower(p)
    assert host._face_edge_tick(read=(PAGE, "window")) == "started"
    assert p.x() + p.width() == PAGE and _lower(p) == low
    assert p.keys_right() is True and p.slot == "face"
    assert host._face_ride is True


def test_page_moves_she_follows(monkeypatch, tmp_path):
    B, win, host, log = _host(monkeypatch, tmp_path)
    p = host.panel
    host._face_edge_tick(read=(PAGE, "window"))
    low = _lower(p)
    assert host._face_edge_tick(read=(PAGE - 120, "window")) == "followed"
    assert p.x() + p.width() == PAGE - 120 and _lower(p) == low
    assert host._face_edge_tick(read=(PAGE - 120, "window")) == "riding"


def test_page_closes_back_at_the_kept_place_and_file_unchanged(monkeypatch, tmp_path):
    B, win, host, log = _host(monkeypatch, tmp_path)
    p = host.panel
    before = (p.x(), p.y())
    saved = _kept(tmp_path)
    host._face_edge_tick(read=(PAGE, "window"))
    assert (p.x(), p.y()) != before
    assert host._face_edge_tick(read=(2000, "formula")) == "miss"      # one slow read does not end it
    assert host._face_ride is True
    assert host._face_edge_tick(read=(2000, "formula")) == "ended"
    assert (p.x(), p.y()) == before and p.right is None and p.keys_right() is False
    assert _kept(tmp_path) == saved


def test_a_drag_during_the_ride_stays_until_close_and_is_not_saved(monkeypatch, tmp_path):
    B, win, host, log = _host(monkeypatch, tmp_path)
    p = host.panel
    before = (p.x(), p.y())
    saved = _kept(tmp_path)
    host._face_edge_tick(read=(PAGE, "window"))
    p.move(300, 200)                       # he drags her
    p.take_anchor()
    assert p.right_by_hand is True and p.right == (300 + p.width(), 200 + p.height())
    assert _kept(tmp_path) == saved
    host._face_edge_tick(read=(PAGE - 50, "window"))    # the page moves: she stays where he put her
    assert (p.x(), p.y()) == (300, 200)
    host._face_edge_tick(read=(0, "formula"))
    host._face_edge_tick(read=(0, "formula"))
    assert (p.x(), p.y()) == before and _kept(tmp_path) == saved


def test_max_size_and_full_colour_ride_too(monkeypatch, tmp_path):
    B, win, host, log = _host(monkeypatch, tmp_path)
    p = host.panel
    host.fill = True
    pos = (p.x(), p.y())
    assert host._face_edge_tick(read=(PAGE, "window")) != "off" and host._face_ride is True   # MAX size rides (his 12-29)
    assert p.x() + p.width() == PAGE and pos is not None
    host._face_ride_end()
    host.fill, host.full = False, True                      # FULL is a look, not a size: it rides like the other looks
    assert host._face_edge_tick(read=(PAGE, "window")) != "off" and host._face_ride is True
    assert p.x() + p.width() == PAGE


def test_a_ride_goes_on_when_fill_comes_on(monkeypatch, tmp_path):
    B, win, host, log = _host(monkeypatch, tmp_path)
    p = host.panel
    host._face_edge_tick(read=(PAGE, "window"))
    host.fill = True
    assert host._face_edge_tick(read=(PAGE, "window")) != "off"
    assert host._face_ride is True and p.right is not None and p.x() + p.width() == PAGE


def test_switch_zero_is_todays_behaviour(monkeypatch, tmp_path):
    B, win, host, log = _host(monkeypatch, tmp_path)
    monkeypatch.setenv("HOUSE_WALL_QT_FACE_DOC_EDGE", "0")
    assert B.face_doc_edge_on() is False
    p = host.panel
    pos = (p.x(), p.y())
    assert host._face_edge_tick(read=(PAGE, "window")) == "off"
    assert (p.x(), p.y()) == pos and p.right is None and p.keys_right() is False
    monkeypatch.delenv("HOUSE_WALL_QT_FACE_DOC_EDGE")
    assert B.face_doc_edge_on() is True


def test_never_pushed_off_the_screen(monkeypatch, tmp_path):
    B, win, host, log = _host(monkeypatch, tmp_path)
    p = host.panel
    host._face_edge_tick(read=(10, "window"))          # a page at the far left: she is clamped inside
    assert p.x() >= 0 and p.y() >= 0 and p.x() + p.width() <= win.width()


def test_pop_slot_is_unchanged(monkeypatch, tmp_path):
    B, win, host, log = _host(monkeypatch, tmp_path)
    p = host.panel
    host._face_edge_tick(read=(PAGE, "window"))
    host.set_state("home")                              # a state change forgets the ride
    assert host._face_ride is False and p.right is None
    host._uniform_open("pop")
    assert p.slot == "pop" and host._face_edge_tick(read=(PAGE, "window")) == "off"
    assert p.keys_right() is True and p.right is not None


def test_stacked_above_the_page_like_pop(monkeypatch, tmp_path):
    B, win, host, log = _host(monkeypatch, tmp_path)
    host._face_edge_tick(read=(PAGE, "window"))
    tree = '  0xe0003d "Genesis": ("127.0.0.1__letter" "Crissa")  1042x1348+0+0  +900+0'
    def run(a):
        return tree if a[0] == "xwininfo" else "_NET_CLIENT_LIST_STACKING(WINDOW): window id # 0x1, 0xe0003d"
    calls = []
    host.panel.winId = lambda: 0x1
    assert host._on_top_tick(run=run, restack=lambda *a: calls.append(a)) == "raised"
    host._face_ride = False
    assert host._on_top_tick(run=run, restack=lambda *a: calls.append(a)) == "off"


def test_the_gui_thread_never_waits_for_the_read(monkeypatch, tmp_path):
    import time
    B, win, host, log = _host(monkeypatch, tmp_path)
    monkeypatch.setattr(B, "doc_left_edge", lambda W, H, run=None: (time.sleep(0.5), (PAGE, "window"))[1])
    t0 = time.perf_counter()
    assert host._face_edge_tick() == "waiting"
    assert time.perf_counter() - t0 < 0.05
    for _ in range(100):
        time.sleep(0.02)
        if host._face_edge_tick() == "started":
            break
    assert host._face_ride is True
