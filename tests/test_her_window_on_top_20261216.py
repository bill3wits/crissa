"""Her small window stays above her page (12-16). Pure stacking logic + the glass's tick on a stand-in host."""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
if os.environ.get("WALL_QT_PYSIDE_PATH"):
    sys.path.insert(0, os.environ["WALL_QT_PYSIDE_PATH"])
pytest.importorskip("PySide6", reason="PySide6 is not installed: the Qt glass tests are skipped")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import wall_qt_black as B

TREE = '''     0xe0003d "Homer's Odyssey, chapter 1": ("127.0.0.1__letter" "Crissa")  1042x1348+25+62  +2329+86
        0xe00003 "Crissa Wall": ("127.0.0.1__wall" "Crissa")  1280x800+25+62  +48+80
        0xe00099 "x": ("127.0.0.1__letter" "Crissa")  10x10+0+0  +0+0
'''


def test_switch_default_on(monkeypatch):
    monkeypatch.delenv("CRISSA_HER_WINDOW_ON_TOP", raising=False)
    assert B.her_on_top_on()
    monkeypatch.setenv("CRISSA_HER_WINDOW_ON_TOP", "0")
    assert not B.her_on_top_on()


def test_page_found_and_helper_ignored():
    assert B.sheet_ids_from_tree(TREE) == [0xE0003D]


def test_stacking_order():
    st = B.ids_from_stacking("_NET_CLIENT_LIST_STACKING(WINDOW): window id # 0x100, 0xe0003d, 0x200")
    assert st == [0x100, 0xE0003D, 0x200]
    assert B.page_over_her([0xE0003D], st, 0x100) == 0xE0003D          # page over her
    assert B.page_over_her([0xE0003D], st, 0x200) is None              # she is already in front
    assert B.page_over_her([0xE0003D], st, 0x999) is None              # not mapped


class _P:
    def __init__(self): self.raised = 0
    def isVisible(self): return True
    def winId(self): return 0x100
    def raise_(self): self.raised += 1


class _H:
    _uni = "pop"
    _on_top_tick = B.BlackHost._on_top_tick
    _top_look = B.BlackHost._top_look
    def __init__(self): self.panel, self.lines = _P(), []
    def log(self, m): self.lines.append(m)


def _run(stack):
    def run(a):
        return TREE if a[0] == "xwininfo" else "_NET_CLIENT_LIST_STACKING(WINDOW): window id # " + stack
    return run


def test_tick_raises_when_page_is_over(monkeypatch):
    monkeypatch.delenv("CRISSA_HER_WINDOW_ON_TOP", raising=False)
    h, calls = _H(), []
    got = h._on_top_tick(run=_run("0x100, 0xe0003d"), restack=lambda *a: calls.append(a))
    assert got == "raised" and h.panel.raised == 1 and calls[0][:2] == (0x100, 0xE0003D)


def test_tick_quiet_when_in_front_or_off(monkeypatch):
    h, calls = _H(), []
    monkeypatch.delenv("CRISSA_HER_WINDOW_ON_TOP", raising=False)
    assert h._on_top_tick(run=_run("0xe0003d, 0x100"), restack=lambda *a: calls.append(a)) == "in front"
    assert not calls and h.panel.raised == 0
    monkeypatch.setenv("CRISSA_HER_WINDOW_ON_TOP", "0")
    assert h._on_top_tick(run=_run("0x100, 0xe0003d"), restack=lambda *a: calls.append(a)) == "off"
    h._uni = None
    monkeypatch.delenv("CRISSA_HER_WINDOW_ON_TOP", raising=False)
    assert h._on_top_tick(run=_run("0x100, 0xe0003d")) == "off"        # only beside a page


def test_tick_never_blocks_the_gui_thread(monkeypatch):
    """No run given: the look goes to a worker; the call itself returns at once with nothing forked on this thread."""
    import subprocess, time
    monkeypatch.delenv("CRISSA_HER_WINDOW_ON_TOP", raising=False)
    def slow(*a, **k):
        time.sleep(0.5)
        return type("R", (), {"stdout": ""})()
    monkeypatch.setattr(subprocess, "run", slow)
    h = _H()
    t0 = time.perf_counter()
    for _ in range(100):
        h._on_top_tick()
    per = (time.perf_counter() - t0) / 100
    assert per < 0.001, per
    print("tick() GUI-thread cost: %.1f us" % (per * 1e6))
    off = time.perf_counter()
    monkeypatch.setenv("CRISSA_HER_WINDOW_ON_TOP", "0")
    for _ in range(100):
        h._on_top_tick()
    print("off: %.1f us" % ((time.perf_counter() - off) / 100 * 1e6))


def test_page_id_is_cached():
    h, n = _H(), []
    def run(a):
        n.append(a[0])
        return TREE if a[0] == "xwininfo" else "_NET_CLIENT_LIST_STACKING(WINDOW): window id # 0x100, 0xe0003d"
    h._top_look(0x100, run); h._top_look(0x100, run)
    assert n.count("xwininfo") == 1 and n.count("xprop") == 2
