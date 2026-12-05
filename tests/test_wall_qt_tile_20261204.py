"""The Wall chip on the Qt glass makes her render one small window (2026-12-04). Default OFF: HOUSE_WALL_QT_TILE_MODE=1."""
import os
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
if os.environ.get("WALL_QT_PYSIDE_PATH"):                      # a PySide6 that is not in this Python (optional)
    sys.path.insert(0, os.environ["WALL_QT_PYSIDE_PATH"])
pytest.importorskip("PySide6", reason="PySide6 is not installed (install.sh --no-qt): the Qt glass tests are skipped")

import wall_qt_glass as G
import wall_qt_tile as T


def test_default_is_off_and_one_switch_turns_it_on(monkeypatch):
    monkeypatch.delenv("HOUSE_WALL_QT_TILE_MODE", raising=False)
    assert not G.tile_mode_on()
    monkeypatch.setenv("HOUSE_WALL_QT_TILE_MODE", "1")
    assert G.tile_mode_on()
    monkeypatch.setenv("HOUSE_WALL_QT_TILE_MODE", "0")
    assert not G.tile_mode_on()


def test_strip_has_blur_ftroom_size_and_wall():
    names = [k[0] for k in T.strip_keys({})]
    assert names == ["blur", "ft_mode", "ft_size_lo", "ft_size_hi", "wall_off"]
    labels = {k[0]: k[1] for k in T.strip_keys({"ft_fade": True, "ft_mode": "room"})}
    assert labels["blur"] == "FADE" and labels["ft_mode"] == "ROOM"


def test_strip_keys_tile_the_width_and_hit_test():
    lay = T.strip_layout({}, 500)
    assert lay[0][3] == 0 and lay[-1][4] == 500
    for a, b in zip(lay, lay[1:]):
        assert a[4] == b[3]
    assert T.hit_key(lay, 499) == "wall_off" and T.hit_key(lay, 1) == "blur"
    assert T.hit_key(lay, 600) is None


def test_no_close_hint_and_frameless():
    spec = T.window_flags_spec()
    assert spec["close_hint"] is False and spec["frameless"] is True and spec["ontop"] is False


def test_geometry_is_remembered(tmp_path):
    f = tmp_path / "g.json"
    assert T.load_geo(f) is None
    T.save_geo(120, 340, f)
    assert T.load_geo(f) == (120, 340)


def test_the_wall_chip_toggles_tile_only_when_on(monkeypatch):
    calls = []

    class Tile:
        def toggle(self):
            calls.append("toggle")

    ui = G.Corner()
    ui.tile = Tile()
    monkeypatch.setenv("HOUSE_WALL_QT_TILE_MODE", "1")
    ui.run_click(None, "wall_off", {})
    assert calls == ["toggle"] and ui.wallpaper is True
    monkeypatch.delenv("HOUSE_WALL_QT_TILE_MODE")
    ui.run_click(None, "wall_off", {})
    assert calls == ["toggle"] and ui.wallpaper is False        # 12-02 behaviour


def _qt_host(monkeypatch, tmp_path):
    pytest.importorskip("PySide6")
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QApplication, QWidget
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(T, "geo_path", lambda: tmp_path / "g.json")

    class Win(QWidget):
        layers = {"ft": (QImage(300, 170, QImage.Format.Format_RGBA8888), 0, 0)}
        _tile_active = False

    class St:
        frame_event = threading.Event()

    class Ui:
        which = "ft"
        wallpaper = True
        clicks = []

        def run_click(self, st, name, pref=None):
            self.clicks.append(name)

    log = []
    win = Win()
    win.show()
    host = T.TileHost(win, Ui(), St(), log.append)
    host.pref = lambda: {}
    return app, win, host, log


def test_enter_hides_glass_and_leave_restores(monkeypatch, tmp_path):
    app, win, host, log = _qt_host(monkeypatch, tmp_path)
    host.enter()
    assert host.active and win._tile_active and not win.isVisible() and host.tw.isVisible()
    assert host.ui.which is None and host.ui.wallpaper is False
    host.leave()
    assert not host.active and not win._tile_active and win.isVisible() and not host.tw.isVisible()
    assert host.ui.wallpaper is True


def test_a_compositor_close_returns_to_the_home_view(monkeypatch, tmp_path):
    app, win, host, log = _qt_host(monkeypatch, tmp_path)
    host.enter()
    assert host.tw.close() is False                 # the close is ignored...
    assert not host.active and win.isVisible()      # ...and the full view is back


def test_strip_press_runs_the_glass_click(monkeypatch, tmp_path):
    app, win, host, log = _qt_host(monkeypatch, tmp_path)
    host.enter()
    host.tw._layout = T.strip_layout({}, host.tw.width())
    import time
    host.press("blur")
    host.press("ft_mode")
    time.sleep(0.2)
    assert sorted(host.ui.clicks) == ["blur", "ft_mode"]
    host.press("wall_off")
    assert not host.active


def test_the_top_bump_is_off_in_tile_mode():
    import wall_qt_top as top

    class Win:
        _tile_active = True

        def isFullScreen(self):
            return True

    h = top.TopHost.__new__(top.TopHost)
    h.win, h._down = Win(), False
    assert h._apply(0) is False


# ---- one picture of her at a time: the kit's paths hand over to the glass (lib/wall_qt_ctl)

import signal


def _rec(tmp_path, tile=True, pid=4242):
    import wall_qt_ctl as C
    C.register(tile, home=tmp_path, pid=pid)
    return C


def test_ctl_active_only_with_tile_mode_and_a_live_pid(tmp_path):
    C = _rec(tmp_path, tile=True)
    assert C.active(tmp_path, alive=lambda p: True)
    assert not C.active(tmp_path, alive=lambda p: False)
    C.register(False, home=tmp_path, pid=4242)
    assert not C.active(tmp_path, alive=lambda p: True)         # tile mode off: nothing here acts


def test_ctl_sends_the_two_signals(tmp_path, monkeypatch):
    C = _rec(tmp_path)
    monkeypatch.setattr(C, "_pid_alive", lambda p: True)
    got = []
    assert C.send("home", tmp_path, kill=lambda pid, sig: got.append((pid, sig)))
    assert C.send("tile", tmp_path, kill=lambda pid, sig: got.append((pid, sig)))
    assert got == [(4242, signal.SIGUSR1), (4242, signal.SIGUSR2)]
    assert not C.send("bogus", tmp_path)


def _menu(monkeypatch, tmp_path):
    import crissa_menu as M
    import wall_qt_ctl as C
    sent = []
    import crissa_home
    monkeypatch.setattr(crissa_home, "is_house", lambda: False)
    monkeypatch.setattr(C, "active", lambda home=None, alive=None: {"pid": 1, "tile_mode": True})
    monkeypatch.setattr(C, "send", lambda cmd, home=None, kill=None: sent.append(cmd) or True)
    import crissa_window
    monkeypatch.setattr(crissa_window, "close_face", lambda *a, **k: None)
    return M, sent


def test_face_only_on_the_qt_glass_is_tile_mode_not_a_face_window(monkeypatch, tmp_path):
    M, sent = _menu(monkeypatch, tmp_path)
    import crissa_face
    monkeypatch.setattr(crissa_face, "open_window", lambda *a, **k: pytest.fail("a third face opened"))
    out = M.act("face", {}, tmp_path)
    assert out["ok"] and sent == ["tile"]


def test_agent_only_and_open_the_wall_use_the_glass(monkeypatch, tmp_path):
    M, sent = _menu(monkeypatch, tmp_path)
    monkeypatch.setattr(M.crissa_procs if hasattr(M, "crissa_procs") else __import__("crissa_procs"), "request",
                        lambda *a, **k: pytest.fail("a lane was started or stopped"), raising=False)
    assert M.wall_close(tmp_path)["ok"] and M.wall_open(tmp_path)["ok"]
    assert sent == ["tile", "home"]
    assert M.wall_state(tmp_path)["present"] is True


def test_her_face_window_hands_over_to_the_glass(monkeypatch, tmp_path):
    import crissa_face as F
    import wall_qt_ctl as C
    sent = []
    monkeypatch.setattr(C, "send", lambda cmd, home=None, kill=None: sent.append(cmd) or True)
    monkeypatch.setattr(F, "on", lambda env=None: True)
    import crissa_window
    monkeypatch.setattr(crissa_window, "close_face", lambda *a, **k: None)
    assert F.open_window("http://x", tmp_path) is True and sent == ["tile"]


def test_the_dock_icon_and_desk_wall_know_the_glass(monkeypatch, tmp_path):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    import wall_qt_ctl as C
    import importlib
    Z = importlib.import_module("crissa")
    monkeypatch.setattr(C, "active", lambda home=None, alive=None: {"pid": 1, "tile_mode": True})
    assert Z.desk_wall_on(tmp_path) is True
    sent = []
    monkeypatch.setattr(C, "send", lambda cmd, home=None, kill=None: sent.append(cmd) or True)
    monkeypatch.setattr(Z, "_player_up", lambda url: True)
    monkeypatch.setattr(Z, "setup_due", lambda url: False)
    import types
    a = types.SimpleNamespace(port_offset=0)
    opened = []
    import crissa_home
    monkeypatch.setattr(crissa_home, "is_house", lambda: False)
    rc = Z.window_cmd(a, show=lambda *x, **k: opened.append(x) or {"ok": True},
                      show_panel=lambda *x, **k: opened.append(x) or {"ok": True})
    assert rc == 0 and sent == ["home"]
    assert not opened



# ---- Back to her desk only where there is a close-up to leave

def test_back_to_her_desk_follows_the_worn_librarys_closeup(monkeypatch, tmp_path):
    import crissa_menu as M
    import crissa_avatar as A
    M._CLOSEUP_SEEN.clear()
    lib = tmp_path / "lib"
    lib.mkdir()
    (lib / "inventory.json").write_text('{"hubs": {"down": "x.png"}}')
    monkeypatch.setattr(A, "pose_dir", lambda *a, **k: ("k", str(lib)))
    monkeypatch.delenv("CRISSA_MENU_DESK", raising=False)
    assert M.desk_view() is None                                  # a desk library: nothing to get out of
    (lib / "inventory.json").write_text('{"hubs": {"down_close_user": "y.png"}}')
    import os, time
    os.utime(lib / "inventory.json", (time.time() + 5, time.time() + 5))
    assert M.desk_view() == {"label": M.LABELS["desk"], "action": "desk"}
    monkeypatch.setenv("CRISSA_MENU_DESK", "0")
    assert M.desk_view() is None                                  # the old kill still removes it


def test_unreadable_library_keeps_the_row(monkeypatch):
    import crissa_menu as M
    import crissa_avatar as A
    M._CLOSEUP_SEEN.clear()
    monkeypatch.setattr(A, "pose_dir", lambda *a, **k: ("k", "/nonexistent"))
    monkeypatch.delenv("CRISSA_MENU_DESK", raising=False)
    assert M.desk_view() is not None


def test_the_installed_desk_library_has_no_closeup():
    import crissa_menu as M, crissa_avatar as A
    p = Path.home() / "crissa-1.0.23/libraries/crissa-desk-v2/inventory.json"
    if not p.exists():
        pytest.skip("no installed kit here")
    text = p.read_text()
    assert not any(m in text for m in M._CLOSEUP_MARKS)
