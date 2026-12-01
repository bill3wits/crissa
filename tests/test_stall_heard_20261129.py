"""'HE IS SPEAKING' FOR THE STALL = HIS FIRST WORD, NOT A FINISHED TRANSCRIPT (2026-11-29, candidate B's pre-check, the
pressure 'notice' case; the scratch player.log: "end asked: ... (bridge: heard)" twice as his question's transcript
arrived, then "stall: plan: v2-stall-smile", then "stall: play: he is speaking" although the driver had finished its
question). The bridge posts {op: end, why: "he speaks"} three ways: by "bridge: barge" (his first word), "bridge: tool work"
(the tool-work hearing poll) and "bridge: heard" (a finished transcript, after he has stopped). Only the first two mark
him speaking; the third still ends a stall in flight. The end route passes the post's `by` under HOUSE_STALL_PLAN."""
from __future__ import annotations

import pytest

from test_stall_play_20261129 import ANCHORS, COND, FADE, PLATE, STALLS, _world  # noqa: F401  (lib/ on the path)


@pytest.fixture(autouse=True)
def _dials(monkeypatch):
    for k in ("HOUSE_STALL_MIN_S", "HOUSE_STALL_MAX_S", "HOUSE_STALL_GAP_S", "HOUSE_STALL_RESERVE_S", "HOUSE_STALL_HEARD_S",
              "HOUSE_STALL_PLAY", "HOUSE_STALL_PLAN", "HOUSE_STALL_ANY_LISTEN", "HOUSE_TOOL_WORK_DOWN"):
        monkeypatch.delenv(k, raising=False)


def test_the_notice_case_a_finished_transcript_does_not_refuse_the_play():
    st, ph, clock, _ = _world()
    st.end(ph, "he speaks", by="bridge: heard")       # his question's transcript arrives (he has stopped)
    clock.t += 0.1
    st.end(ph, "he speaks", by="bridge: heard")
    clock.t += 0.3
    pick = st.plan(ph, 3.0, ANCHORS)["pick"]
    clock.t += 0.4                                    # "Hang on for me." is said off the drawing
    out = st.play_pick(ph, pick, "", ANCHORS)
    assert out["played"] == pick, out                 # was: "he is speaking"


def test_his_first_word_still_refuses_the_play_and_clears_the_reservation():
    st, ph, clock, _ = _world()
    pick = st.plan(ph, 3.0, ANCHORS)["pick"]
    st.end(ph, "he speaks", by="bridge: barge")
    assert st.reserved is None
    pick = st.plan(ph, 3.0, ANCHORS)["pick"]
    clock.t += 1.0
    assert st.play_pick(ph, pick, "", ANCHORS)["why"] == "he is speaking"


def test_the_tool_work_hearing_poll_counts_as_him_speaking():
    st, ph, clock, _ = _world()
    st.end(ph, "he speaks", by="bridge: tool work")
    pick = st.plan(ph, 3.0, ANCHORS)["pick"]
    assert st.play_pick(ph, pick, "", ANCHORS)["why"] == "he is speaking"


def test_a_finished_transcript_keeps_a_reservation_but_ends_a_stall_in_flight():
    st, ph, clock, _ = _world()
    pick = st.plan(ph, 3.0, ANCHORS)["pick"]
    st.end(ph, "he speaks", by="bridge: heard")
    assert st.reserved and st.reserved["pick"] == pick
    out = st.play_pick(ph, pick, "", ANCHORS)
    assert out["played"] == pick
    clock.t += FADE
    ph.cam_done()
    st.end(ph, "he speaks", by="bridge: heard")       # as before: a heard post ends a stall in flight
    assert ph._cam["to"] == PLATE


def test_without_by_the_old_rule_holds():
    st, ph, clock, _ = _world()
    st.end(ph, "he speaks")
    pick = st.plan(ph, 3.0, ANCHORS)["pick"]
    assert st.play_pick(ph, pick, "", ANCHORS)["why"] == "he is speaking"


def test_the_end_route_passes_by_under_the_switch_and_keeps_the_old_branch():
    new = ('            elif STALL_PLAN and op == "end":\n'
           '                # (2026-11-29) the post\'s own `by`: only his first word and the tool-work hearing poll mean he speaks now\n'
           '                out = st.end(ph, str(body.get("why") or "asked"), by=str(body.get("by") or ""))\n')
    old = '            elif op == "end":\n                out = st.end(ph, str(body.get("why") or "asked"))\n'
    assert COND.count(new) == 1 and COND.count(old) == 1 and COND.index(new) < COND.index(old)
