"""b30 12-19 (draft marks, his words after the live run of a template fill): DRAFT in bold red on the sheet itself, taken off by the
check; a value the job WORKED OUT carries a star and a note (how, from what, from which document), a field with no answer reads
Not stated* with what is missing; the check knows the marks; CRISSA_DRAFT_MARKS=0 is today. No brain runs here."""
from __future__ import annotations

import hashlib
import io
import json
import re
import shutil
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_review_loop_20261214 as RL  # noqa: E402
from test_review_loop_20261214 import home, _bridge, _xlsx  # noqa: E402,F401  (the fixtures)
from crissa_bridge import job_facts, job_chain, helpers_call, review_call, review_stamp, template_fill  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "rehearsal_deal_20261212"
TEMPLATE = FIX / "template_underwriting_summary.xlsx"
S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"

# what the invented deal's documents state, by field
STATED = {"property_name": "Pacific Palms", "property_address": "100 Palm Way", "unit_count": "48", "rentable_sqft": "41,280",
          "year_built_renovated": "1988 / 2016", "purchase_price": "$9,600,000", "price_per_unit": "$200,000",
          "om_stated_occupancy": "94.0%", "rent_roll_actual_occupancy": "91.5%", "om_stated_annual_rent": "$1,310,000",
          "rent_roll_actual_annual_rent": "$1,262,400", "rent_discrepancy_summary": "The memo and the rent roll differ on rent.",
          "t12_egi": "$1,402,300", "t12_operating_expenses": "$849,500", "t12_noi": "$552,800", "lender_name": "Harbor Bank",
          "loan_amount": "$6,240,000", "ltv_pct": "65.0%", "interest_rate_and_term": "6.25% / 30 years / 10 years",
          "key_risks_and_open_questions": "The roof notice is a scan."}
WORKED = {"going_in_cap_rate_t12": "5.7583%", "annual_debt_service": "$461,049.04", "dscr_t12": "1.199x", "cash_on_cash_t12": "2.731%"}
MISSING = {"roof_warranty_expiration": "Not stated"}
VALUES = {**STATED, **WORKED, **MISSING}


def _world(h: Path, template: Path = TEMPLATE) -> Path:
    """The documents and the calculations of the invented deal, in this home; returns the template placed in documents."""
    rows = [[k, v] for k, v in STATED.items()] + [["Equity invested", 3360000]]
    RL._xlsx(h / "documents" / "deal.xlsx", {"Summary": rows})
    _bridge("read_document", {"path": str(h / "documents" / "deal.xlsx")})
    _bridge("calculate", {"action": "mortgage", "principal": 6240000, "annual_rate_pct": 6.25, "years": 30, "label": "Annual debt service"})
    _bridge("calculate", {"action": "cap_rate", "noi": 552800, "value": 9600000, "annual_debt_service": 461049.04,
                          "equity_invested": 3360000, "label": "Cap rate, DSCR and cash-on-cash"})
    t = h / "documents" / "uw.xlsx"
    shutil.copy(template, t)
    return t


def _fill(h: Path, values=None, t: Path | None = None, name: str = "uw") -> str:
    t = t or (h / "documents" / "uw.xlsx")
    out = _bridge("fill_template", {"template_path": str(t), "output_name": name, "values": values or VALUES})
    assert "Wrote" in out, out
    return out


def _parts(path: Path) -> dict:
    with zipfile.ZipFile(path) as z:
        return {n: z.read(n) for n in z.namelist()}


def _cell(path: Path, ref: str, sheet: str = "xl/worksheets/sheet1.xml"):
    import xml.etree.ElementTree as ET
    root = ET.fromstring(_parts(path)[sheet])
    return next((c for c in root.iter(S + "c") if c.attrib.get("r") == ref), None)


def _text(c) -> str:
    return "".join(t.text or "" for t in c.iter(S + "t")) if c is not None else ""


def _font_of(path: Path, c) -> dict:
    """{bold, rgb} of a cell's font, read from the file's own styles."""
    import xml.etree.ElementTree as ET
    st = ET.fromstring(_parts(path)["xl/styles.xml"])
    xf = st.find(S + "cellXfs").findall(S + "xf")[int(c.attrib.get("s", "0"))]
    f = st.find(S + "fonts").findall(S + "font")[int(xf.attrib.get("fontId", "0"))]
    col = f.find(S + "color")
    return {"bold": f.find(S + "b") is not None, "rgb": (col.attrib.get("rgb") if col is not None else "")}


def _numfmt_of(path: Path, c) -> str:
    import xml.etree.ElementTree as ET
    st = ET.fromstring(_parts(path)["xl/styles.xml"])
    xf = st.find(S + "cellXfs").findall(S + "xf")[int(c.attrib.get("s", "0"))]
    fid = xf.attrib.get("numFmtId", "0")
    nf = st.find(S + "numFmts")
    for e in (nf.findall(S + "numFmt") if nf is not None else []):
        if e.attrib.get("numFmtId") == fid:
            return e.attrib.get("formatCode", "")
    return {"0": "General", "10": "0.00%"}.get(fid, "builtin" + fid)


def _all_text(path: Path) -> str:
    return "\n".join(v.decode("utf-8", "replace") for k, v in _parts(path).items() if k.endswith(".xml"))


def _draft(h: Path, name: str = "uw") -> Path:
    return h / "outputs" / (name + "-DRAFT.xlsx")


def _cells(path: Path) -> dict:
    return {p: t for p, t in review_call._xlsx_cells(path)}


# ---------------------------------------------------------------- 1. DRAFT in bold red, seen on the sheet
def test_the_draft_word_is_a_bold_red_cell_on_the_first_sheet(home):
    _world(home)
    _fill(home)
    d = _draft(home)
    c = _cell(d, "D1")                                   # the template holds A1:B26; one blank column, then the mark
    assert _text(c) == review_stamp.DRAFT_TEXT == "DRAFT - not yet checked"
    f = _font_of(d, c)
    assert f["bold"] and f["rgb"].upper().endswith("C00000")
    r, g, b = (int(f["rgb"][-6:][i:i + 2], 16) for i in (0, 2, 4))
    assert r > 150 and g < 40 and b < 40                 # red
    p = _parts(d)
    assert "DRAFT" in p["xl/worksheets/review-stamp.xml"].decode() and "oddHeader" in p["xl/worksheets/sheet1.xml"].decode()   # header + Review tab stay


def test_no_cell_of_the_template_is_touched(home):
    t = _world(home)
    before = _cells(t)
    _fill(home)
    after = _cells(_draft(home))
    ph = re.compile(r"\{\{\s*[\w.-]+\s*\}\}")
    for place, text in before.items():
        if ph.search(text):
            assert place in after and "{{" not in after[place]
        else:
            assert after.get(place) == text, place         # every label, every header: the same text in the same cell
    extra = {p for p in after if p not in before and not p.startswith("Review!")}
    rows = {int(re.sub(r"\D", "", p.rpartition("!")[2])) for p in extra}
    assert "Sheet1!D1" in extra or any(p.endswith("!D1") for p in extra)
    assert all(r == 1 or r >= 28 for r in rows), rows      # the mark on the top row, the notes two rows below the used range (26)


def test_a_template_with_full_top_rows_keeps_them_and_the_mark_goes_clear(home):
    t = home / "documents" / "wide.xlsx"
    top = [["h%d" % i for i in range(1, 13)], ["s%d" % i for i in range(1, 13)], ["r%d" % i for i in range(1, 13)]]
    RL._xlsx(t, {"Model": top + [["Price", "{{purchase_price}}"]]})
    # a merged banner over the whole top row
    parts = _parts(t)
    sx = parts["xl/worksheets/sheet1.xml"].decode().replace("</sheetData>", '</sheetData><mergeCells count="1"><mergeCell ref="A1:L1"/></mergeCells>')
    with zipfile.ZipFile(t, "w") as z:
        for n, v in parts.items():
            z.writestr(n, sx if n == "xl/worksheets/sheet1.xml" else v)
    RL._xlsx(home / "documents" / "deal.xlsx", {"Summary": [["Price", 9600000]]})
    _bridge("read_document", {"path": str(home / "documents" / "deal.xlsx")})
    before = _cells(t)
    _bridge("fill_template", {"template_path": str(t), "output_name": "wide", "values": {"purchase_price": "$9,600,000"}})
    d = _draft(home, "wide")
    c = _cell(d, "N1")                                    # L is the last used column, M the blank one, N the mark
    assert _text(c) == review_stamp.DRAFT_TEXT and _font_of(d, c)["bold"]
    after = _cells(d)
    for place, text in before.items():
        if "{{" not in text:
            assert after[place] == text
    assert 'mergeCell ref="A1:L1"' in _parts(d)["xl/worksheets/sheet1.xml"].decode()


def test_a_template_with_no_styles_part_still_gets_the_mark(home):
    t = home / "documents" / "plain.xlsx"
    RL._xlsx(t, {"Out": [["Price", "{{purchase_price}}"]]})
    RL._xlsx(home / "documents" / "deal.xlsx", {"Summary": [["Price", 9600000]]})
    _bridge("read_document", {"path": str(home / "documents" / "deal.xlsx")})
    _bridge("fill_template", {"template_path": str(t), "output_name": "plain", "values": {"purchase_price": "$9,600,000"}})
    d = _draft(home, "plain")
    p = _parts(d)
    assert "xl/styles.xml" in p and "styles+xml" in p["[Content_Types].xml"].decode()
    c = _cell(d, "D1")
    assert _text(c) == review_stamp.DRAFT_TEXT and _font_of(d, c)["bold"]
    assert _cell(d, "A1") is not None and _text(_cell(d, "A1")) == "Price"


# ---------------------------------------------------------------- 2. review takes it off
def test_the_checked_copy_has_no_draft_mark_and_the_draft_is_untouched(home):
    _world(home)
    _fill(home)
    d = _draft(home)
    raw = d.read_bytes()
    res = _bridge("review_deliverable", {"deliverable": d.name})
    assert "REVIEW PASSED" in res, res
    assert d.read_bytes() == raw                          # the draft file stays as it is
    c = home / "outputs" / "uw-CHECKED.xlsx"
    assert c.is_file()
    assert _cell(c, "D1") is None
    p = _parts(c)
    sheet1 = p["xl/worksheets/sheet1.xml"].decode()
    assert "DRAFT" not in sheet1                          # sheet, header: nowhere on the sheet a person sees
    assert "DRAFT" not in p["docProps/core.xml"].decode() if "docProps/core.xml" in p else True
    assert "CHECKED" in p["xl/worksheets/review-stamp.xml"].decode()          # the quiet part: the Review tab says CHECKED <date> - N figures
    assert re.search(r"C00000", sheet1) is None           # no red stamp in the header either
    cells = _cells(c)
    assert any(t.startswith("* Cash-on-Cash") or "worked out" in t for t in cells.values())            # the notes stay
    assert "Not stated*" in cells.values()                                                           # the stars stay


# ---------------------------------------------------------------- 3. worked out = starred and footnoted
def test_a_worked_out_value_is_a_number_with_a_star_and_a_footnote_with_its_inputs(home):
    _world(home)
    out = _fill(home)
    d = _draft(home)
    cells = _cells(d)
    lab = {t: p for p, t in cells.items()}
    # the Value cell right of each label
    def value_cell(label):
        ref = lab[label].rpartition("!")[2]
        return _cell(d, "B" + re.sub(r"\D", "", ref))
    coc = value_cell("T-12 Cash-on-Cash Return")
    assert coc.attrib.get("t", "") == "" and float(coc.find(S + "v").text) == pytest.approx(0.02731)      # still a number
    assert _numfmt_of(d, coc).endswith('"*"')                                                          # the star is in its format
    price = value_cell("Asking / Purchase Price")
    assert _numfmt_of(d, price) == "General" and price.attrib.get("s", "0") in ("0", "")                 # a stated figure: no star, same style
    miss = value_cell("Roof Warranty Expiration")
    assert cells[lab["Roof Warranty Expiration"].replace("!A", "!B")] == "Not stated*"
    texts = " ".join(t for p, t in cells.items() if re.match(r".*!A(2[89]|[3-9]\d)$", p))
    assert "Cash-on-Cash" in texts and "worked out, not stated in the documents" in texts
    assert "461,049.04" in texts and "3,360,000" in texts and "552,800" in texts and "deal.xlsx" in texts   # the inputs, each with its document
    assert "Roof Warranty Expiration: Not stated: no document read for this job gives it" in texts
    assert "Pacific Palms" not in texts and "Purchase Price:" not in texts                              # a stated field has no note
    rec = json.loads((home / "outputs" / "uw-DRAFT.review.json").read_text())
    by = {f["name"]: f for f in rec["fields"]}
    assert by["cash_on_cash_t12"]["starred"] and by["cash_on_cash_t12"]["mark"] == "worked" and "3,360,000" in by["cash_on_cash_t12"]["footnote"]
    assert by["roof_warranty_expiration"]["mark"] == "missing" and by["roof_warranty_expiration"]["shown"] == "Not stated*"
    assert "starred" not in by["purchase_price"] and rec["marks"]["on"] and len(rec["marks"]["notes"]) == 5
    assert by["cash_on_cash_t12"]["value"] == "2.731%"                                                 # the record keeps the plain value
    assert "STARRED" in out and "NOT STATED*" in out and "once per reply" in out                          # the words to speak, in the result line


def test_a_percent_cell_keeps_its_number_and_its_percent_format(home):
    t = home / "documents" / "pct.xlsx"
    RL._xlsx(t, {"Out": [["CoC", "{{cash_on_cash_t12}}"]]})
    parts = _parts(t)
    parts["xl/worksheets/sheet1.xml"] = parts["xl/worksheets/sheet1.xml"].decode().replace('<c r="B1" t="inlineStr">', '<c r="B1" s="1" t="inlineStr">').encode()
    parts["xl/styles.xml"] = ('<?xml version="1.0"?><styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><fonts count="1">'
                              '<font><sz val="11"/></font></fonts><cellXfs count="2"><xf numFmtId="0" fontId="0"/><xf numFmtId="10" fontId="0" '
                              'applyNumberFormat="1"/></cellXfs></styleSheet>').encode()
    parts["[Content_Types].xml"] = parts["[Content_Types].xml"].decode().replace("</Types>", '<Override PartName="/xl/styles.xml" ContentType='
                                      '"application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>').encode()
    parts["xl/_rels/workbook.xml.rels"] = parts["xl/_rels/workbook.xml.rels"].decode().replace("</Relationships>", '<Relationship Id="rIdS" Type='
                                      '"http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>').encode()
    with zipfile.ZipFile(t, "w") as z:
        for n, v in parts.items():
            z.writestr(n, v)
    RL._xlsx(home / "documents" / "deal.xlsx", {"Summary": [["NOI", 552800]]})
    _bridge("read_document", {"path": str(home / "documents" / "deal.xlsx")})
    _bridge("calculate", {"action": "cap_rate", "noi": 552800, "value": 9600000, "annual_debt_service": 461049.04, "equity_invested": 3360000})
    _bridge("fill_template", {"template_path": str(t), "output_name": "pct", "values": {"cash_on_cash_t12": "2.731%"}})
    d = _draft(home, "pct")
    c = _cell(d, "B1")
    assert float(c.find(S + "v").text) == pytest.approx(0.02731) and c.attrib.get("t", "") == ""
    assert _numfmt_of(d, c) == '0.00%"*"'
    assert len(re.findall(r"<xf\b", _parts(d)["xl/styles.xml"].decode())) >= 4        # the template's two styles stay; the star's and the mark's are appended
    assert _parts(d)["xl/styles.xml"].decode().count('numFmtId="10"') == 1             # the template's own percent style is not edited


# ---------------------------------------------------------------- 4. the check knows the marks
def _record(home) -> dict:
    return json.loads((home / "outputs" / "uw-DRAFT.review.json").read_text())


def test_the_check_passes_a_starred_value_that_has_a_calculation(home):
    _world(home)
    _fill(home)
    res = review_call.check(_record(home), _draft(home))
    assert res["flags"] == [], res["flags"]
    rows = {r["field"]: r for r in res["rows"]}
    assert "starred, worked out" in rows["cash_on_cash_t12"]["where"] and rows["cash_on_cash_t12"]["status"] == "TRACED"
    assert rows["purchase_price"]["where"].startswith("deal.xlsx")


def test_the_check_fails_a_star_with_no_calculation_behind_it(home):
    _world(home)
    _fill(home)
    rec = _record(home)
    for f in rec["fields"]:
        if f["name"] == "ltv_pct":                         # a stated figure wrongly starred is no worked-out figure
            f["starred"] = True
        if f["name"] == "dscr_t12":
            f["value"] = "1.42x"                           # a figure no calculation gives, starred
    res = review_call.check(rec, _draft(home))
    assert any(f.startswith("STAR WITHOUT CALCULATION: ltv_pct") for f in res["flags"]), res["flags"]
    assert any(f.startswith("STAR WITHOUT CALCULATION: dscr_t12") for f in res["flags"]), res["flags"]


def test_the_check_fails_an_unstarred_value_no_document_states(home):
    _world(home)
    _fill(home)
    rec = _record(home)
    for f in rec["fields"]:
        if f["name"] == "cash_on_cash_t12":                # worked out, star missing
            f.pop("starred"), f.pop("mark"), f.pop("footnote"), f.pop("shown")
        if f["name"] == "dscr_t12":
            f.pop("starred"), f.pop("mark"), f.pop("footnote"), f.pop("shown")
            f["value"] = "1.42x"                           # in no document, no calculation
    res = review_call.check(rec, _draft(home))
    assert any(f.startswith("UNMARKED: cash_on_cash_t12") for f in res["flags"]), res["flags"]
    assert any("dscr_t12" in f and f.startswith("NOT TRACED") for f in res["flags"]), res["flags"]


def test_the_check_strips_an_asterisk_that_a_record_carries_in_the_value(home):
    _world(home)
    _fill(home)
    rec = _record(home)
    for f in rec["fields"]:
        if f["name"] == "cash_on_cash_t12":
            f["value"] = "2.731%*"
    assert review_call.check(rec, _draft(home))["flags"] == []


def test_a_writer_who_stars_a_value_gets_it_set_by_the_origin_not_the_hand(home):
    _world(home)
    _fill(home, dict(VALUES, cash_on_cash_t12="2.731%*", purchase_price="$9,600,000*"))      # a hand-set star on a worked-out and on a stated figure
    rec = _record(home)
    by = {f["name"]: f for f in rec["fields"]}
    assert by["cash_on_cash_t12"]["value"] == "2.731%" and by["cash_on_cash_t12"]["starred"]
    assert "starred" not in by["purchase_price"] and by["purchase_price"]["value"] == "$9,600,000"


# ---------------------------------------------------------------- 5. the other formats
def _docx_template(h: Path) -> Path:
    t = h / "documents" / "memo.docx"
    RL._docx(t, "<w:p><w:r><w:t>Cash on cash: {{cash_on_cash_t12}}</w:t></w:r></w:p><w:p><w:r><w:t>Price: {{purchase_price}}</w:t></w:r></w:p>"
                "<w:sectPr><w:pgSz w:w=\"12240\" w:h=\"15840\"/></w:sectPr>")
    return t


def test_docx_and_text_formats_carry_the_star_and_the_notes_at_the_end(home):
    _world(home)
    t = _docx_template(home)
    _bridge("fill_template", {"template_path": str(t), "output_name": "memo", "values": {"cash_on_cash_t12": "2.731%", "purchase_price": "$9,600,000"}})
    d = home / "outputs" / "memo-DRAFT.docx"
    x = zipfile.ZipFile(d).read("word/document.xml").decode()
    assert "Cash on cash: 2.731%*" in x and "Price: $9,600,000<" in x
    assert x.index("Notes") > x.index("Price:") and x.index("Notes") < x.index("<w:sectPr")           # the notes at the end, before the section properties
    assert x.index('w:name="review_stamp"') < x.index("Cash on cash")                                  # the stamp at the top, bold dark red
    assert "<w:b/><w:color w:val=\"C00000\"/>" in x.split("Cash on cash")[0] and "DRAFT - not yet checked" in x
    res = _bridge("review_deliverable", {"deliverable": d.name})
    assert "REVIEW PASSED" in res and "DRAFT mark gone" in res, res
    cx = zipfile.ZipFile(home / "outputs" / "memo-CHECKED.docx").read("word/document.xml").decode()
    assert "DRAFT" not in cx and "C00000" not in cx and "Cash on cash: 2.731%*" in cx and "Notes" in cx
    for name, body in (("n.md", "Cash on cash: {{cash_on_cash_t12}}\n"), ("n.html", "<html><body><p>CoC {{cash_on_cash_t12}}</p></body></html>")):
        (home / "documents" / name).write_text(body)
        _bridge("fill_template", {"template_path": str(home / "documents" / name), "output_name": "n", "values": {"cash_on_cash_t12": "2.731%"}})
    md = (home / "outputs" / "n-DRAFT.md").read_text()
    assert md.startswith("[DRAFT - not yet checked]") and "2.731%*" in md and md.index("Notes") > md.index("2.731%*")
    html = (home / "outputs" / "n-DRAFT.html").read_text()
    assert "color:#c00000" in html and "2.731%*" in html and html.index("draft-notes") > html.index("2.731%*") and html.rindex("</body>") > html.index("draft-notes")
    # the docx and the html stamp read the same words
    assert review_stamp.read_stamp(d) == review_stamp.read_stamp(home / "outputs" / "n-DRAFT.html") == review_stamp.DRAFT_TEXT


def test_the_html_checked_stamp_is_quiet(tmp_path):
    out, _w = review_stamp.stamp_bytes(b"<html><body><p>x</p></body></html>", ".html", "CHECKED 2026-12-19 - 3 figures traced to the sources")
    s = out.decode()
    assert "c00000" not in s.lower() and "bold" not in s and "CHECKED" in s


# ---------------------------------------------------------------- 6. the switch
def test_switch_off_is_today(home, monkeypatch):
    monkeypatch.setenv("CRISSA_DRAFT_MARKS", "0")
    t = _world(home)
    before = _cells(t)
    _fill(home)
    d = _draft(home)
    cells = _cells(d)
    assert _cell(d, "D1") is None
    assert not any(p.endswith("!D1") for p in cells if not p.startswith("Review!"))
    assert set(p for p in cells if not p.startswith("Review!")) == set(before)                         # no cell added: no mark, no Notes block
    assert "*" not in _all_text(d) and "Not stated" in cells.values() and "Not stated*" not in cells.values()
    p = _parts(d)
    assert "xl/styles.xml" not in p or p["xl/styles.xml"] == _parts(t)["xl/styles.xml"]                 # the template's styles are not even appended to
    assert "&amp;KC00000" in p["xl/worksheets/sheet1.xml"].decode()                                    # today's red header
    rec = _record(home)
    assert not any("starred" in f for f in rec["fields"]) and "marks" not in rec
    res = _bridge("review_deliverable", {"deliverable": d.name})
    assert "REVIEW PASSED" in res and "DRAFT mark gone" not in res
    assert "&amp;KC00000" in _parts(home / "outputs" / "uw-CHECKED.xlsx")["xl/worksheets/sheet1.xml"].decode()   # as today: coloured, as before


# members of the invented deal's DRAFT and CHECKED copies as the code of 12-18 (before this change) wrote them with the switch off
GOLDEN_OFF = {}      # filled by tests/ear/bridge/fixtures/draft_marks_golden_20261219.json


def test_switch_off_writes_the_same_bytes_as_before(home, monkeypatch):
    monkeypatch.setenv("CRISSA_DRAFT_MARKS", "0")
    monkeypatch.setenv("CRISSA_CALC_ROUND_FACT", "0")   # the golden bytes were made before the rounding fact
    _world(home)
    _fill(home)
    review_call.run("review_deliverable", {"deliverable": "uw-DRAFT.xlsx"}, today="2026-12-19")
    gold = json.loads((Path(__file__).parent / "fixtures" / "draft_marks_golden_20261219.json").read_text())
    for fname, want in gold.items():
        got = {n: hashlib.sha256(v).hexdigest() for n, v in _parts(home / "outputs" / fname).items()}
        assert got == want, (fname, {n for n in set(got) | set(want) if got.get(n) != want.get(n)})


# ---------------------------------------------------------------- 7. what the brain is told, the habit, the briefs
def test_the_job_facts_say_what_to_speak(home):
    _world(home)
    _fill(home)
    lines = "\n".join(job_facts.deliverables([]))
    assert "DRAFT written" in lines and "starred, worked out and not stated in the documents" in lines and "Cash-on-Cash" in lines
    assert "Not stated* (name what is missing)" in lines and "Roof Warranty Expiration" in lines
    _bridge("review_deliverable", {"deliverable": "uw-DRAFT.xlsx"})
    assert "CHECKED copy written" in "\n".join(job_facts.deliverables([]))
    from crissa_bridge import own_tools
    words = [len(l.split()) for l in lines.splitlines()]
    assert max(words) <= 90 * 2                               # a line stays short enough to speak from


def test_the_skill_and_the_briefs_carry_the_rules():
    sk = (ROOT / "modules" / "ear" / "skills" / "doc-to-deliverable" / "SKILL.md").read_text()
    for w in ("Try before", "worked out", "star", "bold red", "a draft, not yet checked", "what is missing", "once per figure"):
        assert w in sk, w
    # 12-19 (the foreman, four rehearsals in eleven): the two sentences this build added to the document readers' brief made a reader work
    # the loan payment out as the interest alone; the readers' brief is last night's again, and the star is set by code from the evidence.
    assert "A fact is a figure the document STATES" not in helpers_call.SYSTEM and "reported as a calc with its inputs" not in helpers_call.CALC_LINE
    assert "follows from figures the facts state" in job_chain.SUMS_SYSTEM
    assert "worked out and not stated in the documents" in job_chain.FILL_SYSTEM and "the file adds the star" in job_chain.FILL_SYSTEM


def test_strip_star_and_star_code():
    assert review_stamp.strip_star("2.731%*") == ("2.731%", True)
    assert review_stamp.strip_star("Not stated *") == ("Not stated", True)
    assert review_stamp.strip_star("a*b") == ("a*b", False)
    assert review_stamp.star_code("0.00%") == '0.00%"*"'
    assert review_stamp.star_code("#,##0;(#,##0)") == '#,##0"*";(#,##0)"*"'
