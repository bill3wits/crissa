"""12-18: her tools' words have ONE source, the manifests (modules/tools/<id>/tool.json). Drift fails here:
every tool she can be offered has a manifest AND a gloss; the catalog the pack writes lists every tool manifest;
the 'what you can make' line names the template types fill_template really takes."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import can_make, display_call, own_tools, template_fill  # noqa: E402

SWITCHES = ("CRISSA_TEAM", "CRISSA_TODO", "CRISSA_SKILLS", "CRISSA_RENDER_PAGE", "CRISSA_AGENT_UPDATES", "CRISSA_LOCAL_DOCS",
            "CRISSA_TEMPLATE_TOOL", "CRISSA_CALCULATE_TOOL", "CRISSA_FILE_SKILL", "CRISSA_BLACKBOARD", "CRISSA_DESKTOP_CONTROL",
            "CRISSA_HELPERS", "CRISSA_JOB_QUEUE", "CRISSA_JUDGE_BACKGROUND")


def _manifests() -> dict:
    out = {}
    for p in sorted((ROOT / "modules" / "tools").glob("*/tool.json")):
        m = json.loads(p.read_text(encoding="utf-8"))
        out[m["id"]] = m
    return out


def _tool_names() -> set:
    return {n for m in _manifests().values() if m.get("kind") == "tool" for n in m["provides"]}


def test_every_offered_tool_has_a_manifest_and_a_gloss(monkeypatch):
    for k in SWITCHES:
        monkeypatch.setenv(k, "1")
    monkeypatch.setenv("CRISSA_RENDER_CREATIVE", "1")
    offered = {t["function"]["name"] for t in display_call.tools()}
    offered |= {"web_search", "web_read_deep", "creative"}           # offered only when an endpoint / overlay is there
    assert len(offered) >= 20
    assert not offered - _tool_names(), "offered with no manifest: %s" % sorted(offered - _tool_names())
    assert not [n for n in offered if n not in own_tools.TOOL_GLOSS], "offered with no gloss"
    for n in offered:
        assert own_tools.TOOL_GLOSS[n].startswith(n), n


def test_every_tool_manifest_has_a_gloss_that_names_it():
    for n in _tool_names():
        assert own_tools.TOOL_GLOSS.get(n, "").startswith(n), n


def test_the_pack_catalog_lists_every_tool_manifest(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("crissa_tools_load", ROOT / "modules" / "tools" / "load.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    text = mod._catalog_text(tmp_path)
    for tid, m in _manifests().items():
        if m.get("kind") == "tool":
            assert tid in text, tid
    assert "creative" in text and "make_practice_deal" in text


def test_the_make_line_names_every_template_type_the_filler_takes():
    t = can_make.line(["fill_template"], env={}, yes=())
    assert ".xlsx" in t and ".docx" in t
    for ext in (".md", ".txt"):
        assert ext in template_fill.TEMPLATE_EXT
    assert len(t) <= can_make.CAP + len(can_make.ANSWER) + 8
