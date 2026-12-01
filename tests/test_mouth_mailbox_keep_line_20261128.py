"""(e4 2026-11-28, JOB 1) house-speak's _AheadPcm posts the held sound of a piece under air_at A; then MouthAir arms its clock at
her first voice bytes (house-speak.py MouthAir.feed: air_at = max(air_at, now + latency)) and its next post carries air_at B.
The mailbox wiped every sound row on that change, the drawn head's slot read an empty sheet and closed the line (his traced run
~11:02). HOUSE_MOUTH_MAILBOX_KEEP_LINE=1: the same line name keeps its rows; another line still wipes them. Model-free."""
from __future__ import annotations

import base64
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import mouth_mailbox as MB  # noqa: E402

BLOB = base64.b64encode(b"\x01\x00" * 2400).decode()


def _post(mb, air, pts, name):
    mb.ingest({"air_at": air, "sr": 24000, "hop_ms": 20.0, "pts0": pts, "pcm16": BLOB, "fh_line": name})


def _rows(mb):
    return mb.snapshot().get("pcm") or []


def _sequence(monkeypatch, keep, second_name, shift=0.08):
    monkeypatch.setenv("HOUSE_MOUTH_MAILBOX_KEEP_LINE", "1" if keep else "0")
    mb = MB.MouthMailbox()
    a = time.time() + 0.5
    for i in range(5):
        _post(mb, a, a + i * 0.1, "prep-1-r")          # the held sound, under air_at A
    post = {"air_at": a + shift, "sr": 24000, "hop_ms": 20.0, "pts0": a + shift, "rms": [0.1, 0.2]}
    if second_name:
        post["fh_line"] = second_name
    mb.ingest(post)                 # MouthAir's first post after its clock armed: air_at B
    return _rows(mb)


def test_today_a_retimed_post_wipes_the_held_sound(monkeypatch):
    assert _sequence(monkeypatch, keep=False, second_name="prep-1-r") == []


def test_on_the_same_line_keeps_its_sound_rows(monkeypatch):
    assert len(_sequence(monkeypatch, keep=True, second_name="prep-1-r")) == 5


def test_on_another_line_still_wipes_them(monkeypatch):
    assert _sequence(monkeypatch, keep=True, second_name="prep-2") == []


def test_on_an_unnamed_rearm_of_the_same_turn_keeps_them(monkeypatch):
    """his Pocket path: MouthAir's own post carries no line name; its air_at moved 0.08 s later (the clock armed)."""
    assert len(_sequence(monkeypatch, keep=True, second_name=None, shift=0.08)) == 5


def test_on_an_unnamed_post_of_a_new_turn_or_an_earlier_one_still_wipes(monkeypatch):
    assert _sequence(monkeypatch, keep=True, second_name=None, shift=6.0) == []
    assert _sequence(monkeypatch, keep=True, second_name=None, shift=-0.5) == []
