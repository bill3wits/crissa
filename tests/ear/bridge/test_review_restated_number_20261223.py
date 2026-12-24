"""THE CHECKER AND A RESTATED NUMBER (12-23, the law-office rehearsal: a filled issue list was HELD on '120', though the vendor draft
says 'at least one hundred and twenty (120) days'). Brackets mean a negative in a column of figures; right after the number's own
words they only restate it. The accounting reading of every other bracketed figure is untouched."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "modules" / "ear"), str(ROOT / "lib")]
from crissa_bridge import review_call as rc  # noqa: E402

RESTATED = [
    ("received at least one hundred and twenty (120) days before the end of the Initial Term", 120.0),
    ("an initial term of three (3) years from the Go-Live Date", 3.0),
    ("within thirty (30) days of invoice", 30.0),
    ("Twenty-Four (24) months", 24.0),
    ("one thousand five hundred (1,500) users", 1500.0),
]
ACCOUNTING = [
    ("Net income (1,200)", -1200.0),
    ("Variance: (45.5)", -45.5),
    ("(120)", -120.0),
    ("the loss was (3,400) for the year", -3400.0),
    ("Clause three sets fees. (120) is the variance", -120.0),     # a sentence ends between the word and the bracket
]


@pytest.mark.parametrize("text,want", RESTATED)
def test_a_number_restated_after_its_own_words_is_not_a_negative(text, want):
    assert [v for v, _d, _raw in rc.numbers(text)] == [want]


@pytest.mark.parametrize("text,want", ACCOUNTING)
def test_a_bracketed_figure_is_still_a_negative(text, want):
    assert [v for v, _d, _raw in rc.numbers(text)][-1] == want


def test_the_live_case_is_traced():
    units = [{"file": "02_master_services_agreement_vendor_draft_invented.docx", "place": "p",
              "text": "received by the other party at least one hundred and twenty (120) days before the end of the Initial Term"}]
    for field in ("The MSA requires 120 days' notice before the end of the term.", "unless 120-day non-renewal notice is given"):
        (v, d, raw), = rc.numbers(field)
        assert rc.find_number(v, d, units, raw) is units[0]
