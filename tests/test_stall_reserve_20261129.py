"""TWO FAULTS FOUND IN CANDIDATE B'S PRE-CHECK (2026-11-29, the scratch player.log):
(1) "stall: plan: v2-stall-smile" -> "stall: play: she is on the air" -> 0.2 s later "stall: play: no stall is reserved":
    a play refused for a passing reason ate the reservation. Now only a play that starts, an explicit end or the 6 s life
    running out clears it.
(2) "no stall: a 5.60 s wait is over 4.5 s": the ceiling refused the waits that need a stall most. Now ONE stall plays inside
    a wait of up to HOUSE_STALL_MAX_S (default 9.0; the rest of the wait she is on the plate), said in the log; above it,
    heads-down or her loop as before; never two in one wait."""
from __future__ import annotations

import pytest

from test_stall_play_20261129 import ANCHORS, FADE, PLATE, SN, STALLS, _play_through, _world  # noqa: F401  (lib/ on the path)

import tool_work_down as T  # noqa: E402


@pytest.fixture(autouse=True)
def _dials(monkeypatch):
    for k in ("HOUSE_STALL_MIN_S", "HOUSE_STALL_MAX_S", "HOUSE_STALL_GAP_S", "HOUSE_STALL_RESERVE_S", "HOUSE_STALL_HEARD_S",
              "HOUSE_STALL_PLAY", "HOUSE_STALL_PLAN", "HOUSE_STALL_ANY_LISTEN", "HOUSE_TOOL_WORK_DOWN"):
        monkeypatch.delenv(k, raising=False)


# ---- (1) a refused play keeps the reservation ----------------------------------------------------------------------------
def test_a_play_refused_on_the_air_keeps_the_reservation_and_the_next_ask_plays_it():
    st, ph, clock, _ = _world()
    pick = st.plan(ph, 3.0, ANCHORS)["pick"]
    ph.mouth.on = True                              # the log: "stall: play: she is on the air"
    assert st.play_pick(ph, pick, "", ANCHORS)["why"] == "she is on the air"
    assert st.reserved and st.reserved["pick"] == pick
    clock.t += 0.2                                  # house-speak asks again 0.2 s later
    ph.mouth.on = False
    out = st.play_pick(ph, pick, "", ANCHORS)
    assert out["played"] == pick, out               # was: "no stall is reserved"
    assert st.reserved is None


def test_a_play_refused_while_he_speaks_keeps_the_reservation():
    st, ph, clock, _ = _world()
    pick = st.plan(ph, 3.0, ANCHORS)["pick"]
    assert st.play_pick(ph, pick, "", ANCHORS, heard=True)["why"] == "he is speaking"
    assert st.reserved["pick"] == pick
    clock.t += 0.5
    assert st.play_pick(ph, pick, "", ANCHORS)["played"] == pick


def test_a_play_refused_during_a_move_keeps_it_too():
    st, ph, clock, _ = _world()
    pick = st.plan(ph, 3.0, ANCHORS)["pick"]
    ph._arm_cam(PLATE, kind="fade")
    assert "move" in st.play_pick(ph, pick, "", ANCHORS)["why"] and st.reserved
    clock.t += FADE
    ph.cam_done()
    assert st.play_pick(ph, pick, "", ANCHORS)["played"] == pick


def test_the_reservation_still_dies_at_six_seconds():
    st, ph, clock, _ = _world()
    pick = st.plan(ph, 3.0, ANCHORS)["pick"]
    ph.mouth.on = True
    st.play_pick(ph, pick, "", ANCHORS)
    clock.t += 6.1
    ph.mouth.on = False
    assert "ran out" in st.play_pick(ph, pick, "", ANCHORS)["why"] and st.reserved is None
    assert st.ask(ph, 3.0, "", ANCHORS)["played"]   # no longer holds other stalls back


def test_an_explicit_end_clears_the_reservation():
    st, ph, clock, _ = _world()
    pick = st.plan(ph, 3.0, ANCHORS)["pick"]
    st.end(ph, "asked")
    assert st.reserved is None
    assert st.play_pick(ph, pick, "", ANCHORS)["why"] == "no stall is reserved"


def test_while_reserved_a_plain_ask_is_still_refused():
    st, ph, clock, _ = _world()
    st.plan(ph, 3.0, ANCHORS)
    assert "reserved" in st.ask(ph, 3.0, "", ANCHORS)["why"]


# ---- (2) one stall inside a longer wait ---------------------------------------------------------------------------------
def test_a_5_6_s_wait_plays_one_stall_and_says_so():
    st, ph, clock, notes = _world()
    out = st.ask(ph, 5.6, "r1-p3", ANCHORS)          # the log: "a 5.60 s wait is over 4.5 s"
    assert out["played"] in STALLS, out
    assert "one stall inside a 5.6 s wait" in out["why"] and "one stall inside a 5.6 s wait" in notes[-1]
    assert out["lands_at"] == round(clock.t + FADE + SN / 24.0, 3)   # one clip: the rest of the wait on the plate


def test_a_short_wait_reads_as_before():
    st, ph, clock, _ = _world()
    out = st.ask(ph, 2.0, "", ANCHORS)
    assert out["played"] and "one stall inside" not in out["why"]


@pytest.mark.parametrize("need, played", [(9.0, True), (9.01, False), (12.0, False)])
def test_the_ceiling_is_nine_seconds(need, played):
    st, ph, clock, _ = _world()
    out = st.ask(ph, need, "", ANCHORS)
    assert bool(out["played"]) is played, out
    if not played:
        assert "over 9.0 s" in out["why"] and "never a chain" in out["why"]


def test_the_dial_still_moves_the_ceiling(monkeypatch):
    monkeypatch.setenv("HOUSE_STALL_MAX_S", "6")
    st, ph, clock, _ = _world()
    assert "over 6.0 s" in st.ask(ph, 6.5, "", ANCHORS)["why"]
    assert T.stall_max_s() == 6.0


def test_plan_takes_the_long_wait_too():
    st, ph, clock, _ = _world()
    out = st.plan(ph, 7.0, ANCHORS)
    assert out["pick"] in STALLS
    p = st.play_pick(ph, out["pick"], "", ANCHORS)
    assert p["played"] == out["pick"] and "one stall inside a 7.0 s wait" in p["why"]


def test_never_two_stalls_in_one_wait():
    st, ph, clock, _ = _world()
    st.ask(ph, 8.0, "", ANCHORS)
    assert "already playing" in st.ask(ph, 8.0, "", ANCHORS)["why"]
    _play_through(st, ph, clock)                     # the stall lands; the wait goes on on the plate
    assert "ago" in st.ask(ph, 8.0 - SN / 24.0, "", ANCHORS)["why"]   # the rest of the same wait: no second stall
