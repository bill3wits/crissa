"""HOUSE_STALL_WHOLE (2026-12-04, his water-sip pause film): a stall clip whose inventory row says "whole": true is left
only at its end. {op: land} during it answers the clip's natural end and arms no lander; a clip without the flag lands as
before; HOUSE_STALL_WHOLE=0 is today's behaviour. house-speak's lateness learning skips a whole answer."""
from __future__ import annotations

import pytest

from test_stall_land_early_20261129 import _frame_aware, _sim  # noqa: F401
from test_stall_play_20261129 import ANCHORS, FADE, PLATE, STALLS, _world

import tool_work_down as T  # noqa: E402


@pytest.fixture(autouse=True)
def _dials(monkeypatch):
    for k in ("HOUSE_STALL_MIN_S", "HOUSE_STALL_MAX_S", "HOUSE_STALL_GAP_S", "HOUSE_STALL_PLAY", "HOUSE_STALL_WHOLE",
              "HOUSE_STALL_LEARN_LATE", "HOUSE_STALL_ANY_LISTEN", "HOUSE_STALL_LAND"):
        monkeypatch.delenv(k, raising=False)


def _on(whole, into=1.5):
    st, ph, clock, _ = _world()
    _frame_aware(ph)
    g = ph.seq.graph
    for k in STALLS:
        g.clips[k] = dict(g.clips[k], **({"whole": True} if whole else {}))
    assert st.ask(ph, 4.0, "r1-p2", ANCHORS).get("played")
    _sim(st, ph, clock, into)
    return st, ph, clock


def test_a_whole_clip_midway_answers_its_end_and_arms_no_lander():
    st, ph, clock = _on(True)
    end = st.lands_at
    out = st.land(ph, 48, clock.t + 0.7, "r1-p2", ANCHORS)
    assert out["ok"] and out["whole"] is True and out["lands_at"] == round(end, 3)
    assert st.lander is None and st.key in STALLS
    assert out["from"] in STALLS and out["clip_played_s"] is not None


def test_a_whole_clip_then_runs_to_its_end_and_lands_on_the_plate():
    st, ph, clock = _on(True)
    end = st.lands_at
    st.land(ph, 48, clock.t + 0.7, "", ANCHORS)
    _sim(st, ph, clock, end - clock.t + 1.5)
    assert ph.key == PLATE and st.key is None


def test_a_clip_without_the_flag_lands_as_before():
    st, ph, clock = _on(False)
    out = st.land(ph, 48, clock.t + 0.7, "r1-p2", ANCHORS)
    assert out["ok"] and "whole" not in out and st.lander is not None
    assert out["lands_at"] < st.lands_at + 1.0 and out["lands_at"] <= clock.t + 0.8


@pytest.mark.parametrize("v", ["0", "off", "false"])
def test_the_kill_switch_makes_a_whole_clip_land_as_before(monkeypatch, v):
    st, ph, clock = _on(True)
    monkeypatch.setenv("HOUSE_STALL_WHOLE", v)           # read at call time
    out = st.land(ph, 48, clock.t + 0.7, "", ANCHORS)
    assert out["ok"] and "whole" not in out and st.lander is not None


def test_the_switch_reader():
    assert T.stall_whole_on({}) and not T.stall_whole_on({"HOUSE_STALL_WHOLE": "0"})


def test_house_speak_does_not_learn_lateness_from_a_whole_answer():
    src = open(__import__("pathlib").Path(__file__).resolve().parents[1] / "scripts" / "house-speak.py", encoding="utf-8").read()
    assert 'd.get("ok") is False or d.get("whole")' in src
