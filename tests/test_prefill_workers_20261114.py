"""THE BUILD'S WORKERS AND ITS CONTENT DONE LIST (house-rails-77 for house-rails-38, 2026-11-14).
Workers: disjoint round-robin shares, memory-gated, own CPU scope, his line and the asked list for the child alone, a budget share and a
progress file of their own. Done list: a done clip carries its content epoch and re-opens when that moves (never on a save that changes nothing)."""
from _patch_not_dials import not_dials_text  # the tuple read as Python (f9 11-24)
import ast
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
TREE = ast.parse(SRC)
FUNCS = {n.name: n for n in TREE.body if isinstance(n, ast.FunctionDef)}
sys.path.insert(0, str(ROOT / "lib"))


def _load(*names, extra=None):
    ns = {"os": os, "time": time, "Path": Path, "json": json}
    ns.update(extra or {})
    for n in TREE.body:
        tg = n.targets if isinstance(n, ast.Assign) else ([n.target] if isinstance(n, ast.AnnAssign) else [])
        if any(getattr(t, "id", "") in ("PREBAKE_WORKERS", "PREBAKE_WORKER_MIN_GB", "_FILE_DIGESTS", "_LOCK_NOT_PAINT") for t in tg):
            exec(compile(ast.Module([n], []), "c", "exec"), ns)
    for name in names:
        exec(compile(ast.Module([FUNCS[name]], []), "c", "exec"), ns)
    return ns


def test_workers_share_the_clips_without_overlap():
    f = _load("prefill_partition")["prefill_partition"]
    loops = ["boot", "listen", "a", "b", "c", "d", "e"]
    parts = [f(loops, w, 3) for w in range(3)]
    assert sorted(sum(parts, [])) == sorted(loops)                         # every clip once
    assert all(not (set(x) & set(y)) for i, x in enumerate(parts) for y in parts[i + 1:])
    assert parts[0][0] == "boot" and parts[1][0] == "listen"               # her first loops spread over the processes
    assert f(loops, 0, 1) == loops                                         # no workers: the child keeps the whole list


def test_a_worker_starts_only_with_memory_for_it():
    ns = _load("prefill_worker_count")
    f = ns["prefill_worker_count"]
    assert f(2, avail_gb=40.0) == 2
    assert f(2, avail_gb=15.0) == 1                                        # 8 GB left over + 6 GB a worker
    assert f(2, avail_gb=10.0) == 0
    assert f(0, avail_gb=80.0) == 0                                        # the kill


def test_the_done_epoch_moves_on_content_never_on_a_touch(tmp_path):
    import hashlib

    class MP:
        @staticmethod
        def code_print():
            return "print"

        @staticmethod
        def digest(*parts):
            return hashlib.blake2b(repr(parts).encode(), digest_size=10).digest()
    bd = tmp_path
    ns = _load("_file_digest", "_lock_paint_digest", "_clip_cell_test", "_clip_rows_digest", "clip_bake_epoch",
               extra={"mouth_patch": MP, "bank_dir": lambda k: bd})
    (bd / "clip-k.playlist.json").write_text('{"frames": [1]}')
    (bd / "clip-k.head.json").write_text("[]")
    (bd / "mouth-turn.json").write_text('{"cuts": 1}')
    (bd / "mouth-dials.json").write_text('{"edge_s": 1.0, "locked": "a"}')

    class Lib:
        rows = {"k": {"file": "clip-k.mp4"}}
    e0 = ns["clip_bake_epoch"]("k", Lib)
    t = time.time() + 5
    for f in ("clip-k.playlist.json", "mouth-turn.json", "mouth-dials.json"):
        os.utime(bd / f, (t, t))                                           # a save that changes nothing
    assert ns["clip_bake_epoch"]("k", Lib) == e0
    (bd / "mouth-turn.json").write_text('{"cuts": 2}')                    # his cuts save that changes a cut
    e1 = ns["clip_bake_epoch"]("k", Lib)
    assert e1 != e0
    (bd / "clip-k.playlist.json").write_text('{"frames": [2]}')           # the clip's own sidecar
    assert ns["clip_bake_epoch"]("k", Lib) != e1
    (bd / "clip-k.playlist.json").write_text('{"index": {"forward/0/MBP": "t"}, "frames": [{"i": 0, "yaw": 2.0}]}')
    e2 = ns["clip_bake_epoch"]("k", Lib)
    (bd / "mouth-pins.json").write_text('{"cells": {"lib/down/MBP": {"rows": [1]}}}')      # a pin at a station this clip never wears
    assert ns["clip_bake_epoch"]("k", Lib) == e2
    (bd / "mouth-pins.json").write_text('{"cells": {"lib/forward/MBP": {"rows": [1]}}}')   # a pin on a cell it wears: it re-opens
    e3 = ns["clip_bake_epoch"]("k", Lib)
    assert e3 != e2
    (bd / "mouth-dials.clips.json").write_text('{"clips": {"other": {"dials": {"edge_s": 2}}}}')   # no set of its own: any set moves it
    e4 = ns["clip_bake_epoch"]("k", Lib)
    assert e4 != e3
    (bd / "mouth-dials.clips.json").write_text('{"clips": {"other": {"dials": {"edge_s": 2}}, "k": {"dials": {"edge_s": 1}}}}')
    e5 = ns["clip_bake_epoch"]("k", Lib)
    (bd / "mouth-dials.clips.json").write_text('{"clips": {"other": {"dials": {"edge_s": 3}}, "k": {"dials": {"edge_s": 1}}}}')
    assert ns["clip_bake_epoch"]("k", Lib) == e5                                            # its own set stands: another clip's save leaves it
    (bd / "clip-other.playlist.json").write_text("{}")                    # another clip's sidecar: not this clip's epoch
    assert ns["clip_bake_epoch"]("k", Lib) == ns["clip_bake_epoch"]("k", Lib)


def test_the_build_keeps_his_line_and_the_asked_list_for_the_child():
    body = ast.get_source_segment(SRC, FUNCS["mouth_patch_prefill_main"])
    assert "prefill_partition(loops, _w, _n)" in body
    assert "if not (PREBAKE_ALL and PREBAKE_LINES) or (_w != 0 and not LINE_SHARE):" in body  # want-jobs: child alone unless LINE_SHARE (default off)
    assert "if (PREBAKE_ALL and _w == 0) else []" in body                         # want.txt: the child alone
    assert 'st.setdefault("epochs", {})[k] = clip_bake_epoch(k, lib)' in body
    assert "reopen_moved()" in body and "PREBAKE_REOPEN_S" in body


def test_workers_get_their_own_scope_and_the_bench_respawns_a_dead_one():
    spawn = ast.get_source_segment(SRC, FUNCS["_prefill_spawn"])
    assert '"systemd-run", "--user", "--scope"' in spawn and "CPUQuota=%s" in spawn and "HOUSE_MOUTH_PREFILL_SHARE" in spawn
    watch = ast.get_source_segment(SRC, FUNCS["_prefill_watch"])
    assert "p.returncode == 0" in watch and "min(600.0" in watch


def test_no_build_switch_is_a_key_part():
    nd = not_dials_text(SRC)
    for n in ("LINE_FIRST", "SWEEP_YIELD_S", "SWEEP_OFF", "LAST_AIR_FLAG", "SWEEP_OFF_FLAG", "PREBAKE_WORKERS", "PREBAKE_WORKER_QUOTA",
              "PREBAKE_WORKER_MIN_GB", "PREBAKE_REOPEN", "PREBAKE_REOPEN_S", "PREBAKE_RESPAWN"):
        assert '"%s"' % n in nd, n


def test_each_worker_writes_its_own_progress_and_the_view_sums_them(tmp_path, monkeypatch):
    import importlib
    import mouth_patch_disk as D
    importlib.reload(D)
    d = tmp_path / "printA"
    for w, jobs in ((0, 10), (1, 5), (2, 7)):
        monkeypatch.setenv("HOUSE_MOUTH_PREFILL_WORKER", str(w))
        t = D.DiskTier.__new__(D.DiskTier)
        t.dir, t.used, t.cap, t.env = d, 0, 0, dict(os.environ)
        t.progress({"total": 100, "jobs_done": jobs, "painted": jobs, "had": 0, "loops": ["c%d" % w], "loops_done": []})
    assert sorted(x.name for x in d.glob("progress*.json")) == ["progress-w1.json", "progress-w2.json", "progress.json"]
    assert not list(d.glob(".*tmp"))
    monkeypatch.setattr(D, "root", lambda home=None: tmp_path)
    v = D.progress_view()
    assert v["jobs_done"] == 22 and v["total"] == 300 and v["workers"] == 2


def test_a_worker_gets_a_share_of_the_room(tmp_path, monkeypatch):
    import mouth_patch_disk as D
    monkeypatch.setattr(D, "_dir_bytes", lambda p: 10)
    monkeypatch.setattr(D, "cap_bytes", lambda free, used, cfg=None, env=None: 1000)
    t = D.DiskTier.__new__(D.DiskTier)
    t.base, t.cfg = tmp_path, {}
    t.env = {"HOUSE_MOUTH_PREFILL_SHARE": "3"}
    t.size_up()
    assert t.cap == 10 + (1000 - 10) // 3
    t.env = {}
    t.size_up()
    assert t.cap == 1000


def test_the_sweep_bakes_every_row_a_line_can_wear():
    """02:1x: a fully swept forward-2 missed 46 of 248 line keys - the @narrow / @setup rows a hold never wears. paint_variants lists them; the
    sweep bakes each, only where the clip's playlist has the row."""
    import types
    mv = types.SimpleNamespace(LOOK_OF={"EE": "wide", "EH": "wide", "WOO": "narrow", "OH": "narrow", "R": "narrow"}, heir_of=lambda c: c)
    sys.modules["mouth_viseme"] = mv
    try:
        ns = _load("paint_variants", extra={"NARROW_LIVE": True, "STAGE5": True, "STAGE5_FIRST": ("EE", "EH"), "STAGE5_LAST": ("WOO",)})
        f = ns["paint_variants"]
        assert f("FV", {"FV", "FV@narrow"}) == [(None, None), ("narrow", None)]
        assert f("FV", {"FV"}) == [(None, None)]                                  # no row, no variant
        assert f("EH", {"EH", "EH@setup"}) == [(None, "normal"), (None, "setup")]
        assert f("EE", {"EE"}) == [(None, None)]
        assert ("narrow", None) in f("R", None) and f("rest", None) == [(None, None)]
    finally:
        sys.modules.pop("mouth_viseme", None)
    body = ast.get_source_segment(SRC, FUNCS["mouth_patch_prefill_main"])
    assert "variants = paint_variants(c, rows_of(k)) if PREBAKE_VARIANTS else [(None, None)]" in body
    assert "for lo_, sg_ in variants:" in body and "ph._look_override, ph._stage_override = lo_, sg_" in body
    assert '"PREBAKE_VARIANTS"' in not_dials_text(SRC)


def test_the_paint_never_waits_on_a_spoken_line_only():
    """B (house-rails-38 11-14): a miss on a spoken line, while cold paints cost more than a budget, hands back the last picture and counts
    'deferred'; a hold, a held / scrubbed frame and the build paint in place; never more than PAINT_DEFER_RUN rows in a row."""
    import types
    ns = _load(extra={})
    cls_src = SRC.split("    def _may_defer(self) -> bool:", 1)[1].split("\n    def ", 1)[0]
    fn = "def _may_defer(self) -> bool:" + cls_src
    stats = {}
    g = {"os": os, "SCRUB": {"frame": None}, "DRILL": {}, "PAINT_DEFER_RUN": 3, "mouth_patch": types.SimpleNamespace(stats=stats),
         "PAINT_AHEAD": False, "_AHEAD": {}}   # the paint ahead (ed 11-21) reads these; off = its default (f9 11-24)
    exec(compile(fn, "c", "exec"), g)
    f = g["_may_defer"]
    me = types.SimpleNamespace(mouth=types.SimpleNamespace(force_class=None, force=None, speaking=True), _defer_run=0, _cold_ms=None)
    assert f(me) is True                                                    # a spoken line, cold cost unknown
    me._cold_ms = 12.0
    assert f(me) is False                                                   # cold paints fit the budget: paint in place
    me._cold_ms = 300.0; me._defer_run = 3
    assert f(me) is False                                                   # the run cap: her film never freezes for a line
    assert stats.get("forced_cold") == 1                                    # ... and the readout says the cap forced a cold paint
    me._defer_run = 0; me.mouth.force_class = "AH"
    assert f(me) is False                                                   # a hold builds in place
    me.mouth.force_class = None; g["SCRUB"]["frame"] = 10
    assert f(me) is False                                                   # a scrubbed frame builds in place
    g["SCRUB"]["frame"] = None
    os.environ["HOUSE_MOUTH_PATCH_CHILD"] = "1"
    try:
        assert f(me) is False                                               # the build never defers
    finally:
        del os.environ["HOUSE_MOUTH_PATCH_CHILD"]
    kept = SRC.split("    def _kept_frame(self", 1)[1].split("\n    def ", 1)[0]
    assert kept.index("if got is None and PAINT_NEVER_WAITS and self._may_defer():") < kept.index("out = self._paste_head(base, box, tile, lip, rel)")
    assert '("deferred", self.key, int(self.i))' in kept and 'mouth_patch.stats["deferred"]' in kept
    assert '"deferred": 0' in SRC and '"PAINT_NEVER_WAITS"' in not_dials_text(SRC)
