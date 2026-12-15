"""Tests for bounded template filler: .md/.docx/.xlsx into ONE output folder only (build 29 tools pack)."""
from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "modules" / "ear") not in sys.path:
    sys.path.insert(0, str(ROOT / "modules" / "ear"))

from crissa_bridge import display_call, local_docs, template_fill, tool_loader  # noqa: E402

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _review_loop_off(monkeypatch):
    """This file pins fill_template's plain behaviour (the file name as asked, no stamp); the review loop (CRISSA_REVIEW_LOOP,
    default 1 from build 29) is tested in test_review_loop_20261214.py."""
    monkeypatch.setenv("CRISSA_REVIEW_LOOP", "0")




def _make_split_run_docx_template(path: Path) -> None:
    """Word often splits {{deal_name}} across multiple <w:r><w:t> runs."""
    xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body>
    <w:p>
      <w:r><w:t>Deal: {{deal_</w:t></w:r>
      <w:r><w:t>name}} in {{city}}</w:t></w:r>
    </w:p>
    <w:p><w:r><w:t>Target Cap Rate: {{cap_rate}}</w:t></w:r></w:p>
  </w:body>
</w:document>"""
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("word/document.xml", xml)


def _make_xlsx_template(path: Path) -> None:
    wb = """<?xml version="1.0" encoding="UTF-8"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
          xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <sheets><sheet name="Deal" sheetId="1" r:id="rId1"/></sheets>
</workbook>"""
    rels = """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>
</Relationships>"""
    sst = """<?xml version="1.0" encoding="UTF-8"?>
<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="2" uniqueCount="2">
  <si><t>Asset</t></si>
  <si><t>{{deal_name}}</t></si>
</sst>"""
    sh1 = """<?xml version="1.0" encoding="UTF-8"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <sheetData>
    <row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="inlineStr"><is><t>{{market}}</t></is></c></row>
    <row r="2"><c r="A2" t="s"><v>1</v></c></row>
  </sheetData>
</worksheet>"""
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("xl/workbook.xml", wb)
        zf.writestr("xl/_rels/workbook.xml.rels", rels)
        zf.writestr("xl/sharedStrings.xml", sst)
        zf.writestr("xl/worksheets/sheet1.xml", sh1)


def test_a_guest_is_refused_and_nothing_is_written(tmp_path):
    tpl = tmp_path / "memo.md"
    tpl.write_text("# {{deal_name}}\n", encoding="utf-8")
    out_dir = tmp_path / "outputs"
    template_fill.note_asker("guest", False)
    res = template_fill.run(
        "fill_template",
        {"template_path": str(tpl), "output_name": "filled.md", "values": {"deal_name": "Oak"}},
        roots=[tmp_path],
        out_dir=out_dir,
    )
    assert "only for the person who is identified" in res
    assert not out_dir.exists()


def test_fills_markdown_reports_missing_and_blocks_overwrite(tmp_path):
    tpl = tmp_path / "brief.md"
    tpl.write_text("Deal: {{deal_name}}\nNOI: {{noi}}\nNotes: {{notes}}\n", encoding="utf-8")
    out_dir = tmp_path / "out"
    template_fill.note_asker("bau", True)

    insp = template_fill.run("fill_template", {"template_path": str(tpl), "inspect_only": True}, roots=[tmp_path], out_dir=out_dir)
    assert "deal_name" in insp and "noi" in insp and "notes" in insp
    assert not out_dir.exists()

    # Default (allow_unfilled=False): missing placeholder writes NOTHING and lists unfilled
    blocked = template_fill.run(
        "fill_template",
        {"template_path": str(tpl), "output_name": "oak-brief", "values": {"deal_name": "Oak Plaza", "noi": "$1.4M"}},
        roots=[tmp_path],
        out_dir=out_dir,
    )
    dst = out_dir / "oak-brief.md"
    assert "Nothing written" in blocked and "notes" in blocked
    assert not dst.exists()

    # Empty string and whitespace-only values also count as not given (writes NOTHING by default)
    blocked_ws = template_fill.run(
        "fill_template",
        {
            "template_path": str(tpl),
            "output_name": "oak-brief",
            "values": {"deal_name": "Oak Plaza", "noi": "", "notes": "   \t\n "},
        },
        roots=[tmp_path],
        out_dir=out_dir,
    )
    assert "Nothing written" in blocked_ws and "noi" in blocked_ws and "notes" in blocked_ws
    assert not dst.exists()

    # Explicit allow_unfilled=True writes partial file and reports still-unfilled list
    partial = template_fill.run(
        "fill_template",
        {
            "template_path": str(tpl),
            "output_name": "oak-partial",
            "values": {"deal_name": "Oak Plaza", "noi": "$1.4M"},
            "allow_unfilled": True,
        },
        roots=[tmp_path],
        out_dir=out_dir,
    )
    assert (out_dir / "oak-partial.md").is_file()
    assert "Still unfilled: notes" in partial

    # Passing 'Not stated' counts as filled and writes cleanly without allow_unfilled
    res = template_fill.run(
        "fill_template",
        {
            "template_path": str(tpl),
            "output_name": "oak-brief",
            "values": {"deal_name": "Oak Plaza", "noi": "$1.4M", "notes": "Not stated"},
        },
        roots=[tmp_path],
        out_dir=out_dir,
    )
    assert dst.is_file()
    assert "filled 3 of 3" in res and "Still unfilled" not in res
    assert "Deal: Oak Plaza" in dst.read_text(encoding="utf-8")
    assert "Notes: Not stated" in dst.read_text(encoding="utf-8")

    assert "overwrite" not in template_fill.TOOL["function"]["parameters"]["properties"]

    again = template_fill.run(
        "fill_template",
        {"template_path": str(tpl), "output_name": "oak-brief.md", "values": {"deal_name": "New"}, "overwrite": True},
        roots=[tmp_path],
        out_dir=out_dir,
    )
    assert "already exists" in again and "never overwritten" in again
    assert "Next free name: oak-brief-2.md" in again
    assert "Deal: Oak Plaza" in dst.read_text(encoding="utf-8")

    # Write oak-brief-2.md, then ensure next free name advances to oak-brief-3.md
    res2 = template_fill.run(
        "fill_template",
        {
            "template_path": str(tpl),
            "output_name": "oak-brief-2.md",
            "values": {"deal_name": "Oak 2", "noi": "$1.5M", "notes": "Not stated"},
        },
        roots=[tmp_path],
        out_dir=out_dir,
    )
    assert (out_dir / "oak-brief-2.md").is_file() and "Wrote" in res2
    again2 = template_fill.run(
        "fill_template",
        {"template_path": str(tpl), "output_name": "oak-brief.md", "values": {"deal_name": "Oak 3"}},
        roots=[tmp_path],
        out_dir=out_dir,
    )
    assert "Next free name: oak-brief-3.md" in again2


def test_fills_docx_split_runs_and_xlsx_roundtrip(tmp_path):
    out_dir = tmp_path / "out"
    template_fill.note_asker("bau", True)
    local_docs.note_asker("bau", True)

    docx_tpl = tmp_path / "ic-memo.docx"
    _make_split_run_docx_template(docx_tpl)
    res_d = template_fill.run(
        "fill_template",
        {
            "template_path": str(docx_tpl),
            "output_name": "oak-ic.docx",
            "values": {"deal_name": "Oak Plaza", "city": "Charlotte", "cap_rate": "6.5%"},
        },
        roots=[tmp_path],
        out_dir=out_dir,
    )
    assert "filled 3 of 3" in res_d
    read_d = local_docs.run("read_document", {"path": str(out_dir / "oak-ic.docx")}, roots=[tmp_path])
    assert "Deal: Oak Plaza in Charlotte" in read_d
    assert "Target Cap Rate: 6.5%" in read_d

    xlsx_tpl = tmp_path / "sheet.xlsx"
    _make_xlsx_template(xlsx_tpl)
    res_x = template_fill.run(
        "fill_template",
        {
            "template_path": str(xlsx_tpl),
            "output_name": "oak-sheet",
            "values": {"deal_name": "Oak Plaza", "market": "Southeast"},
        },
        roots=[tmp_path],
        out_dir=out_dir,
    )
    assert "filled 2 of 2" in res_x
    read_x = local_docs.run("read_document", {"path": str(out_dir / "oak-sheet.xlsx")}, roots=[tmp_path])
    assert "Oak Plaza" in read_x and "Southeast" in read_x


def test_blocks_path_traversal_and_subfolders(tmp_path):
    tpl = tmp_path / "t.txt"
    tpl.write_text("hi {{name}}", encoding="utf-8")
    out_dir = tmp_path / "out"
    template_fill.note_asker("bau", True)

    for bad in ("../escape.txt", "/tmp/evil.txt", "sub/file.txt", ".hidden.txt"):
        r = template_fill.run(
            "fill_template",
            {"template_path": str(tpl), "output_name": bad, "values": {"name": "x"}},
            roots=[tmp_path],
            out_dir=out_dir,
        )
        assert "refused" in r.lower(), (bad, r)


def test_d3_fill_template_refuses_oversized_and_lying_zip_member(tmp_path, monkeypatch):
    import struct
    # 1. Valid .docx whose XML member exceeds MAX_XML_BYTES is refused via capped read before parsing/writing
    p_big = tmp_path / "big.docx"
    big_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:body><w:p><w:r><w:t>{{deal_name}} ' + ("Y" * 4096) + '</w:t></w:r></w:p></w:body></w:document>'
    )
    with zipfile.ZipFile(p_big, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", big_xml)

    monkeypatch.setattr(template_fill, "MAX_XML_BYTES", 1024)
    template_fill.note_asker("bau", True)
    out_dir = tmp_path / "out"
    res_big = template_fill.run(
        "fill_template",
        {"template_path": str(p_big), "output_name": "filled.docx", "values": {"deal_name": "Oak"}},
        roots=[tmp_path],
        out_dir=out_dir,
    )
    assert "exceeds 1024 bytes" in res_big
    assert not (out_dir / "filled.docx").exists()

    # 2. Binary-patched lying header (declares 10 bytes while compressed stream is > 4 KB) is also refused, nothing written
    p_lie = tmp_path / "lying.docx"
    p_lie.write_bytes(p_big.read_bytes())
    raw = bytearray(p_lie.read_bytes())
    for sig, off in ((b"PK\x03\x04", 22), (b"PK\x01\x02", 24)):
        pos = 0
        while True:
            i = raw.find(sig, pos)
            if i < 0:
                break
            struct.pack_into("<I", raw, i + off, 10)
            pos = i + 4
    p_lie.write_bytes(bytes(raw))
    res_lie = template_fill.run(
        "fill_template",
        {"template_path": str(p_lie), "output_name": "filled-lie.docx", "values": {"deal_name": "Oak"}},
        roots=[tmp_path],
        out_dir=out_dir,
    )
    assert "stopped:" in res_lie
    assert not (out_dir / "filled-lie.docx").exists()


def test_d5_inspect_only_and_stopped_error_paths_are_capped_with_notice(tmp_path, monkeypatch):
    # 1. inspect_only=True on a template with 400 placeholders (> 4000 chars) is capped and keeps truncation note
    tpl = tmp_path / "huge-tpl.md"
    tpl.write_text("\n".join(f"{{{{property_financial_field_{i:04d}}}}}" for i in range(400)), encoding="utf-8")
    template_fill.note_asker("bau", True)
    out_dir = tmp_path / "out"

    res_insp = template_fill.run("fill_template", {"template_path": str(tpl), "inspect_only": True}, roots=[tmp_path], out_dir=out_dir)
    assert len(res_insp) <= template_fill.MAX_RESULT_CHARS
    assert "truncated" in res_insp and res_insp.endswith("...]")

    # 2. Exception ("fill_template stopped: ...") with huge message is capped and keeps truncation note
    def _boom(*_a, **_kw):
        raise RuntimeError("F" * 12000)

    monkeypatch.setattr(template_fill, "_fill_text", _boom)
    res_err = template_fill.run(
        "fill_template",
        {"template_path": str(tpl), "output_name": "out.md", "values": {}},
        roots=[tmp_path],
        out_dir=out_dir,
    )
    assert res_err.startswith("fill_template stopped:")
    assert len(res_err) <= template_fill.MAX_RESULT_CHARS
    assert "truncated" in res_err and res_err.endswith("...]")


def test_manifest_passes_tool_loader_schema():
    mf = json.loads((ROOT / "modules/tools/fill_template/tool.json").read_text(encoding="utf-8"))
    assert tool_loader._check(mf, "fill_template") == ""


def test_dark_by_default_and_offered_through_display_call(monkeypatch):
    monkeypatch.delenv("CRISSA_TEMPLATE_TOOL", raising=False)
    assert template_fill.tools() == []
    monkeypatch.setenv("CRISSA_TEMPLATE_TOOL", "1")
    monkeypatch.setenv("CRISSA_TOOL_LOADER", "1")
    names = [t["function"]["name"] for t in display_call.tools("")]
    assert "fill_template" in names


def test_reserved_ns0_prefix_template_fills_without_error(tmp_path):
    """A template whose XML already carries reserved ns0:/ns1: prefixes (e.g. old ElementTree writer)
    must fill cleanly without ET.register_namespace raising ValueError."""
    out_dir = tmp_path / "out"
    template_fill.note_asker("bau", True)
    local_docs.note_asker("bau", True)

    docx_ns0 = tmp_path / "old_writer.docx"
    ns0_doc = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<ns0:document xmlns:ns0="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:ns1="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<ns0:body><ns0:p><ns0:r><ns0:t>Deal: {{deal_name}}</ns0:t></ns0:r></ns0:p></ns0:body>'
        '</ns0:document>'
    )
    with zipfile.ZipFile(docx_ns0, "w") as zf:
        zf.writestr("word/document.xml", ns0_doc)

    res_d = template_fill.run(
        "fill_template",
        {"template_path": str(docx_ns0), "output_name": "ns0-filled.docx", "values": {"deal_name": "Harbor View"}},
        roots=[tmp_path],
        out_dir=out_dir,
    )
    assert "Wrote" in res_d and "filled 1 of 1" in res_d
    assert "Deal: Harbor View" in local_docs.run("read_document", {"path": str(out_dir / "ns0-filled.docx")}, roots=[tmp_path])

    xlsx_ns0 = tmp_path / "old_writer.xlsx"
    wb = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="Deal" sheetId="1" r:id="rId1"/></sheets></workbook>'
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        '</Relationships>'
    )
    sst_ns0 = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<ns0:sst xmlns:ns0="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="1" uniqueCount="1">'
        '<ns0:si><ns0:t>{{deal_name}}</ns0:t></ns0:si></ns0:sst>'
    )
    sh1 = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheetData><row r="1"><c r="A1" t="s"><v>0</v></c></row></sheetData></worksheet>'
    )
    with zipfile.ZipFile(xlsx_ns0, "w") as zf:
        zf.writestr("xl/workbook.xml", wb)
        zf.writestr("xl/_rels/workbook.xml.rels", rels)
        zf.writestr("xl/sharedStrings.xml", sst_ns0)
        zf.writestr("xl/worksheets/sheet1.xml", sh1)

    res_x = template_fill.run(
        "fill_template",
        {"template_path": str(xlsx_ns0), "output_name": "ns0-filled.xlsx", "values": {"deal_name": "Harbor View"}},
        roots=[tmp_path],
        out_dir=out_dir,
    )
    assert "Wrote" in res_x and "filled 1 of 1" in res_x
    assert "Harbor View" in local_docs.run("read_document", {"path": str(out_dir / "ns0-filled.xlsx")}, roots=[tmp_path])
