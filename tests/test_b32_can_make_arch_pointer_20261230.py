"""Build 32 Slice 10: complete can_make line, ARCHITECTURE.md 2.0.x update,
models Knowledge DB serving_now lookup, and animated pointer on /blackboard.
"""
from __future__ import annotations

import re
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT / "modules" / "ear", ROOT / "modules" / "knowledge", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import crissa_blackboard as BB  # noqa: E402
from crissa_bridge import blackboard_call as BBC, can_make  # noqa: E402
from crissa_knowledge import _shared as k_shared, sources  # noqa: E402

EXPECTED_NEW_TOOLS = (
    "blackboard",
    "board",
    "impress_drive",
    "render",
    "creative",
    "project",
    "make_folder",
    "mail_draft",
    "desk",
    "look",
    "adjust_brain_lane",
    "model_registry",
    "propose_config_change",
)


def test_can_make_lists_all_live_tools_respects_switches_and_cap():
    all_tools = [
        "fill_template", "review_deliverable", "write_file", "make_practice_deal",
        "calculate", "display", "start_background_job",
        *EXPECTED_NEW_TOOLS,
    ]
    line_on = can_make.line(all_tools, env={"CRISSA_REVIEW_PDF_EXPORT": "1"}, yes=())
    assert len(line_on) <= can_make.CAP + len(can_make.ANSWER)
    assert "never" not in line_on.lower()
    assert "don't" not in line_on.lower()
    assert not re.search(r"\b(?:she|her|hers|herself)\b", line_on, re.I)
    for tname in EXPECTED_NEW_TOOLS:
        assert f"({tname}, on)" in line_on, f"missing {tname} in: {line_on}"

    # Verify provides->switch fallback resolves mail_draft -> CRISSA_MAIL_TOOL
    assert can_make._manifest_switch("mail_draft") == ("CRISSA_MAIL_TOOL", "off")
    line_off = can_make.line([], env={}, yes=())
    assert len(line_off) <= can_make.CAP + len(can_make.ANSWER)
    assert "off: switch CRISSA_MAIL_TOOL" in line_off
    assert "off: switch CRISSA_BLACKBOARD" in line_off
    assert "off: switch CRISSA_DESKTOP_CONTROL" in line_off
    assert "off: switch CRISSA_RENDER_PAGE" in line_off
    assert "off: switch CRISSA_RENDER_CREATIVE" in line_off
    assert "off: switch CRISSA_CAMERA_TOOL" in line_off
    assert "off: switch CRISSA_PANEL_BRAIN_FLAGS" in line_off
    assert "off: switch CRISSA_MODELS_REGISTRY" in line_off
    assert "off: switch CRISSA_PROPOSE_CONFIG_TOOL" in line_off
    assert "off: switch CRISSA_FILE_SKILL" in line_off


def test_blackboard_pointer_action_gestures_and_gates(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_BLACKBOARD", "1")
    monkeypatch.setenv("CRISSA_PAGE_SHAPES", "1")
    BBC.note_asker("allow", True)

    BBC.run("blackboard", {
        "action": "set",
        "title": "System Flow",
        "zones": [{"id": "z1", "label": "Pipeline", "x": 40, "y": 60, "w": 500, "h": 400}],
        "objects": [
            {"id": "n1", "kind": "node", "title": "Ear", "x": 80, "y": 140},
            {"id": "n2", "kind": "node", "title": "Bridge", "x": 320, "y": 140},
        ],
    }, home=tmp_path)

    # Check tool specs expose action='point' and gesture enum in both base and shapes mode
    monkeypatch.delenv("CRISSA_PAGE_SHAPES", raising=False)
    base_spec = BBC.tools()[0]["function"]["parameters"]["properties"]
    assert "point" in base_spec["action"]["enum"]
    assert base_spec["gesture"]["enum"] == ["wiggle", "circle", "tap"]
    monkeypatch.setenv("CRISSA_PAGE_SHAPES", "1")
    shape_spec = BBC.tools()[0]["function"]["parameters"]["properties"]
    assert "point" in shape_spec["action"]["enum"]
    assert shape_spec["gesture"]["enum"] == ["wiggle", "circle", "tap"]

    # Target lookup + wiggle
    msg1 = BBC.run("blackboard", {
        "action": "point", "target": "n1", "gesture": "wiggle", "label": "Audio enters here", "color": "mint",
    }, home=tmp_path)
    assert "pointing at n1 (wiggle)" in msg1
    assert BBC.take_ui()["action"] == "open"
    st1 = BB.load(tmp_path)
    p1 = st1["pointer"]
    assert p1["seq"] == 1 and p1["target"] == "n1" and p1["gesture"] == "wiggle"
    assert p1["label"] == "Audio enters here" and p1["color"] == "mint"
    assert p1["box"]["x"] == 80 and p1["box"]["y"] == 140

    # Target zone + circle increments seq
    st2 = BB.point_at("z1", gesture="circle", label="Watch this stage", home=tmp_path)
    assert st2["pointer"]["seq"] == 2 and st2["pointer"]["target"] == "z1" and st2["pointer"]["gesture"] == "circle"

    # Explicit (x, y) + tap
    msg3 = BBC.run("blackboard", {
        "action": "point", "x": 640, "y": 320, "gesture": "tap", "label": "Focus",
    }, home=tmp_path)
    assert "(640, 320) (tap)" in msg3
    st3 = BB.load(tmp_path)
    assert st3["pointer"]["seq"] == 3 and st3["pointer"]["target"] == "" and st3["pointer"]["box"] is None

    # Unknown target without coordinates returns clear error
    err = BBC.run("blackboard", {"action": "point", "target": "missing99", "gesture": "wiggle"}, home=tmp_path)
    assert "no object or zone" in err

    # Non-finite coordinates fail cleanly
    with pytest.raises(ValueError):
        BB.point_at(x=float("nan"), y=100, home=tmp_path)
    with pytest.raises(ValueError):
        BB.point_at(x=100, y=float("inf"), home=tmp_path)

    # Removing the targeted object clears the pointer
    BB.point_at("n1", gesture="wiggle", home=tmp_path)
    assert BB.load(tmp_path)["pointer"]["target"] == "n1"
    BBC.run("blackboard", {"action": "remove", "id": "n1"}, home=tmp_path)
    assert BB.load(tmp_path)["pointer"] is None
    BB.point_at("n2", gesture="tap", home=tmp_path)

    # Invalid gesture fails cleanly
    with pytest.raises(ValueError):
        BB.point_at("n2", gesture="spin", home=tmp_path)

    # Guest/unidentified user is refused
    BBC.note_asker("guest", False)
    refused = BBC.run("blackboard", {"action": "point", "target": "n2", "gesture": "wiggle"}, home=tmp_path)
    assert "only for the person" in refused
    assert BB.load(tmp_path)["pointer"]["seq"] == 1


def test_blackboard_prompt_line_coaches_spoken_pointer_cues():
    bb_only = BBC.prompt_line({"CRISSA_BLACKBOARD": "1"})
    both = BBC.prompt_line({"CRISSA_BLACKBOARD": "1", "CRISSA_HTML_ARTIFACT": "1"})
    for txt in (bb_only, both):
        low = txt.lower()
        assert "quietly" in low and "no verbal mention" in low
        assert "as you can see here" in low
        assert "right here" in low
        assert "action='point'" in txt
        assert "tap" in txt and "wiggle" in txt and "circle" in txt
        assert not re.search(r"\b(?:she|her|hers|herself)\b", txt, re.I)
    desc = BBC.TOOL["function"]["description"]
    assert "quietly" in desc.lower() and "no verbal mention" in desc.lower()
    assert "as you can see here" in desc.lower()
    assert "right here" in desc.lower()
    assert not re.search(r"\b(?:she|her|hers|herself)\b", desc, re.I)


def test_blackboard_html_pointer_overlay_and_hygiene():
    html = (ROOT / "display" / "crissa-blackboard.html").read_text(encoding="utf-8")
    assert 'id="crissaPointer"' in html
    assert 'id="ptrTrail"' in html
    assert "requestAnimationFrame(stepPointer)" in html
    assert 'gesture === "wiggle"' in html
    assert 'gesture === "circle"' in html
    assert "pointer-events: none" in html
    assert "textContent = p.label" in html
    assert html.count("function maybeAnimatePointer") == 1
    assert html.count("function hidePointer") == 1
    assert 'lastPtrSeq = "";' in html
    assert not re.search(r"\b(?:she|her|hers|herself)\b", html, re.I)


def test_sources_active_model_dirs_via_serving_now(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    mdir = tmp_path / "Qwen4-35B-Test"
    mdir.mkdir()
    monkeypatch.delenv("CRISSA_KNOWLEDGE_MODEL_DIRS", raising=False)
    monkeypatch.setenv("CRISSA_PANEL_BRAIN_LIVE_PROBE", "1")
    fake_srv = types.SimpleNamespace(
        menu_block=lambda h: {"name": "Qwen4-35B-Test", "known": True, "state": "serving"},
    )
    fake_pb = types.SimpleNamespace(
        serving_now=lambda h: {"answering": True, "identity": {"name": "Qwen4-35B-Test", "path": str(mdir)}},
    )
    monkeypatch.setattr(
        k_shared,
        "shared",
        lambda name: fake_srv if name == "crissa_brain_serving" else (fake_pb if name == "crissa_panel_brain" else types.SimpleNamespace()),
    )
    got = sources.active_model_dirs({"home": home})
    assert ("ops", mdir) in got
