"""E3 fix 1 (build 26, EAR_BRIDGE_PRESPEAK_RECOVER, dark): one held start must not cost every later piece its early speak.

The bench twin of 12-05 (floor145, ARM ON; fixture from its bridge and house-speak logs): the first piece of a long
reading was held 9.7 s by a planned stall before its voice, past prespeak's 8 s wait, so the next piece was not spoken
ahead; started cold, that piece was held again (a silent fill, 9.4-16.4 s), and so on: `prespeak_skipped:
clause_not_on_air` for 5 of 5 later pieces. No state in prespeak was poisoned (gen and item are per arm): the cascade is
cold start -> held start -> give-up. The fix: while the clause's own line is still held, unaired, by its house-speak (a
pause house-speak and the player know), the wait covers it, up to EAR_BRIDGE_PRESPEAK_HOLD_MAX_S. Off = today."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from crissa_bridge import ear_bridge as B
from crissa_bridge import prespeak as P

FIX = json.loads((Path(__file__).parent / "fixtures" / "prespeak-held-start-floor145-20261205.json").read_text())


class _Clock:
    def __init__(self):
        self.now = 1_000_000.0

    def time(self):
        return self.now

    def sleep(self, s):
        self.now += s


class _Proc:
    def __init__(self):
        self.pid, self.killed = 999999, False

    def poll(self):
        return 0 if self.killed else None

    def terminate(self):
        self.killed = True


def _arm_during(monkeypatch, held_s, *, held_signal=True, recover="1", hold_max=None):
    """Arm the next piece while a line started at t0 is held `held_s` before its air. Returns (spawned, log)."""
    clk = _Clock()
    monkeypatch.setattr(P, "time", clk)
    monkeypatch.setattr(P, "on", lambda: True)
    monkeypatch.setenv("EAR_BRIDGE_PRESPEAK_RECOVER", recover)
    if hold_max is not None:
        monkeypatch.setenv("EAR_BRIDGE_PRESPEAK_HOLD_MAX_S", str(hold_max))
    else:
        monkeypatch.delenv("EAR_BRIDGE_PRESPEAK_HOLD_MAX_S", raising=False)
    t0 = clk.now
    pre, spawned, log = P.Pre(), [], []

    def air_at():                     # the player keeps its LAST line's air until this one is on the air
        return t0 + held_s if clk.now >= t0 + held_s else t0 - 30.0

    def held():                       # this line's own house-speak runs, unaired
        return held_signal and clk.now < t0 + held_s

    th = pre.arm("The next piece.", 1, t0, spawn=lambda txt: (spawned.append(txt) or _Proc(), None),
                 air_at=air_at, token_now=lambda: 1, log=log.append, sleep=clk.sleep, held=held)
    th.join(5)
    assert not th.is_alive()
    return spawned, log


def test_the_bench_cascade_is_reproduced_with_the_switch_off(monkeypatch):
    armed = [r for r in FIX["pieces"][:-1]]           # each piece arms the one after it; the last has none
    skipped = 0
    for r in armed:
        spawned, log = _arm_during(monkeypatch, r["held_s"], recover="0")
        skipped += any(e.get("why") == "clause_not_on_air" for e in log)
        assert not spawned
    assert skipped == FIX["skipped_in_log"] == 5


def test_with_the_switch_on_every_held_piece_is_still_spoken_ahead(monkeypatch):
    for r in FIX["pieces"][:-1]:
        spawned, log = _arm_during(monkeypatch, r["held_s"])
        assert spawned == ["The next piece."], r
        started = [e for e in log if e["event"] == "prespeak_started"]
        assert started and started[0]["late_s"] == pytest.approx(r["held_s"], abs=0.25)
        assert any(e["event"] == "prespeak_wait_extended" for e in log)
        assert not any(e["event"] == "prespeak_skipped" for e in log)


def test_a_line_that_is_not_held_still_gives_up_at_eight_seconds(monkeypatch):
    # its process ended (or another line is on record) and it never aired: the old give-up, unchanged
    spawned, log = _arm_during(monkeypatch, 9.7, held_signal=False)
    assert not spawned
    assert [e["event"] for e in log] == ["prespeak_skipped"] and "held_s" not in log[0]


def test_a_hold_past_the_cap_gives_up_and_says_how_long(monkeypatch):
    spawned, log = _arm_during(monkeypatch, 40.0, hold_max=20)
    assert not spawned
    sk = [e for e in log if e["event"] == "prespeak_skipped"]
    assert sk and sk[0]["held_s"] == pytest.approx(20.0, abs=0.25)


def test_an_unheld_start_inside_eight_seconds_is_unchanged(monkeypatch):
    spawned, log = _arm_during(monkeypatch, 2.0)
    assert spawned and "late_s" not in log[-1]


def test_the_bridge_reads_held_from_the_clauses_own_running_line(monkeypatch):
    p = _Proc()
    monkeypatch.setattr(B, "_speak_proc", p)
    monkeypatch.setattr(B, "_LINE_START", {"t": 1.0, "text": B.spoken_form("This piece.")})
    assert B.clause_line_held("This piece.")
    assert not B.clause_line_held("Another piece.")          # another line on record
    p.killed = True
    assert not B.clause_line_held("This piece.")             # its process ended
    monkeypatch.setattr(B, "_speak_proc", None)
    assert not B.clause_line_held("This piece.")
