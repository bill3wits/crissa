"""b30 12-17 THE FILM HEAL (HOUSE_WALL_QT_FILM_HEAL report | 1 | 0): a film child stuck on the cache's grid path (after a
memory squeeze) is named in one line (report, the default) or renewed (1); a clip's first lap (grid hits that keep
what they draw) is not stuck."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import wall_qt_glass as G  # noqa: E402


class _Film:
    def __init__(self):
        self.renewed = []

    def renew(self, why):
        self.renewed.append(why)


def _feed(h, film, n, how, kept_step, t0=0.0, span=120.0, kept0=100):
    out, logged = [], []
    for i in range(n):
        line = h.note(film, how, {"kept": kept0 + i * kept_step}, now=t0 + span * i / (n - 1), log=logged.append)
        if line:
            out.append(line)
    return out, logged


def test_default_is_report_only_stuck_on_grid_is_named_not_acted():
    h, film = G._FilmHeal(env={}), _Film()
    assert h.mode == "report"
    out, logged = _feed(h, film, 240, "grid", 0)
    assert len(out) == 1 and out[0].startswith("film heal: would renew the film child (stuck on the grid path: ")
    assert "no new pictures kept" in out[0] and film.renewed == [] and logged == out


def test_on_renews_once_per_cool_off():
    h, film = G._FilmHeal(env={"HOUSE_WALL_QT_FILM_HEAL": "1"}), _Film()
    out, _ = _feed(h, film, 480, "grid", 0, span=240.0)
    assert len(out) == 1 and out[0].startswith("film heal: the film child is renewed") and len(film.renewed) == 1


def test_a_first_lap_that_keeps_what_it_draws_is_not_stuck():
    h, film = G._FilmHeal(env={"HOUSE_WALL_QT_FILM_HEAL": "1"}), _Film()
    out, _ = _feed(h, film, 240, "grid", 1)
    assert out == [] and film.renewed == []


def test_bytes_hits_are_healthy_and_a_short_window_waits():
    h = G._FilmHeal(env={"HOUSE_WALL_QT_FILM_HEAL": "1"})
    assert _feed(h, _Film(), 240, "bytes", 0)[0] == []
    h2 = G._FilmHeal(env={"HOUSE_WALL_QT_FILM_HEAL": "1"})
    assert _feed(h2, _Film(), 240, "grid", 0, span=60.0)[0] == []          # under the window: no verdict yet
    assert _feed(G._FilmHeal(env={"HOUSE_WALL_QT_FILM_HEAL": "1"}), _Film(), 40, "grid", 0)[0] == []   # too few answers


def test_off_does_nothing():
    h = G._FilmHeal(env={"HOUSE_WALL_QT_FILM_HEAL": "0"})
    assert h.mode == "off" and _feed(h, _Film(), 240, "grid", 0)[0] == [] and not h.rows


def test_renew_is_not_a_failure_and_respawns_at_once():
    import threading
    import wall_film_proc as F
    fp = F.FilmProcess.__new__(F.FilmProcess)
    fp._lock, fp.p, fp.fails, fp.dead_at, fp.log = threading.Lock(), None, 2, 5.0, lambda m: None
    fp.renew("test")
    assert fp.fails == 2 and fp.dead_at == 0.0


def test_the_glass_feeds_the_heal():
    src = (ROOT / "lib" / "wall_qt_glass.py").read_text()
    assert 'HEAL.note(film, film.how, getattr(film, "cache_stats", None))' in src
