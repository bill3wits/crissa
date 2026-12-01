"""The semiframe counter (the User 2026-10-11, "yes on counter"): while she speaks, which mouth row each conductor
paint lands on - rows painted, skipped, doubled per line. Measure only."""
from __future__ import annotations

import os
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")


def _ns():
    block = SRC.split("SEMI_COUNT_ON = ", 1)[1].split("SEMIS = SemiCount()", 1)[0]
    # the names the slice reads from the rest of the conductor: _SKIP_LOG (4167fa0be, 11-08: the test went red without it) and STATE (the playhead's
    # _paint_src, house-rails-75 11-13: cached / cold a second)
    # and PAINT_AHEAD (house-rails-ed 11-21, the paint ahead; default off: the switch's own default, read from the source, f9 11-24)
    assert 'PAINT_AHEAD = os.environ.get("HOUSE_MOUTH_PAINT_AHEAD", "0")' in SRC      # its default is off; the slice runs it off
    ns = {"os": os, "time": time, "_SKIP_LOG": "", "STATE": {}, "PAINT_AHEAD": False, "_AHEAD": {}}
    exec("from __future__ import annotations\nSEMI_COUNT_ON = " + block, ns)
    return ns


class _M:
    def __init__(self, frames, air=100.0):
        self.frames, self.air_at, self.speaking = frames, air, True


SEMI = 1.0 / 48.0
ROWS = [[100.0 + i * SEMI, 0.5, 3] for i in range(48)]


def _run(ticks):
    ns = _ns()
    c = ns["SemiCount"]()
    m = _M(ROWS)
    for t in ticks:
        c.tick(m, t)
    m.speaking = False
    c.tick(m, ticks[-1] + 1)
    return c.lines[-1]


def test_a_paint_on_every_row_skips_nothing():
    line = _run([100.0 + i * SEMI + 0.002 for i in range(40)])
    assert (line["painted"], line["skipped"], line["doubled"]) == (40, 0, 0)


def test_a_slow_loop_is_counted_as_skipped_rows():
    line = _run([100.0 + i * (SEMI * 1.5) + 0.002 for i in range(20)])     # 32 fps over a 48/s grid
    assert line["skipped"] > 0 and line["painted"] == 20


def test_a_fast_loop_doubles_rows_and_skips_none():
    line = _run([100.0 + i * (1 / 60.0) + 0.001 for i in range(50)])      # 60 fps over a 48/s grid
    assert line["doubled"] > 0 and line["skipped"] == 0


def test_the_state_and_the_switch():
    ns = _ns()
    st = ns["SemiCount"]().state()
    assert st["now"] is None and st["total"]["skipped"] == 0
    assert '"semis": SEMIS.state(),' in SRC and "SEMIS.tick(self.mouth, time.time())" in SRC
    assert 'os.environ.get("HOUSE_SEMI_COUNT", "1")' in SRC


def test_a_line_reports_where_its_paint_time_went():
    ns = _ns()
    c = ns["SemiCount"]()
    m = _M(ROWS)
    for i in range(10):
        c.tick(m, 100.0 + i * SEMI + 0.002)
        c.cost(composite=40.0 + i, encode=6.0, pip=0.0, loop=55.0)
    m.speaking = False
    c.tick(m, 102.0)
    cost = c.lines[-1]["cost_ms"]
    assert cost["composite"]["p50"] >= 40.0 and cost["encode"]["p50"] == 6.0 and cost["loop"]["n"] == 10
    assert "SEMIS.cost(composite=_t_comp, encode=_t_enc, pip=_t_pip," in SRC


# MOUTHS A SECOND, LIVE (the User 2026-11-02: "make us 48 mouths per sec as designed with semiframes ... we only see 24
# frames per sec in composer"): the counter keeps a one-second window of the rows each paint looked up; `rate()` says how
# many distinct rows it painted in the last second, and the sheet's own rows a second.
class _V:
    def __init__(self, frames, air=100.0):
        self.frames, self.air_at, self.speaking, self.vis_t = frames, air, True, None


def test_the_rate_is_distinct_rows_painted_in_the_last_second():
    ns = _ns()
    c = ns["SemiCount"]()
    m = _V(ROWS)
    t0 = 100.0
    c.tick(m, t0)                                       # opens the line (semi from the sheet's gaps)
    saved = time.time
    try:
        for i in range(48):                             # one paint per row, each looked up at its own row
            now = t0 + i * SEMI
            time.time = lambda now=now: now
            c.tick_paint(m, now)
        time.time = lambda: t0 + 47 * SEMI
        r = c.rate()
        assert r["per_s"] == 48 and r["painted_per_s"] == 48 and r["sheet_per_s"] == 48.0 and r["speaking"] is True
        for i in range(10):                             # a second later, the same row painted again and again: one distinct row
            time.time = lambda i=i: t0 + 2.0 + 0.001 * i
            c.tick_paint(m, t0 + 47 * SEMI)
        r = c.rate(t0 + 2.01)
        assert r["per_s"] == 1 and r["painted_per_s"] == 10, r
        r = c.rate(t0 + 4.0)                            # a second with no paint: the window is empty
        assert r["per_s"] == 0 and r["painted_per_s"] == 0
    finally:
        time.time = saved
    assert c.state()["rate"]["sheet_per_s"] == 48.0


def test_cached_and_cold_a_second_come_from_the_playheads_paint():
    """truth audit T6 (house-rails-75 2026-11-13): the readout says painted / skipped / cached / cold a second, never the sheet's 48 alone"""
    ns = _ns()
    c = ns["SemiCount"]()

    class _PH:
        _paint_src = None
    ph = _PH()
    ns["STATE"]["playhead"] = ph
    m = _M(ROWS)
    t0 = time.time()
    m.air_at = t0
    m.frames = [[t0 + i * SEMI, 0.5, 3] for i in range(48)]
    c.tick(m, t0)
    for i in range(10):
        ph._paint_src = {"how": "cached" if i % 2 else "painted", "at": time.time()}
        c.tick_paint(m, t0 + i * SEMI)
    r = c.rate()
    assert r["cached_per_s"] == 5 and r["cold_per_s"] == 5 and r["per_s"] == 10
    assert r["speaking"] and r["skipped_per_s"] == int(round(r["sheet_per_s"])) - 10
    assert c.cur["p_cached"] == 5 and c.cur["p_cold"] == 5
