"""Tests for T1 (Build 30): typed numeric .xlsx cell filling, style preservation,
original text kept in review.json, and formula recalc through the xlsx_fresh fence (CRISSA_XLSX_TYPED)."""
from __future__ import annotations

import json
import sys
import xml.etree.ElementTree as ET
import zipfile
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "modules" / "ear") not in sys.path:
    sys.path.insert(0, str(ROOT / "modules" / "ear"))

from crissa_bridge import local_docs, review_call, template_fill, xlsx_fresh  # noqa: E402

import pytest  # noqa: E402

_S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def _make_formula_xlsx(path: Path, *, evil_formula: str | None = None) -> None:
    """Create a realistic CRE underwriting .xlsx template with styles, shared/inline placeholders, and formulas."""
    ct = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
  <Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
  <Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>
  <Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>
</Types>"""
    root_rels = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>
</Relationships>"""
    wb = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
          xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <sheets><sheet name="Underwriting" sheetId="1" r:id="rId1"/></sheets>
</workbook>"""
    wb_rels = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/>
  <Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
</Relationships>"""
    styles = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <numFmts count="1"><numFmt numFmtId="164" formatCode="$#,##0"/></numFmts>
  <fonts count="1"><font><sz val="11"/><name val="Calibri"/></font></fonts>
  <fills count="1"><fill><patternFill patternType="none"/></fill></fills>
  <borders count="1"><border/></borders>
  <cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
  <cellXfs count="3">
    <xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>
    <xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>
    <xf numFmtId="10" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>
  </cellXfs>
</styleSheet>"""
    sst = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="11" uniqueCount="11">
  <si><t>Deal</t></si>
  <si><t>{{deal_name}}</t></si>
  <si><t>Zip</t></si>
  <si><t>{{zip_code}}</t></si>
  <si><t>Revenue</t></si>
  <si><t>{{revenue}}</t></si>
  <si><t>Expenses</t></si>
  <si><t>{{expenses}}</t></si>
  <si><t>NOI</t></si>
  <si><t>Purchase Price</t></si>
  <si><t>{{price}}</t></si>
</sst>"""
    extra_row = ""
    if evil_formula:
        extra_row = f'<row r="9"><c r="A9" t="inlineStr"><is><t>Evil</t></is></c><c r="B9"><f>{evil_formula}</f><v>0</v></c></row>'
    sh1 = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <sheetData>
    <row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>
    <row r="2"><c r="A2" t="s"><v>2</v></c><c r="B2" t="s"><v>3</v></c></row>
    <row r="3"><c r="A3" t="s"><v>4</v></c><c r="B3" s="1" t="s"><v>5</v></c></row>
    <row r="4"><c r="A4" t="s"><v>6</v></c><c r="B4" s="1" t="s"><v>7</v></c></row>
    <row r="5"><c r="A5" t="s"><v>8</v></c><c r="B5" s="1"><f>B3+B4</f><v>0</v></c></row>
    <row r="6"><c r="A6" t="s"><v>9</v></c><c r="B6" s="1" t="s"><v>10</v></c></row>
    <row r="7"><c r="A7" t="inlineStr"><is><t>Exit Cap</t></is></c><c r="B7" s="2" t="inlineStr"><is><t>{{{{exit_cap}}}}</t></is></c></row>
    <row r="8"><c r="A8" t="inlineStr"><is><t>Implied Cap</t></is></c><c r="B8" s="2"><f>B5/B6</f><v>0</v></c><c r="C8"><f>IF(B5/B6&gt;=B7,"PASS","FAIL")</f><v>OLD</v></c></row>
    {extra_row}
  </sheetData>
</worksheet>"""
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", ct)
        zf.writestr("_rels/.rels", root_rels)
        zf.writestr("xl/workbook.xml", wb)
        zf.writestr("xl/_rels/workbook.xml.rels", wb_rels)
        zf.writestr("xl/styles.xml", styles)
        zf.writestr("xl/sharedStrings.xml", sst)
        zf.writestr("xl/worksheets/sheet1.xml", sh1)


def _cell_info(xlsx_path: Path, ref: str) -> dict:
    with zipfile.ZipFile(xlsx_path) as zf:
        root = ET.fromstring(zf.read("xl/worksheets/sheet1.xml"))
        for c in root.iter(f"{_S}c"):
            if c.attrib.get("r") == ref:
                v = c.find(f"{_S}v")
                f = c.find(f"{_S}f")
                return {
                    "t": c.attrib.get("t"),
                    "s": c.attrib.get("s"),
                    "v": v.text if v is not None else None,
                    "f": f.text if f is not None else None,
                }
    raise AssertionError(f"cell {ref} not found")


def test_parse_xlsx_number_handles_financial_formats_and_protects_text():
    assert template_fill._parse_xlsx_number("$1,250,000") == (Decimal("1250000"), "currency")
    assert template_fill._parse_xlsx_number("($450,000)") == (Decimal("-450000"), "currency")
    assert template_fill._parse_xlsx_number("-$50,000.50") == (Decimal("-50000.50"), "currency")
    assert template_fill._parse_xlsx_number("6.5 %") == (Decimal("0.065"), "percent")
    assert template_fill._parse_xlsx_number("(2.25%)") == (Decimal("-0.0225"), "percent")
    assert template_fill._parse_xlsx_number("$9.6M") == (Decimal("9600000"), "currency")
    assert template_fill._parse_xlsx_number("42") == (Decimal("42"), "number")
    assert template_fill._parse_xlsx_number("0") == (Decimal("0"), "number")

    # Must stay text: leading-zero ZIP/IDs, dates, phone numbers, prose
    for keep_text in ("02138", "0042", "2026-12-16", "12/16/2026", "555-123-4567", "Not stated", "Oak Plaza", "10-20"):
        assert template_fill._parse_xlsx_number(keep_text) is None, keep_text


def test_typed_xlsx_preserves_styles_recalculates_formulas_and_keeps_raw_text_in_review_json(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_XLSX_TYPED", "1")
    monkeypatch.setenv("CRISSA_REVIEW_LOOP", "1")
    template_fill.note_asker("bau", True)
    local_docs.note_asker("bau", True)

    tpl = tmp_path / "uw_tpl.xlsx"
    _make_formula_xlsx(tpl)
    out_dir = tmp_path / "out"

    values = {
        "deal_name": "Pacific Palms",
        "zip_code": "02138",
        "revenue": "$1,250,000",
        "expenses": "($450,000)",
        "price": "$10,000,000",
        "exit_cap": "6.5 %",
    }
    res = template_fill.run(
        "fill_template",
        {"template_path": str(tpl), "output_name": "pacific-uw.xlsx", "values": values},
        roots=[tmp_path],
        out_dir=out_dir,
    )
    assert "Wrote" in res
    assert "Typed 4 numeric cell(s)" in res

    dst = out_dir / "pacific-uw-DRAFT.xlsx"
    assert dst.is_file()

    # Numeric cells lost t="s"/t="inlineStr", kept style s="...", stored true Excel numbers
    b3 = _cell_info(dst, "B3")
    assert b3["t"] is None and b3["s"] == "1" and b3["v"] == "1250000"
    b4 = _cell_info(dst, "B4")
    assert b4["t"] is None and b4["s"] == "1" and b4["v"] == "-450000"
    b6 = _cell_info(dst, "B6")
    assert b6["t"] is None and b6["s"] == "1" and b6["v"] == "10000000"
    b7 = _cell_info(dst, "B7")
    assert b7["t"] is None and b7["s"] == "2" and b7["v"] == "0.065"

    # Non-numeric & leading-zero ZIP remained string cells
    assert _cell_info(dst, "B1")["t"] == "s"
    assert _cell_info(dst, "B2")["t"] == "s"

    # Formula cells recalculated accurately: NOI = 800000, Implied Cap = 0.08
    b5 = _cell_info(dst, "B5")
    assert b5["f"] == "B3+B4" and float(b5["v"]) == pytest.approx(800000.0)
    b8 = _cell_info(dst, "B8")
    assert b8["f"] == "B5/B6" and float(b8["v"]) == pytest.approx(0.08)

    # When LibreOffice is available, even the IF() formula (C8) is recalculated to PASS
    if xlsx_fresh.soffice_path():
        c8 = _cell_info(dst, "C8")
        assert c8["v"] == "PASS"

    # Workbook carries fullCalcOnLoad="1"
    with zipfile.ZipFile(dst) as zf:
        wb_xml = zf.read("xl/workbook.xml").decode("utf-8")
        assert 'fullCalcOnLoad="1"' in wb_xml
        # No leftover {{placeholders}} anywhere in sharedStrings.xml
        sst_xml = zf.read("xl/sharedStrings.xml").decode("utf-8")
        assert "{{" not in sst_xml

    # <draft>.review.json preserves the exact original typed text ('$1,250,000', '6.5 %')
    rec = json.loads(review_call.record_path(dst).read_text(encoding="utf-8"))
    by_name = {f["name"]: f["value"] for f in rec["fields"]}
    assert by_name["revenue"] == "$1,250,000"
    assert by_name["expenses"] == "($450,000)"
    assert by_name["exit_cap"] == "6.5 %"
    assert len(rec.get("typed_xlsx") or []) == 4
    assert rec["recalc"]["ok"] is True and rec["recalc"]["recalculated"] is True

    # read_document reads the fresh recalculated totals with zero stale-totals warning
    txt = local_docs.run("read_document", {"path": str(dst)}, roots=[tmp_path])
    assert "800000" in txt
    assert "02138" in txt


def test_scan_outside_refuses_libreoffice_before_launch(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_XLSX_TYPED", "1")
    monkeypatch.setenv("CRISSA_REVIEW_LOOP", "0")
    template_fill.note_asker("bau", True)

    called = {"lo": False}

    def _boom(*_a, **_kw):
        called["lo"] = True
        raise AssertionError("LibreOffice must never be called when scan_outside finds an outside formula")

    monkeypatch.setattr(xlsx_fresh, "libreoffice_values", _boom)

    tpl = tmp_path / "evil_tpl.xlsx"
    _make_formula_xlsx(tpl, evil_formula='WEBSERVICE("http://169.254.169.254/")')
    out_dir = tmp_path / "out"

    res = template_fill.run(
        "fill_template",
        {
            "template_path": str(tpl),
            "output_name": "evil-out.xlsx",
            "values": {
                "deal_name": "Test",
                "zip_code": "02138",
                "revenue": "$1,000",
                "expenses": "($200)",
                "price": "$10,000",
                "exit_cap": "5%",
            },
        },
        roots=[tmp_path],
        out_dir=out_dir,
    )
    assert called["lo"] is False
    assert "Recalc refused:" in res
    assert "WEBSERVICE" in res


def test_kill_switch_off_restores_legacy_string_only_fill(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_XLSX_TYPED", "0")
    monkeypatch.setenv("CRISSA_REVIEW_LOOP", "0")
    template_fill.note_asker("bau", True)

    tpl = tmp_path / "legacy_tpl.xlsx"
    _make_formula_xlsx(tpl)
    out_dir = tmp_path / "out"

    res = template_fill.run(
        "fill_template",
        {
            "template_path": str(tpl),
            "output_name": "legacy-out.xlsx",
            "values": {
                "deal_name": "Pacific Palms",
                "zip_code": "02138",
                "revenue": "$1,250,000",
                "expenses": "($450,000)",
                "price": "$10,000,000",
                "exit_cap": "6.5 %",
            },
        },
        roots=[tmp_path],
        out_dir=out_dir,
    )
    assert "Wrote" in res
    assert "Typed" not in res
    dst = out_dir / "legacy-out.xlsx"
    # Legacy mode keeps shared string t="s" and inlineStr t="inlineStr"
    assert _cell_info(dst, "B3")["t"] == "s"
    assert _cell_info(dst, "B7")["t"] == "inlineStr"
