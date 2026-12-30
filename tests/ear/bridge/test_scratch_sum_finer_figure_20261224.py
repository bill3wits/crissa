"""24 Dec (build 31): a figure that only a guessed calculation gives was stamped CHECKED.

The cause, read off the live-run-2 fixture: the file showed a debt cover of 1.216x; the only thing that gives 1.216 is a calculation
made with a guessed debt service (454,540.80, in no document). The rule of 23 Dec says such a calculation is only a scratch note when
'a document states the figure by itself'; that was decided by the loose rounded trace, and an offering memo's '1.2 miles from major
employers' rounds the same way, so the checker wrote 'its result is stated in the documents'. A place that shows FEWER digits than the
file does not state the file's figure: the extra digits came from the calculation.
Now (CRISSA_REVIEW_STATED_WHOLE, ships 1): for that one decision a document states a figure only where it shows every digit the file
shows (the same number, or the file's is the document's rounded). 0 = as before. Invented figures only; no network, no brain."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import calculate_call, local_docs, review_call, template_fill  # noqa: E402

MEMO = "01_offering_memo_invented.pdf"
T12 = "02_rent_roll_and_t12_invented.xlsx"
GUESS = {"action": "cap_rate", "noi": 552800, "value": 9600000, "annual_debt_service": 454540.8, "equity_invested": 3360000}


def _page(place, text, file=MEMO):
    return {"file": file, "place": place, "text": text, "ocr": False}


def _cell(place, text, left="", head=""):
    return {"file": T12, "place": place, "text": text, "left": left, "head": head, "ocr": False,
            "ctx": ("%s %s %s" % (left, text, head)).strip()}


def _deal():
    """What the invented deal's documents state: the price, the income, the equity. No debt service, no debt cover."""
    return [_page("page 2", "Purchase price $9,600,000. Required equity $3,360,000 (35.0%)."),
            _cell("T12!B20", "552800", "Net operating income", "Trailing 12")]


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.setenv("CRISSA_CALCULATE_TOOL", "1")
    for k in ("CRISSA_REVIEW_STATED_WHOLE", "CRISSA_REVIEW_CALC_USED_BY_UNSTATED", "CRISSA_REVIEW_SCRATCH_CALC", "CRISSA_DRAFT_MARKS"):
        monkeypatch.delenv(k, raising=False)
    for m in (local_docs, template_fill, calculate_call, review_call):
        m.note_asker("bau", True)
    (tmp_path / "d.txt").write_text("x")


def _guess_calc():
    """The calculation with the guessed debt service, its line made by the product's own calculator."""
    line = review_call.rerun(GUESS)
    assert "1.216x" in line and "5.7583%" in line, line          # the rig itself: the guessed sum gives the 1.216x and the 5.7583%
    return {"args": dict(GUESS), "result": line}


def _check(tmp_path, fields, units, calcs=None):
    rec = {"calcs": [_guess_calc()] if calcs is None else calcs, "fields": fields, "reads": []}
    return review_call.check(rec, tmp_path / "d.txt", units=units)


def _calc_flag(r):
    return [f for f in r["flags"] if "NOT TRACED" in f and "calculation 1" in f and "454540.8" in f]


COVER = [{"name": "dscr_t12", "value": "1.216x on actual T-12 NOI"}]


# ---------------------------------------------------------------- the fault
def test_a_distance_that_rounds_the_same_does_not_state_the_cover(tmp_path):
    """The live fixture's own shape: '1.2 miles' is the only 1.2 in the documents."""
    units = _deal() + [_page("page 4", "The property sits 0.7 miles from light-rail transit and 1.2 miles from major employers.")]
    r = _check(tmp_path, COVER, units)
    assert _calc_flag(r), (r["flags"], r["notes"])
    assert r["calcs"][0]["status"] == "FAIL"
    assert not any("stated in the documents" in n for n in r["notes"]), r["notes"]


def test_a_rounder_figure_of_the_same_thing_does_not_state_it_either(tmp_path):
    """Not about miles: a term sheet's '1.2x' is still not the file's 1.216x; the 16 came from the guessed sum."""
    units = _deal() + [_page("page 1", "Minimum debt service coverage: 1.2x on trailing income.", file="03_loan_term_sheet_invented.pdf")]
    r = _check(tmp_path, COVER, units)
    assert _calc_flag(r), (r["flags"], r["notes"])


def test_a_figure_field_with_more_digits_than_its_row_in_the_document(tmp_path):
    units = _deal() + [_cell("Loan!B9", "1.2x", "DSCR", "Value")]
    r = _check(tmp_path, [{"name": "dscr", "value": "1.216x"}], units)
    assert _calc_flag(r), (r["flags"], r["notes"])


def test_a_percent_finer_than_the_documents_decimal(tmp_path):
    """The guessed sum's cap rate is 5.7583%; the sheet stores 0.058: a file that shows 5.76% took it from the sum."""
    units = _deal() + [_cell("T12!B30", "0.058", "Cap rate", "Trailing 12")]
    r = _check(tmp_path, [{"name": "going_in_cap_rate", "value": "5.76% on the purchase price"}], units)
    assert _calc_flag(r), (r["flags"], r["notes"])


# ---------------------------------------------------------------- what must stay a note (the rule of 23 Dec)
def test_the_very_figure_in_a_document_is_still_a_note(tmp_path):
    units = _deal() + [_page("page 1", "Lender's estimate of debt service coverage: 1.216x.", file="03_loan_term_sheet_invented.pdf")]
    r = _check(tmp_path, COVER, units)
    assert not r["flags"], r["flags"]
    assert r["calcs"][0]["status"] == "SCRATCH" and any("stated in the documents" in n for n in r["notes"]), r["notes"]


def test_a_file_figure_rounder_than_the_documents_is_still_a_note(tmp_path):
    """The document shows more digits than the file: the file's figure is the document's, rounded."""
    units = _deal() + [_page("page 1", "Lender's estimate of debt service coverage: 1.2161x.", file="03_loan_term_sheet_invented.pdf")]
    r = _check(tmp_path, COVER, units)
    assert not r["flags"] and r["calcs"][0]["status"] == "SCRATCH", (r["flags"], r["notes"])


def test_a_percent_the_sheet_stores_as_its_decimal_is_still_a_note(tmp_path):
    units = _deal() + [_cell("T12!B30", "0.0576", "Cap rate", "Trailing 12")]
    r = _check(tmp_path, [{"name": "going_in_cap_rate", "value": "5.76% on the purchase price"}], units)
    assert not r["flags"] and r["calcs"][0]["status"] == "SCRATCH", (r["flags"], r["notes"])


def test_money_written_short_in_the_file_is_still_a_note(tmp_path):
    """'$9.6M' in the file against 9,600,000 in the memo: the file is the rounder one. The price alone would not make the guessed sum
    'used' (a document states it); the test keeps that so."""
    r = _check(tmp_path, [{"name": "purchase_price", "value": "$9.6M"}], _deal())
    assert not r["flags"] and r["calcs"][0]["status"] == "SCRATCH", (r["flags"], r["notes"])


def test_the_same_number_with_a_closing_zero_is_the_same_number(tmp_path):
    units = _deal() + [_page("page 1", "Lender's estimate of debt service coverage: 1.2160x.", file="03_loan_term_sheet_invented.pdf")]
    r = _check(tmp_path, COVER, units)
    assert not r["flags"], r["flags"]


# ---------------------------------------------------------------- the switch
def test_switch_0_is_as_before(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_STATED_WHOLE", "0")
    units = _deal() + [_page("page 4", "The property sits 0.7 miles from light-rail transit and 1.2 miles from major employers.")]
    r = _check(tmp_path, COVER, units)
    assert not r["flags"] and any("stated in the documents" in n for n in r["notes"]), (r["flags"], r["notes"])


def test_the_switch_reader():
    assert review_call.stated_whole_on({}) is True
    assert review_call.stated_whole_on({"CRISSA_REVIEW_STATED_WHOLE": "0"}) is False
    assert review_call.stated_whole_on({"CRISSA_REVIEW_STATED_WHOLE": "1"}) is True


# ---------------------------------------------------------------- the rule itself
@pytest.mark.parametrize("file_fig, doc_fig, whole", [
    ("1.216x", "1.2", False),            # the document is the rounder one
    ("1.216x", "1.216x", True),
    ("1.216x", "1.2160", True),          # the same number
    ("1.22x", "1.216x", True),           # the file is the rounder one
    ("$461,049.04", "$461,049", False),
    ("$461,049", "$461,049.04", True),
    ("$9.6M", "9,600,000", True),
    ("9,600,000", "$9.6M", True),        # the same number, written short in the document
    ("9,640,000", "$9.6M", False),
    ("5.76%", "0.058", False),
    ("5.76%", "0.0576", True),
    ("5.8%", "0.0576", True),
    ("0.0576", "5.8%", False),
    ("0.058", "5.76%", True),
])
def test_whole_is_the_trace_rule_minus_the_rounder_document(file_fig, doc_fig, whole):
    (v, d, raw), (s, sd, sraw) = review_call.numbers(file_fig)[0], review_call.numbers(doc_fig)[0]
    assert review_call._match(v, d, raw, s, sd, sraw), "the loose trace takes every pair of this table"
    assert review_call._match(v, d, raw, s, sd, sraw, whole=True) is whole


def test_find_number_whole_passes_the_rounder_place_by(tmp_path):
    units = [_page("page 4", "1.2 miles from major employers"), _page("page 9", "coverage of 1.2163x")]
    assert review_call.find_number(1.216, 3, units, "1.216x")["place"] == "page 4"
    assert review_call.find_number(1.216, 3, units, "1.216x", whole=True)["place"] == "page 9"
    assert review_call.find_number(1.216, 3, units[:1], "1.216x", whole=True) is None
