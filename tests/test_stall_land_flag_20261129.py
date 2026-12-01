"""THE PLAN AND PLAY REPLIES SAY THE PLAYER CAN LAND (2026-11-29; builder S's house-speak leaves the clip for the pictures
only when the plan carries `land: true`, scripts/house-speak.py `plan.get("land")`). With HOUSE_STALL_LAND on: every plan
reply (plain, repeated "already reserved", and a spoken plan with a stall in it) and every play reply carries land true;
off: no such field (the replies as before)."""
from __future__ import annotations

import pytest

import test_stall_spoken_20261129 as SPK  # noqa: E402  (lib/ on the path)
from test_stall_play_20261129 import ANCHORS, _world  # noqa: F401

libdir = SPK.libdir


@pytest.fixture(autouse=True)
def _dials(monkeypatch):
    for k in ("HOUSE_STALL_MIN_S", "HOUSE_STALL_MAX_S", "HOUSE_STALL_GAP_S", "HOUSE_STALL_RESERVE_S", "HOUSE_STALL_HEARD_S",
              "HOUSE_STALL_PLAY", "HOUSE_STALL_PLAN", "HOUSE_STALL_ANY_LISTEN", "HOUSE_STALL_SPOKEN", "HOUSE_TOOL_WORK_DOWN",
              "HOUSE_STALL_LEARN_LATE", "HOUSE_STALL_LAND"):
        monkeypatch.delenv(k, raising=False)


def test_on_every_plain_plan_and_play_reply_says_land(monkeypatch):
    monkeypatch.setenv("HOUSE_STALL_LAND", "1")
    st, ph, clock, _ = _world()
    first = st.plan(ph, 3.0, ANCHORS)
    again = st.plan(ph, 3.0, ANCHORS)
    assert first["land"] is True and again["land"] is True and again["why"] == "already reserved"
    play = st.play_pick(ph, first["pick"], "", ANCHORS)
    assert play["played"] and play["land"] is True
    st2, ph2, _, _ = _world()
    assert st2.ask(ph2, 3.0, "", ANCHORS)["land"] is True


def test_on_a_spoken_plan_and_play_with_a_stall_say_land_and_one_without_does_not(monkeypatch, libdir):
    monkeypatch.setenv("HOUSE_STALL_LAND", "1")
    sp, st, ph, clock, _ = SPK._world()
    plan = sp.plan(ph, SPK.SEQ, SPK.ANCHORS, lib_dir=libdir)
    again = sp.plan(ph, SPK.SEQ, SPK.ANCHORS, lib_dir=libdir)
    assert plan["land"] is True and again["land"] is True
    assert sp.play(ph, SPK.SEQ, "", SPK.ANCHORS, lib_dir=libdir)["land"] is True
    sp2, _, ph2, _, _ = SPK._world()
    assert "land" not in sp2.plan(ph2, ["notice"], SPK.ANCHORS, lib_dir=libdir)


def test_off_no_reply_carries_land(libdir):
    st, ph, clock, _ = _world()
    plan = st.plan(ph, 3.0, ANCHORS)
    assert "land" not in plan and "land" not in st.play_pick(ph, plan["pick"], "", ANCHORS)
    sp, _, ph2, _, _ = SPK._world()
    assert "land" not in sp.plan(ph2, SPK.SEQ, SPK.ANCHORS, lib_dir=libdir)
