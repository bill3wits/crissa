"""Tests for calculate tool against published worked financial figures + AST safety (build 29, prong 2 step 3).

Published reference sources checked below:
  1. Cap Rate / Valuation / DSCR / Cash-on-Cash:
     - Standard CRE / CCIM CI-101 worked relationships: NOI $1,040,000 / Value $16,000,000 = 6.50% cap rate;
       NOI $85,000 / 8.5% cap = $1,000,000 value; DSCR = NOI / ADS; Cash-on-Cash = (NOI - ADS) / Equity.
  2. Mortgage Amortization & Remaining Balance:
     - Microsoft Excel PMT official documentation example: PMT(8%/12, 10*12, -10000) = $121.33/mo (121.327594...).
     - Standard CFPB / 30-year fixed amortization table: $200,000 at 6.0% for 30 yr = $1,199.10/mo,
       total paid $431,676.38, total interest $231,676.38.
     - Commercial 30-year amortization with 5-year (60-month) balloon: $1,000,000 at 6.0% ->
       PMT = $5,995.51/mo, remaining balance after 60 payments = $930,543.57 (verified by month-by-month simulation).
  3. NPV (Net Present Value):
     - Microsoft Excel NPV official documentation Example 2:
       rate = 8%, CF0 = -40,000, CF1..5 = [8000, 9200, 10000, 12000, 14500]
       -> PV(t=1..5) = $41,922.06, textbook NPV(t=0..5) = $1,922.06.
     - Microsoft Excel NPV official documentation Example 1 (t=0 initial outlay):
       rate = 10%, CF0 = -10,000, CF1..3 = [3000, 4200, 6800]
       -> PV(t=1..3) = $11,307.29, textbook NPV(t=0..3) = $1,307.29.
  4. IRR (Internal Rate of Return):
     - Microsoft Excel IRR official documentation examples:
       [-70000, 12000, 15000, 18000, 21000, 26000] -> 8.6631% (Excel docs: 8.7% / 9% whole)
       [-70000, 12000, 15000, 18000, 21000]        -> -2.1245% (Excel docs: -2.1% / -2% whole)
     - Brealey-Myers / closed-form quadratic check:
       [-4000, 2000, 4000] -> exact algebraic root (sqrt(68) - 6) / 8 = 28.07764064%.
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "modules" / "ear") not in sys.path:
    sys.path.insert(0, str(ROOT / "modules" / "ear"))

from crissa_bridge import calculate_call as C, display_call, tool_loader  # noqa: E402


def test_a_guest_is_refused_and_nothing_runs():
    C.note_asker("guest", False)
    res = C.run("calculate", {"action": "expr", "expression": "2 + 2"})
    assert "only for the person who is identified" in res
    assert "4" not in res


def test_published_cap_rate_dscr_and_cash_on_cash():
    # Solve cap rate: $1,040,000 NOI / $16,000,000 = 6.50%
    r1 = C.calc_cap_rate(noi=1_040_000, value=16_000_000)
    assert math.isclose(r1["cap_rate_pct"], 6.5, rel_tol=0, abs_tol=1e-9)

    # Solve property value: $85,000 NOI at 8.5% cap = $1,000,000
    r2 = C.calc_cap_rate(noi=85_000, cap_rate_pct=8.5)
    assert math.isclose(r2["value"], 1_000_000.0, rel_tol=0, abs_tol=1e-6)

    # Solve NOI + DSCR + Cash-on-Cash:
    # Value $10,000,000 at 7.0% cap -> NOI $700,000; ADS $500,000 -> DSCR 1.40x, CF $200,000;
    # Equity $2,500,000 -> Cash-on-Cash 8.00%
    r3 = C.calc_cap_rate(value=10_000_000, cap_rate_pct=7.0, annual_debt_service=500_000, equity_invested=2_500_000)
    assert math.isclose(r3["noi"], 700_000.0, abs_tol=1e-6)
    assert math.isclose(r3["dscr"], 1.40, abs_tol=1e-9)
    assert math.isclose(r3["annual_cash_flow"], 200_000.0, abs_tol=1e-6)
    assert math.isclose(r3["cash_on_cash_pct"], 8.00, abs_tol=1e-9)


def test_published_mortgage_pmt_interest_and_balloon_balance():
    # 1. Microsoft Excel PMT docs: PMT(8%/12, 120, -10000) = $121.33 (121.327594...)
    ex = C.calc_mortgage(principal=10_000, annual_rate_pct=8.0, years=10)
    assert round(ex["monthly_payment"], 2) == 121.33

    # 2. CFPB / standard 30-year table: $200,000 @ 6.0% for 30 years
    cfpb = C.calc_mortgage(principal=200_000, annual_rate_pct=6.0, years=30)
    assert round(cfpb["monthly_payment"], 2) == 1199.10
    assert round(cfpb["total_paid"], 2) == 431676.38
    assert round(cfpb["total_interest"], 2) == 231676.38

    # 3. Commercial 30-year amort with 5-year (60-month) balloon, cross-checked by month-by-month simulation
    comm = C.calc_mortgage(principal=1_000_000, annual_rate_pct=6.0, years=30, after_months=60)
    assert round(comm["monthly_payment"], 2) == 5995.51
    bal = 1_000_000.0
    for _ in range(60):
        bal = bal * (1.0 + 0.06 / 12.0) - comm["monthly_payment"]
    assert math.isclose(comm["remaining_balance"], bal, abs_tol=1e-4)
    assert round(comm["remaining_balance"], 2) == 930543.57

    # 4. Zero-interest edge case
    zero = C.calc_mortgage(principal=120_000, annual_rate_pct=0.0, years=10, after_months=60)
    assert zero["monthly_payment"] == 1000.0
    assert zero["total_interest"] == 0.0
    assert zero["remaining_balance"] == 60_000.0


def test_published_npv_excel_examples():
    # Microsoft Excel NPV docs Example 2: 8%, CF0=-40000, CF1..5=[8000, 9200, 10000, 12000, 14500]
    r2 = C.calc_npv(rate_pct=8.0, cash_flows=[-40_000, 8_000, 9_200, 10_000, 12_000, 14_500])
    assert round(r2["pv_future_t1_to_n"], 2) == 41922.06
    assert round(r2["npv_t0"], 2) == 1922.06

    # Microsoft Excel NPV docs Example 1 (t=0 initial outlay): 10%, [-10000, 3000, 4200, 6800]
    r1 = C.calc_npv(rate_pct=10.0, cash_flows=[-10_000, 3_000, 4_200, 6_800])
    assert round(r1["pv_future_t1_to_n"], 2) == 11307.29
    assert round(r1["npv_t0"], 2) == 1307.29


def test_published_irr_excel_and_closed_form_examples():
    # 1. Microsoft Excel IRR docs 5-year example: 8.6630948%
    cfs5 = [-70_000, 12_000, 15_000, 18_000, 21_000, 26_000]
    r5 = C.calc_irr(cash_flows=cfs5)
    assert math.isclose(r5["irr_pct"], 8.6630948, abs_tol=1e-4)
    assert abs(C.calc_npv(rate_pct=r5["irr_pct"], cash_flows=cfs5)["npv_t0"]) < 1e-4

    # 2. Microsoft Excel IRR docs 4-year example: -2.1244848%
    cfs4 = [-70_000, 12_000, 15_000, 18_000, 21_000]
    r4 = C.calc_irr(cash_flows=cfs4)
    assert math.isclose(r4["irr_pct"], -2.1244848, abs_tol=1e-4)
    assert abs(C.calc_npv(rate_pct=r4["irr_pct"], cash_flows=cfs4)["npv_t0"]) < 1e-4

    # 3. Closed-form analytical quadratic check: -4000 + 2000/(1+r) + 4000/(1+r)^2 = 0
    #    => 4(1+r)^2 - 2(1+r) - 4 = 0 => 1+r = (2 + sqrt(68)) / 8 => r = (sqrt(68) - 6) / 8
    exact_irr_pct = ((math.sqrt(68.0) - 6.0) / 8.0) * 100.0
    rq = C.calc_irr(cash_flows=[-4_000, 2_000, 4_000])
    assert math.isclose(rq["irr_pct"], exact_irr_pct, abs_tol=1e-7)

    # 4. No sign change refused; multiple sign changes warned
    with pytest.raises(ValueError, match="positive and one negative"):
        C.calc_irr(cash_flows=[-100, -50, -25])
    C.note_asker("bau", True)
    warn = C.run("calculate", {"action": "irr", "cash_flows": [-100, 230, -132]})
    assert "Warning:" in warn and "change sign 2 times" in warn


def test_safe_ast_expr_date_diff_and_security_blocks():
    assert math.isclose(C.eval_expr("(1040000 / 16000000) * 100"), 6.5, abs_tol=1e-9)
    assert math.isclose(C.eval_expr("cagr(100, 161.051, 5)"), 10.0, abs_tol=1e-4)
    assert math.isclose(C.eval_expr("pct_change(80, 100)"), 25.0, abs_tol=1e-9)

    # Code injection & exponent DoS must all be refused cleanly
    for bad in ("__import__('os').system('id')", "(1).__class__.__bases__", "9**9**9", "lambda x: x", "[x for x in [1]]"):
        with pytest.raises(ValueError):
            C.eval_expr(bad)

    # Date math (lease term / notice deadline)
    d = C.calc_date_diff(start_date="2026-12-12", end_date="2031-06-30")
    assert d["days"] == 1661
    d_add = C.calc_date_diff(start_date="2026-12-12", add_days=90)
    assert d_add["result_date"] == "2027-03-12"


def test_single_output_cap_and_display_call_integration(monkeypatch):
    mf = json.loads((ROOT / "modules/tools/calculate/tool.json").read_text(encoding="utf-8"))
    assert tool_loader._check(mf, "calculate") == ""

    monkeypatch.delenv("CRISSA_CALCULATE_TOOL", raising=False)
    assert C.tools() == []

    monkeypatch.setenv("CRISSA_CALCULATE_TOOL", "1")
    monkeypatch.setenv("CRISSA_TOOL_LOADER", "1")
    assert "calculate" in [t["function"]["name"] for t in display_call.tools("")]

    C.note_asker("bau", True)
    calls = type("FakeCalls", (), {
        "done": lambda self: [{"id": "c1", "name": "calculate", "args": json.dumps({"action": "cap_rate", "noi": 1040000, "value": 16000000})}]
    })()
    out = display_call.run(calls, "")[0]["result"]
    assert "6.5000%" in out

    # Huge exception path is capped at MAX_RESULT_CHARS with truncation notice
    monkeypatch.setattr(C, "_run_inner", lambda *_a: (_ for _ in ()).throw(RuntimeError("Z" * 10000)))
    err = C.run("calculate", {"action": "expr", "expression": "1+1"})
    assert err.startswith("calculate stopped:")
    assert len(err) <= C.MAX_RESULT_CHARS
    assert "truncated" in err and err.endswith("...]")


def test_three_decimal_ratios_and_threshold_covenant_verdicts():
    C.note_asker("bau", True)

    # Covenant miss: 552,800 / 461,049.04 = 1.19900477... -> prints 1.199x and BELOW 1.200x by 0.001x
    below = C.run("calculate", {
        "action": "cap_rate",
        "noi": 552800,
        "value": 9600000,
        "annual_debt_service": 461049.04,
        "equity_invested": 3360000,
        "threshold": 1.20,
    })
    assert "DSCR: 1.199x" in below
    assert "Cash-on-Cash: 2.731%" in below
    assert "DSCR 1.199x is BELOW the 1.200x minimum by 0.001x" in below

    # Above minimum covenant
    above = C.run("calculate", {
        "action": "cap_rate",
        "noi": 573000,
        "value": 9600000,
        "annual_debt_service": 461049.04,
        "threshold": 1.20,
    })
    assert "DSCR: 1.243x" in above
    assert "DSCR 1.243x is ABOVE the 1.200x minimum by 0.043x" in above

    # Exact match
    exact = C.run("calculate", {
        "action": "cap_rate",
        "noi": 600000,
        "value": 10000000,
        "annual_debt_service": 500000,
        "threshold": 1.20,
    })
    assert "DSCR 1.200x MEETS the 1.200x minimum exactly" in exact

    # Maximum threshold on expr (e.g., 65% max LTV)
    ltv_over = C.run("calculate", {
        "action": "expr",
        "expression": "6600000 / 9600000 * 100",
        "threshold": 65.0,
        "threshold_kind": "max",
        "label": "LTV",
    })
    assert "LTV 68.750 is ABOVE the 65.000 maximum by 3.750" in ltv_over

    # Threshold on IRR
    irr_below = C.run("calculate", {
        "action": "irr",
        "cash_flows": [-70000, 12000, 15000, 18000, 21000, 26000],
        "threshold": 10.0,
    })
    assert "IRR 8.663% is BELOW the 10.000% minimum by 1.337%" in irr_below

    # Sub-thousandth near miss expands precision (up to 6 decimals) so numbers & margin never appear equal/0.000
    near_miss = C.run("calculate", {
        "action": "expr",
        "expression": "1.19964",
        "threshold": 1.2,
        "label": "DSCR",
    })
    assert "DSCR 1.1996 is BELOW the 1.2000 minimum by 0.0004" in near_miss
    assert "0.000 " not in near_miss
    tiny_miss = C._threshold_verdict("DSCR", 1.199997, {"threshold": 1.2}, unit="x")
    assert tiny_miss == "DSCR 1.199997x is BELOW the 1.200000x minimum by 0.000003x"

    # Difference below 1e-6 is reported as MEETS (never ABOVE/BELOW by 0.000)
    within_eps = C.run("calculate", {
        "action": "expr",
        "expression": "65.0000001",
        "threshold": 65.0,
        "threshold_kind": "max",
        "label": "LTV",
    })
    assert "LTV 65.000 MEETS the 65.000 maximum exactly" in within_eps
    assert "ABOVE" not in within_eps
