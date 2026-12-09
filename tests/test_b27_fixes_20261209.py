"""Regression tests for Build 27 bug fixes & live catches (2026-12-09).

Covers:
- face_first_gate.py standalone import (no lib/ on sys.path) never silently fails open on crissa_ports
- Item #1: lib/tool_work_down.py HOUSE_TOOL_WORK_DOWN_AT_SEAM / _seam_pass / _seam_drop
- Item #15: lib/tool_work_down.py clock_for honors held; ear_bridge READ_GLANCE_S=0 default + reading_view 'down';
            house-speak.py HOUSE_SPEAK_VOICE_OVER disables MOUTH_AIR and prime_flashhead_lead
- Item #11: display/crissa-init.html tapSent / clockSync / S.gen stale poll guard; lib/crissa_init.py atomic marks+now put
- Item #25: lib/wall_qt_menu.py _nav_n / _late guard prevents late worker responses from overwriting a newly opened page
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]


def test_face_first_gate_standalone_load_resolves_player_state_url(monkeypatch):
    """Loading face_first_gate.py via spec_from_file_location without lib/ on sys.path
    (as face-first-forwarder.py and LOAD-DIAL do) must still resolve crissa_ports instead of failing open."""
    lib_dir = str(ROOT / "lib")
    monkeypatch.setattr(sys, "path", [p for p in sys.path if p != lib_dir])
    monkeypatch.delitem(sys.modules, "crissa_ports", raising=False)
    monkeypatch.delitem(sys.modules, "face_first_gate_isolated", raising=False)
    spec = importlib.util.spec_from_file_location("face_first_gate_isolated", ROOT / "lib" / "face_first_gate.py")
    mod = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "face_first_gate_isolated", mod)
    spec.loader.exec_module(mod)
    url = mod.default_state_url()
    assert url.startswith("http://127.0.0.1:") and url.endswith("/v1/state"), url


def test_item01_down_at_seam_switch_and_drop(monkeypatch):
    sys.path.insert(0, str(ROOT / "lib"))
    import tool_work_down as tw
    monkeypatch.delenv("HOUSE_TOOL_WORK_DOWN_AT_SEAM", raising=False)
    assert tw.down_at_seam() == ""
    assert tw.down_at_seam({"HOUSE_TOOL_WORK_DOWN_AT_SEAM": "hold"}) == "hold"
    assert tw.down_at_seam({"HOUSE_TOOL_WORK_DOWN_AT_SEAM": "1"}) == "all"
    # _seam_drop clears pending seam state cleanly
    ctrl = tw.ToolWork(note=lambda *a, **k: None)
    ctrl.seam = {"film": "v2-work-a", "left": "v2-listen-screen", "id": None, "seq": None, "i": 10, "at": 100.0, "cap": 105.0}
    ctrl._seam_drop("cancelled")
    assert ctrl.seam is None and "cancelled" in ctrl.last


def test_item15_clock_for_honors_held_and_voice_over_defaults(monkeypatch):
    sys.path.insert(0, str(ROOT / "lib"))
    import tool_work_down as tw
    ctrl = tw.ToolWork(note=lambda *a, **k: None)
    ctrl.held = True
    ctrl.film = "v2-work-a"
    ctrl.land = None
    # Held: clock_for must return None and NOT pull her up or clear film/held
    assert ctrl.clock_for(SimpleNamespace(), lambda k: None) is None
    assert ctrl.held is True and ctrl.film == "v2-work-a"

    sys.path.insert(0, str(ROOT / "modules" / "ear"))
    from crissa_bridge import ear_bridge as eb
    assert "down" in eb.READING_VIEWS
    assert eb.reading_view({"EAR_BRIDGE_READING_VIEW": "down"}) == "down"
    assert eb.READ_GLANCE_S == 0.0

    # house-speak.py VOICE_OVER switch disables MOUTH_AIR and skips flashhead lead
    monkeypatch.setenv("HOUSE_SPEAK_VOICE_OVER", "1")
    spec = importlib.util.spec_from_file_location("house_speak_vo_test", ROOT / "scripts" / "house-speak.py")
    hs = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hs)
    assert hs.VOICE_OVER is True and hs.MOUTH_AIR is False
    assert hs.prime_flashhead_lead() == 0.0


def test_item11_init_page_tap_queue_and_atomic_mark_put():
    html = (ROOT / "display" / "crissa-init.html").read_text(encoding="utf-8")
    for tok in ("function tapSent(", "function clockSync(", "S.gen = (S.gen || 0) + 1", "gen !== (S.gen || 0)"):
        assert tok in html, tok
    init_py = (ROOT / "lib" / "crissa_init.py").read_text(encoding="utf-8")
    assert 'io.put(marks=marks, changed=changed, error="", **({"now": nxt} if moved else {}))' in init_py


def test_item25_qt_menu_late_answer_does_not_overwrite_new_page():
    sys.path.insert(0, str(ROOT / "lib"))
    import wall_qt_menu as qm
    logs, shown = [], []
    m = object.__new__(qm.MenuHost)
    m.open = True
    m.page = "help"
    m._late = True
    m.log = logs.append
    m._show_note = lambda title, lines: shown.append((title, lines))
    m._say = None
    m._deliver("Render", ["Opening that page."])
    assert shown == [] and any("late: not drawn over page" in s for s in logs)
