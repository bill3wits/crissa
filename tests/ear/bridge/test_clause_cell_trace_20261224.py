"""24 Dec (build 31, N1 clause-cell-trace): a bare clause number in the table's own clause column is a REFERENCE, not a figure.

The stored lease lists stayed DRAFT for a false reason: the figure check read '11.1' in the clause column as a labelled figure and
flagged it ('that number is in the lease, line 133 under a different label'), 5 to 12 rows a run. A cell of the table's own clause column
(found by the table's rows and the documents' numbering, never a list of words) whose numbers are each a numbered line of a document read
is traced to that line. A number that is NO numbered line of any document read stays flagged and says so.
CRISSA_REVIEW_CLAUSE_CELL: report (default; the record names what would be traced and what would still be flagged) | 1 | 0.
Invented text only; no network, no brain."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", Path(__file__).resolve().parent):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_law_not_stated_20261224 as NS  # noqa: E402
import test_review_loop_20261214 as RL  # noqa: E402
from test_review_loop_20261214 import home  # noqa: E402,F401  (the fixture)
from crissa_bridge import review_call  # noqa: E402

SW = "CRISSA_REVIEW_CLAUSE_CELL"
CHECK = ("12.1", "11.1", "6.2", "9.1", "7.1")             # the checklist's own 'where to look' cells, BARE (as in the stored lease)


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.delenv(SW, raising=False)
    monkeypatch.setenv("CRISSA_REVIEW_SILENT_PROOF", "0")
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_PROOF", "0")


def _bare(h: Path, fields=None):
    """The NS matter, its checklist cells written bare ('11.1', not 'Clause 11.1'): the shape that was flagged."""
    d = NS._law(h)
    RL._xlsx(d / "checklist.xlsx", {"Checklist": [["#", "Checklist item", "Firm's standard position", "Where to look"]] + [
        [n, t, s, c] for (n, t, s), c in zip(NS.ROWS, CHECK)]})
    return NS._record(h, fields)


def _fields(**over):
    base = {k: v for k, v in {f["name"]: {kk: vv for kk, vv in f.items() if kk != "name"} for f in NS._fields()}.items()}
    base.update(over)
    return [dict({"name": k}, **v) for k, v in sorted(base.items())]


def _flagged(res, name):
    return [f for f in res["flags"] if (": %s " % name) in f or (": %s=" % name) in f]


def test_the_default_is_report():
    assert review_call.clause_cell_mode() == "report"
    assert review_call.clause_cell_mode({SW: "1"}) == "1" and review_call.clause_cell_mode({SW: "off"}) == "0"


def test_the_ground_the_bare_cell_is_flagged_as_a_figure(home):
    rec, draft = _bare(home)
    res = NS._check(home, rec, draft)
    assert any("different label" in f and "clause_4" in f for f in res["flags"]), res["flags"]


def test_report_changes_no_verdict_and_names_what_it_would_trace(home):
    rec, draft = _bare(home)
    res = NS._check(home, rec, draft)
    base = review_call_flags_off(home, rec, draft)
    assert res["flags"] == base
    would = res["clause_cell_would"]
    assert "clause_4" in would
    got = {r["field"]: r for r in res["clause_cell_reasons"]}
    assert got["clause_4"]["kind"] == "traced" and got["clause_4"]["file"] == "msa.docx" and got["clause_4"]["labels"] == ["11.1"]
    assert any("clause cell" in n for n in res["notes"]), res["notes"]


def review_call_flags_off(h, rec, draft):
    import os
    old = os.environ.get(SW)
    os.environ[SW] = "0"
    try:
        return NS._check(h, rec, draft)["flags"]
    finally:
        if old is None:
            del os.environ[SW]
        else:
            os.environ[SW] = old


def test_armed_a_bare_clause_cell_is_traced_to_its_line(home, monkeypatch):
    rec, draft = _bare(home)
    monkeypatch.setenv(SW, "1")
    res = NS._check(home, rec, draft)
    assert not _flagged(res, "clause_4") and not any("different label" in f and "clause_" in f for f in res["flags"]), res["flags"]
    row = next(r for r in res["rows"] if r["field"] == "clause_4")
    assert row["status"] == "TRACED" and "msa.docx" in row["where"] and "11.1" in row["where"], row


def test_armed_a_number_that_is_no_line_stays_flagged_and_says_so(home, monkeypatch):
    f = _fields(clause_4={"value": "11.9"})
    rec, draft = _bare(home, f)
    monkeypatch.setenv(SW, "1")
    res = NS._check(home, rec, draft)
    msgs = _flagged(res, "clause_4")
    assert msgs and "11.9" in msgs[0] and "no document read has a numbered line 11.9" in msgs[0], res["flags"]
    monkeypatch.setenv(SW, "report")
    res = NS._check(home, rec, draft)
    assert {r["field"]: r["kind"] for r in res["clause_cell_reasons"]}["clause_4"] == "flagged"


def test_off_is_the_trace_of_before(home, monkeypatch):
    rec, draft = _bare(home)
    monkeypatch.setenv(SW, "0")
    res = NS._check(home, rec, draft)
    assert any("different label" in f for f in res["flags"]) and not res.get("clause_cell_would")


def test_a_figure_outside_the_clause_column_is_not_spared(home, monkeypatch):
    """A figure in a finding cell is still traced by the old rule; only the clause column's own cells are references."""
    f = _fields(finding_3={"value": "12.1"})
    rec, draft = _bare(home, f)
    monkeypatch.setenv(SW, "1")
    res = NS._check(home, rec, draft)
    assert not any(r["field"] == "finding_3" for r in res["clause_cell_reasons"] or []), res["clause_cell_reasons"]


def test_a_cell_with_other_numbers_falls_to_the_old_trace(home, monkeypatch):
    f = _fields(clause_4={"value": "11.1 and a fee of $4,500,000"})
    rec, draft = _bare(home, f)
    monkeypatch.setenv(SW, "1")
    res = NS._check(home, rec, draft)
    assert not any(r["field"] == "clause_4" and r["kind"] == "traced" for r in res["clause_cell_reasons"] or [])


def test_no_clause_table_no_judgement(tmp_path):
    (tmp_path / "d.txt").write_text("x")
    r = review_call.check({"calcs": [], "fields": [{"name": "price", "value": "$9,600,000"}], "reads": []}, tmp_path / "d.txt",
                          units=[{"file": "memo.pdf", "place": "page 1", "text": "Price $9,600,000", "ocr": False}])
    assert not r["clause_cell_would"] and not r["clause_cell_reasons"]


def test_the_record_keeps_names_and_places_not_words(home):
    rec, draft = _bare(home)
    review_call.record_path(draft).write_text(json.dumps(rec), encoding="utf-8")
    review_call.run("review_deliverable", {"deliverable": draft.name}, roots=[home / "documents", home])
    saved = json.loads(review_call.record_path(draft).read_text())
    assert "clause_cell_would" in saved and "clause_cell_reasons" in saved
    assert all(set(r) <= {"field", "kind", "labels", "file", "place"} for r in saved["clause_cell_reasons"])


def test_a_clause_a_tracked_change_deleted_is_a_line_of_the_text_before(home, monkeypatch):
    """The stored NDA run: 'Clause 7' was deleted by the other side's redline; the row cites a line the document had."""
    rec, draft = _bare(home, _fields(clause_4={"value": "11.9"}))
    monkeypatch.setattr(review_call, "_original_texts", lambda r, roots=None: {"msa.docx": "11.9 A clause the redline deleted."})
    monkeypatch.setenv(SW, "1")
    res = NS._check(home, rec, draft)
    assert not _flagged(res, "clause_4"), res["flags"]
    row = next(r for r in res["rows"] if r["field"] == "clause_4")
    assert row["status"] == "TRACED" and "tracked changes" in row["where"], row
