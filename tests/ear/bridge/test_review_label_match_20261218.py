"""Item 3 (12-18 review): the judge's label check matches the field's MEANING, never one shared generic word.
Cause of the old fault: any shared word cleared a figure ('Rate' in 'Interest Rate 6.5%' cleared cap_rate), and the word groups leaked
(loan -> debt -> DSCR's words). No network, no brain."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import review_call  # noqa: E402


def _units(text):
    return [{"file": "src.txt", "place": "line 1", "text": text, "ocr": False}]


def _hit(label, value, text, raw):
    return review_call.find_number(value, 1, _units(text), raw, label=label) is not None


def test_cap_rate_not_traced_to_interest_rate():
    src = "Loan Amount: $10,000,000\nInterest Rate: 6.5%"
    us = [{"file": "s.txt", "place": "line 2", "text": "Interest Rate: 6.5%", "ocr": False}]
    assert review_call.find_number(6.5, 1, us, "6.5%", label="cap_rate") is None
    assert review_call.find_number(6.5, 1, us, "6.5%", label="Interest Rate") is not None
    assert src


def test_generic_word_alone_is_never_enough():
    for label, ctx in [("Loan Amount", "Purchase Amount: 5,000,000"), ("Total Rent", "Total Expenses: 5,000,000"),
                       ("Closing Date", "Funding Date: 5,000,000"), ("Annual Taxes", "Annual Insurance: 5,000,000")]:
        assert not review_call._label_ok(label, ctx), (label, ctx)


def test_same_meaning_passes():
    ok = [("Purchase Price", "Asking Price: $9,600,000"), ("purchase_price", "Purchase Price 9.6M"),
          ("loan_amount", "Loan Amount $6,000,000"), ("Mortgage Principal", "Loan Amount $6,000,000"),
          ("cap_rate", "Capitalization Rate 6.5%"), ("NOI", "Net Operating Income 640,000"),
          ("annual_debt_service", "Debt Service 480,000"), ("ltv", "Loan to Value 65%"), ("Total", "Total 1,000"),
          ("anything", "")]
    for label, ctx in ok:
        assert review_call._label_ok(label, ctx), (label, ctx)


def test_groups_do_not_leak():
    # loan does not pull in DSCR's words, debt service is not a loan amount, a loan amount is not a DSCR
    assert not review_call._label_ok("Loan Amount", "DSCR 1.35")
    assert not review_call._label_ok("DSCR", "Loan Amount 6,000,000")
    assert not review_call._label_ok("Annual Debt Service", "Loan Amount 6,000,000")
    assert not review_call._label_ok("Loan Amount", "Debt Service Coverage 1.35")
    assert not review_call._label_ok("Interest Rate", "Cap Rate 6.5%")


def test_a_per_unit_line_clears_only_a_per_unit_field():
    assert not review_call._label_ok("purchase_price", "Price per unit $250,000")
    assert not review_call._label_ok("Purchase Price", "Price / SF $250")
    assert not review_call._label_ok("annual_rent", "Rent per month $2,000")
    assert review_call._label_ok("price_per_unit", "Price per unit $250,000")
    assert review_call._label_ok("rent_per_month", "Rent per month $2,000")
    assert review_call._label_ok("purchase_price", "Purchase Price $10,000,000")
