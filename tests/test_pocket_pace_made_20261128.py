"""Pocket's pace is how fast it MAKES (2026-11-28, house-rails-77; his Wall 10:15). A reading's third piece (36.08 s of
sound) was logged at pocket_pace 0.99 although Pocket's own log made it in 8.8 s (4.1x): the pace was measured to the
moment the line was put on the air (attach), so a piece queued behind another counted its wait to play.
HOUSE_SPEAK_POCKET_PACE_MADE=1 measures it to the voice's last audio. Off = today. No sound, no voice server."""
from __future__ import annotations

import importlib.util
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("house_speak_pace", ROOT / "scripts" / "house-speak.py")
hs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(hs)


class _MC:
    sr = 24000
    _fell_back = False

    def attach(self, air):
        pass

    def finish(self, whole):
        return True


def _clock(made_s: float, wait_s: float):
    """An _EarlyClock whose voice made `made_s` of audio over 1.0 s, put on the air `wait_s` after its first audio."""
    ec = object.__new__(hs._EarlyClock)
    ec.whole = bytearray(int(made_s * 24000) * 2)
    ec.attached = False
    ec.mc = _MC()
    ec._last_end = 0
    ec.reader = type("R", (), {"done": threading.Event(), "error": None, "cut": 0})()
    ec.reader.done.set()
    now = time.monotonic()
    ec.t_first = now - wait_s           # first audio came wait_s ago
    ec.t_last = ec.t_first + 1.0        # the voice finished 1.0 s after its first audio
    return ec


def _pace(monkeypatch, on: bool) -> dict:
    monkeypatch.setattr(hs, "_HOUSE", False)
    monkeypatch.setattr(hs, "save_pocket_pace", lambda pace, late=0.0: None)
    monkeypatch.setattr(hs, "mouth_align_on", lambda: True)
    hs._LINE.clear()
    if on:
        monkeypatch.setenv("HOUSE_SPEAK_POCKET_PACE_MADE", "1")
    else:
        monkeypatch.delenv("HOUSE_SPEAK_POCKET_PACE_MADE", raising=False)
    ec = _clock(4.0, wait_s=8.0)
    ec.attach(object())
    for _ in range(100):
        if "pocket_pace" in hs._LINE:
            break
        time.sleep(0.01)
    return dict(hs._LINE)


def test_off_counts_the_wait_to_play_as_today(monkeypatch):
    line = _pace(monkeypatch, on=False)
    assert 0.45 <= line["pocket_pace"] <= 0.55          # 4 s of audio over the 8 s to the air: today's reading
    assert "pocket_made_s" not in line


def test_on_measures_to_the_voices_last_audio(monkeypatch):
    line = _pace(monkeypatch, on=True)
    assert line["pocket_pace"] == 4.0 and line["pocket_made_s"] == 1.0


def test_on_without_a_last_audio_time_is_today(monkeypatch):
    monkeypatch.setattr(hs, "_HOUSE", False)
    monkeypatch.setattr(hs, "save_pocket_pace", lambda pace, late=0.0: None)
    monkeypatch.setattr(hs, "mouth_align_on", lambda: True)
    monkeypatch.setenv("HOUSE_SPEAK_POCKET_PACE_MADE", "1")
    hs._LINE.clear()
    ec = _clock(4.0, wait_s=8.0)
    del ec.t_last
    ec.attach(object())
    for _ in range(100):
        if "pocket_pace" in hs._LINE:
            break
        time.sleep(0.01)
    assert 0.45 <= hs._LINE["pocket_pace"] <= 0.55 and "pocket_made_s" not in hs._LINE


def test_every_piece_notes_its_time():
    ec = object.__new__(hs._EarlyClock)
    ec.whole = bytearray()
    t0 = time.monotonic()
    ec._got(0, 0, 4, b"\0\0\0\0")
    assert ec.t_first >= t0 and ec.t_last >= ec.t_first
