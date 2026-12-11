"""build26 fold4 (cb 12-06): the pause layer lands. Rulings as tests: (a) WORTH under the loaded decision, (e) the forwarder is never started by an
install, the face-first gate never holds her own lane or her tool rounds under either priority (the gate's own files hold the rows; this file
holds the install half)."""
from __future__ import annotations

import itertools
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import relief_valve as rv  # noqa: E402


def _decide(worth, loaded, bank, rho, piece, known, monkeypatch):
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_WORTH", worth)
    text = ("word " * int(piece * 3)).strip() + ". Next sentence here."
    pts = rv.points_for(text, text, known=known)
    d = rv.decide(pts["points"], bank, rho, known=known and pts["located"], para_s=pts["para_s"], cap_bank_s=10.0, piece_s=piece, loaded=loaded)
    return {k: d.get(k) for k in ("act", "hold_s", "rule")}


@pytest.fixture
def layer(monkeypatch):
    for k, v in {"HOUSE_RELIEF_VALVE": "1", "HOUSE_RELIEF_VALVE_TRIGGER": "1", "HOUSE_RELIEF_VALVE_TRIGGER_OPEN": "1",
                 "HOUSE_RELIEF_VALVE_SHARE": "0.40", "HOUSE_RELIEF_VALVE_LOAD_GAP_S": "0.77", "HOUSE_RELIEF_VALVE_MAX_S": "16"}.items():
        monkeypatch.setenv(k, v)


GRID = list(itertools.product([0, 1.5, 3, 5, 8], [1.05, 1.28, 1.4, 2.0], [3, 9, 20, 40], [True, False]))


def test_worth_changes_no_loaded_decision(layer, monkeypatch):
    """(cb's ruling a) under load (the trigger's and the load rule's roads) the decisions are identical with WORTH 0 and 1: 160 cases."""
    bad = [c for c in GRID if _decide("0", True, c[0], c[1], c[2], c[3], monkeypatch) != _decide("1", True, c[0], c[1], c[2], c[3], monkeypatch)]
    assert bad == [], bad[:3]


def test_worth_still_gates_the_quiet_pause_so_it_ships_as_his_wall_has_it(layer, monkeypatch):
    """The quiet (not loaded) road is where WORTH acts: 74 of 160 grid cases differ (a quiet hold the worth rule turns to tiles). So WORTH ships ON
    as his Wall runs it (code default on) and is listed for removal after 26; this test fails the day it stops being true, to say so."""
    diff = [c for c in GRID if _decide("0", False, c[0], c[1], c[2], c[3], monkeypatch) != _decide("1", False, c[0], c[1], c[2], c[3], monkeypatch)]
    assert len(diff) > 0
    assert rv.worth_on({}) is True


def test_only_the_stack_starts_the_face_first_forwarder_and_only_with_a_pack_installed():
    """CHANGED ON PURPOSE in build 28 (R5): the forwarder ships and the kit's stack starts it, but ONLY through lib/crissa_forwarder.py
    (which starts nothing itself: it hands the launcher a child row, and only while an add-on pack that names its address is installed).
    No install script, unit file, drop-in or shell script names it; scripts/crissa.py asks lib/crissa_forwarder and never names the script."""
    out = subprocess.run(["git", "-C", str(ROOT), "grep", "-l", "face-first-forwarder"], capture_output=True, text=True).stdout.split()
    started = [f for f in out if any(t in f.lower() for t in ("install", "launcher", ".service", ".conf", ".sh", "setup", "systemd"))
               and not f.startswith("tests/") and not f.startswith("docs/") and not f.startswith("config/")]
    assert started == [], started
    assert "face-first-forwarder" not in (ROOT / "scripts" / "crissa.py").read_text(encoding="utf-8")
    assert "crissa_forwarder.child(" in (ROOT / "scripts" / "crissa.py").read_text(encoding="utf-8")
    assert "wanted(" in (ROOT / "lib" / "crissa_forwarder.py").read_text(encoding="utf-8")


def test_the_shipped_defaults_do_not_carry_his_machine_paths_or_dark_switches():
    import json
    env = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text())["env"]
    for k in ("HOUSE_FACE_FIRST_PRIORITY_FILE", "HOUSE_FLASHHEAD_BUSY_URL",
              "HOUSE_RELIEF_VALVE_BREATH_NEAREST", "HOUSE_RELIEF_VALVE_BREATH_SLACK_S", "EAR_BRIDGE_LOG_PIECE_ENDS"):
        assert k not in env or env[k] in ("0", ""), k
    assert not [v for v in env.values() if "/home/" in str(v) or ":8000" in str(v)]
