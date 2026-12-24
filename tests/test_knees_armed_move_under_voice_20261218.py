"""12-18 17:57 (his 'weird face never seen it', reply r24900-0): in the hug-knees pose a compute-recovery wait decided the WAY DOWN (the 12-16 ruling,
CRISSA_KNEES_RECOVERY_WAY_DOWN): the move was marked and armed (knees_force_down + knees_arm) and house-speak drew the next pieces for the DESK square. But the
player's frame step (knees_go_now) asks the rule with speaking=True, and the rule took an armed move only when it had a LEAVE REASON of its own (new turn,
first tool call, repose over); a move forced by the recovery (or by a document job, knees_leave_now) has none, so the answer was 'pose: speaking' (read ->
multitask) and the glass stayed in the pose for the rest of the reading. Every desk-drawn picture was then refused there ('pose cross') and the player
pasted the pose loop's silent tiles: a closed mouth under her voice for 11.6 s. The cure: an ARMED move is taken at once, speaking or not (armed = a line
waits for it). CRISSA_KNEES_ARMED_MOVE_UNDER_VOICE, default 1; 0 = as before. No card, no sound."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "lib"), str(ROOT / "scripts"), str(ROOT / "tests")]
import conductor as C  # noqa: E402
import crissa_knees_loops as K  # noqa: E402
from test_knees_recovery_way_down_20261216 import DOWN, LB, LC, READY, _ph, _stall  # noqa: E402

SW = "CRISSA_KNEES_ARMED_MOVE_UNDER_VOICE"


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("CRISSA_CASUAL_KNEES_LOOPS", "1")
    for n in ("CRISSA_KNEES_RECOVERY_WAY_DOWN", "CRISSA_KNEES_RECOVERY_LOOP_MAX_S", "CRISSA_KNEES_POSE_STALL", "CRISSA_KNEES_WAY_DOWN", SW,
              "CRISSA_KNEES_AS_FLOURISH", "CRISSA_KNEES_MOVE_AT_PIECE", "CRISSA_KNEES_MOVE_NOW"):
        monkeypatch.delenv(n, raising=False)
    monkeypatch.setenv("HOUSE_STALL_MIN_S", "1.2")
    monkeypatch.setattr(C, "_casual_allowed", lambda: True)      # Secure + Casual both on (his Wall that night): no leave reason of the rule's own


def _recovery_marked(key=LC):
    st, sp, t = _stall()
    ph = _ph(key)
    out = st.ask(ph, 20.0, "x", (), busy=False, tool=None, ready=READY)
    assert out["played"] == DOWN and out["way_down"] is True                # the recovery chose the way down, keyed the desk
    k = ph.seq._knees()
    assert k.move == "down" and k.armed is True                             # decided AND armed: 'the player's frame step starts it at once'
    return ph, k, t["n"]


@pytest.mark.parametrize("key", [LB, LC])
def test_the_recovery_way_down_is_taken_by_the_frame_step_while_she_speaks(key):
    ph, k, now = _recovery_marked(key)
    assert ph.seq.knees_go_now(key, now + 0.05) == (DOWN, True)             # the 17:56:19 answer was ('v2-knees-loop-multitask', True): 'pose: speaking'
    assert k.move is None and ph.seq.knees_armed() is False


def test_the_recovery_way_down_is_taken_at_a_loop_end_while_she_speaks():
    ph, k, now = _recovery_marked()
    got = k.next(now + 1.0, LC, ph.seq.graph, secure=True, casual_on=True, speaking=True, conversation=False)
    assert got == (DOWN, True)


def test_a_document_jobs_move_is_taken_under_her_voice_too():
    ph = _ph(LC)
    s = ph.seq
    k = s._knees()
    s.hold_flourishes = False
    assert s.knees_leave_now(1000.0) is True and k.armed is True            # a document job's hold, no line on the air at that instant
    assert k.next(1000.5, LC, s.graph, secure=True, casual_on=True, speaking=True, conversation=False) == (DOWN, True)


def test_a_decided_move_that_is_not_armed_still_waits_for_a_piece_start():
    ph = _ph(LC)
    k = ph.seq._knees()
    k.move, k.move_why, k.armed = "down", "a piece drawn for the desk found the glass in the pose", False
    got = k.next(1000.0, LC, ph.seq.graph, secure=True, casual_on=True, speaking=True, conversation=False)
    assert got[0] != DOWN and got[0].startswith("v2-knees-loop") and k.move == "down"   # the 12-14 rule stands: never mid-line (the loop it
    #                                                                       stays on is the rule's own pick, at random among the pose's loops)


def test_the_switch_off_is_the_old_answer(monkeypatch):
    monkeypatch.setenv(SW, "0")
    ph, k, now = _recovery_marked()
    got = ph.seq.knees_go_now(LC, now + 0.05)
    assert got[0] != DOWN and got[0].startswith("v2-knees-loop")             # 'pose: speaking' and the move left pending: the fault as it ran 12-18
    assert k.move == "down" and k.armed is True


def test_the_switch_ships_on_in_the_wall_defaults():
    import json
    env = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text())["env"]
    assert str(env.get(SW)) == "1"
    assert K.armed_move_under_voice_on({}) is True and K.armed_move_under_voice_on({SW: "0"}) is False
