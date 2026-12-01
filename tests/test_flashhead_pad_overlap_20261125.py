"""(e) dd 11-25: the silence pad runs DURING the first chunk's draw; her voice follows once the pictures are in hand, never
before the full pad has played (the sink is already playing silence). Off = today."""
import importlib.util
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
_s = importlib.util.spec_from_file_location("hs_pad", ROOT / "scripts" / "house-speak.py")
HS = importlib.util.module_from_spec(_s)
_s.loader.exec_module(HS)


class Prep:
    refused = ""
    declined = ""
    full_chunks = None

    def __init__(self, clock, ready_at):
        self.clock, self.ready_at = clock, ready_at

    def retry(self):
        return True

    def shown_s(self):
        return 1.12 if self.clock() >= self.ready_at else 0.0


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += s


def _run(ready_after, min_s=0.4):
    c = Clock()
    got = []
    p = Prep(c, 100.0 + ready_after)
    lead = HS._pad_while_drawn(p, got.append, 24000, 100.0, min_s, clock=c, sleep=c.sleep, busy=lambda: 0)
    return lead, sum(len(b) for b in got) / 2 / 24000.0, c.t - 100.0


def test_off_by_default():
    assert HS.pad_overlap_on({}) is False and HS.pad_overlap_on({"HOUSE_SPEAK_FLASHHEAD_PAD_OVERLAP": "1"}) is True


def test_pictures_late_the_voice_follows_them_not_a_pad_later():
    lead, wrote, waited = _run(0.8)
    assert waited >= 0.8 - 1e-6 and abs(wrote - lead) < 1e-6
    assert 0.8 <= lead <= 0.8 + HS.PAD_AHEAD_S + HS.PAD_BLOCK_S + 0.02     # not 0.8 + 0.4 as before


def test_pictures_early_the_full_pad_still_plays():
    lead, wrote, _ = _run(0.0)
    assert lead >= 0.4 - 1e-6 and abs(wrote - lead) < 1e-6


def test_the_silence_is_paced_not_dumped():
    # while waiting, never more than PAD_AHEAD_S of silence queued ahead of real time
    c = Clock()
    seen = []
    p = Prep(c, 101.0)

    def write(b):
        seen.append((c.t, len(b)))
    HS._pad_while_drawn(p, write, 24000, 100.0, 0.4, clock=c, sleep=c.sleep, busy=lambda: 0)
    total = 0.0
    for t, n in seen:
        total += n / 2 / 24000.0
        if t < 101.0:
            assert total - (t - 100.0) <= HS.PAD_AHEAD_S + HS.PAD_BLOCK_S + 1e-6


def test_the_switch_is_wired_in_the_stream_path():
    src = (ROOT / "scripts" / "house-speak.py").read_text()
    assert "overlap = prep is not None and ready and pad_overlap_on()" in src
    assert "lead_s = _pad_while_drawn(prep, player.stdin.write, sr, t_pad, lead_s)" in src
