"""OFFICE REFUSES AN UNDECLARED TOOL (build 30, T9; AUDIT-20261214-office-mode-per-tool.md gap 1). The 12-14 gate already refuses an
undeclared tool under CRISSA_TOOL_GATE=enforce, which arms every Office rule at once. T9 adds the narrow step `undeclared`: in
Office ONLY a tool with no valid declaration is refused and not offered; every other decision stays report-only. The kit default
stays `report`. Plus: every tool the bridge can offer is declared (the four job / judge tools of T5 / T6 included), and a queued
helpers job starts the Office lock itself."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "modules" / "tools"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import tool_gate as G  # noqa: E402
from crissa_bridge import tool_gate_call as TC  # noqa: E402

FAKE = {"web_search": {"reads_local": False, "writes_local": False, "calls_out": True, "calls_local_service": False, "shows": False,
                       "spends": False, "office": "paused_with_document"},
        "calculate": {"reads_local": False, "writes_local": False, "calls_out": False, "calls_local_service": False, "shows": False,
                      "spends": False, "office": "allowed"}}


@pytest.fixture()
def gate(monkeypatch, tmp_path):
    st = {"v": ("office", True, True)}
    monkeypatch.setattr(TC, "state", lambda: st["v"])
    monkeypatch.setattr(TC, "permissions", lambda: dict(FAKE))
    monkeypatch.setattr(TC, "_where", lambda: "", raising=False)
    monkeypatch.setattr(TC, "_report", lambda *a, **k: None)
    monkeypatch.setenv("CRISSA_TOOL_GATE", "undeclared")
    return st


def test_undeclared_mode_refuses_only_the_undeclared_in_office(gate):
    s = TC.decide_call("mystery_tool", {}, "user")
    assert s and s.startswith("NOT DONE: mystery_tool has no declared permissions, so Office mode will not run it")
    assert TC.decide_call("web_search", {"query": "x"}, "user") is None        # declared outbound: report only in this mode
    assert TC.decide_call("calculate", {}, "user") is None


def test_undeclared_mode_lets_everything_through_at_home(gate):
    gate["v"] = ("home", False, True)
    assert TC.decide_call("mystery_tool", {}, "user") is None


def test_an_unreadable_office_state_refuses_only_the_undeclared(gate):
    gate["v"] = ("office", True, False)
    assert TC.decide_call("mystery_tool", {}, "user").startswith("NOT DONE")
    assert TC.decide_call("calculate", {}, "user") is None


def test_undeclared_mode_does_not_offer_an_undeclared_tool_in_office(gate):
    tools = [{"function": {"name": n}} for n in ("web_search", "calculate", "mystery_tool")]
    assert [t["function"]["name"] for t in TC.office_filter(tools)] == ["web_search", "calculate"]
    gate["v"] = ("home", False, True)
    assert len(TC.office_filter(tools)) == 3


def test_report_stays_the_kit_default_and_enforce_is_unchanged(gate, monkeypatch):
    monkeypatch.delenv("CRISSA_TOOL_GATE", raising=False)
    assert G.gate_mode() == "report" and TC.decide_call("mystery_tool", {}, "user") is None
    monkeypatch.setenv("CRISSA_TOOL_GATE", "enforce")
    assert TC.decide_call("web_search", {"query": "x"}, "user").startswith("NOT DONE: web_search goes outside")
    assert G.gate_mode({"CRISSA_TOOL_GATE": "undeclared"}) == "undeclared"


def test_every_tool_the_bridge_can_offer_is_declared(monkeypatch):
    for k in ("CRISSA_LOCAL_DOCS", "CRISSA_TEMPLATE_TOOL", "CRISSA_CALCULATE_TOOL", "CRISSA_FILE_SKILL", "CRISSA_HELPERS",
              "CRISSA_JOB_QUEUE", "CRISSA_JUDGE_BACKGROUND", "CRISSA_TEAM", "CRISSA_TODO", "CRISSA_SKILLS", "CRISSA_RENDER_PAGE",
              "CRISSA_AGENT_UPDATES", "CRISSA_BOARD", "CRISSA_REVIEW_LOOP"):
        monkeypatch.setenv(k, "1")
    from crissa_bridge import (board_call, calculate_call, file_skill_call, helpers_call, job_queue, judge_call, local_docs,
                               render_call, review_call, skills, template_fill, todo, update_item_call)
    names = set()
    for mod in (board_call, calculate_call, file_skill_call, helpers_call, job_queue, judge_call, local_docs, render_call,
                review_call, skills, template_fill, todo, update_item_call):
        for t in mod.tools():
            names.add(((t or {}).get("function") or {}).get("name"))
    names |= {"start_background_job", "job_status", "cancel_job", "approve_deliverable"}
    perms = G.load_manifests([ROOT / "modules" / "tools"])
    missing = sorted(n for n in names if n and not isinstance(perms.get(n), dict))
    assert not missing, "offered with no valid declaration (Office would refuse them): %s" % missing


def test_the_four_job_tools_are_declared_as_the_queue_behaves():
    perms = G.load_manifests([ROOT / "modules" / "tools"])
    for n in ("start_background_job", "job_status", "cancel_job", "approve_deliverable"):
        p = perms[n]
        assert not p["calls_out"] and not p["spends"] and p["office"] == G.derive_office(p) == "allowed", n
    assert perms["approve_deliverable"]["opens_document"] and perms["approve_deliverable"]["writes_confined"]
    assert perms["start_background_job"]["writes_confined"] and perms["cancel_job"]["writes_confined"]


def test_a_queued_helpers_job_starts_the_office_lock_itself(tmp_path, monkeypatch):
    from crissa_bridge import helpers_call, office_clean, privacy_calls
    d = tmp_path / "documents"
    d.mkdir()
    (d / "memo.txt").write_text("Purchase price: $9,600,000\n", encoding="utf-8")
    opened, cleaned = [], []
    monkeypatch.setattr(privacy_calls, "note_open", lambda name, args: opened.append((name, Path(args["path"]).name)))
    monkeypatch.setattr(office_clean, "note_open", lambda: cleaned.append(1))
    monkeypatch.setenv("CRISSA_HELPERS_FACE_FIRST", "off")
    r = helpers_call.run_helper("price", "memo.txt", tools=("read_document",), roots=[d], user=True,
                                ask=lambda m: json.dumps({"facts": [], "not_found": ["price"]}))
    assert r["ok"] and opened == [("read_document", "memo.txt")] and cleaned == [1]
