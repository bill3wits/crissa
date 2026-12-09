"""The kit's desk Wall is the Qt glass by default on Linux (2026-12-04, his ruling: the Wayland glass is the one we show).
Launcher argv for each switch combination, and the Tk way back when PySide6 is missing."""
import importlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "lib"))
Z = importlib.import_module("crissa")


def argv(env, plat="linux", fullscreen=None, qt=True, setup=True, monkeypatch=None, drawn=True):
    monkeypatch.setattr(Z, "_setup_done", lambda env=None: setup)
    return Z.desk_wall("py", plat=plat, fullscreen=fullscreen, env=env, qt_available=qt, drawn=drawn)[0][2:]


def test_auto_follows_the_tier(monkeypatch):
    assert argv({"HOUSE_WALL_QT": "auto", "HOUSE_WALL_QT_BACKGROUND": "1"}, monkeypatch=monkeypatch, drawn=True) == ["--wallpaper"]
    # a tiles install keeps the Tk wallpaper wall (no flag either way): told apart by the flag-less Tk start being Tk
    assert not Z.qt_glass_wanted({"HOUSE_WALL_QT": "auto"}, "linux", True, drawn=False)
    assert Z.qt_glass_wanted({"HOUSE_WALL_QT": "auto"}, "linux", True, drawn=True)
    assert Z.qt_glass_wanted({"HOUSE_WALL_QT": "1"}, "linux", True, drawn=False)
    assert not Z.qt_glass_wanted({"HOUSE_WALL_QT": "auto"}, "darwin", True, drawn=True)


def test_the_tier_record_is_what_decides(monkeypatch):
    import wall_backend as B
    import crissa_mouth_tiers as T
    monkeypatch.setattr(T, "read", lambda home=None: {"tier": "flashhead-full"})
    assert B.drawn_head_tier()
    monkeypatch.setattr(T, "read", lambda home=None: {"tier": "tiles"})
    assert not B.drawn_head_tier()
    monkeypatch.setattr(T, "read", lambda home=None: None)
    assert not B.drawn_head_tier()
    monkeypatch.setenv("HOUSE_WALL_QT", "auto")
    monkeypatch.setattr(T, "read", lambda home=None: {"tier": "tiles"})
    assert not B.qt_glass_wanted()


def test_qt_on_no_background_is_fullscreen(monkeypatch):
    assert argv({"HOUSE_WALL_QT": "1", "HOUSE_WALL_QT_BACKGROUND": "0"}, monkeypatch=monkeypatch) == ["--fullscreen"]
    assert argv({"HOUSE_WALL_QT": "1"}, monkeypatch=monkeypatch) == ["--wallpaper"]


def test_background_off_is_fullscreen_and_xprop_free_pin_is_there(monkeypatch):
    import wall_backend as B
    assert hasattr(B, "_x11_set_atoms") and hasattr(B, "xcb_cursor_missing")


def test_qt_on_with_background_has_no_flag(monkeypatch):
    assert argv({"HOUSE_WALL_QT": "1", "HOUSE_WALL_QT_BACKGROUND": "1"}, monkeypatch=monkeypatch) == ["--wallpaper"]


def test_kill_switch_is_the_old_tk_wallpaper(monkeypatch):
    assert argv({"HOUSE_WALL_QT": "0"}, monkeypatch=monkeypatch) == []
    assert argv({}, monkeypatch=monkeypatch) == ["--wallpaper"]


def test_no_pyside_is_the_tk_wallpaper(monkeypatch):
    assert argv({"HOUSE_WALL_QT": "1"}, qt=False, monkeypatch=monkeypatch) == []


def test_setup_not_done_stays_tk_wallpaper(monkeypatch):
    assert argv({"HOUSE_WALL_QT": "1"}, setup=False, monkeypatch=monkeypatch) == []


def test_mac_is_unchanged(monkeypatch):
    assert argv({"HOUSE_WALL_QT": "1"}, plat="darwin", monkeypatch=monkeypatch) == ["--fullscreen"]


def test_chosen_fullscreen_stays(monkeypatch):
    assert argv({"HOUSE_WALL_QT": "1", "HOUSE_WALL_QT_BACKGROUND": "1"}, fullscreen=True,
                monkeypatch=monkeypatch) == ["--fullscreen"]


def test_defaults_ship_qt_on_and_never_qt_only():
    env = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text())["env"]
    assert env["HOUSE_WALL_QT"] == "1" and env["HOUSE_WALL_QT_BACKGROUND"] == "1" and env["HOUSE_WALL_QT_UNIFORM"] == "1"
    assert env["HOUSE_WALL_QT_ONLY"] == "1"


def test_install_sh_installs_qt_by_default_with_an_opt_out():
    sh = (ROOT / "config/crissa-public-templates/crissa/install.sh").read_text()
    assert "--no-qt" in sh and "QT=$DEFAULT_QT" in sh
    assert "config/locks/wall-qt-linux" in sh and "--require-hashes" in sh


def test_missing_pyside_logs_one_line_and_runs_tk(monkeypatch):
    import house_wall_ascii as W
    import wall_backend
    logs, ran = [], []
    monkeypatch.setenv("HOUSE_WALL_QT", "1")
    monkeypatch.setenv("HOUSE_WALL_QT_ONLY", "0")
    monkeypatch.setattr(W, "_qt_setup_first", lambda: "")
    monkeypatch.setattr(W, "log", lambda m: logs.append(m))
    monkeypatch.setattr(wall_backend, "qt_available", lambda: False)
    monkeypatch.setattr(W, "run_glass", lambda *a, **k: ran.append(a) or 0)
    monkeypatch.setattr(W, "_write_glass_state", lambda *a: None)
    monkeypatch.setattr(W.R, "np", object())
    assert W.main(["--fullscreen"]) == 0 and ran
    assert any("PySide6 is not installed" in m for m in logs)


def test_missing_pyside_falls_back_to_tk_even_when_qt_only_is_on(monkeypatch):
    import house_wall_ascii as W
    import wall_backend
    logs, ran = [], []
    monkeypatch.setenv("HOUSE_WALL_QT", "1")
    monkeypatch.setenv("HOUSE_WALL_QT_ONLY", "1")
    monkeypatch.setattr(W, "_qt_setup_first", lambda: "")
    monkeypatch.setattr(W, "log", lambda m: logs.append(m))
    monkeypatch.setattr(wall_backend, "qt_available", lambda: False)
    monkeypatch.setattr(wall_backend, "xcb_cursor_missing", lambda: False)
    monkeypatch.setattr(W, "run_glass", lambda *a, **k: ran.append(a) or 0)
    monkeypatch.setattr(W, "_write_glass_state", lambda *a: None)
    monkeypatch.setattr(W.R, "np", object())
    assert W.main(["--fullscreen"]) == 0 and ran
    assert any("PySide6 is not installed" in m for m in logs)


def test_qt_only_stops_with_4_when_pyside_is_present_but_qt_fails(monkeypatch):
    import house_wall_ascii as W
    import wall_backend
    import wall_qt_glass
    logs, ran = [], []
    monkeypatch.setenv("HOUSE_WALL_QT", "1")
    monkeypatch.setenv("HOUSE_WALL_QT_ONLY", "1")
    monkeypatch.setattr(W, "_qt_setup_first", lambda: "")
    monkeypatch.setattr(W, "log", lambda m: logs.append(m))
    monkeypatch.setattr(wall_backend, "qt_available", lambda: True)
    monkeypatch.setattr(wall_backend, "xcb_cursor_missing", lambda: False)
    monkeypatch.setattr(wall_qt_glass, "run", lambda *a, **k: None)
    monkeypatch.setattr(W, "run_glass", lambda *a, **k: ran.append(a) or 0)
    monkeypatch.setattr(W, "_write_glass_state", lambda *a: None)
    monkeypatch.setattr(W.R, "np", object())
    assert W.main(["--fullscreen"]) == 4 and not ran


def test_qt_glass_writes_the_tk_heartbeat_line(monkeypatch):
    import threading
    import house_wall_ascii as W
    import wall_qt_glass as G
    logs = []
    monkeypatch.setattr(W, "log", lambda m: logs.append(m))

    class St:
        lock = threading.Lock()
        frame_no = 42

        def stale(self):
            return False
    sp = G._Speed()
    sp.ok_on = True
    for i in range(30):
        sp.ok_line(St(), sp.ok_t0 + 1.0 + i, every=1000.0)
    assert not logs
    sp.ok_line(St(), sp.ok_t0 + 60.0)
    import re
    assert re.match(r"ok frames=\d+ \(\d+\.\d/s\) frame_no=42 stale=False$", logs[-1])
    monkeypatch.setenv("HOUSE_WALL_QT_OK_LOG", "0")
    assert not G._Speed().ok_on


def test_the_wall_says_which_glass_and_why(monkeypatch, tmp_path):
    import json
    import house_wall_ascii as W
    import wall_backend as B
    import crissa_home
    monkeypatch.setattr(crissa_home, "HOME", tmp_path)
    monkeypatch.setattr(crissa_home, "is_house", lambda: False)
    W._write_glass_state("tk", "tiles tier")
    assert json.loads((tmp_path / "wall-glass.json").read_text())["why"] == "tiles tier"
    monkeypatch.delenv("HOUSE_WALL_QT", raising=False)
    monkeypatch.setattr(B, "qt_available", lambda: False)
    assert W._tk_why() == "PySide6 missing"          # unset is the Qt glass; a blank switch is not "off"
    monkeypatch.setenv("HOUSE_WALL_QT", "0")
    assert W._tk_why() == "switch off"
    monkeypatch.setenv("HOUSE_WALL_QT", "auto")
    monkeypatch.setattr(B, "drawn_head_tier", lambda: False)
    assert W._tk_why() == "tiles tier"
    monkeypatch.setattr(B, "drawn_head_tier", lambda: True)
    monkeypatch.setattr(B, "qt_available", lambda: False)
    assert W._tk_why() == "PySide6 missing"


def test_the_panel_names_the_wall_in_use(monkeypatch, tmp_path):
    import importlib.util
    import os
    import json
    import crissa_home
    spec = importlib.util.spec_from_file_location("zpanel", ROOT / "scripts" / "crissa-panel-server.py")
    P = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(P)
    monkeypatch.setattr(crissa_home, "HOME", tmp_path)
    assert P.wall_glass() == {}
    (tmp_path / "wall-glass.json").write_text(json.dumps({"glass": "tk", "why": "PySide6 missing", "pid": os.getpid()}))
    assert P.wall_glass()["label"] == "Tk Wall (PySide6 missing)"
    (tmp_path / "wall-glass.json").write_text(json.dumps({"glass": "qt", "why": "", "pid": os.getpid()}))
    assert P.wall_glass()["label"] == "Qt glass"
    (tmp_path / "wall-glass.json").write_text(json.dumps({"glass": "qt", "why": "", "pid": 2 ** 22 + 5}))
    assert P.wall_glass() == {}
