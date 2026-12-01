"""(e4 2026-11-28, JOB 1 proven by his traced run ~11:02, player.log 64143-64160) piece 2 'prep-4108530-...-r' was DRAWN at
t0+0.456 s with 28 pictures; 0.26 s later the slot closed it 'no rows on the sheet' with 39 s of its sound still ahead, and the
rest of the line was 'no sound for a line yet' = her tiles. The sheet was empty for ONE read: lib/mouth_mailbox.ingest wipes
frames and pcm on any post whose air_at differs. HOUSE_FLASHHEAD_EMPTY_SHEET_KEEPS=1: an empty sheet never closes a line whose
own sound end is still ahead of now. Model-free: the slot with no service (start=False) and a fake clock."""
from __future__ import annotations

import base64
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import flashhead_live as FL  # noqa: E402

SR = 24000


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


def _rows(t0, n, name, row_s=0.1):
    blob = base64.b64encode(b"\x01\x00" * int(SR * row_s)).decode()
    return [[round(t0 + i * row_s, 4), blob, name] for i in range(n)]


def _replay(monkeypatch, keep: bool):
    monkeypatch.setenv("HOUSE_FLASHHEAD_LINE_BY_NAME", "1")
    monkeypatch.setenv("HOUSE_FLASHHEAD_EMPTY_SHEET_KEEPS", "1" if keep else "0")
    clock = Clock(1000.0)
    live = FL.Live(url="http://127.0.0.1:9", start=False, clock=clock)
    name = "prep-4108530-1795881708659-r"
    live.feed(_rows(1000.0, 40, name), SR)          # 4 s of her sound on the sheet (39 s in his run)
    assert live._line == name
    live._ln = "drawn"                              # its first pictures were taken: the line is drawn
    clock.t = 1000.0 + 0.456 + 0.26
    live.feed([], SR)                                # ONE empty read: a post with another air_at wiped the mailbox
    held = live._line
    live.feed(_rows(1000.0 + 0.8, 10, name), SR)     # her sound comes back on the sheet
    return held, live._line, name


def test_today_one_empty_read_closes_a_drawn_line_with_its_sound_still_ahead(monkeypatch):
    held, after, name = _replay(monkeypatch, keep=False)
    assert held is None                              # the fault: the rest of the line is her tiles


def test_on_an_empty_read_keeps_the_line_while_its_sound_is_ahead(monkeypatch):
    held, after, name = _replay(monkeypatch, keep=True)
    assert held == name and after == name


def test_on_an_empty_sheet_after_the_line_has_ended_still_closes_it(monkeypatch):
    monkeypatch.setenv("HOUSE_FLASHHEAD_LINE_BY_NAME", "1")
    monkeypatch.setenv("HOUSE_FLASHHEAD_EMPTY_SHEET_KEEPS", "1")
    clock = Clock(1000.0)
    live = FL.Live(url="http://127.0.0.1:9", start=False, clock=clock)
    live.feed(_rows(1000.0, 10, "L"), SR)            # 1 s of sound
    clock.t = 1000.0 + 1.0 + 0.1                     # past its own end
    live.feed([], SR)
    assert live._line is None
