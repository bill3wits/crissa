"""b30 12-17: her start waits for his voice to stop at the mic (ear's live voice_at; bridge's _wait_mic_quiet)."""
from __future__ import annotations

import time

import pytest

from crissa_ear import turn_end as TE
from crissa_bridge import speculate as SP, ear_bridge as EB


def test_note_voice_off_air_counts_and_on_air_needs_margin():
    TE._LAST["voice_at"] = 0.0
    assert TE.note_voice(True, -40.0, False, None, now=100.0) and TE._LAST["voice_at"] == 100.0
    assert not TE.note_voice(False, -40.0, False, None, now=101.0)
    assert not TE.note_voice(True, -30.0, True, None, now=102.0)        # no learned echo: nothing counts on the air
    assert not TE.note_voice(True, -30.0, True, -28.0, now=102.0)       # her echo
    assert TE.note_voice(True, -20.0, True, -28.0, now=103.0)           # clearly his
    assert TE._LAST["voice_at"] == 103.0


def test_note_voice_kill(monkeypatch):
    monkeypatch.setenv("CRISSA_EAR_VOICE_AT", "0")
    TE._LAST["voice_at"] = 0.0
    assert not TE.note_voice(True, -20.0, False, None, now=5.0)


def test_mic_busy():
    now = 1000.0
    assert SP.mic_busy({"voice_at": 999.7}, 0.6, now)
    assert not SP.mic_busy({"voice_at": 999.0}, 0.6, now)
    assert not SP.mic_busy({}, 0.6, now) and not SP.mic_busy(None, 0.6, now) and not SP.mic_busy({"voice_at": 0}, 0.6, now)


def _patch(monkeypatch, status_fn):
    rows = []
    monkeypatch.setattr(EB, "_log", lambda r: rows.append(r))
    monkeypatch.setattr(SP, "ear_status", status_fn)
    return rows


def test_waits_until_quiet(monkeypatch):
    t0 = time.time()
    rows = _patch(monkeypatch, lambda: {"voice_at": t0 + 0.5 if time.time() < t0 + 0.5 else t0 + 0.5})
    monkeypatch.setenv("EAR_BRIDGE_MIC_QUIET_S", "0.6")
    assert EB._wait_mic_quiet(EB._cancel_token) == "quiet"
    assert time.time() - t0 >= 1.0
    assert rows and rows[0]["event"] == "mic_quiet_wait" and rows[0]["why_open"] == "quiet" and rows[0]["waited_ms"] >= 500


def test_cap_opens(monkeypatch):
    rows = _patch(monkeypatch, lambda: {"voice_at": time.time()})
    monkeypatch.setenv("EAR_BRIDGE_MIC_CAP_S", "1.0")
    t0 = time.time()
    assert EB._wait_mic_quiet(EB._cancel_token) == "cap"
    assert 0.9 < time.time() - t0 < 2.0 and rows[0]["why_open"] == "cap"


def test_off_and_no_ear(monkeypatch):
    rows = _patch(monkeypatch, lambda: None)
    assert EB._wait_mic_quiet(EB._cancel_token) == "no_ear" and rows[0]["why_open"] == "no_ear"
    monkeypatch.setenv("EAR_BRIDGE_START_ON_MIC_QUIET", "0")
    assert EB._wait_mic_quiet(EB._cancel_token) == "off"


def test_cancel_returns_none(monkeypatch):
    _patch(monkeypatch, lambda: {"voice_at": time.time()})
    assert EB._wait_mic_quiet(EB._cancel_token - 1) is None
