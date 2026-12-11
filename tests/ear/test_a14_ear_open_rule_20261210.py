"""A14 (build 28): his words over the agent's reading must reach her. Measured 12-10 on his Wall (share RESULT-20261210-
b28-interrupt-canceller.md, replay RESULT-20261210-b28-a14-ear-open-rule.md): broken speech frames (speech, a gap, speech)
never made two in a row, so no utterance opened and the interrupt was lost with no log row.

While the agent is on the air an utterance opens on K speech frames among the last N (default 2 of 3); the old rule is
2 of 2 by CRISSA_EAR_ON_AIR_OPEN=0. An episode that ends idle after held frames writes one `held_no_open` drop row.
Stub frames only: no model, sound or network. The patterns are shaped like the measured frames (speech at -28 to -38 dB
separated by a quiet frame), never a person."""
from __future__ import annotations

import json

import numpy as np
import pytest

from crissa_ear import ear_loop
import importlib.util
from pathlib import Path

_sp = importlib.util.spec_from_file_location("_r17_loop_helpers", Path(__file__).parent / "test_round17_barge_20261013.py")
_m = importlib.util.module_from_spec(_sp)
_sp.loader.exec_module(_m)
_run_loop = _m._run_loop

BROKEN = [False, False, True, False, True, False, False, False]          # speech, gap, speech
LEFTOVER = [False, True, False, False, True, False, False, True, False, False]  # lone frames only


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("CRISSA_EAR_DROP_LOG", "1")
    monkeypatch.setenv("CRISSA_BARGE_WORDS_ONLY", "0")
    for k in ("CRISSA_EAR_ON_AIR_OPEN", "CRISSA_EAR_ON_AIR_OPEN_K", "CRISSA_EAR_ON_AIR_OPEN_N"):
        monkeypatch.delenv(k, raising=False)


def test_the_measured_broken_pattern_opens_a_turn_on_the_air(monkeypatch):
    metas, _ = _run_loop(monkeypatch, speech=BROKEN, on_air=True)
    assert len(metas) == 1


def test_her_leftover_alone_opens_nothing(monkeypatch):
    metas, _ = _run_loop(monkeypatch, speech=LEFTOVER, on_air=True)
    assert metas == []


def test_off_the_air_nothing_changes(monkeypatch):
    metas, _ = _run_loop(monkeypatch, speech=BROKEN, on_air=False)
    assert metas == []                                   # 2 of 2 as before


def test_the_kill_switch_gives_the_old_rule(monkeypatch):
    monkeypatch.setenv("CRISSA_EAR_ON_AIR_OPEN", "0")
    metas, _ = _run_loop(monkeypatch, speech=BROKEN, on_air=True)
    assert metas == []


def test_two_in_a_row_still_opens_either_way(monkeypatch):
    for off in ("0", "1"):
        monkeypatch.setenv("CRISSA_EAR_ON_AIR_OPEN", off)
        metas, _ = _run_loop(monkeypatch, speech=[False, True, True, False, False, False], on_air=True)
        assert len(metas) == 1


def test_window_helper_defaults_and_kill(monkeypatch):
    monkeypatch.setattr(ear_loop, "her_air_now", lambda now=None: True)
    assert ear_loop.on_air_open_window(2) == 3
    assert ear_loop.on_air_open_window(1) == 1           # paused / wake rule is already one frame
    monkeypatch.setenv("CRISSA_EAR_ON_AIR_OPEN_N", "4")
    assert ear_loop.on_air_open_window(2) == 4
    monkeypatch.setenv("CRISSA_EAR_ON_AIR_OPEN", "0")
    assert ear_loop.on_air_open_window(2) == 2
    monkeypatch.setattr(ear_loop, "her_air_now", lambda now=None: False)
    monkeypatch.delenv("CRISSA_EAR_ON_AIR_OPEN")
    assert ear_loop.on_air_open_window(2) == 2


def test_onset_hold_k_of_n_unit():
    o = ear_loop.OnsetHold(open_frames=2, preroll_frames=3)
    o.open_window = 3
    assert [o.push(i, s) for i, s in enumerate([True, False, True])] == ["hold", "idle", "open"]
    o2 = ear_loop.OnsetHold(open_frames=2, preroll_frames=3)          # default window = open_frames: the old rule
    assert [o2.push(i, s) for i, s in enumerate([True, False, True])] == ["hold", "idle", "hold"]
