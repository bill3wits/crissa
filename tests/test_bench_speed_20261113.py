"""house-rails-77, 2026-11-13 (his Composer bench: "it stalls on every run down to 20 or so mps"; RESULTS-20261113-bench-stall):
(2) a played line bakes the context each row used first, each job once a session (line_jobs ctx_at + line_bake_plan);
(1) paint_cores claims its physical core machine-wide (two conductors never share a player core; a bench never takes the Wall's);
(3) the whole-library build is sized to its disk budget (size_sweep) and never drops a print another conductor is still using.
The conductor's functions are lifted by AST (the module starts a conductor on import), as tests/test_prefill_total_20261109.py does."""
import ast
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
SRC = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
TREE = ast.parse(SRC)
INHERIT = ("KG", "H", "Y", "L")
CLASSES = ["rest", "MBP", "FV", "TH", "TDN", "L", "R", "KG", "H", "Y", "S/Z", "SH/CH", "EE", "EH", "Ah", "Aa", "AH", "OH", "WOO", "rest-open"]


def lift(name, **ns):
    for n in TREE.body:
        if isinstance(n, ast.FunctionDef) and n.name == name:
            g = dict(ns, json=json)
            exec(ast.get_source_segment(SRC, n), g)
            return g[name]
    raise AssertionError(name)


def contexts_of(c):
    """prefill_contexts' shape: [None] for an own-chain class, one per neighbour plus an empty one for an inheriting class."""
    if c not in INHERIT:
        return [None]
    nb = [x for x in CLASSES if x not in INHERIT and not x.lower().startswith("rest")]
    return [None] + [{"following": [x], "preceding": []} for x in nb] + [{"following": [], "preceding": []}]


# ---- (2) the played line's own context first ----

def _line(n_rows=582, frames=291):
    rows, seq = [], ["EE", "KG", "OH", "L", "AH", "MBP", "H", "EH"]
    for r in range(n_rows):
        rows.append([100.0 + r * 0.0208, 0.5, seq[r % len(seq)]])
    ticks = [(100.0 + f / 24.0, "talk-45L-true", f) for f in range(frames)]
    return rows, ticks


def _class_at(rows):
    def f(t):
        best = None
        for r in rows:
            if r[0] <= t + 1e-9:
                best = r[2]
        return best
    return f


def test_line_jobs_carry_the_rows_own_context_for_inheriting_classes_only():
    line_jobs = lift("line_jobs")
    rows, ticks = _line(40, 20)
    ctx_at = lambda t, c: ({"following": ["OH"], "preceding": ["EE"]} if c in INHERIT else None)  # noqa: E731
    jobs = line_jobs(rows, ticks, _class_at(rows), None, ctx_at)
    assert jobs and all(len(j) == 5 for j in jobs)
    for key, i, c, lo, cx in jobs:
        assert (cx is not None) == (c in INHERIT)
    # without ctx_at the jobs are the old 3-tuples, byte for byte the same set
    old = line_jobs(rows, ticks, _class_at(rows))
    assert all(len(j) == 3 for j in old)
    assert {j[:3] for j in jobs} == set(old)


def test_plan_bakes_one_context_now_and_the_rest_later_once_a_session():
    plan = lift("line_bake_plan")
    jobs = [{"key": "t", "i": 5, "class": "KG", "ctx": {"following": ["OH"], "preceding": []}},
            {"key": "t", "i": 5, "class": "EE", "ctx": None}]
    done = set()
    now, later = plan(jobs, contexts_of, done, True)
    assert now == [("t", 5, "KG", "", {"following": ["OH"], "preceding": []}), ("t", 5, "EE", "", None)]
    assert len(later) == len(contexts_of("KG")) - 1              # every other KG context (its own one is in the list: OH is a neighbour)
    # the same line played again: nothing new now, nothing new later (a drill re-asks the same jobs every pass)
    now2, later2 = plan(jobs, contexts_of, done, True)
    assert now2 == [] and later2 == []


def test_switch_off_is_every_context_now_and_no_dedupe():
    plan = lift("line_bake_plan")
    jobs = [{"key": "t", "i": 5, "class": "KG", "ctx": {"following": ["OH"], "preceding": []}}]
    now, later = plan(jobs, contexts_of, set(), False)
    assert len(now) == len(contexts_of("KG")) and later == []
    now2, _ = plan(jobs, contexts_of, set(), False)
    assert len(now2) == len(now)


def test_an_old_jobs_file_without_ctx_bakes_every_context_now():
    plan = lift("line_bake_plan")
    now, later = plan([{"key": "t", "i": 1, "class": "H"}], contexts_of, set(), True)
    assert len(now) == len(contexts_of("H")) and later == []


def test_a_582_row_turned_line_asks_no_more_now_than_its_jobs():
    """talk-45L-true (582 rows) measured 60,400 jobs a bake with every context; the own-context plan asks one per job, once."""
    line_jobs, plan = lift("line_jobs"), lift("line_bake_plan")
    rows, ticks = _line()
    ctx_at = lambda t, c: ({"following": ["OH"], "preceding": []} if c in INHERIT else None)  # noqa: E731
    jobs = line_jobs(rows, ticks, _class_at(rows), None, ctx_at)
    rec = [dict({"key": j[0], "i": j[1], "class": j[2]}, ctx=j[4]) for j in jobs]
    done = set()
    now, later = plan(rec, contexts_of, done, True)
    old_now, _ = plan(rec, contexts_of, set(), False)
    assert len(now) == len(rec)
    assert len(old_now) > 3 * len(now)
    for _ in range(22):                        # 23 passes of a drill
        n2, l2 = plan(rec, contexts_of, done, True)
        assert n2 == [] and l2 == []


# ---- (3) the build fits its budget ----

def test_size_sweep_keeps_hub_loops_and_fits_the_rest():
    size_sweep = lift("size_sweep")
    jobs = {"listen": 100, "scroll": 100, "talk-a": 50, "talk-b": 50, "talk-c": 50}
    kept, cut, need = size_sweep(list(jobs), jobs.get, 1.0, 230.0, keep=["listen", "scroll"])
    assert kept == ["listen", "scroll"] and cut == ["talk-a", "talk-b", "talk-c"] and need == 200.0
    kept, cut, need = size_sweep(list(jobs), jobs.get, 1.0, 300.0, keep=["listen", "scroll"])
    assert kept == ["listen", "scroll", "talk-a", "talk-b"] and cut == ["talk-c"]


def test_his_library_does_not_fit_twenty_gigabytes():
    size_sweep = lift("size_sweep")
    per_clip = {"c%02d" % n: 863770 // 41 for n in range(41)}
    kept, cut, need = size_sweep(sorted(per_clip), per_clip.get, 84 * 1024.0, 20 * (1 << 30), keep=["c00", "c01"])
    assert cut and need <= 20 * (1 << 30)


def test_make_room_keeps_a_print_written_recently(tmp_path):
    import mouth_patch_disk as mpd
    base = tmp_path / "patch"
    live, other = base / "live", base / "other"
    for d in (live, other):
        (d / "ab").mkdir(parents=True)
    (other / "ab" / "x.mpt").write_bytes(b"0" * 4096)
    tier = mpd.DiskTier.__new__(mpd.DiskTier)
    tier.base, tier.dir, tier.env, tier.log, tier.cfg = base, live, {"HOUSE_MOUTH_PATCH_DROP_IDLE_H": "24"}, (lambda m: None), {}
    tier.used, tier.cap = 4096, 4096
    assert tier.make_room(1024) is False and other.exists()          # written a moment ago: another conductor may be using it
    old = time.time() - 3 * 86400
    for p in (other, other / "ab", other / "ab" / "x.mpt"):
        os.utime(p, (old, old))
    assert tier.make_room(1024) is True and not other.exists()        # idle three days: dead, dropped as before
    tier.env = {"HOUSE_MOUTH_PATCH_DROP_IDLE_H": "0"}
    (other / "ab").mkdir(parents=True)
    (other / "ab" / "x.mpt").write_bytes(b"0" * 4096)
    tier.used = 4096
    assert tier.make_room(1024) is True                               # the kill: any other print goes, as before


def test_the_idle_hours_dial_lives_in_config_with_its_measurement():
    cfg = json.loads((ROOT / "config" / "mouth-patch.json").read_text(encoding="utf-8"))
    import mouth_patch_disk as mpd
    assert cfg["drop_idle_hours"] == 24 and len(cfg["_drop_idle_hours_why"]) > 60
    assert mpd.drop_idle_hours({}, cfg) == 24.0 and mpd.drop_idle_hours({"HOUSE_MOUTH_PATCH_DROP_IDLE_H": "0"}, cfg) == 0.0


# ---- (1) one painter per physical core, machine-wide ----

def _cores(n=16):
    return [(c, c + n) for c in range(n)]


def _fresh(pc):
    pc._PLANS.clear()
    for f in list(pc._CLAIMS.values()):
        f.close()
    pc._CLAIMS.clear()


def test_two_benches_never_share_a_player_core_and_never_take_the_walls(tmp_path):
    import paint_cores as pc
    _fresh(pc)
    env = {"HOUSE_PAINT_CORES": "auto", "HOUSE_CONDUCTOR_ROLE": "bench", "HOUSE_PAINT_CORES_CLAIM_DIR": str(tmp_path)}
    a = pc.plan(env, _cores())
    pc._PLANS.clear()                       # a second process: its own plan, the first one's locks still held
    held = dict(pc._CLAIMS)
    pc._CLAIMS.clear()
    b = pc.plan(env, _cores())
    assert a["player"] != b["player"]
    for p in (a, b):
        assert p["player"].isdisjoint({14, 30, 15, 31}) and p["wall"] is None
    pc._CLAIMS.update(held)
    _fresh(pc)


def test_the_wall_keeps_its_reserved_cores_after_a_bench_started(tmp_path):
    import paint_cores as pc
    _fresh(pc)
    bench = pc.plan({"HOUSE_PAINT_CORES": "auto", "HOUSE_CONDUCTOR_ROLE": "bench", "HOUSE_PAINT_CORES_CLAIM_DIR": str(tmp_path)}, _cores())
    held = dict(pc._CLAIMS)
    pc._CLAIMS.clear()
    pc._PLANS.clear()
    wall = pc.plan({"HOUSE_PAINT_CORES": "auto", "HOUSE_PAINT_CORES_CLAIM_DIR": str(tmp_path)}, _cores())
    assert wall["player"] == {14, 30} and wall["wall"] == {15, 31}
    assert bench["player"].isdisjoint(wall["player"] | wall["wall"])
    pc._CLAIMS.update(held)
    _fresh(pc)


def test_claim_off_is_todays_one_reserved_pair_for_everyone(tmp_path):
    import paint_cores as pc
    _fresh(pc)
    env = {"HOUSE_PAINT_CORES": "auto", "HOUSE_CONDUCTOR_ROLE": "bench", "HOUSE_PAINT_CORES_CLAIM": "0", "HOUSE_PAINT_CORES_CLAIM_DIR": str(tmp_path)}
    assert pc.plan(env, _cores())["player"] == {14, 30}
    assert pc.plan(dict(env), _cores())["player"] == {14, 30}
    _fresh(pc)


def test_given_cores_without_a_claim_dir_take_no_lock():
    import paint_cores as pc
    _fresh(pc)
    p = pc.plan({"HOUSE_PAINT_CORES": "auto", "HOUSE_CONDUCTOR_ROLE": "bench"}, _cores())
    assert p["player"] == {14, 30} and not pc._CLAIMS


# ---- a played line bakes while she speaks ----

def test_the_build_is_flagged_not_stopped_while_she_speaks():
    """HOUSE_MOUTH_PREBAKE_LINES_ON_AIR (default on): the paint writes <disk dir>/on-air instead of SIGSTOP; the sweep waits on the flag
    and bakes played lines meanwhile; the kill keeps the SIGSTOP."""
    hold = next(n for n in TREE.body if isinstance(n, ast.FunctionDef) and n.name == "mouth_patch_prefill_hold")
    body = ast.get_source_segment(SRC, hold)
    assert body.index("PREBAKE_LINES_ON_AIR") < body.index("signal.SIGSTOP")       # the flag path returns before any stop
    assert 'os.environ.get("HOUSE_MOUTH_PREBAKE_LINES_ON_AIR", "0")' in SRC         # dark: the build is stopped on air, as on main
    main = ast.get_source_segment(SRC, next(n for n in TREE.body if isinstance(n, ast.FunctionDef) and n.name == "mouth_patch_prefill_main"))
    assert "while on_air_flag.exists():" in main
    wait = main[main.index("while on_air_flag.exists():"):][:600]
    assert "bake_line_jobs(k)" in wait and "bake_later" not in wait                 # only a line's own contexts while she speaks
    assert "on_air_flag.unlink(missing_ok=True)" in main                            # a flag left by a conductor that died on air
