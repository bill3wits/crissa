"""Checker item 4 (12-18): a figure worked out by hand (NOI $573,000 less NOI $552,800 = $20,200, correct arithmetic) stays flagged until
the calculator has made it, and says so. A mismatch message names the calculation only when the figure it disagrees with is the field's own headline figure (the old text said
'cash_on_cash says $91,751 but calculation 3 gives 8.95625' about an intermediate figure and an abandoned calculation).
No network, no brain."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import review_call as rc  # noqa: E402

UNITS = [{"file": "om.pdf", "place": "page 2", "text": "Broker NOI: $573,000\nOccupancy 95.8%", "ocr": False},
         {"file": "t12.xlsx", "place": "T12!B9", "text": "552800", "ctx": "Net_Operating_Income 552800 Actual_T12_USD", "head": "Actual_T12_USD",
          "left": "Net_Operating_Income", "ocr": False},
         {"file": "ts.pdf", "place": "page 1", "text": "Annual debt service $461,049", "ocr": False}]


def _run(tmp_path, fields, calcs=None):
    d = tmp_path / "out.txt"
    d.write_text("x", encoding="utf-8")
    rec = {"fields": [{"name": k, "value": v} for k, v in fields], "calcs": calcs or [], "reads": []}
    return rc.check(rec, d, units=UNITS)


def test_a_hand_worked_difference_is_flagged_until_it_is_calculated(tmp_path):
    """DEFAULT (the 14 Dec rule, as before): a figure worked out by hand is NOT cleared by code that re-does the sum; the calculator's
    record is the proof. The flag says so, so the fill can be repaired by one calculate call."""
    r = _run(tmp_path, [("broker_noi", "$573,000"), ("t12_noi", "$552,800"),
                        ("summary", "OM NOI $573,000 vs actual NOI $552,800, a $20,200 overstatement")])
    assert any("20,200" in f for f in r["flags"]), r["flags"]
    why = [w for w in r["why"] if "20,200" in w["field"] + w["says"]][0]
    assert "calculate" in why["says"]


def test_the_calculated_difference_clears(tmp_path):
    calcs = [{"args": {"action": "expr", "expression": "573000 - 552800", "label": "NOI overstatement"}, "result": "Result: 20,200 (exact: 20200)"}]
    r = _run(tmp_path, [("broker_noi", "$573,000"), ("t12_noi", "$552,800"),
                        ("summary", "OM NOI $573,000 vs actual NOI $552,800, a $20,200 overstatement")], calcs)
    assert r["flags"] == [], r["flags"]


# ---- CRISSA_REVIEW_DERIVED=1: the difference or sum of two figures the file already traces is checked by code
def test_switch_on_a_difference_of_two_traced_figures_is_traced(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_DERIVED", "1")
    r = _run(tmp_path, [("broker_noi", "$573,000"), ("t12_noi", "$552,800"),
                        ("summary", "OM NOI $573,000 vs actual NOI $552,800, a $20,200 overstatement")])
    assert r["flags"] == [], r["flags"]
    row = [x for x in r["rows"] if x["field"] == "summary"][0]
    assert "573,000" in row["where"] and "552,800" in row["where"]


def test_switch_on_a_difference_from_other_fields_traces_too(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_DERIVED", "1")
    r = _run(tmp_path, [("t12_noi", "$552,800"), ("annual_debt_service", "$461,049"),
                        ("cash_flow_note", "NOI less debt service leaves $91,751 a year")])
    assert r["flags"] == [], r["flags"]


def test_switch_on_a_wrong_difference_is_still_flagged(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_DERIVED", "1")
    r = _run(tmp_path, [("broker_noi", "$573,000"), ("t12_noi", "$552,800"),
                        ("summary", "OM NOI $573,000 vs actual NOI $552,800, a $20,300 overstatement")])
    assert any("20,300" in f for f in r["flags"]), r["flags"]


def test_switch_on_a_figure_with_no_two_traced_operands_is_still_flagged(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_DERIVED", "1")
    r = _run(tmp_path, [("summary", "shortfall of $459 a year")])
    assert any("459" in f for f in r["flags"])


def test_a_mismatch_names_a_calculation_only_for_the_headline_figure(tmp_path):
    calcs = [{"args": {"action": "expr", "expression": "(831000 + 28800) / 9600000 * 100", "label": "cash-on-cash"},
              "result": "Result: 8.95625 (exact: 8.95625)"}]
    r = _run(tmp_path, [("cash_on_cash", "annual cash flow $91,751 on equity")], calcs)
    assert r["flags"] and not any("8.95625" in f for f in r["flags"]), r["flags"]
