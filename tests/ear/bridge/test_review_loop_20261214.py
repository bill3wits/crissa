"""THE REVIEW LOOP (build 29, 14 Dec): a filled file is born DRAFT (name, stamp inside, record beside it); review_deliverable
traces every figure to a source place or a re-run calculation, re-adds totals, finds placeholders; all clear = a CHECKED copy,
else no copy; the blind sub (CRISSA_REVIEW_SUB, default off) is checked mechanically. No brain runs here (a fake `ask`)."""
from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import (calculate_call, display_call, job_hold, local_docs, review_call, review_ledger,  # noqa: E402
                           review_stamp, template_fill)
import crissa_work_steps as WS  # noqa: E402


def _xlsx(path: Path, sheets: dict, header: str = "", core: bool = False) -> None:
    """sheets: {name: [[cell, ...], ...]}; a number is a number cell, a str an inline string."""
    wb = ['<?xml version="1.0"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
          'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>']
    rels = ['<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">']
    ct = ['<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="xml" ContentType="application/xml"/>']
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for i, (name, rows) in enumerate(sheets.items(), 1):
            wb.append('<sheet name="%s" sheetId="%d" r:id="rId%d"/>' % (name, i, i))
            rels.append('<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
                        'worksheet" Target="worksheets/sheet%d.xml"/>' % (i, i))
            ct.append('<Override PartName="/xl/worksheets/sheet%d.xml" ContentType="application/vnd.openxmlformats-'
                      'officedocument.spreadsheetml.worksheet+xml"/>' % i)
            body = []
            for r, row in enumerate(rows, 1):
                cells = []
                for c, v in enumerate(row):
                    ref = "%s%d" % (chr(65 + c), r)
                    if isinstance(v, (int, float)):
                        cells.append('<c r="%s"><v>%s</v></c>' % (ref, v))
                    else:
                        cells.append('<c r="%s" t="inlineStr"><is><t>%s</t></is></c>' % (ref, v))
                body.append('<row r="%d">%s</row>' % (r, "".join(cells)))
            z.writestr("xl/worksheets/sheet%d.xml" % i,
                       '<?xml version="1.0"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                       '<sheetData>%s</sheetData><pageMargins left="1" right="1" top="1" bottom="1" header="0.3" footer="0.3"/>%s'
                       '</worksheet>' % ("".join(body), header))
        wb.append("</sheets></workbook>")
        rels.append("</Relationships>")
        ct.append("</Types>")
        z.writestr("xl/workbook.xml", "".join(wb))
        z.writestr("xl/_rels/workbook.xml.rels", "".join(rels))
        z.writestr("[Content_Types].xml", "".join(ct))
        if core:
            z.writestr("docProps/core.xml", '<?xml version="1.0"?><cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/'
                       'package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>T</dc:title>'
                       '</cp:coreProperties>')


def _docx(path: Path, body: str) -> None:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", '<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/'
                   'wordprocessingml/2006/main"><w:body>%s</w:body></w:document>' % body)


@pytest.fixture()
def home(tmp_path, monkeypatch):
    """The plain home: the bridge's own check after a fill is switched off here so each test calls the tool itself."""
    monkeypatch.setattr(display_call, "_auto_review", lambda *a, **k: None)
    return _home(tmp_path, monkeypatch)


@pytest.fixture()
def home_auto(tmp_path, monkeypatch):
    return _home(tmp_path, monkeypatch)


def _home(tmp_path, monkeypatch):
    h = tmp_path / "home"
    monkeypatch.setattr(local_docs, "HOME", h)
    monkeypatch.setattr(template_fill, "HOME", h)
    monkeypatch.setenv("CRISSA_LOCAL_DOCS", "1")
    monkeypatch.setenv("CRISSA_TEMPLATE_TOOL", "1")
    monkeypatch.setenv("CRISSA_CALCULATE_TOOL", "1")
    monkeypatch.setenv("CRISSA_REVIEW_LOOP", "1")
    monkeypatch.delenv("CRISSA_REVIEW_SUB", raising=False)
    monkeypatch.delenv("CRISSA_DOCS_ROOTS", raising=False)
    monkeypatch.delenv("CRISSA_TEMPLATE_OUT_DIR", raising=False)
    monkeypatch.delenv("CRISSA_WORK_ON_SCREEN", raising=False)
    for m in (local_docs, template_fill, calculate_call, review_call):
        m.note_asker("bau", True)
    review_ledger.clear()
    (h / "documents").mkdir(parents=True)
    return h


def _deal(home: Path) -> Path:
    src = home / "documents" / "deal.xlsx"
    _xlsx(src, {"Summary": [["Property", "Harbor Plaza"], ["Asking Price", 16000000], ["NOI", 1040000]],
                "Rents": [["Tenant", "SqFt"], ["A", 18500], ["B", 9200]]})
    return src


def _tmpl(home: Path) -> Path:
    t = home / "documents" / "summary-template.xlsx"
    _xlsx(t, {"Out": [["Price", "{{price}}"], ["Cap", "{{cap}}"], ["Name", "{{name}}"], ["Sqft", "{{sqft}}"]]})
    return t


def _bridge(name: str, args: dict) -> str:
    calls = type("C", (), {"done": lambda self: [{"id": "c1", "name": name, "args": json.dumps(args)}]})()
    return display_call.run(calls, "")[0]["result"]


def _job(home: Path, values: dict, calc: bool = True) -> str:
    src = _deal(home)
    _bridge("read_document", {"path": str(src)})
    if calc:
        _bridge("calculate", {"action": "cap_rate", "noi": 1040000, "value": 16000000, "label": "Cap rate"})
    out = _bridge("fill_template", {"template_path": str(_tmpl(home)), "output_name": "summary", "values": values})
    assert "Wrote" in out, out
    return out


GOOD = {"price": "$16,000,000", "cap": "6.5000%", "name": "Harbor Plaza", "sqft": "27,700"}


# ---------------------------------------------------------------- A: the draft
def test_a_filled_file_is_born_draft_with_a_stamp_and_a_record(home):
    out = _job(home, dict(GOOD, sqft="18,500"))
    d = home / "outputs" / "summary-DRAFT.xlsx"
    assert d.is_file() and "summary-DRAFT.xlsx" in out and "DRAFT" in out and "check of every figure runs by itself" in out
    assert not (home / "outputs" / "summary.xlsx").exists()
    assert review_stamp.read_stamp(d) == review_stamp.DRAFT_TEXT
    rec = json.loads((home / "outputs" / "summary-DRAFT.review.json").read_text())
    assert rec["status"] == "DRAFT" and {f["name"] for f in rec["fields"]} == set(GOOD)
    assert len(rec["reads"]) == 1 and len(rec["calcs"]) == 1


def test_the_loop_off_is_today(home, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_LOOP", "0")
    _job(home, GOOD)
    assert (home / "outputs" / "summary.xlsx").is_file()
    assert not list((home / "outputs").glob("*DRAFT*")) and not list((home / "outputs").glob("*.review.json"))
    assert review_call.tools() == []


def test_a_taken_draft_name_is_never_overwritten(home):
    """14 Dec live run 2: a file of an EARLIER job keeps its place; the new one takes the number before the stamp."""
    _job(home, GOOD)
    template_fill._OWN.clear()                                    # not this job's own draft any more
    t = _tmpl(home)
    again = _bridge("fill_template", {"template_path": str(t), "output_name": "summary", "values": GOOD})
    assert "Wrote" in again and "summary-2-DRAFT.xlsx" in again and (home / "outputs" / "summary-DRAFT.xlsx").is_file()


def test_stamp_xlsx_keeps_every_template_cell_and_sheet(tmp_path):
    p = tmp_path / "t.xlsx"
    _xlsx(p, {"One": [["a", 1], ["b", 2]], "Two": [["c", 3]]}, core=True)
    d = tmp_path / "t-DRAFT.xlsx"
    where = review_stamp.stamp_file(p, d, review_stamp.DRAFT_TEXT)
    assert "Review" in where
    before = review_call._xlsx_cells(p)
    after = review_call._xlsx_cells(d)
    assert [c for c in after if not c[0].startswith("Review!") and c != ("One!D1", review_stamp.DRAFT_TEXT)] == before   # nothing of the template moved
    assert ("One!D1", review_stamp.DRAFT_TEXT) in after                          # (12-19) the one cell added: the DRAFT mark, clear of the template's A:B
    assert ("Review!A1", review_stamp.DRAFT_TEXT) in after
    with zipfile.ZipFile(d) as z:
        assert z.testzip() is None
        assert "<oddHeader>" in z.read("xl/worksheets/sheet1.xml").decode() and "DRAFT" in z.read("docProps/core.xml").decode()
        import xml.etree.ElementTree as ET
        for n in z.namelist():
            if n.endswith(".xml") or n.endswith(".rels"):
                ET.fromstring(z.read(n))                                              # every part still parses
        s1 = z.read("xl/worksheets/sheet1.xml").decode()
        assert s1.index("<pageMargins") < s1.index("<headerFooter")                  # in the schema's order
    c = tmp_path / "t-CHECKED.xlsx"
    review_stamp.stamp_file(d, c, review_stamp.checked_text("2026-12-14", 3))
    assert review_stamp.read_stamp(c).startswith("CHECKED 2026-12-14 - 3 figures")
    with zipfile.ZipFile(c) as z:
        assert z.read("xl/worksheets/sheet1.xml").decode().count("<headerFooter>") == 1
        assert z.read("xl/workbook.xml").decode().count('name="Review"') == 1


def test_stamp_leaves_a_templates_own_header_alone(tmp_path):
    p = tmp_path / "t.xlsx"
    _xlsx(p, {"One": [["a", 1]]}, header="<headerFooter><oddHeader>MY HEADER</oddHeader></headerFooter>")
    d = tmp_path / "t-DRAFT.xlsx"
    review_stamp.stamp_file(p, d, review_stamp.DRAFT_TEXT)
    with zipfile.ZipFile(d) as z:
        s = z.read("xl/worksheets/sheet1.xml").decode()
    assert "MY HEADER" in s and s.count("<headerFooter>") == 1 and "DRAFT" not in s.split("</sheetData>")[1]   # (12-19) the DRAFT cell is in the data, never in the header


def test_stamp_docx_adds_one_paragraph_and_swaps_it(tmp_path):
    p = tmp_path / "m.docx"
    _docx(p, "<w:p><w:r><w:t>Hello</w:t></w:r></w:p><w:tbl><w:tr><w:tc><w:p><w:r><w:t>X</w:t></w:r></w:p></w:tc></w:tr></w:tbl>")
    d = tmp_path / "m-DRAFT.docx"
    review_stamp.stamp_file(p, d, review_stamp.DRAFT_TEXT)
    text, _m = local_docs.extract_document_text(d)
    assert text.splitlines()[0] == review_stamp.DRAFT_TEXT and "Hello" in text
    c = tmp_path / "m-CHECKED.docx"
    review_stamp.stamp_file(d, c, "CHECKED 2026-12-14 - 2 figures traced to the sources")
    text2, _m = local_docs.extract_document_text(c)
    assert "DRAFT" not in text2 and text2.count("CHECKED") == 1 and review_stamp.read_stamp(c).startswith("CHECKED")


def test_stamp_text_html_and_csv(tmp_path):
    m = tmp_path / "a.md"
    m.write_text("# T\n\nbody\n")
    d = tmp_path / "a-DRAFT.md"
    review_stamp.stamp_file(m, d, review_stamp.DRAFT_TEXT)
    assert d.read_text().startswith("[DRAFT - not yet checked]\n\n# T")
    c = tmp_path / "a-CHECKED.md"
    review_stamp.stamp_file(d, c, "CHECKED 2026-12-14 - 1 figure traced to the sources")
    assert c.read_text().count("[") == 1 and "DRAFT" not in c.read_text()
    h = tmp_path / "h.html"
    h.write_text("<html><body><p>x</p></body></html>")
    hd = tmp_path / "h-DRAFT.html"
    review_stamp.stamp_file(h, hd, review_stamp.DRAFT_TEXT)
    assert hd.read_text().index("review-stamp") < hd.read_text().index("<p>x</p>")
    cv = tmp_path / "c.csv"
    cv.write_text("a,b\n1,2\n")
    cd = tmp_path / "c-DRAFT.csv"
    assert "name only" in review_stamp.stamp_file(cv, cd, review_stamp.DRAFT_TEXT)
    assert cd.read_text() == "a,b\n1,2\n"


def test_tag_names():
    assert review_stamp.tag_name("uw.xlsx", "DRAFT") == "uw-DRAFT.xlsx"
    assert review_stamp.tag_name("uw-DRAFT.xlsx", "CHECKED") == "uw-CHECKED.xlsx"
    assert review_stamp.tag_of("uw-CHECKED.xlsx") == "CHECKED" and review_stamp.tag_of("uw.xlsx") == ""


# ---------------------------------------------------------------- B and C: the checks, the clearing
def test_all_traced_writes_the_checked_copy_and_keeps_the_draft(home):
    _job(home, dict(GOOD, sqft="18,500"))
    res = _bridge("review_deliverable", {"deliverable": "summary-DRAFT.xlsx"})
    assert res.startswith("REVIEW PASSED: 3 figures traced"), res
    out = home / "outputs"
    assert (out / "summary-DRAFT.xlsx").is_file() and (out / "summary-CHECKED.xlsx").is_file()
    assert review_stamp.read_stamp(out / "summary-DRAFT.xlsx") == review_stamp.DRAFT_TEXT          # the draft is untouched
    assert review_stamp.read_stamp(out / "summary-CHECKED.xlsx").endswith("3 figures traced to the sources")
    assert json.loads((out / "summary-CHECKED.review.json").read_text())["status"] == "CHECKED"
    assert "Summary!B2" in res and "calculation 1" in res                 # file + place, and the calculation, are named


def test_an_untraced_figure_fails_and_writes_nothing(home):
    _job(home, dict(GOOD, sqft="99,999"))
    res = _bridge("review_deliverable", {"deliverable": "summary-DRAFT.xlsx"})
    assert res.startswith("REVIEW FAILED") and "NOT TRACED: sqft = 99,999" in res
    assert not (home / "outputs" / "summary-CHECKED.xlsx").exists()
    d = review_call.LAST_DETAIL or {}
    assert d == {} or d.get("verdict") == "FAILED"


def test_a_figure_that_is_a_sum_of_two_places_is_not_traced_by_luck(home):
    _job(home, dict(GOOD, sqft="27,700"))          # 18,500 + 9,200 was never calculated: not in any place, no calculation
    assert "NOT TRACED: sqft = 27,700" in _bridge("review_deliverable", {"deliverable": "summary-DRAFT.xlsx"})


def test_a_recorded_calculation_adds_it_up(home):
    src = _deal(home)
    _bridge("read_document", {"path": str(src)})
    _bridge("calculate", {"action": "expr", "expression": "18500 + 9200", "label": "Total sqft"})
    out = _bridge("fill_template", {"template_path": str(_tmpl(home)), "output_name": "summary",
                                    "values": dict(GOOD, sqft="27,700", cap="Not stated")})
    assert "Wrote" in out
    res = _bridge("review_deliverable", {"deliverable": "summary-DRAFT.xlsx"})
    assert res.startswith("REVIEW PASSED"), res
    assert "calculation 1 (Total sqft)" in res


def test_a_calculation_with_an_input_from_nowhere_is_flagged(home):
    src = _deal(home)
    _bridge("read_document", {"path": str(src)})
    _bridge("calculate", {"action": "expr", "expression": "(18500 + 9200) * 77", "label": "Made up"})
    _bridge("fill_template", {"template_path": str(_tmpl(home)), "output_name": "summary",
                              "values": dict(GOOD, sqft="2,132,900", cap="Not stated")})
    res = _bridge("review_deliverable", {"deliverable": "summary-DRAFT.xlsx"})
    assert res.startswith("REVIEW FAILED") and "uses 77" in res


def test_a_calculation_that_no_longer_re_runs_is_a_mismatch(home):
    _job(home, dict(GOOD, sqft="18,500"))
    rp = home / "outputs" / "summary-DRAFT.review.json"
    rec = json.loads(rp.read_text())
    rec["calcs"][0]["result"] = rec["calcs"][0]["result"].replace("6.5000%", "7.2500%")
    rp.write_text(json.dumps(rec))
    res = _bridge("review_deliverable", {"deliverable": "summary-DRAFT.xlsx"})
    assert "MISMATCH: calculation 1" in res and res.startswith("REVIEW FAILED")


def test_a_placeholder_left_is_flagged(home):
    src = _deal(home)
    _bridge("read_document", {"path": str(src)})
    out = _bridge("fill_template", {"template_path": str(_tmpl(home)), "output_name": "summary", "allow_unfilled": True,
                                    "values": {"price": "$16,000,000", "name": "Harbor Plaza"}})
    assert "Still unfilled" in out
    res = _bridge("review_deliverable", {"deliverable": "summary-DRAFT.xlsx"})
    assert "PLACEHOLDER left: {{cap}}" in res and res.startswith("REVIEW FAILED")


def test_a_total_that_does_not_re_add(tmp_path):
    g = [[["Item", "Amount"], ["Rent", "1,000"], ["Fees", "250"], ["Total", "1,300"]]]
    flags = review_call.check_totals(g)
    assert len(flags) == 1 and "adds to 1250" in flags[0] or "add to 1250" in flags[0]
    assert review_call.check_totals([[["Item", "Amount"], ["Rent", "1,000"], ["Fees", "250"], ["Total", "1,250"]]]) == []
    assert review_call.check_totals([[["Item", "Share"], ["A", "40%"], ["B", "35%"], ["Total", "100%"]]]) == []


def test_a_total_that_does_not_re_add_fails_the_review(home):
    src = home / "documents" / "rent.xlsx"
    _xlsx(src, {"R": [["Item", "Amount"], ["Rent", 1000], ["Fees", 250], ["Total", 1250]]})
    t = home / "documents" / "t2.xlsx"
    _xlsx(t, {"R": [["Item", "Amount"], ["Rent", "{{rent}}"], ["Fees", "{{fees}}"], ["Total", "{{tot}}"]]})
    _bridge("read_document", {"path": str(src)})
    _bridge("fill_template", {"template_path": str(t), "output_name": "t2", "values": {"rent": "1,000", "fees": "250", "tot": "1,250"}})
    assert _bridge("review_deliverable", {"deliverable": "t2-DRAFT.xlsx"}).startswith("REVIEW PASSED")
    _bridge("fill_template", {"template_path": str(t), "output_name": "t3", "values": {"rent": "1,000", "fees": "250", "tot": "1,250"}})
    # now a bad total: the figure is in the source (1,250) but the table does not add up
    _bridge("fill_template", {"template_path": str(t), "output_name": "t4", "values": {"rent": "1,000", "fees": "1,000", "tot": "1,250"}})
    res = _bridge("review_deliverable", {"deliverable": "t4-DRAFT.xlsx"})
    assert "TOTAL does not re-add" in res and res.startswith("REVIEW FAILED")


def test_text_with_a_figure_inside_must_trace(home):
    _job(home, dict(GOOD, name="Harbor Plaza, 400 units", sqft="18,500"))
    assert "NOT TRACED: name has 400 inside its text" in _bridge("review_deliverable", {"deliverable": "summary-DRAFT.xlsx"})


def test_no_record_means_unchecked_and_a_guest_is_refused(home):
    (home / "outputs").mkdir(parents=True)
    (home / "outputs" / "old-DRAFT.md").write_text("x")
    assert "no fill record" in review_call.run("review_deliverable", {"deliverable": "old-DRAFT.md"})
    review_call.note_asker("guest", False)
    assert "only for the person who is identified" in review_call.run("review_deliverable", {"deliverable": "x"})
    review_call.note_asker("bau", True)
    assert "plain file name" in review_call.run("review_deliverable", {"deliverable": "../x"})


def test_an_existing_checked_copy_is_never_overwritten(home):
    _job(home, dict(GOOD, sqft="18,500"))
    (home / "outputs" / "summary-CHECKED.xlsx").write_bytes(b"mine")
    res = _bridge("review_deliverable", {"deliverable": "summary-DRAFT.xlsx"})
    assert "never overwritten" in res and (home / "outputs" / "summary-CHECKED.xlsx").read_bytes() == b"mine"


def test_the_pdf_source_is_traced_by_page(home, monkeypatch):
    from crissa_bridge import review_call as R
    monkeypatch.setattr(R, "extract_document_text", lambda p, **k: ("page one 11\fpage two Asking $16,000,000\f", {}))
    u = R.units_of(Path("x.pdf"), {})
    hit = R.find_number(16000000, 0, u)
    assert hit and hit["place"] == "page 2"


# ---------------------------------------------------------------- D: the blind sub
def test_the_sub_switch_is_off_by_default(home):
    assert review_call.sub_on() is False


def _reset_count(home):
    rp = home / "outputs" / "summary-DRAFT.review.json"
    rec = json.loads(rp.read_text())
    rec["reviews"] = 0
    rp.write_text(json.dumps(rec))


def _units():
    return [{"file": "deal.xlsx", "place": "Summary!B2", "text": "16000000"},
            {"file": "deal.pdf", "place": "page 2", "text": "Asking price is $16,000,000 for the plaza"}]


def test_a_proof_that_holds_counts_and_one_that_does_not_is_a_flag():
    reply = json.dumps([
        {"figure": "$16,000,000", "file": "deal.pdf", "place": "page 2", "quote": "Asking price is $16,000,000", "supported": True},
        {"figure": "$18,000,000", "file": "deal.pdf", "place": "page 2", "quote": "Asking price is $16,000,000", "supported": True},
        {"figure": "6.5%", "file": "deal.pdf", "place": "page 2", "quote": "cap rate was six and a half", "supported": True},
        {"figure": "27,700", "file": "", "place": "", "quote": "", "supported": False}])
    flags, ok = review_call.sub_findings("sure: " + reply, _units())
    assert ok == 1 and len(flags) == 3
    assert any("$18,000,000" in f for f in flags) and any("unsupported" in f for f in flags)
    assert review_call.sub_findings("no json", _units())[0][0].startswith("SUB: no usable")


def test_the_sub_sees_only_the_sources_and_the_deliverable():
    msgs, cut = review_call.sub_messages(_units(), "Price $16,000,000")
    assert [m["role"] for m in msgs] == ["system", "user"] and not cut
    assert "deal.pdf | page 2" in msgs[1]["content"] and "Price $16,000,000" in msgs[1]["content"]
    big = [{"file": "f", "place": "p%d" % i, "text": "x" * 390} for i in range(200)]
    assert review_call.sub_messages(big, "d")[1] is True


def test_checked_then_needs_both(home, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_SUB", "1")
    _job(home, dict(GOOD, sqft="18,500"))
    seen = {}

    def good(msgs):
        seen["m"] = msgs
        return json.dumps([{"figure": "$16,000,000", "file": "deal.xlsx", "place": "Summary!B2",
                            "quote": "16000000", "supported": True}])
    ok = review_call.run("review_deliverable", {"deliverable": "summary-DRAFT.xlsx"}, ask=good)
    assert ok.startswith("REVIEW PASSED") and "blind reviewer proved 1" in ok
    assert "reasoning" not in seen["m"][1]["content"].lower()
    _job_again = home / "outputs" / "summary-CHECKED.xlsx"
    _job_again.unlink()
    _reset_count(home)
    bad = review_call.run("review_deliverable", {"deliverable": "summary-DRAFT.xlsx"},
                          ask=lambda m: json.dumps([{"figure": "$16,000,000", "file": "deal.xlsx", "place": "Summary!B2",
                                                     "quote": "no such words", "supported": True}]))
    assert bad.startswith("REVIEW FAILED") and "SUB:" in bad and not _job_again.exists()
    _reset_count(home)
    dead = review_call.run("review_deliverable", {"deliverable": "summary-DRAFT.xlsx"},
                           ask=lambda m: (_ for _ in ()).throw(OSError("down")))
    assert dead.startswith("REVIEW FAILED") and "could not run" in dead


def test_the_sub_only_asks_a_loopback_brain(monkeypatch):
    from crissa_bridge import connect
    monkeypatch.setattr(connect, "endpoint", lambda *a, **k: {"url": "https://example.com/v1/chat/completions", "model": "m"})
    with pytest.raises(RuntimeError):
        review_call.ask_brain([{"role": "user", "content": "x"}])


# ---------------------------------------------------------------- the sheet and the done line
def test_the_work_sheet_gets_a_draft_banner_and_a_review_step():
    st = WS.build_step("fill_template", {}, "Wrote x", {"written": True, "template": "t", "output": "x-DRAFT.xlsx", "filled": 1,
                                                       "found": 1, "missing": [], "fields": [], "banner": review_stamp.DRAFT_TEXT})
    assert st["payload"]["banner"] == "DRAFT - not yet checked"
    bad = WS.build_step("review_deliverable", {}, "REVIEW FAILED", {"ok": True, "deliverable": "x-DRAFT.xlsx", "verdict": "FAILED",
                                                                   "flags": ["NOT TRACED: a = 5"], "rows": [{"field": "a", "value": "5",
                                                                   "status": "NOT TRACED", "where": "w"}], "traced": 0, "figures": 1})
    assert bad["stage"] == "review" and bad["flag"].startswith("1 problem") and bad["payload"]["verdict"] == "FAILED"
    ok = WS.build_step("review_deliverable", {}, "REVIEW PASSED", {"ok": True, "deliverable": "x-DRAFT.xlsx", "verdict": "CHECKED",
                                                                  "flags": [], "rows": [], "stamp": "CHECKED 2026-12-14 - 1 figure traced to the sources",
                                                                  "checked_file": "x-CHECKED.xlsx", "traced": 1})
    assert ok["flag"] == "" and ok["payload"]["checked_file"] == "x-CHECKED.xlsx"
    html = (ROOT / "display" / "crissa-work.html").read_text()
    assert 'step.stage === "review"' in html and "p.banner" in html


def test_a_failed_review_pulls_the_card_and_the_sheet_keeps_the_list(home, monkeypatch):
    monkeypatch.setenv("CRISSA_WORK_ON_SCREEN", "0")
    sent = []
    _job(home, dict(GOOD, sqft="99,999"))
    calls = type("C", (), {"done": lambda self: [{"id": "c9", "name": "review_deliverable",
                                                  "args": json.dumps({"deliverable": "summary-DRAFT.xlsx"})}]})()
    display_call.run(calls, "http://127.0.0.1:1/v1/display-tool", post=lambda url, body: sent.append(body) or {"result": "cleared"})
    assert any((b.get("name") == "display" and b["arguments"].get("what") == "clear") for b in sent)


def test_the_done_line_says_draft_then_checked(home, monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_JOB_HOLD", "1")
    job_hold.note_fill({"written": True, "output": "summary-DRAFT.xlsx", "filled": 4, "missing": [], "fields": [], "banner": "DRAFT"})
    assert job_hold.take_done_line().endswith("It is a draft until it is checked.")
    job_hold.note_fill({"written": True, "output": "summary-DRAFT.xlsx", "filled": 4, "missing": [], "fields": [], "banner": "DRAFT"})
    job_hold.note_review({"deliverable": "summary-DRAFT.xlsx", "checked_file": "summary-CHECKED.xlsx", "verdict": "CHECKED", "traced": 3, "flags": []})
    assert job_hold.take_done_line() == "Done. The file summary CHECKED.xlsx is checked: 3 figures traced to the documents."
    job_hold.note_review({"deliverable": "summary-DRAFT.xlsx", "verdict": "FAILED", "traced": 0, "flags": ["a", "b"]})
    assert job_hold.take_done_line() == "The check found 2 problems in summary DRAFT.xlsx, so it stays a draft."


def test_the_tool_is_offered_only_with_the_loop_and_the_template_tool(home, monkeypatch):
    assert [t["function"]["name"] for t in review_call.tools()] == ["review_deliverable"]
    monkeypatch.setenv("CRISSA_TEMPLATE_TOOL", "0")
    assert review_call.tools() == []


# ---------------------------------------------------------------- ROUND 2: the repair, the percent, the bridge's own check
def _gap_deal(home: Path):
    src = home / "documents" / "gap.xlsx"
    _xlsx(src, {"S": [["Item", "Amount"], ["OM rent", 831000], ["Rent roll", 792000], ["Broker NOI", 573000], ["T12 NOI", 552800]]})
    t = home / "documents" / "gap-template.xlsx"
    _xlsx(t, {"Out": [["Rent gap", "{{rent_gap}}"], ["NOI gap", "{{noi_gap}}"], ["Name", "{{name}}"]]})
    return src, t


def test_the_bridge_checks_at_once_after_a_fill_and_says_how_to_clear(home_auto):
    src, t = _gap_deal(home_auto)
    _bridge("read_document", {"path": str(src)})
    out = _bridge("fill_template", {"template_path": str(t), "output_name": "gap",
                                    "values": {"rent_gap": "$39,000", "noi_gap": "$20,200", "name": "Harbor"}})
    assert "--- THE CHECK RAN AT ONCE ---" in out and "REVIEW FAILED: 2 problem(s)" in out
    assert "NOT TRACED: rent_gap = $39,000" in out and "run calculate on it with the source figures" in out
    assert "Check 1 of 2" in out
    assert not (home_auto / "outputs" / "gap-CHECKED.xlsx").exists()


def test_the_repair_round_draft_to_checked_in_two_checks(home_auto):
    src, t = _gap_deal(home_auto)
    _bridge("read_document", {"path": str(src)})
    out = _bridge("fill_template", {"template_path": str(t), "output_name": "gap",
                                    "values": {"rent_gap": "$39,000", "noi_gap": "$20,200", "name": "Harbor"}})
    assert "REVIEW FAILED" in out
    _bridge("calculate", {"action": "expr", "expression": "831000 - 792000", "label": "Rent gap"})
    _bridge("calculate", {"action": "expr", "expression": "573000 - 552800", "label": "NOI gap"})
    res = _bridge("review_deliverable", {"deliverable": "gap-DRAFT.xlsx"})
    assert res.startswith("REVIEW PASSED: 2 figures traced"), res
    assert (home_auto / "outputs" / "gap-CHECKED.xlsx").is_file()
    rec = json.loads((home_auto / "outputs" / "gap-CHECKED.review.json").read_text())
    assert rec["reviews"] == 2 and len(rec["calcs"]) == 2


def test_at_most_two_checks_then_it_stays_draft_and_says_so(home_auto):
    src, t = _gap_deal(home_auto)
    _bridge("read_document", {"path": str(src)})
    _bridge("fill_template", {"template_path": str(t), "output_name": "gap",
                              "values": {"rent_gap": "$39,000", "noi_gap": "$20,200", "name": "Harbor"}})
    second = _bridge("review_deliverable", {"deliverable": "gap-DRAFT.xlsx"})
    assert "check 2 of 2" in second and "STAYS A DRAFT" in second
    third = _bridge("review_deliverable", {"deliverable": "gap-DRAFT.xlsx"})
    assert "checked 2 times and is still a DRAFT" in third and "rent_gap" in third
    assert not (home_auto / "outputs" / "gap-CHECKED.xlsx").exists()


def test_a_calculation_that_gives_another_number_is_a_mismatch_with_both_numbers(home_auto):
    src, t = _gap_deal(home_auto)
    _bridge("read_document", {"path": str(src)})
    _bridge("fill_template", {"template_path": str(t), "output_name": "gap",
                              "values": {"rent_gap": "$40,000", "noi_gap": "$20,200", "name": "Harbor"}})
    _bridge("calculate", {"action": "expr", "expression": "831000 - 792000", "label": "Rent gap"})
    res = _bridge("review_deliverable", {"deliverable": "gap-DRAFT.xlsx"})
    assert "MISMATCH: rent_gap says $40,000, but calculation 1 (Rent gap: 831,000 - 792,000) gives 39,000" in res


def test_a_calculation_made_before_the_fill_counts_and_one_from_nowhere_does_not(home_auto):
    src, t = _gap_deal(home_auto)
    _bridge("read_document", {"path": str(src)})
    _bridge("calculate", {"action": "expr", "expression": "831000 - 792000", "label": "Rent gap"})
    out = _bridge("fill_template", {"template_path": str(t), "output_name": "gap",
                                    "values": {"rent_gap": "$39,000", "noi_gap": "$20,200", "name": "Harbor"}})
    assert "NOT TRACED: noi_gap" in out
    assert "NOT TRACED: rent_gap" not in out


# percent = decimal, thousands, K / M, rounding
@pytest.mark.parametrize("field,source,traces", [
    ("6.5%", "0.065", True), ("5.76%", "0.0576", True), ("0.065", "6.5%", True), ("6.5%", "6.50%", True),
    ("$16,000,000", "16000000", True), ("$16M", "16,000,000", True), ("$9.6M", "9,648,000", True), ("$9.65M", "9,648,000", True),
    ("16000000", "$16.0M", True), ("18,500", "18500", True), ("$1,040,000", "1.04 million", True),
    ("6.6%", "0.065", False), ("$9.7M", "9,648,000", False), ("$9.64M", "9,648,000", False), ("$9.6M", "9,740,000", False),
    ("65%", "0.65", True), ("65", "0.65", False), ("0.65", "65", False), ("$16.5M", "16,000,000", False),
])
def test_the_trace_rule_is_the_same_number_or_rounding_or_percent_decimal(field, source, traces):
    v, d, raw = review_call.numbers(field)[0]
    units = [{"file": "f", "place": "p", "text": source}]
    assert bool(review_call.find_number(v, d, units, raw)) is traces


def test_a_percent_in_a_memo_traces_to_a_decimal_cell_end_to_end(home_auto):
    src = home_auto / "documents" / "rates.xlsx"
    _xlsx(src, {"S": [["Cap rate", 0.065], ["Price", 16000000]]})
    t = home_auto / "documents" / "rt.xlsx"
    _xlsx(t, {"O": [["Cap", "{{cap}}"], ["Price", "{{price}}"]]})
    _bridge("read_document", {"path": str(src)})
    out = _bridge("fill_template", {"template_path": str(t), "output_name": "rt", "values": {"cap": "6.5%", "price": "$16M"}})
    assert "REVIEW PASSED: 2 figures traced" in out


def test_the_job_line_is_in_her_skill_and_the_fill_note_says_the_check_follows():
    sk = (ROOT / "modules" / "ear" / "skills" / "doc-to-deliverable" / "SKILL.md").read_text()
    assert "Worked-out figures go through `calculate` first" in sk and "review_deliverable" in sk
