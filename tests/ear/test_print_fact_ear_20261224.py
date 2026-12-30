"""b31 12-24 K2, THE EAR'S TWO PLACES of "the voice print is a fact" (EAR_PRINT_IS_FACT = report (ships) | 1 | 0).

pre_decode  veto_first.decide, the branch for Crissa's own line: today a chunk of 3 s or more heard over the played voice is
            NEVER sent to the recogniser when the best enrolled person scores under 0.25, whatever was said in it (a name, a
            short ask). At 1 the score stops deciding: the chunk is skipped only when what was MEASURED says it is the played
            voice coming back (the episode did not cut or hold the line, no look heard a word not Crissa's, and its loudest
            frame is within the meter's margin of the learned echo level). report = today's skip + what would have been done.
learner     ear_loop._own_learn: the learned echo level takes a NOBODY episode's frames; at 1 only when the LEVEL made the
            class (a class made by two prints alone no longer tunes the level evidence).
Stand-ins only: no microphone, no recogniser, no port."""
from __future__ import annotations

import json

import pytest

from crissa_ear import ear_loop, own_verdict as EV, veto_first as vf

NOW = 1_798_100_000.0
EMB = [0.1] * 256
SW = "EAR_PRINT_IS_FACT"
PL = "EAR_PRINT_FACT_PLACES"


@pytest.fixture
def on_air(tmp_path, monkeypatch):
    path = tmp_path / "house-tts-gate.json"
    monkeypatch.setenv("CRISSA_SPEAK_GATE", str(path))
    for k in ("CRISSA_EAR_VETO_HER", "RAIL_STT_VETO_BEFORE_DECODE", SW, PL):
        monkeypatch.delenv(k, raising=False)
    path.write_text(json.dumps({"schema": "house_tts_gate/v1", "who": "crissa", "speaking": True, "updated_ts": NOW - 1.0,
                                "air_at": NOW - 20.0, "air_until": NOW + 25.0}))
    return monkeypatch


def _decide(evidence="unset", dur=4.0, person=0.12):
    kw = {} if evidence == "unset" else {"evidence": evidence}
    return vf.decide(gate={"who": "crissa", "speaking": False, "updated_ts": NOW - 30.0}, dur=dur, emb=EMB, now=NOW,
                     user_sim_fn=lambda e: None, veto_fn=lambda v, e: None, person_sim_fn=lambda e: person, **kw)


SOMEONE = {"cut": False, "someone": True, "peak_db": -30.0, "floor_db": -50.0}       # a look heard a word not Crissa's
CUT = {"cut": True, "someone": False, "peak_db": -30.0, "floor_db": -50.0}           # the episode cut or held the line
QUIET = {"cut": False, "someone": False, "peak_db": -47.0, "floor_db": -50.0}        # at the learned echo level, no look
LOUD = {"cut": False, "someone": False, "peak_db": -30.0, "floor_db": -50.0}         # well over the echo level
UNLEARNED = {"cut": False, "someone": False, "peak_db": -47.0, "floor_db": None}     # no learned level yet


def test_the_ear_reads_the_switch():
    assert EV.print_fact_mode({}) == "report" and EV.print_fact_mode({SW: "1"}) == "1" and EV.print_fact_mode({SW: "off"}) == "0"
    assert EV.print_fact_on("pre_decode", {SW: "1"}) and not EV.print_fact_on("pre_decode", {})
    assert not EV.print_fact_on("pre_decode", {SW: "1", PL: "learner"}) and EV.print_fact_on("learner", {SW: "1", PL: "learner"})


def test_with_no_evidence_given_the_skip_is_as_shipped(on_air):
    d = _decide()
    assert d["skip"] is True and d["why"] == "her_line" and "would_skip" not in d
    on_air.setenv(SW, "1")
    d = _decide()
    assert d["skip"] is True and d["why"] == "her_line", "no measurement, no change: the caller hands the evidence in"


@pytest.mark.parametrize("ev", [SOMEONE, CUT, LOUD, UNLEARNED])
def test_report_skips_as_shipped_and_says_it_would_have_decoded(on_air, ev):
    d = _decide(ev)
    assert d["skip"] is True and d["why"] == "her_line"
    assert d["would_skip"] is False and d["ev_cut"] is ev["cut"] and d["ev_someone"] is ev["someone"]


@pytest.mark.parametrize("ev", [SOMEONE, CUT, LOUD, UNLEARNED])
def test_at_1_a_low_print_chunk_with_evidence_of_a_person_is_decoded(on_air, ev):
    on_air.setenv(SW, "1")
    d = _decide(ev)
    assert d["skip"] is False and d["why"] == "her_line_evidence" and d["person_sim"] == 0.12


def test_at_1_a_quiet_chunk_at_the_echo_level_with_no_look_is_still_skipped(on_air):
    on_air.setenv(SW, "1")
    d = _decide(QUIET)
    assert d["skip"] is True and d["why"] == "her_line" and d["would_skip"] is True and d["ev_at_echo"] is True


def test_at_0_nothing_is_added_and_the_skip_stands(on_air):
    on_air.setenv(SW, "0")
    d = _decide(SOMEONE)
    assert d["skip"] is True and d["why"] == "her_line" and "would_skip" not in d and "ev_cut" not in d


def test_at_1_the_place_can_be_left_out(on_air):
    on_air.setenv(SW, "1")
    on_air.setenv(PL, "verdict,answer")
    d = _decide(SOMEONE)
    assert d["skip"] is True and d["why"] == "her_line"


def test_a_matched_voice_and_a_short_chunk_are_untouched(on_air):
    on_air.setenv(SW, "1")
    assert _decide(SOMEONE, person=0.43)["why"] == "near"
    assert _decide(SOMEONE, dur=vf.MIN_SEC - 0.5)["why"] == "short"


def test_the_evidence_is_read_from_what_the_ear_already_holds_for_the_chunk():
    meta = {"barge_id": "b1-2", "ear_facts": {"heard_from": 1000.4}, "own_in": {"peak_db": -31.0, "floor_db": -50.2}}
    assert vf.evidence_from_meta(meta) == {"cut": True, "someone": True, "peak_db": -31.0, "floor_db": -50.2}
    assert vf.evidence_from_meta({"ear_facts": {"heard_from": None}}) == {"cut": False, "someone": False, "peak_db": None,
                                                                         "floor_db": None}
    assert vf.evidence_from_meta({}) is None and vf.evidence_from_meta(None) is None, "off the air: nothing to say"


def test_the_server_hands_the_evidence_to_the_veto():
    from pathlib import Path
    srv = (Path(__file__).resolve().parents[2] / "modules" / "ear" / "crissa_ear" / "server.py").read_text(encoding="utf-8")
    assert "veto_first.decide(gate=gate, dur=dur, emb=emb, evidence=veto_first.evidence_now())" in srv


# ---- the learner ------------------------------------------------------------------------------------------------------
@pytest.fixture
def learn_rig(monkeypatch):
    rows = []
    calls = []

    class L:
        def nobody(self, eid, apply):
            calls.append((eid, apply))
            return {"frames": 9, "counted": False, "would": True, "applied": bool(apply)}
    monkeypatch.setattr(ear_loop._mic_hold, "LEARN", L())
    from crissa_ear import barge
    monkeypatch.setattr(barge, "record", lambda r: rows.append(dict(r)))
    monkeypatch.setenv("EAR_OWN_VERDICT", "1")
    for k in (SW, PL):
        monkeypatch.delenv(k, raising=False)
    return rows, calls, monkeypatch


def _nobody(why):
    return {"ear_facts": {"own": {"class": "NOBODY", "why": why, "text": "I'm in."}}}


def test_report_the_learner_takes_a_class_made_by_two_prints_as_shipped_and_marks_it(learn_rig):
    rows, calls, _mp = learn_rig
    ear_loop._own_learn(_nobody("low_print_and_nearer_the_played_voice"), "e1")
    assert calls == [("e1", True)] and rows[0]["event"] == "own_learn" and rows[0]["by_level"] is False


def test_at_1_the_learner_takes_only_a_class_the_level_made(learn_rig):
    rows, calls, mp = learn_rig
    mp.setenv(SW, "1")
    ear_loop._own_learn(_nobody("low_print_and_nearer_the_played_voice"), "e1")
    assert calls == [("e1", False)] and rows[0]["event"] == "own_learn_would" and rows[0]["by_level"] is False
    ear_loop._own_learn(_nobody("low_print_and_echo_level"), "e2")
    assert calls[-1] == ("e2", True) and rows[-1]["event"] == "own_learn" and rows[-1]["by_level"] is True


def test_at_0_the_learner_row_is_as_shipped(learn_rig):
    rows, calls, mp = learn_rig
    mp.setenv(SW, "0")
    ear_loop._own_learn(_nobody("low_print_and_nearer_the_played_voice"), "e1")
    assert calls == [("e1", True)] and "by_level" not in rows[0]
