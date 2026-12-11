"""A14 (build 28): step 3: a lost interrupt is never silent. Measured 12-10 on his Wall (share RESULT-20261210-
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

from crissa_ear import ear_loop, drop_log
import importlib.util
from pathlib import Path

_sp = importlib.util.spec_from_file_location("_r17_loop_helpers", Path(__file__).parent / "test_round17_barge_20261013.py")
_m = importlib.util.module_from_spec(_sp)
_sp.loader.exec_module(_m)
_run_loop = _m._run_loop

BROKEN = [False, False, True, False, True, False, False, False]


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("CRISSA_EAR_DROP_LOG", "1")
    monkeypatch.setenv("CRISSA_BARGE_WORDS_ONLY", "0")


def _rows():
    p = drop_log.log_path()
    return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []


def test_a_lost_interrupt_is_never_silent(monkeypatch):
    before = len(_rows())
    _run_loop(monkeypatch, speech=[False, True, False, False, False, False], on_air=True)
    new = _rows()[before:]
    held = [r for r in new if r["why"] == "held_no_open"]
    assert len(held) == 1 and held[0]["frames"] >= 1 and "look" in held[0]


def test_no_row_when_an_utterance_opened(monkeypatch):
    before = len(_rows())
    _run_loop(monkeypatch, speech=BROKEN, on_air=True)
    assert not [r for r in _rows()[before:] if r["why"] == "held_no_open"]


def test_old_two_of_two_rule_writes_its_row_at_once(monkeypatch):
    monkeypatch.setenv("CRISSA_EAR_ON_AIR_OPEN", "0")
    before = len(_rows())
    _run_loop(monkeypatch, speech=[False, True, False, False, False, False], on_air=True)
    assert len([r for r in _rows()[before:] if r["why"] == "held_no_open"]) == 1


def test_row_switch_off_writes_nothing(monkeypatch):
    monkeypatch.setenv("CRISSA_EAR_HELD_NO_OPEN_ROW", "0")
    before = len(_rows())
    _run_loop(monkeypatch, speech=[False, True, False, False, False, False], on_air=True)
    assert not [r for r in _rows()[before:] if r["why"] == "held_no_open"]


def test_two_lone_frames_far_apart_are_two_rows(monkeypatch):
    before = len(_rows())
    _run_loop(monkeypatch, speech=[False, True, False, False, False, False, True, False, False, False], on_air=True)
    assert len([r for r in _rows()[before:] if r["why"] == "held_no_open"]) == 2
