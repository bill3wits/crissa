"""Build 26 WALL PARITY (share WALL-PARITY-20261205-build-26-draft.md): the rows his eye passed become the kit's
defaults, read off his running units 12-05 09:4x: P1 the glass menu V2 ("looks great"), P2 Control Panel V2 (rounds
passed 06:xx), P4 her page beside the glass with no letter painted, P6 the tiles level, P7 the work plate (P4 / P6 / P7
"confirmed by him", fault page 06:55)."""
import json
from pathlib import Path

D = json.loads((Path(__file__).resolve().parents[1] / "config" / "crissa-wall-defaults.json").read_text())
WANT = {"HOUSE_WALL_QT_MENU_V2": "1", "CRISSA_PANEL_V2": "1", "HOUSE_WALL_PLAYER_CARD": "1",
        "HOUSE_WALL_LETTER_PAINT": "0", "HOUSE_MOUTH_TURN_CHORD_DEG": "-0.08", "HOUSE_TOOL_WORK_PLATE": "v2-listen-screen",
        "CRISSA_LIPSYNC_GLASS_FOLLOW": "0"}


def test_his_passed_rows_are_the_defaults():
    assert {k: D["env"].get(k) for k in WANT} == WANT


def test_each_has_its_why():
    assert all(k in D["why"] and ("P" in D["why"][k] or "Parity" in D["why"][k]) for k in WANT)
