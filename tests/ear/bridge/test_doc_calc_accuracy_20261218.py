"""b30 18 Dec: document + calculator accuracy (percent cells, dates, content controls, number text, label-aware tracing)."""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import calculate_call as C, local_docs, review_call, template_fill  # noqa: E402

NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"


def _book(path: Path, rows_xml: str) -> None:
    styles = ('<?xml version="1.0"?><styleSheet xmlns="%s"><numFmts count="1"><numFmt numFmtId="165" formatCode="0.00%%"/>'
              '</numFmts><cellXfs count="4"><xf numFmtId="0"/><xf numFmtId="14"/><xf numFmtId="165"/><xf numFmtId="9"/></cellXfs>'
              '</styleSheet>' % NS)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/workbook.xml", '<?xml version="1.0"?><workbook xmlns="%s" xmlns:r="http://schemas.openxmlformats.org/'
                   'officeDocument/2006/relationships"><sheets><sheet name="S" sheetId="1" r:id="rId1"/></sheets></workbook>' % NS)
        z.writestr("xl/_rels/workbook.xml.rels", '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/'
                   'package/2006/relationships"><Relationship Id="rId1" Type="x/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/styles.xml", styles)
        z.writestr("xl/worksheets/sheet1.xml", '<?xml version="1.0"?><worksheet xmlns="%s"><sheetData>%s</sheetData></worksheet>'
                   % (NS, rows_xml))


@pytest.fixture(autouse=True)
def _typed(monkeypatch):
    monkeypatch.setenv("CRISSA_XLSX_TYPED", "1")


def test_read_document_dates_and_percents(tmp_path):
    p = tmp_path / "a.xlsx"
    _book(p, '<row r="1"><c r="A1" t="inlineStr"><is><t>Closing</t></is></c><c r="B1" s="1"><v>46387</v></c></row>'
             '<row r="2"><c r="A2" t="inlineStr"><is><t>Rate</t></is></c><c r="B2" s="2"><v>0.065</v></c>'
             '<c r="C2" s="3"><v>0.5</v></c><c r="D2"><v>46387</v></c></row>')
    text, _ = local_docs.read_xlsx(p)
    assert "2026-12-31" in text
    assert "6.50% [0.065]" in text
    assert "50% [0.5]" in text
    assert "| 46387" in text or "46387 |" in text          # an unformatted cell stays raw


def test_read_document_word_content_controls(tmp_path):
    p = tmp_path / "a.docx"
    body = ('<w:p><w:r><w:t>Plain</w:t></w:r></w:p>'
            '<w:sdt><w:sdtContent><w:p><w:r><w:t>Block control text</w:t></w:r></w:p></w:sdtContent></w:sdt>'
            '<w:p><w:sdt><w:sdtContent><w:r><w:t>Inline control</w:t></w:r></w:sdtContent></w:sdt></w:p>'
            '<w:tbl><w:tr><w:tc><w:sdt><w:sdtContent><w:p><w:r><w:t>Cell control</w:t></w:r></w:p></w:sdtContent></w:sdt></w:tc></w:tr></w:tbl>')
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("word/document.xml", '<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/'
                   'wordprocessingml/2006/main"><w:body>%s</w:body></w:document>' % body)
    text, _ = local_docs.read_docx(p)
    for s in ("Plain", "Block control text", "Inline control", "Cell control"):
        assert s in text


def _tpl(tmp_path):
    p = tmp_path / "t.xlsx"
    _book(p, '<row r="1"><c r="A1" s="2" t="inlineStr"><is><t>{{rate}}</t></is></c>'
             '<c r="B1" t="inlineStr"><is><t>{{price}}</t></is></c></row>')
    return p


def _cell_vals(path):
    import re
    with zipfile.ZipFile(path) as z:
        x = z.read("xl/worksheets/sheet1.xml").decode()
    return {m.group(1): m.group(2) for m in re.finditer(r'<c r="([A-Z]+\d+)"[^>]*><v>([^<]*)</v>', x)}


@pytest.mark.parametrize("given,stored", [("6.5", "0.065"), ("6.5%", "0.065"), ("0.065 fraction", "0.065"), ("0.065", "0.00065")])
def test_percent_cell_stores_a_fraction(tmp_path, given, stored):
    dst = tmp_path / "o.xlsx"
    template_fill._fill_xlsx(_tpl(tmp_path), dst, {"rate": given, "price": "1,000,000"})
    v = _cell_vals(dst)
    assert v["A1"] == stored and v["B1"] == "1000000"


def test_unknown_key_gives_a_hint():
    h = template_fill.unknown_key_hint({"purchase_prise": "1"}, {"purchase_price", "rate"})
    assert "purchase_prise was filled into purchase_price" in h          # b30: a name that means ONE field is taken, and said
    h2 = template_fill.unknown_key_hint({"zzz": "1"}, {"purchase_price", "rate"})
    assert "NOT used" in h2 and "zzz" in h2
    assert template_fill.unknown_key_hint({"rate": "1"}, {"rate"}) == ""


def test_wrong_template_path_lists_real_ones(tmp_path):
    (tmp_path / "deal-template.xlsx").write_bytes(b"x")
    msg = template_fill._template_list_hint([tmp_path])
    assert "deal-template.xlsx" in msg


def _user():
    C.note_asker("bau", True)


def test_calculate_accepts_commas_and_dollars():
    _user()
    out = C._run_inner("calculate", {"action": "cap_rate", "noi": "$65,000", "value": "1,000,000"})
    assert "Cap Rate: 6.5000%" in out


def test_calculate_documented_sensitivity_name(monkeypatch):
    _user()
    monkeypatch.setenv("CRISSA_CALCULATE_CRE", "1")
    r = C.calc_sensitivity(metric="exit_cap_vs_noi", row_values=[100.0], col_values=[5.0])
    assert r["grid"][0][0] == 2000.0
    r = C.calc_sensitivity(metric="value_vs_cap_noi", row_values=[100.0], col_values=[5.0])
    assert r["grid"][0][0] == 2000.0


def test_calculate_says_when_stated_and_computed_cap_differ():
    _user()
    out = C._run_inner("calculate", {"action": "cap_rate", "noi": 65000, "value": 1000000, "cap_rate_pct": 7.5})
    assert "WARNING" in out and "differ" in out
    ok = C._run_inner("calculate", {"action": "cap_rate", "noi": 65000, "value": 1000000, "cap_rate_pct": 6.5})
    assert "WARNING" not in ok


def test_ltv_is_a_maximum():
    _user()
    out = C._run_inner("calculate", {"action": "expr", "expression": "70", "label": "LTV", "threshold": 65})
    assert "ABOVE the 65.000 maximum" in out
    dflt = C._run_inner("calculate", {"action": "expr", "expression": "70", "label": "DSCR", "threshold": 65})
    assert "minimum" in dflt


def test_loan_amount_never_clears_purchase_price():
    units = [{"file": "ts.txt", "place": "line 2", "text": "Loan amount: $1,000,000"},
             {"file": "ts.txt", "place": "line 3", "text": "Purchase price: $2,000,000"}]
    n = review_call.numbers("$1,000,000")[0]
    assert review_call.find_number(*n[:2], units, n[2]) is not None            # number alone would clear it
    assert review_call.find_number(*n[:2], units, n[2], label="purchase_price") is None
    assert review_call.find_number(*n[:2], units, n[2], label="loan_amount") is not None
    n2 = review_call.numbers("$2,000,000")[0]
    assert review_call.find_number(*n2[:2], units, n2[2], label="Purchase Price")["place"] == "line 3"


def test_own_drafts_are_not_sources(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_TEMPLATE_OUT_DIR", str(tmp_path / "outputs"))
    # b30 item 4 (12-18): own = her record beside it, her written ledger, or her outputs folder; a stamp in a NAME alone is not
    assert not review_call._is_own_output(tmp_path / "docs" / "seller-DRAFT.pdf")
    assert review_call._is_own_output(tmp_path / "outputs" / "x-DRAFT.xlsx")
    assert review_call._is_own_output(tmp_path / "outputs" / "plain.txt")
    assert not review_call._is_own_output(tmp_path / "docs" / "termsheet.txt")
