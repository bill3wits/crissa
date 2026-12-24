"""b30 G2.2 + G2.3: Page shapes (Letter / Reader / Slide) and pure-stdlib .odp slide deck export (verified with LibreOffice)."""
from __future__ import annotations

import importlib.util
import json
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "modules" / "ear"))

import crissa_blackboard as BB  # noqa: E402
import crissa_deck_export as DE  # noqa: E402
import crissa_display as DISP  # noqa: E402
import crissa_doc_follow as DF  # noqa: E402
import crissa_screen as SCR  # noqa: E402
import crissa_window as WIN  # noqa: E402
from crissa_bridge import blackboard_call as BBC  # noqa: E402

SAMPLE_DOC = (
    "# Deal Memorandum\n\n"
    "The property consists of 140 multifamily units built in 2018 with 95% occupancy.\n\n"
    "## Financial Summary\n\n"
    "Trailing twelve-month NOI is $1,840,000 against a $28,500,000 asking price.\n\n"
    "- Cap rate at ask: 6.46%\n"
    "- Assumable agency debt: $18.2M at 4.15% fixed through 2029\n"
)


def test_dark_by_default_page_shapes_switch(monkeypatch):
    monkeypatch.delenv("CRISSA_PAGE_SHAPES", raising=False)
    monkeypatch.setenv("CRISSA_DISPLAY_TOOL", "1")
    monkeypatch.setenv("CRISSA_BLACKBOARD", "1")
    assert DISP.page_shapes_on() is False
    assert DF.page_shapes_on() is False
    assert BBC.shapes_on() is False

    # Display tool spec stays untouched when dark
    d_props = DISP.tools()[0]["function"]["parameters"]["properties"]
    assert "shape" not in d_props and "summary" not in d_props and "comments" not in d_props

    # Blackboard tool spec stays untouched when dark
    b_props = BBC.tools()[0]["function"]["parameters"]["properties"]
    assert "mode" not in b_props and "export_deck" not in b_props["action"]["enum"]

    # Calling slide mode or export_deck while dark returns NOT DONE
    BBC.note_asker("allow", True)
    res_slide = BBC.run("blackboard", {"action": "set", "mode": "slide", "title": "Deck"})
    res_exp = BBC.run("blackboard", {"action": "export_deck"})
    assert "NOT DONE" in res_slide and "NOT DONE" in res_exp


def test_three_window_shapes_geometry():
    wall = (3440, 1440)
    lr = WIN.letter_rect(wall)
    rr = WIN.reader_rect(wall)
    sr = WIN.slide_rect(wall)

    # Letter: portrait 8.5x11
    assert lr["w"] < lr["h"]
    assert abs((lr["w"] / lr["h"]) - (8.5 / 11.0)) < 0.02

    # Reader: landscape, ~50% width of the Wall, positioned on the right half
    assert rr["w"] > rr["h"]
    assert rr["w"] == int(round(0.50 * wall[0]))
    assert rr["x"] + rr["w"] <= wall[0]

    # Slide: exact 16:9 landscape
    assert sr["w"] > sr["h"]
    assert abs((sr["w"] / sr["h"]) - (16.0 / 9.0)) < 0.01

    assert WIN.shape_rect("letter", wall) == lr
    assert WIN.shape_rect("reader", wall) == rr
    assert WIN.shape_rect("slide", wall) == sr
    assert WIN.shape_rect("unknown", wall) == lr


def test_reader_comments_resolve_by_block_and_quote():
    resolved = DF.resolve_comments(SAMPLE_DOC, [
        {"block": 1, "note": "Strong occupancy for vintage.", "kind": "note"},
        {"quote": "Trailing twelve-month NOI is $1,840,000", "note": "Verify T12 tax adjustment.", "kind": "flag"},
        {"quote": "Assumable agency debt", "note": "Confirm assumption fee with servicer.", "kind": "question"},
    ])
    assert len(resolved) == 3
    assert resolved[0]["block"] == 1 and resolved[0]["kind"] == "note"
    assert resolved[1]["block"] == 3 and resolved[1]["kind"] == "flag"
    assert resolved[2]["block"] == 5 and resolved[2]["kind"] == "question"


def test_display_reader_plan_and_screen_fields(monkeypatch):
    monkeypatch.setenv("CRISSA_PAGE_SHAPES", "1")
    monkeypatch.setenv("CRISSA_DISPLAY_TOOL", "1")

    d_props = DISP.tools()[0]["function"]["parameters"]["properties"]
    assert set(d_props["shape"]["enum"]) == {"letter", "reader", "slide"}
    assert "summary" in d_props and "comments" in d_props

    p = DISP.plan({
        "what": "document",
        "shape": "reader",
        "title": "Deal Memorandum",
        "text": SAMPLE_DOC,
        "summary": "140-unit 2018 asset at 6.46% ask cap with attractive 4.15% assumable debt.",
        "comments": [{"quote": "Cap rate at ask: 6.46%", "note": "Check market cap comps.", "kind": "flag"}],
    })
    assert p["shape"] == "reader"
    assert p["card"]["shape"] == "reader"
    assert "assumable debt" in p["card"]["summary"]
    parsed_cm = json.loads(p["card"]["comments"])
    assert len(parsed_cm) == 1 and parsed_cm[0]["block"] == 4
    assert "landscape reader" in DISP.shown_line(p)

    # crissa_screen accepts shape, summary, comments cleanly
    scr = SCR.Screen()
    code, out = scr.apply(p["card"])
    assert code == 200 and out["ok"]
    assert scr.view()["shape"] == "reader"
    assert scr.view()["summary"] == p["card"]["summary"]


def test_panel_reader_preserves_doc_follow_and_dark_safety(monkeypatch):
    spec = importlib.util.spec_from_file_location("panel_srv_g2", ROOT / "scripts" / "crissa-panel-server.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)

    monkeypatch.setenv("CRISSA_PAGE_SHAPES", "1")
    monkeypatch.setattr(m, "_doc_window", lambda cmd: None)
    monkeypatch.setattr(m, "_save_screen", lambda: None)

    res = m.post_screen({
        "doc": SAMPLE_DOC,
        "doc_title": "Deal Memorandum",
        "shape": "reader",
        "summary": "Key deal highlights.",
        "comments": [{"quote": "Trailing twelve-month NOI", "note": "Verify audit.", "kind": "flag"}],
    })
    assert res["ok"] and res["doc"] is True
    assert m._screen["doc_shape"] == "reader"
    assert m._screen["doc_summary"] == "Key deal highlights."
    assert len(DF.resolve_comments(m._screen["doc"], m._screen["doc_comments"])) == 1

    # doc_follow Read-from-here still works cleanly on the Reader document
    sent = []
    monkeypatch.setattr(m, "forward", lambda root, method, path, body=None, timeout=4.0: (
        sent.append(json.loads(body.decode())), (200, b'{"ok": true}', "application/json")
    )[1])
    monkeypatch.setattr(m, "player_root", lambda: "http://127.0.0.1:1")
    code, out = m.doc_read_post({"block": 1})
    assert code == 200 and out["ok"] and "140 multifamily units" in sent[0]["text"]

    # Clearing doc clears shape/summary/comments too
    m.post_screen({"clear": ["doc"]})
    assert m._screen.get("doc") is None
    assert m._screen.get("doc_shape") is None
    assert m._screen.get("doc_summary") is None
    assert m._screen.get("doc_comments") is None


def test_reader_html_pages_invariants():
    doc_html = (ROOT / "display" / "crissa-doc.html").read_text(encoding="utf-8")
    assert ".sheet.reader" in doc_html and "column-count:2" in doc_html
    assert "paintMargin" in doc_html and "Back to live" in doc_html and "Read from here" in doc_html
    assert ".focus(" not in doc_html and "window.focus" not in doc_html
    visible = re.findall(r'(?:title|aria-label)="([^"]+)"|>([^<>]+)</button>', doc_html)
    text = " ".join(a or b for a, b in visible).lower()
    assert not re.search(r"\b(she|her|hers)\b", text)

    letter_html = (ROOT / "display" / "crissa-letter.html").read_text(encoding="utf-8")
    assert "body.reader" in letter_html and "column-count: 2" in letter_html and "renderReader" in letter_html

    bb_html = (ROOT / "display" / "crissa-blackboard.html").read_text(encoding="utf-8")
    assert "slideMode" in bb_html and "/v1/blackboard/slide" in bb_html and "/v1/blackboard/export" in bb_html


def test_slide_deck_multi_slide_and_both_draggable(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_BLACKBOARD", "1")
    monkeypatch.setenv("CRISSA_PAGE_SHAPES", "1")
    BBC.note_asker("allow", True)

    # Create a 2-slide 16:9 deck
    msg = BBC.run("blackboard", {
        "action": "set",
        "mode": "slide",
        "title": "Q4 Portfolio Review",
        "slides": [
            {
                "title": "Portfolio Snapshot",
                "objects": [
                    {"id": "t1", "kind": "title", "title": "Portfolio Snapshot", "body": "Q4 2026 Executive Overview", "x": 60, "y": 40},
                    {"id": "k1", "kind": "stat", "title": "6.46%", "body": "Ask Cap Rate", "color": "ember", "x": 60, "y": 200},
                    {"id": "k2", "kind": "stat", "title": "95.0%", "body": "Occupancy", "color": "mint", "x": 340, "y": 200},
                    {"id": "b1", "kind": "bullet", "title": "Key Strengths", "body": "2018 construction\nAssumable 4.15% debt\nStrong submarket", "x": 640, "y": 200},
                ],
                "notes": "Highlight the 4.15% assumable loan first.",
            },
            {
                "title": "Decision Flow",
                "objects": [
                    {"id": "n1", "kind": "node", "title": "Site Tour", "x": 100, "y": 260, "color": "sky"},
                    {"id": "n2", "kind": "node", "title": "IC Memo", "x": 460, "y": 260, "color": "ember"},
                    {"id": "q1", "kind": "callout", "title": "Recommendation", "body": "Submit LOI at $27.8M subject to tax audit.", "x": 100, "y": 460},
                ],
                "arrows": [{"from": "n1", "to": "n2", "label": "48h"}],
                "marks": [{"kind": "circle", "target": "n2", "text": "Friday", "color": "coral"}],
            },
        ],
    }, home=tmp_path)
    assert "shown: slide deck" in msg and "2 slide(s)" in msg

    st = BB.load(home=tmp_path)
    assert st["mode"] == "slide" and len(st["slides"]) == 2 and st["active_slide"] == 0
    assert len(st["objects"]) == 4

    # Both Crissa (move) and User (user_drag) can drag shapes on the 16:9 slide
    st_crissa, m_move = BB.apply_op({"action": "move", "id": "k1", "x": 90, "y": 240}, home=tmp_path)
    assert "moved k1" in m_move
    assert next(o for o in st_crissa["objects"] if o["id"] == "k1")["x"] == 90

    st_user = BB.user_drag("k2", 400, 250, home=tmp_path)
    assert next(o for o in st_user["objects"] if o["id"] == "k2")["x"] == 400
    assert next(o for o in st_user["slides"][0]["objects"] if o["id"] == "k2")["x"] == 400
    note = BB.prompt_note(home=tmp_path, consume_events=True)
    assert "16:9 slide deck" in note and "User dragged stat k2" in note

    # Add a 3rd slide and switch between slides
    st3, m3 = BB.apply_op({"action": "new_slide", "title": "Next Steps", "objects": [{"kind": "card", "title": "Sign NDA"}]}, home=tmp_path)
    assert len(st3["slides"]) == 3 and st3["active_slide"] == 2 and "Next Steps" in m3

    st_sw = BB.user_switch_slide(1, home=tmp_path)
    assert st_sw["active_slide"] == 1 and st_sw["title"] == "Decision Flow"

    # Delete slide 3 -> back to 2 slides
    st_del, _ = BB.apply_op({"action": "delete_slide", "slide": 3}, home=tmp_path)
    assert len(st_del["slides"]) == 2


def test_odp_export_structure_confinement_and_libreoffice_open(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_BLACKBOARD", "1")
    monkeypatch.setenv("CRISSA_PAGE_SHAPES", "1")
    BBC.note_asker("allow", True)

    BBC.run("blackboard", {
        "action": "set",
        "mode": "slide",
        "title": "Board Briefing",
        "slides": [
            {
                "title": "Overview",
                "objects": [
                    {"id": "t1", "kind": "title", "title": "Board Briefing", "body": "Q4 Operating Plan", "x": 60, "y": 40},
                    {"id": "k1", "kind": "stat", "title": "$1.84M", "body": "Trailing NOI", "color": "mint", "x": 60, "y": 210},
                    {"id": "b1", "kind": "bullet", "title": "Priorities", "body": "Close refinancing\nReduce opex 4%\nPublish KPI deck", "x": 380, "y": 210},
                ],
                "notes": "Walk through KPIs before Q&A.",
            },
            {
                "title": "Timeline",
                "objects": [
                    {"id": "n1", "kind": "node", "title": "Draft", "x": 80, "y": 250, "color": "sky"},
                    {"id": "n2", "kind": "node", "title": "Review", "x": 420, "y": 250, "color": "ember"},
                    {"id": "n3", "kind": "node", "title": "Approve", "x": 760, "y": 250, "color": "mint"},
                ],
                "arrows": [
                    {"from": "n1", "to": "n2", "label": "Mon"},
                    {"from": "n2", "to": "n3", "label": "Wed", "style": "dashed"},
                ],
                "marks": [{"kind": "circle", "target": "n2", "text": "Key gate", "color": "coral"}],
            },
        ],
    }, home=tmp_path)

    # Path traversal attempt is sanitized and confined to <home>/outputs/
    res_txt = BBC.run("blackboard", {"action": "export_deck", "filename": "../../escape/board-briefing"}, home=tmp_path)
    assert res_txt.startswith("exported: board-briefing.odp")
    odp_path = tmp_path / "outputs" / "board-briefing.odp"
    assert odp_path.is_file() and odp_path.stat().st_size > 1000

    # Verify ODF ZIP specification compliance & XML validity
    with zipfile.ZipFile(odp_path, "r") as zf:
        infos = zf.infolist()
        assert infos[0].filename == "mimetype"
        assert infos[0].compress_type == zipfile.ZIP_STORED
        assert zf.read("mimetype").decode("ascii") == DE.ODP_MIME
        names = {i.filename for i in infos}
        assert {"META-INF/manifest.xml", "content.xml", "styles.xml", "meta.xml"}.issubset(names)

        styles_xml = zf.read("styles.xml").decode("utf-8")
        assert 'fo:page-width="25.4000cm"' in styles_xml and 'fo:page-height="14.2875cm"' in styles_xml
        styles_root = ET.fromstring(styles_xml)
        ET.fromstring(zf.read("META-INF/manifest.xml"))
        ET.fromstring(zf.read("meta.xml"))

        content_root = ET.fromstring(zf.read("content.xml"))
        ns = {
            "draw": "urn:oasis:names:tc:opendocument:xmlns:drawing:1.0",
            "style": "urn:oasis:names:tc:opendocument:xmlns:style:1.0",
            "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0",
        }
        pages = content_root.findall(".//draw:page", ns)
        assert len(pages) == 2
        raw_content = zf.read("content.xml").decode("utf-8")
        assert "Board Briefing" in raw_content and "$1.84M" in raw_content and "Key gate" in raw_content

        # Cross-check every style reference in content.xml exists in styles.xml or content.xml automatic-styles
        defined_styles = {
            el.attrib.get("{urn:oasis:names:tc:opendocument:xmlns:style:1.0}name")
            for root_el in (styles_root, content_root)
            for el in root_el.findall(".//style:style", ns)
        }
        for el in content_root.iter():
            for attr in ("{urn:oasis:names:tc:opendocument:xmlns:drawing:1.0}style-name",
                         "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}style-name"):
                ref = el.attrib.get(attr)
                if ref:
                    assert ref in defined_styles, f"Undefined ODF style reference: {ref}"

    # Real LibreOffice Impress conversion proof when libreoffice-impress (loimpress / libsdlo.so) is installed
    lo = shutil.which("loimpress") or (
        shutil.which("libreoffice") if Path("/usr/lib/libreoffice/program/libsdlo.so").is_file() else None
    )
    if lo:
        lo_profile = tmp_path / "lo_profile"
        pdf_dir = tmp_path / "pdf_out"
        pdf_dir.mkdir()
        proc = subprocess.run(
            [lo, "--headless", "--norestore", f"-env:UserInstallation=file://{lo_profile}",
             "--convert-to", "pdf", "--outdir", str(pdf_dir), str(odp_path)],
            capture_output=True, text=True, timeout=60,
        )
        assert proc.returncode == 0, f"LibreOffice failed: {proc.stderr}"
        pdf_path = pdf_dir / "board-briefing.pdf"
        assert pdf_path.is_file() and pdf_path.stat().st_size > 2000
        pdf_bytes = pdf_path.read_bytes()
        assert pdf_bytes.startswith(b"%PDF-")
        page_objs = re.findall(rb"/Type\s*/Page\b", pdf_bytes)
        assert len(page_objs) == 2, f"Expected 2 slides rendered in PDF, got {len(page_objs)}"
