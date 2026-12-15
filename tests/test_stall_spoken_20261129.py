"""THE SPOKEN STALL (2026-11-29, HOUSE_STALL_SPOKEN; his ruling: her scripted lines, "Hang on for me.", "Okay, thanks." and
the work warning, are RENDERED FILMS of her with their own sound). The player's half: plan / play of a SEQUENCE of pool
films (roles stall, notice, thanks, work_warning, or clip keys), back to back at the plate seams after one 0.5 s fade;
the reply names each film's first moving frame (starts_at), its frames, its wav and the wav's length, and lands_at; a film
whose wav is missing is never picked; {op: end} ends the whole sequence; a work warning starts heads-down and lands her UP
on the plate through the tool-work state. Model-free: the real lib/conductor Graph and Sequencer, a stand-in playhead and
a fake clock."""
from __future__ import annotations

import json
import os
import random
import subprocess
import types
import wave
from pathlib import Path

import pytest

from test_stall_play_20261129 import COND, PH as _PH, Clock, _lift  # noqa: F401  (lib/ on the path)

import conductor as C  # noqa: E402
import tool_work_down as T  # noqa: E402
from conductor import Graph, Sequencer  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
BASE = "a1d852b39"
N, SN, NN, TN, WN = 259, 80, 30, 24, 60      # films: desk, stall, notice, thanks, warning
FADE = 0.5
PLATE = "v2-listen-screen"


def _row(role="loop", **kw):
    return dict({"file": "x.mp4", "role": role, "start": "down", "end": "down", "element": True, "scheduled": False}, **kw)


DESK = {
    "v2-listen-screen": _row(idle=True), "v2-listen-door": _row(),
    "v2-work-a": _row(), "v2-work-b": _row(), "v2-work-c": _row(), "v2-work-down": _row(),
    "v2-fl-head-tilt": _row("flourish", speech=True),
    "v2-stall-keys": _row("flourish", speech=False), "v2-stall-glance": _row("flourish", speech=False),
    "v2-notice-a": _row("flourish", speech=False, sound="clip-v2-notice-a.wav", text="Hang on for me."),
    "v2-notice-b": _row("flourish", speech=False, sound="clip-v2-notice-b.wav", text="Hang on for me."),
    "v2-thanks-a": _row("flourish", speech=False, sound="clip-v2-thanks-a.wav", text="Okay, thanks."),
    "v2-warn-a": _row("flourish", speech=False, sound="clip-v2-warn-a.wav", text="Answering you will pause my work."),
}
LENS = {"v2-stall-keys": SN, "v2-stall-glance": SN, "v2-notice-a": NN, "v2-notice-b": NN, "v2-thanks-a": TN,
        "v2-warn-a": WN}
POOLS = {"v2-listen": ["v2-listen-screen", "v2-listen-door", "v2-fl-head-tilt"],
         "v2-work": ["v2-work-a", "v2-work-b", "v2-work-c", "v2-work-down"]}
ROLES = {"stall": ["v2-stall-keys", "v2-stall-glance"], "notice": ["v2-notice-a", "v2-notice-b"],
         "thanks": ["v2-thanks-a"], "work_warning": ["v2-warn-a"]}
WORKS = {"v2-work-a", "v2-work-b", "v2-work-c", "v2-work-down"}
ANCHORS = ("clip-v2-listen-screen",)


class Lib:
    def frames(self, key):
        return [0] * LENS.get(key, N) if key in DESK else None


class PH(_PH):
    def __init__(self, seq, clock, key=PLATE):
        super().__init__(seq, clock, key)
        self.lib = Lib()


def _wav(p: Path, secs: float) -> None:
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(24000)
        w.writeframes(b"\0\0" * int(24000 * secs))


@pytest.fixture
def libdir(tmp_path):
    for k, s in (("v2-notice-a", 1.1), ("v2-notice-b", 1.2), ("v2-thanks-a", 0.9), ("v2-warn-a", 2.4)):
        _wav(tmp_path / ("clip-%s.wav" % k), s)
    return tmp_path


@pytest.fixture(autouse=True)
def _dials(monkeypatch):
    for k in ("HOUSE_STALL_MIN_S", "HOUSE_STALL_MAX_S", "HOUSE_STALL_GAP_S", "HOUSE_STALL_RESERVE_S", "HOUSE_STALL_HEARD_S",
              "HOUSE_STALL_PLAY", "HOUSE_STALL_PLAN", "HOUSE_STALL_ANY_LISTEN", "HOUSE_STALL_SPOKEN", "HOUSE_TOOL_WORK_DOWN",
              "HOUSE_TOOL_WORK_ROLES", "HOUSE_TOOL_WORK_SETTLE_S", "HOUSE_TOOL_WORK_PLATE"):
        monkeypatch.delenv(k, raising=False)


def _world(key=PLATE, roles=None, conversation=True):
    g = Graph(dict(DESK), dict(POOLS))
    g.roles = dict(ROLES if roles is None else roles)
    g.listen_loop = PLATE
    seq = Sequencer(g, rng=random.Random(3))
    seq.private = False
    seq.conversation = conversation
    clock = Clock()
    ph = PH(seq, clock, key)
    notes = []
    st = T.Stall(clock=clock, rng=random.Random(5), note=lambda w, y: notes.append(y))
    sp = T.Spoken(clock=clock, rng=random.Random(7), note=lambda w, y: notes.append(y), stall=st)
    st.other = sp
    return sp, st, ph, clock, notes


SEQ = ["notice", "stall", "thanks"]


def _chain(sp, ph, clock, lens):
    """The fade in, then each film to its end (the seam takes the next), then the plate."""
    clock.t += FADE
    ph.cam_done()
    sp.tick(ph)
    for n in lens:
        clock.t += n / 24.0
        ph.clip_end()
        sp.tick(ph)


# ---- the sequence from the plate --------------------------------------------------------------------------------------------
def test_plan_reserves_a_sequence_and_plays_nothing(libdir):
    sp, st, ph, clock, _ = _world()
    ph.mouth.on = True                                       # the piece before is still on the air: plan does not care
    out = sp.plan(ph, SEQ, ANCHORS, lib_dir=libdir)
    assert [i["role"] for i in out["items"]] == SEQ and len(out["picks"]) == 3
    notice, stall, thanks = out["items"]
    assert notice["key"] in ROLES["notice"] and stall["key"] in ROLES["stall"] and thanks["key"] == "v2-thanks-a"
    assert notice["sound"] == str(libdir / ("clip-%s.wav" % notice["key"])) and notice["sound_s"] in (1.1, 1.2)
    assert stall["sound"] is None and stall["sound_s"] is None and thanks["sound_s"] == 0.9
    assert all(i["starts_at"] is None for i in out["items"])
    assert out["lands_in_s"] == round(FADE + (NN + SN + TN) / 24.0, 3)
    assert ph._cam is None and ph.seq.queued() == [] and sp.reserved


def test_play_names_each_films_first_moving_frame_and_the_landing(libdir):
    sp, st, ph, clock, _ = _world()
    plan = sp.plan(ph, SEQ, ANCHORS, lib_dir=libdir)
    clock.t += 0.3
    out = sp.play(ph, SEQ, "r1-p2", ANCHORS, lib_dir=libdir)
    keys = [i["key"] for i in out["items"]]
    assert keys == plan["picks"] and out["played"] == keys[0]
    t0 = clock.t + FADE                                      # the first film moves when the 0.5 s fade ends
    assert [i["starts_at"] for i in out["items"]] == [round(t0, 3), round(t0 + NN / 24, 3), round(t0 + (NN + SN) / 24, 3)]
    assert out["lands_at"] == round(t0 + (NN + SN + TN) / 24, 3)
    assert ph._cam == {"kind": "fade", "to": keys[0], "t0": clock.t, "dur": FADE}
    assert ph.seq.queued() == [keys[1], keys[2], PLATE]      # back to back at the seams, the plate after the last
    assert set(out["items"][0]) == {"key", "role", "starts_at", "frames", "sound", "sound_s", "text"}
    assert out["items"][0]["text"] == "Hang on for me." and out["items"][1]["text"] is None
    assert out["items"][2]["text"] == "Okay, thanks." and os.path.isabs(out["items"][0]["sound"])


def test_the_films_chain_at_the_seams_through_both_holds_and_land_on_the_plate(libdir, monkeypatch):
    monkeypatch.setattr(C, "CONV_HOLD", True)
    sp, st, ph, clock, notes = _world(conversation=True)
    ph.seq.hold_flourishes = True                            # the speech tail hold
    out = sp.play(ph, SEQ, "", ANCHORS, lib_dir=libdir)
    keys = [i["key"] for i in out["items"]]
    seen = []
    clock.t += FADE
    ph.cam_done()
    seen.append(ph.key)
    for n in (NN, SN):
        clock.t += n / 24.0
        ph.clip_end()
        sp.tick(ph)
        seen.append(ph.key)
    assert seen == keys and sp.items
    clock.t += TN / 24.0
    ph.clip_end()
    sp.tick(ph)
    assert ph.key == PLATE and ph.i == 0 and not sp.items and "landed" in notes[-1]
    assert ph.seq.queued() == [] and not ph.seq.wait_pass


def test_the_loop_clock_names_the_plate_at_the_landing_while_in_flight(libdir):
    sp, st, ph, clock, _ = _world()
    out = sp.play(ph, SEQ, "", ANCHORS, lib_dir=libdir)
    c = sp.clock_for(ph, ph.lib.frames)
    assert c == {"key": PLATE, "frame": 0, "at": round(sp.lands_at, 4), "fps": 24.0, "frames": N}
    assert abs(sp.lands_at - out["lands_at"]) < 0.001
    _chain(sp, ph, clock, (NN, SN, TN))
    assert sp.clock_for(ph, ph.lib.frames) is None


def test_the_players_loop_clock_reads_it_under_the_switch(libdir, monkeypatch):
    monkeypatch.setenv("HOUSE_FLASHHEAD_LOOP_ANCHORS", "1")
    monkeypatch.setenv("HOUSE_STALL_SPOKEN", "1")
    sp, st, ph, clock, _ = _world()
    sp.play(ph, SEQ, "", ANCHORS, lib_dir=libdir)
    ns = {"os": os, "json": json, "STATE": {"playhead": ph}, "POSE_DIR": Path("/nowhere"),
          "_TOOL_WORK_ANCHORS": {"mtime": None, "loops": ()}, "tool_work_down": types.SimpleNamespace(STATE=None, STALL=None,
                                                                                                    SPOKEN=sp)}
    got = _lift({"_flashhead_loop_clock"}, ns)["_flashhead_loop_clock"]()
    assert got["loop"]["key"] == PLATE and got["loop"]["frame"] == 0 and got["loop"]["at"] == round(sp.lands_at, 4)


def test_a_film_whose_wav_is_missing_is_never_picked(libdir):
    (libdir / "clip-v2-notice-a.wav").unlink()
    sp, st, ph, clock, _ = _world()
    for _ in range(6):
        out = sp.plan(ph, ["notice"], ANCHORS, lib_dir=libdir)
        assert out["picks"] == ["v2-notice-b"]
        sp.reserved = None
    (libdir / "clip-v2-notice-b.wav").unlink()
    out = sp.plan(ph, ["notice"], ANCHORS, lib_dir=libdir)
    assert out["picks"] == [] and "wav missing: v2-notice-a, v2-notice-b" in out["why"]
    assert "its wav is missing" in sp.plan(ph, ["v2-notice-a"], ANCHORS, lib_dir=libdir)["why"]


def test_the_start_log_line_lists_each_spoken_pool(libdir):
    (libdir / "clip-v2-thanks-a.wav").unlink()
    sp, st, ph, clock, _ = _world()
    line = T.spoken_pool_report(ph.seq.graph, "down", libdir)
    assert line == ("spoken pools on down: notice 2, thanks 0 (left out, wav missing: v2-thanks-a), work_warning 1 (%s)"
                    % libdir)


def test_a_role_is_picked_at_random_never_the_one_played_last(libdir, monkeypatch):
    monkeypatch.setenv("HOUSE_STALL_GAP_S", "0")
    sp, st, ph, clock, _ = _world()
    seen = []
    for _ in range(6):
        out = sp.play(ph, ["notice"], "", ANCHORS, lib_dir=libdir)
        seen.append(out["played"])
        _chain(sp, ph, clock, (NN,))
    assert all(a != b for a, b in zip(seen, seen[1:])) and set(seen) == {"v2-notice-a", "v2-notice-b"}


def test_clip_keys_may_name_the_films(libdir):
    sp, st, ph, clock, _ = _world()
    out = sp.play(ph, ["v2-notice-b", "v2-stall-glance", "thanks"], "", ANCHORS, lib_dir=libdir)
    assert [i["key"] for i in out["items"]] == ["v2-notice-b", "v2-stall-glance", "v2-thanks-a"]
    sp2, _, ph2, _, _ = _world()
    assert "no role and no clip" in sp2.play(ph2, ["v2-listen-door"], "", ANCHORS, lib_dir=libdir)["why"]


# ---- the end, the air, his voice, the reservation ---------------------------------------------------------------------
def test_end_on_the_stall_fades_to_the_plate_and_drops_the_rest(libdir):
    sp, st, ph, clock, _ = _world()
    sp.play(ph, SEQ, "", ANCHORS, lib_dir=libdir)
    clock.t += FADE
    ph.cam_done()
    clock.t += NN / 24.0
    ph.clip_end()                                            # now on the stall
    sp.end(ph, "he speaks")
    assert ph._cam == {"kind": "fade", "to": PLATE, "t0": clock.t, "dur": FADE} and ph.seq.queued() == []
    assert sp.lands_at == clock.t + FADE
    clock.t += FADE
    ph.cam_done()
    sp.tick(ph)
    assert ph.key == PLATE and not sp.items


def test_end_during_the_fade_in_lands_the_same_dissolve_on_the_plate(libdir):
    sp, st, ph, clock, _ = _world()
    sp.play(ph, SEQ, "", ANCHORS, lib_dir=libdir)
    t0 = ph._cam["t0"]
    clock.t += 0.2
    sp.end(ph, "he speaks")
    assert ph._cam["to"] == PLATE and ph._cam["t0"] == t0 and ph.seq.queued() == []
    clock.t += 0.3
    ph.cam_done()
    sp.tick(ph)
    assert ph.key == PLATE and not sp.items


def test_her_mouth_on_the_air_over_a_film_ends_it(libdir):
    sp, st, ph, clock, _ = _world()
    sp.play(ph, SEQ, "", ANCHORS, lib_dir=libdir)
    clock.t += FADE
    ph.cam_done()
    ph.mouth.on = True                                       # a drawn line started early: never over her filmed mouth
    sp.tick(ph)
    assert ph._cam["to"] == PLATE


def test_a_play_refused_on_the_air_keeps_the_reservation(libdir):
    sp, st, ph, clock, _ = _world()
    plan = sp.plan(ph, SEQ, ANCHORS, lib_dir=libdir)
    ph.mouth.on = True
    assert sp.play(ph, SEQ, "", ANCHORS, lib_dir=libdir)["why"] == "she is on the air" and sp.reserved
    ph.mouth.on = False
    clock.t += 0.2
    out = sp.play(ph, SEQ, "", ANCHORS, lib_dir=libdir)
    assert [i["key"] for i in out["items"]] == plan["picks"] and sp.reserved is None


def test_his_voice_refuses_the_play(libdir):
    sp, st, ph, clock, _ = _world()
    st.end(ph, "he speaks", by="bridge: barge")
    out = sp.play(ph, SEQ, "", ANCHORS, heard_at=st.heard_at, lib_dir=libdir)
    assert out["why"] == "he is speaking" and out["items"] == [] and out["lands_at"] is None


def test_a_reservation_runs_out(libdir):
    sp, st, ph, clock, _ = _world()
    sp.plan(ph, SEQ, ANCHORS, lib_dir=libdir)
    clock.t += 6.1
    assert not sp.busy() and sp.play(ph, SEQ, "", ANCHORS, lib_dir=libdir)["played"]


def test_never_a_stall_and_a_spoken_sequence_at_once_and_one_gap(libdir):
    sp, st, ph, clock, _ = _world()
    sp.play(ph, SEQ, "", ANCHORS, lib_dir=libdir)
    assert "spoken sequence" in st.ask(ph, 3.0, "", ANCHORS)["why"]
    _chain(sp, ph, clock, (NN, SN, TN))
    clock.t += 1.0
    assert "ago" in st.ask(ph, 3.0, "", ANCHORS)["why"]       # the sequence's stall counts for the 8 s gap
    sp2, st2, ph2, clock2, _ = _world()
    st2.ask(ph2, 3.0, "", ANCHORS)
    assert "stall is in flight" in sp2.play(ph2, SEQ, "", ANCHORS, lib_dir=libdir)["why"]


def test_off_the_plate_or_in_a_flourish_it_is_refused(libdir):
    sp, st, ph, clock, _ = _world(key="v2-listen-door")
    assert "not on her plate" in sp.play(ph, SEQ, "", ANCHORS, lib_dir=libdir)["why"]
    sp, st, ph, clock, _ = _world(key="v2-fl-head-tilt")
    assert "not a loop" in sp.play(ph, SEQ, "", ANCHORS, lib_dir=libdir)["why"]


# ---- the work warning: from heads-down, up to the plate ----------------------------------------------------------------
def _down(ph, clock):
    tw = T.ToolWork(clock=clock, rng=random.Random(5))
    tw.ask_down("tool call", "display")
    tw.tick(ph, anchors=ANCHORS)
    clock.t += 0.31
    tw.tick(ph, anchors=ANCHORS)
    clock.t += FADE
    ph.cam_done()
    tw.tick(ph, anchors=ANCHORS)
    assert ph.key in WORKS and tw.film == ph.key
    return tw


def test_the_work_warning_plays_from_her_work_and_lands_her_up_on_the_plate(libdir):
    sp, st, ph, clock, notes = _world()
    tw = _down(ph, clock)
    ph.i = 120                                              # heads-down, mid-film
    out = sp.play(ph, ["work_warning"], "", ANCHORS, tool=tw, lib_dir=libdir)
    assert out["played"] == "v2-warn-a" and out["items"][0]["sound_s"] == 2.4
    assert ph._cam == {"kind": "fade", "to": "v2-warn-a", "t0": clock.t, "dur": FADE}
    assert out["items"][0]["starts_at"] == round(clock.t + FADE, 3)
    assert out["lands_at"] == round(clock.t + FADE + WN / 24.0, 3)
    assert tw.land["via"] == "v2-warn-a" and tw.land["key"] == PLATE
    assert tw.clock_for(ph, ph.lib.frames, ANCHORS)["key"] == PLATE
    clock.t += FADE
    ph.cam_done()
    tw.tick(ph, anchors=ANCHORS)
    sp.tick(ph)
    assert ph.key == "v2-warn-a" and sp.items and tw.land is not None
    clock.t += WN / 24.0
    ph.clip_end()
    tw.tick(ph, anchors=ANCHORS)
    sp.tick(ph)
    assert ph.key == PLATE and ph.i == 0 and tw.film is None and tw.land is None and not sp.items
    assert ph.seq.queued() == []


def test_the_work_warning_is_refused_unless_she_is_down_and_plays_alone(libdir):
    sp, st, ph, clock, _ = _world()
    assert "only while she is down" in sp.play(ph, ["work_warning"], "", ANCHORS, lib_dir=libdir)["why"]
    tw = _down(ph, clock)
    assert "plays alone" in sp.play(ph, ["work_warning", "thanks"], "", ANCHORS, tool=tw, lib_dir=libdir)["why"]
    assert "heads down" in sp.play(ph, SEQ, "", ANCHORS, tool=tw, lib_dir=libdir)["why"]


def test_end_during_the_work_warning_brings_her_to_the_plate(libdir):
    sp, st, ph, clock, _ = _world()
    tw = _down(ph, clock)
    sp.play(ph, ["work_warning"], "", ANCHORS, tool=tw, lib_dir=libdir)
    clock.t += FADE
    ph.cam_done()
    tw.tick(ph, anchors=ANCHORS)
    clock.t += 0.5
    sp.end(ph, "he speaks")
    assert ph._cam["to"] == PLATE and ph.seq.queued() == [] and tw.land["how"] == "fade"
    clock.t += FADE
    ph.cam_done()
    tw.tick(ph, anchors=ANCHORS)
    sp.tick(ph)
    assert ph.key == PLATE and tw.film is None and not sp.items


# ---- off = today -----------------------------------------------------------------------------------------------------------
def test_the_switch_reads_off_unless_set():
    assert T.spoken_on({}) is False and T.spoken_on({"HOUSE_STALL_SPOKEN": "1"}) is True


def test_off_every_spoken_hook_in_the_player_is_behind_the_switch():
    assert "STALL_SPOKEN = tool_work_down.spoken_on()" in COND
    assert COND.count("tool_work_down.SPOKEN.") == 4         # the route's busy, the end helper, the tick, the clock
    assert "            if STALL_SPOKEN and (isinstance(body.get(\"sequence\"), (list, str)) or (op == \"end\" and " in COND
    assert "                if STALL_SPOKEN:\n                    try:\n                        tool_work_down.SPOKEN.tick(" in COND
    assert '    if os.environ.get("HOUSE_STALL_SPOKEN", "0").strip().lower() in ("1", "true", "yes", "on"):\n' in COND
    assert "    if STALL_PLAY and STALL_SPOKEN:\n" in COND
    assert '            if STALL_SPOKEN:\n                _spoken_end("wake")' in COND


def test_off_a_plain_stall_is_as_before_when_nothing_spoken_is_linked():
    st = T.Stall(clock=Clock(), rng=random.Random(5))
    assert getattr(st, "other", None) is None                 # a Stall with no spoken state refuses nothing new


def _END(path):
    """(12-14) The guard protects what THIS stall job added, so its span ends at the job's last commit (672e59a3f, the spoken stall's player half), as
    test_stall_plan's does; a diff to the whole tree counted every later build-29 edit of a player line and was red from the first of them. What it must still say
    (nothing the job added was dropped) is test_the_stall_jobs_added_lines_are_still_there below. A checkout without the commit skips."""
    return ["672e59a3f"] if subprocess.run(["git", "-C", str(ROOT), "rev-parse", "-q", "--verify", "672e59a3f"], capture_output=True).returncode == 0 else ["HEAD"]


@pytest.mark.parametrize("path", ["scripts/house-conductor.py", "lib/conductor.py"])
def test_off_the_player_diff_only_adds_lines(path):
    r = subprocess.run(["git", "-C", str(ROOT), "diff", "--numstat", BASE] + _END(path) + ["--", path], capture_output=True, text=True)
    if r.returncode != 0:
        pytest.skip("the base commit is not in this checkout")
    if r.stdout.strip():
        assert int(r.stdout.split("\t", 2)[1]) == 0, r.stdout


# ---- builder S's interface (f48528b4a): pick, sequence, spoken, text; a library with no spoken films --------------------
def test_plan_answers_pick_sequence_and_spoken_for_builder_s(libdir):
    sp, st, ph, clock, _ = _world()
    out = sp.plan(ph, SEQ, ANCHORS, lib_dir=libdir)
    assert out["spoken"] is True and out["sequence"] == out["picks"] and len(out["sequence"]) == 3
    assert out["pick"] == out["sequence"][1] and out["pick"] in ROLES["stall"] and out["frames"] == SN
    assert out["items"][0]["text"] == "Hang on for me."


def test_a_library_with_no_spoken_films_plans_the_plain_stall_spoken_false(libdir):
    sp, st, ph, clock, notes = _world(roles={"stall": ["v2-stall-keys", "v2-stall-glance"]})
    out = sp.plan(ph, SEQ, ANCHORS, lib_dir=libdir)
    assert out["spoken"] is False and len(out["sequence"]) == 1 and out["pick"] == out["sequence"][0]
    assert out["left_out"] == ["notice", "thanks"] and "left out" in notes[-1]
    p = sp.play(ph, SEQ, "", ANCHORS, lib_dir=libdir)              # S plays with the roles it asked: the reservation is used
    assert [i["key"] for i in p["items"]] == out["sequence"] and p["items"][0]["sound"] is None


def test_play_with_the_reserved_keys_also_takes_the_reservation(libdir):
    sp, st, ph, clock, _ = _world()
    out = sp.plan(ph, SEQ, ANCHORS, lib_dir=libdir)
    p = sp.play(ph, out["sequence"], "", ANCHORS, lib_dir=libdir)
    assert [i["key"] for i in p["items"]] == out["sequence"]


def test_the_sound_path_is_absolute_from_the_players_own_library(libdir, monkeypatch):
    monkeypatch.chdir(libdir.parent)
    sp, st, ph, clock, _ = _world()
    out = sp.plan(ph, ["notice"], ANCHORS, lib_dir=libdir.name)    # even when the folder is given relative
    assert out["items"][0]["sound"] == str(libdir / ("clip-%s.wav" % out["items"][0]["key"]))


def test_print_one_plan_and_play_reply(libdir, capsys):
    """For the foreman: the exact replies of one plan and its play."""
    sp, st, ph, clock, _ = _world()
    plan = sp.plan(ph, SEQ, ANCHORS, lib_dir=libdir)
    play = sp.play(ph, SEQ, "r1-p2", ANCHORS, lib_dir=libdir)
    with capsys.disabled():
        print("\nPLAN " + json.dumps(plan))
        print("PLAY " + json.dumps(play))


@pytest.mark.parametrize("path", ["scripts/house-conductor.py", "lib/conductor.py"])
def test_the_stall_jobs_added_lines_are_still_there(path):
    """(12-14, the law: a later change may not drop an earlier fix) every substantive line this job added to the player is still in the file today (stripped)."""
    end = _END(path)[0]
    r = subprocess.run(["git", "-C", str(ROOT), "diff", BASE, end, "--", path], capture_output=True, text=True)
    if r.returncode != 0 or end == "HEAD":
        pytest.skip("the base or the job's last commit is not in this checkout")
    added = [l[1:].strip() for l in r.stdout.split("\n") if l.startswith("+") and not l.startswith("+++") and len(l.strip()) > 8]
    here = {x.strip() for x in (ROOT / path).read_text(encoding="utf-8").split("\n")}
    missing = [a for a in added if a not in here]
    assert not missing, missing[:5]
