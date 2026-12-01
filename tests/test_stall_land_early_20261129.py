"""THE STALL LANDS ON THE PICTURES (2026-11-29, HOUSE_STALL_LAND; his words: "Why wait for anchor ... let it pick from the
earliest possible frame near. Don't need to wait for anchor to come back to a speech right ... No needless gaps").
{op: land, loop_frame: N, at: T}: she leaves the stall the moment her pictures are ready, by the 0.5 s fade from wherever
the clip is, and lands on her plate loop AT FRAME N at T (the frame the held piece was drawn for), the loop running on from
there; also after the clip's own end (a cross-fade within the loop) and from another listening loop; the answer is the REAL
time; a land during a spoken notice or thanks is refused. Pinned on a fake clock in the render loop's order (the tick, the
fade's end, the frames): frame N on the glass within 2 frames of the answered lands_at; the learned fade lateness applies."""
from __future__ import annotations

import random

import pytest

import test_stall_spoken_20261129 as SPK  # noqa: E402  (lib/ on the path)
from test_stall_play_20261129 import ANCHORS, COND, FADE, N, PLATE, SN, STALLS, PH as _PH, _world  # noqa: F401

import tool_work_down as T  # noqa: E402

FRAME = 1.0 / 24.0
PASS = 1.0 / 48.0


class PH(_PH):
    def cam_done(self):                       # as house-conductor's _cam_paint: a fade that names a frame starts there
        cam = self._cam
        super().cam_done()
        if cam.get("frame") is not None:
            self.i, self.i_at = int(cam["frame"]), self.clock()


def _frame_aware(ph):
    ph.__class__ = PH
    return ph


@pytest.fixture(autouse=True)
def _dials(monkeypatch):
    for k in ("HOUSE_STALL_MIN_S", "HOUSE_STALL_MAX_S", "HOUSE_STALL_GAP_S", "HOUSE_STALL_RESERVE_S", "HOUSE_STALL_HEARD_S",
              "HOUSE_STALL_PLAY", "HOUSE_STALL_PLAN", "HOUSE_STALL_ANY_LISTEN", "HOUSE_STALL_SPOKEN", "HOUSE_TOOL_WORK_DOWN",
              "HOUSE_STALL_LEARN_LATE", "HOUSE_STALL_LAND"):
        monkeypatch.delenv(k, raising=False)


def _sim(st, ph, clock, secs, land_lag=0.0, sp=None):
    """The render loop for `secs`: the tick(s), then a fade's end (a land's fade shows `land_lag` late), then the frames.
    Returns (time, frame) of the first pass that shows the plate loop just after a land's fade, or None."""
    end, acc, seen = clock.t + secs, 0.0, None
    while clock.t < end:
        clock.t += PASS
        if sp is not None:
            sp.tick(ph)
        st.tick(ph)
        cam = ph._cam
        if cam:
            lag = land_lag                                      # every fade of this player shows that late
            if clock.t >= cam["t0"] + cam["dur"] + lag:
                was_land = cam.get("frame") is not None
                ph.cam_done()
                acc = 0.0
                if was_land and seen is None:
                    seen = (clock.t, ph.i)
            continue
        acc += PASS
        while acc >= FRAME:
            acc -= FRAME
            ph.i += 1
            ph.i_at = clock.t
            n = len(ph.lib.frames(ph.key))
            if ph.i >= n:
                ph.i = 0
                ph.clip_end() if ph.seq.graph.role(ph.key) != "loop" else ph.seam()
    return seen


def _stall_on(clock_secs):
    st, ph, clock, notes = _world()
    _frame_aware(ph)
    st.ask(ph, 4.0, "r1-p2", ANCHORS)
    _sim(st, ph, clock, clock_secs)
    return st, ph, clock, notes


# ---- (a) during the clip: early, middle, late -----------------------------------------------------------------------------
@pytest.mark.parametrize("into", [0.8, 2.0, 3.4])          # the clip: 0.5 s fade + 3.33 s
def test_a_land_during_the_clip_puts_frame_n_on_the_glass_at_the_answered_time(into):
    st, ph, clock, _ = _stall_on(into)
    assert ph.key in STALLS or ph._cam
    out = st.land(ph, 48, clock.t + 0.7, "r1-p2", ANCHORS)
    assert out["ok"] and out["loop_frame"] == 48 and out["from"] in STALLS
    seen = _sim(st, ph, clock, 3.0)
    assert seen is not None, st.status()
    t, f = seen
    assert f == 48 and abs(t - out["lands_at"]) <= 2 * FRAME, (t - out["lands_at"])
    assert ph.key == PLATE and st.key is None and st.landed_at is not None
    assert ph.seq.queued() == [] and not ph.seq.wait_pass


def test_the_answer_when_t_is_nearer_than_the_fade_is_the_real_time():
    st, ph, clock, _ = _stall_on(1.5)
    out = st.land(ph, 100, clock.t + 0.1, "", ANCHORS)
    assert out["lands_at"] == round(clock.t + FADE + st.fade_late_s, 3)   # started at once; the real time answered
    t, f = _sim(st, ph, clock, 2.0)
    assert f == 100 and abs(t - out["lands_at"]) <= 2 * FRAME


def test_the_clip_played_time_and_the_log_line(capsys):
    st, ph, clock, _ = _stall_on(2.0)
    capsys.readouterr()
    out = st.land(ph, 48, clock.t + 0.6, "r1-p2", ANCHORS)
    assert 1.4 < out["clip_played_s"] < 1.6                      # 2.0 s in, the first 0.5 s was the fade in
    _sim(st, ph, clock, 2.0)
    got = [ln for ln in capsys.readouterr().out.splitlines() if "stall: left" in ln]
    assert len(got) == 1 and got[0].startswith("[conductor] stall: left v2-stall-") and \
        " for %s frame 48 (asked for line r1-p2), on time" % PLATE in got[0], got


def test_the_loop_clock_names_frame_n_at_the_landing():
    st, ph, clock, _ = _stall_on(1.0)
    out = st.land(ph, 48, clock.t + 1.0, "", ANCHORS)
    c = st.clock_for(ph, ph.lib.frames)
    assert c == {"key": PLATE, "frame": 48, "at": round(out["lands_at"], 4), "fps": 24.0, "frames": N}
    assert st.status()["loop_frame"] == 48 and st.status()["lands_at_now"] == out["lands_at"]


def test_a_land_on_the_air_is_refused():
    st, ph, clock, _ = _stall_on(1.0)
    ph.mouth.on = True
    out = st.land(ph, 48, clock.t + 1.0, "", ANCHORS)
    assert out["ok"] is False and out["why"] == "she is on the air"


# ---- (b) after the clip's own end; (c) from another listening loop -------------------------------------------------------
def test_after_the_clips_own_end_a_cross_fade_within_the_loop_to_frame_n():
    st, ph, clock, _ = _stall_on(5.5)                            # the clip ran out: plate frame 0, now running
    assert ph.key == PLATE and st.key is None and ph.i > 10
    out = st.land(ph, 200, clock.t + 0.8, "", ANCHORS)
    assert out["ok"] and out["from"] == PLATE
    t, f = _sim(st, ph, clock, 2.0)
    assert f == 200 and abs(t - out["lands_at"]) <= 2 * FRAME


def test_a_land_planned_into_the_clips_tail_waits_for_its_end_then_cross_fades():
    st, ph, clock, _ = _stall_on(3.5)                            # 0.5 s of the clip left
    out = st.land(ph, 150, clock.t + 1.5, "", ANCHORS)          # the fade would start after the clip's end
    t, f = _sim(st, ph, clock, 3.0)
    assert f == 150 and abs(t - out["lands_at"]) <= 2 * FRAME


def test_on_the_plate_loop_when_frame_n_comes_round_by_itself_nothing_moves():
    st, ph, clock, _ = _world()
    _frame_aware(ph)
    ph.i, ph.i_at = 100, clock.t
    out = st.land(ph, 124, clock.t + 1.0, "", ANCHORS)          # 24 frames on in 1 s: frame 124 by itself
    assert out["ok"] and out["lands_at"] == round(clock.t + 1.0, 3) and ph._cam is None and st.lander is None


def test_from_another_listening_loop_the_fade_goes_to_the_plate_loop_at_frame_n(monkeypatch):
    st, ph, clock, _ = _world(key="v2-listen-door")
    _frame_aware(ph)
    ph.i, ph.i_at = 70, clock.t
    out = st.land(ph, 60, clock.t + 1.0, "", ANCHORS)
    assert out["ok"] and out["from"] == "v2-listen-door"
    t, f = _sim(st, ph, clock, 2.0)
    assert ph.key == PLATE and f == 60 and abs(t - out["lands_at"]) <= 2 * FRAME


def test_off_her_listening_films_it_is_refused():
    st, ph, clock, _ = _world(key="v2-work-a")
    out = st.land(ph, 60, clock.t + 1.0, "", ANCHORS)
    assert out["ok"] is False and "not on her listening films" in out["why"]


# ---- the learned lateness applies to this fade -----------------------------------------------------------------------------
def test_a_fade_that_shows_late_is_learned_and_the_next_land_is_on_time(monkeypatch):
    """A player whose fades show 0.3 s late: the first land (nothing learned yet) is late and teaches it; the next is on time."""
    st, ph, clock, _ = _world(key="v2-listen-door")
    _frame_aware(ph)
    out = st.land(ph, 48, clock.t + 1.0, "", ANCHORS)
    t, f = _sim(st, ph, clock, 2.0, land_lag=0.3)
    assert 0.25 < t - out["lands_at"] < 0.35 and 0.25 < st.fade_late_s < 0.35
    for _ in range(3):
        ph.play("v2-listen-door")
        out = st.land(ph, 48, clock.t + 1.0, "", ANCHORS)
        t, f = _sim(st, ph, clock, 2.0, land_lag=0.3)
        assert f == 48 and abs(t - out["lands_at"]) <= 2 * FRAME, (t - out["lands_at"])


def test_a_stalls_own_late_fade_in_teaches_the_land_during_it(monkeypatch):
    st, ph, clock, _ = _world()
    _frame_aware(ph)
    st.ask(ph, 4.0, "", ANCHORS)
    _sim(st, ph, clock, 1.5, land_lag=0.3)                      # its fade in showed 0.3 s late: learned at its start
    assert 0.25 < st.fade_late_s < 0.35
    out = st.land(ph, 48, clock.t + 1.0, "", ANCHORS)
    t, f = _sim(st, ph, clock, 2.0, land_lag=0.3)
    assert f == 48 and abs(t - out["lands_at"]) <= 2 * FRAME, (t - out["lands_at"])


# ---- the spoken sequence: her words are not cut ----------------------------------------------------------------------------
def test_a_land_during_the_notice_is_refused_and_during_its_stall_works(tmp_path):
    for k, s in (("v2-notice-a", 1.1), ("v2-notice-b", 1.2), ("v2-thanks-a", 0.9), ("v2-warn-a", 2.4)):
        SPK._wav(tmp_path / ("clip-%s.wav" % k), s)
    sp, st, ph, clock, _ = SPK._world()
    _frame_aware(ph)
    sp.play(ph, SPK.SEQ, "", SPK.ANCHORS, lib_dir=tmp_path)
    _sim(st, ph, clock, FADE + 0.3, sp=sp)                     # on the notice film
    out = st.land(ph, 48, clock.t + 1.0, "", SPK.ANCHORS)
    assert out["ok"] is False and "her words are not cut" in out["why"]
    _sim(st, ph, clock, SPK.NN / 24.0 + 0.5, sp=sp)            # now on the sequence's stall film
    assert ph.seq.graph.role(ph.key) == "flourish" and ph.key in SPK.ROLES["stall"]
    out = st.land(ph, 48, clock.t + 0.8, "", SPK.ANCHORS)
    assert out["ok"], out
    t, f = _sim(st, ph, clock, 2.0, sp=sp)
    assert f == 48 and ph.key == SPK.PLATE and abs(t - out["lands_at"]) <= 2 * FRAME
    assert not sp.items and ph.seq.queued() == []              # the thanks is not played


# ---- off = today --------------------------------------------------------------------------------------------------------------
def test_the_switch_reads_off_unless_set():
    assert T.stall_land_on({}) is False and T.stall_land_on({"HOUSE_STALL_LAND": "1"}) is True


def test_off_the_player_hooks_are_behind_the_switch_and_a_fade_names_no_frame():
    assert "STALL_LAND = tool_work_down.stall_land_on()" in COND
    assert '            if STALL_LAND and op == "land":\n' in COND
    assert COND.count('            if cam.get("frame") is not None:') == 2      # only a land's fade carries a frame
    st, ph, clock, _ = _world()
    st.ask(ph, 4.0, "", ANCHORS)
    assert "frame" not in ph._cam                               # today's fades: frame 0 as before
