"""b30, his 12-16 fault: the glass falls 100-180 ms behind while her page is up beside her render. The glass's one pinned core
pair is shared with every other service; the finisher (soften + her render tile) and the screen thread's Qt conversion of the
3440x1440 background (~11 ms a frame) all ran on it. Now the finisher moves to the sibling cores (HOUSE_WALL_QT_SPLIT_FINISH)
and builds the Qt pictures there (HOUSE_WALL_QT_FINISH_QIMAGE); the screen thread only swaps them in."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "lib") not in sys.path:
    sys.path.insert(0, str(ROOT / "lib"))

import paint_cores  # noqa: E402
import wall_qt_glass  # noqa: E402

GLASS = (ROOT / "lib" / "wall_qt_glass.py").read_text(encoding="utf-8")
BACKEND = (ROOT / "lib" / "wall_backend.py").read_text(encoding="utf-8")


def test_both_switches_default_on_and_turn_off():
    assert wall_qt_glass.split_finish_core_on({}) is True
    assert wall_qt_glass.finish_qimage_on({}) is True
    assert wall_qt_glass.split_finish_core_on({"HOUSE_WALL_QT_SPLIT_FINISH": "0"}) is False
    assert wall_qt_glass.finish_qimage_on({"HOUSE_WALL_QT_FINISH_QIMAGE": "0"}) is False


def test_the_finisher_moves_off_the_pinned_pair_even_with_qt_frames_split_off(monkeypatch):
    applied = []
    monkeypatch.setattr(os, "sched_getaffinity", lambda pid: {8, 24})
    monkeypatch.setattr(os, "sched_setaffinity", lambda pid, cpus: applied.append(set(cpus)))
    monkeypatch.setattr(paint_cores, "cool_half_cpus", lambda env=None: {8, 9, 10, 11, 24, 25, 26, 27})
    msg = wall_qt_glass._pin_frames_sibling_core(env={"HOUSE_WALL_QT_SPLIT_FRAMES": "0"}, name="qt-finish", on=True)
    assert msg == "qt-finish: cpus 9 10 11 25 26 27"
    assert applied == [{9, 10, 11, 25, 26, 27}]


def test_qt_frames_keeps_its_own_switch_and_name(monkeypatch):
    monkeypatch.setattr(os, "sched_getaffinity", lambda pid: {8, 24})
    monkeypatch.setattr(os, "sched_setaffinity", lambda pid, cpus: None)
    monkeypatch.setattr(paint_cores, "cool_half_cpus", lambda env=None: {8, 9, 24, 25})
    assert wall_qt_glass._pin_frames_sibling_core(env={"HOUSE_WALL_QT_SPLIT_FRAMES": "0"}) == ""
    assert wall_qt_glass._pin_frames_sibling_core(env={}).startswith("qt-frames: cpus ")


def test_the_finisher_pins_itself_at_its_start_and_logs_it():
    i = GLASS.index("def _finisher() -> None:")
    body = GLASS[i:i + 500]
    assert "if split_finish_core_on():" in body and '_pin_frames_sibling_core(name="qt-finish", on=True)' in body
    assert 'wall.log("[paint-cores] " + got)' in body


def test_the_finisher_builds_the_qt_pictures_and_times_them_apart():
    assert "qimage_on = finish_qimage_on()" in GLASS
    assert 'pkt["bg_q"] = WB.pil_to_qimage_now(pkt["bg"])' in GLASS
    assert 'pkt["ft_q"] = WB.pil_to_qimage_now(pkt["ft"][0])' in GLASS
    assert 'parts["qimage"] = (time.time() - t_end) * 1000.0' in GLASS
    # 'make' keeps its old meaning (film to finished picture), so the speed rows compare with the days before
    assert "SPEED.make((t_end - job[\"t0\"]) * 1000.0, **parts)" in GLASS


def test_the_screen_thread_takes_the_made_pictures_and_falls_back():
    assert 'got_q = pkt.get("bg_q")' in BACKEND
    assert 'self.layers["bg"] = (got_q if got_q is not None else pil_to_qimage(pkt["bg"]), 0, 0)' in BACKEND
    assert 'got_q = pkt.get("ft_q")' in BACKEND
    assert 'self.layers["ft"] = (got_q if got_q is not None else pil_to_qimage(im), int(x), int(y))' in BACKEND
    # bg stays a PIL picture in the packet: bg_patch pastes into last_im["bg"]
    assert 'self.last_im["bg"] = pkt["bg"]' in BACKEND


def _qt():
    path = os.environ.get("WALL_QT_PYSIDE_PATH")
    if path and path not in sys.path:
        sys.path.insert(0, path)
    try:
        from PySide6.QtGui import QGuiApplication  # noqa: F401
    except ImportError:
        pytest.skip("PySide6 not on this path (set WALL_QT_PYSIDE_PATH)")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtGui import QGuiApplication
    return QGuiApplication.instance() or QGuiApplication([])


def test_the_made_qimage_has_the_same_pixels_as_the_screen_threads():
    _qt()
    import threading

    from PIL import Image
    import wall_backend as WB
    rgb = Image.new("RGB", (37, 19), (10, 200, 30))
    rgb.putpixel((5, 7), (255, 0, 128))
    rgba = Image.new("RGBA", (11, 13), (1, 2, 3, 120))
    out = {}

    def made_off_thread():
        out["rgb"] = WB.pil_to_qimage_now(rgb)
        out["rgba"] = WB.pil_to_qimage_now(rgba)
    t = threading.Thread(target=made_off_thread)
    t.start()
    t.join()
    for key, im in (("rgb", rgb), ("rgba", rgba)):
        q = out[key]
        assert (q.width(), q.height()) == im.size
        want = im.convert("RGBA").tobytes("raw", "RGBA")
        got = bytes(q.constBits())[: len(want)] if q.bytesPerLine() == im.width * 4 else None
        assert got == want
