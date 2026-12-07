"""PRIORITY: SPEECH | TASKS (his word 06:38: 'throw a switch in menu bar for priority speech/tasks'): one stored setting (the Wall's
dial file, key "priority"), default Speech (the gate holds lane `other`), Tasks = the gate off for the team. The gate reads it at each
request and each poll. The menu's row writes the one setting. No card, no sleeping."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
_spec = importlib.util.spec_from_file_location("face_first_gate", ROOT / "lib" / "face_first_gate.py")
G = importlib.util.module_from_spec(_spec)
sys.modules["face_first_gate"] = G
_spec.loader.exec_module(G)

ON_AIR = {"on_air": True, "in_pause": False}


@pytest.fixture
def prefs(tmp_path, monkeypatch):
    p = tmp_path / "house-wall-ascii.prefs.json"
    monkeypatch.setenv("HOUSE_FACE_FIRST_PRIORITY_FILE", str(p))
    monkeypatch.setenv("CRISSA_MENU_V2", "1")
    return p


def _gate(flip=None):
    box = {"t": 1000.0, "lines": []}
    def sleep(s):
        box["t"] += s
        if flip:
            flip(box["t"] - 1000.0)
    g = G.Gate(state_fn=lambda: ON_AIR, clock=lambda: box["t"], sleep=sleep, log=box["lines"].append, poll_s=0.5, enabled=True,
               max_wait_s=120.0)
    return g, box


def test_default_is_speech_with_no_file_or_a_bad_one(prefs):
    assert G.priority_now() == "speech"
    prefs.write_text("{not json")
    assert G.priority_now() == "speech"
    prefs.write_text(json.dumps({"priority": "whatever"}))
    assert G.priority_now() == "speech"


def test_speech_holds_the_team_while_the_exchange_is_on(prefs):
    g, box = _gate()
    a = g.admit(lane="other", label="t")
    assert a.outcome == "cap" and a.held_s >= 120.0                       # held to the cap (state never lets it in)


def test_tasks_never_holds_the_team(prefs):
    prefs.write_text(json.dumps({"priority": "tasks"}))
    g, box = _gate()
    a = g.admit(lane="other", label="t")
    assert a.outcome == "passed" and a.held_s == 0.0 and not box["lines"]


def test_a_flip_to_tasks_releases_a_held_request_at_once(prefs):
    def flip(t):
        if t >= 3.0:
            prefs.write_text(json.dumps({"priority": "tasks"}))
    g, box = _gate(flip)
    a = g.admit(lane="other", label="t")
    assert a.outcome == "released" and 2.5 <= a.held_s <= 4.0
    assert any('"outcome": "tasks"' in l for l in box["lines"])


def test_a_flip_back_holds_the_next_request(prefs):
    prefs.write_text(json.dumps({"priority": "tasks"}))
    g, _ = _gate()
    assert g.admit(lane="other", label="t").outcome == "passed"
    prefs.write_text(json.dumps({"priority": "speech"}))
    g2, _ = _gate()
    assert g2.admit(lane="other", label="t").outcome == "cap"


def test_her_own_turns_are_never_held_either_way(prefs):
    g, _ = _gate()
    assert g.admit(lane="her").outcome == "her"


def test_the_menu_row_writes_the_one_setting(prefs):
    import crissa_menu_v2 as M
    assert M.view(home=prefs.parent)["priority"] == "speech"
    r = M.act("priority", {"value": "tasks"}, home=prefs.parent)
    assert r["ok"] and json.loads(prefs.read_text())["priority"] == "tasks" and G.priority_now() == "tasks"
    assert M.view(home=prefs.parent)["priority"] == "tasks"
    assert M.act("priority", {"value": "speech"}, home=prefs.parent)["ok"] and G.priority_now() == "speech"


def test_the_menu_row_refuses_anything_else(prefs):
    import crissa_menu_v2 as M
    r = M.act("priority", {"value": "both"}, home=prefs.parent)
    assert r["ok"] is False and not prefs.exists()


def test_the_player_routes_the_priority_action(prefs):
    import crissa_menu_v2 as M
    assert "priority" in M.ACTIONS


def test_the_glass_route_and_the_gate_agree_on_the_path_under_a_kit_home(tmp_path, monkeypatch):
    """ONE WRITER, ONE FILE: the player's route (crissa_menu_v2) writes the file; the gate reads the same file. No override."""
    monkeypatch.delenv("HOUSE_FACE_FIRST_PRIORITY_FILE", raising=False)
    monkeypatch.delenv("HOUSE_WALL_PREFS", raising=False)
    monkeypatch.setenv("CRISSA_HOME", str(tmp_path))
    monkeypatch.setenv("CRISSA_MENU_V2", "1")
    import importlib
    import crissa_home
    importlib.reload(crissa_home)
    try:
        import house_wall_prefs
        importlib.reload(house_wall_prefs)
    except ImportError:
        pass
    import crissa_menu_v2 as M
    assert Path(G.priority_path()) == M.prefs_path() == tmp_path / "house-wall-ascii.prefs.json"
    assert M.act("priority", {"value": "tasks"})["ok"]
    assert G.priority_now() == "tasks"


def test_the_standalone_forwarder_resolves_the_same_default(tmp_path, monkeypatch):
    monkeypatch.delenv("HOUSE_FACE_FIRST_PRIORITY_FILE", raising=False)
    monkeypatch.delenv("HOUSE_WALL_PREFS", raising=False)
    monkeypatch.setenv("CRISSA_HOME", str(tmp_path))
    monkeypatch.setitem(sys.modules, "house_wall_prefs", None)          # not importable: the rule by hand
    assert G.priority_path() == str(tmp_path / "house-wall-ascii.prefs.json")


def test_no_popup_the_flip_answers_with_no_note_and_the_hover_has_the_words(prefs):
    import crissa_menu_v2 as M
    r = M.act("priority", {"value": "tasks"}, home=prefs.parent)
    assert r["ok"] and "note" not in r
    zw = (ROOT / "display" / "crissa-wall.html").read_text()
    assert M.PRIORITY_NOTE["speech"].lower().replace("t", "t", 1)[:20] in zw.lower()
    assert "tasks never wait. the agent may pause to stay drawn, then use the laptop look." in zw.lower()


def test_the_ceiling_slider_exists_only_in_the_tasks_position(prefs):
    import crissa_menu_v2 as M
    assert "pause_share" not in M.view(home=prefs.parent)                                  # Speech: no slider
    assert M.act("priority", {"value": "tasks"}, home=prefs.parent)["ok"]
    v = M.view(home=prefs.parent)
    assert v["pause_share"] == 40 and v["pause_share_range"] == {"min": 30, "max": 100, "step": 10}
    assert "pause_share" in M.ACTIONS
    assert M.act("pause_share", {"value": 70}, home=prefs.parent)["ok"] and json.loads(prefs.read_text())["pause_share_pct"] == 70
    assert M.view(home=prefs.parent)["pause_share"] == 70
    assert M.act("pause_share", {"value": 250}, home=prefs.parent)["ok"] and json.loads(prefs.read_text())["pause_share_pct"] == 100
    assert M.act("pause_share", {"value": 0}, home=prefs.parent)["ok"] and json.loads(prefs.read_text())["pause_share_pct"] == 30
    assert M.act("pause_share", {"value": 57}, home=prefs.parent)["ok"] and json.loads(prefs.read_text())["pause_share_pct"] == 50
    assert M.act("pause_share", {"value": "x"}, home=prefs.parent)["ok"] is False
    assert "note" not in M.act("pause_share", {"value": 60}, home=prefs.parent)
    M.act("priority", {"value": "speech"}, home=prefs.parent)
    assert "pause_share" not in M.view(home=prefs.parent)                                  # back in Speech: gone, the value is kept but ignored


def test_the_ceiling_slider_row_is_on_the_browser_wall_page_only_in_tasks_without_her():
    html = (ROOT / "display" / "crissa-wall.html").read_text(encoding="utf-8")
    i = html.index('id: "pause_share"'); row = html[i - 160:i + 700]
    assert 'r.priority === "tasks"' in row and "How much pausing before the laptop look." in row and " her " not in row.lower()
    assert "Tasks never wait. The agent may pause to stay drawn, then use the laptop look." in html
