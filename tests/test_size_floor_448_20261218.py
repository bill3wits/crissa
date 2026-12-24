"""12-18 18:0x, HIS RULING after the 17:57 reading ('We fallback to 440 then run some time grabbacks renders. last resort tiles ... never ever flashface
like that'): the drawn head's size rungs stop at 448 (the menu's Med; his '440'). Below the floor the next rung is the voice held at a sentence end while a
time-buying clip plays (the relief valve), then tiles. HOUSE_FLASHHEAD_SIZE_FLOOR, code default 448; 384 = the 12-16 ladder (512 -> 448 -> 384). Pure; no card."""
from __future__ import annotations

import json
from pathlib import Path

import size_rungs as SR

ROOT = Path(__file__).resolve().parents[1]
WALL = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text())["env"]


def _env(**over):
    e = {k: v for k, v in WALL.items() if k.startswith("HOUSE_FLASHHEAD_SIZE")}
    e["HOUSE_FLASHHEAD_SIZE_RUNGS"] = "1"
    e.update(over)
    return e


def test_his_wall_steps_512_to_448_and_never_lower():
    assert SR.rungs(512, _env()) == [512, 448]
    assert SR.rungs(512, {"HOUSE_FLASHHEAD_SIZE_RUNGS": "1"}) == [512, 448]          # the code default is the floor too (no gap)


def test_a_kit_at_448_has_no_lower_rung_and_a_kit_at_low_keeps_its_own_size():
    assert SR.rungs(448, _env()) == [448]
    assert SR.rungs(384, _env()) == [384]                                           # the menu's own Low is not refused: it is the top, not a rung


def test_the_floor_dial_384_is_the_old_ladder():
    assert SR.rungs(512, _env(HOUSE_FLASHHEAD_SIZE_FLOOR="384")) == [512, 448, 384]
    assert SR.floor_px({}) == 448 and SR.floor_px({"HOUSE_FLASHHEAD_SIZE_FLOOR": "nonsense"}) == 448


def test_a_piece_that_lost_at_448_stays_at_448_on_the_turn_ladder():
    L = SR.Ladder(SR.rungs(512, _env()), _env(HOUSE_FLASHHEAD_SIZE_TURN="1"))
    assert L.choose(100.0, brain_busy=True)["size"] == 448                          # a tool turn: one rung down
    for t in (110.0, 120.0, 130.0, 140.0):
        assert L.choose(t, lost=True)["size"] == 448                                # lost again on the light decoder: the 17:57:20 step to 384 is gone


def test_the_floor_ships_in_the_wall_defaults():
    assert str(WALL.get("HOUSE_FLASHHEAD_SIZE_FLOOR")) == "448"
