"""THE TURNED PAINT'S OWN COST (house-rails-75 for house-rails-38, 2026-11-13: talk-45L-true skipped 86-89 % on his bench).

Measured on a scratch bench, 1.0.20-level code, talk-45L-true's own line, stage marks inside _tri_landing_build:
- the nostril solve: 49 ms -> 4 ms (median), because the search runs in a window around the affine landing, not over the whole frame's maps;
- the kept lips: 48 ms -> 22 ms, because the work runs in the lip loop's own box.
Pixel-identical: 33 held turned cells, 0 px apart old vs new, the same nostril shifts, two bench lives each.
The bend warp itself (pre-existing, ~180-210 ms) is untouched. Kill switches: HOUSE_MOUTH_NOSTRIL_WINDOW=0, HOUSE_MOUTH_LIPS_KEEP_BOX=0."""
from pathlib import Path

SRC = (Path(__file__).resolve().parent.parent / "scripts" / "house-conductor.py").read_text(encoding="utf-8")


def test_the_nostril_search_runs_in_a_window_with_a_whole_maps_fallback():
    blk = SRC.split("THE SEARCH LOOKS WHERE THE POINT MUST BE", 1)[1].split("_lp = _land(_tp)", 1)[0]
    assert '"HOUSE_MOUTH_NOSTRIL_WINDOW", "1"' in blk and "_hit is None" in blk
    assert "_d2 = (_mxf - q[0]) ** 2 + (_myf - q[1]) ** 2" in blk          # the old whole-maps search stays as the fallback


def test_the_kept_lips_run_in_their_own_box_and_never_write_a_cached_mask():
    blk = SRC.split("IN THE LIP LOOP'S OWN BOX", 1)[1].split("gi = int(round(g))", 1)[0]
    assert '"HOUSE_MOUTH_LIPS_KEEP_BOX", "1"' in blk
    assert "mask = _mk.copy() if _mk is mask else _mk" in blk              # the early cover may be a cached array: never write into it


def test_the_turned_paint_has_stage_marks():
    for st in ("tri_in", "tri_warp", "tri_nostril", "tri_cover", "tri_lipkeep"):
        assert 'self._step("%s")' % st in SRC
