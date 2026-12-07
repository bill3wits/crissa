"""Fault (b), 12-05 (95): the ear logged an interrupt LOOK only when it cut (barge.jsonl: cut / not_cut / end); a look
that did not cut left no record of what was heard or why. Now every look that does not cut writes one "look" row (what
it heard, the verdict's strength and why, the window). Switch CRISSA_BARGE_LOG_LOOKS (default on; 0 = as before)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
from crissa_ear import barge as EB  # noqa: E402

HER = "Sure. The weather tomorrow looks mild in the morning, with clouds building after lunch."


@pytest.fixture(autouse=True)
def home(monkeypatch, tmp_path):
    monkeypatch.setattr(EB, "HOME", tmp_path / "home")
    monkeypatch.delenv("CRISSA_BARGE_LOG_LOOKS", raising=False)
    EB.reset_settings()
    yield tmp_path / "home"
    EB.reset_settings()


def _rows(home):
    p = home / "logs" / "barge.jsonl"
    return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []


def _probe(texts):
    texts = list(texts)
    return EB.Probe(look=lambda pcm, sr: {"text": texts.pop(0) if texts else "", "ms": 1.0},
                    judge=lambda text, t0, t1: EB.judge_words(text, HER),
                    tell=lambda body: {"cut": True})


def test_a_look_that_did_not_cut_is_written_with_what_it_heard(home):
    p = _probe(["the weather tomorrow"])
    eid = p.begin()
    p.offer(eid, np.zeros(9600, np.float32), 16000, 1.0, 1.6)
    assert p.idle()
    looks = [r for r in _rows(home) if r.get("event") == "look"]
    assert len(looks) == 1 and looks[0]["text"] == "the weather tomorrow" and "strength" in looks[0]
    assert looks[0]["id"] == eid and "why" in looks[0] and looks[0]["window_s"] == 0.6


def test_a_cut_is_not_written_twice(home):
    p = _probe(["stop"])
    eid = p.begin()
    p.offer(eid, np.zeros(9600, np.float32), 16000, 1.0, 1.6)
    assert p.idle()
    assert [r["event"] for r in _rows(home)] == ["cut"]


def test_the_switch_off_is_as_before(home, monkeypatch):
    monkeypatch.setenv("CRISSA_BARGE_LOG_LOOKS", "0")
    p = _probe(["the weather tomorrow"])
    eid = p.begin()
    p.offer(eid, np.zeros(9600, np.float32), 16000, 1.0, 1.6)
    assert p.idle()
    assert _rows(home) == []
