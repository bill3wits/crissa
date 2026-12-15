"""Tests for doc-to-deliverable skill (build 29, prong 2 step 4 + follow-up 1)."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "modules" / "ear") not in sys.path:
    sys.path.insert(0, str(ROOT / "modules" / "ear"))

from crissa_bridge import skills, tool_loader as L  # noqa: E402

SKILL_PATH = ROOT / "modules" / "ear" / "skills" / "doc-to-deliverable" / "SKILL.md"
MANIFEST_PATH = ROOT / "modules" / "tools" / "doc-to-deliverable" / "tool.json"


def test_doc_to_deliverable_skill_format_manifest_and_rules():
    text = SKILL_PATH.read_text(encoding="utf-8")
    m = re.match(r"^---\nname: doc-to-deliverable\ndescription: (.+)\nmetadata:\n(?:  .+\n)+---\n", text)
    assert m, "invalid SKILL.md frontmatter"
    assert skills.DESC_MIN <= len(m.group(1)) <= skills.DESC_MAX
    assert skills.NAME_RE.match("doc-to-deliverable")

    # Manifest passes tool_loader schema and stays dark by default
    mf = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    assert L._check(mf, "doc-to-deliverable") == ""
    assert mf["kind"] == "skill"
    assert mf["switch"]["default"] == "off"

    # Wording follows positive "what to do + facts" rule (no prohibition lists, no she/her)
    low = text.lower()
    assert "rules that do not bend" not in low
    assert not re.search(r"(?m)^\s*[-*]\s+(?:\*\*)?(?:never|do not|don't)\b", low)
    assert not re.search(r"\b(?:she|her|hers)\b", low)
    assert "not stated" in low
    assert "discrepancy" in low or "mismatch" in low
    assert "threshold" in low and "covenant" in low
    assert "calculate" in low and "fill_template" in low and "list_documents" in low and "read_document" in low

    # Skill loads cleanly via skills.py and declares only local tools (no web_search / web_read)
    loaded = {s["name"]: s for s in skills._load_dir(skills.SHIPPED)}
    assert "doc-to-deliverable" in loaded
    declared = set(loaded["doc-to-deliverable"]["tools"])
    assert {"list_documents", "read_document", "calculate", "display", "fill_template", "remember"} <= declared
    assert "web_search" not in declared and "web_read" not in declared


def test_doc_to_deliverable_stays_dark_without_tools_and_matches_when_enabled(monkeypatch):
    monkeypatch.setenv("CRISSA_SKILLS", "1")
    monkeypatch.setattr(skills, "ROOT", skills.ROOT.parent / "no-such-skills-dir")
    prompt = "Analyze the offering memorandum in my documents folder, calculate cap rate, and fill the memo template"

    # Without the dark document/calculator tools offered, the skill is omitted completely
    standing = ["display", "recall", "read_source", "remember", "todo", "skill"]
    text_dark, hit_dark = skills.turn_text(prompt, standing)
    assert hit_dark != "doc-to-deliverable"
    assert "doc-to-deliverable" not in text_dark

    # With the local document + calculator tools offered, the prompt matches doc-to-deliverable
    enabled = standing + ["list_documents", "read_document", "calculate", "fill_template"]
    text_on, hit_on = skills.turn_text(prompt, enabled)
    assert hit_on == "doc-to-deliverable"
    assert "doc-to-deliverable" in text_on
