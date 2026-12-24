"""Unit tests for Build 29 Part B hot-core dark switches in scripts/flashhead-service.py."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
_SPEC = importlib.util.spec_from_file_location("fh_hot_core", ROOT / "scripts" / "flashhead-service.py")
FH = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(FH)


def test_heat_switches_default_on_since_b30():
    # his yes 12-16: the cool half and the blocking wait are ON in a fresh install;
    # b30 12-22: HOUSE_FLASHHEAD_GPU_U8_BGR defaults ON -> 4 JPEG workers on the service's own pinned cores (0 -> 1).
    assert FH.cool_half_on({}) is True
    assert FH.blocking_sync_on({}) is True
    assert FH.jpeg_workers_n({}) == 4
    assert FH.jpeg_workers_n({"HOUSE_FLASHHEAD_GPU_U8_BGR": "0"}) == 1


def test_heat_switches_turn_off_with_zero():
    off = {"HOUSE_FLASHHEAD_COOL_HALF": "0", "HOUSE_FLASHHEAD_BLOCKING_SYNC": "0"}
    assert FH.cool_half_on(off) is False
    assert FH.blocking_sync_on(off) is False
    # the off path touches neither the card nor this process's cores
    assert FH.enable_cuda_blocking_sync(off) == {"enabled": False}
    assert FH.apply_cool_half_pin(off) == ""
    assert not hasattr(FH, "event_wait_on")


def test_switches_parse_on_values_and_clamp_workers():
    assert FH.cool_half_on({"HOUSE_FLASHHEAD_COOL_HALF": "1"}) is True
    assert FH.blocking_sync_on({"HOUSE_FLASHHEAD_BLOCKING_SYNC": "true"}) is True
    assert FH.jpeg_workers_n({"HOUSE_FLASHHEAD_JPEG_WORKERS": "2"}) == 2
    assert FH.jpeg_workers_n({"HOUSE_FLASHHEAD_JPEG_WORKERS": "99"}) == 8
    assert FH.jpeg_workers_n({"HOUSE_FLASHHEAD_JPEG_WORKERS": "0"}) == 1
    assert FH.jpeg_workers_n({"HOUSE_FLASHHEAD_JPEG_WORKERS": "bad"}) == 1


def test_encode_jpegs_parallel_matches_serial_byte_for_byte(monkeypatch):
    rng = np.random.default_rng(42)
    pics = [rng.integers(0, 256, size=(64, 64, 3), dtype=np.uint8) for _ in range(10)]

    monkeypatch.setenv("HOUSE_FLASHHEAD_JPEG_WORKERS", "1")
    serial = FH.encode_jpegs(pics, 92)

    monkeypatch.setenv("HOUSE_FLASHHEAD_JPEG_WORKERS", "2")
    parallel = FH.encode_jpegs(pics, 92)

    assert len(parallel) == len(serial) == 10
    assert parallel == serial
