"""12-23 (b30, the checker refuses two RIGHT figures). Invented figures only; no network, no brain.
A: a calculation with an input in no source (a growth written as the factor 1.03) was a flag whenever its result equalled ANY figure of
   the file, even one a document states by itself (Fees!D16). Now it is 'used' only by a figure no document states by itself.
   A helper's calculation gets the chain's input guard, report-only (a row), or refused (mode 1).
B: a row title that EXPLAINS a whole amount with a count of periods ('12 months x Year 1 monthly fee') is not a per-unit row; the
   MISMATCH names the place that shares the label's words; a figure a document states is never starred."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import calculate_call, helpers_call, local_docs, review_call, template_fill  # noqa: E402

F = "04_fee_schedule_invented.xlsx"
CALC_A = "18000*12 + 18000*1.03*12 + 18000*1.03*1.03*12 + 24000"


def _cell(place, text, left="", head=""):
    return {"file": F, "place": place, "text": text, "left": left, "head": head, "ocr": False,
            "ctx": ("%s %s %s" % (left, text, head)).strip()}


def _units_a(with_total=True):
    u = [_cell("Fees!B3", "18000", "Monthly fee year 1", "Value"),
         _cell("Fees!B4", "24000", "Implementation fee", "Value"),
         _cell("Fees!B5", "0.03", "Annual fee escalator", "Value")]
    if with_total:
        u.append(_cell("Fees!D16", "691634.4", "Total contract value", "Annual fees (USD)"))
    return u


def _units_b():
    return [_cell("Fees!D11", "216000", "Year 1 18000 12", "Annual fees (USD)"),
            _cell("Fees!D18", "54000", "Liability cap as drafted: 3 months x Year 1 monthly fee", "Annual fees (USD)"),
            _cell("Fees!D19", "216000", "Liability cap in dollars, as promised: 12 months x Year 1 monthly fee", "Annual fees (USD)")]


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.setenv("CRISSA_CALCULATE_TOOL", "1")
    for k in ("CRISSA_REVIEW_CALC_USED_BY_UNSTATED", "CRISSA_REVIEW_PERIOD_PRODUCT_LABEL", "CRISSA_HELPER_CALC_GUARD",
              "CRISSA_REVIEW_SCRATCH_CALC", "CRISSA_DRAFT_MARKS"):
        monkeypatch.delenv(k, raising=False)
    for m in (local_docs, template_fill, calculate_call, review_call):
        m.note_asker("bau", True)
    d = tmp_path / "d.txt"
    d.write_text("x")
    return d


def _check(tmp_path, calcs, fields, units):
    rec = {"calcs": calcs, "fields": fields, "reads": []}
    return review_call.check(rec, tmp_path / "d.txt", units=units)


def _tcv_calc():
    return {"args": {"action": "expr", "expression": CALC_A, "label": "tcv"}, "result": "Result: 691,634.4 (exact: 691634.4)"}


# ---------------------------------------------------------------- A1
def test_a_calc_whose_result_a_document_states_is_a_note_not_a_flag(tmp_path):
    r = _check(tmp_path, [_tcv_calc()], [{"name": "total_contract_value", "value": "691,634.40"}], _units_a())
    assert not [f for f in r["flags"] if "1.03" in f], r["flags"]
    assert r["calcs"][0]["status"] == "SCRATCH"
    assert any("stated in the documents" in n for n in r["notes"]), r["notes"]


def test_a_calc_with_an_untraced_factor_still_flags_when_nothing_else_gives_its_result(tmp_path):
    c = {"args": {"action": "expr", "expression": "18000*1.03*12", "label": "year two"}, "result": "Result: 222,480 (exact: 222480)"}
    r = _check(tmp_path, [c], [{"name": "year_two_fees", "value": "222,480"}], _units_a(with_total=False))
    assert any("NOT TRACED" in f and "1.03" in f for f in r["flags"]), r["flags"]


def test_switch_0_is_todays_flag(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_CALC_USED_BY_UNSTATED", "0")
    r = _check(tmp_path, [_tcv_calc()], [{"name": "total_contract_value", "value": "691,634.40"}], _units_a())
    assert any("NOT TRACED" in f and "1.03" in f for f in r["flags"]), r["flags"]


# ---------------------------------------------------------------- A3
def _helper_facts():
    return [{"fact": "Monthly fee", "figure": "$18,000"}]


def test_a_helper_calculation_guard_reports_and_runs(monkeypatch):
    rows = []
    monkeypatch.setattr(helpers_call, "_log_guard_row", lambda row: rows.append(row), raising=False)
    r = helpers_call._run_calc({"action": "expr", "args": {"expression": "18000*1.03*12", "label": "y2"}}, facts=_helper_facts())
    assert r and "222,480" in r["result"]                       # report mode: it runs as today
    assert len(rows) == 1 and rows[0]["event"] == "helper_calc_guard", rows
    assert "1.03" in rows[0]["without_source"] and rows[0]["would"] == "not run" and len(rows[0]["expr"]) <= 120


def test_a_helper_calculation_guard_mode_1_not_run(monkeypatch):
    monkeypatch.setenv("CRISSA_HELPER_CALC_GUARD", "1")
    r = helpers_call._run_calc({"action": "expr", "args": {"expression": "18000*1.03*12", "label": "y2"}}, facts=_helper_facts())
    assert r and r["result"].startswith("not run:") and "1.03" in r["result"]
    ok = helpers_call._run_calc({"action": "expr", "args": {"expression": "18000*12", "label": "y1"}}, facts=_helper_facts())
    assert ok and "216,000" in ok["result"]


def test_a_helper_calculation_guard_off_and_no_facts_road_is_unchanged(monkeypatch):
    rows = []
    monkeypatch.setattr(helpers_call, "_log_guard_row", lambda row: rows.append(row), raising=False)
    monkeypatch.setenv("CRISSA_HELPER_CALC_GUARD", "0")
    assert "222,480" in helpers_call._run_calc({"action": "expr", "args": {"expression": "18000*1.03*12"}}, facts=_helper_facts())["result"]
    monkeypatch.delenv("CRISSA_HELPER_CALC_GUARD")
    assert "222,480" in helpers_call._run_calc({"action": "expr", "args": {"expression": "18000*1.03*12"}})["result"]     # the chain's road
    assert rows == []


# ---------------------------------------------------------------- B1
def test_a_whole_amount_whose_row_explains_itself_with_monthly_traces():
    u = review_call.find_number(216000, 0, _units_b(), "216000", non_ocr_only=True, label="liability_cap_client_expected")
    assert u and u["place"] == "Fees!D19", u
    u = review_call.find_number(54000, 0, _units_b(), "54000", non_ocr_only=True, label="liability_cap_as_drafted")
    assert u and u["place"] == "Fees!D18", u


def test_switch_0_keeps_the_per_unit_refusal(monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_PERIOD_PRODUCT_LABEL", "0")
    assert review_call.find_number(216000, 0, _units_b(), "216000", non_ocr_only=True, label="liability_cap_client_expected") is None


def test_per_unit_rows_stay_per_unit():
    assert not review_call._label_ok("annual_rent", "Rent per month $2,000")
    assert not review_call._label_ok("annual_rent", "Base rent (monthly)")
    assert not review_call._label_ok("annual_rent", "Rent: monthly")
    u = [_cell("Fees!D5", "18000", "Year 1 monthly fee", "Annual fees (USD)")]
    assert review_call.find_number(18000, 0, u, "18000", non_ocr_only=True, label="annual_fee") is None
    u = [_cell("Fees!D6", "18000", "Base rent (monthly)", "Annual rent (USD)")]
    assert review_call.find_number(18000, 0, u, "18000", non_ocr_only=True, label="annual_rent") is None
    u = [_cell("Fees!D7", "18000", "Annual rent", "Monthly")]
    assert review_call.find_number(18000, 0, u, "18000", non_ocr_only=True, label="annual_rent") is None


def test_the_product_shape_is_narrow():
    p = review_call.period_product_explained
    for s in ("Liability cap: 12 months x Year 1 monthly fee", "Cap (3 months x monthly fee)", "Cap: monthly fee x 12", "Annual rent: 12 x monthly rent"):
        assert p(s), s
    for s in ("Rent per month", "Base rent (monthly)", "Rent: monthly", "Cap: monthly fee", "Cap: 12 months"):
        assert not p(s), s
    assert not review_call._label_ok("annual_rent", "Rent per month: 12 months x rent")     # the NAME part is still per-unit
    assert review_call._label_ok("annual_rent", "Annual rent: 12 months x monthly rent")


# ---------------------------------------------------------------- B2
def test_the_mismatch_names_the_place_that_shares_the_label(tmp_path):
    units = [_cell("Fees!D11", "216000", "Year 1 18000 12", "Annual fees (USD)"),
             _cell("Fees!D19", "216000", "Liability cap per month", "Amount")]
    r = _check(tmp_path, [], [{"name": "liability_cap_client_expected", "value": "216000"}], units)
    mm = [f for f in r["flags"] if f.startswith("MISMATCH")]
    assert mm and "Fees!D19" in mm[0] and "Fees!D11" not in mm[0], r["flags"]
    assert "per period" in mm[0]


def test_an_unrelated_place_with_the_number_still_gives_the_old_message(tmp_path):
    units = [_cell("Fees!D11", "216000", "Year 1 18000 12", "Annual fees (USD)")]
    r = _check(tmp_path, [], [{"name": "liability_cap_client_expected", "value": "216000"}], units)
    assert any("Fees!D11" in f and "different label" in f for f in r["flags"]), r["flags"]


# ---------------------------------------------------------------- B3
def test_a_figure_a_document_states_is_not_starred(monkeypatch):
    from crissa_bridge import review_ledger
    calc = {"args": {"action": "expr", "expression": "18,000*12", "label": "cap"}, "result": "Result: 216,000 (exact: 216000)"}
    monkeypatch.setattr(review_ledger, "snapshot", lambda: {"reads": [], "calcs": [calc]})
    monkeypatch.setattr(review_call, "source_units", lambda reads, roots: (_units_b(), []))
    plan = template_fill._marks_plan({"liability_cap_client_expected": "216000"}, {"liability_cap_client_expected": "document"},
                                     {"liability_cap_client_expected"}, "", [])
    assert "liability_cap_client_expected" not in plan, plan
    monkeypatch.setenv("CRISSA_REVIEW_PERIOD_PRODUCT_LABEL", "0")
    assert "liability_cap_client_expected" in template_fill._marks_plan(
        {"liability_cap_client_expected": "216000"}, {"liability_cap_client_expected": "document"}, {"liability_cap_client_expected"}, "", [])
