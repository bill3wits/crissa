"""S88 MEND 2 (12-27): the locked words reach the owner's screens in plain, the file is carried by the presence lane's vendor map, and
the switch list says what the switch is. No port, no live presence."""
from __future__ import annotations

import ast
import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for sub in ("lib", "scripts"):
    sys.path.insert(0, str(ROOT / sub))

import crissa_hold_lockout as HL  # noqa: E402

LOCKED = {"ok": False, "held": False, "locked": True, "wait_s": 597, "error": HL.REASON}


def test_the_locked_reason_is_short_and_names_the_account():
    assert len(HL.REASON) < 80
    assert "account" in HL.REASON and "ten minutes" in HL.REASON
    for bad in (" her ", " she "):
        assert bad not in " %s " % HL.REASON.lower()


def test_f4_the_control_panel_note_passes_the_locked_reason_through_whole():
    src = (ROOT / "scripts" / "crissa-panel-server.py").read_text(encoding="utf-8")
    fn = next(n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == "_visit_note")
    ns: dict = {}
    exec(compile(ast.Module([fn], []), "crissa-panel-server.py", "exec"), ns)   # noqa: S102
    assert ns["_visit_note"](LOCKED) == HL.REASON
    long_one = dict(LOCKED, error="x" * 120 + " wait ten minutes")
    assert ns["_visit_note"](long_one) == long_one["error"], "a locked reason of any length is shown whole"
    assert ns["_visit_note"]({"error": "y" * 120}) == "the lamp refused"          # unchanged for anything else


def _server():
    spec = importlib.util.spec_from_file_location("vo_home_server_s88", ROOT / "scripts" / "voiceonly-home-server.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_f4_the_browser_wall_road_returns_the_reason_not_presences_raw_json():
    m = _server()
    out = m.http_error_answer("visit_hold", 403, json.dumps(LOCKED).encode())
    assert out["ok"] is False and out["error"] == HL.REASON and out["status"] == 403
    assert out["result"]["locked"] is True and out["result"]["error"] == HL.REASON
    assert "{" not in out["error"]
    # the page's own toast line (display/voiceonly-home.html holdPw): res.error || j.note || j.error
    assert (out["result"].get("error") or out.get("note") or out["error"]) == HL.REASON


def test_f4_an_error_body_that_is_not_json_keeps_the_old_answer():
    m = _server()
    out = m.http_error_answer("visit_hold", 403, b"Forbidden by guard")
    assert out == {"ok": False, "action": "visit_hold", "status": 403, "error": "Forbidden by guard"}
    out = m.http_error_answer("voice_off", 500, json.dumps({"ok": False, "error": "x"}).encode())
    assert out["ok"] is False and out["error"] == "x"


def test_f4_the_qt_glass_toasts_the_reason_in_plain_words(monkeypatch):
    import house_wall_ascii as wall
    import wall_qt_glass as qt
    import threading
    m = _server()
    out = m.http_error_answer("visit_hold", 403, json.dumps(LOCKED).encode())
    monkeypatch.setattr(wall, "log", lambda msg: None)
    st = type("S", (), {})()
    st.lock = threading.Lock()
    st.house, st.presence = {}, {}
    st.frame_event = threading.Event()
    st.toast_text, st.toast_until = "", 0.0
    qt.Corner()._visit_done(st, out, "secret-pw", held=True)
    assert st.toast_text == HL.REASON


def test_f4_the_menu_fallback_words_say_the_same_thing():
    src = (ROOT / "lib" / "crissa_menu.py").read_text(encoding="utf-8")
    assert "wait ten minutes" in src
    import crissa_menu
    got = crissa_menu.prove_with_password("x", post=lambda path, body: {"ok": False, "locked": True})
    assert got["locked"] is True and got["error"] == HL.REASON


def test_f2_the_presence_lane_vendors_the_file_beside_its_other_lib_files():
    d = json.loads((ROOT / "config" / "crissa-packages.json").read_text())
    P = d.get("packages", d)
    vend = P["crissa-presence"]["vendor"]
    assert vend.get("lib/crissa_hold_lockout.py") == "modules/presence/crissa_presence/crissa_hold_lockout.py"
    assert "crissa_hold_lockout.py" in P["crissa-avatar"]["lib"]
    assert "modules/presence/crissa_presence/hold_lockout.py" in P["crissa-presence"]["files"]


def test_f8_the_switch_list_entry_is_a_plain_switch_not_a_secret():
    d = json.loads((ROOT / "config" / "crissa-switches.json").read_text())
    row = next(r for r in d["switches"] if r["name"] == "CRISSA_PASSWORD_HOLD_LOCKOUT")
    assert row["kind"] != "secret-like" and row["default"] != "(name only)"
    assert row.get("kit_defaults_file") == "report"
    assert "report (shipped)" in row["what"] and len(row["what"]) > 60
    assert "crissa-presence" in row["packages"] and "crissa-avatar" in row["packages"]
