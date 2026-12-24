"""b30 12-17 the hold's look gate (CRISSA_MIC_HOLD_LOOK_GATE, report): after the mic hold takes her line, the looks go on and a
hold_gate row says whether a gate 'cut only when a look hears words' would have cut (words not hers) or kept her going (no
words in HOLD_GATE_S, or the episode ended first). Report only: never a cut, a refusal or a tell. Stub looks; no model,
sound or network."""
from __future__ import annotations

import time

import numpy as np
import pytest

from crissa_ear import barge as EB

ROWS: list = []


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.delenv("CRISSA_MIC_HOLD_LOOK_GATE", raising=False)
    ROWS.clear()
    monkeypatch.setattr(EB, "record", lambda row: ROWS.append(dict(row)))
    yield


def _wait(pred, s=3.0):
    end = time.time() + s
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.01)
    return bool(pred())


def _probe(texts):
    seq = list(texts)
    told = []

    def look(pcm, sr):
        return {"text": seq.pop(0) if seq else "", "ms": 1.0}

    def judge(t, a, b):
        if not t:
            return {"strength": 0, "why": "no_words"}
        if t.startswith("HER "):
            return {"strength": 0, "why": "her_words"}
        return {"strength": 0, "why": "side_talk"}

    p = EB.Probe(look=look, judge=judge, tell=lambda b: told.append(b) or {"cut": True}, mic=lambda body, timeout=None: None)
    return p, told


W = np.zeros(4800, dtype=np.float32)


def _gate():
    return [r for r in ROWS if r.get("event") == "hold_gate"]


def test_default_is_report():
    assert EB.hold_gate_mode() == "report" and EB.HOLD_GATE_S == 1.2
    assert EB.hold_gate_mode({"CRISSA_MIC_HOLD_LOOK_GATE": "0"}) == "off"


def test_words_after_the_hold_would_cut():
    p, told = _probe(["", "Good job."])
    eid = p.begin()
    assert p.hold(eid, onset_ts=100.0)
    assert p.wants(eid) and p.shadowing(eid)                 # the looks go on after the hold
    assert p.offer(eid, W, 16000, 99.8, 100.4, 100.0)
    assert _wait(lambda: p.stats["looks"] >= 1) and p.idle()
    assert not _gate()
    assert p.offer(eid, W, 16000, 100.1, 100.7, 100.0)
    assert _wait(lambda: _gate())
    g = _gate()[0]
    assert g["would"] == "cut" and g["since_onset_s"] == 0.7 and g["text"] == "Good job." and g["looks"] == 2
    assert not p.wants(eid)
    assert not [b for b in told if b.get("phase") == "cut"]  # never a cut of its own


def test_no_words_for_the_gate_time_would_keep():
    p, _ = _probe(["", "HER And I.", ""])
    eid = p.begin()
    p.hold(eid, onset_ts=100.0)
    for t1 in (100.4, 100.8, 101.3):
        p.offer(eid, W, 16000, t1 - 0.6, t1, 100.0)
        assert _wait(lambda: p.idle())
    g = _gate()
    assert len(g) == 1 and g[0]["would"] == "keep" and g[0]["since_onset_s"] == 1.3


def test_an_episode_that_ends_first_would_keep():
    p, told = _probe([])
    eid = p.begin()
    p.hold(eid, onset_ts=100.0)
    p.end(eid, "idle")
    g = _gate()
    assert g and g[0]["would"] == "keep" and "ended" in g[0]["why"]
    assert _wait(lambda: told) and told[0]["phase"] == "end"     # today's end report is unchanged


def test_off_writes_nothing_and_stops_looking(monkeypatch):
    monkeypatch.setenv("CRISSA_MIC_HOLD_LOOK_GATE", "0")
    p, _ = _probe(["Good job."])
    eid = p.begin()
    p.hold(eid, onset_ts=100.0)
    assert not p.wants(eid) and not p.shadowing(eid)
    p.end(eid, "idle")
    assert not _gate()


def test_settle_never_waits_on_a_report_look():
    p, _ = _probe([""])
    eid = p.begin()
    p.hold(eid, onset_ts=100.0)
    t = time.time()
    p.settle(eid, timeout=2.0)
    assert time.time() - t < 0.2


def test_gate_heard_reads_the_verdict():
    assert EB.gate_heard({"why": "side_talk", "strength": 0})
    assert EB.gate_heard({"why": "stop", "strength": 2})
    assert not EB.gate_heard({"why": "no_words", "strength": 0})
    assert not EB.gate_heard({"why": "her_words", "strength": 0})
    assert EB.gate_heard({"why": "her_words", "strength": 0, "alien": 1})


def test_ear_loop_offers_to_a_held_episode():
    from pathlib import Path
    src = (Path(EB.__file__).parent / "ear_loop.py").read_text(encoding="utf-8")
    assert 'probe.hold(eid, "mic_hold", onset_ts=body.get("onset_ts"))' in src
    assert 'getattr(probe, "shadowing", lambda e: False)(bp["id"])' in src
