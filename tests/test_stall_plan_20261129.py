"""THE PLANNED STALL (2026-11-29, HOUSE_STALL_PLAN with HOUSE_STALL_PLAY; the stored "Hang on for me." / "Okay, thanks."
lines, share DESIGN-20261129-stored-lines.md). The player's half: {"op": "plan"} runs every stall check but "she is on the
air", reserves the pick for 6 s and plays nothing; {"op": "play", "pick"} plays that pick (or says why not: ran out, on the
air, he speaks); {"op": "plate"} fades her to her plate's frame 0 with no stall, the loop clock naming the landing. Off =
the merged stall route exactly. Model-free: the real lib/conductor under the stall tests' stand-in playhead."""
from __future__ import annotations

import random
import subprocess

import pytest

from test_stall_play_20261129 import (ANCHORS, COND, FADE, N, PLATE, ROOT, SN, STALLS, _clock_ns, _lift,  # noqa: F401
                                      _play_through, _world)    # first: it puts lib/ on the path

import tool_work_down as T  # noqa: E402

STALL_LAST = "0c1ad3a62"                     # the stall builder's last player commit (the land road), 2026-11-29
BASE = "233be9150"                           # build23-wait-bridge-20261129 as this job started


@pytest.fixture(autouse=True)
def _dials(monkeypatch):
    for k in ("HOUSE_STALL_MIN_S", "HOUSE_STALL_MAX_S", "HOUSE_STALL_GAP_S", "HOUSE_STALL_RESERVE_S", "HOUSE_STALL_HEARD_S",
              "HOUSE_STALL_PLAY", "HOUSE_STALL_PLAN", "HOUSE_TOOL_WORK_DOWN"):
        monkeypatch.delenv(k, raising=False)


# ---- 1. plan: every check but the air, a reservation, nothing played ---------------------------------------------------
def test_plan_reserves_a_pick_and_plays_nothing_even_while_she_is_on_the_air():
    st, ph, clock, _ = _world()
    ph.mouth.on = True                           # the piece before is still on the air: the notice comes first anyway
    out = st.plan(ph, 2.5, ANCHORS)
    assert out == {"ok": True, "pick": out["pick"], "frames": SN, "fps": 24.0, "fade_s": FADE, "why": out["why"]}
    assert out["pick"] in STALLS and ph._cam is None and ph.seq.queued() == [] and st.key is None


@pytest.mark.parametrize("need, word", [(0.8, "under"), (9.5, "over"), ("x", "number")])
def test_plan_refuses_what_a_stall_refuses(need, word):
    st, ph, clock, _ = _world()
    out = st.plan(ph, need, ANCHORS)
    assert out["pick"] is None and word in out["why"] and st.reserved is None


def test_plan_refuses_off_the_plate_and_with_no_stall_clip():
    st, ph, clock, _ = _world(key="v2-listen-door")
    assert "plate" in st.plan(ph, 2.0, ANCHORS)["why"]
    st, ph, clock, _ = _world(roles={})
    assert "no stall clip" in st.plan(ph, 2.0, ANCHORS)["why"]


def test_while_reserved_no_other_stall_is_granted_and_after_six_seconds_it_is():
    st, ph, clock, _ = _world()
    st.plan(ph, 2.0, ANCHORS)
    clock.t += 5.9
    assert "reserved" in st.ask(ph, 2.0, "", ANCHORS)["why"]
    assert "reserved" in st.plan(ph, 2.0, ANCHORS)["why"]
    clock.t += 0.2
    assert st.ask(ph, 2.0, "", ANCHORS)["played"]


# ---- 2. play the reserved pick ---------------------------------------------------------------------------------------
def test_play_plays_the_reserved_pick_by_the_fade_and_lands_on_the_plate():
    st, ph, clock, notes = _world()
    pick = st.plan(ph, 2.5, ANCHORS)["pick"]
    clock.t += 1.2                               # "Hang on for me." is said
    out = st.play_pick(ph, pick, "r1-p2", ANCHORS)
    assert out["played"] == pick and ph._cam == {"kind": "fade", "to": pick, "t0": clock.t, "dur": FADE}
    assert out["lands_at"] == round(clock.t + FADE + SN / 24.0, 3) and st.reserved is None
    _play_through(st, ph, clock)
    assert ph.key == PLATE and st.key is None and "landed" in notes[-1]


def test_play_refuses_when_the_reservation_ran_out():
    st, ph, clock, _ = _world()
    pick = st.plan(ph, 2.0, ANCHORS)["pick"]
    clock.t += 6.1
    out = st.play_pick(ph, pick, "", ANCHORS)
    assert out["played"] is None and "ran out" in out["why"] and ph._cam is None


def test_play_refuses_on_the_air_and_when_he_is_speaking():
    st, ph, clock, _ = _world()
    pick = st.plan(ph, 2.0, ANCHORS)["pick"]
    ph.mouth.on = True
    assert st.play_pick(ph, pick, "", ANCHORS)["why"] == "she is on the air"
    st, ph, clock, _ = _world()
    pick = st.plan(ph, 2.0, ANCHORS)["pick"]
    assert st.play_pick(ph, pick, "", ANCHORS, heard=True)["why"] == "he is speaking"
    st, ph, clock, _ = _world()
    pick = st.plan(ph, 2.0, ANCHORS)["pick"]
    st.end(ph, "he speaks")                      # the bridge's post on his first word (EAR_BRIDGE_STALL_END)
    clock.t += 1.0
    # (11-29) an explicit end clears the reservation: the play is refused, nothing moves
    assert st.play_pick(ph, pick, "", ANCHORS)["why"] == "no stall is reserved" and ph._cam is None
    st, ph, clock, _ = _world()                  # and a new plan inside 1.5 s of his voice is refused at its play
    st.end(ph, "he speaks")
    pick = st.plan(ph, 2.0, ANCHORS)["pick"]
    clock.t += 1.0
    assert st.play_pick(ph, pick, "", ANCHORS)["why"] == "he is speaking" and ph._cam is None


def test_play_refuses_a_pick_never_reserved_or_another_one():
    st, ph, clock, _ = _world()
    assert "no stall is reserved" in st.play_pick(ph, "v2-stall-keys", "", ANCHORS)["why"]
    pick = st.plan(ph, 2.0, ANCHORS)["pick"]
    other = next(k for k in STALLS if k != pick)
    assert "not the reserved pick" in st.play_pick(ph, other, "", ANCHORS)["why"] and st.reserved is not None


# ---- 3. the plate, with no stall ---------------------------------------------------------------------------------------
def test_plate_fades_her_to_frame_0_and_the_clock_names_the_landing():
    st, ph, clock, _ = _world(key="v2-listen-door")
    ph.i, ph.i_at = 120, clock()
    out = st.plate_now(ph, ANCHORS)
    assert ph._cam == {"kind": "fade", "to": PLATE, "t0": clock.t, "dur": FADE}
    assert out["lands_at"] == round(clock.t + FADE, 3)
    want = {"key": PLATE, "frame": 0, "at": round(clock.t + FADE, 4), "fps": 24.0, "frames": N}
    assert st.clock_for(ph, ph.lib.frames) == want
    assert st.plate_now(ph, ANCHORS)["lands_at"] == out["lands_at"]           # asked again mid-fade: the same landing
    clock.t += FADE
    ph.cam_done()
    st.tick(ph)
    assert ph.key == PLATE and ph.i == 0 and st.plating is None and st.clock_for(ph, ph.lib.frames) is None
    assert ph.seq.queued() == []


def test_plate_on_the_plate_loop_mid_film_fades_back_to_its_frame_0():
    st, ph, clock, _ = _world()
    ph.i = 90
    out = st.plate_now(ph, ANCHORS)
    assert ph._cam["to"] == PLATE and out["lands_at"] == round(clock.t + FADE, 3)


@pytest.mark.parametrize("i", [0, 1, 2])
def test_plate_within_two_frames_of_frame_0_answers_at_once(i):
    st, ph, clock, _ = _world()
    ph.i = i
    out = st.plate_now(ph, ANCHORS)
    assert out["lands_at"] == round(clock.t, 3) and ph._cam is None and st.plating is None


def test_plate_refuses_with_a_stall_in_flight_or_in_a_flourish():
    st, ph, clock, _ = _world()
    st.ask(ph, 2.0, "", ANCHORS)
    assert st.plate_now(ph, ANCHORS)["lands_at"] is None
    st, ph, clock, _ = _world(key="v2-fl-head-tilt")
    assert "not a loop" in st.plate_now(ph, ANCHORS)["why"]


def test_the_whole_sequence_plan_plate_notice_play_lands_on_the_plate():
    st, ph, clock, _ = _world(key="v2-listen-door")
    ph.i = 60
    pick = st.plan(ph, 2.5, ANCHORS)["pick"]     # off the plate: plan refuses there, so the caller plans on the plate
    assert pick is None
    st, ph, clock, _ = _world()
    ph.i = 60
    pick = st.plan(ph, 2.5, ANCHORS)["pick"]
    st.plate_now(ph, ANCHORS)
    clock.t += FADE
    ph.cam_done()
    st.tick(ph)
    ph.mouth.on = True                           # "Hang on for me." from the plate's frame 0
    clock.t += 1.1
    ph.mouth.on = False
    out = st.play_pick(ph, pick, "", ANCHORS)
    assert out["played"] == pick
    c = st.clock_for(ph, ph.lib.frames)
    assert c["key"] == PLATE and c["frame"] == 0 and c["at"] == round(st.lands_at, 4)     # "Okay, thanks." starts there


def test_the_players_loop_clock_names_the_plate_fade(monkeypatch):
    monkeypatch.setenv("HOUSE_FLASHHEAD_LOOP_ANCHORS", "1")
    monkeypatch.setenv("HOUSE_STALL_PLAY", "1")
    st, ph, clock, _ = _world()
    ph.i = 77
    st.plate_now(ph, ANCHORS)
    got = _lift({"_flashhead_loop_clock"}, _clock_ns(ph, st))["_flashhead_loop_clock"]()
    assert got == {"loop": {"key": PLATE, "frame": 0, "at": round(clock.t + FADE, 4), "fps": 24.0, "frames": N}}


# ---- off = the merged behaviour ------------------------------------------------------------------------------------------
def test_the_switch_reads_off_unless_set():
    assert T.stall_plan_on({}) is False and T.stall_plan_on({"HOUSE_STALL_PLAN": "0"}) is False
    assert T.stall_plan_on({"HOUSE_STALL_PLAN": "1"}) is True


def test_off_the_route_is_the_merged_one():
    """Every new op sits under `if STALL_PLAN and ...`: with it off, plan / plate / play-with-a-pick fall to the merged code
    (status, or the need_s play), and nothing else in the route changed."""
    assert "STALL_PLAN = tool_work_down.stall_plan_on()" in COND
    assert COND.count('            if STALL_PLAN and (op in ("plan", "plate") or (op == "play" and "pick" in body)):\n') == 1
    route = COND.split('        if head == "/v1/stall":\n', 1)[1].split("\n        if head == ", 1)[0]
    new = route.split('            if STALL_PLAN and (op in', 1)[1].split("                return self._json(200, out)\n", 1)[0]
    assert "st.plan(" in new and "st.play_pick(" in new and "st.plate_now(" in new
    rest = route.replace(new, "")
    assert "plan(" not in rest.replace("st.plan(", "").replace("sp.plan(", "") and "plate_now(" not in rest and "play_pick(" not in rest


def test_off_a_need_s_stall_is_played_as_before_with_nothing_reserved():
    st, ph, clock, _ = _world()
    out = st.ask(ph, 2.5, "r1-p2", ANCHORS)
    assert out["played"] in STALLS and out["lands_at"] == round(clock.t + FADE + SN / 24.0, 3)
    assert st.reserved is None and st.plating is None


@pytest.mark.parametrize("path", ["scripts/house-conductor.py", "lib/conductor.py"])
def test_off_the_player_diff_only_adds_lines(path):
    # 2026-12-03 (STALE: 389384500, 11-30, the Wall's head-region repaint, removed 5 player lines after this job): the
    # guard is the stall builder's own diff, BASE to its last commit 0c1ad3a62, not every later change to the player
    r = subprocess.run(["git", "-C", str(ROOT), "diff", "--numstat", BASE, STALL_LAST, "--", path], capture_output=True,
                       text=True)
    if r.returncode != 0:
        pytest.skip("the base commit is not in this checkout")
    if not r.stdout.strip():
        return                                   # untouched
    added, removed, _ = r.stdout.split("\t", 2)
    assert int(removed) == 0, r.stdout


def test_reading_the_random_source_is_unchanged():
    """The plan uses the same pick as a play: random from the pool, never the one just played."""
    st, ph, clock, _ = _world()
    st.rng = random.Random(7)
    seen = []
    for _ in range(5):
        pick = st.plan(ph, 2.0, ANCHORS)["pick"]
        seen.append(st.play_pick(ph, pick, "", ANCHORS)["played"])
        _play_through(st, ph, clock)
        clock.t += 8.1
    assert all(a and a != b for a, b in zip(seen, seen[1:])), seen
