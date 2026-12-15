"""A STALL FROM ANY LOOP OF HER LISTENING POOL (2026-11-29, HOUSE_STALL_ANY_LISTEN; the gate's stall case was refused "she is
on v2-listen-door, not on her plate v2-listen-screen", and on his Wall she speaks on listen-door about 18 times as often).
On: from another listening LOOP the 0.5 s fade lands on the stall's frame 0 (the plate's picture) and she comes back on the
plate loop (listen-screen frame 0); on a listening FLOURISH that ends within 1.0 s the stall is taken at its end; longer,
a plain refusal. Off = only from the plate loop, as merged. Model-free: the real lib/conductor under the stall tests'
stand-in playhead."""
from __future__ import annotations

import subprocess

import pytest

from test_stall_play_20261129 import (ANCHORS, FADE, N, PLATE, ROOT, SN, STALLS, _clock_ns, _lift,  # noqa: F401
                                      _play_through, _world)    # first: it puts lib/ on the path

import tool_work_down as T  # noqa: E402
import random  # noqa: E402

BASE = "942516148"                           # candidate B as this job started
DOOR = "v2-listen-door"
TILT = "v2-fl-head-tilt"                     # a flourish of the v2-listen pool (259 frames)


@pytest.fixture(autouse=True)
def _dials(monkeypatch):
    for k in ("HOUSE_STALL_MIN_S", "HOUSE_STALL_MAX_S", "HOUSE_STALL_GAP_S", "HOUSE_STALL_RESERVE_S", "HOUSE_STALL_HEARD_S",
              "HOUSE_STALL_PLAY", "HOUSE_STALL_PLAN", "HOUSE_TOOL_WORK_DOWN", "HOUSE_TOOL_WORK_PLATE"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("HOUSE_STALL_ANY_LISTEN", "1")


@pytest.fixture
def off(monkeypatch):
    monkeypatch.delenv("HOUSE_STALL_ANY_LISTEN", raising=False)


# ---- off = the merged refusal ------------------------------------------------------------------------------------------
def test_off_on_listen_door_is_refused_as_merged(off):
    st, ph, clock, _ = _world(key=DOOR)
    out = st.ask(ph, 2.0, "", ANCHORS)
    assert out["played"] is None and out["why"] == "she is on v2-listen-door, not on her plate v2-listen-screen"


def test_off_a_plan_reply_carries_no_new_fields(off):
    st, ph, clock, _ = _world()
    assert set(st.plan(ph, 2.0, ANCHORS)) == {"ok", "pick", "frames", "fps", "fade_s", "why"}


def test_the_switch_reads_off_unless_set():
    assert T.any_listen_on({}) is False and T.any_listen_on({"HOUSE_STALL_ANY_LISTEN": "1"}) is True


# ---- (1) another loop of her listening pool -----------------------------------------------------------------------------
def test_on_listen_door_the_fade_lands_on_the_stall_and_she_comes_back_on_the_plate_loop():
    st, ph, clock, notes = _world(key=DOOR)
    ph.i, ph.i_at = 90, clock()
    out = st.ask(ph, 2.5, "r1-p2", ANCHORS)
    assert out["played"] in STALLS and ph._cam == {"kind": "fade", "to": out["played"], "t0": clock.t, "dur": FADE}
    assert out["lands_at"] == round(clock.t + FADE + SN / 24.0, 3)
    assert ph.seq.queued() == [PLATE]                        # the plate loop, not the loop she left
    c = st.clock_for(ph, ph.lib.frames)
    assert c == {"key": PLATE, "frame": 0, "at": round(st.lands_at, 4), "fps": 24.0, "frames": N}
    _play_through(st, ph, clock)
    assert ph.key == PLATE and ph.i == 0 and st.key is None and "landed" in notes[-1]


def test_after_the_stall_she_is_on_the_plate_loop_with_its_wraps_at_0():
    """(3) deterministic: listen-screen frame 0; the picker's next free pick comes at that loop's wraps as usual."""
    st, ph, clock, _ = _world(key=DOOR)
    st.ask(ph, 2.0, "", ANCHORS)
    _play_through(st, ph, clock)
    assert ph.seq.now == PLATE and ph.seq.wraps == 0 and ph.seq.queued() == []


def test_a_loop_outside_her_listening_pool_is_still_refused():
    st, ph, clock, _ = _world(key="v2-work-a")
    out = st.ask(ph, 2.0, "", ANCHORS)
    assert out["played"] is None and "not on her plate" in out["why"]


def test_on_listen_door_on_the_air_or_heads_down_is_still_refused():
    st, ph, clock, _ = _world(key=DOOR)
    ph.mouth.on = True
    assert st.ask(ph, 2.0, "", ANCHORS)["why"] == "she is on the air"
    st, ph, clock, _ = _world(key=DOOR)
    tw = T.ToolWork(clock=clock, rng=random.Random(1))
    tw.ask_down("tool call", "display")
    assert "heads down" in st.ask(ph, 2.0, "", ANCHORS, tool=tw)["why"]


def test_he_speaks_during_the_fade_from_listen_door_and_she_lands_on_the_plate():
    st, ph, clock, _ = _world(key=DOOR)
    ph.i = 60
    st.ask(ph, 2.0, "", ANCHORS)
    clock.t += 0.2
    st.end(ph, "he speaks")
    assert ph._cam["to"] == PLATE and ph.seq.queued() == []
    clock.t += 0.3
    ph.cam_done()
    st.tick(ph)
    assert ph.key == PLATE and st.key is None


# ---- (2) a listening flourish in motion ---------------------------------------------------------------------------------
def test_a_listening_flourish_ending_within_a_second_takes_the_stall_at_its_end():
    st, ph, clock, notes = _world(key=TILT)
    ph.i, ph.i_at = N - 12, clock()              # half a second to its own end (on the plate)
    out = st.ask(ph, 2.5, "", ANCHORS)
    assert out["played"] in STALLS and ph._cam is None
    assert out["lands_at"] == round(clock.t + 12 / 24.0 + SN / 24.0, 3)
    assert ph.seq.queued() == [out["played"], PLATE]
    assert st.clock_for(ph, ph.lib.frames)["key"] == PLATE
    st.tick(ph)
    assert st.key == out["played"]               # waiting, not "stood aside"
    clock.t += 0.5
    ph.clip_end()                                # the flourish ends: the stall starts at frame 0, no fade
    st.tick(ph)
    assert ph.key == out["played"] and ph.i == 0 and ph._cam is None
    clock.t += SN / 24.0
    ph.clip_end()
    st.tick(ph)
    assert ph.key == PLATE and ph.i == 0 and st.key is None and "landed" in notes[-1]


def test_a_listening_flourish_with_more_than_a_second_left_is_refused_plainly():
    st, ph, clock, _ = _world(key=TILT)
    ph.i, ph.i_at = N - 48, clock()              # 2 s left
    out = st.ask(ph, 2.0, "", ANCHORS)
    assert out["played"] is None and "still moving for 2.0 s" in out["why"] and ph.seq.queued() == []


def test_a_flourish_outside_her_listening_pool_is_refused_as_before():
    st, ph, clock, _ = _world(key="v2-fl-stretch")
    ph.i = N - 6
    assert "not a loop" in st.ask(ph, 2.0, "", ANCHORS)["why"]


def test_he_speaks_while_the_stall_waits_for_the_flourish_and_nothing_is_left_queued():
    st, ph, clock, notes = _world(key=TILT)
    ph.i, ph.i_at = N - 12, clock()
    st.ask(ph, 2.0, "", ANCHORS)
    st.end(ph, "he speaks")
    assert ph.seq.queued() == [] and st.key is None and "before it began" in notes[-1]


def test_her_mouth_on_the_air_while_it_waits_drops_it():
    st, ph, clock, _ = _world(key=TILT)
    ph.i, ph.i_at = N - 12, clock()
    st.ask(ph, 2.0, "", ANCHORS)
    ph.mouth.on = True
    st.tick(ph)
    assert ph.seq.queued() == [] and st.key is None


# ---- plan / play ---------------------------------------------------------------------------------------------------------
def test_plan_on_listen_door_says_when_she_would_land_and_play_plays_from_there():
    st, ph, clock, _ = _world(key=DOOR)
    out = st.plan(ph, 2.5, ANCHORS)
    assert out["pick"] in STALLS and out["frames"] == SN and out["fade_s"] == FADE and out["lead_s"] == 0.0
    assert out["lands_in_s"] == round(FADE + SN / 24.0, 3) and out["plate"] == PLATE and out["via"] == "from_listen_loop"
    clock.t += 1.0
    p = st.play_pick(ph, out["pick"], "", ANCHORS)
    assert p["played"] == out["pick"] and p["lands_at"] == round(clock.t + out["lands_in_s"], 3)
    assert ph.seq.queued() == [PLATE]


def test_plan_on_a_flourish_near_its_end_counts_the_wait_and_no_fade():
    st, ph, clock, _ = _world(key=TILT)
    ph.i, ph.i_at = N - 12, clock()
    out = st.plan(ph, 2.5, ANCHORS)
    assert out["lead_s"] == 0.5 and out["fade_s"] == 0.0 and out["lands_in_s"] == round(0.5 + SN / 24.0, 3)


def test_plan_on_the_plate_is_as_merged_plus_the_lead():
    st, ph, clock, _ = _world()
    out = st.plan(ph, 2.5, ANCHORS)
    assert out["fade_s"] == FADE and out["lead_s"] == 0.0 and out["via"] == "plate"


# ---- the player files ---------------------------------------------------------------------------------------------------


def _END(path):
    """(12-14) The guard protects what THIS stall job added, so its span ends at the job's last commit (993e75e67), as test_stall_plan's does (STALL_LAST);
    a diff to the whole tree counted every later build-29 edit of a player line (39 lines replaced by 25 unrelated commits: part H, V, the pose set, the cold first
    paint ...) and was red from the first of them. What it must still say is that nothing the job added was dropped: test_the_stall_jobs_added_lines_are_still_there
    below, which reads the tree as it is. A checkout without the commit skips."""
    return ["993e75e67"] if subprocess.run(["git", "-C", str(ROOT), "rev-parse", "-q", "--verify", "993e75e67"], capture_output=True).returncode == 0 else ["HEAD"]


@pytest.mark.parametrize("path", ["scripts/house-conductor.py", "lib/conductor.py"])
def test_the_player_files_only_add_lines(path):
    r = subprocess.run(["git", "-C", str(ROOT), "diff", "--numstat", BASE] + _END(path) + ["--", path], capture_output=True, text=True)
    if r.returncode != 0:
        pytest.skip("the base commit is not in this checkout")
    if r.stdout.strip():
        assert int(r.stdout.split("\t", 2)[1]) == 0, r.stdout


@pytest.mark.parametrize("path", ["scripts/house-conductor.py", "lib/conductor.py"])
def test_the_stall_jobs_added_lines_are_still_there(path):
    """(12-14, the law: a later change may not drop an earlier fix) every substantive line this job added to the player (BASE to its last commit) is still in
    the file today, as a stripped line; a line may only be reworded on purpose, with its own test, and named here."""
    end = _END(path)[0]
    r = subprocess.run(["git", "-C", str(ROOT), "diff", BASE, end, "--", path], capture_output=True, text=True)
    if r.returncode != 0 or end == "HEAD":
        pytest.skip("the base or the job's last commit is not in this checkout")
    added = [l[1:].strip() for l in r.stdout.split("\n") if l.startswith("+") and not l.startswith("+++") and len(l.strip()) > 8]
    here = {x.strip() for x in (ROOT / path).read_text(encoding="utf-8").split("\n")}
    missing = [a for a in added if a not in here]
    assert not missing, missing[:5]
