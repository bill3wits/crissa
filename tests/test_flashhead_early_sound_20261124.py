"""Her sound reaches the drawn head as it is made (2026-11-24, after the second painter-pair proof: every picture late).

Pinned with a fake voice stream and a fake player mailbox, no service: the read-ahead hands the player loop the same bytes in
the same pieces and order, with the starve rule; each piece is posted at once, before its play time, stamped exactly as
MouthAir stamps the same bytes today; the sheet's rows (rms, classes, times) are unchanged and carry no sound when the
early copy is on; off = today's path, untouched."""
from __future__ import annotations

import base64
import importlib.util
import queue
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("house_speak_fh_early", ROOT / "scripts" / "house-speak.py")
hs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(hs)
SR = 24000


class _Sink:
    """Stands in for MouthAir's post queue: keeps every payload, never posts."""

    def __init__(self):
        self.items = []

    def put_nowait(self, item):
        self.items.append(item)

    def get(self, timeout=None):
        time.sleep(timeout or 0.01)
        raise queue.Empty


def _air(air_at):
    a = hs.MouthAir(air_at, SR)
    a._q = _Sink()
    return a


def _pcm(seconds, value=1200):
    import numpy as np
    return (np.full(int(seconds * SR), value, dtype="<i2")).tobytes()


class _Voice:
    """A voice response: pieces come out of read(n) one at a time; `gate` holds the rest back to test the starve rule."""

    def __init__(self, pieces, gate=None):
        self.pieces = list(pieces)
        self.gate = gate
        self.closed = False
        self.ends = [1, 2, 3]            # a reader's own field (pc.end reads such fields)

    def read(self, n):
        if self.gate is not None and len(self.pieces) == 1:
            self.gate.wait(5)
        return self.pieces.pop(0) if self.pieces else b""

    def close(self):
        self.closed = True


def test_read_ahead_hands_the_player_the_same_bytes_in_the_same_order():
    pieces = [b"\x01\x00" * 100, b"\x02\x00" * 100, b"\x03\x00" * 50]
    seen = []
    ra = hs._ReadAhead(_Voice(pieces), 200, seen.append)
    got = [hs._http_read(ra, 200, timeout_s=2.0) for _ in range(4)]
    assert got == pieces + [b""] and seen == pieces
    assert ra.ends == [1, 2, 3]                      # a reader's own fields reach through
    ra.close()


def test_read_ahead_keeps_the_starve_rule():
    gate = threading.Event()
    ra = hs._ReadAhead(_Voice([b"\x01\x00", b"\x02\x00"], gate=gate), 2, lambda b: None)
    assert hs._http_read(ra, 2, timeout_s=1.0) == b"\x01\x00"
    with pytest.raises(TimeoutError):
        hs._http_read(ra, 2, timeout_s=0.2)
    gate.set()
    assert hs._http_read(ra, 2, timeout_s=2.0) == b"\x02\x00"


def test_early_rows_are_stamped_as_mouthair_stamps_the_same_bytes(monkeypatch):
    monkeypatch.setattr(hs, "_LEAD", {"s": 0.083})
    air_at = time.time() + 30.0                     # far ahead: no self-correction of air_at in feed()
    today = _air(air_at)
    pieces = [_pcm(1.0, 900), _pcm(1.0, 1500), _pcm(0.5, 700)]
    for p in pieces:
        today.feed(p)
    today._flush()
    rows_today = [(it["pts0"], len(base64.b64decode(it["pcm16"]))) for it in today._q.items if it.get("pcm16")]
    posted = []
    ah = hs._AheadPcm(SR, post=posted.append)
    for p in pieces:
        ah.add(p)
    ah.start(_air(air_at))
    deadline = time.time() + 3
    while len(posted) < 3 and time.time() < deadline:
        time.sleep(0.01)
    early = [(it["pts0"], len(base64.b64decode(it["pcm16"]))) for it in posted]
    assert len(early) == 3
    # the first sample of each early row has exactly today's stamp for that sample
    today_starts = {}
    off = 0
    for pts, n in rows_today:
        today_starts[off] = pts
        off += n
    off = 0
    for pts, n in early:
        assert off in today_starts, off
        assert pts == pytest.approx(today_starts[off], abs=1e-4)
        off += n
    assert sum(n for _, n in early) == sum(len(p) for p in pieces)
    assert early[0][0] == pytest.approx(air_at - 0.083, abs=1e-4)
    # and every row went out before the moment it is heard
    assert all(at < pts for at, pts, _ in ah.posted)


def test_rows_before_air_at_wait_then_go_at_once_and_later_rows_go_as_they_come():
    posted = []
    ah = hs._AheadPcm(SR, post=posted.append)
    ah.add(_pcm(0.5))
    time.sleep(0.05)
    assert posted == []                              # no air_at yet: held
    ah.start(_air(time.time() + 10))
    ah.add(_pcm(0.25))
    deadline = time.time() + 3
    while len(posted) < 2 and time.time() < deadline:
        time.sleep(0.01)
    assert [len(base64.b64decode(p["pcm16"])) for p in posted] == [int(0.5 * SR) * 2, int(0.25 * SR) * 2]
    assert posted[1]["pts0"] - posted[0]["pts0"] == pytest.approx(0.5, abs=1e-3)
    assert all(p["air_at"] == posted[0]["air_at"] for p in posted)


def test_an_odd_byte_waits_for_its_partner():
    posted = []
    ah = hs._AheadPcm(SR, post=posted.append)
    ah.start(_air(time.time() + 10))
    ah.add(b"\x01\x00\x02")
    ah.add(b"\x00")
    deadline = time.time() + 2
    while len(posted) < 2 and time.time() < deadline:
        time.sleep(0.01)
    assert [base64.b64decode(p["pcm16"]) for p in posted] == [b"\x01\x00", b"\x02\x00"]
    assert posted[1]["pts0"] - posted[0]["pts0"] == pytest.approx(1.0 / SR, abs=1e-4)


def test_the_sheet_rows_are_unchanged_and_carry_no_sound_when_the_early_copy_is_on():
    air_at = time.time() + 30.0
    a, b = _air(air_at), _air(air_at)
    b._pcm_ahead = True
    for p in (_pcm(0.3, 800), _pcm(0.7, 2000), _pcm(0.4, 300)):
        a.feed(p)
        b.feed(p)
    a._flush()
    b._flush()
    strip = lambda items: [{k: v for k, v in it.items() if k != "pcm16"} for it in items if it.get("rms")]
    assert strip(a._q.items) == strip(b._q.items)
    assert any(it.get("pcm16") for it in a._q.items)
    assert not any(it.get("pcm16") for it in b._q.items)


def test_off_is_todays_path(monkeypatch):
    monkeypatch.setattr(hs, "_FLASHHEAD", {})
    assert hs.flashhead_early_on({}) is False                         # the drawn head is not on
    monkeypatch.setattr(hs, "_FLASHHEAD", {"ms": 1300.0})
    assert hs.flashhead_early_on({}) is True
    assert hs.flashhead_early_on({"HOUSE_SPEAK_FLASHHEAD_EARLY": "0"}) is False
    body = (ROOT / "scripts" / "house-speak.py").read_text().split("def voice_stream_play(", 1)[1].split("\ndef ", 1)[0]
    assert ("ahead = _AheadPcm(sr) if (flashhead_early_on() and not hold_on and abs(TEMPO - 1.0) < 0.01) else None"
            in body)
    assert "        resp = _ReadAhead(resp, read_bytes, ahead.add)" in body
    assert body.index("if ahead is not None:\n                air._pcm_ahead = True\n                ahead.start(air)") \
        < body.index("prefill_need = 2 * int(sr * prebuf_ms / 1000.0)")
    # the player path itself is untouched: the same pad, prebuffer and writes
    # (11-25: the pad is lead_s = LEAD_SILENCE_MS unless a joined rest (b) cuts it to its time)
    assert "lead_s = LEAD_SILENCE_MS / 1000.0" in body and 'pad = b"\\x00" * (2 * int(sr * lead_s))' in body
    assert body.count("sink_in.write(") == 2


def test_the_default_lead_is_1300():
    assert hs.FLASHHEAD_LEAD_DEFAULT_MS == 1300.0
