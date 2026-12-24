"""His turn in three pieces (2026-11-25, house-rails-09; his rule, through dd: "crissa still must wait and any edits would
require cancel resend and the new pause until it doesnt user never knows the diff"). Each time he goes on before her mouth
opens, her draft is cancelled silently, the WHOLE turn so far (every piece, never only the last) is the next ask, and her
mouth waits a fresh quiet after his newest piece. Two arrival orders: piece 3 lands after the joined draft (1 + 2) has
begun, or while the cancelled draft of piece 1 is still ending. The 11-12 fault (a gathered turn judged by its last
piece's voice) is covered by test_join_best_voice_20261112; here the words and the waits."""
from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import crissa_home  # noqa: E402
from crissa_bridge import ear_bridge as eb  # noqa: E402
from crissa_bridge import speculate  # noqa: E402

P1, P2, P3 = "So I was thinking about the trip", "and whether we should leave on Friday", "or wait until Sunday morning"
ALL3 = " ".join((P1, P2, P3))


@pytest.fixture()
def pack(monkeypatch):
    monkeypatch.setattr(crissa_home, "is_house", lambda manifest=None: False)
    for k in ("CRISSA_EAR_SPECULATE", "CRISSA_SPEAK_GAP_S", "CRISSA_EAR_END_S", "CRISSA_TURN_FINAL_S"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("CRISSA_TURN_FINAL_S", "1.0")    # timings below are read against a 1.0 s dial; the shipped default is 2.0 (no gap, 12-18)
    monkeypatch.setenv("CRISSA_CONSIDER", "off")
    speculate.reset()
    speculate.finished()
    monkeypatch.setitem(speculate._POLL, "thread", None)
    logs, notes = [], []
    monkeypatch.setattr(eb, "_log", lambda ev: logs.append(ev))
    monkeypatch.setattr(eb, "_get", lambda url, timeout=1.0: {})
    monkeypatch.setattr(eb, "try_handle_utterance", lambda *a, **k: False)
    monkeypatch.setattr(eb.id_gate, "gating", lambda: False)
    monkeypatch.setattr(eb.id_gate, "house_command", lambda *a, **k: False)
    monkeypatch.setattr(eb.heard_roll, "note", lambda *a, **k: notes.append(a))
    monkeypatch.setattr(eb, "_dispatch_busy", True)
    monkeypatch.setattr(eb, "_pending", None)
    yield logs, notes
    speculate.finished()
    speculate.reset()


def _status(speech_age: float) -> dict:
    return {"in_utterance": False, "decoding": False, "speech_at": time.time() - speech_age}


def test_piece_three_after_the_joined_draft_began(pack):
    logs, notes = pack
    tok = eb._cancel_token
    speculate.begin(P1, {"kind": "session"}, tok)                   # her draft on piece 1
    eb.schedule_dispatch(P2, {"kind": "session"})                    # he goes on
    assert eb._cancel_token == tok + 1 and eb._pending[0] == " ".join((P1, P2))
    assert speculate.refuse(tok)                                     # draft 1's mouth never opens
    # the cancelled draft ends; the joined turn (1 + 2) is the next ask (as _finish_dispatch does)
    speculate.finished()
    joined, m = eb._pending
    eb._pending = None
    speculate.begin(joined, m, eb._cancel_token)
    eb.schedule_dispatch(P3, {"kind": "session"})                    # he goes on again
    assert eb._cancel_token == tok + 2
    assert eb._pending[0] == ALL3                                    # EVERY piece, in order, not only the last
    assert eb._pending[1].get("spec_restart") == 2
    assert [e["event"] for e in logs] == ["spec_restart", "spec_restart"] and notes == []   # nothing on the Wall


def test_piece_three_while_draft_one_is_still_ending(pack):
    logs, notes = pack
    tok = eb._cancel_token
    speculate.begin(P1, {"kind": "session"}, tok)
    eb.schedule_dispatch(P2, {"kind": "session"})                    # draft 1 cancelled, 1 + 2 pending
    eb.schedule_dispatch(P3, {"kind": "session"})                    # draft 1 not ended yet: joined onto the pending
    assert eb._pending[0] == ALL3
    assert eb._cancel_token == tok + 1                               # cancelled once; nothing new was in flight
    assert [e["event"] for e in logs] == ["spec_restart", "coalesce"]
    assert notes == []                                               # 11-25: no false "not sent - queued" on his roll


def test_a_piece_queued_behind_her_open_mouth_still_shows_queued(pack):
    logs, notes = pack
    speculate.begin("What time is it", {}, eb._cancel_token)
    speculate.after_poll({"in_utterance": False, "decoding": False, "speech_at": time.time() - 5})
    assert speculate.commit(eb._cancel_token)                        # her mouth opened: the old rule
    eb.schedule_dispatch("and the date", {"kind": "session"})
    assert eb._pending[0] == "and the date" and notes and notes[-1][2] == "queued: she answers after this"


def test_the_fresh_quiet_counts_from_his_newest_piece(pack, monkeypatch):
    tok = eb._cancel_token
    speculate.begin(ALL3, {"kind": "session"}, tok)
    speculate.after_poll(_status(0.5))                               # he was heard 0.5 s ago: not final
    assert not speculate.final_ok()
    speculate.after_poll(_status(2.5))                               # 2.0 s of quiet since his last piece: final
    assert speculate.final_ok()
