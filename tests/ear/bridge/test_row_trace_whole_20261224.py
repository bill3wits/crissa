"""24 Dec (build 31, M2 row-trace-whole): the checker's own row trace took a ROUNDER place as stating a finer figure.

A debt cover of 1.243x was 'traced' by '1.2 miles', 1.199x by a tax rate '1.20%', a percent by the 11 of a date. A place states the
file's figure only where it shows every digit the file shows (find_number(..., whole=True)). The rule is a NEW refusal, so
CRISSA_REVIEW_ROW_WHOLE ships 'report': the record names the fields (row_whole_would / row_whole_reasons) and a note line says how
many; nothing in the file or the stamp moves. '1' holds the file (NOT TRACED); '0' is the trace as before.
Left out, by the table's own clause column and no list: a clause cell ('11.1' beside 'Clause 11' is a reference, not a figure).
A figure a checked calculation gives stays traced. Invented figures only; no network, no brain."""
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
from test_review_loop_20261214 import home  # noqa: E402,F401  (the fixture)
from crissa_bridge import calculate_call, local_docs, review_call, template_fill  # noqa: E402

MEMO = "01_offering_memo_invented.pdf"
T12 = "02_rent_roll_and_t12_invented.xlsx"
SW = "CRISSA_REVIEW_ROW_WHOLE"


def _page(place, text, file=MEMO):
    return {"file": file, "place": place, "text": text, "ocr": False}


def _cell(place, text, left="", head=""):
    return {"file": T12, "place": place, "text": text, "left": left, "head": head, "ocr": False,
            "ctx": ("%s %s %s" % (left, text, head)).strip()}


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.setenv("CRISSA_CALCULATE_TOOL", "1")
    for k in (SW, "CRISSA_REVIEW_STATED_WHOLE", "CRISSA_DRAFT_MARKS", "CRISSA_REVIEW_QUOTE_PROOF", "CRISSA_REVIEW_SILENT_PROOF"):
        monkeypatch.delenv(k, raising=False)
    for m in (local_docs, template_fill, calculate_call, review_call):
        m.note_asker("bau", True)
    (tmp_path / "d.txt").write_text("x")


def _check(tmp_path, fields, units, calcs=None):
    return review_call.check({"calcs": calcs or [], "fields": fields, "reads": []}, tmp_path / "d.txt", units=units)


COVER = [{"name": "dscr_t12", "value": "1.243x"}]                       # a figure field: its own cell
COVER_TEXT = [{"name": "dscr_t12", "value": "1.243x on actual T-12 NOI"}]       # the stored shape: a figure and words
MILES = [_page("page 4", "The property sits 0.7 miles from light-rail transit and 1.2 miles from major employers.")]
RATIO = [_cell("S!C3", "1.2", "DSCR t12", "")]                                   # a rounder cell of the same name
TAX = [_cell("T12!C8", "LA County base tax at 1.20% of $9.6M", "Property_Taxes", "Notes")]


def test_the_default_is_report():
    assert review_call.row_whole_mode() == "report"


def test_report_names_a_cover_traced_only_by_a_distance_and_changes_nothing(tmp_path):
    r = _check(tmp_path, COVER_TEXT, MILES)
    assert r["flags"] == [] and r["row_whole_would"] == ["dscr_t12"], (r["flags"], r.get("row_whole_would"))
    why = r["row_whole_reasons"][0]
    assert why["field"] == "dscr_t12" and why["file"] == MEMO and why["place"] == "page 4"
    assert why["figure"] == "1.243x" and set(why) == {"field", "figure", "file", "place"}


def test_report_names_a_figure_field_traced_only_by_a_rounder_cell(tmp_path):
    r = _check(tmp_path, COVER, RATIO)
    assert r["flags"] == [] and r["rows"][0]["status"] == "TRACED" and r["traced"] == 1
    assert r["row_whole_would"] == ["dscr_t12"] and r["row_whole_reasons"][0]["place"] == "S!C3"
    assert any("row_whole" in n or "digit" in n for n in r["notes"]), r["notes"]


def test_a_tax_rate_does_not_state_a_cover_either(tmp_path, monkeypatch):
    r = _check(tmp_path, [{"name": "dscr_t12", "value": "1.199x - BELOW the 1.20x covenant"}], TAX)
    assert r["row_whole_would"] == ["dscr_t12"]


def test_armed_the_file_is_held_and_the_row_is_not_traced(tmp_path, monkeypatch):
    monkeypatch.setenv(SW, "1")
    r = _check(tmp_path, COVER, RATIO)
    assert any(f.startswith("NOT TRACED: dscr_t12 = 1.243x") and "1.2" in f for f in r["flags"]), r["flags"]
    assert r["rows"][0]["status"] == "NOT TRACED" and r["traced"] == 0
    assert r["fixes"] and "dscr_t12" in r["fixes"][0]
    r = _check(tmp_path, COVER_TEXT, MILES)
    assert any(f.startswith("NOT TRACED: dscr_t12 has 1.243x") for f in r["flags"]), r["flags"]


def test_off_is_the_trace_of_before_byte_for_byte(tmp_path, monkeypatch):
    monkeypatch.setenv(SW, "0")
    for fields, units in ((COVER, RATIO), (COVER_TEXT, MILES)):
        r = _check(tmp_path, fields, units)
        assert r["flags"] == [] and not r.get("row_whole_would") and not any("digit" in n for n in r["notes"])
    assert _check(tmp_path, COVER, RATIO)["rows"][0]["status"] == "TRACED"


def test_a_place_that_shows_every_digit_traces_in_every_mode(tmp_path, monkeypatch):
    units = MILES + RATIO + [_page("page 6", "Debt service coverage ratio 1.243x on trailing income."), _cell("S!C9", "1.243", "DSCR t12", "")]
    for mode in ("report", "1", "0"):
        monkeypatch.setenv(SW, mode)
        for fields in (COVER, COVER_TEXT):
            r = _check(tmp_path, fields, units)
            assert r["flags"] == [] and not r.get("row_whole_would"), (mode, r["flags"])


def test_the_file_figure_rounded_from_the_documents_is_whole(tmp_path, monkeypatch):
    monkeypatch.setenv(SW, "1")
    units = [_page("page 2", "Purchase price $9,600,000 and a cap rate of 5.76%.")]
    r = _check(tmp_path, [{"name": "price", "value": "$9.6M"}, {"name": "cap", "value": "5.8%"}], units)
    assert r["flags"] == [] and not r["row_whole_would"], (r["flags"], r["row_whole_would"])


def test_a_figure_a_checked_calculation_gives_stays_traced(tmp_path, monkeypatch):
    monkeypatch.setenv(SW, "1")
    args = {"action": "cap_rate", "noi": 552800, "value": 9600000, "annual_debt_service": 461049, "equity_invested": 3360000}
    line = review_call.rerun(args)
    units = [_page("page 2", "Net income 552800, price 9600000, debt service 461049, equity 3360000. Located 1.2 miles from rail."),
             ]
    got = review_call.numbers(line)
    cover = next(t[2] for t in got if t[2].endswith("x"))
    r = _check(tmp_path, [{"name": "dscr_t12", "value": cover + " on actual T-12 NOI"}], units, calcs=[{"args": args, "result": line}])
    assert not any("dscr_t12" in f for f in r["flags"]), (cover, r["flags"])
    assert not r.get("row_whole_would")


def test_a_figure_inside_a_text_is_judged_too(tmp_path, monkeypatch):
    txt = [{"name": "risks", "value": "Occupancy is weak and the broker's NOI would have shown a cover of 1.243x."}]
    r = _check(tmp_path, txt, MILES)
    assert r["flags"] == [] and r["row_whole_would"] == ["risks"]
    monkeypatch.setenv(SW, "1")
    r = _check(tmp_path, txt, MILES)
    assert any(f.startswith("NOT TRACED: risks") and "1.243x" in f for f in r["flags"]), r["flags"]


# ---------------------------------------------------------------- the clause column
def test_a_clause_cell_is_left_out_by_the_tables_own_clause_column(home, monkeypatch):
    """The stored run's shape: clause_4 = '11.1' stood on the checklist's 'Clause 11'. It is a reference, not a figure."""
    rec, draft = NS._record(home)
    assert next(f for f in rec["fields"] if f["name"] == "clause_4")["value"] == "11.1"
    res = NS._check(home, rec, draft)
    assert "clause_4" not in (res["row_whole_would"] or []), res["row_whole_would"]
    monkeypatch.setenv(SW, "1")
    res = NS._check(home, rec, draft)
    assert not any("clause_4" in f for f in res["flags"]), res["flags"]


def test_without_the_clause_column_that_cell_would_be_named(home, monkeypatch):
    """The rig itself: the same record, the clause column not read, names clause_4 (so the exclusion above is what spares it)."""
    monkeypatch.setattr(review_call, "clause_cell_fields", lambda *a, **k: set())
    res = NS._check(home, *NS._record(home))
    assert "clause_4" in res["row_whole_would"], res["row_whole_would"]


def test_a_figure_beside_a_clause_table_is_still_judged(home, monkeypatch):
    """The clause column spares only its own cells: a finding's figure finer than every document is named."""
    f = NS._fields(finding_3={"value": "The draft MSA at Clause 12.1 caps liability at fees paid in the three (3) months, a 2.75% share."})
    rec, draft = NS._record(home, f)
    res = NS._check(home, rec, draft)
    assert "clause_4" not in res["row_whole_would"]                  # the clause cell is spared
    # the finding's own figure (not in any document) is a different fault, found by the old trace, not by this rule
    assert "finding_3" not in res["row_whole_would"]


def test_the_record_keeps_the_names_and_not_the_words(home, tmp_path):
    rec, draft = NS._record(home)
    review_call.record_path(draft).write_text(json.dumps(rec), encoding="utf-8")
    review_call.run("review_deliverable", {"deliverable": draft.name}, roots=[home / "documents", home])
    saved = json.loads(review_call.record_path(draft).read_text())
    assert "row_whole_would" in saved and "row_whole_reasons" in saved
    assert all(set(r) <= {"field", "figure", "file", "place"} for r in saved["row_whole_reasons"])
