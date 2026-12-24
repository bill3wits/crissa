"""THE FILE INTAKE (build 30, T8; his YES 12-16, share PROCEDURE-20261216-file-intake.md): the type from the bytes, what reaches
outside in a .docx / .pptx / .xlsx / PDF, an .xls only through a fenced copy, one record line per intake (shape only in Office).
CRISSA_INTAKE = report (default) | enforce | off. No LibreOffice runs here: the conversion is faked."""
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

from crissa_bridge import home, intake, local_docs, office_clean  # noqa: E402

CT = ('<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
      '<Default Extension="xml" ContentType="application/xml"/>%s</Types>')
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
REL_HEAD = '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'


def _docx(path: Path, text="Purchase price: $9,600,000", rels="", extra=None, ct_extra=""):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", CT % ct_extra)
        z.writestr("word/document.xml", '<w:document xmlns:w="%s"><w:body><w:p><w:r><w:t>%s</w:t></w:r></w:p></w:body></w:document>'
                   % (W, text))
        z.writestr("word/_rels/document.xml.rels", REL_HEAD + rels + "</Relationships>")
        for n, b in (extra or {}).items():
            z.writestr(n, b)


def _pptx(path: Path, slides, extra=None):
    A = "http://schemas.openxmlformats.org/drawingml/2006/main"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", CT % "")
        z.writestr("ppt/presentation.xml", "<p/>")
        for i, paras in enumerate(slides, 1):
            body = "".join('<a:p><a:r><a:t>%s</a:t></a:r></a:p>' % t for t in paras)
            z.writestr("ppt/slides/slide%d.xml" % i, '<p:sld xmlns:p="x" xmlns:a="%s"><p:cSld>%s</p:cSld></p:sld>' % (A, body))
        for n, b in (extra or {}).items():
            z.writestr(n, b)


def _xlsx(path: Path, value="650000", extra=None):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", CT % "")
        z.writestr("xl/workbook.xml", '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                   '<sheet name="S" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", REL_HEAD + '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/'
                   'officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml", '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                   '<sheetData><row r="1"><c r="A1"><v>%s</v></c></row></sheetData></worksheet>' % value)
        for n, b in (extra or {}).items():
            z.writestr(n, b)


@pytest.fixture()
def docs(tmp_path, monkeypatch):
    d = tmp_path / "documents"
    d.mkdir()
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setattr(home, "HOME", h)
    monkeypatch.delenv("CRISSA_INTAKE", raising=False)
    monkeypatch.delenv("CRISSA_INTAKE_XLS", raising=False)
    monkeypatch.delenv("CRISSA_FILE_SKILL", raising=False)
    monkeypatch.setenv("CRISSA_DOC_FRESH_TOTALS", "0")
    monkeypatch.setattr(office_clean, "active", lambda **k: False)
    local_docs.note_asker("bau", True)
    yield d
    local_docs.note_asker(None, False)


def _read(d: Path, name: str, **a) -> str:
    return local_docs.run("read_document", dict(a, path=name), roots=[d])


def _records(h: Path) -> list:
    p = h / "logs" / "intake.jsonl"
    return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []


def test_a_clean_docx_reads_as_before_and_leaves_one_record(docs):
    _docx(docs / "memo.docx", rels='<Relationship Id="r1" Type="http://x/relationships/hyperlink" Target="https://e.com" '
                                   'TargetMode="External"/>')
    out = _read(docs, "memo.docx")
    assert "Purchase price: $9,600,000" in out and "Intake" not in out          # a plain hyperlink reaches nothing by itself
    rec = _records(home.HOME)
    assert len(rec) == 1 and rec[0]["file"] == "memo.docx" and rec[0]["verdict"] == "read" and rec[0]["kind"] == "zip"


def test_a_docx_that_links_outside_is_read_as_text_only_and_says_so(docs):
    _docx(docs / "memo.docx", rels='<Relationship Id="r1" Type="http://x/relationships/attachedTemplate" '
                                   'Target="https://evil.example/t.dotm" TargetMode="External"/>')
    out = _read(docs, "memo.docx")
    assert "Intake: it links outside (attachedTemplate" in out and "read as plain text only" in out
    assert "Purchase price: $9,600,000" in out
    assert _records(home.HOME)[0]["verdict"] == "text only"


def test_a_docx_with_a_macro_or_an_embedded_object_is_named(docs):
    _docx(docs / "a.docx", extra={"word/vbaProject.bin": b"x", "word/embeddings/oleObject1.bin": b"y"})
    found = intake.check(docs / "a.docx")["found"]
    assert "it carries word/vbaProject.bin" in found and "it carries word/embeddings/oleObject1.bin" in found


def test_a_macro_enabled_document_with_a_docx_name_is_refused_when_enforced(docs, monkeypatch):
    _docx(docs / "m.docx", ct_extra='<Override PartName="/word/document.xml" ContentType="application/vnd.ms-word.document.macroEnabled.main+xml"/>')
    monkeypatch.setenv("CRISSA_INTAKE", "enforce")
    out = _read(docs, "m.docx")
    assert out.startswith("Refused at intake: its name says .docx but it is a macro-enabled document")
    assert "Purchase price" not in out


def test_a_program_named_pdf_is_said_in_report_and_refused_in_enforce(docs, monkeypatch):
    (docs / "deal.pdf").write_bytes(b"MZ\x90\x00\x03\x00\x00\x00\x04\x00" + b"\x00" * 200)
    assert intake.check(docs / "deal.pdf")["why"] == "its name says PDF but its bytes are a program or other binary file"
    monkeypatch.setenv("CRISSA_INTAKE", "enforce")
    out = _read(docs, "deal.pdf")
    assert out == "Refused at intake: its name says PDF but its bytes are a program or other binary file. Nothing in it was read."
    assert _records(home.HOME)[-1]["verdict"] == "refused"
    monkeypatch.setenv("CRISSA_INTAKE", "report")
    intake.gate(docs / "deal.pdf")
    assert _records(home.HOME)[-1]["verdict"] == "read (report: would refuse)"


def test_a_docx_name_on_a_spreadsheet_says_what_it_holds(docs):
    _xlsx(docs / "x.docx")
    assert intake.check(docs / "x.docx")["why"] == "its name says .docx but it holds a .xlsx document"


def test_a_pdf_that_carries_javascript_is_said_never_run(docs):
    (docs / "om.pdf").write_bytes(b"%PDF-1.4\n1 0 obj << /OpenAction 2 0 R /Names << /JavaScript 3 0 R /EmbeddedFiles 4 0 R >> >>")
    r = intake.check(docs / "om.pdf")
    assert r["found"] == ["it carries JavaScript (not run)", "it carries attached files (not run)"]
    assert r["verdict"] == "text only" and "nothing in it ran" in r["note"]
    (docs / "plain.pdf").write_bytes(b"%PDF-1.4\n1 0 obj << /OpenAction 2 0 R /Type /Catalog >>")
    assert intake.check(docs / "plain.pdf")["found"] == []                     # an OpenAction alone is a view setting


def test_an_xlsx_with_an_outside_link_is_read_as_plain_cells(docs):
    _xlsx(docs / "rr.xlsx", extra={"xl/externalLinks/externalLink1.xml": "<x/>"})
    out = _read(docs, "rr.xlsx")
    assert "Intake: it carries xl/externalLinks/externalLink1.xml" in out and "read as plain cells only" in out
    assert "650000" in out


def test_a_pptx_reads_slide_by_slide_and_an_embedded_object_is_named(docs):
    _pptx(docs / "deck.pptx", [["Pacific Palms", "24 units"], ["Asking $9.6M"]])
    out = _read(docs, "deck.pptx")
    assert "slides=2" in out and "--- Slide 1 ---\nPacific Palms\n24 units" in out and "--- Slide 2 ---\nAsking $9.6M" in out
    _pptx(docs / "deck2.pptx", [["x"]], extra={"ppt/embeddings/oleObject1.bin": b"z"})
    assert "Intake: it carries ppt/embeddings/oleObject1.bin" in _read(docs, "deck2.pptx")


def test_an_old_xls_is_refused_until_its_conversion_is_on(docs):
    (docs / "old.xls").write_bytes(intake.OLE_MAGIC + b"\x00" * 500)
    out = _read(docs, "old.xls")
    assert out.startswith("Refused at intake: an old .xls workbook is read only when its conversion is on")
    assert _records(home.HOME)[-1]["verdict"] == "refused"


def test_an_old_xls_is_read_from_a_fenced_copy_and_the_copy_goes(docs, monkeypatch, tmp_path):
    (docs / "old.xls").write_bytes(intake.OLE_MAGIC + b"\x00" * 500)
    monkeypatch.setenv("CRISSA_INTAKE_XLS", "1")
    made = {}

    def fake_convert(src, out_dir):
        t = tmp_path / "crissa-xls-fake"
        (t / "out").mkdir(parents=True)
        _xlsx(t / "out" / "book.xlsx", value="864000")
        made["dir"] = t
        return t / "out" / "book.xlsx", ""
    monkeypatch.setattr(intake, "convert_xls", fake_convert)
    out = _read(docs, "old.xls")
    assert "Source: old.xls (xlsx)" in out and "864000" in out
    assert "converted on a copy with macros off and no network; the original is untouched" in out
    assert not made["dir"].exists()                                            # the copy is gone once read
    assert (docs / "old.xls").read_bytes().startswith(intake.OLE_MAGIC)
    assert _records(home.HOME)[-1]["verdict"] == "converted"


def test_a_converted_xls_that_reaches_outside_is_refused(docs, monkeypatch, tmp_path):
    (docs / "old.xls").write_bytes(intake.OLE_MAGIC + b"\x00" * 500)
    monkeypatch.setenv("CRISSA_INTAKE_XLS", "1")

    def fake_convert(src, out_dir):
        t = tmp_path / "crissa-xls-fake2"
        (t / "out").mkdir(parents=True)
        _xlsx(t / "out" / "book.xlsx", extra={"xl/connections.xml": "<c/>"})
        return t / "out" / "book.xlsx", ""
    monkeypatch.setattr(intake, "convert_xls", fake_convert)
    out = _read(docs, "old.xls")
    assert out.startswith("Refused at intake: the converted copy it carries xl/connections.xml")
    assert not (tmp_path / "crissa-xls-fake2").exists()


def test_no_lo_fence_no_conversion(docs, monkeypatch):
    from crissa_bridge import xlsx_fresh
    monkeypatch.setattr(xlsx_fresh, "soffice_path", lambda: "/usr/bin/soffice")
    monkeypatch.setattr(xlsx_fresh, "no_network_prefix", lambda: None)
    p, why = intake.convert_xls(docs / "x.xls", docs)
    assert p is None and why == "no network fence (bwrap) on this computer, so LibreOffice is not started"


def test_in_office_the_record_keeps_its_shape_and_no_name(docs, monkeypatch):
    monkeypatch.setattr(office_clean, "active", lambda **k: True)
    _docx(docs / "secret-deal.docx")
    _read(docs, "secret-deal.docx")
    rec = _records(home.HOME)[-1]
    assert "file" not in rec and rec["ext"] == ".docx" and rec["verdict"] == "read" and rec["size"] > 0


def test_off_checks_nothing_and_records_nothing(docs, monkeypatch):
    monkeypatch.setenv("CRISSA_INTAKE", "off")
    _docx(docs / "memo.docx", extra={"word/vbaProject.bin": b"x"})
    out = _read(docs, "memo.docx")
    assert "Intake" not in out and _records(home.HOME) == []


def test_the_kit_default_is_report_only():
    assert intake.mode({}) == "report" and intake.mode({"CRISSA_INTAKE": "nonsense"}) == "report"
    assert not intake.xls_on({})


def test_the_judge_and_the_helpers_read_an_xls_through_the_same_intake(docs, monkeypatch, tmp_path):
    from crissa_bridge import helpers_call, review_call
    (docs / "old.xls").write_bytes(intake.OLE_MAGIC + b"\x00" * 500)
    monkeypatch.setenv("CRISSA_INTAKE_XLS", "1")
    n = {"i": 0}

    def fake_convert(src, out_dir):
        n["i"] += 1
        t = tmp_path / ("crissa-xls-j%d" % n["i"])
        (t / "out").mkdir(parents=True)
        _xlsx(t / "out" / "book.xlsx", value="864000")
        return t / "out" / "book.xlsx", ""
    monkeypatch.setattr(intake, "convert_xls", fake_convert)
    units = review_call.units_of(docs / "old.xls", {})
    assert [{k: u[k] for k in ("file", "place", "text")} for u in units] == [{"file": "old.xls", "place": "S!A1", "text": "864000"}]   # (12-18) units also carry ctx (the label-aware judge)       # the judge can trace a figure from it
    monkeypatch.setenv("CRISSA_INTAKE_XLS", "0")
    with pytest.raises(ValueError, match="conversion is on"):
        review_call.units_of(docs / "old.xls", {})
    monkeypatch.setenv("CRISSA_HELPERS_FACE_FIRST", "off")
    monkeypatch.setenv("CRISSA_INTAKE", "enforce")
    (docs / "fake.pdf").write_bytes(b"MZ" + b"\x00" * 300)
    r = helpers_call.run_helper("x", "fake.pdf", tools=("read_document",), roots=[docs], user=True,
                                ask=lambda m: pytest.fail("no brain call for a refused file"))
    assert not r["ok"] and r["error"].startswith("Refused at intake: its name says PDF")
    assert not any(p.name.startswith("crissa-xls-") for p in tmp_path.iterdir())
