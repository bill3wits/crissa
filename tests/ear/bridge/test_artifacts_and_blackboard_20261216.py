"""Build 30 (2026-12-16): Sandboxed HTML Artifacts + Interactive Blackboard on the Black Wall."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "modules" / "ear"))
sys.path.insert(0, str(ROOT / "modules" / "tools"))

import crissa_blackboard
import crissa_display
import crissa_window
import tool_gate
from crissa_bridge import blackboard_call, display_call, office_clean


# ── HTML Artifacts ───────────────────────────────────────────────────────────────────────────────────────────────────


def test_artifact_dark_by_default(monkeypatch):
    monkeypatch.delenv("CRISSA_HTML_ARTIFACT", raising=False)
    monkeypatch.setenv("CRISSA_DISPLAY_TOOL", "1")
    assert not crissa_display.artifact_on()
    spec = crissa_display._tool_spec()
    whats = spec["function"]["parameters"]["properties"]["what"]["enum"]
    assert "artifact" not in whats
    plan = crissa_display.plan({"what": "artifact", "title": "Summary", "html": "<h1>Hi</h1>"})
    assert "error" in plan


def test_artifact_enabled_and_sanitized(monkeypatch):
    monkeypatch.setenv("CRISSA_HTML_ARTIFACT", "1")
    monkeypatch.setenv("CRISSA_DISPLAY_TOOL", "1")
    assert crissa_display.artifact_on()
    spec = crissa_display._tool_spec()
    props = spec["function"]["parameters"]["properties"]
    assert "artifact" in props["what"]["enum"]
    assert "html" in props

    dirty = (
        '<script src="https://evil.example/a.js"></script>'
        '<link rel="stylesheet" href="https://evil.example/a.css">'
        '<iframe src="https://evil.example/f"></iframe>'
        '<object data="https://evil.example/o"></object>'
        '<embed src="https://evil.example/e">'
        '<meta http-equiv="refresh" content="0;url=https://evil.example">'
        '<style>@import url("https://evil.example/f.css"); .x { background: url(https://evil.example/bg.png); color: #fff; }</style>'
        '<img src="https://evil.example/p.png">'
        '<img src="data:image/png;base64,iVBORw0KGgo=">'
        '<div class="card"><h1>Deal Brief</h1><svg viewBox="0 0 10 10"><circle cx="5" cy="5" r="4"/></svg></div>'
        '<script>const ok = 1;</script>'
    )
    safe = crissa_display.sanitize_artifact_html(dirty, title="Deal Brief")
    assert "evil.example" not in safe
    assert "<iframe" not in safe.lower()
    assert "<object" not in safe.lower()
    assert "<embed" not in safe.lower()
    assert "<link" not in safe.lower()
    assert "http-equiv=\"refresh\"" not in safe.lower()
    assert "default-src 'none'" in safe
    assert "data:image/png;base64," in safe
    assert "<svg viewBox=" in safe
    # b30 (370cb8d5a): scripts are OFF by default (CRISSA_ARTIFACT_SCRIPTS=0): an inline script is stripped and the page's policy says none runs
    assert "const ok = 1;" not in safe and "script-src 'none'" in safe
    assert "Deal Brief" in safe
    # with the switch on (scripts=True) the inline script stays, and every outside load is still gone
    on = crissa_display.sanitize_artifact_html(dirty, title="Deal Brief", scripts=True)
    assert "const ok = 1;" in on and "evil.example" not in on and "script-src 'unsafe-inline'" in on


def test_artifact_display_run_posts_html_and_opens_sheet(monkeypatch):
    monkeypatch.setenv("CRISSA_HTML_ARTIFACT", "1")
    monkeypatch.setenv("CRISSA_DISPLAY_TOOL", "1")
    applied = []
    opened = []

    res = crissa_display.run(
        {"what": "artifact", "title": "Comparison", "html": "<table><tr><th>Item</th><th>Cost</th></tr><tr><td>A</td><td>$10</td></tr></table>"},
        apply_card=lambda c: (applied.append(c), (200, {"ok": True}))[1],
        open_sheet=lambda u: (opened.append(u), {"ok": True})[1],
        close_sheet=lambda: True,
    )
    assert res.startswith("shown:")
    assert len(applied) == 1
    assert applied[0]["title"] == "Comparison"
    assert "<table>" in applied[0]["html"]
    assert "default-src 'none'" in applied[0]["html"]
    assert opened == [None]


def test_letter_html_sandboxes_artifact_without_same_origin():
    import re
    html = (ROOT / "display" / "crissa-letter.html").read_text(encoding="utf-8")
    m = re.search(r"<iframe\b[^>]*id=\"artFrame\"[^>]*>", html)
    assert m is not None
    # b30 (370cb8d5a): the frame starts with an empty sandbox; the page grants allow-scripts only when the card carries scripts === true
    assert 'sandbox=""' in m.group(0)
    assert 'setAttribute("sandbox", c.scripts === true ? "allow-scripts" : "")' in html
    assert "allow-same-origin" not in m.group(0) and "allow-same-origin" not in html.split('setAttribute("sandbox"')[1][:80]
    assert "c.html" in html


def test_artifact_is_paused_in_office_with_a_document_open_and_allowed_with_none():
    # b30 (370cb8d5a): an artifact page is its own value of the display call's gated argument: with a document open, in Office, it waits
    # (the page may carry the document's words anywhere); with no document open it is allowed. (The earlier rule allowed it always.)
    mf = json.loads((ROOT / "modules" / "tools" / "display" / "tool.json").read_text(encoding="utf-8"))
    perms = mf["permissions"]
    dec_art = tool_gate.decide("display", "office", True, who="user",
                               args={"what": "artifact", "html": "<p>Hi</p>"}, perms=perms)
    assert dec_art.action != tool_gate.ALLOW
    dec_none = tool_gate.decide("display", "office", False, who="user",
                                args={"what": "artifact", "html": "<p>Hi</p>"}, perms=perms)
    assert dec_none.action == tool_gate.ALLOW
    dec_page = tool_gate.decide("display", "office", True, who="user",
                                args={"what": "page", "url": "https://example.com"}, perms=perms)
    assert dec_page.action != tool_gate.ALLOW


# ── Interactive Blackboard ───────────────────────────────────────────────────────────────────────────────────────────


def test_blackboard_dark_by_default(monkeypatch, tmp_path):
    monkeypatch.delenv("CRISSA_BLACKBOARD", raising=False)
    monkeypatch.delenv("CRISSA_HTML_ARTIFACT", raising=False)
    assert not crissa_blackboard.on()
    assert not blackboard_call.on()
    assert blackboard_call.tools() == []
    assert not blackboard_call.handles("blackboard")
    assert blackboard_call.prompt_line() == ""
    assert blackboard_call.note(home=tmp_path) == ""


def test_blackboard_guest_refused(monkeypatch, tmp_path):
    monkeypatch.setenv("CRISSA_BLACKBOARD", "1")
    blackboard_call.note_asker("guest", False)
    res = blackboard_call.run("blackboard", {"action": "set", "title": "Secret"}, home=tmp_path)
    assert "only for the person" in res
    assert not (tmp_path / "blackboard.json").exists()


def test_blackboard_full_lifecycle_marks_drag_point_and_prompt_note(monkeypatch, tmp_path):
    monkeypatch.setenv("CRISSA_BLACKBOARD", "1")
    blackboard_call.note_asker("allow", True)

    # 1. Crissa sets up zones, cards, arrows, and a marker
    res = blackboard_call.run("blackboard", {
        "action": "set",
        "title": "Q4 Launch Plan",
        "zones": [
            {"id": "z_now", "label": "Now", "x": 40, "y": 80, "w": 360, "h": 540},
            {"id": "z_next", "label": "Next", "x": 440, "y": 80, "w": 360, "h": 540},
        ],
        "objects": [
            {"id": "c1", "kind": "card", "title": "Ingest rent roll", "body": "Parse PDF + XLSX", "zone": "z_now", "status": "active"},
            {"id": "c2", "kind": "node", "title": "Verify DSCR", "body": "Check lender floor", "zone": "z_next", "status": "risk"},
        ],
        "arrows": [{"id": "a1", "from": "c1", "to": "c2", "label": "feeds"}],
    }, home=tmp_path)
    assert "Q4 Launch Plan" in res
    ui = blackboard_call.take_ui()
    assert ui["action"] == "open"

    # 2. Crissa adds a card and holds the chalk marker
    res_add = blackboard_call.run("blackboard", {
        "action": "add", "kind": "card", "id": "c3", "title": "Export memo", "zone": "z_next", "status": "open"
    }, home=tmp_path)
    assert "added" in res_add

    res_mark = blackboard_call.run("blackboard", {
        "action": "mark", "kind": "circle", "target": "c2", "color": "coral", "text": "bottleneck!"
    }, home=tmp_path)
    assert "marked" in res_mark

    res_conn = blackboard_call.run("blackboard", {
        "action": "connect", "from": "c2", "to": "c3", "label": "approved", "style": "dashed"
    }, home=tmp_path)
    assert "connected" in res_conn

    # 3. User drags c2 into the "Now" zone (x=120, y=240 falls inside z_now) and clicks/points at c3
    st_drag = crissa_blackboard.user_drag("c2", 120, 240, home=tmp_path)
    c2 = next(o for o in st_drag["objects"] if o["id"] == "c2")
    assert c2["x"] == 120 and c2["y"] == 240
    assert c2["zone"] == "z_now"
    assert any("Verify DSCR" in e["text"] and "z_now" in e["text"] for e in st_drag["user_events"])

    st_pt = crissa_blackboard.user_point("c3", home=tmp_path)
    assert st_pt["selected_id"] == "c3"

    # 4. Prompt note surfaces state + recent User mouse actions once, then consumes events
    note1 = blackboard_call.note(home=tmp_path)
    assert "Q4 Launch Plan" in note1
    assert "Verify DSCR" in note1
    assert "bottleneck!" in note1
    assert "<SELECTED>" in note1
    assert "Recent User mouse actions" in note1
    assert "Verify DSCR" in note1

    note2 = blackboard_call.note(home=tmp_path)
    assert "Recent User mouse actions" not in note2
    assert "<SELECTED>" in note2

    # 5. Unmark + remove + clear
    blackboard_call.run("blackboard", {"action": "unmark", "target": "c2"}, home=tmp_path)
    st_after = crissa_blackboard.load(tmp_path)
    assert st_after["marks"] == []

    blackboard_call.run("blackboard", {"action": "remove", "id": "c3"}, home=tmp_path)
    st_rem = crissa_blackboard.load(tmp_path)
    assert all(o["id"] != "c3" for o in st_rem["objects"])
    assert all(a["to"] != "c3" for a in st_rem["arrows"])


def test_blackboard_graduate_to_artifact_and_display_call_bridge(monkeypatch, tmp_path):
    monkeypatch.setenv("CRISSA_BLACKBOARD", "1")
    monkeypatch.setenv("CRISSA_DISPLAY_TOOL", "1")
    monkeypatch.setenv("CRISSA_BRIDGE_DISPLAY", "1")
    monkeypatch.setattr(blackboard_call, "HOME", tmp_path)
    blackboard_call.note_asker("allow", True)

    # Without CRISSA_HTML_ARTIFACT=1, graduate refuses cleanly
    monkeypatch.delenv("CRISSA_HTML_ARTIFACT", raising=False)
    blackboard_call.run("blackboard", {
        "action": "set",
        "title": "Hiring Flow",
        "objects": [{"id": "o1", "kind": "node", "title": "Screen", "status": "done"}],
        "marks": [{"target": "o1", "kind": "underline", "text": "fast track"}],
    }, home=tmp_path)
    res_off = blackboard_call.run("blackboard", {"action": "graduate"}, home=tmp_path)
    assert "NOT DONE" in res_off

    # With CRISSA_HTML_ARTIFACT=1, display_call.run dispatches open, graduate -> display(artifact), and clear
    monkeypatch.setenv("CRISSA_HTML_ARTIFACT", "1")
    posted = []

    def fake_post(url, body):
        posted.append((url, body))
        return {"ok": True, "result": "shown: ok"}

    calls = display_call.Calls()
    calls.fold([
        {"index": 0, "id": "b1", "function": {"name": "blackboard", "arguments": json.dumps({
            "action": "add", "kind": "card", "id": "o2", "title": "Interview", "body": "45 min panel"
        })}},
        {"index": 1, "id": "b2", "function": {"name": "blackboard", "arguments": json.dumps({"action": "graduate"})}},
    ])
    ran = display_call.run(calls, "http://127.0.0.1:8123/v1/display-tool", post=fake_post)
    assert len(ran) == 2
    assert any(u.endswith("/v1/blackboard/open") for u, _ in posted)
    art_posts = [(u, b) for u, b in posted if b.get("name") == "display" and (b.get("arguments") or {}).get("what") == "artifact"]
    assert len(art_posts) == 1
    art_html = art_posts[0][1]["arguments"]["html"]
    assert "Hiring Flow" in art_html
    assert "Interview" in art_html
    assert "fast track" in art_html
    assert "default-src 'none'" in art_html


def test_prompt_line_coached_discretion_variants():
    assert blackboard_call.prompt_line({}) == ""
    art_only = blackboard_call.prompt_line({"CRISSA_HTML_ARTIFACT": "1"})
    assert "artifact" in art_only and "blackboard" not in art_only
    bb_only = blackboard_call.prompt_line({"CRISSA_BLACKBOARD": "1"})
    assert "blackboard" in bb_only and "artifact" not in bb_only
    both = blackboard_call.prompt_line({"CRISSA_HTML_ARTIFACT": "1", "CRISSA_BLACKBOARD": "1"})
    assert "artifact" in both and "blackboard" in both and "drag" in both


def test_office_clean_clears_blackboard(monkeypatch, tmp_path):
    monkeypatch.setenv("CRISSA_BLACKBOARD", "1")
    monkeypatch.setattr(blackboard_call, "HOME", tmp_path)
    blackboard_call.note_asker("allow", True)
    blackboard_call.run("blackboard", {"action": "set", "title": "Private Deal",
                                       "objects": [{"id": "x1", "title": "Cap Rate"}]}, home=tmp_path)
    assert len(crissa_blackboard.load(tmp_path)["objects"]) == 1
    cleared = office_clean.clear_holders()
    assert "blackboard" in cleared
    assert crissa_blackboard.load(tmp_path)["objects"] == []


def test_blackboard_manifest_and_office_gate():
    mf = json.loads((ROOT / "modules" / "tools" / "blackboard" / "tool.json").read_text(encoding="utf-8"))
    perms = mf["permissions"]
    assert mf["schema"] == "crissa-tool/v1"
    assert mf["id"] == "blackboard"
    assert perms["office"] == "allowed"
    assert perms["calls_out"] is False
    assert tool_gate.valid(perms) == ""
    assert mf["switch"]["env"] == "CRISSA_BLACKBOARD"
    assert mf["switch"]["default"] == "off"
    dec = tool_gate.decide("blackboard", "office", True, who="user",
                           args={"action": "set", "title": "Plan"}, perms=perms)
    assert dec.action == tool_gate.ALLOW


def test_board_rect_geometry():
    r1080 = crissa_window.board_rect((1920, 1080))
    assert r1080["w"] >= 1200 and r1080["h"] >= 900
    assert r1080["x"] > 0 and r1080["y"] > 0
    assert r1080["x"] + r1080["w"] <= 1920  # Slice 13: flush right edge (x + w == sw)


def test_blackboard_html_is_self_contained_and_draggable():
    html = (ROOT / "display" / "crissa-blackboard.html").read_text(encoding="utf-8")
    assert "https://" not in html
    assert "http://" not in html.replace("http://www.w3.org/2000/svg", "")
    assert "/v1/blackboard/drag" in html
    assert "/v1/blackboard/point" in html
    assert "pointerdown" in html
    for mk in ("circle", "underline", "strike", "highlight", "callout"):
        assert mk in html
