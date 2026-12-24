"""Checker (12-18), found in the rehearsal's runs: the trace rule 'the same number rounded to the shorter one's precision' let a
percent such as 4.7% be 'traced' to ANY source cell that holds 0 (4.7% = 0.047, which rounds to 0 at the cell's precision), and a
'5.76%' that no source holds was reported as 'in the sources under another label' (the same zero). A rounded match needs the coarser
side to keep two significant digits; the 'under another label' claim needs the very same number. A text field named for a document
('rent_roll_actual_occupancy') has its figures traced in that document. No network, no brain."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import review_call as rc  # noqa: E402


def test_a_zero_cell_traces_nothing():
    assert not rc._match(4.7, 1, "4.7%", 0.0, 0, "0")
    assert not rc._match(5.76, 2, "5.76%", 0.0, 0, "0")
    assert not rc._match(5.0, 0, "5", 4.7, 1, "4.7")


def test_the_honest_roundings_still_trace():
    assert rc._match(9.6e6, -5, "$9.6M", 9600000.0, 0, "9,600,000")
    assert rc._match(6.5, 1, "6.5", 6.5, 2, "6.50")
    assert rc._match(5.8, 1, "5.8%", 5.76, 2, "5.76%")
    assert rc._match(6.5, 1, "6.5%", 0.065, 3, "0.065")


def _doc_units():
    return [{"file": "01_offering_memo.pdf", "place": "page 2", "text": "Occupancy: 95.8% (23 of 24 units)", "ocr": False},
            {"file": "02_rent_roll.xlsx", "place": "Rent_Roll!D26", "text": "91.67% Occupied", "ctx": "TOTAL 91.67% Occupied", "head": "Status",
             "left": "TOTAL", "ocr": False},
            {"file": "02_rent_roll.xlsx", "place": "Rent_Roll!X1", "text": "0", "head": "Zero", "left": "", "ocr": False}]


def test_a_percent_is_not_traced_to_a_zero_cell():
    assert rc.find_number(4.7, 1, _doc_units(), "4.7%") is None


def test_a_text_field_named_for_a_document_traces_its_figures_in_that_document():
    us = _doc_units()
    assert rc.find_number(95.8, 1, us, "95.8%", qualify="rent_roll_actual_occupancy") is None
    assert rc.find_number(91.67, 2, us, "91.67%", qualify="rent_roll_actual_occupancy") is not None
    assert rc.find_number(95.8, 1, us, "95.8%", qualify="om_stated_occupancy") is not None
    assert rc.find_number(95.8, 1, us, "95.8%", qualify="rent_discrepancy_summary") is not None      # no document named: any source


def test_under_another_label_means_the_very_same_number():
    us = [{"file": "om.pdf", "place": "page 1", "text": "Rate 5.7% and 0", "ocr": False}]
    assert rc.find_number(5.76, 2, us, "5.76%", strict=True) is None
    us2 = [{"file": "om.pdf", "place": "page 1", "text": "Cap 5.76%", "ocr": False}]
    assert rc.find_number(5.76, 2, us2, "5.76%", strict=True) is not None


def test_a_percent_in_brackets_in_a_sentence_is_not_a_negative():
    """'required equity $3,360,000 (35.0%)' read 35.0% as -35.0 (the accounting-negative bracket) and only traced because a zero cell
    matched anything; with the zero hole closed it flagged a correct figure."""
    assert [v for v, _d, _r in rc.numbers("required equity $3,360,000 (35.0%)")] == [3360000.0, 35.0]
    assert [v for v, _d, _r in rc.numbers("NOI ($1,200)")] == [-1200.0]            # a bracketed amount is still negative
