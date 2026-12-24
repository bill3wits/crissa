"""Tests for Build 29 Part B5: Qt glass qt-frames thread split off the single pinned wall core."""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "lib") not in sys.path:
    sys.path.insert(0, str(ROOT / "lib"))

import paint_cores  # noqa: E402
import wall_qt_glass  # noqa: E402


def test_split_frames_core_defaults_on_since_b30():
    assert wall_qt_glass.split_frames_core_on({}) is True


def test_split_frames_core_turns_off_with_zero():
    off = {"HOUSE_WALL_QT_SPLIT_FRAMES": "0"}
    assert wall_qt_glass.split_frames_core_on(off) is False
    assert wall_qt_glass._pin_frames_sibling_core(env=off) == ""


def test_split_frames_core_moves_off_current_wall_core(monkeypatch):
    applied = []
    monkeypatch.setattr(os, "sched_getaffinity", lambda pid: {12, 28})
    monkeypatch.setattr(os, "sched_setaffinity", lambda pid, cpus: applied.append(set(cpus)))
    monkeypatch.setattr(paint_cores, "cool_half_cpus", lambda env=None: {8, 9, 10, 11, 12, 13, 24, 25, 26, 27, 28, 29})
    logs = []
    msg = wall_qt_glass._pin_frames_sibling_core(
        log=logs.append, env={"HOUSE_WALL_QT_SPLIT_FRAMES": "1"}
    )
    assert msg.startswith("qt-frames: cpus ")
    assert applied == [{8, 9, 10, 11, 13, 24, 25, 26, 27, 29}]
    assert 12 not in applied[0] and 28 not in applied[0]
    assert logs and "[paint-cores] qt-frames:" in logs[0]


def test_split_frames_core_falls_back_to_rest_on_single_ccd(monkeypatch):
    applied = []
    monkeypatch.setattr(os, "sched_getaffinity", lambda pid: {7, 15})
    monkeypatch.setattr(os, "sched_setaffinity", lambda pid, cpus: applied.append(set(cpus)))
    monkeypatch.setattr(paint_cores, "cool_half_cpus", lambda env=None: None)
    monkeypatch.setattr(paint_cores, "rest_cpus", lambda env=None: {0, 1, 2, 3, 4, 5, 8, 9, 10, 11, 12, 13})
    msg = wall_qt_glass._pin_frames_sibling_core(env={"HOUSE_WALL_QT_SPLIT_FRAMES": "1"})
    assert "qt-frames: cpus" in msg
    assert applied == [{0, 1, 2, 3, 4, 5, 8, 9, 10, 11, 12, 13}]
