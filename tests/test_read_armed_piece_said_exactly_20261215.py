"""12-15 08:53 run 4: a reading's next piece (471 chars) was prespoken while p1 played, then p1 ended under load, the load-sized cut gave a 187-char piece,
the prespoken process was thrown away (text differs) and the rest was re-split 187 + 111 + 171: 6.8 s of silence. speak_long now says the ARMED piece
exactly (as the streamed reader does with `_want`) - switch EAR_BRIDGE_READ_ARMED_EXACT, default 1."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
from crissa_bridge import ear_bridge as eb  # noqa: E402

S = "This is a sentence of a fair length that goes on a bit. "
TEXT = (S * 14).strip()


def _run(monkeypatch, switch):
    got, armed = [], []
    monkeypatch.setattr(eb, "speak_blocking", lambda t, **k: got.append(t))
    monkeypatch.setattr(eb, "READ_CHUNK", 400)
    monkeypatch.setattr(eb, "prespeak_pieces_on", lambda: True)
    monkeypatch.setattr(eb, "_arm_next_piece", lambda cur, nxt, *a, **k: armed.append(nxt))
    real, calls = eb.next_reading_piece, {"n": 0}

    def shifting(rest, pos, **kw):
        calls["n"] += 1
        if calls["n"] > 2:                                   # the load rises after the arm: sentence-sized pieces
            kw["chunk"] = kw["target"] = 120
        return real(rest, pos, **kw)
    monkeypatch.setattr(eb, "next_reading_piece", shifting)
    if switch is not None:
        monkeypatch.setenv("EAR_BRIDGE_READ_ARMED_EXACT", switch)
    eb.speak_long(TEXT, voice="crissa")
    return got, armed


def test_the_piece_armed_for_prespeak_is_the_piece_said(monkeypatch):
    import time
    got, armed = _run(monkeypatch, None)
    time.sleep(0.1)
    assert armed and got[1] == armed[0]


def test_switch_off_is_today(monkeypatch):
    got, armed = _run(monkeypatch, "0")
    assert armed and got[1] != armed[0]
