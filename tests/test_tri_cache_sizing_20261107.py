"""The triangle cache is sized from the machine (poly_cache.tri_limit_bytes), not from a literal - house-rails-df 2026-11-07."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import poly_cache as pc  # noqa: E402

MEMINFO = "MemTotal:       98000000 kB\nMemFree:         4000000 kB\nMemAvailable:   %d kB\nBuffers: 10 kB\n"


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    for k in ("HOUSE_MOUTH_TRI_CACHE_MB", "HOUSE_MOUTH_TRI_CACHE_SIZING", "HOUSE_MOUTH_TRI_CACHE_SHARE", "HOUSE_MOUTH_TRI_CACHE_MIN_MB",
              "HOUSE_MOUTH_TRI_CACHE_MAX_MB"):
        monkeypatch.delenv(k, raising=False)
    pc._MEM.update(at=0.0, avail=0)
    monkeypatch.setenv("HOUSE_MOUTH_TRI_CACHE_SIZING", "1")        # the sizing is opt-in; these tests exercise it


def avail(monkeypatch, kb):
    monkeypatch.setattr(pc, "mem_available_bytes", lambda now=None, reader=None: kb * 1024)


def test_meminfo_is_parsed_and_unreadable_is_zero():
    assert pc.mem_available_bytes(reader=lambda: MEMINFO % 65_000_000) == 65_000_000 * 1024
    assert pc.mem_available_bytes(reader=lambda: "nothing here") == 0

    def boom():
        raise OSError("no /proc")
    assert pc.mem_available_bytes(reader=boom) == 0


def test_the_cap_is_a_share_of_what_the_machine_has_between_a_floor_and_a_ceiling(monkeypatch):
    avail(monkeypatch, 65_000_000)                                   # 66.6 GB available: 10 % = 6.66 GB
    assert abs(pc.tri_limit_bytes() - 0.10 * 65_000_000 * 1024) < 2
    avail(monkeypatch, 200_000_000)                                  # a big box: the ceiling (8192 MB)
    assert pc.tri_limit_bytes() == 8192 * 1_000_000
    avail(monkeypatch, 2_000_000)                                    # a small, busy one: the floor (512 MB)
    assert pc.tri_limit_bytes() == 512 * 1_000_000
    monkeypatch.setenv("HOUSE_MOUTH_TRI_CACHE_SHARE", "0.25")
    avail(monkeypatch, 16_000_000)
    assert abs(pc.tri_limit_bytes() - 0.25 * 16_000_000 * 1024) < 2


def test_an_exact_override_the_kill_and_an_unreadable_machine_keep_the_old_literal(monkeypatch):
    avail(monkeypatch, 65_000_000)
    monkeypatch.setenv("HOUSE_MOUTH_TRI_CACHE_MB", "300")
    assert pc.tri_limit_bytes() == 300 * 1_000_000
    monkeypatch.delenv("HOUSE_MOUTH_TRI_CACHE_MB")
    monkeypatch.setenv("HOUSE_MOUTH_TRI_CACHE_SIZING", "0")
    assert pc.tri_limit_bytes() == 1024 * 1_000_000
    monkeypatch.delenv("HOUSE_MOUTH_TRI_CACHE_SIZING")
    avail(monkeypatch, 0)
    assert pc.tri_limit_bytes() == 1024 * 1_000_000


def test_the_cache_holds_more_when_the_cap_is_machine_sized_and_evicts_oldest_first(monkeypatch):
    import numpy as np
    pc.reset_tile_caches() if hasattr(pc, "reset_tile_caches") else None
    pc._TRI.clear()
    pc._BYTES[id(pc._TRI)] = 0
    hw = (40, 40)
    monkeypatch.setenv("HOUSE_MOUTH_TRI_CACHE_MB", "1")
    n = lambda: sum(1 for _ in pc._TRI)

    def put(i):
        return pc.tri_cached(("k", i), hw, lambda: {"a": np.ones((40, 40, 3), np.uint8)})
    for i in range(1000):
        put(i)
    small = n()
    pc._TRI.clear(); pc._BYTES[id(pc._TRI)] = 0
    monkeypatch.setenv("HOUSE_MOUTH_TRI_CACHE_MB", "4")
    for i in range(1000):
        put(i)
    big = n()
    assert big > small * 3 and ("k", 999) in pc._TRI and ("k", 0) not in pc._TRI


def test_default_is_off_the_old_1024_mb_byte_for_byte(monkeypatch):
    monkeypatch.delenv("HOUSE_MOUTH_TRI_CACHE_SIZING", raising=False)
    avail(monkeypatch, 65_000_000)
    assert pc.tri_limit_bytes() == 1024 * 1_000_000
    monkeypatch.setenv("HOUSE_MOUTH_TRI_CACHE_SIZING", "1")
    assert pc.tri_limit_bytes() > 1024 * 1_000_000
