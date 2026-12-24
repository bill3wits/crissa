"""b30 12-22 STEP A (ear half): ONE own-voice verdict per pickup over the played voice (EAR_OWN_VERDICT = report | 1 | 0).

FIXTURES ARE NUMBERS from the 12-22 review pages (REVIEW-20261222-ear-own-voice-gap-and-the-score, DESIGN-20261222-phantom-words-
over-the-played-voice): scores, the learned echo level of that hour, the onset above it. Where a page gives no level for a row (the
levels of 12:22:04 / 12:23:44 beyond 'echo true', the floor of 12-21 14:19) the number typed here is an assumption that only has to
satisfy what the page says (echo true; -50 dB); the test says so. No audio, no model, no network."""
from __future__ import annotations

import pytest

from crissa_ear import mic_hold as MH
from crissa_ear import own_verdict as OV
from crissa_ear import stamp as ST
from crissa_ear import barge as EB
from crissa_ear import ear_loop

FLOOR_1206 = -51.9          # page: the learned echo level at 12:06
ONSET_1206 = -34.9          # page: the onset, +17.0 over it


def _c(**kw):
    base = dict(stamped=False, print_computed=True, print_why=None, sim_person=0.085, sim_played=None, level_db=ONSET_1206,
                floor_db=FLOOR_1206, on_air=True, margin=6.0, low=0.15, agree=None)
    base.update(kw)
    return OV.classify(**base)


# ---- the rows of the pages -------------------------------------------------------------------------------------------------
def test_1206_please_is_unmatched_the_level_is_17_db_over_the_echo():
    v = _c()
    assert v["class"] == "UNMATCHED" and v["why"] == "level_above_echo" and v["margin_db"] == 17.0 and v["at_echo"] is False


@pytest.mark.parametrize("sim,floor,level", [
    (0.066, -45.9, -42.0),     # 12:22:04 "I'm."      page: sim 0.066, echo true, floor -45.9 (level typed: 3.9 over, an assumption)
    (0.086, -44.5, -40.5),     # 12:23:44 "I'm sorry." page: sim 0.086, echo true, floor -44.5 (level typed: 4.0 over)
    (0.082, -52.0, -50.0),     # 12-21 14:19:33 "I'm not sure." page: 0.082, -50 dB (floor typed: the page has none)
])
def test_the_echo_level_phantoms_are_nobody(sim, floor, level):
    v = _c(sim_person=sim, floor_db=floor, level_db=level)
    assert v["class"] == "NOBODY" and v["at_echo"] is True and v["on_air"] is True


@pytest.mark.parametrize("sim", [0.21, 0.25, 0.33, 0.43])           # "Yeah, for sure." "Yes, please." "Who checks it?" "Oh, nice."/"What time?"
def test_his_murmurs_are_never_nobody_even_at_the_echo_level(sim):
    v = _c(sim_person=sim, level_db=-47.0, floor_db=-50.0)           # at the echo level on purpose: the print alone saves them
    assert v["class"] == "UNMATCHED" and v["why"] == "sim_not_low"


def test_a_loud_guest_low_against_everyone_is_never_nobody():
    v = _c(sim_person=0.05, level_db=-30.0, floor_db=-52.0)           # room level
    assert v["class"] == "UNMATCHED"


def test_the_two_measurements_must_agree():
    assert _c(sim_person=0.05, level_db=-44.0, floor_db=-52.0)["class"] == "UNMATCHED"       # low print, +8 dB: not at the echo
    assert _c(sim_person=0.05, level_db=-40.0, floor_db=None)["class"] == "UNMATCHED"        # echo level not learned yet
    assert _c(sim_person=0.05, level_db=None, floor_db=-50.0)["class"] == "UNMATCHED"        # no frame level
    assert _c(sim_person=0.05, level_db=-49.0, floor_db=-52.0, on_air=False)["class"] == "UNMATCHED"
    assert _c(sim_person=None, level_db=-49.0, floor_db=-52.0)["class"] == "UNMATCHED"       # no score, no NOBODY


def test_a_stamped_person_is_his_whatever_the_numbers():
    assert _c(stamped=True, sim_person=0.47)["class"] == "HIS"                 # "Stop." 10:13 = 0.47
    assert _c(stamped=True, sim_person=0.60)["class"] == "HIS"                 # "One second."
    assert _c(stamped=True, sim_person=0.05, level_db=-49.0, floor_db=-52.0)["class"] == "HIS"   # a face stamp with a low print: as today


def test_no_print_is_its_own_class():
    v = _c(print_computed=False, print_why="short_clip", sim_person=None)
    assert v["class"] == "NO_PRINT" and v["why"] == "short_clip"


def test_the_echo_margin_is_the_meters_own_not_a_copy(monkeypatch):
    v = _c(sim_person=0.07, level_db=-48.0, floor_db=-52.0)                    # +4 dB: at the echo under today's 6 dB
    assert v["class"] == "NOBODY"
    monkeypatch.setattr(MH, "MARGIN_DB", 3.0)
    assert OV.echo_margin_db() == 3.0
    v = OV.build({"ear_facts": {"looks": []}}, {"voice_emb_sim": 0.07}, [1.0, 0.0], {"peak_db": -48.0, "floor_db": -52.0, "on_air": True})
    assert v["class"] == "UNMATCHED" and v["echo_margin_db"] == 3.0            # the same numbers, the meter's margin moved


# ---- the looks ----------------------------------------------------------------------------------------------------------
def test_looks_agree():
    mk = lambda *t: [{"text": x} for x in t]
    assert OV.looks_agree(mk("so could", "so could you check it")) is True
    assert OV.looks_agree(mk("Yes.", "", "I'm sorry.")) is False               # 12:22: three looks, three different reads
    assert OV.looks_agree(mk("Please.")) is None and OV.looks_agree([]) is None and OV.looks_agree(None) is None


# ---- the switch and the dial -----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("val,want", [(None, "report"), ("", "report"), ("report", "report"), ("1", "1"), ("on", "1"), ("0", "0"),
                                      ("off", "0"), ("nonsense", "report")])
def test_the_switch(val, want):
    env = {} if val is None else {"EAR_OWN_VERDICT": val}
    assert OV.mode(env) == want


def test_the_dial():
    assert OV.low_sim({}) == 0.15 and OV.low_sim({"EAR_OWN_LOW_SIM": "0.2"}) == 0.2 and OV.low_sim({"EAR_OWN_LOW_SIM": "x"}) == 0.15


# ---- build(): the verdict from a turn, its stamp and its embedding -----------------------------------------------------
def _turn(looks=None):
    return {"text": "Please.", "ear_facts": {"episode": "b1-1", "looks": looks or []}}


def test_build_reads_both_scores_and_logs_the_played_voice_value_under_its_bar(monkeypatch):
    monkeypatch.setattr(ST, "tts_best_sim", lambda emb: 0.31)                  # under the veto's 0.50: kept, not thrown away
    st = {"person_id": None, "source": None, "voice_emb_sim": 0.085, "voice_skip": None}
    own_in = {"peak_db": -34.9, "floor_db": -51.9, "on_air": True, "air_now": True}
    v = OV.build(_turn(), st, [0.1, 0.2], own_in, text="Please.", env={"EAR_OWN_NEARER_PLAYED": "0"})   # step A as it was
    assert v["class"] == "UNMATCHED" and v["sim_person"] == 0.085 and v["sim_played"] == 0.31
    # b30 12-22 afternoon (EAR_OWN_NEARER_PLAYED, default 1): the morning's own phantom, 17 dB over the echo level, is NOBODY
    # because the print is nearer the played voice (0.31) than any person (0.085)
    n = OV.build(_turn(), st, [0.1, 0.2], own_in, text="Please.", env={})
    assert n["class"] == "NOBODY" and n["why"] == "low_print_and_nearer_the_played_voice"
    assert v["level_db"] == -34.9 and v["floor_db"] == -51.9 and v["margin_db"] == 17.0 and v["text"] == "Please." and v["episode"] == "b1-1"


def test_build_a_short_clip_has_no_print(monkeypatch):
    monkeypatch.setattr(ST, "tts_best_sim", lambda emb: 0.0)
    st = {"person_id": None, "source": None, "voice_emb_sim": None, "voice_skip": "short_clip"}
    v = OV.build(_turn(), st, [0.1], {"peak_db": -49.0, "floor_db": -52.0, "on_air": True}, text="I'm.")
    assert v["class"] == "NO_PRINT" and v["why"] == "short_clip"


def test_build_a_tts_vetoed_pickup_is_not_stamped_as_a_person(monkeypatch):
    monkeypatch.setattr(ST, "tts_best_sim", lambda emb: 0.6)
    st = {"person_id": None, "source": "tts_echo_veto", "voice_emb_sim": None}
    v = OV.build(_turn(), st, [0.1], {"peak_db": -30.0, "floor_db": -52.0, "on_air": True})
    assert v["class"] == "UNMATCHED" and v["sim_played"] == 0.6


def test_mode_zero_computes_nothing_and_off_the_air_nothing_is_made(monkeypatch):
    def boom(emb):
        raise AssertionError("mode 0 must not compute the played-voice score")
    monkeypatch.setattr(ST, "tts_best_sim", boom)
    monkeypatch.setenv("EAR_OWN_VERDICT", "0")
    assert OV.build(_turn(), {"voice_emb_sim": 0.05}, [1.0], {"peak_db": -49.0, "floor_db": -52.0, "on_air": True}) is None
    monkeypatch.delenv("EAR_OWN_VERDICT")
    assert OV.build(_turn(), {"voice_emb_sim": 0.05}, [1.0], None) is None     # no episode over a line: no own_in: no verdict


def test_build_never_raises(monkeypatch):
    monkeypatch.setattr(ST, "tts_best_sim", lambda emb: 1 / 0)
    v = OV.build(_turn(), {"voice_emb_sim": 0.05}, [1.0], {"peak_db": -49.0, "floor_db": -52.0, "on_air": True})
    assert v is not None and v["sim_played"] is None
    assert OV.build(None, None, None, {"peak_db": 1}) is None


def test_inputs_for_episode_reads_the_probe_and_the_learner():
    class P:
        def peak_db(self, e):
            return -34.94

    class L:
        def level(self):
            return -51.93
    assert OV.inputs_for_episode(P(), "e1", L()) == {"peak_db": -34.9, "floor_db": -51.9}
    assert OV.inputs_for_episode(P(), None, L()) is None
    assert OV.inputs_for_episode(object(), "e1", L())["peak_db"] is None


# ---- the pieces it reads ---------------------------------------------------------------------------------------------------
def test_probe_peak_db_is_the_loudest_frame():
    p = EB.Probe(look=lambda pcm, sr: {"text": ""}, judge=lambda t, a, b: {"strength": 0}, tell=lambda b: None,
                 mic=lambda body, timeout=None: None)
    eid = p.begin()
    assert p.peak_db(eid) is None and p.peak_db(None) is None
    for db in (-40.0, -34.9, -38.0):
        p.note_level(eid, db)
    assert p.peak_db(eid) == -34.9


def test_tts_best_sim_keeps_the_value_the_veto_throws_away(monkeypatch):
    monkeypatch.setattr(ST, "_load_tts_fingerprints", lambda: [{"encoding": [1.0, 0.0, 0.0]}, {"encoding": [0.0, 1.0, 0.0]},
                                                               {"encoding": [1.0, 0.0]}])      # the last is another dimension
    emb = [0.3, 0.2, 0.9]
    assert ST.tts_best_sim(emb) == round(0.3 / (0.3 ** 2 + 0.2 ** 2 + 0.9 ** 2) ** 0.5, 4)   # about 0.31: under the veto's 0.50
    assert ST.tts_veto_check(emb) is None                      # under its bar: today's answer is unchanged
    monkeypatch.setattr(ST, "_load_tts_fingerprints", lambda: [])
    assert ST.tts_best_sim(emb) is None
    monkeypatch.setattr(ST, "_load_tts_fingerprints", lambda: [{"encoding": [1.0, 0.0]}])
    assert ST.tts_best_sim(emb) is None


# ---- ONE REPAIR: a NOBODY episode feeds the echo-level learner ---------------------------------------------------------------
def _learner(tmp_path):
    return MH.EchoLearner(path=tmp_path / "echo.json")


def _line(L, eid, n=25, db=-47.0, t0=1000.0):
    for i in range(n):
        L.frame(db + (i % 3), True, eid, now=t0 + i * 0.3)
    return t0 + n * 0.3


def test_today_the_frames_of_a_someone_episode_are_never_learned(tmp_path):
    L = _learner(tmp_path)
    end = _line(L, "e1")
    L.episode_done("e1", True)                                 # a look read the leak as words: 'someone'
    L.frame(None, False, None, now=end + 5.0)                  # the line closes
    assert L.level(end + 5.0) is None and L.state(end + 5.0)["lines"] == 0


def test_nobody_in_report_says_what_would_change_and_changes_nothing(tmp_path):
    L = _learner(tmp_path)
    end = _line(L, "e1")
    L.episode_done("e1", True)
    r = L.nobody("e1", apply=False)
    assert r == {"frames": 25, "counted": False, "would": True, "applied": False}
    L.frame(None, False, None, now=end + 5.0)
    assert L.state(end + 5.0)["lines"] == 0


def test_nobody_in_mode_one_gives_the_frames_to_the_learner(tmp_path):
    L = _learner(tmp_path)
    end = _line(L, "e1")
    L.episode_done("e1", True)
    r = L.nobody("e1", apply=True)
    assert r["applied"] is True and r["frames"] == 25
    L.frame(None, False, None, now=end + 5.0)
    st = L.state(end + 5.0)
    assert st["lines"] == 1 and st["line_p95"] == [-45.0]       # the leak's own loudest frames: -47, -46, -45


def test_nobody_after_the_line_closed_is_too_late_and_says_so(tmp_path):
    L = _learner(tmp_path)
    end = _line(L, "e1")
    L.episode_done("e1", True)
    L.frame(None, False, None, now=end + 5.0)
    assert L.nobody("e1", apply=True) == {"frames": 0, "counted": False, "would": False, "applied": False}
    assert L.nobody(None, apply=True)["would"] is False


@pytest.fixture
def learn_rig(monkeypatch, tmp_path):
    L = _learner(tmp_path)
    rows = []
    monkeypatch.setattr(ear_loop._mic_hold, "LEARN", L)
    monkeypatch.setattr(EB, "record", lambda row: rows.append(row))
    end = _line(L, "e1")
    L.episode_done("e1", True)
    return L, rows, end


def _nobody_turn(cls="NOBODY"):
    return {"ear_facts": {"own": {"class": cls, "text": "I'm."}}}


def test_the_decode_hook_report_logs_own_learn_would(learn_rig, monkeypatch):
    L, rows, end = learn_rig
    monkeypatch.delenv("EAR_OWN_VERDICT", raising=False)
    ear_loop._own_learn(_nobody_turn(), "e1")
    assert [r["event"] for r in rows] == ["own_learn_would"] and rows[0]["would"] is True and rows[0]["applied"] is False
    L.frame(None, False, None, now=end + 5.0)
    assert L.state(end + 5.0)["lines"] == 0


def test_the_decode_hook_mode_one_learns(learn_rig, monkeypatch):
    L, rows, end = learn_rig
    monkeypatch.setenv("EAR_OWN_VERDICT", "1")
    ear_loop._own_learn(_nobody_turn(), "e1")
    assert [r["event"] for r in rows] == ["own_learn"] and rows[0]["applied"] is True
    L.frame(None, False, None, now=end + 5.0)
    assert L.state(end + 5.0)["lines"] == 1


@pytest.mark.parametrize("mode,turn", [("0", _nobody_turn()), ("report", _nobody_turn("UNMATCHED")), ("1", _nobody_turn("HIS")),
                                       ("1", {}), ("1", {"ear_facts": {}})])
def test_the_decode_hook_touches_nothing_else(learn_rig, monkeypatch, mode, turn):
    L, rows, end = learn_rig
    monkeypatch.setenv("EAR_OWN_VERDICT", mode)
    ear_loop._own_learn(turn, "e1")
    assert rows == []
    L.frame(None, False, None, now=end + 5.0)
    assert L.state(end + 5.0)["lines"] == 0


# ---- the wiring (structure; the decode loop and the HTTP handler are not driven here) --------------------------------------
def test_the_hooks_are_where_the_ear_decodes():
    from pathlib import Path
    root = Path(__file__).resolve().parents[2] / "modules" / "ear" / "crissa_ear"
    loop = (root / "ear_loop.py").read_text()
    assert 'meta["own_in"] = _oi' in loop and "_own_learn(turn, _eid)" in loop
    srv = (root / "server.py").read_text()
    assert "_own_v.attach(d, st, voice_emb, _m, text)" in srv
    # the verdict sits before the self-echo subtract and the speech-evidence drop, on the same turn dict
    assert srv.index("_own_v.attach(d, st, voice_emb, _m, text)") < srv.index("_sev.apply(d)")


def test_attach_puts_the_verdict_on_the_turns_facts_and_nowhere_else(monkeypatch):
    monkeypatch.setattr(ST, "tts_best_sim", lambda emb: 0.1)
    d = {"text": "I'm.", "ear_facts": {"episode": "e1", "looks": []}, "stamp": {}}
    v = OV.attach(d, {"voice_emb_sim": 0.07}, [1.0], {"own_in": {"peak_db": -42.0, "floor_db": -45.9, "on_air": True}}, "I'm.")
    assert d["ear_facts"]["own"] is v and v["class"] == "NOBODY" and set(d) == {"text", "ear_facts", "stamp"}
    assert OV.attach({"ear_facts": {}}, {}, [1.0], {}, "x") is None                      # no episode level: off the air
    assert OV.attach({"text": "x"}, {}, [1.0], {"own_in": {"peak_db": -42.0}}, "x") is None   # no ear_facts: nothing is invented
    monkeypatch.setenv("EAR_OWN_VERDICT", "0")
    d2 = {"ear_facts": {"episode": "e1"}}
    assert OV.attach(d2, {"voice_emb_sim": 0.07}, [1.0], {"own_in": {"peak_db": -42.0, "floor_db": -45.9}}, "x") is None and "own" not in d2["ear_facts"]
