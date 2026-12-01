"""A SLOW FIRST HOP KEEPS ITS NAME (house-rails-77 for foreman 84, gate B pass 5 of kit 1.0.23, 2026-11-28 23:33:44).

Her own answer, three pieces: p1 and p2 were streamed, scheduled and announced; the bridge handed on p3 (697 chars) while
p2 (723 chars, 45.6 s) still had 46 s to play. Pocket makes one piece at a time, so p3's first bytes came 15.6 s after its
request, over HOUSE_SPEAK_FIRST_CHUNK_MS (15000 in the shipped defaults). house-speak then took the BUFFERED path
(voice_stream_play: `slow` -> prep.cancel() -> paplay()), which has no prepare, no schedule, no announcement and no
fh_line, so p3 reached the drawing service only as unnamed rows and went to her tiles.

Model-free: voice_stream_play is driven up to its routing with a stand-in voice whose first bytes come after the limit
read from the environment (scaled down: 0.1 s limit, 0.25 s first hop). The stream path is seen when house-speak reaches
its stream playback (pa_yield), the buffered path when paplay() is called. No live port, no sound."""
from __future__ import annotations

import importlib.util
import os
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load():
    sys.path.insert(0, str(ROOT / "lib"))
    spec = importlib.util.spec_from_file_location("house_speak_slow_hop_t", ROOT / "scripts" / "house-speak.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


hs = _load()


class _Streamed(Exception):
    pass


class _Resp:
    """A voice answer whose first bytes come late (the voice was still making the piece before)."""

    def __init__(self, first_after_s: float, total: int = 96000):
        self.headers = {"X-Sample-Rate": "24000"}
        self.first_after_s, self.left, self.first = first_after_s, total, True

    def read(self, n=-1):
        if self.first:
            time.sleep(self.first_after_s)
            self.first = False
        k = min(self.left, 48000 if n is None or n < 0 else n)
        self.left -= k
        return b"\x01\x00" * (k // 2)

    def close(self):
        pass


class _Prep:
    line = "r26587-1-p3"

    def __init__(self):
        self.cancelled = self.stopped = False
        self.rows = 0

    def add(self, b):
        self.rows += 1

    def end(self):
        pass

    def stop(self):
        self.stopped = True

    def cancel(self):
        self.cancelled = True


@pytest.fixture()
def run(monkeypatch):
    for k in ("HOUSE_SPEAK_BUFFER", "HOUSE_SPEAK_ANNOUNCED_SLOW_KEEPS", "HOUSE_SPEAK_FLASHHEAD_JOIN"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("HOUSE_SPEAK_FIRST_CHUNK_MS", "100")       # the limit as the env sets it (shipped: 15000)
    monkeypatch.setenv("HOUSE_SPEAK_ANNOUNCED", "1")
    paplayed, preps = [], []

    def prepared(sr):
        p = _Prep()
        preps.append(p)
        return p

    for name, val in {
        "VOICE_URL": "http://voice.test/tts", "pocket_marks_on": lambda: False, "voice_pace_fields": lambda *a, **k: {},
        "_piece_clock_for": lambda *a, **k: None, "_early_clock_for": lambda *a, **k: None,
        "_prepared_for": prepared, "_hold_waiting": lambda: False, "_wait_release": lambda: None,
        "_release_lead": lambda *a, **k: 0.0, "_join_for": lambda *a, **k: None,
        "_unmute_line_sink": lambda *a, **k: None, "pcm_is_playable": lambda *a, **k: True,
        "stretch_pcm": lambda pcm, sr, tempo: pcm, "boost_play_pcm": lambda pcm, sr, gain=None: (pcm, 1.0),
        "pcm_to_wav": lambda *a, **k: None,
        "paplay": lambda *a, **k: paplayed.append(True),
        "pa_yield": lambda *a, **k: (_ for _ in ()).throw(_Streamed()),
    }.items():
        monkeypatch.setattr(hs, name, val)
    hs._FLASHHEAD.clear()
    hs._FLASHHEAD["ready"] = True                                  # the drawn head is on and answering

    def go(first_after_s=0.25):
        hs._LINE.clear()
        monkeypatch.setattr(hs.urllib.request, "urlopen", lambda req, timeout=None: _Resp(first_after_s))
        try:
            hs.voice_stream_play("The second piece of her answer goes on here.", "crissa", "stub-sink")
            path = "buffered" if paplayed else "none"
        except _Streamed:
            path = "stream"
        return path, (preps[-1] if preps else None), dict(hs._LINE)
    return go, paplayed


def test_a_slow_first_hop_with_announced_lines_keeps_the_stream_path_and_its_prepare(run):
    go, _ = run
    path, prep, line = go()
    assert path == "stream", "today: the buffered path, unnamed rows, tiles"
    assert prep is not None and not prep.cancelled
    assert line.get("slow_kept_stream_ms", 0) >= 100


def test_the_kill_switch_is_the_buffered_path_as_before(run, monkeypatch):
    go, _ = run
    monkeypatch.setenv("HOUSE_SPEAK_ANNOUNCED_SLOW_KEEPS", "0")
    path, prep, line = go()
    assert path == "buffered" and (prep is None or prep.cancelled) and "slow_kept_stream_ms" not in line


def test_without_announced_lines_a_slow_hop_is_buffered_as_today(run, monkeypatch):
    go, _ = run
    monkeypatch.setenv("HOUSE_SPEAK_ANNOUNCED", "0")
    path, _prep, line = go()
    assert path == "buffered" and "slow_kept_stream_ms" not in line


def test_a_forced_buffer_and_the_tiles_route_are_unchanged(run, monkeypatch):
    go, _ = run
    monkeypatch.setenv("HOUSE_SPEAK_BUFFER", "1")
    assert go()[0] == "buffered"
    monkeypatch.delenv("HOUSE_SPEAK_BUFFER")
    hs._FLASHHEAD["ready"] = False                                  # no drawn head: nothing to name, today's rule
    assert go()[0] == "buffered"


def test_a_quick_first_hop_streams_as_today(run):
    go, _ = run
    path, prep, line = go(first_after_s=0.0)
    assert path == "stream" and "slow_kept_stream_ms" not in line


def test_the_switch_defaults_on():
    os.environ.pop("HOUSE_SPEAK_ANNOUNCED_SLOW_KEEPS", None)
    assert hs.announced_slow_keeps_on() is True
