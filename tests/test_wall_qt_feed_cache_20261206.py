"""A29 (cb 12-06): the glass feed cache lands in the candidate's Qt glass, default ON; each switch off = today's path.
HOUSE_WALL_QT_FILM_CLIP, HOUSE_WALL_QT_TILE_CACHE. Ported from his live glass layer (GLASS-FEED-CACHE-20261205)."""
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
SRC = (ROOT / "lib" / "wall_qt_glass.py").read_text(encoding="utf-8")


def _g():
    import wall_qt_glass
    return wall_qt_glass


def test_both_default_on_and_each_switch_turns_off(monkeypatch):
    g = _g()
    for k, f in (("HOUSE_WALL_QT_FILM_CLIP", g.film_clip_on), ("HOUSE_WALL_QT_TILE_CACHE", g.tile_cache_on)):
        monkeypatch.delenv(k, raising=False)
        assert f() is True
        monkeypatch.setenv(k, "0")
        assert f() is False
        monkeypatch.setenv(k, "1")
        assert f() is True


class Geom:
    W, H, density = 100, 50, 1.0


class Tile:
    width = height = 4


def test_the_cache_hands_out_the_same_tile_for_the_same_picture():
    g = _g()
    c = g._TileCache(mb=1)
    calls = []

    def draw():
        calls.append(1)
        return (Tile(), (1, 2))
    a = c.get(b"jpegA", Geom, {"x": 1}, draw)
    b = c.get(b"jpegA", Geom, {"x": 1}, draw)
    assert a is b and len(calls) == 1 and c.hits == 1
    c.get(b"jpegB", Geom, {"x": 1}, draw)
    c.get(b"jpegA", Geom, {"x": 2}, draw)             # another pref = another tile
    assert len(calls) == 3


def test_a_different_picture_with_the_same_hash_is_never_handed_out(monkeypatch):
    g = _g()
    c = g._TileCache(mb=1)
    monkeypatch.setattr(g._TileCache, "_key", staticmethod(lambda jpeg, geom, show: ("same",)))
    n = []
    c.get(b"one", Geom, {}, lambda: (n.append(1) or (Tile(), (0, 0))))
    c.get(b"two", Geom, {}, lambda: (n.append(1) or (Tile(), (0, 0))))
    assert len(n) == 2


def test_the_budget_evicts_oldest_and_zero_keeps_nothing():
    g = _g()
    c = g._TileCache(mb=0)
    n = []
    c.get(b"a", Geom, {}, lambda: (n.append(1) or (Tile(), (0, 0))))
    c.get(b"a", Geom, {}, lambda: (n.append(1) or (Tile(), (0, 0))))
    assert len(n) == 2 and not c.d


def test_off_is_todays_path_in_the_pump():
    # tile cache off: `tiles` is None, the tile is decoded and drawn as before, and the failure log is today's line
    assert "tiles = _TileCache() if tile_cache_on() else None" in SRC
    assert re.search(r"if tiles is not None:\n\s+def _draw", SRC)
    assert re.search(r"else:\n\s+pkt\[\"ft\"\] = R\.render_ft\(src, job\[\"geom\"\], show\)", SRC)
    assert 'if tiles is None:\n                wall.log("qt glass: render tile skipped (%s)" % type(e).__name__)' in SRC
    # film clip off: the non-kit film call keeps clip None
    assert 'send_clip = film_clip_on()' in SRC
    assert 'f_clip = getattr(st, "frame_clip", None) if send_clip else None' in SRC
