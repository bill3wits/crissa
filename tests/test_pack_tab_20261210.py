"""C6 step 3: the pack's tab shows the decision's line and a Check again key; the server's two actions.
Check again starts nothing. No chooser between the two ways."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import crissa_krew_button as kb  # noqa: E402
import crissa_panel_v2 as v2  # noqa: E402

CFG = json.loads((ROOT / "config" / "crissa-panel-v2.json").read_text())
BS = {"state": "ops_chain", "line": "Using Ops. Crew is not loaded.", "primary": "ops", "backup": "", "using": "ops"}
DEC = {"id": "krew", "name": "Krew", "take": "shared", "why": "There is not room on the card for a second brain."}
KREW = {"id": "krew", "name": "Krew", "version": "1", "tiles": 2, "tools": [], "documents": False, "source": [],
        "board": {"unit": "krew-dashboard.service", "url": "http://127.0.0.1:9129/"}}
NOBRAIN = dict(KREW, id="plain", name="Plain")


def _krew_tab(**kw):
    out = v2.view(CFG, [], brain_state=BS, **kw)
    return [t for t in out["tabs"] if t["id"] == "krew"][0]


def test_the_tab_carries_the_decision_under_its_brain_words():
    t = _krew_tab(pack_decision=DEC)
    assert t["brain"]["decision"] == {"id": "krew", "name": "Krew", "take": "shared", "why": DEC["why"]}
    assert t["brain"]["line"] == BS["line"]


def test_no_decision_no_key_and_no_chooser_in_the_data():
    t = _krew_tab()
    assert "decision" not in t["brain"]
    assert "choose" not in json.dumps(t["brain"]).lower()


def test_decision_view_reads_the_first_plugin_with_a_brain_and_starts_nothing(tmp_path):
    readers = {"card": lambda: {"read": True, "free": int(10e9)}, "nvidia": lambda: True,
               "probe": lambda u, timeout=0.6: "ops" in u, "drawn_head": lambda: 0.0, "model_need": lambda: 22.0,
               "urls": ("http://own/v1", "http://ops/v1")}
    got = kb.pack_decision_view([NOBRAIN, KREW], tmp_path, **readers)
    assert got["id"] == "krew" and got["name"] == "Krew" and got["take"] == "shared"
    assert kb.pack_decision_view([NOBRAIN], tmp_path, **readers) is None
    assert kb.pack_decision_view([], tmp_path, **readers) is None


def test_check_again_runs_decide_and_starts_nothing(tmp_path, monkeypatch):
    ran = []
    monkeypatch.setattr(kb, "_run_systemctl", lambda argv: ran.append(argv) or (True, ""))
    monkeypatch.setattr(kb, "_start", lambda u: ran.append(u) or (True, ""))
    readers = {"card": lambda: {"read": True, "free": int(60e9)}, "nvidia": lambda: True,
               "probe": lambda u, timeout=0.6: False, "drawn_head": lambda: 0.0, "model_need": lambda: 22.0,
               "urls": ("http://own/v1", "http://ops/v1")}
    code, out = kb.panel_check({"id": "krew"}, tmp_path, readers=readers)
    assert code == 200 and out["take"] == "own" and out["start"] is True and ran == []


def test_the_panel_action_passes_the_allowance_and_only_there(tmp_path, monkeypatch):
    seen = {}
    monkeypatch.setattr(kb, "press", lambda **kw: seen.update(kw) or {"ok": True, "line": "x"})
    code, out = kb.panel_press({"id": "krew"}, tmp_path)
    assert code == 200 and seen["may_start_brain"] is True and seen["plugin"] == "krew"


def test_a_press_for_an_id_with_no_brain_is_refused(tmp_path):
    code, out = kb.panel_press({"id": "nobody"}, tmp_path)
    assert code == 404 and out["ok"] is False


def test_the_page_has_the_two_keys_and_no_chooser():
    js = (ROOT / "display" / "crissa-panel-v2.js").read_text(encoding="utf-8")
    assert "/v1/pack-press" in js and "/v1/pack-check" in js and "Check again" in js
    assert "data-pack-decision" in js
    srv = (ROOT / "scripts" / "crissa-panel-server.py").read_text(encoding="utf-8")
    assert "/v1/pack-press" in srv and "/v1/pack-check" in srv
