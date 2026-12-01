"""THE STALL'S LANDING, TRUE (2026-11-29, round 3 on a real player: "landed on v2-listen-screen frame 0 after 4.50 s ...,
+0.88 s off lands_at" for 3 of 4 stalls: her voice and drawn mouth were released at the reply's lands_at, before she was
back on her plate). (a) the tick measures the landing and {op: status} answers started_at, lands_at_now (the playhead's
own clock: the frames left from the frame on the glass) and landed_at; (b) the reply's lands_at adds the lateness the
player MEASURED on its last whole landings (late_s; kill HOUSE_STALL_LEARN_LATE=0). Pinned on a fake clock with the
render loop's own order (the tick, then the fade's end, then the frame advance): landed - lands_at within 2 frames."""
from __future__ import annotations

import pytest

from test_stall_play_20261129 import ANCHORS, FADE, N, PLATE, SN, STALLS, _world  # noqa: F401  (lib/ on the path)

FRAME = 1.0 / 24.0
PASS = 1.0 / 48.0


@pytest.fixture(autouse=True)
def _dials(monkeypatch):
    for k in ("HOUSE_STALL_MIN_S", "HOUSE_STALL_MAX_S", "HOUSE_STALL_GAP_S", "HOUSE_STALL_RESERVE_S", "HOUSE_STALL_HEARD_S",
              "HOUSE_STALL_PLAY", "HOUSE_STALL_PLAN", "HOUSE_STALL_ANY_LISTEN", "HOUSE_STALL_SPOKEN", "HOUSE_TOOL_WORK_DOWN",
              "HOUSE_STALL_LEARN_LATE"):
        monkeypatch.delenv(k, raising=False)


def _run(st, ph, clock, until_s=12.0, slow=0.0, start_lag=0.0):
    """The render loop: each pass the tick, then the fade's end, then the film's frames. `slow` adds time per stall frame
    (a player that plays the stall late); `start_lag` holds the fade's end (a player that starts it late)."""
    end = clock.t + until_s
    acc = 0.0
    while clock.t < end:
        clock.t += PASS
        st.tick(ph)
        cam = ph._cam
        if cam:
            if clock.t >= cam["t0"] + cam["dur"] + (start_lag if cam["to"] in STALLS else 0.0):
                ph.cam_done()
                acc = 0.0
            continue
        acc += PASS
        step = FRAME + (slow if ph.key in STALLS else 0.0)
        while acc >= step:
            acc -= step
            ph.i += 1
            ph.i_at = clock.t
            n = len(ph.lib.frames(ph.key))
            if ph.i >= n:
                ph.i = 0
                ph.clip_end() if ph.seq.graph.role(ph.key) != "loop" else ph.seam()
        if st.key is None and st.landed_at is not None:
            return st.landed_at
    return st.landed_at


@pytest.mark.parametrize("start", ["v2-listen-screen", "v2-listen-door", "flourish"])
def test_the_landing_is_within_two_frames_of_lands_at_from_each_listening_place(start, monkeypatch):
    monkeypatch.setenv("HOUSE_STALL_ANY_LISTEN", "1")
    if start == "flourish":
        st, ph, clock, _ = _world(key="v2-fl-head-tilt")
        ph.i, ph.i_at = N - 12, clock()
    else:
        st, ph, clock, _ = _world(key=start)
        ph.i, ph.i_at = 40, clock()
    out = st.ask(ph, 3.0, "", ANCHORS)
    assert out["played"], out
    landed = _run(st, ph, clock)
    assert ph.key == PLATE and landed is not None
    assert abs(landed - out["lands_at"]) <= 2 * FRAME, (landed - out["lands_at"])


def test_status_answers_started_lands_at_now_and_landed_at():
    st, ph, clock, _ = _world()
    out = st.ask(ph, 3.0, "", ANCHORS)
    s0 = st.status()
    assert s0["lands_at_now"] == out["lands_at"] and s0["landed_at"] is None and s0["started_at"] is None
    clock.t += FADE
    ph.cam_done()
    ph.i, ph.i_at = 40, clock.t + 0.4                    # the glass is 0.4 s behind the frame arithmetic
    st.tick(ph)
    s1 = st.status()
    assert s1["started_at"] is not None
    assert s1["lands_at_now"] == round(clock.t + 0.4 + (SN - 40) / 24.0, 3)    # the playhead's own clock
    landed = _run(st, ph, clock)
    s2 = st.status()
    assert s2["landed_at"] == round(landed, 3) and s2["playing"] is None


def test_a_player_that_lands_late_is_learned_and_the_next_lands_at_is_true(monkeypatch):
    monkeypatch.setenv("HOUSE_STALL_GAP_S", "0")
    st, ph, clock, _ = _world()
    out1 = st.ask(ph, 3.0, "", ANCHORS)
    landed1 = _run(st, ph, clock, start_lag=0.5, slow=0.375 / SN)    # round 3: 0.5 s late to start, 99 frames in 4.5 s
    assert 0.80 < landed1 - out1["lands_at"] < 0.95                   # the fault as seen: +0.88 s
    assert 0.80 < st.late_s < 0.95
    for _ in range(3):
        clock.t += 1.0
        out = st.ask(ph, 3.0, "", ANCHORS)
        landed = _run(st, ph, clock, start_lag=0.5, slow=0.375 / SN)
        assert abs(landed - out["lands_at"]) <= 2 * FRAME, (landed - out["lands_at"])


def test_an_early_end_teaches_nothing():
    st, ph, clock, _ = _world()
    st.ask(ph, 3.0, "", ANCHORS)
    clock.t += FADE
    ph.cam_done()
    st.tick(ph)
    clock.t += 1.0
    st.end(ph, "he speaks", by="bridge: barge")
    _run(st, ph, clock)
    assert st.late_s == 0.0 and st.landed_at is not None


def test_the_kill_keeps_the_frame_arithmetic(monkeypatch):
    monkeypatch.setenv("HOUSE_STALL_LEARN_LATE", "0")
    monkeypatch.setenv("HOUSE_STALL_GAP_S", "0")
    st, ph, clock, _ = _world()
    st.ask(ph, 3.0, "", ANCHORS)
    _run(st, ph, clock, start_lag=0.5)
    clock.t += 1.0
    out = st.ask(ph, 3.0, "", ANCHORS)
    assert out["lands_at"] == round(clock.t + FADE + SN / 24.0, 3)
