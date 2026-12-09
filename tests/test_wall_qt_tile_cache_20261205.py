"""HOUSE_WALL_QT_TILE_CACHE (2026-12-05, share RESULT-20261205-glass-idle-at-his-size.md): her render tile kept per
picture (JPEG bytes + every pref), drawn only on a miss. At his size on his one listen loop it took the glass from about
136 % to 108 % of a core. Dark by default."""
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "lib"))

import house_wall_ascii_render as R  # noqa: E402
import wall_qt_glass as G  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402


def _jpeg(shift):
    im = Image.new("RGB", (320, 180), (60, 70, 80))
    ImageDraw.Draw(im).ellipse((120 + shift, 30, 200 + shift, 150), fill=(200, 160, 130))
    b = io.BytesIO(); im.save(b, "JPEG", quality=85)
    return b.getvalue()


def test_the_switch_is_dark_by_default(monkeypatch):
    monkeypatch.delenv("HOUSE_WALL_QT_TILE_CACHE", raising=False)
    assert G.tile_cache_on()
    monkeypatch.setenv("HOUSE_WALL_QT_TILE_CACHE", "0")
    assert not G.tile_cache_on()
    monkeypatch.setenv("HOUSE_WALL_QT_TILE_CACHE", "1")
    assert G.tile_cache_on()


def test_a_kept_tile_is_byte_equal_to_a_fresh_render_and_drawn_once():
    g = R.Geom(640, 360, density=1.0)
    show = {"ft_mode": "room", "ft_size": 0.6, "density": 1.0}
    c = G._TileCache(mb=64)
    n = []
    a = _jpeg(0)
    draw = lambda: n.append(1) or R.render_ft(R._open(a), g, show)
    t1 = c.get(a, g, show, draw)
    t2 = c.get(a, g, dict(show), draw)
    fresh = R.render_ft(R._open(a), g, show)
    assert len(n) == 1 and t2[1] == t1[1] and t2[0].tobytes() == t1[0].tobytes()
    assert t1[1] == fresh[1] and t1[0].tobytes() == fresh[0].tobytes()


def test_another_picture_or_pref_is_another_tile_and_the_budget_holds():
    g = R.Geom(640, 360, density=1.0)
    c = G._TileCache(mb=1)
    n = []
    draw = lambda: n.append(1) or (Image.new("RGBA", (300, 300)), (0, 0))      # about 360 KB a tile
    c.get(_jpeg(0), g, {"ft_size": 0.6}, draw)
    c.get(_jpeg(0), g, {"ft_size": 0.7}, draw)
    c.get(_jpeg(5), g, {"ft_size": 0.6}, draw)
    assert len(n) == 3
    for i in range(6):
        c.get(_jpeg(i + 20), g, {}, draw)
    assert c.held <= c.cap and len(c.d) <= 2


# ---- HOUSE_WALL_QT_TILE_SLIM (12-05, dark; =1 with the cache): a grey tile kept as a shared shadow frame + 8-bit grey picture
# + the box's four RGBA edge bands, put back byte-equal on a hit. At his size 1.15 MB -> about a quarter.
HIS_SHOW = {"ft_mode": "room", "ft_size": 0.6, "blur": False, "ft_fade": False, "ft_bar": False}


def _room(shift, colour=False):
    im = Image.new("RGB", (736, 400), (60, 70, 80))
    d = ImageDraw.Draw(im)
    d.ellipse((260 + shift, 60, 470 + shift, 360), fill=(200, 160, 130))
    d.rectangle((0, 330, 736, 400), fill=(90, 60, 40) if colour else (80, 80, 80))
    b = io.BytesIO(); im.save(b, "JPEG", quality=88)
    return b.getvalue()


def _same(a, b):
    return a[1] == b[1] and a[0].mode == b[0].mode and a[0].size == b[0].size and a[0].tobytes() == b[0].tobytes()


def test_slim_tiles_at_his_size_are_byte_equal_and_a_quarter_or_less(monkeypatch):
    monkeypatch.setenv("HOUSE_WALL_QT_TILE_SLIM", "1")
    g = R.Geom(3440, 1440, density=2.478)
    c = G._TileCache(mb=384)
    n = []
    pics = [_room(i * 7) for i in range(5)]
    for p in pics:
        c.get(p, g, dict(HIS_SHOW), lambda p=p: n.append(1) or R.render_ft(R._open(p), g, HIS_SHOW))
    for p in pics:
        got = c.get(p, g, dict(HIS_SHOW), lambda p=p: n.append(1) or R.render_ft(R._open(p), g, HIS_SHOW))
        assert _same(got, R.render_ft(R._open(p), g, HIS_SHOW))
    assert len(n) == 5 and len(c.frames) == 1
    whole = R.render_ft(R._open(pics[0]), g, HIS_SHOW)[0]
    assert max(e[2] - len(e[0]) for e in c.d.values()) < 0.3 * whole.width * whole.height * 4


def test_slim_off_and_colour_or_fade_keep_the_whole_tile(monkeypatch):
    g = R.Geom(3440, 1440, density=2.478)
    cases = [("off", HIS_SHOW, False), ("1", dict(HIS_SHOW, ft_big=True), True), ("1", dict(HIS_SHOW, ft_fade=True), True)]
    for env, show, colour in cases:
        monkeypatch.setenv("HOUSE_WALL_QT_TILE_SLIM", env)       # "off": the whole tile, as with it unset
        c = G._TileCache(mb=384)
        p = _room(3, colour=colour)
        n = []
        c.get(p, g, dict(show), lambda: n.append(1) or R.render_ft(R._open(p), g, show))
        got = c.get(p, g, dict(show), lambda: n.append(1) or R.render_ft(R._open(p), g, show))
        assert len(n) == 1 and _same(got, R.render_ft(R._open(p), g, show))
        (e,) = c.d.values()
        assert e[2] - len(e[0]) == got[0].width * got[0].height * 4


def test_a_tile_whose_frame_was_let_go_is_drawn_again_exactly(monkeypatch):
    monkeypatch.setenv("HOUSE_WALL_QT_TILE_SLIM", "1")
    g = R.Geom(3440, 1440, density=2.478)
    c = G._TileCache(mb=384)
    c.FRAMES = 1
    p = _room(0)
    n = []
    other = dict(HIS_SHOW, ft_size=0.7)
    c.get(p, g, dict(HIS_SHOW), lambda: n.append(1) or R.render_ft(R._open(p), g, HIS_SHOW))
    c.get(p, g, dict(other), lambda: n.append(1) or R.render_ft(R._open(p), g, other))
    got = c.get(p, g, dict(HIS_SHOW), lambda: n.append(1) or R.render_ft(R._open(p), g, HIS_SHOW))
    assert len(n) == 3 and _same(got, R.render_ft(R._open(p), g, HIS_SHOW))
    assert c.held == sum(e[2] for e in c.d.values()) + sum(f.width * f.height * 4 for f in c.frames.values())
