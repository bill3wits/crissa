"""Acceptance (12-18): the sums step stopped as soon as the brain returned no more calculations, though it had labelled one
'Cap Rate, DSCR & Cash-on-Cash' whose RESULT held only the cap rate: DSCR and cash-on-cash then read 'Not stated' in 3 of 8 rehearsal fills.
The step now shows the brain, each round, the template's fields that no fact and no sum RESULT speaks of. Pure functions: no brain."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import job_chain  # noqa: E402

D = {"docs": [{"file": "om.pdf", "facts": [{"fact": "Property Name", "figure": "X"}, {"fact": "Asking Price", "figure": "$9,600,000"},
                                           {"fact": "Total Units", "figure": "24"}], "calcs": [], "not_found": []}],
     "sums": [{"label": "Going-In Cap Rate, DSCR & Cash-on-Cash (T-12 actuals)", "result": "Cap Rate: 5.7583% | NOI: $552,800.00 | Value: $9,600,000.00"},
              {"label": "Annual Debt Service", "result": "Monthly Payment: $38,420.75 | Annual Debt Service: $461,049.04 | Total Paid: $1"}]}
FIELDS = ["property_name", "purchase_price", "unit_count", "going_in_cap_rate_t12", "annual_debt_service", "dscr_t12", "cash_on_cash_t12"]


def test_a_field_only_a_sums_label_claims_is_uncovered():
    assert job_chain.uncovered_fields(FIELDS, {}, D) == ["dscr_t12", "cash_on_cash_t12"]


def test_a_result_that_states_it_covers_the_field():
    d = dict(D, sums=D["sums"] + [{"label": "x", "result": "DSCR: 1.199x | Cash-on-Cash: 2.73%"}])
    assert job_chain.uncovered_fields(FIELDS, {}, d) == []


def test_the_templates_own_label_is_used_when_the_name_says_less():
    assert job_chain.uncovered_fields(["rr"], {"rr": "Debt Service Coverage"}, D) == ["rr"]
    assert job_chain.uncovered_fields(["rr"], {"rr": "Annual Debt Service"}, D) == []


def test_the_ask_names_them():
    t = job_chain.uncovered_line(FIELDS, {}, D)
    assert "dscr_t12" in t and "cash_on_cash_t12" in t and "property_name" not in t
    assert job_chain.uncovered_line(["property_name"], {}, D) == ""


def test_a_calculation_that_needs_the_result_of_a_result_has_a_round():
    assert job_chain.MAX_SUM_ROUNDS >= 4            # payment -> equity -> DSCR / cash-on-cash needs three rounds after the facts
