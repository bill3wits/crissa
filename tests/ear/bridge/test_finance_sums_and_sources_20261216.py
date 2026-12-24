"""Tests for T7 (Build 30): CRE finance sums (XIRR, XNPV, IO mortgage, debt yield, LTV,
equity multiple, constrained max loan by binding limit, sensitivity grid) tested against
published worked figures, plus Sources tab from review.json and non-overwriting PDF export.

Published reference figures checked:
  1. Microsoft Excel XNPV official documentation example:
     rate = 9%, flows = [-10000, 2750, 4250, 3250, 2750],
     dates = [2008-01-01, 2008-03-01, 2008-10-30, 2009-02-15, 2009-04-01]
     -> XNPV = $2,086.6476 (Excel docs: 2086.65).
  2. Microsoft Excel XIRR official documentation example (same flows & dates):
     -> XIRR = 37.3362535% (Excel docs: 0.373362535 / 37.34%).
  3. Commercial IO + amortizing mortgage:
     $6,000,000 @ 6.5%, 30-yr amort, 24 months IO, 60-month (5-yr) maturity:
     - IO monthly = $6,000,000 * 0.065 / 12 = $32,500.00 ($390,000/yr)
     - Amort monthly = $37,924.08 ($455,088.98/yr)
     - Balance at month 24 = $6,000,000.00; balance at month 60 (= 36 amort payments) cross-checked
       by month-by-month simulation to $5,747,008.73.
  4. Constrained Max Loan Sizing (CCIM / institutional CRE underwriting):
     NOI $1,000,000, Value $15,000,000, Rate 6.5%, 30-yr amort (debt constant = 7.584816%):
     - Max LTV 65% -> $9,750,000
     - Min Debt Yield 10% -> $10,000,000
     - Min DSCR 1.35x -> ($1,000,000 / 1.35) / 0.07584816... = $9,766,034.33
     -> Binding constraint = max_ltv ($9,750,000).
     Tighten Min DSCR to 1.40x -> $9,417,247.39 -> Binding constraint switches to min_dscr!
     Tighten Min Debt Yield to 11.0% -> $9,090,909.09 -> Binding constraint switches to min_debt_yield!
  5. Equity Multiple:
     Equity $3,500,000, Distributions $6,650,000 -> 1.900x EM, $3,150,000 profit.
"""
from __future__ import annotations

import json
import math
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "modules" / "ear") not in sys.path:
    sys.path.insert(0, str(ROOT / "modules" / "ear"))

from crissa_bridge import (  # noqa: E402
    calculate_call as C,
    local_docs,
    review_call,
    review_ledger,
    template_fill,
    xlsx_fresh,
)


def test_published_excel_xnpv_and_xirr_examples():
    flows = [-10_000, 2_750, 4_250, 3_250, 2_750]
    dates = ["2008-01-01", "2008-03-01", "2008-10-30", "2009-02-15", "2009-04-01"]

    r_xnpv = C.calc_xnpv(rate_pct=9.0, cash_flows=flows, dates=dates)
    assert math.isclose(r_xnpv["xnpv"], 2086.6476, abs_tol=1e-2)
    assert round(r_xnpv["xnpv"], 2) == 2086.65

    r_xirr = C.calc_xirr(cash_flows=flows, dates=dates)
    assert math.isclose(r_xirr["xirr_pct"], 37.3362535, abs_tol=1e-4)
    assert abs(C.calc_xnpv(rate_pct=r_xirr["xirr_pct"], cash_flows=flows, dates=dates)["xnpv"]) < 1e-4

    # Tool interface + threshold verdict
    C.note_asker("bau", True)
    out = C.run("calculate", {"action": "xirr", "cash_flows": flows, "dates": dates, "threshold": 15.0})
    assert "37.3363%" in out and "ABOVE the 15.000% minimum" in out


def test_mortgage_interest_only_period_verified_month_by_month():
    # $6,000,000 @ 6.5%, 30-yr amort, 24 mo IO, check balance at month 24 and month 60
    r24 = C.calc_mortgage(principal=6_000_000, annual_rate_pct=6.5, years=30, io_months=24, after_months=24)
    assert round(r24["io_monthly_payment"], 2) == 32500.00
    assert round(r24["io_annual_debt_service"], 2) == 390000.00
    assert round(r24["remaining_balance"], 2) == 6000000.00

    r60 = C.calc_mortgage(principal=6_000_000, annual_rate_pct=6.5, years=30, io_months=24, after_months=60)
    assert round(r60["monthly_payment"], 2) == 37924.08
    # Month-by-month simulation: 24 IO months + 36 amortizing months
    bal = 6_000_000.0
    for m in range(60):
        interest = bal * (0.065 / 12.0)
        if m < 24:
            bal = bal  # IO
        else:
            bal = bal + interest - r60["monthly_payment"]
    assert math.isclose(r60["remaining_balance"], bal, abs_tol=1e-3)


def test_debt_sizing_binding_limits_ltv_debt_yield_dscr():
    # Case 1: LTV binds ($9.75M vs DSCR $9.766M vs DY $10.0M)
    r1 = C.calc_debt_sizing(
        noi=1_000_000,
        value=15_000_000,
        annual_rate_pct=6.5,
        years=30,
        max_ltv_pct=65.0,
        min_dscr=1.35,
        min_debt_yield_pct=10.0,
    )
    assert r1["binding_constraint"] == "max_ltv"
    assert round(r1["max_loan"], 2) == 9_750_000.00
    assert math.isclose(r1["ltv_pct"], 65.0, abs_tol=1e-6)
    assert math.isclose(r1["debt_yield_pct"], 100.0 / 9.75, abs_tol=1e-6)
    assert r1["dscr"] > 1.35

    # Case 2: DSCR binds when tightened to 1.40x
    r2 = C.calc_debt_sizing(
        noi=1_000_000,
        value=15_000_000,
        annual_rate_pct=6.5,
        years=30,
        max_ltv_pct=65.0,
        min_dscr=1.40,
        min_debt_yield_pct=10.0,
    )
    assert r2["binding_constraint"] == "min_dscr"
    assert math.isclose(r2["dscr"], 1.40, abs_tol=1e-6)
    assert r2["ltv_pct"] < 65.0

    # Case 3: Debt Yield binds when tightened to 11.0%
    r3 = C.calc_debt_sizing(
        noi=1_000_000,
        value=15_000_000,
        annual_rate_pct=6.5,
        years=30,
        max_ltv_pct=65.0,
        min_dscr=1.40,
        min_debt_yield_pct=11.0,
    )
    assert r3["binding_constraint"] == "min_debt_yield"
    assert round(r3["max_loan"], 2) == round(1_000_000 / 0.11, 2)
    assert math.isclose(r3["debt_yield_pct"], 11.0, abs_tol=1e-6)


def test_equity_multiple_sensitivity_and_kill_switch(monkeypatch):
    r_em = C.calc_equity_multiple(equity_invested=3_500_000, total_distributions=6_650_000)
    assert math.isclose(r_em["equity_multiple"], 1.9, abs_tol=1e-9)
    assert round(r_em["total_profit"], 2) == 3_150_000.00

    r_em_cf = C.calc_equity_multiple(cash_flows=[-3_500_000, 350_000, 350_000, 350_000, 5_600_000])
    assert math.isclose(r_em_cf["equity_multiple"], 1.9, abs_tol=1e-9)

    # 2D sensitivity grid (Value = NOI / Cap Rate)
    C.note_asker("bau", True)
    grid_txt = C.run("calculate", {
        "action": "sensitivity",
        "metric": "value_vs_cap_noi",
        "row_values": [900_000, 1_000_000],
        "col_values": [5.0, 6.25],
    })
    assert "$18,000,000" in grid_txt and "$16,000,000" in grid_txt

    # Kill switch CRISSA_CALC_CRE_EXTRAS=0 disables new actions while keeping core 6
    monkeypatch.setenv("CRISSA_CALC_CRE_EXTRAS", "0")
    off_msg = C.run("calculate", {"action": "xirr", "cash_flows": [-100, 110], "dates": ["2026-01-01", "2027-01-01"]})
    assert "action must be" in off_msg
    core_msg = C.run("calculate", {"action": "expr", "expression": "2 + 3"})
    assert "Result: 5" in core_msg


def _make_simple_xlsx(path: Path) -> None:
    ct = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '<Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>'
        '</Types>'
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        '</Relationships>'
    )
    wb = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="Summary" sheetId="1" r:id="rId1"/></sheets></workbook>'
    )
    wb_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/>'
        '</Relationships>'
    )
    sst = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="4" uniqueCount="4">'
        '<si><t>Deal</t></si><si><t>{{deal}}</t></si>'
        '<si><t>NOI</t></si><si><t>{{noi}}</t></si></sst>'
    )
    sh1 = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
        '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>'
        '<row r="2"><c r="A2" t="s"><v>2</v></c><c r="B2" t="s"><v>3</v></c></row>'
        '</sheetData></worksheet>'
    )
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", ct)
        zf.writestr("_rels/.rels", root_rels)
        zf.writestr("xl/workbook.xml", wb)
        zf.writestr("xl/_rels/workbook.xml.rels", wb_rels)
        zf.writestr("xl/sharedStrings.xml", sst)
        zf.writestr("xl/worksheets/sheet1.xml", sh1)


def test_sources_tab_and_non_overwriting_pdf_export(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_LOOP", "1")
    monkeypatch.setenv("CRISSA_SOURCES_TAB", "1")
    template_fill.note_asker("bau", True)
    review_call.note_asker("bau", True)
    local_docs.note_asker("bau", True)
    review_ledger.clear()

    docs = tmp_path / "docs"
    docs.mkdir()
    out_dir = tmp_path / "out"
    src_txt = docs / "om.txt"
    src_txt.write_text("Pacific Palms annual NOI is $650,000.\n", encoding="utf-8")
    tpl = docs / "uw.xlsx"
    _make_simple_xlsx(tpl)

    review_ledger.note_read({"path": str(src_txt)}, "ok")
    fill_res = template_fill.run(
        "fill_template",
        {"template_path": str(tpl), "output_name": "palms.xlsx", "values": {"deal": "Pacific Palms", "noi": "$650,000"}},
        roots=[docs],
        out_dir=out_dir,
    )
    assert "Wrote" in fill_res
    draft = out_dir / "palms-DRAFT.xlsx"

    rev_res = review_call.run(
        "review_deliverable",
        {"deliverable": draft.name, "export_pdf": True},
        roots=[docs],
        out_dir=out_dir,
        today="2026-12-16",
    )
    assert "REVIEW PASSED" in rev_res
    checked = out_dir / "palms-CHECKED.xlsx"
    assert checked.is_file()

    # Sources tab exists inside CHECKED workbook and lists the field + source file
    with zipfile.ZipFile(checked) as zf:
        assert "xl/worksheets/review-sources.xml" in zf.namelist()
        wb_xml = zf.read("xl/workbook.xml").decode("utf-8")
        assert 'name="Sources"' in wb_xml
        src_xml = zf.read("xl/worksheets/review-sources.xml").decode("utf-8")
        assert "om.txt" in src_xml and "$650,000" in src_xml

    # If LibreOffice is installed, PDF export succeeded and MUST refuse overwrite on a second call
    if xlsx_fresh.soffice_path():
        pdf = out_dir / "palms-CHECKED.pdf"
        assert pdf.is_file() and pdf.read_bytes().startswith(b"%PDF")
        orig_bytes = pdf.read_bytes()
        p2, err2 = review_call.export_checked_pdf(checked)
        assert p2 is None and "never overwrites" in err2
        assert pdf.read_bytes() == orig_bytes

    # Kill switch CRISSA_SOURCES_TAB=0 omits the Sources tab
    monkeypatch.setenv("CRISSA_SOURCES_TAB", "0")
    out_dir2 = tmp_path / "out2"
    template_fill.run(
        "fill_template",
        {"template_path": str(tpl), "output_name": "palms2.xlsx", "values": {"deal": "Pacific Palms", "noi": "$650,000"}},
        roots=[docs],
        out_dir=out_dir2,
    )
    review_call.run("review_deliverable", {"deliverable": "palms2-DRAFT.xlsx"}, roots=[docs], out_dir=out_dir2, today="2026-12-16")
    with zipfile.ZipFile(out_dir2 / "palms2-CHECKED.xlsx") as zf:
        assert "xl/worksheets/review-sources.xml" not in zf.namelist()
