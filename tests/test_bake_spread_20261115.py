"""The bake spreads over the machine's free cores (house-rails-da 2026-11-15, the User: "use more threads without waiting all night"):
the worker count from free threads and memory, ONE shared claim list instead of a share fixed at start. lib/bake_spread.py +
scripts/house-conductor.py."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))

import bake_spread as S  # noqa: E402


def test_off_by_default():
    assert S.enabled({}) is False
    assert S.enabled({"HOUSE_MOUTH_BAKE_SPREAD": "1"}) is True
    src = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
    assert 'BAKE_SPREAD = os.environ.get("HOUSE_MOUTH_BAKE_SPREAD", "0")' in src


def test_workers_follow_the_free_threads():
    # 28 threads, reserve 6, plenty of memory
    assert S.target_workers(28, 14.0, 60.0, 0, per_gb=6, reserve=6) == 8        # 28 - 6 - 14 = 8 free
    assert S.target_workers(28, 22.0, 60.0, 8, per_gb=6, reserve=6) == 8        # the load counts the 8 already running: hold
    assert S.target_workers(28, 25.5, 60.0, 8, per_gb=6, reserve=6) == 4        # 3.5 over: four go
    assert S.target_workers(28, 30.0, 60.0, 2, per_gb=6, reserve=6) == 0        # never below 0
    assert S.target_workers(64, 0.0, 999.0, 0, per_gb=6, reserve=6, max_k=16) == 16   # never above the cap


def test_workers_follow_the_free_memory():
    assert S.target_workers(28, 4.0, 26.0, 0, per_gb=6, reserve=6) == 3         # (26 - 8) // 6 = 3 more fit
    assert S.target_workers(28, 4.0, 20.0, 3, per_gb=6, reserve=6) == 5         # 2 more fit beside the 3
    assert S.target_workers(28, 4.0, 7.0, 3, per_gb=6, reserve=6) == 2          # under the 8 GB floor: one goes


def test_one_holder_per_clip_and_a_dead_holder_is_taken_over(tmp_path):
    a, b = S.Claims(tmp_path, pid=1001), S.Claims(tmp_path, pid=1002)
    a._alive = lambda pid: pid in (1001, 1002)
    b._alive = a._alive
    assert a.try_claim("clip-1")
    assert a.try_claim("clip-1")                 # its own claim again: still its own
    assert not b.try_claim("clip-1")             # held by a live process
    assert b.try_claim("clip-2")
    dead = S.Claims(tmp_path, pid=1003)
    assert dead.try_claim("clip-3")
    assert b.try_claim("clip-3")                 # 1003 is not alive: taken over
    assert b.holder("clip-3") == 1002


def test_done_is_by_content_epoch_and_releases_the_claim(tmp_path):
    a = S.Claims(tmp_path, pid=1001)
    a._alive = lambda pid: pid == 1001
    assert a.try_claim("clip-1")
    a.done("clip-1", epoch="e1")
    assert a.holder("clip-1") is None
    assert a.is_done("clip-1", "e1") and a.is_done("clip-1")
    assert not a.is_done("clip-1", "e2")         # its content moved: not done
    assert a.done_keys() == {"clip-1": "e1"}
    a.undone("clip-1")
    assert not a.is_done("clip-1")


def test_a_real_dead_pid_is_seen_as_dead(tmp_path):
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    gone = S.Claims(tmp_path, pid=p.pid)
    assert gone.try_claim("clip-9")
    me = S.Claims(tmp_path)
    assert me.try_claim("clip-9")                # the real holder is gone: taken over


def test_the_conductor_wiring():
    src = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
    assert "if _n > 1 and not BAKE_SPREAD:" in src                       # no fixed share under the spread
    assert "_claims.try_claim(k_)" in src and "_claims.done(k, _epoch(k))" in src
    assert "def _spread_loop() -> None:" in src and 'target=_spread_loop' in src
    assert "([] if BAKE_SPREAD else sorted((_PATCH_PREFILL.get(\"workers\")" in src   # the watcher leaves workers to the controller
    assert "(BAKE_SPREAD and _w > 0)" in src                                # a spread worker ends with its sweep
