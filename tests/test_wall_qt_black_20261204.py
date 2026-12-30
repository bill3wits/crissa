"""HOME / BLACK / FACE on the Qt glass (2026-12-04). On unless HOUSE_WALL_QT_BLACK_MODES=0; tile mode ignored when on."""
import os
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
if os.environ.get("WALL_QT_PYSIDE_PATH"):                      # a PySide6 that is not in this Python (optional)
    sys.path.insert(0, os.environ["WALL_QT_PYSIDE_PATH"])
pytest.importorskip("PySide6", reason="PySide6 is not installed (install.sh --no-qt): the Qt glass tests are skipped")

import wall_qt_glass as G
import wall_qt_menu as MENU


def test_default_off_and_tile_mode_is_ignored_when_on(monkeypatch):
    monkeypatch.delenv("HOUSE_WALL_QT_BLACK_MODES", raising=False)
    assert G.black_modes_on()
    monkeypatch.setenv("HOUSE_WALL_QT_BLACK_MODES", "0")
    assert not G.black_modes_on()
    monkeypatch.setenv("HOUSE_WALL_QT_BLACK_MODES", "1")
    monkeypatch.setenv("HOUSE_WALL_QT_TILE_MODE", "1")
    assert G.black_modes_on()
    ui = G.Corner()
    calls = []
    ui.tile = type("T", (), {"toggle": lambda self: calls.append("tile")})()
    ui.black = type("B", (), {"press": lambda self, w: calls.append("black:" + w)})()
    ui.run_click(None, "wall_off", {})
    assert calls == ["black:wall"]                      # never both


def test_the_state_table():
    n = G.next_state
    assert n("home", "wall") == "black" and n("black", "wall") == "home"
    assert n("face", "wall") == "home"                   # WALL in FACE goes HOME
    assert n("home", "face") == "face" and n("black", "face") == "face"
    for s in ("home", "black", "face"):
        assert n(s, "home") == "home"                    # every state has a way HOME
    assert n("junk", "wall") == "black"


def test_menu_offers_face_only_and_open_the_wall_on_the_glass(monkeypatch):
    rows = [("item", "Mic", "mic", True, False), ("item", "Face only", "face", True, False),
            ("item", "Open the Wall", "wall_open", True, False), ("item", "Agent only", "agent_only", True, False),
            ("item", "Close Agent", "agent_close", True, False)]
    verbs = lambda st: [r[2] for r in MENU.black_rows(rows, st)]
    assert verbs("home") == ["mic", "face", "wall_black", "agent_close"]   # Face only + Wall off, no Open the Wall at HOME
    assert verbs("black") == ["mic", "face", "wall_open", "agent_close"]
    assert verbs("face") == ["mic", "wall_open", "wall_black", "agent_close"]       # a way back, no second Face only
    monkeypatch.setenv("CRISSA_WALL_FACE_TOGGLE", "0")                 # the switch at 0: today's rows
    assert verbs("home") == ["mic", "face", "agent_close"]
    assert [r[1] for r in MENU.black_rows(rows, "home")][1] == "Face only (toggles Wall off)" == MENU.FACE_ONLY_LABEL
    assert [r[1] for r in MENU.black_rows(rows, "face")] == ["Mic", "Open the Wall", "Close Agent"]    # no Face only row at all in FACE


def test_menu_verbs_act_on_the_glass_not_the_kit(monkeypatch):
    monkeypatch.setenv("HOUSE_WALL_QT_BLACK_MODES", "1")
    assert MENU._plan("face", {}, fullscreen=True, key=None) == {"kind": "state", "state": "face", "title": "Face only"}
    assert MENU._plan("wall_open", {}, fullscreen=True, key=None)["state"] == "home"
    monkeypatch.setenv("HOUSE_WALL_QT_BLACK_MODES", "0")
    assert MENU.verb_plan("face", {})["body"] == {"action": "face"}   # off: today's verb


def test_panel_position_is_kept_inside_the_glass(tmp_path):
    import wall_qt_black as B
    assert B.clamp_pos(-5, 9999, 360, 233, 1920, 1080) == (0, 847)
    assert B.clamp_pos(1900, 10, 360, 233, 1920, 1080) == (1560, 10)
    f = tmp_path / "p.json"
    assert B.load_pos(f) is None
    B.save_pos(10, 20, f)
    assert B.load_pos(f) == (10, 20)


def _host(monkeypatch, tmp_path, *, background="1"):
    pytest.importorskip("PySide6")
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("HOUSE_WALL_QT_BLACK_MODES", "1")
    monkeypatch.setenv("HOUSE_WALL_QT_BACKGROUND", background)
    monkeypatch.setenv("HOUSE_WALL_QT_CLOSE_FADE_MS", "0")          # build 30: the slow close is tested in test_wall_qt_round_window_20261216
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QApplication, QWidget
    app = QApplication.instance() or QApplication([])
    import wall_qt_black as B
    monkeypatch.setattr(B, "panel_pos_path", lambda: tmp_path / "p.json")

    class Win(QWidget):
        LAYER_ORDER = ("bg", "hud", "ft", "chrome")
        layers = {"ft": (QImage(300, 170, QImage.Format.Format_RGBA8888), 0, 0)}
        _tile_active = False

    class St:
        frame_event = threading.Event()

    class Ui(G.Corner):
        clicks = []

        def run_click(self, st, name, pref=None):
            self.clicks.append(name)

    win = Win()
    win.resize(1280, 720)
    win.show()
    ui = Ui()
    log = []
    host = B.BlackHost(win, ui, St(), log.append, None)
    host.pref = lambda: {}
    ui.black = host
    return app, win, ui, host, log


def test_home_black_face_and_every_way_back(monkeypatch, tmp_path):
    app, win, ui, host, log = _host(monkeypatch, tmp_path)
    host.press("wall")
    assert ui.state == "black" and ui.wallpaper is False and win._tile_active is True
    assert not host.panel.isVisible() and win.isVisible()          # all black, still the one fullscreen glass
    host.press("wall")                                              # WALL key in BLACK -> HOME
    assert ui.state == "home" and ui.wallpaper is True and win._tile_active is False
    host.press("face")                                              # Menu 'Face only' -> FACE
    assert ui.state == "face" and host.panel.isVisible() and "ft" not in win.LAYER_ORDER
    host.panel_press("wall_off")                                    # the panel's WALL -> HOME
    assert ui.state == "home" and not host.panel.isVisible() and "ft" in win.LAYER_ORDER
    host.press("wall"); host.press("face"); host.press("home")      # Open the Wall from BLACK->FACE->HOME
    assert ui.state == "home"


def test_panel_keys_run_the_glass_clicks_and_have_no_close(monkeypatch, tmp_path):
    app, win, ui, host, log = _host(monkeypatch, tmp_path, background="0")
    host.press("face")
    host.panel_press("blur"); host.panel_press("ft_mode")
    time.sleep(0.2)
    assert sorted(ui.clicks) == ["blur", "ft_mode"]
    assert not hasattr(host.panel, "closeEvent") or host.panel.parent() is win     # a child widget: nothing to close


def test_a_compositor_close_goes_home_and_never_ends_the_glass(monkeypatch, tmp_path):
    app, win, ui, host, log = _host(monkeypatch, tmp_path)
    host.press("face")
    assert win.close() is False                                     # ignored by the guard
    assert ui.state == "home" and win.isVisible()
    host.press("wall")
    assert win.close() is False and ui.state == "home"


def test_the_wall_chip_is_gone_and_the_menu_stands_alone(monkeypatch, tmp_path):
    app, win, ui, host, log = _host(monkeypatch, tmp_path)
    host.press("black")                                             # the Menu's Wall off
    assert ui.state == "black"
    ui.wake(10, 10)
    host.tick()
    assert ui.showing() and host.wall_key.isHidden()                # no chip beside the Menu
    host.press("home")                                              # Open the Wall (a Menu row)
    assert ui.state == "home"
    host.press("toggle")
    assert ui.state == "face"
    host.press("toggle")
    assert ui.state == "home"


def test_the_keys_appear_on_movement_in_black(monkeypatch, tmp_path):
    monkeypatch.setenv("CRISSA_WALL_FACE_TOGGLE", "0")              # today's chip beside the Menu
    app, win, ui, host, log = _host(monkeypatch, tmp_path)
    host.press("wall")
    ui.until = 0                                                    # idle: keys hidden
    host.tick()
    assert not host.wall_key.isVisible()
    ui.wake(10, 10)                                                 # mouse movement
    host.tick()
    assert ui.showing() and not host.wall_key.isHidden()


def test_ctl_signals_drive_the_states(monkeypatch, tmp_path):
    app, win, ui, host, log = _host(monkeypatch, tmp_path)
    host.enter()
    assert ui.state == "face"
    host.leave()
    assert ui.state == "home"


def test_film_and_chrome_loops_know_black():
    src = (Path(__file__).resolve().parents[1] / "lib" / "wall_qt_glass.py").read_text()
    assert 'job.get("state") == "black"' in src and "255 if black_modes_on()" in src
    assert "BLACK and FACE: the glass is black" in src


def _places_view():
    return {"ok": True,
            "composer": {"url": "https://store.example/store/", "label": "Store"},
            "panel": {"url": "http://127.0.0.1:8097/", "label": "Control Panel"},
            "krew": {"label": "Krew", "url": "http://127.0.0.1:8097/", "why": ""}}


# 2026-12-04, his redesign: HOME / BLACK / FACE. The menu's rows in each state, and both rows act on the glass itself.
def test_the_black_modes_rows_in_each_state_and_they_never_post_a_kit_verb(monkeypatch):
    import wall_qt_menu as m
    view = dict(_places_view(), face={"label": "Face only", "action": "face"},
                wall={"closed": True, "action": "wall_open", "label": "Open the Wall"})
    monkeypatch.setenv("HOUSE_WALL_QT_ONLY", "1")
    monkeypatch.setenv("HOUSE_WALL_QT_BLACK_MODES", "1")
    monkeypatch.delenv("HOUSE_WALL_MENU_OPEN_WALL", raising=False)

    def verbs(state):
        rows = m.rows_for(view, fullscreen=True, display=None, glass_state=state)
        return [r[2] for r in rows if r[0] != "places"]

    home, black, face = verbs("home"), verbs("black"), verbs("face")
    assert home.count("face") == 1 and "wall_open" not in home
    assert black.count("face") == 1 and black.count("wall_open") == 1
    assert "face" not in face and face.count("wall_open") == 1
    for verb, state in (("face", "face"), ("wall_open", "home")):
        plan = m.verb_plan(verb, view, fullscreen=True)
        assert plan["kind"] == "state" and plan["state"] == state
    monkeypatch.setenv("HOUSE_WALL_QT_BLACK_MODES", "0")
    assert m.verb_plan("face", view, fullscreen=True)["kind"] == "post"


def test_face_window_hover_looks_and_size_proof(tmp_path):
    """Her face window (2026-12-04): keys on hover only, B&W/BLUR/FADE/FULL walk, size dial to MAX and back, drag, 40 checks
    in tests/wall_qt_face_hover_proof_20261204.py on the real BlackHost and Panel (offscreen)."""
    import subprocess
    root = Path(__file__).resolve().parents[1]
    env = dict(os.environ, PROOF_HOME=str(tmp_path), QT_QPA_PLATFORM="offscreen", HOUSE_WALL_QT_CLOSE_FADE_MS="0",
               PYTHONPATH=((os.environ.get("WALL_QT_PYSIDE_PATH") or os.environ.get("PYTHONPATH", "")) + ":" + str(root / "lib")).lstrip(":"))   # the test queue puts PySide6 on PYTHONPATH
    r = subprocess.run([sys.executable, str(root / "tests" / "wall_qt_face_hover_proof_20261204.py")],
                       env=env, capture_output=True, text=True, timeout=240)
    out = r.stdout + r.stderr
    assert r.returncode == 0 and "RESULT: all pass" in out and out.count("PASS  ") == 40, out[-2000:]


def test_face_picture_is_used_only_in_face_state():
    src = Path(G.__file__).read_text()
    assert 'job.get("state") == "face"' in src and "wall_qt_black.face_picture" in src
    assert "face_look(chrome)," in src and '"face_look": face_look(chrome)' in src


def test_a_film_packet_for_another_state_is_dropped_by_the_pump(monkeypatch):
    """A face picture rendered while in FACE must not land after she went HOME (one wrong frame); the pump reads the tag."""
    import queue
    from PIL import Image
    import wall_backend
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    q = queue.Queue()
    win = wall_backend.GlassWindow("window", (400, 300), q, {}) if hasattr(wall_backend, "GlassWindow") else None
    assert win is not None
    im = Image.new("RGBA", (40, 60), (200, 30, 30, 255))
    win._glass_state = "home"
    q.put({"ft": (im, (0, 0)), "ft_for": "face"})
    win._pump()
    assert "ft" not in win.layers                      # rendered for FACE, the glass is HOME: dropped
    q.put({"ft": (im, (0, 0)), "ft_for": "home"})
    win._pump()
    assert "ft" in win.layers
    win.layers.pop("ft")
    q.put({"ft": (im, (0, 0))})                          # an untagged packet (the default glass) is never dropped
    win._pump()
    assert "ft" in win.layers


# ---- 12-04: her opened render's picture carries its own tag, so the corner tile is never taken for it (and the reverse)
def test_the_opened_pictures_tag(monkeypatch):
    monkeypatch.setenv("HOUSE_WALL_QT_BLACK_MODES", "1")
    monkeypatch.setenv("HOUSE_WALL_QT_UNIFORM", "0")
    assert G.ft_tag("home", "ft") == "home"                 # switch off: the opened big tile is the state's own
    monkeypatch.setenv("HOUSE_WALL_QT_UNIFORM", "1")
    assert G.ft_tag("home", "ft") == "home+open"
    assert G.ft_tag("home", None) == "home"
    assert G.ft_tag("face", "ft") == "face" and G.ft_tag("face", None) == "face"
    assert G.ft_tag("black", None) == "black"


def test_no_large_picture_reaches_the_layer_while_the_panel_is_hidden(monkeypatch):
    """(a) At the click that opens her, a frame in flight for the OPEN state must not become layers['ft'] before the panel is up,
    and a corner tile in flight must be dropped once it is."""
    import queue
    from PIL import Image
    import wall_backend
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    q = queue.Queue()
    win = wall_backend.GlassWindow("window", (400, 300), q, {})
    big, tile = Image.new("RGBA", (400, 600), (200, 30, 30, 255)), Image.new("RGBA", (40, 60), (30, 30, 200, 255))
    win._glass_state = "home"                               # the panel is hidden: the corner tile is the picture
    q.put({"ft": (big, (0, 0)), "ft_for": "home+open"})
    win._pump()
    assert "ft" not in win.layers                           # the large picture waits
    q.put({"ft": (tile, (0, 0)), "ft_for": "home"})
    win._pump()
    assert win.layers["ft"][0].width() == 40
    win._glass_state = "home+open"                          # the panel is up
    q.put({"ft": (tile, (0, 0)), "ft_for": "home"})
    win.layers.pop("ft")
    win._pump()
    assert "ft" not in win.layers                           # a corner tile in flight is dropped
    q.put({"ft": (big, (0, 0)), "ft_for": "home+open"})
    win._pump()
    assert win.layers["ft"][0].width() == 400


def test_the_host_sets_the_glass_state_tag(monkeypatch):
    import types
    import wall_qt_black as B
    calls = []
    win = types.SimpleNamespace(layers={"ft": 1}, LAYER_ORDER=("bg", "ft"), width=lambda: 1920, height=lambda: 1080, _glass_state="home")
    panel = types.SimpleNamespace(slot="face", anchor=None, _key=None, resize=lambda *a: None, place=lambda: None, show=lambda: None, show_soft=lambda: None, hide_soft=lambda: calls.append("hide"),
                                  raise_=lambda: None, hide=lambda: calls.append("hide"))
    h = object.__new__(B.BlackHost)
    h.win, h.panel, h.full, h.fill, h._uni, h._full_order, h.menu = win, panel, False, False, None, ("bg", "ft"), None
    h.st = types.SimpleNamespace(frame_event=types.SimpleNamespace(set=lambda: None))
    h.log = lambda *_a: None
    h.pref = lambda: {}
    h._uniform_open("click")
    assert win._glass_state == "home+open"
    h._uniform_close()
    assert win._glass_state == "home"
    src = Path(B.__file__).read_text()
    assert "win._glass_state = state" in src               # set_state tags every state


# ---- 12-04 12:2x: the corner key is an icon, every key has a tip --------------------------------------------------------
import wall_qt_black as BK


def test_corner_icon_geometry_and_switch(monkeypatch):
    big, small = BK.corner_icon_rects(10, 20, 44, 28)
    assert big[2] == big[3] and small[2] == small[3] and small[2] < big[2]
    bx, by, bs, _ = big; sx, sy, ss, _ = small
    assert sx + ss <= bx + bs and sy + ss <= by + bs and sx > bx and sy > by           # small one sits inside, lower right
    assert sx + ss >= bx + bs - 3 and sy + ss >= by + bs - 3
    assert bx >= 10 and bx + bs <= 54 and by >= 20 and by + bs <= 48                    # centred inside the key
    monkeypatch.delenv("HOUSE_WALL_QT_CORNER_ICON", raising=False)
    assert BK.key_icon("corner") == "corner" and BK.key_icon("blur") is None
    monkeypatch.setenv("HOUSE_WALL_QT_CORNER_ICON", "0")
    assert BK.key_icon("corner") is None


def test_key_tips_per_key_and_switch(monkeypatch):
    monkeypatch.delenv("HOUSE_WALL_QT_KEY_TIPS", raising=False)
    for n in ("blur", "ft_mode", "ft_size_lo", "ft_size_hi", "corner", "wall_off"):
        assert BK.key_tip(n)
    assert BK.key_tip("nope") == ""
    lay = [("blur", "B&W", False, 0, 40), ("corner", "CORNER", False, 40, 84)]
    assert BK.key_at(lay, 5) == "blur" and BK.key_at(lay, 50) == "corner" and BK.key_at(lay, 90) is None
    monkeypatch.setenv("HOUSE_WALL_QT_KEY_TIPS", "0")
    assert BK.key_tip("corner") == ""


def test_the_key_id_and_label_stay_corner():
    import inspect
    src = inspect.getsource(G) + inspect.getsource(BK)
    assert '"corner"' in src


# ---- 12-04 12:3x: her window's room (the strip a top bar keeps) --------------------------------------------------------
def _fresh_room(monkeypatch):
    monkeypatch.delenv("HOUSE_WALL_QT_FACE_ROOM", raising=False)
    BK.set_room(None)


def test_room_unset_is_the_glass_and_set_is_the_usable_area(monkeypatch):
    _fresh_room(monkeypatch)
    assert BK.room(3440, 1440) == (0, 0, 3440, 1440)
    BK.set_room((0, 32, 3440, 1408))
    try:
        assert BK.room(3440, 1440) == (0, 32, 3440, 1408)
        w, h = BK.face_size(3440, 1440, {"ft_size": 1.0}, True)        # MAX = as tall as the room, not the glass
        assert h == 1408
        assert BK.clamp_room(10, 0, 500, 700, 3440, 1440)[1] == 32          # a drag stops at the strip
        assert BK.clamp_room(10, 5000, 500, 700, 3440, 1440)[1] == 32 + 1408 - 700
        x, y = BK.anchored_pos((100, 1440), 500, 1408, 3440, 1440)
        assert y == 32
        monkeypatch.setenv("HOUSE_WALL_QT_FACE_ROOM", "0")
        assert BK.room(3440, 1440) == (0, 0, 3440, 1440)
        BK.set_room((0, 0, 10, 10))
        monkeypatch.delenv("HOUSE_WALL_QT_FACE_ROOM")
        assert BK.room(3440, 1440) == (0, 0, 3440, 1440)                 # a nonsense answer from the screen: the glass
    finally:
        BK.set_room(None)


def test_the_menu_panel_stays_under_the_strip():
    fit = MENU.panel_fit(1800, 3440, 1440, 380, 1400)
    assert fit["y"] == 8
    f2 = MENU.fit_in_room(fit, 32, 1400, 1800)
    assert f2["y"] == 40 and f2["y"] + f2["h"] <= 1400 - 6 and f2["scroll"] is True
    assert MENU.fit_in_room(fit, 0, 1400, 1800) == fit
    short = MENU.panel_fit(400, 3440, 1440, 380, 1400)
    assert MENU.fit_in_room(short, 32, 1400, 400) == short
