"""12-10, his picture and words: "need hover popup to front all". The size dial's hover pop-up (the row AR - 1.00 + ...) was
half behind the type-to-her bar: the picture's tips were painted INTO the wallpaper picture, which lies behind every window
of the glass. Now render_chrome(tips_out=[...]) hands each tip as its own image + place, and wall_backend.TipWindow (one
frameless, always-on-top window that takes no focus and no click) shows them. HOUSE_WALL_QT_TIPS_FRONT=0 = painted in the
picture as before. The browser Wall's glass page tells its frame, which draws the tip above its own type box and menu."""
from __future__ import annotations

import queue
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import house_wall_ascii_render as R  # noqa: E402
import wall_qt_glass as qt  # noqa: E402

DENSITY = "Characters per inch of glass"


def _chrome(tips_out, ptr=None):
    g = R.Geom(3440, 1440)
    view = qt.chrome_view({}, {}, {}, ptr=ptr, which=None, on_zoom_frame=True)
    layer = R.render_chrome(g, view, on=True, menu=False, tips_out=tips_out)
    return layer, dict(R.CHROME_HITS)


def _over_density():
    _layer, hits = _chrome(None)
    x0, y0, x1, y1 = hits["density_lo"]
    return ((x0 + x1) // 2, (y0 + y1) // 2)


def test_a_hovered_tip_goes_out_instead_of_into_the_picture():
    ptr = _over_density()
    out = []
    layer, _ = _chrome(out, ptr)
    assert len(out) == 1
    im, (x, y) = out[0]
    assert im.mode == "RGBA" and im.width > 100 and im.height > 20
    # nothing of the tip is in the picture: where the tip's box sits, the picture is what it is with no hover at all
    from PIL import ImageChops
    plain, _ = _chrome(None, None)
    rect = (x + 30, y + 30, x + im.width - 30, y + im.height - 30)
    assert ImageChops.difference(layer.crop(rect), plain.crop(rect)).getbbox() is None
    # the tip's own image is opaque box over a shadow
    assert im.getchannel("A").getextrema()[1] == 255


def test_with_no_tips_out_the_tip_is_painted_as_before_and_the_place_is_the_same():
    ptr = _over_density()
    out = []
    _chrome(out, ptr)
    legacy, _ = _chrome(None, ptr)
    plain, _ = _chrome(None, None)
    from PIL import ImageChops
    assert ImageChops.difference(legacy, plain).getbbox() is not None      # the legacy picture holds the tip
    im, (x, y) = out[0]
    bb = ImageChops.difference(legacy, plain).getbbox()
    # the painted tip's box starts where the handed tip's box starts (m = 30 shadow margin)
    assert abs(bb[1] - (y + 30)) <= 40 and bb[0] <= x + im.width and bb[2] >= x


def test_no_hover_no_tips():
    out = []
    _chrome(out, None)
    assert out == []


def test_the_glass_switch_default_and_kill(monkeypatch):
    monkeypatch.delenv("HOUSE_WALL_QT_TIPS_FRONT", raising=False)
    assert qt.tips_front_on() is True
    monkeypatch.setenv("HOUSE_WALL_QT_TIPS_FRONT", "0")
    assert qt.tips_front_on() is False
    src = (ROOT / "lib" / "wall_qt_glass.py").read_text()
    assert "tips_out=tips" in src and '"tips": tips or []' in src


# ---- the window --------------------------------------------------------------------------------------------------------
pyside = pytest.importorskip("PySide6")


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication(["x"])


def _tip_img(w=200, h=60):
    from PIL import Image
    return Image.new("RGBA", (w, h), (10, 12, 15, 255))


def test_tip_window_is_a_frontmost_unfocused_click_through_window(app):
    import wall_backend
    from PySide6.QtCore import Qt
    q = queue.Queue()
    win = wall_backend.GlassWindow("wallpaper", (800, 600), q, {})
    win._set_tips([(_tip_img(), (100, 300))])
    tw = win._tipwin
    fl = tw.windowFlags()
    for f in (Qt.WindowType.WindowStaysOnTopHint, Qt.WindowType.FramelessWindowHint, Qt.WindowType.WindowDoesNotAcceptFocus,
              Qt.WindowType.WindowTransparentForInput, Qt.WindowType.Tool):
        assert fl & f
    assert tw.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    assert tw.isVisible() and (tw.x(), tw.y(), tw.width(), tw.height()) == (100, 300, 200, 60)
    assert tw._keep.isActive()            # it raises itself again over a window that came up after it
    win._set_tips([])
    assert not tw.isVisible() and not tw._keep.isActive()


def test_a_chrome_packet_sets_and_clears_the_tips(app):
    import wall_backend
    q = queue.Queue()
    win = wall_backend.GlassWindow("wallpaper", (800, 600), q, {})
    q.put({"chrome": _tip_img(800, 600), "tips": [(_tip_img(120, 40), (10, 20))]})
    win._pump()
    assert win._tipwin.isVisible()
    q.put({"chrome": _tip_img(800, 600), "tips": []})
    win._pump()
    assert not win._tipwin.isVisible()
    q.put({"chrome": _tip_img(800, 600), "tips": [(_tip_img(120, 40), (10, 20))]})
    win._pump()
    q.put({"chrome": _tip_img(800, 600)})              # a chrome picture with no word on tips = none
    win._pump()
    assert not win._tipwin.isVisible()


def test_a_packet_without_chrome_leaves_the_tip_alone(app):
    import wall_backend
    q = queue.Queue()
    win = wall_backend.GlassWindow("wallpaper", (800, 600), q, {})
    q.put({"chrome": _tip_img(800, 600), "tips": [(_tip_img(120, 40), (10, 20))]})
    win._pump()
    q.put({"hud": _tip_img(800, 600)})
    win._pump()
    assert win._tipwin.isVisible()


def test_the_tip_window_never_stops_the_glass_when_it_fails(app, monkeypatch, capsys):
    import wall_backend
    q = queue.Queue()
    win = wall_backend.GlassWindow("wallpaper", (800, 600), q, {})
    win._tipwin = type("Bad", (), {"set_tips": lambda self, t: 1 / 0})()
    win._set_tips([(_tip_img(), (1, 1))])
    assert "tip window failed" in capsys.readouterr().out


# ---- the browser Wall -----------------------------------------------------------------------------------------------------
HOME = (ROOT / "display" / "voiceonly-home.html").read_text()
WALL = (ROOT / "display" / "crissa-wall.html").read_text()


def test_the_glass_page_tells_its_frame_where_a_tip_is():
    m = re.search(r"\(function tipsToTheFrame\(\)\{.*?\n\}\)\(\);", HOME, re.S)
    assert m, "the glass page has no tipsToTheFrame block"
    body = m.group(0)
    assert "window.parent===window" in body and 'crissa:"tip"' in body and "getBoundingClientRect" in body
    assert re.search(r"html\.framed \.tip\s*\{[^}]*visibility:\s*hidden", HOME)     # the frame draws it, not the page


def test_the_frame_draws_the_tip_above_its_own_type_box_and_menu():
    assert 'id="glassTip"' in WALL
    z = int(re.search(r"#glassTip\s*\{[^}]*z-index:\s*(\d+)", WALL).group(1))
    zs = [int(v) for v in re.findall(r"z-index:\s*(\d+)", WALL.split("</style>")[0])]
    assert z >= max(v for v in zs if v < 1000) + 1 or z > 40
    assert "pointer-events: none" in re.search(r"#glassTip\s*\{[^}]*\}", WALL).group(0)
    assert 'ev.data.crissa !== "tip"' in WALL and 'ev.source !== ($("glass") || {}).contentWindow' in WALL
    assert "textContent" in WALL.split('crissa !== "tip"')[1][:1500]            # words only, never markup
