"""The line he played is baked first (the User 2026-11-11: "get composer to paint at 48 tiles per second so I can barely tell Harvest raw from
painted"): the glass notes (time, clip, frame) per pass while she speaks, the line's rows become (clip, frame, class) jobs, the build bakes them
before its sweep. line_jobs() is lifted from scripts/house-conductor.py by AST (the module starts a conductor on import)."""
from _patch_not_dials import not_dials_text  # the tuple read as Python (f9 11-24)
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
TREE = ast.parse(SRC)


def lift(name):
    for n in TREE.body:
        if isinstance(n, ast.FunctionDef) and n.name == name:
            g: dict = {}
            exec(ast.get_source_segment(SRC, n), g)
            return g[name]
    raise AssertionError(name)


line_jobs = lift("line_jobs")


def cls_of(rows):
    def at(t):
        c = None
        for r in rows:
            if r[0] <= t:
                c = r[2]
        return c
    return at


def test_each_row_lands_on_the_film_frame_of_its_time():
    # the film runs 24 fps from frame 100 at t=0; passes were 200 ms apart (a slow paint)
    ticks = [(0.0, "take", 100), (0.2, "take", 104), (0.4, "take", 109)]
    rows = [[0.0, 0.1, "MBP"], [0.105, 0.1, "AH"], [0.30, 0.1, "AH"]]
    jobs = line_jobs(rows, ticks, cls_of(rows))
    frames = {(i, c) for k, i, c in jobs}
    assert all(k == "take" for k, _i, _c in jobs)
    assert (100, "MBP") in frames
    assert (102, "AH") in frames or (103, "AH") in frames       # 0.105 s -> 2.1 frames in
    assert (102, "MBP") in frames or (103, "MBP") in frames     # the dissolve's outgoing tile on the same frame
    assert any(i in (106, 107) and c == "AH" for i, c in frames)
    # the frame either side of each row too: a row lands one frame off from play to play (measured 11-11)
    assert (99, "MBP") in frames and (101, "MBP") in frames


def test_rows_before_or_after_the_passes_take_the_nearest_pass():
    ticks = [(1.0, "take", 10), (1.5, "take", 22)]
    rows = [[0.9, 0, "EE"], [2.0, 0, "OH"]]
    jobs = line_jobs(rows, ticks, cls_of(rows))
    assert ("take", 10, "EE") in jobs
    assert ("take", 22, "OH") in jobs


def test_a_clip_change_between_passes_never_interpolates_across_clips():
    ticks = [(0.0, "a", 50), (0.2, "b", 3)]
    rows = [[0.1, 0, "EH"]]
    assert set(line_jobs(rows, ticks, cls_of(rows))) == {("a", 49, "EH"), ("a", 50, "EH"), ("a", 51, "EH")}


def test_unique_and_empty_inputs():
    ticks = [(0.0, "t", 0), (1.0, "t", 24)]
    rows = [[0.0, 0, "AH"], [0.01, 0, "AH"], [0.02, 0, "AH"]]
    jobs = line_jobs(rows, ticks, cls_of(rows))
    assert len(jobs) == len(set(jobs))
    assert line_jobs([], ticks, cls_of(rows)) == [] and line_jobs(rows, [], cls_of(rows)) == []
    assert line_jobs([[0.5, 0, None]], ticks, lambda t: None) == []


def test_wiring_switch_glass_build_and_never_a_patch_key():
    assert 'PREBAKE_LINES = os.environ.get("HOUSE_MOUTH_PREBAKE_LINES", "1")' in SRC
    not_dials = not_dials_text(SRC)
    assert '"PREBAKE_LINES"' in not_dials                                          # a build switch never orphans a prebake
    assert "if PREBAKE_ALL and PREBAKE_LINES:\n                line_jobs_tick(self, time.time())" in SRC
    assert 'jobs_path = disk.dir / "want-jobs.jsonl"' in SRC
    assert "if bake_line_jobs(k):" in SRC and "bake_line_jobs(None)" in SRC
    assert "for ctx in prefill_contexts(c, classes):" in SRC                       # the same contexts the sweep bakes
