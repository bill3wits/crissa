"""b30 12-18 R2 (Fable review 12-18): THE GATE STOPPED HER ON ONE MISHEARD WORD OF HER OWN ECHO (10:00:03, 'To trans.'). The
turn's LEVEL over the learned floor is evidence: his speech over the line reads 20+ dB over the floor, her echo leftover
reads under it. CRISSA_MIC_HOLD_GATE_LEVEL: report (the code's default: the row says what the level would have done) | 1
(a worded look under the margin does not hold her) | 0 (no level in the row). Stub looks; no model, sound or network.
Every line here is invented."""
from __future__ import annotations

import time

import numpy as np
import pytest

from crissa_ear import barge as EB

ROWS: list = []
W = np.zeros(4800, dtype=np.float32)


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("CRISSA_MIC_HOLD_LOOK_GATE", "1")
    monkeypatch.delenv("CRISSA_MIC_HOLD_GATE_LEVEL", raising=False)
    ROWS.clear()
    monkeypatch.setattr(EB, "record", lambda row: ROWS.append(dict(row)))
    yield


def _wait(pred, s=3.0):
    end = time.time() + s
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.005)
    return bool(pred())


def _probe(texts):
    seq = list(texts)

    def look(pcm, sr):
        return {"text": seq.pop(0) if seq else "", "ms": 1.0}

    def judge(t, a, b):
        return {"strength": 0, "why": "side_talk"} if t else {"strength": 0, "why": "no_words"}

    return EB.Probe(look=look, judge=judge, tell=lambda b: {"cut": True}, mic=lambda body, timeout=None: None)


def _run(peak, floor=-52.8, text="could you check the lamp"):
    sent = []
    p = _probe([text])
    eid = p.begin()
    p.gate_start(eid, 100.0, lambda: sent.append(1), floor_db=floor)
    for db in peak:
        p.note_level(eid, db)
    assert p.offer(eid, W, 16000, 99.8, 100.4, 100.0)
    assert _wait(lambda: p.idle())
    row = [r for r in ROWS if r.get("event") == "hold_gate"][0]
    return sent, row


def test_the_switch_reads_report_1_0():
    assert EB.gate_level_mode({}) == "report"
    assert EB.gate_level_mode({"CRISSA_MIC_HOLD_GATE_LEVEL": "1"}) == "on"
    assert EB.gate_level_mode({"CRISSA_MIC_HOLD_GATE_LEVEL": "0"}) == "off"


def test_report_logs_the_level_and_still_holds(monkeypatch):
    sent, row = _run([-60.0, -58.0])                                    # her echo leftover, 5 dB UNDER the learned floor
    assert sent == [1] and row["decided"] == "hold"                     # report: today's decision
    assert row["peak_db"] == -58.0 and row["over_floor_db"] == -5.2 and row["level_mode"] == "report"
    assert row["level_would"] == "keep"


def test_on_a_worded_look_under_the_margin_does_not_hold(monkeypatch):
    monkeypatch.setenv("CRISSA_MIC_HOLD_GATE_LEVEL", "1")
    sent, row = _run([-60.0, -58.0])
    assert sent == [] and row["decided"] == "keep" and "level" in row["why"]


def test_on_his_voice_well_over_the_floor_holds(monkeypatch):
    monkeypatch.setenv("CRISSA_MIC_HOLD_GATE_LEVEL", "1")
    sent, row = _run([-45.0, -30.0, -28.5])                             # his speech: -24 to -33 dB
    assert sent == [1] and row["decided"] == "hold" and row["over_floor_db"] == 24.3 and row["level_would"] == "hold"


def test_no_learned_floor_is_no_evidence(monkeypatch):
    monkeypatch.setenv("CRISSA_MIC_HOLD_GATE_LEVEL", "1")
    sent, row = _run([-60.0], floor=None)
    assert sent == [1] and row["decided"] == "hold" and row.get("over_floor_db") is None


def test_off_adds_nothing_and_changes_nothing(monkeypatch):
    monkeypatch.setenv("CRISSA_MIC_HOLD_GATE_LEVEL", "0")
    sent, row = _run([-60.0])
    assert sent == [1] and "over_floor_db" not in row


def test_the_notice_carries_the_peak_level_when_on(monkeypatch):
    monkeypatch.setenv("CRISSA_MIC_HOLD_GATE_LEVEL", "1")
    p = _probe([])
    eid = p.begin()
    p.gate_start(eid, 100.0, lambda: None, floor_db=-52.8)
    p.note_level(eid, -50.0)
    p.note_level(eid, -31.0)
    assert p.gate_db(eid, -50.0) == -31.0
    monkeypatch.setenv("CRISSA_MIC_HOLD_GATE_LEVEL", "report")
    assert p.gate_db(eid, -50.0) == -50.0
