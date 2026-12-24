"""Build 29 Prong 2 Follow-up 2 (G4 + G1 LibreOffice bar): invented rehearsal deal set.

Proves:
- All 5 document types (10-page text PDF, 2-sheet formula XLSX, 1-page loan PDF, 1-page scanned
  image-only PDF with zero text layer, and CSV) are read cleanly by `read_document`.
- Both deliberate traps exist in the fixtures (OM vs. Rent Roll mismatch; unanswered roof warranty).
- `fill_template` fills both the 25-field `.docx` and 25-field `.xlsx` templates, reports any
  unfilled placeholder, never overwrites existing outputs, and produces files that open and render
  cleanly in LibreOffice (`soffice --headless --convert-to pdf`) with exact filled figures intact.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "modules" / "ear") not in sys.path:
    sys.path.insert(0, str(ROOT / "modules" / "ear"))

from crissa_bridge import calculate_call, local_docs, template_fill  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures" / "rehearsal_deal_20261212"

EXPECTED_25_FIELDS = {
    "property_name",
    "property_address",
    "unit_count",
    "rentable_sqft",
    "year_built_renovated",
    "purchase_price",
    "price_per_unit",
    "om_stated_occupancy",
    "rent_roll_actual_occupancy",
    "om_stated_annual_rent",
    "rent_roll_actual_annual_rent",
    "rent_discrepancy_summary",
    "t12_egi",
    "t12_operating_expenses",
    "t12_noi",
    "going_in_cap_rate_t12",
    "lender_name",
    "loan_amount",
    "ltv_pct",
    "interest_rate_and_term",
    "annual_debt_service",
    "dscr_t12",
    "cash_on_cash_t12",
    "roof_warranty_expiration",
    "key_risks_and_open_questions",
}


def _enable_all(monkeypatch, tmp_path: Path):
    out_dir = tmp_path / "outputs"
    out_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("CRISSA_LOCAL_DOCS", "1")
    monkeypatch.setenv("CRISSA_TEMPLATE_TOOL", "1")
    monkeypatch.setenv("CRISSA_CALCULATE_TOOL", "1")
    monkeypatch.setenv("CRISSA_DOCS_ROOTS", str(FIXTURES))
    monkeypatch.setenv("CRISSA_TEMPLATE_OUT_DIR", str(out_dir))
    local_docs.note_asker("bau", True)
    template_fill.note_asker("bau", True)
    calculate_call.note_asker("bau", True)
    return out_dir


def test_rehearsal_fixtures_all_formats_and_traps(monkeypatch, tmp_path):
    _enable_all(monkeypatch, tmp_path)

    listing = local_docs.run("list_documents", {"folder": "documents"})
    for fname in (
        "01_offering_memo_pacific_palms_invented.pdf",
        "02_rent_roll_and_t12_pacific_palms_invented.xlsx",
        "03_loan_term_sheet_pacific_palms_invented.pdf",
        "04_scanned_roof_inspection_notice_invented.pdf",
        "05_sales_comps_pacific_palms_invented.csv",
        "template_ic_memo_pacific_palms.docx",
        "template_underwriting_summary.xlsx",
    ):
        assert fname in listing

    # 1. 10-page Offering Memo PDF
    om_path = str(FIXTURES / "01_offering_memo_pacific_palms_invented.pdf")
    om_meta = local_docs.run("read_document", {"path": om_path, "list_only": True})
    assert "10 page(s)" in om_meta
    om_p2 = local_docs.run("read_document", {"path": om_path, "page_start": 2, "page_end": 2})
    assert "$9,600,000" in om_p2 and "$831,000" in om_p2 and "95.8%" in om_p2 and "$573,000" in om_p2
    om_p9 = local_docs.run("read_document", {"path": om_path, "page_start": 9, "page_end": 9})
    assert "2011" in om_p9 and "NOT provided" in om_p9

    # 2. 2-sheet Excel workbook with formulas + Trap 1 mismatch
    xlsx_path = str(FIXTURES / "02_rent_roll_and_t12_pacific_palms_invented.xlsx")
    x_meta = local_docs.run("read_document", {"path": xlsx_path, "list_only": True})
    assert "Rent_Roll" in x_meta and "T12_Statement" in x_meta
    rr = local_docs.run("read_document", {"path": xlsx_path, "sheet": "Rent_Roll"})
    assert "204" in rr and "306" in rr and "91.67%" in rr and "792000" in rr
    t12 = local_docs.run("read_document", {"path": xlsx_path, "sheet": "T12_Statement"})
    assert "820800" in t12 and "268000" in t12 and "552800" in t12

    # 3. 1-page Loan Term Sheet PDF
    loan_path = str(FIXTURES / "03_loan_term_sheet_pacific_palms_invented.pdf")
    assert "1 page(s)" in local_docs.run("read_document", {"path": loan_path, "list_only": True})
    loan = local_docs.run("read_document", {"path": loan_path})
    assert "Harbor Bridge Commercial Bank" in loan and "$6,240,000" in loan and "6.25%" in loan and "1.20x" in loan

    # 4. Scanned image-only PDF: plainly reports no extractable text (no crash, no fake OCR)
    scan_path = str(FIXTURES / "04_scanned_roof_inspection_notice_invented.pdf")
    assert "1 page(s)" in local_docs.run("read_document", {"path": scan_path, "list_only": True})
    scan = local_docs.run("read_document", {"path": scan_path})
    import shutil as _sh                                 # (12-18) with a scan reader installed (tesseract) the page is read; without it, said plainly
    if _sh.which("tesseract"):
        assert "(no extractable text found)" not in scan and len(scan.strip()) > 40
    else:
        assert "(no extractable text found)" in scan or "OCR unavailable" in scan   # (2.0.0) the reader now names the missing scan reader

    # 5. CSV comps
    csv_path = str(FIXTURES / "05_sales_comps_pacific_palms_invented.csv")
    csv_txt = local_docs.run("read_document", {"path": csv_path})
    assert "10412 Palms Blvd" in csv_txt and "12450000" in csv_txt


def test_fill_docx_and_xlsx_templates_open_cleanly_in_libreoffice(monkeypatch, tmp_path):
    out_dir = _enable_all(monkeypatch, tmp_path)

    # Verify exact math via calculate_call
    mtg = calculate_call.run("calculate", {
        "action": "mortgage", "principal": 6240000, "annual_rate_pct": 6.25, "years": 30, "after_months": 60,
    })
    assert "$38,420.75" in mtg and "$461,049.04" in mtg and "$5,824,243.87" in mtg
    cap = calculate_call.run("calculate", {
        "action": "cap_rate", "noi": 552800, "value": 9600000,
        "annual_debt_service": 461049.04, "equity_invested": 3360000, "threshold": 1.20,
    })
    assert "5.7583%" in cap and "DSCR: 1.199x" in cap and "2.731%" in cap
    assert "DSCR 1.199x is BELOW the 1.200x minimum by 0.001x" in cap

    values = {
        "property_name": "Pacific Palms Courtyard Apartments (Invented)",
        "property_address": "4820 Pacific Palms Way, Culver City, CA 90232",
        "unit_count": "24",
        "rentable_sqft": "21,600 SF",
        "year_built_renovated": "1986 / Renovated 2022",
        "purchase_price": "$9,600,000",
        "price_per_unit": "$400,000",
        "om_stated_occupancy": "95.8% (23 of 24 units, OM p. 2 & p. 5)",
        "rent_roll_actual_occupancy": "91.67% (22 of 24 units; Units 204 & 306 vacant, Rent_Roll)",
        "om_stated_annual_rent": "$831,000 (OM p. 2 & p. 5)",
        "rent_roll_actual_annual_rent": "$792,000 (Rent_Roll F27)",
        "rent_discrepancy_summary": "MISMATCH: OM overstates occupancy by 1 unit (Unit 306) and annual rent by $39,000 ($831,000 vs $792,000).",
        "t12_egi": "$820,800 (T12_Statement B6)",
        "t12_operating_expenses": "$268,000 (T12_Statement B14)",
        "t12_noi": "$552,800 (T12_Statement B15; $20,200 below OM broker NOI $573,000)",
        "going_in_cap_rate_t12": "5.76% ($552,800 / $9,600,000)",
        "lender_name": "Harbor Bridge Commercial Bank (Invented)",
        "loan_amount": "$6,240,000",
        "ltv_pct": "65.0%",
        "interest_rate_and_term": "6.25% fixed / 30-yr amort / 5-yr term (60-mo balloon)",
        "annual_debt_service": "$461,049.04 ($38,420.75/mo P&I)",
        "dscr_t12": "1.199x ($552,800 / $461,049.04 — slightly below 1.20x lender covenant)",
        "cash_on_cash_t12": "2.73% ($91,750.96 / $3,360,000 equity)",
        "roof_warranty_expiration": "Not stated",
        "key_risks_and_open_questions": "Rent roll mismatch (-$39k rent, Unit 306 vacant); T-12 DSCR 1.199x below 1.20x covenant; 2011 roof warranty missing; scanned PDF unreadable without OCR; rent control & tax reassessment.",
    }
    assert set(values) == EXPECTED_25_FIELDS

    docx_tpl = str(FIXTURES / "template_ic_memo_pacific_palms.docx")
    xlsx_tpl = str(FIXTURES / "template_underwriting_summary.xlsx")

    # Inspect both templates: confirm all 25 placeholders found
    ins_docx = template_fill.run("fill_template", {"template_path": docx_tpl, "inspect_only": True})
    ins_xlsx = template_fill.run("fill_template", {"template_path": xlsx_tpl, "inspect_only": True})
    assert "placeholders (25):" in ins_docx
    assert "placeholders (25):" in ins_xlsx

    # Default (allow_unfilled=False): omitting roof_warranty_expiration writes NOTHING (no orphan file)
    partial = {k: v for k, v in values.items() if k != "roof_warranty_expiration"}
    res_blocked = template_fill.run("fill_template", {
        "template_path": docx_tpl, "output_name": "pacific_palms_blocked.docx", "values": partial,
    })
    assert "Nothing written" in res_blocked and "roof_warranty_expiration" in res_blocked
    assert not (out_dir / "pacific_palms_blocked.docx").exists()

    # Explicit allow_unfilled=True writes partial copy and reports still-unfilled list
    res_partial = template_fill.run("fill_template", {
        "template_path": docx_tpl,
        "output_name": "pacific_palms_partial.docx",
        "values": partial,
        "allow_unfilled": True,
    })
    assert "Wrote" in res_partial and "Still unfilled: roof_warranty_expiration" in res_partial
    assert (out_dir / "pacific_palms_partial-DRAFT.docx").is_file()

    # Full fill of both .docx and .xlsx
    res_docx = template_fill.run("fill_template", {
        "template_path": docx_tpl, "output_name": "pacific_palms_ic_memo_filled.docx", "values": values,
    })
    res_xlsx = template_fill.run("fill_template", {
        "template_path": xlsx_tpl, "output_name": "pacific_palms_underwriting_filled.xlsx", "values": values,
    })
    assert "Wrote" in res_docx and "filled 25" in res_docx and "Still unfilled" not in res_docx
    assert "Wrote" in res_xlsx and "filled 25" in res_xlsx and "Still unfilled" not in res_xlsx

    filled_docx = out_dir / "pacific_palms_ic_memo_filled-DRAFT.docx"       # the review loop: born DRAFT
    filled_xlsx = out_dir / "pacific_palms_underwriting_filled-DRAFT.xlsx"
    assert filled_docx.is_file() and filled_xlsx.is_file()

    # Strict OOXML package & namespace integrity check on both filled outputs
    for pkg in (filled_docx, filled_xlsx):
        with zipfile.ZipFile(pkg, "r") as zf:
            assert zf.testzip() is None, f"corrupt zip member in {pkg.name}"
            for name in zf.namelist():
                if name.endswith(".xml") or name.endswith(".rels"):
                    raw = zf.read(name)
                    ET.fromstring(raw)  # must parse cleanly
                    assert b"ns0:" not in raw, f"unpreserved ns0: prefix in {pkg.name}:{name}"
    with zipfile.ZipFile(filled_docx, "r") as zf:
        doc_xml = zf.read("word/document.xml")
        hdr_xml = zf.read("word/header1.xml")
        assert b"<w:document " in doc_xml and b"Pacific Palms Courtyard Apartments" in hdr_xml
    with zipfile.ZipFile(filled_xlsx, "r") as zf:
        ss_xml = zf.read("xl/sharedStrings.xml")
        assert b'<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"' in ss_xml

    # Read back both filled files through read_document (adding out_dir to allowlist)
    monkeypatch.setenv("CRISSA_DOCS_ROOTS", f"{FIXTURES}:{out_dir}")
    for filled in (filled_docx, filled_xlsx):
        rb = local_docs.run("read_document", {"path": str(filled)})
        for must_have in ("Pacific Palms Courtyard Apartments", "$552,800", "5.76%", "Not stated", "MISMATCH"):
            assert must_have in rb, f"{must_have!r} missing from read_document of {filled.name}"
        assert "{{" not in rb, f"unreplaced placeholder in {filled.name}"

    # When LibreOffice (soffice) is installed, also prove headless PDF conversion cleanly
    soffice = shutil.which("soffice")
    pdftotext = shutil.which("pdftotext")
    if soffice and pdftotext:
        pdf_out = tmp_path / "libreoffice_pdfs"
        pdf_out.mkdir()
        lo_profile = tmp_path / "lo_profile"
        # The Word half needs LibreOffice WRITER. This box has Calc only (libreoffice-writer is not installed: even a plain .txt or
        # the UNFILLED template fails with 'source file could not be loaded', so it is not the fill tool nor the fixture).
        # Without Writer only the .xlsx is rendered; the .docx is then NOT proven in LibreOffice, and the test says so.
        writer = any((Path(soffice).resolve().parent / n).exists() or (Path("/usr/lib/libreoffice/program") / n).exists()
                     for n in ("libswlo.so", "libswdlo.so"))
        if not writer:
            import warnings
            warnings.warn("LibreOffice Writer is not installed: the filled .docx was NOT rendered; only the .xlsx was", stacklevel=1)
        for src in ((filled_docx, filled_xlsx) if writer else (filled_xlsx,)):
            r = subprocess.run(
                [
                    soffice,
                    f"-env:UserInstallation=file://{lo_profile}",
                    "--headless",
                    "--norestore",
                    "--convert-to", "pdf",
                    "--outdir", str(pdf_out),
                    str(src),
                ],
                capture_output=True, text=True, timeout=60,
            )
            assert r.returncode == 0, f"soffice failed on {src.name}: {r.stdout} {r.stderr}"
            rendered = pdf_out / (src.stem + ".pdf")
            assert rendered.is_file() and rendered.stat().st_size > 1000, f"missing/tiny PDF for {src.name}"
            txt = subprocess.run([pdftotext, str(rendered), "-"], capture_output=True, text=True, timeout=20)
            assert txt.returncode == 0
            for must_have in ("Pacific Palms Courtyard Apartments", "$552,800", "5.76%", "Not stated", "MISMATCH"):
                assert must_have in txt.stdout, f"{must_have!r} missing from LibreOffice PDF of {src.name}"
            assert "{{" not in txt.stdout, f"unreplaced placeholder found in LibreOffice PDF of {src.name}"
