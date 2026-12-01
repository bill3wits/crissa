"""1c + the User 2026-11-08, "on time, cold AND warm": on a fresh bench the first held paint of a cold clip waited seconds. Measured with a wall-clock sampler: (1) the boot warm pool (Library.warm) decoded
every pooled clip flat out and starved the playhead; (2) the first held paint of a cold clip spent 0.8 s in Playhead._edge_stat decoding the whole film. Fixes: the pool runs at nice 19 with a 25 % duty
cycle (HOUSE_WARM_LOW=0 kills it); the film's edge stat is computed once per key, in a prefetch thread at clip entry, and the paint thread waits for that same compute (HOUSE_EDGE_PREFETCH=0 kills it).
The methods are lifted out of scripts/house-conductor.py by AST and run on fakes (the module itself starts a conductor on import)."""
import ast
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
TREE = ast.parse(SRC)


def method(cls: str, name: str) -> str:
    for n in TREE.body:
        if isinstance(n, ast.ClassDef) and n.name == cls:
            for m in n.body:
                if isinstance(m, ast.FunctionDef) and m.name == name:
                    return "\n".join(l[4:] if l.startswith("    ") else l for l in ast.get_source_segment(SRC, m).splitlines())
    raise AssertionError("%s.%s not found" % (cls, name))


def lift(cls, name, **ns):
    import os
    g = dict(threading=threading, os=os, time=time, np=__import__("numpy"))
    g.update(ns)
    exec(method(cls, name), g)
    return g[name]


class Clock:
    """a stand-in for the `time` module: records every sleep, never sleeps"""
    def __init__(self):
        self.slept, self.t = [], 0.0

    def monotonic(self):
        return self.t

    def sleep(self, s):
        self.slept.append(s)


def run_warm(low):
    import os as real_os
    clock, prio = Clock(), []

    class FakeOS:
        PRIO_PROCESS = 1
        setpriority = staticmethod(lambda which, who, n: prio.append(n))

    class Lib:
        def __init__(self):
            self.got = []

        def frames(self, k):
            self.got.append(k)
            clock.t += 0.4                      # a clip costs 0.4 s of decode
    warm = lift("Library", "warm", WARM_LOW=low, os=FakeOS, time=clock, threading=threading)
    lib = Lib()
    done = threading.Event()
    real_start = threading.Thread.start

    def joinable(self):
        real_start(self)
        self.join(5)
        done.set()
    threading.Thread.start = joinable
    try:
        warm(lib, ["a", "b", "c"])
    finally:
        threading.Thread.start = real_start
    return lib.got, clock.slept, prio


def test_the_warm_pool_runs_niced_with_a_quarter_duty_cycle():
    got, slept, prio = run_warm(True)
    assert got == ["a", "b", "c"] and prio == [19]
    assert slept and all(abs(s - 1.2) < 1e-9 for s in slept), "each clip is followed by 3x its own cost of sleep"


def test_the_warm_pool_kill_switch_is_the_old_tight_loop():
    got, slept, prio = run_warm(False)
    assert got == ["a", "b", "c"] and not slept and not prio


def test_the_edge_stat_is_computed_once_even_when_prefetch_and_paint_ask_together():
    calls = []

    def samples():
        calls.append(1)
        time.sleep(0.15)
        return iter(())                         # no samples: the stat is (0, 0, 0), the compute still ran

    stat = lift("Playhead", "_edge_stat", EDGE_PREFETCH=True, EDGE_DISK=False)
    obj = type("P", (), {})()
    res = []
    ts = [threading.Thread(target=lambda: res.append(stat(obj, ("film", "k"), samples))) for _ in range(2)]
    [t.start() for t in ts]
    [t.join(5) for t in ts]
    assert len(calls) == 1 and res == [(0.0, 0.0, 0.0)] * 2, "the second asker waits for the first compute instead of repeating it"


def test_the_edge_stat_kill_switch_has_no_lock_and_no_prefetch():
    stat = lift("Playhead", "_edge_stat", EDGE_PREFETCH=False, EDGE_DISK=False)
    obj = type("P", (), {})()
    stat(obj, ("film", "k"), lambda: iter(()))
    assert not getattr(obj, "_tri_edge_l", {}), "off = the old inline compute, no lock dict"
    pre = lift("Playhead", "edge_prefetch", EDGE_PREFETCH=False, TURN_EDGE_ON=True)
    started = []
    real = threading.Thread.start
    threading.Thread.start = lambda self: started.append(1)
    try:
        pre(obj, "k")
    finally:
        threading.Thread.start = real
    assert not started


def test_the_prefetch_starts_one_background_thread_at_clip_entry_and_primes_the_stat():
    primed = []
    obj = type("P", (), {"_turn_cfg": lambda self: {}, "_film_edge_samples": lambda self, k: iter(()),
                         "lib": type("L", (), {"_turn_row": lambda self, a, b: None, "playlist": lambda self, k: None})(),
                         "_edge_stat": lambda self, key, fn: primed.append(key)})()
    pre = lift("Playhead", "edge_prefetch", EDGE_PREFETCH=True, TURN_EDGE_ON=True, TURN_LIBRARIES={}, TURN_LIBRARIES_OTHER={}, Path=Path,
               as_tiles=lambda h: [], _unmirror=lambda r: (r, False))
    pre(obj, "clip-x")
    for _ in range(100):
        if primed:
            break
        time.sleep(0.02)
    assert primed == [("film", "clip-x")]


def test_the_wiring_is_in_the_source():
    assert "self.edge_prefetch(key)" in SRC and 'HOUSE_EDGE_PREFETCH' in SRC and 'HOUSE_WARM_LOW' in SRC


# ---- the last two steps toward 20.8 ms: the edge stat kept in the library, and the clip-entry tile read ------------------------------------------------------------------------------------------

def _edge_fakes(tmp, film_mtime=1_000):
    import os
    film = tmp / "clip-x.mp4"
    film.write_bytes(b"film")
    os.utime(film, ns=(film_mtime, film_mtime))
    for side in ("clip-x.head.json", "clip-x.lipmarks.json"):
        if not (tmp / side).exists():                       # a restart finds the same files, not new ones
            (tmp / side).write_text("{}")
    ns = dict(Path=Path, json=__import__("json"), POSE_DIR=tmp, film_path=lambda row, key: film, bank_dir=lambda stem: tmp / "nobank",
              paint_wh=lambda: (720, 1280), MOUTH_LIPS_GROW_S=0.1, TURN_LIBRARIES={}, TURN_LIBRARIES_OTHER={}, as_tiles=lambda h: [], EDGE_STAT_V=1,
              _EDGE_DISK_LOCK=threading.Lock(), EDGE_DISK=True, EDGE_PREFETCH=True)
    return ns


def _proc(tmp, film_mtime=1_000, disk=True):
    """a 'process': an object with the lifted edge methods bound, a fresh in-memory cache"""
    ns = _edge_fakes(tmp, film_mtime)
    ns["EDGE_DISK"] = disk
    meths = {n: lift("Playhead", n, **ns) for n in ("_edge_stat", "_edge_sig", "_edge_disk_get", "_edge_disk_put")}
    lib = type("L", (), {"rows": {"x": {"file": "clip-x.mp4"}}})()
    return type("P", (), dict(meths, lib=lib, key="x"))()


def test_the_edge_stat_survives_a_restart_through_the_library_file(tmp_path):
    import numpy as np
    calls = []

    def samples():
        calls.append(1)
        return iter(())
    a = _proc(tmp_path)
    got = a._edge_stat(("film", "x"), samples)
    assert len(calls) == 1 and (tmp_path / "edge-stats.json").is_file()
    b = _proc(tmp_path)                                                   # a restarted process: empty memory, same library
    assert b._edge_stat(("film", "x"), samples) == got and len(calls) == 1, "the restart read the file, not the film"
    assert not np.isnan(np.array(got)).any()


def test_the_edge_file_is_keyed_on_the_films_mtime(tmp_path):
    calls = []
    samples = lambda: calls.append(1) or iter(())          # noqa: E731
    _proc(tmp_path)._edge_stat(("film", "x"), samples)
    _proc(tmp_path, film_mtime=2_000)._edge_stat(("film", "x"), samples)
    assert len(calls) == 2, "a changed film recomputes (the prebake-key rule)"


def test_the_edge_disk_kill_switch_writes_and_reads_nothing(tmp_path):
    calls = []
    samples = lambda: calls.append(1) or iter(())          # noqa: E731
    _proc(tmp_path, disk=False)._edge_stat(("film", "x"), samples)
    assert not (tmp_path / "edge-stats.json").exists()
    _proc(tmp_path, disk=True)._edge_stat(("film", "x"), samples)         # writes the file
    _proc(tmp_path, disk=False)._edge_stat(("film", "x"), samples)
    assert len(calls) == 3, "off recomputes even with a good file"


def _tile_prefetch(**over):
    done = []
    played = []

    class Lib:
        def playlist(self, key):
            return {"index": {"p/EE": ["t1", "t2"], "p/OH": "t3", "p/AH": ["t2", "t4"]}}

        def playlist_tile(self, r):
            played.append(r)
            done.append(r)

        tile_anchors = tile_hull = tile_take_scale = lambda self, r: None
    ns = dict(TILE_PREFETCH=True, TILE_PREFETCH_MAX=80, as_tiles=lambda h: h if isinstance(h, list) else [h])
    ns.update(over)
    fn = lift("Playhead", "tile_prefetch", **ns)
    obj = type("P", (), {"lib": Lib(), "key": "clip"})()
    fn(obj, "clip")
    for _ in range(100):
        if len(done) >= len(set(played)) and played and time.sleep(0.02) is None and len(played) >= over.get("_want", 4):
            break
        time.sleep(0.02)
    return played, obj


def test_the_tile_prefetch_reads_every_indexed_tile_once_in_index_order():
    played, _ = _tile_prefetch()
    assert played == ["t1", "t2", "t3", "t4"]


def test_the_tile_prefetch_is_capped_and_killable():
    played, _ = _tile_prefetch(TILE_PREFETCH_MAX=2, _want=2)
    assert played == ["t1", "t2"]
    off = []
    real = threading.Thread.start
    threading.Thread.start = lambda self: off.append(1)
    try:
        fn = lift("Playhead", "tile_prefetch", TILE_PREFETCH=False)
        fn(object(), "clip")
    finally:
        threading.Thread.start = real
    assert not off
