"""HIS LINE FIRST, THE SWEEP YIELDS (house-rails-77 for house-rails-38, 2026-11-13: "2 mouths per second, not getting better after first run").
The build child bakes his played line before every sweep frame; the sweep alone waits while she is on air, SWEEP_YIELD_S after, or switched off."""
import ast
import os
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
TREE = ast.parse(SRC)
FUNCS = {n.name: n for n in TREE.body if isinstance(n, ast.FunctionDef)}


def _load(*names, env=None):
    """The named module-level functions and the LINE_FIRST switches, executed alone (the conductor is never imported)."""
    ns = {"os": os, "time": time, "Path": Path}
    old = dict(os.environ)
    os.environ.update(env or {})
    try:
        for n in TREE.body:
            if isinstance(n, ast.Assign) and any(getattr(t, "id", "") in ("LINE_FIRST", "SWEEP_YIELD_S", "SWEEP_OFF", "LAST_AIR_FLAG", "SWEEP_OFF_FLAG")
                                                 for t in n.targets):
                exec(compile(ast.Module([n], []), "c", "exec"), ns)
        for name in names:
            exec(compile(ast.Module([FUNCS[name]], []), "c", "exec"), ns)
    finally:
        os.environ.clear(); os.environ.update(old)
    return ns


def test_the_sweep_waits_on_air_after_air_and_when_off(tmp_path):
    ns = _load("sweep_wait_reason")
    f = ns["sweep_wait_reason"]
    assert f(tmp_path, off=False) == ""                                   # never on air: go
    (tmp_path / "last-air").write_text("1\n")
    assert f(tmp_path, off=False, yield_s=45) == "on air"                 # just touched
    assert f(tmp_path, now=time.time() + 60, off=False, yield_s=45) == ""  # 60 s later: go
    assert f(tmp_path, off=True) == "off"
    (tmp_path / "sweep-off").write_text("")
    assert f(tmp_path, now=time.time() + 600, off=False) == "off"         # the file switch, read every frame


def test_a_waiting_line_is_seen_by_one_stat(tmp_path):
    ns = _load("line_jobs_waiting")
    f = ns["line_jobs_waiting"]
    j = tmp_path / "want-jobs.jsonl"
    assert f(j, 0, []) is False                                           # no file
    j.write_text('{"key": "k", "i": 1, "class": "AH"}\n')
    assert f(j, 0, []) is True
    assert f(j, j.stat().st_size, []) is False                            # all read
    assert f(j, j.stat().st_size, [("k", 1, "AH", "", None)]) is True     # its other contexts still to bake


def test_the_switches_and_the_kill():
    assert _load()["LINE_FIRST"] is True and _load()["SWEEP_YIELD_S"] == 45.0 and _load()["SWEEP_OFF"] is False
    assert _load(env={"HOUSE_MOUTH_LINE_FIRST": "0"})["LINE_FIRST"] is False
    assert _load(env={"HOUSE_MOUTH_SWEEP_OFF": "1"})["SWEEP_OFF"] is True


def test_every_sweep_frame_asks_for_his_line_first_and_waits_only_the_sweep():
    body = ast.get_source_segment(SRC, FUNCS["mouth_patch_prefill_main"])
    loop = body.split("for i in range(len(arr)):", 1)[1]
    first = loop.split("ph.i = i", 1)[0]
    assert "if LINE_FIRST:" in first
    assert first.index("line_jobs_waiting(jobs_path, jobs_pos[0], line_later)") < first.index("sweep_wait_reason(disk.dir)")
    assert "bake_line_jobs(k) or bake_later(k)" in first                  # his line, then its other contexts, before the sweep frame
    assert "SIGSTOP" not in body                                           # the build never stops itself


def test_the_bench_marks_each_air_change_for_the_sweep():
    hold = ast.get_source_segment(SRC, FUNCS["mouth_patch_prefill_hold"])
    assert hold.index("_touch_last_air()") < hold.index("if PREBAKE_LINES_ON_AIR")   # both paths (flag and stop) mark it
    touch = ast.get_source_segment(SRC, FUNCS["_touch_last_air"])
    assert "if not LINE_FIRST" in touch and "LAST_AIR_FLAG" in touch
