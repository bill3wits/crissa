"""The Office gate must be armable on an install that has local tools (12-14): the tools pack's LOCAL settings may carry `tool_permissions`
({tool name: a permissions block}); manifests first, the map only for names no manifest speaks for; `office` is derived, never typed; a
local entry never loosens a shipped manifest. The helper scripts/tools-gate-undeclared.py lists the gap. No bridge process, no network."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "modules" / "tools"))
import tool_gate as G  # noqa: E402

CREATIVE = {"reads_local": False, "writes_local": True, "writes_confined": True, "calls_out": False, "calls_local_service": True, "shows": True, "spends": False}


def test_a_local_entry_declares_a_tool_no_manifest_speaks_for():
    base = {"read_document": {"x": 1}}
    out = G.merge_local(base, {"creative": CREATIVE})
    assert out["creative"]["office"] == "allowed" and G.valid(out["creative"]) == ""
    assert out["read_document"] == {"x": 1}


def test_office_is_derived_never_typed():
    typed = dict(CREATIVE, office="refused")                    # a typed value is ignored: the derived one is written
    assert G.merge_local({}, {"creative": typed})["creative"]["office"] == "allowed"
    out = G.merge_local({}, {"outside": dict(CREATIVE, calls_out=True, office="allowed")})
    assert out["outside"]["office"] == "paused_with_document"


def test_a_local_entry_can_never_loosen_a_shipped_manifest():
    shipped = {"display": {"reads_local": False, "writes_local": False, "calls_out": True, "calls_local_service": True, "shows": True,
                           "spends": False, "office": "paused_with_document"}}
    loose = dict(CREATIVE, calls_out=False)
    out = G.merge_local(shipped, {"display": loose})
    assert out["display"] == shipped["display"]
    out = G.merge_local({"broken": None}, {"broken": loose})      # a manifest that names the tool but has no good block still speaks for it
    assert out["broken"] is None


def test_a_bad_local_entry_stays_undeclared():
    for bad in ("yes", {"reads_local": True}, {**CREATIVE, "calls_out": "no"}, None, [1]):
        assert G.merge_local({}, {"t": bad}).get("t") is None
    assert G.merge_local({}, "nonsense") == {}


def test_enforce_in_office_with_a_document_allows_a_locally_declared_tool_and_refuses_the_rest():
    perms = G.merge_local({}, {"creative": CREATIVE})
    ok = G.decide("creative", "office", True, "user", {}, perms.get("creative"))
    assert ok.action == G.ALLOW
    no = G.decide("mystery", "office", True, "user", {}, perms.get("mystery"))
    assert no.action == G.REFUSE and "tools settings" in no.sentence


def test_the_report_line_for_an_undeclared_tool_says_how_to_declare_it():
    d = G.decide("mystery", "office", False, "user", {}, None)
    assert d.why == "undeclared: add it to the tools settings"


# b31 12-25 (the foreman): the helper is asked about a name NO manifest declares (`creative` has had its own manifest since c83ef9e37,
# so it stopped being an example of an undeclared tool and this file went red).
def _run(home, *extra):
    import os
    env = dict(os.environ, CRISSA_HOME=str(home))
    return subprocess.run([sys.executable, str(ROOT / "scripts" / "tools-gate-undeclared.py"), "--names", "local_overlay_tool,read_document,mystery", *extra],
                          capture_output=True, text=True, env=env)


def test_the_helper_lists_undeclared_names_and_exits_1(tmp_path):
    r = _run(tmp_path)
    assert r.returncode == 1
    assert "local_overlay_tool" in r.stdout and "mystery" in r.stdout and "read_document" not in r.stdout
    assert "enforce" in r.stdout and "refused" in r.stdout.lower()


def test_the_helper_reads_the_local_map_and_exits_0_when_all_are_declared(tmp_path):
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools" / "settings.json").write_text(json.dumps({"tool_permissions": {"local_overlay_tool": CREATIVE, "mystery": CREATIVE}}))
    r = _run(tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
