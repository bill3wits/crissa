"""THREE THINGS FROM ROUND 2 ON A REAL PLAYER (2026-11-29, the scratch player.log):
(1) a plan while its reservation is alive answered "a stall is reserved (v2-stall-smile) for 5.3 s more" and house-speak,
    retrying after "she is on the air", took it as a failure (10:33:01): a plan for the same thing is now IDEMPOTENT (ok, the
    same pick and sequence, the life left, why "already reserved"); a spoken plan with a DIFFERENT sequence replaces it;
(2) the gate's checker found "player: 0 started, 0 ended" for a stall that did play: the tick now prints
    "stall: started <key> at frame 0 (from <loop>, fade 0.5 s | no fade)", "stall: landed on <plate> frame 0 after <s> s
    (...) on time | <+s> off lands_at" and "stall: ended early by <who> after <s> s";
(3) the 8 s gap counts from the END of the last stall; a notice + stall + thanks sequence is ONE stall for it, and a work
    warning is never held by it."""
from __future__ import annotations

import random

import pytest

import test_stall_spoken_20261129 as SPK  # noqa: E402  (lib/ on the path, the spoken harness)
from test_stall_play_20261129 import ANCHORS, FADE, PLATE, SN, STALLS, _world  # noqa: F401

import tool_work_down as T  # noqa: E402


@pytest.fixture(autouse=True)
def _dials(monkeypatch):
    for k in ("HOUSE_STALL_MIN_S", "HOUSE_STALL_MAX_S", "HOUSE_STALL_GAP_S", "HOUSE_STALL_RESERVE_S", "HOUSE_STALL_HEARD_S",
              "HOUSE_STALL_PLAY", "HOUSE_STALL_PLAN", "HOUSE_STALL_ANY_LISTEN", "HOUSE_STALL_SPOKEN", "HOUSE_TOOL_WORK_DOWN",
              "HOUSE_TOOL_WORK_ROLES", "HOUSE_TOOL_WORK_SETTLE_S", "HOUSE_TOOL_WORK_PLATE"):
        monkeypatch.delenv(k, raising=False)


libdir = SPK.libdir


def _lines(capsys):
    return [ln for ln in capsys.readouterr().out.splitlines() if ln.startswith("[conductor] stall: ")]


# ---- (1) a plan while its reservation is alive ----------------------------------------------------------------------------
def test_a_second_plan_inside_the_reservation_is_granted_again():
    st, ph, clock, _ = _world()
    first = st.plan(ph, 3.0, ANCHORS)
    clock.t += 0.7                                   # the log: house-speak plans again after "she is on the air"
    again = st.plan(ph, 3.0, ANCHORS)
    assert again["ok"] is True and again["pick"] == first["pick"] and again["frames"] == first["frames"]
    assert again["why"] == "already reserved" and abs(again["life_s"] - (6.0 - 0.7)) < 0.01
    assert st.reserved["until"] == pytest.approx(1006.0)          # the life is not stretched
    assert st.play_pick(ph, first["pick"], "", ANCHORS)["played"] == first["pick"]


def test_after_its_life_a_plan_is_a_new_one():
    st, ph, clock, _ = _world()
    st.plan(ph, 3.0, ANCHORS)
    clock.t += 6.1
    out = st.plan(ph, 3.0, ANCHORS)
    assert out["why"] != "already reserved" and st.reserved["until"] == pytest.approx(clock.t + 6.0)


def test_a_spoken_plan_for_the_same_sequence_is_idempotent_and_a_different_one_replaces_it(libdir):
    sp, st, ph, clock, _ = SPK._world()
    first = sp.plan(ph, SPK.SEQ, SPK.ANCHORS, lib_dir=libdir)
    clock.t += 1.0
    again = sp.plan(ph, SPK.SEQ, SPK.ANCHORS, lib_dir=libdir)
    assert again["ok"] and again["sequence"] == first["sequence"] and again["pick"] == first["pick"]
    assert again["why"] == "already reserved" and abs(again["life_s"] - 5.0) < 0.01
    by_keys = sp.plan(ph, first["sequence"], SPK.ANCHORS, lib_dir=libdir)       # asked again by its keys: the same
    assert by_keys["why"] == "already reserved"
    other = sp.plan(ph, ["thanks"], SPK.ANCHORS, lib_dir=libdir)                # a different sequence: replaced
    assert other["ok"] and other["sequence"] == ["v2-thanks-a"] and other["why"] != "already reserved"
    assert sp.reserved["picks"] == ["v2-thanks-a"]


# ---- (2) the start and the landing in the log ----------------------------------------------------------------------------
def test_a_stall_logs_its_start_and_its_landing_on_time(capsys):
    st, ph, clock, _ = _world()
    capsys.readouterr()
    out = st.ask(ph, 3.0, "r1-p2", ANCHORS)
    clock.t += FADE
    ph.cam_done()
    st.tick(ph)
    clock.t += SN / 24.0
    ph.clip_end()
    st.tick(ph)
    got = _lines(capsys)
    assert got == [
        "[conductor] stall: started %s at frame 0 (from %s, fade 0.5 s)" % (out["played"], PLATE),
        "[conductor] stall: landed on %s frame 0 after %.2f s (asked for line r1-p2), on time" % (PLATE, SN / 24.0),
    ], got


def test_a_stall_after_a_flourish_logs_no_fade(capsys, monkeypatch):
    monkeypatch.setenv("HOUSE_STALL_ANY_LISTEN", "1")
    st, ph, clock, _ = _world(key="v2-fl-head-tilt")
    ph.i, ph.i_at = 259 - 12, clock()
    capsys.readouterr()
    out = st.ask(ph, 3.0, "", ANCHORS)
    clock.t += 0.5
    ph.clip_end()
    st.tick(ph)
    assert _lines(capsys) == ["[conductor] stall: started %s at frame 0 (from v2-fl-head-tilt, no fade)" % out["played"]]


def test_an_early_end_logs_who_and_when_then_the_landing_off_its_planned_time(capsys):
    st, ph, clock, _ = _world()
    capsys.readouterr()
    st.ask(ph, 3.0, "r1-p2", ANCHORS)
    clock.t += FADE
    ph.cam_done()
    st.tick(ph)
    clock.t += 1.0
    st.end(ph, "he speaks", by="bridge: barge")
    clock.t += FADE
    ph.cam_done()
    st.tick(ph)
    got = _lines(capsys)
    assert got[1] == "[conductor] stall: ended early by bridge: barge after 1.00 s"
    assert got[2].startswith("[conductor] stall: landed on %s frame 0 after 1.50 s (asked for line r1-p2), " % PLATE)
    assert got[2].endswith("s off lands_at") and "-1.83" in got[2]


def test_a_spoken_sequence_logs_its_start_and_its_landing(libdir, capsys):
    sp, st, ph, clock, _ = SPK._world()
    capsys.readouterr()
    out = sp.play(ph, SPK.SEQ, "r1-p2", SPK.ANCHORS, lib_dir=libdir)
    SPK._chain(sp, ph, clock, (SPK.NN, SPK.SN, SPK.TN))
    got = _lines(capsys)
    keys = "+".join(i["key"] for i in out["items"])
    assert got[0] == "[conductor] stall: started %s at frame 0 (from %s, fade 0.5 s)" % (keys, SPK.PLATE)
    assert got[-1] == "[conductor] stall: landed on %s frame 0 after %.2f s (asked for line r1-p2), on time" % (
        SPK.PLATE, (SPK.NN + SPK.SN + SPK.TN) / 24.0)


# ---- (3) one stall for the gap; a work warning is never held by it --------------------------------------------------------
def test_a_notice_stall_thanks_sequence_is_one_stall_for_the_gap_counted_from_its_end(libdir):
    sp, st, ph, clock, _ = SPK._world()
    sp.play(ph, SPK.SEQ, "", SPK.ANCHORS, lib_dir=libdir)
    SPK._chain(sp, ph, clock, (SPK.NN, SPK.SN, SPK.TN))
    end = clock.t
    clock.t += 2.5
    assert st.ask(ph, 3.0, "", SPK.ANCHORS)["why"] == "the last stall ended 2.5 s ago (at least 8 s apart)"
    assert sp.last_end_at == pytest.approx(end)
    clock.t += 5.6
    assert st.ask(ph, 3.0, "", SPK.ANCHORS)["played"]               # 8.1 s after its END


def test_a_work_warning_is_never_held_by_the_gap(libdir):
    sp, st, ph, clock, _ = SPK._world()
    sp.play(ph, SPK.SEQ, "", SPK.ANCHORS, lib_dir=libdir)
    SPK._chain(sp, ph, clock, (SPK.NN, SPK.SN, SPK.TN))
    clock.t += 0.2
    tw = SPK._down(ph, clock)                                       # she goes down for a tool round at once
    out = sp.play(ph, ["work_warning"], "", SPK.ANCHORS, tool=tw, lib_dir=libdir)
    assert out["played"] == "v2-warn-a", out
