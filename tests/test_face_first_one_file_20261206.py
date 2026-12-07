"""fold4 P2 (cb 12-06): Priority has ONE file for every end. The kit's menu route and the gate write / read the state home's prefs file; the Qt glass row
(lib/wall_qt_menu_v2.py, ported from his Wall's patch) uses the gate's own path; and house_wall_prefs.save() carries the two face-first keys through,
or the next Display step would reset Priority to Speech (failing before this fix: _clip keeps only the dials)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import house_wall_prefs as hwp  # noqa: E402
import face_first_gate as gate  # noqa: E402


@pytest.fixture
def prefs(tmp_path, monkeypatch):
    p = tmp_path / "house-wall-ascii.prefs.json"
    monkeypatch.setattr(hwp, "PATH", p)
    monkeypatch.delenv("HOUSE_FACE_FIRST_PRIORITY_FILE", raising=False)
    return p


def test_a_display_step_does_not_reset_priority(prefs):
    prefs.write_text(json.dumps({"density": 1.0, "priority": "tasks", "pause_share_pct": 70}))
    hwp.save(hwp.load())
    raw = json.loads(prefs.read_text())
    assert raw["priority"] == "tasks" and raw["pause_share_pct"] == 70
    hwp.nudge("brightness", 0.1)
    raw = json.loads(prefs.read_text())
    assert raw["priority"] == "tasks" and raw["pause_share_pct"] == 70 and gate.priority_now() == "tasks"


def test_no_file_or_no_keys_changes_nothing(prefs):
    hwp.save(hwp.load())
    assert "priority" not in json.loads(prefs.read_text())


def test_the_glass_row_and_the_gate_use_one_path(prefs):
    menu = pytest.importorskip("wall_qt_menu_v2")
    assert str(menu.ff_priority_path()) == gate.priority_path() == str(prefs)
    menu.ff_write("priority", "tasks")
    assert gate.priority_now() == "tasks"
    hwp.save(hwp.load())                                      # a dial step after the glass row
    assert gate.priority_now() == "tasks" and menu.ff_read()["priority"] == "tasks"
    menu.ff_write("pause_share_pct", 60)
    assert menu.ff_read()["pause_share_pct"] == 60 and json.loads(prefs.read_text())["priority"] == "tasks"


def test_the_env_override_still_wins(prefs, tmp_path, monkeypatch):
    menu = pytest.importorskip("wall_qt_menu_v2")
    other = tmp_path / "x.json"
    monkeypatch.setenv("HOUSE_FACE_FIRST_PRIORITY_FILE", str(other))
    assert str(menu.ff_priority_path()) == str(other) == gate.priority_path()
