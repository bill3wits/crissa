"""b30 12-17 THE CACHE LINE (HOUSE_WALL_QT_CACHE_LOG): the Qt glass splits the film child's answers by how they were drawn
(a bytes hit vs a grid hit, both 'memory' on the lap line) with the child's own time for each, and the cache's counts."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import wall_qt_glass as G  # noqa: E402


def _speed(monkeypatch, **env):
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    return G._Speed()


def test_the_line_splits_bytes_from_grid_with_the_childs_time(monkeypatch):
    sp = _speed(monkeypatch)
    cs = dict(bytes_held=600 * 2 ** 20, cap=9000 * 2 ** 20, pictures=410, evicted=5, refused=0, kept=420,
              zmem=dict(unpack_p50=3.2, unpack_p90=4.1, raw=4, behind=0), rss=4 * 2 ** 30, over=0, dead="")
    for ms in (2.0, 3.0, 4.0):
        sp.note_film("bytes", ms, cs)
    for ms in (21.0, 23.0):
        sp.note_film("grid", ms, cs)
    line = sp.cache_line(sp.hows, sp.cache_stats, dict(cs, evicted=2, kept=400), 8.0)
    assert line.startswith("ascii cache: bytes=3/3.0ms grid=2/23.0ms in 8s")
    assert "held=600MB of 9000MB pictures=410 evicted+3 refused+0 kept+20" in line
    assert "unpack=3.2/4.1ms raw=4 behind=0" in line and "rss=4096MB" in line and "over=0MB" in line


def test_nothing_asked_no_line_and_a_dead_cache_says_so(monkeypatch):
    sp = _speed(monkeypatch)
    assert sp.cache_line({}, None, None, 8.0) is None
    sp.note_film(None, None, dict(dead="a grid answer differed"))
    line = sp.cache_line(sp.hows, sp.cache_stats, None, 8.0)
    assert line.startswith("ascii cache: today=1/0.0ms in 8s") and line.endswith("OFF: a grid answer differed")


def test_the_line_follows_the_speed_line_and_the_switch_kills_it(monkeypatch):
    logged = []
    import house_wall_ascii as wall
    monkeypatch.setattr(wall, "log", logged.append)
    sp = _speed(monkeypatch)
    sp.note_film("bytes", 2.0, dict(bytes_held=0, cap=0, pictures=0))
    sp.t0 -= 9.0
    sp.paint(0.0)
    assert logged[0].startswith("qt glass speed:") and logged[1].startswith("ascii cache: bytes=1/2.0ms")
    assert sp.hows == {}
    logged.clear()
    off = _speed(monkeypatch, HOUSE_WALL_QT_CACHE_LOG="0")
    off.note_film("grid", 20.0, {})
    off.t0 -= 9.0
    off.paint(0.0)
    assert len(logged) == 1 and logged[0].startswith("qt glass speed:") and off.hows == {}


def test_the_glass_feeds_the_line_from_its_film_answers():
    src = (ROOT / "lib" / "wall_qt_glass.py").read_text()
    assert 'SPEED.note_film(film.how, getattr(film, "child_ms", None), getattr(film, "cache_stats", None))' in src
