"""Build 29: read_document gives FRESH totals for an .xlsx (modules/ear/crissa_bridge/xlsx_fresh.py; CRISSA_DOC_FRESH_TOTALS, default on,
0 = today's reader). A formula cell's stored value is stale when a program without a calculation engine wrote the file.
Fixtures are written with zipfile (openpyxl is not installed here): formulas with NO stored value, WRONG stored values, saved fresh.
Model-free, no ports; the LibreOffice cases run only where soffice exists and use their own scratch profile."""
from __future__ import annotations

import hashlib
import shutil
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "modules" / "ear") not in sys.path:
    sys.path.insert(0, str(ROOT / "modules" / "ear"))
from crissa_bridge import local_docs, xlsx_fresh  # noqa: E402

DEAL = ROOT / "tests" / "fixtures" / "rehearsal_deal_20261212" / "02_rent_roll_and_t12_pacific_palms_invented.xlsx"


def _book(path: Path, sheets: dict, extra: dict | None = None) -> Path:
    """sheets = {name: {ref: value | ("f", formula, stored_or_None)}}"""
    names = list(sheets)
    wb = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
          'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
          + "".join('<sheet name="%s" sheetId="%d" r:id="rId%d"/>' % (n, i, i) for i, n in enumerate(names, 1)) + "</sheets></workbook>")
    rels = ('<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + "".join('<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
                      'Target="worksheets/sheet%d.xml"/>' % (i, i) for i in range(1, len(names) + 1)) + "</Relationships>")
    ct = ('<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
          '<Default Extension="xml" ContentType="application/xml"/>'
          '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
          + "".join('<Override PartName="/xl/worksheets/sheet%d.xml" ContentType="application/vnd.openxmlformats-officedocument.'
                    'spreadsheetml.worksheet+xml"/>' % i for i in range(1, len(names) + 1)) + "</Types>")
    root_rels = ('<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                 '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
                 'Target="xl/workbook.xml"/></Relationships>')
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", ct)
        z.writestr("_rels/.rels", root_rels)
        z.writestr("xl/workbook.xml", wb)
        for en, ed in (extra or {}).items():
            z.writestr(en, ed)
        z.writestr("xl/_rels/workbook.xml.rels", rels)
        for i, n in enumerate(names, 1):
            rows: dict = {}
            for ref, v in sheets[n].items():
                rows.setdefault(int("".join(ch for ch in ref if ch.isdigit())), []).append((ref, v))
            body = ""
            for r in sorted(rows):
                body += '<row r="%d">' % r
                for ref, v in rows[r]:
                    if isinstance(v, tuple):
                        body += '<c r="%s"><f>%s</f>%s</c>' % (ref, v[1].replace("&", "&amp;").replace("<", "&lt;"),
                                                              "" if v[2] is None else "<v>%s</v>" % v[2])
                    elif isinstance(v, str):
                        body += '<c r="%s" t="inlineStr"><is><t>%s</t></is></c>' % (ref, v)
                    else:
                        body += '<c r="%s"><v>%s</v></c>' % (ref, v)
                body += "</row>"
            z.writestr("xl/worksheets/sheet%d.xml" % i, '<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="http://schemas.openxmlformats.org/'
                       'spreadsheetml/2006/main"><sheetData>%s</sheetData></worksheet>' % body)
    return path


def _read(p: Path, **kw) -> str:
    return local_docs.read_xlsx(p, **kw)[0]


def _md5(p: Path) -> str:
    return hashlib.md5(p.read_bytes()).hexdigest()


def _sheet(total_stored, extra=None):
    d = {"A1": "Rent", "B1": 1000, "B2": 1500, "B3": 500, "A4": "Total", "B4": ("f", "SUM(B1:B3)", total_stored),
         "A5": "Annual", "B5": ("f", "B4*12", None if total_stored is None else (total_stored * 12))}
    d.update(extra or {})
    return {"Rent_Roll": d}


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.delenv("CRISSA_DOC_FRESH_TOTALS", raising=False)
    monkeypatch.setenv("CRISSA_DOC_RECALC_LIBREOFFICE", "0")          # the python road unless a test asks for LibreOffice


def test_a_file_saved_fresh_is_read_as_saved_with_no_note(tmp_path):
    p = _book(tmp_path / "fresh.xlsx", _sheet(3000))
    t = _read(p)
    assert "NOTE" not in t and "| Total | 3000 |" in t and "| Annual | 36000 |" in t


def test_formulas_with_no_stored_value_are_calculated_and_it_says_so(tmp_path):
    p = _book(tmp_path / "novals.xlsx", _sheet(None))
    t = _read(p)
    assert t.startswith("NOTE: the totals in this file were not recalculated since it was changed")
    assert "| Total | 3000 |" in t and "| Annual | 36000 |" in t and "=SUM" not in t
    assert "The file itself was not changed." in t


def test_wrong_stored_values_are_replaced_and_the_change_is_named(tmp_path):
    p = _book(tmp_path / "wrong.xlsx", _sheet(2500))             # one rent was raised by 500 and nothing recalculated
    t = _read(p)
    assert "NOTE: the totals in this file were not recalculated" in t
    assert "| Total | 3000 |" in t and "| Annual | 36000 |" in t and "2500" not in t.split("\n\n", 1)[1]
    assert "Rent_Roll!B4 2500 -> 3000" in t and "Rent_Roll!B5 30000 -> 36000" in t


def test_a_formula_across_sheets_and_round_and_a_range_are_proven(tmp_path):
    p = _book(tmp_path / "x.xlsx", {"Sheet A": {"A1": 10, "A2": 20.5, "A3": ("f", "ROUND(A1*A2*0.0333,2)", 1)},
                                    "B": {"A1": ("f", "'Sheet A'!A3+MAX('Sheet A'!A1:A2)-MIN(C1:C1)", 5)}})
    t = _read(p)
    assert "6.83" in t   # ROUND(10*20.5*0.0333=6.8265, 2) = 6.83; 6.83+20.5-0 = 27.33
    assert "| 27.33 |" in t


def test_the_source_file_is_never_written(tmp_path):
    p = _book(tmp_path / "wrong.xlsx", _sheet(2500))
    before, mt = _md5(p), p.stat().st_mtime_ns
    _read(p)
    assert _md5(p) == before and p.stat().st_mtime_ns == mt
    assert sorted(x.name for x in tmp_path.iterdir()) == ["wrong.xlsx"]         # nothing was left beside it


def test_the_kill_value_gives_todays_reader(tmp_path, monkeypatch):
    p = _book(tmp_path / "wrong.xlsx", _sheet(2500))
    monkeypatch.setenv("CRISSA_DOC_FRESH_TOTALS", "0")
    t = _read(p)
    assert "NOTE" not in t and "| Total | 2500 |" in t
    p2 = _book(tmp_path / "novals.xlsx", _sheet(None))
    assert "=SUM(B1:B3)" in _read(p2)                                            # no value: the formula text, as before


def test_an_unprovable_formula_is_named_honestly_when_no_engine_can_help(tmp_path):
    p = _book(tmp_path / "u.xlsx", {"S": {"A1": 1, "A2": 2, "A3": ("f", "SUM(A1:A2)", 99), "A4": ("f", "VLOOKUP(A1,A1:A2,1,0)", 7),
                                          "A5": ("f", "A4*2", 14)}})
    t = _read(p)
    assert "I could NOT recalculate" in t and "S!A4 (function VLOOKUP)" in t and "S!A5" in t
    assert "| 3 |" in t and "7 (saved, may be out of date)" in t and "14 (saved, may be out of date)" in t


def test_a_file_whose_only_unknown_is_unprovable_but_everything_else_agrees_is_left_as_saved(tmp_path):
    p = _book(tmp_path / "ok.xlsx", {"S": {"A1": 1, "A2": 2, "A3": ("f", "SUM(A1:A2)", 3), "A4": ("f", "VLOOKUP(A1,A1:A2,1,0)", 1)}})
    t = _read(p)
    assert "NOTE" not in t and "| 3 |" in t


def test_division_by_zero_and_text_in_arithmetic_are_unprovable_not_wrong(tmp_path):
    p = _book(tmp_path / "d.xlsx", {"S": {"A1": 0, "A2": "x", "A3": ("f", "5/A1", None), "A4": ("f", "A2+1", None), "A5": ("f", "SUM(A1:A2)", None)}})
    t = _read(p)
    assert "S!A3 (division by zero)" in t and "S!A4 (text where a number is needed)" in t
    assert "| 0 |" in t                                                            # SUM ignores the text cell


def test_the_deal_with_one_rent_changed_and_stale_totals_reads_right(tmp_path):
    """The owner's film: change one rent, run again. Form B of the 12-13 two-run proof: the cell changed, the cached totals left."""
    out = tmp_path / "dealB.xlsx"
    with zipfile.ZipFile(DEAL) as zin, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zo:
        for n in zin.namelist():
            d = zin.read(n)
            if n == "xl/worksheets/sheet1.xml":
                s = d.decode()
                assert '<c r="F2"><v>2750</v></c>' in s
                d = s.replace('<c r="F2"><v>2750</v></c>', '<c r="F2"><v>3250</v></c>').encode()
            zo.writestr(n, d)
    t = _read(out)
    assert "NOTE: the totals in this file were not recalculated" in t
    rr = t.split("## Sheet: T12_Statement")[0]                  # the T12 sheet holds its own typed 792000 (not a formula of the rent roll)
    assert "| 66500 |" in rr and "| 798000 |" in rr and "| 66000 |" not in rr and "| 792000 |" not in rr
    assert "Rent_Roll!F26 66000 -> 66500" in t and "Rent_Roll!F27 792000 -> 798000" in t
    fresh = _read(DEAL)                                                            # the original, untouched, has nothing to say
    assert "NOTE" not in fresh and "| 66000 |" in fresh and "| 792000 |" in fresh


def test_read_document_carries_the_note_through_run(tmp_path, monkeypatch):
    p = _book(tmp_path / "w.xlsx", _sheet(2500))
    monkeypatch.setenv("CRISSA_LOCAL_DOCS", "1")
    monkeypatch.setenv("CRISSA_DOCS_ROOTS", str(tmp_path))
    local_docs.note_asker("bau", True)
    res = local_docs.run("read_document", {"path": str(p)}, roots=[tmp_path])
    assert "NOTE: the totals" in res and "| Total | 3000 |" in res


@pytest.mark.skipif(not xlsx_fresh.soffice_path(), reason="LibreOffice is not installed here")
def test_libreoffice_calculates_what_python_cannot_prove_on_a_copy(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_DOC_RECALC_LIBREOFFICE", "1")
    p = _book(tmp_path / "lo.xlsx", {"S": {"A1": 1, "A2": 2, "A3": ("f", "SUM(A1:A2)", 99), "A4": ("f", "IF(A1>0,A3*2,0)", 7)}})
    before = _md5(p)
    t = _read(p)
    assert "with LibreOffice (a copy was recalculated)" in t and "| 3 |" in t and "| 6 |" in t, t
    assert "could NOT" not in t and _md5(p) == before and sorted(x.name for x in tmp_path.iterdir()) == ["lo.xlsx"]


@pytest.mark.skipif(not xlsx_fresh.soffice_path(), reason="LibreOffice is not installed here")
def test_libreoffice_and_the_python_evaluator_agree_on_the_deal(tmp_path, monkeypatch):
    out = tmp_path / "dealB.xlsx"
    with zipfile.ZipFile(DEAL) as zin, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zo:
        for n in zin.namelist():
            d = zin.read(n)
            if n == "xl/worksheets/sheet1.xml":
                d = d.decode().replace('<c r="F2"><v>2750</v></c>', '<c r="F2"><v>3250</v></c>').encode()
            zo.writestr(n, d)
    py = _read(out)
    vals, why = xlsx_fresh.libreoffice_values(out, local_docs._read_zip_member, local_docs._xlsx_shared_strings, local_docs._xlsx_sheet_entries)
    assert vals is not None, why
    assert vals["Rent_Roll"]["F26"].value == 66500 and vals["Rent_Roll"]["F27"].value == 798000
    assert "| 66500 |" in py and "| 798000 |" in py


# ---- a file that could reach outside is never handed to LibreOffice (foreman read-back 12-13) ----------------------------------------

class _Spy:
    def __init__(self):
        self.calls = []

    def run(self, *a, **k):
        self.calls.append(a[0] if a else k.get("args"))
        raise AssertionError("LibreOffice (or a wrapper) must not be started for this file")


def _reaching(tmp_path, name, formula=None, extra=None, rels=None):
    f = formula or "SUM(A1:A2)"
    sheets = {"S": {"A1": 1, "A2": 2, "A3": ("f", f, 99), "A4": ("f", "VLOOKUP(A1,A1:A2,1,0)", 7), "A5": ("f", "A1+A2", 99)}}
    ex = dict(extra or {})
    if rels:
        ex["xl/worksheets/_rels/sheet1.xml.rels"] = rels
    return _book(tmp_path / name, sheets, ex)


CASES = {
    "webservice": dict(formula='SUM(A1:A2)+LEN(WEBSERVICE("http://x.example/a"))'),
    "url_in_formula": dict(formula='HYPERLINK("https://x.example/a")'),
    "external_book": dict(formula="[1]Sheet1!A1+SUM(A1:A2)"),
    "external_link_part": dict(extra={"xl/externalLinks/externalLink1.xml": "<externalLink/>"}),
    "vba_member": dict(extra={"xl/vbaProject.bin": b"\xd0\xcf"}),
    "connections": dict(extra={"xl/connections.xml": "<connections/>"}),
    "external_relationship": dict(rels='<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/'
                                       'relationships"><Relationship Id="r1" Type="http://schemas.openxmlformats.org/officeDocument/'
                                       '2006/relationships/oleObject" Target="file:///etc/passwd" TargetMode="External"/></Relationships>'),
}


@pytest.mark.parametrize("name", sorted(CASES))
def test_a_file_that_reaches_outside_never_starts_libreoffice(tmp_path, monkeypatch, name):
    monkeypatch.setenv("CRISSA_DOC_RECALC_LIBREOFFICE", "1")
    spy = _Spy()
    monkeypatch.setattr(xlsx_fresh.subprocess, "run", spy.run)
    monkeypatch.setitem(xlsx_fresh._NETNS, "p", ["bwrap-stub"])
    p = _reaching(tmp_path, name + ".xlsx", **CASES[name])
    before, mt = _md5(p), p.stat().st_mtime_ns
    t = _read(p)
    assert spy.calls == [], spy.calls
    assert "this file reaches outside" in t and "not recalculated" in t and "LibreOffice was not started" in t, t
    assert "I could NOT recalculate" in t and "S!A4 (function VLOOKUP;" in t
    assert "| 3 |" in t                                                  # what its own evaluator can prove is still recalculated
    assert _md5(p) == before and p.stat().st_mtime_ns == mt and sorted(x.name for x in tmp_path.iterdir()) == [name + ".xlsx"]


def test_a_plain_hyperlink_relationship_is_not_a_reason(tmp_path):
    rels = ('<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="r1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink" Target="https://x.example" '
            'TargetMode="External"/></Relationships>')
    p = _reaching(tmp_path, "h.xlsx", rels=rels)
    with zipfile.ZipFile(p) as zf:
        assert xlsx_fresh.scan_outside(zf, local_docs._read_zip_member) == []


def test_the_scratch_profile_sets_each_key_the_schema_names():
    x = xlsx_fresh._XCU
    for path, name, val in (("Calc/Formula/Load", "OOXMLRecalcMode", "0"), ("Calc/Content/Update", "Link", "2"),
                            ("Common/Security/Scripting", "MacroSecurityLevel", "3"), ("Common/Security/Scripting", "DisableMacrosExecution", "true"),
                            ("Common/Security/Scripting", "BlockUntrustedRefererLinks", "true")):
        assert '/org.openoffice.Office.%s"><prop oor:name="%s" oor:op="fuse"><value>%s</value>' % (path, name, val) in x, name


def test_in_office_mode_libreoffice_runs_only_where_it_can_be_given_no_network(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_DOC_RECALC_LIBREOFFICE", "1")
    monkeypatch.setattr(xlsx_fresh, "office_mode", lambda env=None: True)
    spy = _Spy()
    monkeypatch.setattr(xlsx_fresh.subprocess, "run", spy.run)
    monkeypatch.setitem(xlsx_fresh._NETNS, "p", None)                     # no wrapper on this computer
    p = _reaching(tmp_path, "office.xlsx")                                  # a clean file, stale, with a formula python cannot prove
    t = _read(p)
    assert spy.calls == [] and "Office mode: LibreOffice may only run with no network" in t and "S!A4" in t


@pytest.mark.skipif(not (xlsx_fresh.soffice_path() and xlsx_fresh.no_network_prefix()), reason="LibreOffice or a working bwrap is missing")
def test_in_office_mode_with_a_no_network_wrapper_libreoffice_still_recalculates_a_clean_file(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_DOC_RECALC_LIBREOFFICE", "1")
    monkeypatch.setattr(xlsx_fresh, "office_mode", lambda env=None: True)
    p = _book(tmp_path / "lo.xlsx", {"S": {"A1": 1, "A2": 2, "A3": ("f", "SUM(A1:A2)", 99), "A4": ("f", "IF(A1>0,A3*2,0)", 7)}})
    t = _read(p)
    assert "with LibreOffice (a copy was recalculated)" in t and "| 6 |" in t, t


def test_the_wrapper_is_put_in_front_of_soffice_and_dropped_cleanly_where_it_is_missing(tmp_path, monkeypatch):
    seen = []

    class R:
        returncode = 1
        stdout = stderr = ""

    monkeypatch.setattr(xlsx_fresh, "soffice_path", lambda: "/usr/bin/soffice")
    monkeypatch.setattr(xlsx_fresh.subprocess, "run", lambda argv, **k: (seen.append(list(argv)), R())[1])
    p = _book(tmp_path / "w.xlsx", {"S": {"A1": 1}})
    monkeypatch.setitem(xlsx_fresh._NETNS, "p", ["bwrap", "--unshare-net"])
    xlsx_fresh.libreoffice_values(p, local_docs._read_zip_member, local_docs._xlsx_shared_strings, local_docs._xlsx_sheet_entries)
    assert seen[-1][:2] == ["bwrap", "--unshare-net"] and "/usr/bin/soffice" in seen[-1] and "--bind" in seen[-1]
    xlsx_fresh._LO_CACHE.clear()
    monkeypatch.setitem(xlsx_fresh._NETNS, "p", None)
    xlsx_fresh.libreoffice_values(p, local_docs._read_zip_member, local_docs._xlsx_shared_strings, local_docs._xlsx_sheet_entries)
    assert seen[-1][0] == "/usr/bin/soffice"
