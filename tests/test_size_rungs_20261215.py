"""b29 (12-15, the defence ladder step 2): the size rungs' arithmetic, under his Wall's settings. Pure functions; no card."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

import size_rungs as SR

ROOT = Path(__file__).resolve().parents[1]
WALL = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text())["env"]


def _env(**over):
    e = {k: v for k, v in WALL.items() if k.startswith("HOUSE_FLASHHEAD_SIZE")}
    e["HOUSE_FLASHHEAD_SIZE_RUNGS"] = "1"
    e["HOUSE_FLASHHEAD_SIZE_TURN"] = "report"          # (12-18) the ladder alone; SIZE BY TURN ships ON since the fold (its own test file)
    e.update(over)
    return e


def test_the_switch_ships_off_and_the_rungs_are_the_menus_sizes_under_the_top():
    assert SR.rungs(512, {}) == [512]                                  # off = the top alone
    assert SR.rungs(512, _env()) == [512, 448]                         # his Wall (12-18 his ruling: the floor is 448)
    assert SR.rungs(448, _env()) == [448]                              # the kit: no rung under Med
    assert SR.rungs(512, _env(HOUSE_FLASHHEAD_SIZE_FLOOR="384")) == [512, 448, 384]    # the 12-16 ladder
    assert SR.rungs(384, _env()) == [384]                              # at Low no rung
    assert SR.rungs(512, _env(HOUSE_FLASHHEAD_SIZE_RUNG_LIST="448")) == [512, 448]


def test_one_list_with_the_menu_so_they_cannot_drift():
    import re
    wall = (ROOT / "lib" / "wall_qt_menu_v2.py").read_text()
    m = re.search(r"^FACE_SIZES = (\(.*\))$", wall, re.M)
    assert eval(m.group(1)) == SR.FACE_SIZES
    v2 = (ROOT / "lib" / "crissa_menu_v2.py").read_text()
    m = re.search(r"^FACE_SIZES = (\(.*\))", v2, re.M)
    assert eval(m.group(1)) == tuple(sz for _k, _n, sz in SR.FACE_SIZES)


def test_the_words_are_the_menus():
    assert [SR.name_of(x) for x in (512, 448, 384)] == ["High", "Med", "Low"]


def test_lost_on_light_needs_two_light_chunks_over_real_time():
    assert SR.lost_on_light([("small", 1.3), ("small", 1.25)], 1.12) is True
    assert SR.lost_on_light([("small", 1.3)], 1.12) is False
    assert SR.lost_on_light([("full", 1.9), ("full", 1.8)], 1.12) is False
    assert SR.lost_on_light([("small", 0.6), ("small", 0.62), ("small", 0.6)], 1.12) is False


def _lad(**over):
    return SR.Ladder([512, 448, 384], _env(**over))


def test_down_again_at_the_piece_after_next_if_the_rung_still_loses_then_up_after_keeping_up():
    L = _lad()
    assert L.choose(100.0)["size"] == 512
    d = L.choose(110.0, lost=True)
    assert d["size"] == 448 and d["label"] == "Med" and d["changed"]
    assert L.choose(115.0, lost=True)["size"] == 448                   # the piece at 448 has not been drawn yet: no evidence of it
    d = L.choose(120.0, lost=True)                                      # the piece at 448 lost on the light decoder too
    assert d["size"] == 384 and d["label"] == "Low"
    assert L.choose(125.0, lost=True)["size"] == 384 and L.choose(130.0, lost=True)["size"] == 384     # the floor
    assert L.choose(160.0)["size"] == 384
    assert L.choose(240.0)["size"] == 448 and L.choose(250.0)["size"] == 448
    assert [r["to"] for r in L.rows][:2] == [448, 384]


def test_a_busy_brain_steps_down_at_the_next_start_one_rung():
    L = _lad()
    assert L.choose(100.0, brain_busy=True)["size"] == 448
    assert L.choose(101.0, brain_busy=False)["size"] == 448


def test_a_long_first_piece_in_the_pose_opens_one_rung_under_the_top_then_the_ladder_is_its_own_again():
    L = _lad()
    d = L.choose(100.0, pose_long_first=True)
    assert d["size"] == 448 and d["opened_low"] and L.idx == 0
    assert L.choose(120.0)["size"] == 512 and L.rows == []


def test_no_rungs_changes_nothing():
    L = SR.Ladder([384], _env())
    assert L.choose(1.0, lost=True, brain_busy=True, pose_long_first=True)["size"] == 384


@pytest.fixture(autouse=True)
def _size_turn_report(monkeypatch):
    """(12-18) these rows are the ladder's own rule; since the no-gap fold SIZE BY TURN ships ON (its rows: test_size_by_turn_*),
    so they pin it to report to keep reading the ladder alone."""
    monkeypatch.setenv("HOUSE_FLASHHEAD_SIZE_TURN", "report")
