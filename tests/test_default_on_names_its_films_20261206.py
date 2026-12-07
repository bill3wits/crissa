"""K7 (cb 12-06): a default-ON feature whose films the shipped library does not carry must FAIL the tree, not pass the cut. The pause layer
ships ON in config/crissa-wall-defaults.json; the films it plays are named by config/crissa-default-skin.json library.roles (stall, pause_short,
breath), and a film named there with no inventory row in library.stall_rows is no clip to the player. Also, when a library snapshot is named
(DEFAULT_SKIN_LIB, as the cut names it), every film a role names must be there with its six files."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ENV = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text())["env"]
LIB = json.loads((ROOT / "config" / "crissa-default-skin.json").read_text())["library"]
ROLES, ROWS = LIB["roles"], LIB.get("stall_rows", {})
ON = lambda k: str(ENV.get(k, "0")).strip().lower() in ("1", "true", "yes", "on")


def _names(role):
    return list(ROLES.get(role) or [])


def test_breath_clips_on_means_breath_films_are_named_and_carried():
    if ON("HOUSE_RELIEF_VALVE_BREATH_CLIPS"):
        assert len(_names("breath")) == 5, "the breath clips ship ON and roles.breath does not name his five"
        assert [n for n in _names("breath") if n not in ROWS] == [], "a breath film has no inventory row in stall_rows"


def test_the_pause_layer_on_means_the_plain_hold_is_named_and_carried():
    if ON("HOUSE_RELIEF_VALVE"):
        assert _names("pause_short") == ["v2-pause-hold"]
        assert [n for n in _names("pause_short") if n not in ROWS] == []


def test_every_stall_film_a_role_names_has_its_row():
    assert len(_names("stall")) == 8
    assert [n for n in _names("stall") if n not in ROWS] == []
    for n in _names("stall") + _names("pause_short") + _names("breath"):
        r = ROWS[n]
        assert r["file"] == "clip-%s.mp4" % n and r.get("mouth_sidecar") == "clip-%s.mouth.json" % n, n


def test_a_named_library_snapshot_carries_every_film_and_its_sidecars():
    lib = os.environ.get("DEFAULT_SKIN_LIB", "").strip()
    if not lib or not Path(lib).is_dir():
        pytest.skip("no library snapshot named (the cut names it with DEFAULT_SKIN_LIB)")
    names = set(_names("stall") + _names("pause_short") + _names("breath"))
    missing = [("clip-%s.%s" % (n, e)) for n in sorted(names) for e in ("mp4", "head.json", "lipmarks.json", "lips.json", "mouth.json", "tilt.json")
               if not (Path(lib) / ("clip-%s.%s" % (n, e))).exists()]
    assert missing == [], missing
    inv = json.loads((Path(lib) / "inventory.json").read_text())["clips"]
    assert [n for n in names if n not in inv] == [], "a film named by a role has no inventory row in the snapshot"


def test_the_gate_fails_for_a_film_with_no_row(monkeypatch):
    rows = dict(ROWS)
    rows.pop("v2-pause-fist")
    assert [n for n in _names("breath") if n not in rows] == ["v2-pause-fist"]
