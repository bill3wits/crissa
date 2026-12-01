"""PAINT AHEAD OFF = TODAY'S BUILD (house-rails-ed 2026-11-21; the foreman house-rails-ff's hard condition: every change to the build's scheduling
is taken ONLY when HOUSE_MOUTH_PAINT_AHEAD is on; with it off the line-bake poll, LINE_SHARE, the workers' jobs and the job order are exactly
today's for every library, tile libraries included).
  1. the job rows a played line writes (want-jobs.jsonl) on a fixed TILE line are row for row those of the branch's parent (ec28e803b, before the
     job-row helpers were shared with the paint ahead): tests/data/paint_ahead_off_flush_tile_line.json was written by that parent's
     _line_jobs_flush on the same line;
  2. the build (mouth_patch_prefill_main, its line bake, poll, sweep and job order) and the on-air hold, with every block marked
     `# >>> PAINT_AHEAD` ... `# <<< PAINT_AHEAD` taken out, are byte for byte their text before the paint ahead (sha256), and every such block
     is entered only under PAINT_AHEAD."""
import hashlib
import json
import os
import re
import sys
import tempfile
import types
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
SRC = (ROOT / "scripts" / "house-conductor.py").read_text()
BEFORE = {"mouth_patch_prefill_main": "17d44e5c13f92e70cea1185eda4f0a30a014191aa607181420d6a269d279a47a",
          "mouth_patch_prefill_hold": "330730fd7cefd80f3a38b420b2084c95a02b233ad4f35b34418a61510051407d"}
MARKED = re.compile(r"\n[ \t]*# >>> PAINT_AHEAD\n.*?\n[ \t]*# <<< PAINT_AHEAD(?=\n)", re.S)


def _fn(name):
    i = SRC.index("def %s(" % name)
    return SRC[i:SRC.index("\ndef ", i + 1)]


def _flush_rows(src: str) -> list:
    from conductor import viseme_at, coming_classes
    from mouth_viseme import viseme_of, CLASSES_V3, is_inheriting, CLASS_INDEX
    g = {"os": os, "json": json, "np": np, "Path": Path, "viseme_at": viseme_at, "coming_classes": coming_classes, "viseme_of": viseme_of,
         "mouth_is_inheriting": is_inheriting, "MOUTH_CLASSES_V3": CLASSES_V3, "NARROW_LIVE": True, "PREBAKE_LINE_CTX": True, "LINE_ROLE": True,
         "_MASK_LIVE": False, "_MASK_LIVE_SOLVE": False, "_MASK_LIVE_TABLE": "", "_LAST_LINE_JOBS": []}
    for n in ["narrow_look", "line_jobs", "_line_jobs_flush"] + [n for n in ("_line_job_fns", "_job_row") if ("def %s(" % n) in src]:
        i = src.index("def %s(" % n)
        exec(compile(src[i:src.index("\ndef ", i + 1)], n, "exec"), g)          # noqa: S102
    seq = (["rest-open"] * 3 + ["OH"] * 4 + ["KG"] * 2 + ["EE"] * 5 + ["TDN"] * 2 + ["Ah"] * 6 + ["MBP"] * 3 + ["L"] * 2 + ["EH"] * 4 + ["SH/CH"] * 3
           + ["R"] * 4 + ["rest-open"] * 3)
    rows = [[100.0 + 0.02 * k, 0.5, CLASS_INDEX[c]] for k, c in enumerate(seq)]
    ticks = [(100.0 + 0.0417 * k, "crissa-phone-listen", 30 + k) for k in range(32)]
    d = tempfile.mkdtemp()
    g["mouth_patch"] = types.SimpleNamespace(disk=types.SimpleNamespace(dir=d))
    g["_LINE_REC"] = {"air": 100.0, "ticks": ticks, "rows": {float(r[0]): r for r in rows}, "seen_list": None, "roles": {"crissa-phone-listen": "loop"}}
    g["_line_jobs_flush"]()
    p = Path(d) / "want-jobs.jsonl"
    return [json.loads(ln) for ln in p.read_text().splitlines()] if p.exists() else []


def test_a_tile_lines_job_rows_are_the_parents_row_for_row():
    want = json.loads((ROOT / "tests" / "data" / "paint_ahead_off_flush_tile_line.json").read_text())["rows"]
    got = _flush_rows(SRC)
    assert len(want) == 55 and got == want


def test_the_build_with_the_paint_ahead_blocks_taken_out_is_todays_byte_for_byte():
    for name, sha in BEFORE.items():
        assert hashlib.sha256(MARKED.sub("", _fn(name)).encode()).hexdigest() == sha, name


def test_every_paint_ahead_block_in_the_build_is_entered_only_under_the_switch():
    body = _fn("mouth_patch_prefill_main")
    blocks = re.findall(r"# >>> PAINT_AHEAD\n(.*?)\n[ \t]*# <<< PAINT_AHEAD", body, re.S)
    assert len(blocks) == 7
    for b in blocks:
        first = b.strip().splitlines()[0].strip()
        assert (first.startswith("if PAINT_AHEAD") or first.startswith("ahead_pending: list = []") or first.startswith("# A PAINT-AHEAD WORKER")
                or first.startswith("if _ahead_prio")), first
    nested = [b for b in blocks if b.strip().startswith("ahead_pending")][0]
    assert "def bake_line_jobs_ahead(" in nested                      # defined there, called only from an `if PAINT_AHEAD:` block
    calls = [m.start() for m in re.finditer(r"return bake_line_jobs_ahead\(cur_key\)", body)]
    assert len(calls) == 1 and "if PAINT_AHEAD:\n            return bake_line_jobs_ahead(cur_key)" in body


def test_the_ahead_bake_is_the_workers_nearest_first_passed_rows_dropped():
    nested = _fn("mouth_patch_prefill_main")
    b = nested[nested.index("def bake_line_jobs_ahead("):nested.index("# <<< PAINT_AHEAD", nested.index("def bake_line_jobs_ahead("))]
    assert "(_w == 0 and _n > 1)" in b and "line_share_mine(x[1], _w - 1, _n - 1)" in b
    assert "ahead_pending.sort(key=lambda tx: tx[0])" in b and "< now_ - 0.05" in b and "AHEAD_SLICE" in b


def test_a_raw_blob_reads_back_pixel_for_pixel_and_webp_stays_the_default():
    import mouth_patch_disk as MPD
    rng = np.random.default_rng(3)
    roi = rng.integers(0, 256, (230, 300, 3), dtype=np.uint8)
    dig = bytes(range(16))
    assert MPD.RAW_BLOBS is False
    blob, enc = MPD.encode_blob(dig, roi)
    assert enc == "webp"
    MPD.RAW_BLOBS = True
    try:
        rblob, renc = MPD.encode_blob(dig, roi)
    finally:
        MPD.RAW_BLOBS = False
    assert renc == "raw"
    for b, e in ((blob, enc), (rblob, renc)):
        bd, back = MPD.decode_blob(b, e, roi.shape, roi.dtype.str)
        assert bd == dig and np.array_equal(back, roi)


def test_the_raw_write_is_set_only_around_the_ahead_bake():
    body = _fn("mouth_patch_prefill_main")
    blk = body[body.index("def bake_ahead("):body.index("# <<< PAINT_AHEAD", body.index("def bake_ahead("))]
    assert "mouth_patch_disk.RAW_BLOBS = True" in blk and "mouth_patch_disk.RAW_BLOBS = False" in blk.split("finally:")[1]
    assert SRC.count("RAW_BLOBS = True") == 1


def test_a_played_lines_raw_patches_are_dropped_and_a_tile_lines_survive(tmp_path):
    import mouth_patch_disk as MPD
    import mouth_patch as MPt
    tier = MPD.DiskTier("print-x", home=str(tmp_path), log=lambda *a: None, env={"HOUSE_MOUTH_PATCH_DISK_GB": "1"})
    rng = np.random.default_rng(5)
    base = rng.integers(0, 256, (120, 160, 3), dtype=np.uint8)

    def entry(seed):
        out = base.copy()
        out[30:80, 40:110] = np.random.default_rng(seed).integers(0, 256, (50, 70, 3), dtype=np.uint8)
        return MPt.entry_of(base, out, {})
    MPD.RAW_WRITTEN.clear()
    assert tier.put(b"tile-line-key-000001", entry(1))                 # a tile line's patch: webp, never recorded
    MPD.RAW_BLOBS = True
    try:
        assert tier.put(b"played-line-key-0001", entry(2))             # a played line's patch, raw
        assert tier.put(b"overwritten-key-0001", entry(3))             # raw, then taken over by a later webp write (a take's sweep)
    finally:
        MPD.RAW_BLOBS = False
    assert tier.put(b"overwritten-key-0001", entry(4))
    assert len(MPD.RAW_WRITTEN) == 2
    n, freed = MPD.drop_raw_written(tier, 0.0)
    assert n == 2 and freed > 0 and not MPD.RAW_WRITTEN
    assert not tier.path(b"played-line-key-0001").exists()
    assert tier.path(b"tile-line-key-000001").exists() and tier.path(b"overwritten-key-0001").exists()
    MPD.RAW_WRITTEN.clear()


def test_the_drop_runs_only_in_the_ahead_bake():
    body = _fn("mouth_patch_prefill_main")
    assert body.count("drop_raw_written(") == 2
    blk = body[body.index("def bake_line_jobs_ahead("):body.index("def bake_ahead(")]
    assert "drop_raw_written(disk, 0.0)" in blk and "drop_raw_written(disk, AHEAD_DROP_S)" in blk



def test_the_priority_block_keeps_the_lowering_lines_and_skips_them_only_for_an_ahead_worker():
    body = _fn("mouth_patch_prefill_main")
    i = body.index("_ahead_prio = PAINT_AHEAD and int(os.environ.get(\"HOUSE_MOUTH_PREFILL_WORKER\", \"0\") or 0) >= 1")
    j = body.index("os.sched_setscheduler(0, os.SCHED_IDLE, os.sched_param(0))", i)
    k = body.index("os.nice(19)", j)
    r = body.index("os.sched_setscheduler, os.nice = _ahead_real", k)
    assert i < j < k < r                                   # skip, the two unedited lowering lines, restore


def _exec(names, g):
    for n in names:
        i = SRC.index("def %s(" % n)
        exec(compile(SRC[i:SRC.index("\ndef ", i + 1)], n, "exec"), g)          # noqa: S102
    return g


def test_the_plain_horizon_follows_the_measured_solve():
    g = _exec(["ahead_near_s"], {"AHEAD_NEAR_S": 1.2})
    f = g["ahead_near_s"]
    assert f(None) == 1.2 and f(0.5) == 1.2                         # a quick solve: the fixed horizon
    assert abs(f(1.1) - 1.95) < 1e-9                                 # 1.1 s under load: rows to 1.95 s go out plain, before the solve
    assert f(5.0) == 3.0 and f("x") == 1.2


def test_a_row_written_early_as_its_plain_shape_is_never_left_stale():
    # the near rows are frozen as their plain shape (None) BEFORE the solve, and the solve fills only rows not yet frozen; the first job written
    # for a (frame, class) fixes the mix the glass asks with, so a later solved job for the same pair is rewritten to it, never the other way
    w = SRC[SRC.index("        def _write(sn=snap, d_=d):"):SRC.index("threading.Thread(target=_write")]
    near, solve = w.index("fz.setdefault(round(float(r[0]), 4), None)"), w.index("fz[k_] = mask_live_line_mix(")
    assert near < solve and "if k_ not in fz:" in w[near:solve + 80]
    assert w.index('open(Path(d_) / "want-jobs.jsonl", "a"') < solve                          # the early rows are on disk before the solve runs
    g = _exec(["_ahead_fc_mix"], {"_AHEAD": {}})
    early = ("crissa-phone-listen", 12, "EE", "", {"__mask_mix": {}}, 100.0)
    solved = ("crissa-phone-listen", 12, "EE", "", {"__mask_mix": {"EE": 0.7, "EH": 0.3}}, 100.02)
    assert g["_ahead_fc_mix"](early) == early
    assert g["_ahead_fc_mix"](solved)[4]["__mask_mix"] == {}                                   # same picture key as the early job
    assert g["_AHEAD"]["frozen_fc"][("crissa-phone-listen", 12, "EE")] == {}


def test_the_exact_count_puts_closed_rest_out_of_the_share_and_keeps_rest_open_in():
    i = SRC.index("class SemiCount:")
    g = {"PAINT_AHEAD": True, "json": json, "time": __import__("time"), "_SKIP_LOG": "", "lip_clock_line": lambda c: "",
         "_deferred_now": lambda *a: 0}
    rows = [[10.0 + 0.02 * k, 0.5, c] for k, c in enumerate([5, 5, 0, 0, 18, 5])]          # 0 = rest, 18 = rest-open
    g["hop_pts_at"] = lambda fr, t: next((float(r[0]) for r in reversed(fr) if float(r[0]) <= t), None)
    ph = types.SimpleNamespace(_paint_src={}, _branch_dbg={"branch": "test"})
    g["STATE"] = {"playhead": ph}
    exec(compile(SRC[i:SRC.index("\nSEMIS = SemiCount()", i)], "SemiCount", "exec"), g)          # noqa: S102
    sc = g["SemiCount"]()
    sc.cur = {"air_at": 10.0}
    sc._semi = 0.02
    m = types.SimpleNamespace(frames=rows)
    t0 = __import__("time").time()
    for k, how in enumerate(["hit", "hit", None, None, None, "hit"]):
        ph._paint_src = {"how": how, "at": __import__("time").time()} if how else {}
        rows[k][0] = t0 + 1.0 + 0.02 * k                                                     # every row's time still ahead: shown on time
    for k, how in enumerate(["hit", "hit", None, None, None, "hit"]):
        ph._paint_src = {"how": how, "at": __import__("time").time()} if how else {}
        sc.tick_paint(m, rows[k][0])
    x = sc.rows_exact(sc.cur)
    assert x["no mouth by rule"] == 2 and x["other"] == 1 and x["new on time"] == 3
    assert x["new_on_time_share"] == round(3 / 4, 4)                                           # 6 rows, 2 closed rest out; rest-open stays in


def test_the_glass_holds_a_queued_row_only_under_the_switch_and_only_so_long():
    i = SRC.index("    def _may_defer(self)")
    body = SRC[i:SRC.index("\n    def ", i + 10)]
    blk = re.findall(r"# >>> PAINT_AHEAD\n(.*?)\n[ \t]*# <<< PAINT_AHEAD", body, re.S)
    assert len(blk) == 1 and blk[0].strip().startswith("if PAINT_AHEAD and int(getattr(self, \"_defer_run\", 0)) < AHEAD_DEFER_MAX and ahead_queued(")
    off = MARKED.sub("", body)                                   # without the block: today's run cap, word for word
    assert 'mouth_patch.stats["forced_cold"] = int(mouth_patch.stats.get("forced_cold", 0)) + 1' in off and "ahead_queued" not in off
    g = _exec(["ahead_queued"], {"_AHEAD": {"frozen_fc": {("crissa-phone-listen", 12, "EE"): {}}}})
    assert g["ahead_queued"]("crissa-phone-listen", 12, "EE") and not g["ahead_queued"]("crissa-phone-listen", 13, "EE")
    assert not g["ahead_queued"]("crissa-phone-listen", "x", "EE")


def test_the_prime_runs_only_with_the_arm_and_never_raises():
    import threading as _th
    import time as _tm
    g = _exec(["ahead_prime"], {"AHEAD_PRIME": True, "_MASK_LIVE": False, "threading": _th, "time": _tm})
    started = []
    g["threading"] = types.SimpleNamespace(Thread=lambda **k: started.append(k) or types.SimpleNamespace(start=lambda: None))
    g["ahead_prime"](types.SimpleNamespace(key="k", lib=None))
    assert started == []                                          # no live arm: nothing read
    assert "except Exception as e:  # noqa: BLE001 - a prime never stops a paint" in _fn("ahead_prime")


def test_the_patch_keys_names_are_the_parents_no_paint_ahead_setting_in_any_mouth_key():
    import subprocess
    par = subprocess.run(["git", "show", "rb-live-arm-20261121:scripts/house-conductor.py"], cwd=ROOT, capture_output=True, text=True)
    if par.returncode != 0:
        import pytest
        pytest.skip("the branch's rollback tag is not in this checkout")
    import ast

    def names(src):
        tree = ast.parse(src)
        excl = set()
        g = set()
        for node in tree.body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                n = node.targets[0].id
                if n == "_PATCH_NOT_DIALS":
                    excl = set(ast.literal_eval(node.value))
                elif n.isupper() and not n.startswith("_"):
                    g.add(n)
        return {n for n in g if n not in excl}
    new = names(SRC) - names(par.stdout)
    assert not new, sorted(new)
