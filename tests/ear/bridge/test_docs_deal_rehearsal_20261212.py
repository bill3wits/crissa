"""Step 1 proof: realistic synthetic deal rehearsal for read_document + fill_template (build 29, prong 2).

Generates a made-up commercial real estate deal package (3-page PDF offering memo, 3-sheet Excel pro forma,
Word IC memo template with header/footer/table/split runs, and Excel deal summary template) locally inside
tmp_path and runs the full read -> inspect -> fill -> read-back -> no-overwrite loop through display_call.
"""
from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "modules" / "ear") not in sys.path:
    sys.path.insert(0, str(ROOT / "modules" / "ear"))

from crissa_bridge import display_call, local_docs, template_fill  # noqa: E402

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _review_loop_off(monkeypatch):
    """This file pins fill_template's plain behaviour (the file name as asked, no stamp); the review loop (CRISSA_REVIEW_LOOP,
    default 1 from build 29) is tested in test_review_loop_20261214.py."""
    monkeypatch.setenv("CRISSA_REVIEW_LOOP", "0")




def _make_pdf(path: Path, pages: list[list[str]]) -> None:
    """Build a valid multi-page, multi-line PDF 1.4 readable by poppler pdftotext/pdfinfo."""
    objs: list[bytes] = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [ {' '.join(f'{4 + i * 2} 0 R' for i in range(len(pages)))} ] /Count {len(pages)} >>".encode("ascii"),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for i, lines in enumerate(pages):
        content_obj = 5 + i * 2
        ops = ["BT", "/F1 11 Tf", "54 740 Td", "16 TL"]
        for idx, line in enumerate(lines):
            esc = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            ops.append(f"({esc}) Tj" if idx == 0 else f"T* ({esc}) Tj")
        ops.append("ET")
        stream = ("\n".join(ops) + "\n").encode("latin-1")
        objs.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_obj} 0 R >>".encode("ascii")
        )
        objs.append(f"<< /Length {len(stream)} >>\nstream\n".encode("ascii") + stream + b"endstream")

    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for idx, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += f"{idx} 0 obj\n".encode("ascii") + body + b"\nendobj\n"
    xref_pos = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("ascii")
    for off in offsets[1:]:
        out += f"{off:010d} 00000 n \n".encode("ascii")
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    path.write_bytes(bytes(out))


def _make_proforma_xlsx(path: Path) -> None:
    wb = """<?xml version="1.0" encoding="UTF-8"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
          xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <sheets>
    <sheet name="Summary" sheetId="1" r:id="rId1"/>
    <sheet name="RentRoll" sheetId="2" r:id="rId2"/>
    <sheet name="5YrCashFlow" sheetId="3" r:id="rId3"/>
  </sheets>
</workbook>"""
    rels = """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet2.xml"/>
  <Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet3.xml"/>
</Relationships>"""
    sst = """<?xml version="1.0" encoding="UTF-8"?>
<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="10" uniqueCount="10">
  <si><t>Property</t></si>
  <si><t>Harbor Medical Plaza</t></si>
  <si><t>Asking Price</t></si>
  <si><t>Year 1 NOI</t></si>
  <si><t>Tenant</t></si>
  <si><t>Coastal Imaging</t></si>
  <si><t>Harbor Dental</t></si>
  <si><t>Period</t></si>
  <si><t>Cash Flow</t></si>
  <si><t>Year 0</t></si>
</sst>"""
    sh1 = """<?xml version="1.0" encoding="UTF-8"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <sheetData>
    <row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>
    <row r="2"><c r="A2" t="s"><v>2</v></c><c r="B2"><v>16000000</v></c></row>
    <row r="3"><c r="A3" t="s"><v>3</v></c><c r="B3"><v>1040000</v></c></row>
  </sheetData>
</worksheet>"""
    sh2 = """<?xml version="1.0" encoding="UTF-8"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <sheetData>
    <row r="1"><c r="A1" t="s"><v>4</v></c><c r="B1" t="inlineStr"><is><t>SqFt</t></is></c><c r="C1" t="inlineStr"><is><t>Expiry</t></is></c><c r="D1" t="inlineStr"><is><t>NNN</t></is></c></row>
    <row r="2"><c r="A2" t="s"><v>5</v></c><c r="B2"><v>18500</v></c><c r="C2" t="inlineStr"><is><t>2031-06-30</t></is></c><c r="D2" t="b"><v>1</v></c></row>
    <row r="3"><c r="A3" t="s"><v>6</v></c><c r="B3"><v>9200</v></c><c r="C3" t="inlineStr"><is><t>2029-12-31</t></is></c><c r="D3" t="b"><v>1</v></c></row>
  </sheetData>
</worksheet>"""
    sh3 = """<?xml version="1.0" encoding="UTF-8"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <sheetData>
    <row r="1"><c r="A1" t="s"><v>7</v></c><c r="B1" t="s"><v>8</v></c></row>
    <row r="2"><c r="A2" t="s"><v>9</v></c><c r="B2"><v>-5000000</v></c></row>
    <row r="3"><c r="A3" t="inlineStr"><is><t>Year 1</t></is></c><c r="B3"><v>420000</v></c></row>
    <row r="4"><c r="A4" t="inlineStr"><is><t>Year 2</t></is></c><c r="B4"><v>435000</v></c></row>
    <row r="5"><c r="A5" t="inlineStr"><is><t>Year 5 Exit</t></is></c><c r="B5"><v>6450000</v></c></row>
  </sheetData>
</worksheet>"""
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/workbook.xml", wb)
        zf.writestr("xl/_rels/workbook.xml.rels", rels)
        zf.writestr("xl/sharedStrings.xml", sst)
        zf.writestr("xl/worksheets/sheet1.xml", sh1)
        zf.writestr("xl/worksheets/sheet2.xml", sh2)
        zf.writestr("xl/worksheets/sheet3.xml", sh3)


def _make_ic_memo_docx_template(path: Path) -> None:
    doc = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body>
    <w:p><w:r><w:t>Investment Committee Brief: {{property_</w:t></w:r><w:r><w:t>name}}</w:t></w:r></w:p>
    <w:tbl>
      <w:tr>
        <w:tc><w:p><w:r><w:t>Asking Price</w:t></w:r></w:p></w:tc>
        <w:tc><w:p><w:r><w:t>{{asking_price}}</w:t></w:r></w:p></w:tc>
      </w:tr>
      <w:tr>
        <w:tc><w:p><w:r><w:t>Going-In Cap Rate</w:t></w:r></w:p></w:tc>
        <w:tc><w:p><w:r><w:t>{{cap_rate}}</w:t></w:r></w:p></w:tc>
      </w:tr>
      <w:tr>
        <w:tc><w:p><w:r><w:t>Anchor Tenant</w:t></w:r></w:p></w:tc>
        <w:tc><w:p><w:r><w:t>{{anchor_tenant}}</w:t></w:r></w:p></w:tc>
      </w:tr>
    </w:tbl>
    <w:p><w:r><w:t>Analyst Note: {{analyst_note}}</w:t></w:r></w:p>
  </w:body>
</w:document>"""
    hdr = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:hdr xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:p><w:r><w:t>CONFIDENTIAL - {{property_name}}</w:t></w:r></w:p>
</w:hdr>"""
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", doc)
        zf.writestr("word/header1.xml", hdr)


def _call_bridge(name: str, args: dict) -> str:
    calls = type("C", (), {"done": lambda self: [{"id": "c1", "name": name, "args": json.dumps(args)}]})()
    return display_call.run(calls, "")[0]["result"]


def test_end_to_end_synthetic_deal_rehearsal(tmp_path, monkeypatch):
    fake_home = tmp_path / "crissa-home"
    monkeypatch.setattr(local_docs, "HOME", fake_home)
    monkeypatch.setattr(template_fill, "HOME", fake_home)
    monkeypatch.setenv("CRISSA_LOCAL_DOCS", "1")
    monkeypatch.setenv("CRISSA_TEMPLATE_TOOL", "1")
    monkeypatch.setenv("CRISSA_TOOL_LOADER", "1")
    monkeypatch.delenv("CRISSA_DOCS_ROOTS", raising=False)
    monkeypatch.delenv("CRISSA_TEMPLATE_OUT_DIR", raising=False)

    docs = local_docs.default_docs_dir()
    om_pdf = docs / "Harbor_Plaza_OM.pdf"
    pf_xlsx = docs / "Harbor_Plaza_ProForma.xlsx"
    ic_docx = docs / "IC_Memo_Template.docx"

    _make_pdf(om_pdf, [
        ["HARBOR MEDICAL PLAZA - OFFERING MEMORANDUM", "Market: Charleston, SC", "Asking Price: $16,000,000"],
        ["TENANT RENT ROLL", "Coastal Imaging: 18,500 SF, NNN through 2031-06-30", "Harbor Dental: 9,200 SF, NNN through 2029-12-31"],
        ["DEBT ASSUMPTIONS", "65% LTV ($10,400,000), 6.25% fixed, 30-year amortization"],
    ])
    _make_proforma_xlsx(pf_xlsx)
    _make_ic_memo_docx_template(ic_docx)

    local_docs.note_asker("bau", True)
    template_fill.note_asker("bau", True)

    # 1. Inspect & read multi-page PDF offering memo
    om_meta = _call_bridge("read_document", {"path": str(om_pdf), "list_only": True})
    assert "3 page(s)" in om_meta
    om_p3 = _call_bridge("read_document", {"path": str(om_pdf), "page_start": 3, "page_end": 3})
    assert "65% LTV" in om_p3 and "Charleston" not in om_p3

    # 2. Inspect & read multi-sheet Excel pro forma
    pf_meta = _call_bridge("read_document", {"path": str(pf_xlsx), "list_only": True})
    assert "Summary" in pf_meta and "RentRoll" in pf_meta and "5YrCashFlow" in pf_meta
    rr = _call_bridge("read_document", {"path": str(pf_xlsx), "sheet": "RentRoll"})
    assert "Coastal Imaging" in rr and "18500" in rr and "TRUE" in rr

    # 3. Inspect Word IC memo template (including split XML runs & header)
    insp = _call_bridge("fill_template", {"template_path": str(ic_docx), "inspect_only": True})
    for key in ("property_name", "asking_price", "cap_rate", "anchor_tenant", "analyst_note"):
        assert key in insp

    # 4. Fill Word template into single output folder (<HOME>/outputs) and verify read-back
    filled_msg = _call_bridge("fill_template", {
        "template_path": str(ic_docx),
        "output_name": "Harbor_Plaza_IC_Brief",
        "values": {
            "property_name": "Harbor Medical Plaza",
            "asking_price": "$16,000,000",
            "cap_rate": "6.50%",
            "anchor_tenant": "Coastal Imaging (18,500 SF)",
            "analyst_note": "Year 1 NOI $1,040,000; 100% NNN medical tenancy.",
        },
    })
    out_docx = fake_home / "outputs" / "Harbor_Plaza_IC_Brief.docx"
    assert out_docx.is_file()
    assert "filled 5 of 5" in filled_msg

    # Verify header1.xml also received the replacement and document.xml reads back cleanly
    with zipfile.ZipFile(out_docx, "r") as zf:
        assert "CONFIDENTIAL - Harbor Medical Plaza" in zf.read("word/header1.xml").decode("utf-8")
    read_back = local_docs.run("read_document", {"path": str(out_docx)}, roots=[fake_home / "outputs"])
    assert "Investment Committee Brief: Harbor Medical Plaza" in read_back
    assert "| Going-In Cap Rate | 6.50% |" in read_back
    assert "Coastal Imaging (18,500 SF)" in read_back

    # 5. Re-using the same output filename is refused and offers -2.docx
    dup = _call_bridge("fill_template", {
        "template_path": str(ic_docx),
        "output_name": "Harbor_Plaza_IC_Brief.docx",
        "values": {"property_name": "Overwrite Attempt"},
    })
    assert "never overwritten" in dup and "Harbor_Plaza_IC_Brief-2.docx" in dup
