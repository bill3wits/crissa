"""(e4 2026-11-29) house-speak's side of the service's FIRST PIECE HOLD (HOUSE_FLASHHEAD_FIRST_PIECE_HOLD): a held piece's
/line/state carries hold_s, and _wait_drawn's ready cap grows by it, so the hold (one more chunk, at most 1.2 s) is not cut
by a cap that began counting before the piece was promoted (the record's r41892-0-p3 waited from 1.5 s BEFORE its
promotion). 77's review question: a piece WITHOUT hold_s (the hold off, or not held) waits exactly as before."""
from __future__ import annotations

import importlib.util
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_s = importlib.util.spec_from_file_location("house_speak_first_piece_hold", ROOT / "scripts" / "house-speak.py")
hs = importlib.util.module_from_spec(_s)
_s.loader.exec_module(hs)


@pytest.fixture(autouse=True)
def fresh():
    hs._LINE.clear()
    yield
    hs._LINE.clear()


def _prep(states):
    """A prepared line whose /line/state answers come from states(now) (the real _Prepared.shown_s parses them)."""
    t = {"now": 0.0}
    ns = types.SimpleNamespace(line="P", refused="", retry=lambda: False, declined="", full_chunks=None)
    ns._get = lambda path: states(t["now"])
    ns.shown_s = lambda: hs._Prepared.shown_s(ns)
    return ns, t


def _wait(ns, t, cap_s=3.0):
    return hs._wait_drawn(ns, cap_s=cap_s, chunk_s=1.12, busy=lambda: 0, clock=lambda: t["now"],
                          sleep=lambda dt: t.__setitem__("now", t["now"] + dt))


def test_a_held_piece_waits_past_the_ready_cap_by_its_hold():
    # the record's timeline: her wait starts 1.5 s before the promotion; the first chunk is in hand at 2.5 s (held: shown 0),
    # the second at 3.7 s (released: one chunk in hand, the service reports it)
    def st(now):
        if now < 3.7:
            return {"line": "P", "in_hand": True, "sound_s": 41.7, "lead_chunks": 0, "shown_drawn_s": 0.0,
                    **({"hold_s": 1.2} if now >= 1.5 else {})}
        return {"line": "P", "in_hand": True, "sound_s": 41.7, "lead_chunks": 0, "shown_drawn_s": 2.24}
    ns, t = _prep(st)
    waited = _wait(ns, t)
    assert waited == pytest.approx(3.7, abs=0.05) and hs._LINE["drawn_wait_why"] == "drawn"
    assert hs._LINE["first_piece_hold_s"] == 1.2


def test_the_hold_still_ends_at_its_own_cap():
    ns, t = _prep(lambda now: {"line": "P", "in_hand": True, "sound_s": 41.7, "lead_chunks": 0, "shown_drawn_s": 0.0,
                               "hold_s": 1.2})
    waited = _wait(ns, t)
    assert waited == pytest.approx(4.2, abs=0.05) and hs._LINE["drawn_wait_why"] == "cap"     # 3.0 + 1.2, never more


def test_a_piece_without_a_hold_waits_exactly_as_before():
    ns, t = _prep(lambda now: {"line": "P", "in_hand": True, "sound_s": 41.7, "lead_chunks": 0, "shown_drawn_s": 0.0})
    waited = _wait(ns, t)
    assert waited == pytest.approx(3.0, abs=0.05) and hs._LINE["drawn_wait_why"] == "cap"
    assert "first_piece_hold_s" not in hs._LINE
