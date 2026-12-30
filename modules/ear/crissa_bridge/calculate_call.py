"""calculate: 100% local safe AST math and finance calculator (build 29, prong 2 step 3).

ZERO eval/exec, ZERO shell, ZERO network, pure Python stdlib (Apache-2.0 clean).
Dark behind `CRISSA_CALCULATE_TOOL=1` (default off). Identified User only (`note_asker`), single output cap
(`cap_tool_output`, 4000 chars) on every return path.

ACTIONS:
  - expr:     safe AST arithmetic (+, -, *, /, //, %, ** with bounded exponent, whitelisted math helpers)
  - cap_rate: given any 2 of (noi, value, cap_rate_pct), solve the 3rd; optional DSCR & Cash-on-Cash
  - mortgage: standard fixed-rate level-payment amortization + optional remaining balance after K months
  - npv:      textbook t=0 NPV (cf[0] + sum(cf[t]/(1+r)^t for t>=1)); also prints PV(t=1..n) = Excel NPV(r, CF1..n)
  - irr:      bracketed bisection + Newton-Raphson solving sum(cf[t]/(1+r)^t) = 0, verified by NPV residual
  - date_diff: exact calendar days / years between ISO dates (YYYY-MM-DD), or add_days to start_date
  - date_add / date_between / weekday / working_day (b31 date-math, CRISSA_FILL_DATE_SUMS): a date plus or minus years, months and
    days; whole months and days between two dates; the weekday of a date; the next or previous Monday-to-Friday day;
    business_days (b31 12-28): a date plus or minus Monday-to-Friday days, or the count of them between two dates, minus the holidays the caller passes in
"""
from __future__ import annotations

import ast
import datetime
import math
import re
import operator
import os
import threading

from .local_docs import USER_LEVELS, cap_tool_output

NAME = "calculate"
SWITCH_ENV = "CRISSA_CALCULATE_TOOL"
CRE_EXTRAS_ENV = "CRISSA_CALC_CRE_EXTRAS"
ROUND_FACT_ENV = "CRISSA_CALC_ROUND_FACT"
THRESHOLD_HINT_ENV = "CRISSA_CALC_THRESHOLD_HINT"
THRESHOLD_HINT = (" Pass it whenever the result will be judged against a minimum or maximum that a document states: "
                  "the result then says above or below exactly.")
CORE_ACTIONS = ("expr", "cap_rate", "mortgage", "npv", "irr", "date_diff")
CRE_EXTRA_ACTIONS = ("xnpv", "xirr", "debt_sizing", "equity_multiple", "sensitivity")
ACTIONS = CORE_ACTIONS + CRE_EXTRA_ACTIONS
DATE_SUMS_ENV = "CRISSA_FILL_DATE_SUMS"
DATE_ACTIONS = ("date_add", "date_between", "weekday", "working_day")
BUSINESS_ACTIONS = ("business_days",)       # b31 12-28: offered and run ONLY inside the open loop (business_days_offered); every other road is as before
LIMIT_SUMS_ENV = "CRISSA_FILL_LIMIT_SUMS"
LIMIT_ACTIONS = ("limit_check",)
LIMIT_DATES_ENV = "CRISSA_FILL_LIMIT_DATES"
MAX_RESULT_CHARS = 4000
MAX_EXPR_CHARS = 500
MAX_AST_NODES = 200
MAX_ABS_EXP = 1000.0
MAX_CASHFLOWS = 600
MAX_GRID_DIM = 8

TOOL = {
    "type": "function",
    "function": {
        "name": NAME,
        "description": (
            "Run exact local math and financial calculations (never guess arithmetic in your head). "
            "action=expr evaluates a numeric expression (supports +, -, *, /, %, **, abs, round, min, max, "
            "sqrt, log, log10, sum, avg, pct_change(old,new), cagr(start,end,years)). "
            "action=cap_rate solves the missing one of noi, value, cap_rate_pct (plus optional DSCR and "
            "cash-on-cash if annual_debt_service / equity_invested are given; DSCR and Cash-on-Cash are printed "
            "to 3 decimals). Pass threshold (and optional threshold_kind='min' or 'max', default 'min') on "
            "cap_rate, expr, or irr to get an exact plain-word covenant comparison verdict (BELOW / ABOVE / MEETS "
            "and exact margin) without rounding away small shortfalls. "
            "action=mortgage computes monthly payment, annual debt service, total interest, optional IO period "
            "(io_months), and optional remaining balance at after_months. "
            "action=npv / action=irr compute periodic NPV and IRR (cash_flows[0] at t=0). "
            "action=xnpv / action=xirr compute dated XNPV and XIRR (365-day Excel convention, ISO dates[]). "
            "action=debt_sizing computes LTV, Debt Yield, DSCR, and max loan by the binding constraint "
            "(max_ltv_pct, min_dscr, min_debt_yield_pct). "
            "action=equity_multiple computes Equity Multiple and Total Profit from cash_flows or equity_invested + total_distributions. "
            "action=sensitivity computes a 2D CRE sensitivity grid (exit_cap_vs_noi or dscr_vs_rate_loan). "
            "action=date_diff computes days between start_date and end_date (YYYY-MM-DD) or adds add_days. "
            "Works only for the identified User."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": list(ACTIONS)},
                "expression": {"type": "string", "description": "expr: arithmetic expression string"},
                "noi": {"type": "number", "description": "cap_rate / debt_sizing: annual Net Operating Income"},
                "value": {"type": "number", "description": "cap_rate / debt_sizing: property purchase price or value"},
                "cap_rate_pct": {"type": "number", "description": "cap_rate: cap rate in percent, written as a number (the percent figure without the % sign)"},
                "annual_debt_service": {"type": "number", "description": "cap_rate (optional): annual debt service for DSCR"},
                "equity_invested": {"type": "number", "description": "cap_rate / equity_multiple: equity cash invested"},
                "total_distributions": {"type": "number", "description": "equity_multiple: total cash distributions returned to equity"},
                "principal": {"type": "number", "description": "mortgage: loan amount"},
                "loan_amount": {"type": "number", "description": "debt_sizing (optional): proposed loan amount to test"},
                "annual_rate_pct": {"type": "number", "description": "mortgage / debt_sizing: annual interest rate in percent, written as a number; the rate the document states"},
                "years": {"type": "number", "description": "mortgage / debt_sizing: amortization term in years (or pass months)"},
                "months": {"type": "integer", "description": "mortgage: amortization term in months (overrides years)"},
                "io_months": {"type": "integer", "description": "mortgage / debt_sizing (optional): interest-only period in months"},
                "io_only": {"type": "boolean", "description": "debt_sizing (optional): size DSCR on interest-only debt constant"},
                "after_months": {"type": "integer", "description": "mortgage (optional): remaining balance after this many total months"},
                "max_ltv_pct": {"type": "number", "description": "debt_sizing (optional): maximum LTV in percent, written as a number; the maximum the document states"},
                "min_dscr": {"type": "number", "description": "debt_sizing (optional): minimum DSCR as a multiple, written as a number; the minimum a document read in this job states, never a default"},
                "min_debt_yield_pct": {"type": "number", "description": "debt_sizing (optional): minimum debt yield in percent, written as a number; the minimum the document states"},
                "rate_pct": {"type": "number", "description": "npv / xnpv: discount rate in percent, written as a number; the rate the document or the User states"},
                "cash_flows": {
                    "type": "array",
                    "items": {"type": "number"},
                    "description": "npv/irr/xnpv/xirr/equity_multiple: cash flows starting at t=0",
                },
                "dates": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "xnpv/xirr: ISO dates YYYY-MM-DD matching cash_flows",
                },
                "metric": {"type": "string", "description": "sensitivity: 'value_vs_cap_noi' or 'dscr_vs_rate_loan'"},
                "row_values": {"type": "array", "items": {"type": "number"}, "description": "sensitivity: row axis values (max 8)"},
                "col_values": {"type": "array", "items": {"type": "number"}, "description": "sensitivity: column axis values (max 8)"},
                "start_date": {"type": "string", "description": "date_diff: ISO date YYYY-MM-DD"},
                "end_date": {"type": "string", "description": "date_diff: ISO date YYYY-MM-DD"},
                "add_days": {"type": "integer", "description": "date_diff: optional signed days to add to start_date"},
                "threshold": {"type": "number", "description": "Optional covenant/target number to compare the result against, in the unit of the result (a multiple for a coverage ratio, a percent figure for a rate or a ratio). It is the number a document read in this job states, or the User said; never a default"},
                "threshold_kind": {
                    "type": "string",
                    "enum": ["min", "max"],
                    "description": "Optional: 'min' (default; a floor such as a coverage minimum) or 'max' (a ceiling such as a leverage maximum)",
                },
                "label": {"type": "string", "description": "Optional short metric name for expr threshold verdicts, as the document names it"},
            },
            "required": ["action"],
        },
    },
}
GLOSS = "calculate (exact local math, cap rate, mortgage/IO, NPV/XNPV, IRR/XIRR, debt sizing, equity multiple, sensitivity, date math)"

_ASKER = {"level": None, "voice": False}

# WORK ON SCREEN (build 29 part P): the structured detail of the last call for the bridge's step event (see local_docs).
# Filled only while CRISSA_WORK_ON_SCREEN is on; the return string is never touched.
LAST_DETAIL: dict = {}
_FORMULAS = {
    "expr": "the expression as written, evaluated exactly",
    "cap_rate": "cap rate = NOI / value; DSCR = NOI / annual debt service",
    "mortgage": "level payment = P * r / (1 - (1 + r)^-n); IO payment = P * r",
    "npv": "NPV = sum of cash flow t / (1 + rate)^t, t = 0..n",
    "irr": "the rate at which the NPV of the cash flows is zero",
    "xnpv": "XNPV = sum of CF_i / (1 + rate)^((d_i - d_0)/365)",
    "xirr": "the annualized rate at which XNPV of dated cash flows is zero (365-day basis)",
    "debt_sizing": "LTV = loan / value; Debt Yield = NOI / loan; max loan = min(LTV cap, DSCR cap, Debt Yield cap)",
    "equity_multiple": "Equity Multiple = total distributions / total equity invested",
    "sensitivity": "2D sensitivity grid over two CRE inputs",
    "date_diff": "calendar days between two dates, or a date plus days",
}


def _detail_on() -> bool:
    return str(os.environ.get("CRISSA_WORK_ON_SCREEN", "0")).strip().lower() in ("1", "true", "yes", "on")


def _note(**kw) -> None:
    if _detail_on():
        LAST_DETAIL.update(kw)


def take_detail() -> dict:
    d = dict(LAST_DETAIL)
    LAST_DETAIL.clear()
    return d


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(SWITCH_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def cre_extras_on(env=None) -> bool:
    """Kill switch CRISSA_CALC_CRE_EXTRAS (default 1; 0 = legacy 6 actions only)."""
    e = os.environ if env is None else env
    return str(e.get(CRE_EXTRAS_ENV, "1")).strip().lower() not in ("0", "false", "no", "off", "")


_NO_ROUND = threading.local()   # per thread: the review's re-run reads figures out of the line, so ITS thread takes the plain text


def no_round_fact(on: bool) -> None:
    """Set / clear 'no rounding fact' for the calling thread only."""
    _NO_ROUND.on = bool(on)


def round_fact_on(env=None) -> bool:
    """Kill switch CRISSA_CALC_ROUND_FACT (default 1; 0 = no rounding fact on a bare result)."""
    e = os.environ if env is None else env
    return not getattr(_NO_ROUND, "on", False) and str(e.get(ROUND_FACT_ENV, "1")).strip().lower() not in ("0", "false", "no", "off", "")


def threshold_hint_on(env=None) -> bool:
    """Kill switch CRISSA_CALC_THRESHOLD_HINT (default 1; 0 = the threshold description as before)."""
    e = os.environ if env is None else env
    return str(e.get(THRESHOLD_HINT_ENV, "1")).strip().lower() not in ("0", "false", "no", "off", "")


def tools() -> list:
    if not on():
        return []
    if not threshold_hint_on() and not date_actions_on() and not limit_actions_on():
        return [TOOL]
    import copy
    t = copy.deepcopy(TOOL)
    if threshold_hint_on():
        th = t["function"]["parameters"]["properties"]["threshold"]
        th["description"] = th["description"] + THRESHOLD_HINT
    if date_actions_on():
        _add_date_schema(t)
    if limit_actions_on():
        _add_limit_schema(t)
    return [t]


_BUSINESS = threading.local()


class business_days_offered:
    """b31 12-28: `with calculate_call.business_days_offered():` the business_days action is allowed in this thread (the open loop's own
    calculator road). Everywhere else it is neither shown nor run, so today's tool text is the same as before."""

    def __enter__(self):
        _BUSINESS.on = True
        return self

    def __exit__(self, *a):
        _BUSINESS.on = False
        return False


def business_on(env=None) -> bool:
    return bool(getattr(_BUSINESS, "on", False)) and date_actions_on(env)


def loop_tools() -> list:
    """The calculator's tool for the open loop: tools() as it stands (nothing when the calculator's own switch is off) with business_days
    added when the date actions are on."""
    base = tools()
    if not base or not date_actions_on():
        return base
    import copy
    t = copy.deepcopy(base[0])
    f = t["function"]
    p = f["parameters"]["properties"]
    p["action"]["enum"] = list(p["action"]["enum"]) + list(BUSINESS_ACTIONS)
    f["description"] = f["description"].replace("Works only for the identified User.", (
        "action=business_days adds add_business_days (signed) Monday-to-Friday days to start_date, or, given end_date, counts the Monday-to-Friday days "
        "after start_date up to and including end_date (negative when end_date is earlier); the calculation knows no calendar of its own, "
        "so the days off to skip are passed in as holidays (a list of YYYY-MM-DD dates). Works only for the identified User."), 1)
    p["add_business_days"] = {"type": "integer", "description": "business_days: signed number of Monday-to-Friday days to add to start_date (leave out when counting to end_date)"}
    p["holidays"] = {"type": "array", "items": {"type": "string"}, "description": "business_days: dates (YYYY-MM-DD) that are not business days; the calculation has no calendar of its own"}
    return [t]


def handles(name: str) -> bool:
    return on() and str(name or "") == NAME


def note_asker(level, user_voice) -> None:
    """Called by the bridge on every turn: who is asking."""
    _ASKER["level"], _ASKER["voice"] = level, bool(user_voice)


def _is_user() -> bool:
    from . import job_trust                       # build 30: a background job runs for the User who started it
    return job_trust.on() or (_ASKER["level"] in USER_LEVELS and bool(_ASKER["voice"]))


def _finite(val: float, label: str = "value") -> float:
    f = float(val)
    if not math.isfinite(f):
        raise ValueError(f"{label} must be a finite number")
    return f


# ---------------------------------------------------------------------------
# Safe AST arithmetic evaluator (zero eval/exec)
# ---------------------------------------------------------------------------
def _safe_pow(a: float, b: float) -> float:
    if abs(b) > MAX_ABS_EXP:
        raise ValueError(f"exponent {b} exceeds safe limit (+/-{int(MAX_ABS_EXP)})")
    if a < 0 and not float(b).is_integer():
        raise ValueError("negative base with fractional exponent is not a real number")
    out = math.pow(a, b)
    return _finite(out, "power result")


def _safe_div(a: float, b: float) -> float:
    if b == 0:
        raise ValueError("division by zero")
    return _finite(a / b, "division result")


def _safe_floordiv(a: float, b: float) -> float:
    if b == 0:
        raise ValueError("division by zero")
    return _finite(a // b, "floor division result")


def _safe_mod(a: float, b: float) -> float:
    if b == 0:
        raise ValueError("modulo by zero")
    return _finite(a % b, "modulo result")


def _fn_avg(*xs: float) -> float:
    if not xs:
        raise ValueError("avg requires at least one number")
    return sum(xs) / len(xs)


def _fn_sum(*xs: float) -> float:
    return float(sum(xs))


def _fn_pct_change(old: float, new: float) -> float:
    if old == 0:
        raise ValueError("pct_change requires a non-zero starting value")
    return ((new - old) / old) * 100.0


def _fn_cagr(start: float, end: float, years: float) -> float:
    if start <= 0 or end <= 0 or years <= 0:
        raise ValueError("cagr requires positive start, end, and years")
    return (_safe_pow(end / start, 1.0 / years) - 1.0) * 100.0


_BINOPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: _safe_div,
    ast.FloorDiv: _safe_floordiv,
    ast.Mod: _safe_mod,
    ast.Pow: _safe_pow,
}
_UNARYOPS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}
_FUNCS = {
    "abs": lambda x: abs(x),
    "round": lambda x, n=0: round(x, int(n)),
    "min": lambda *xs: min(xs) if xs else (_ for _ in ()).throw(ValueError("min requires arguments")),
    "max": lambda *xs: max(xs) if xs else (_ for _ in ()).throw(ValueError("max requires arguments")),
    "sqrt": lambda x: math.sqrt(x) if x >= 0 else (_ for _ in ()).throw(ValueError("sqrt requires x >= 0")),
    "log": lambda x: math.log(x) if x > 0 else (_ for _ in ()).throw(ValueError("log requires x > 0")),
    "ln": lambda x: math.log(x) if x > 0 else (_ for _ in ()).throw(ValueError("ln requires x > 0")),
    "log10": lambda x: math.log10(x) if x > 0 else (_ for _ in ()).throw(ValueError("log10 requires x > 0")),
    "exp": lambda x: _finite(math.exp(x), "exp result") if abs(x) <= 700 else (_ for _ in ()).throw(ValueError("exp input out of range")),
    "floor": lambda x: float(math.floor(x)),
    "ceil": lambda x: float(math.ceil(x)),
    "sum": _fn_sum,
    "avg": _fn_avg,
    "pct_change": _fn_pct_change,
    "cagr": _fn_cagr,
}
_CONSTS = {"pi": math.pi, "e": math.e}


def eval_expr(expression: str) -> float:
    s = str(expression or "").strip()
    if not s:
        raise ValueError("expression is empty")
    if len(s) > MAX_EXPR_CHARS:
        raise ValueError(f"expression exceeds {MAX_EXPR_CHARS} characters")
    try:
        tree = ast.parse(s, mode="eval")
    except SyntaxError as exc:
        raise ValueError(f"invalid expression syntax: {exc.msg}") from exc
    nodes = list(ast.walk(tree))
    if len(nodes) > MAX_AST_NODES:
        raise ValueError("expression is too complex")

    def _visit(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return _visit(node.body)
        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
                raise ValueError(f"unsupported literal: {node.value!r}")
            return _finite(float(node.value))
        if isinstance(node, ast.Name):
            key = node.id.lower()
            if key in _CONSTS:
                return _CONSTS[key]
            raise ValueError(f"unknown symbol: {node.id!r}")
        if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARYOPS:
            return _finite(_UNARYOPS[type(node.op)](_visit(node.operand)))
        if isinstance(node, ast.BinOp) and type(node.op) in _BINOPS:
            return _finite(_BINOPS[type(node.op)](_visit(node.left), _visit(node.right)))
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.keywords:
                raise ValueError("only simple math function calls without keyword arguments are allowed")
            fname = node.func.id.lower()
            if fname not in _FUNCS:
                raise ValueError(f"unknown function: {node.func.id!r}")
            vals = [_visit(arg) for arg in node.args]
            return _finite(float(_FUNCS[fname](*vals)))
        raise ValueError(f"unsupported expression element: {type(node).__name__}")

    return _visit(tree)


# ---------------------------------------------------------------------------
# Published financial formulas
# ---------------------------------------------------------------------------
def calc_cap_rate(*, noi: float | None = None, value: float | None = None, cap_rate_pct: float | None = None,
                  annual_debt_service: float | None = None, equity_invested: float | None = None) -> dict:
    stated_gap = None
    given = sum(x is not None for x in (noi, value, cap_rate_pct))
    if given < 2:
        raise ValueError("cap_rate requires at least two of: noi, value, cap_rate_pct")
    if noi is not None:
        noi = _finite(noi, "noi")
    if value is not None:
        value = _finite(value, "value")
    if cap_rate_pct is not None:
        cap_rate_pct = _finite(cap_rate_pct, "cap_rate_pct")

    if cap_rate_pct is None:
        assert noi is not None and value is not None
        if value <= 0:
            raise ValueError("value must be > 0")
        cap_rate_pct = (noi / value) * 100.0
        solved = "cap_rate_pct"
    elif value is None:
        assert noi is not None and cap_rate_pct is not None
        if cap_rate_pct <= 0:
            raise ValueError("cap_rate_pct must be > 0")
        value = noi / (cap_rate_pct / 100.0)
        solved = "value"
    elif noi is None:
        assert value is not None and cap_rate_pct is not None
        noi = value * (cap_rate_pct / 100.0)
        solved = "noi"
    else:
        solved = "checked"
        if value > 0:
            computed = noi / value * 100.0
            if abs(computed - cap_rate_pct) > 0.1:
                stated_gap = (cap_rate_pct, computed)

    out = {"solved": solved, "noi": noi, "value": value, "cap_rate_pct": cap_rate_pct}
    if stated_gap:
        out["cap_mismatch"] = stated_gap
    if annual_debt_service is not None:
        ads = _finite(annual_debt_service, "annual_debt_service")
        if ads <= 0:
            raise ValueError("annual_debt_service must be > 0")
        out["annual_debt_service"] = ads
        out["dscr"] = noi / ads
        out["annual_cash_flow"] = noi - ads
        if equity_invested is not None:
            eq = _finite(equity_invested, "equity_invested")
            if eq <= 0:
                raise ValueError("equity_invested must be > 0")
            out["equity_invested"] = eq
            out["cash_on_cash_pct"] = ((noi - ads) / eq) * 100.0
    return out


def calc_mortgage(*, principal: float, annual_rate_pct: float, years: float | None = None,
                  months: int | None = None, after_months: int | None = None,
                  io_months: int | None = None) -> dict:
    p = _finite(principal, "principal")
    rate_yr = _finite(annual_rate_pct, "annual_rate_pct")
    if p <= 0:
        raise ValueError("principal must be > 0")
    if rate_yr < 0:
        raise ValueError("annual_rate_pct must be >= 0")
    if months is not None:
        n = int(months)
    elif years is not None:
        n = int(round(_finite(years, "years") * 12))
    else:
        raise ValueError("mortgage requires years or months")
    if n <= 0 or n > 1200:
        raise ValueError("loan term must be between 1 and 1200 months")
    io_m = int(io_months or 0)
    if io_m < 0 or io_m > 600:
        raise ValueError("io_months must be between 0 and 600")

    r = (rate_yr / 100.0) / 12.0
    if r == 0.0:
        pmt = p / n
    else:
        f = math.pow(1.0 + r, n)
        pmt = p * (r * f) / (f - 1.0)
    io_pmt = p * r
    io_interest = io_pmt * io_m
    total_paid = io_interest + pmt * n
    total_interest = total_paid - p
    out = {
        "principal": p,
        "annual_rate_pct": rate_yr,
        "months": n,
        "monthly_payment": pmt,
        "annual_debt_service": pmt * 12.0,
        "total_paid": total_paid,
        "total_interest": total_interest,
    }
    if io_m > 0:
        out["io_months"] = io_m
        out["io_monthly_payment"] = io_pmt
        out["io_annual_debt_service"] = io_pmt * 12.0
        out["io_total_interest"] = io_interest
    if after_months is not None:
        k = int(after_months)
        max_k = n + io_m
        if k < 0 or k > max_k:
            raise ValueError(f"after_months must be between 0 and {max_k}")
        k_amort = max(0, k - io_m)
        if k_amort == 0:
            bal = p
        elif r == 0.0:
            bal = p * (1.0 - k_amort / n)
        else:
            fn = math.pow(1.0 + r, n)
            fk = math.pow(1.0 + r, k_amort)
            bal = p * (fn - fk) / (fn - 1.0)
        out["after_months"] = k
        out["remaining_balance"] = max(0.0, bal)
    return out


def calc_npv(*, rate_pct: float, cash_flows: list[float]) -> dict:
    r = _finite(rate_pct, "rate_pct") / 100.0
    if r <= -1.0:
        raise ValueError("rate_pct must be > -100")
    if not isinstance(cash_flows, list) or len(cash_flows) < 1 or len(cash_flows) > MAX_CASHFLOWS:
        raise ValueError(f"cash_flows must be a list of 1 to {MAX_CASHFLOWS} numbers")
    cfs = [_finite(x, f"cash_flows[{i}]") for i, x in enumerate(cash_flows)]
    pv_future = sum(cf / math.pow(1.0 + r, t) for t, cf in enumerate(cfs[1:], start=1))
    npv_t0 = cfs[0] + pv_future
    return {
        "rate_pct": rate_pct,
        "periods": len(cfs) - 1,
        "cf0": cfs[0],
        "pv_future_t1_to_n": pv_future,
        "npv_t0": npv_t0,
    }


def _npv_at(cfs: list[float], r: float) -> float:
    return sum(cf / math.pow(1.0 + r, t) for t, cf in enumerate(cfs))


def _dnpv_at(cfs: list[float], r: float) -> float:
    return sum(-t * cf / math.pow(1.0 + r, t + 1) for t, cf in enumerate(cfs) if t > 0)


def calc_irr(*, cash_flows: list[float]) -> dict:
    if not isinstance(cash_flows, list) or len(cash_flows) < 2 or len(cash_flows) > MAX_CASHFLOWS:
        raise ValueError(f"cash_flows must be a list of 2 to {MAX_CASHFLOWS} numbers")
    cfs = [_finite(x, f"cash_flows[{i}]") for i, x in enumerate(cash_flows)]
    nonzero = [c for c in cfs if c != 0.0]
    if not nonzero or not (any(c > 0 for c in nonzero) and any(c < 0 for c in nonzero)):
        raise ValueError("IRR requires at least one positive and one negative cash flow")
    sign_changes = sum(1 for a, b in zip(nonzero, nonzero[1:]) if (a > 0) != (b > 0))

    # Bracket a root on (-0.9999, +100.0) using a dense grid around common finance rates first
    grid = (
        [-0.999, -0.99, -0.95, -0.9, -0.8, -0.6, -0.4, -0.2, -0.1, -0.05, 0.0]
        + [i * 0.02 for i in range(1, 51)]       # 2% .. 100%
        + [1.5, 2.0, 3.0, 5.0, 10.0, 25.0, 100.0]
    )
    bracket = None
    prev_r = grid[0]
    prev_v = _npv_at(cfs, prev_r)
    for g in grid[1:]:
        v = _npv_at(cfs, g)
        if abs(v) < 1e-12:
            bracket = (g, g)
            break
        if (prev_v > 0 and v < 0) or (prev_v < 0 and v > 0):
            bracket = (prev_r, g)
            break
        prev_r, prev_v = g, v
    if bracket is None:
        raise ValueError("no real IRR root found between -99.9% and +10,000%")

    lo, hi = bracket
    if lo == hi:
        r = lo
    else:
        v_lo = _npv_at(cfs, lo)
        for _ in range(120):
            mid = 0.5 * (lo + hi)
            v_mid = _npv_at(cfs, mid)
            if abs(v_mid) < 1e-12 or abs(hi - lo) < 1e-12:
                lo = hi = mid
                break
            if (v_lo > 0 and v_mid > 0) or (v_lo < 0 and v_mid < 0):
                lo, v_lo = mid, v_mid
            else:
                hi = mid
        r = 0.5 * (lo + hi)
        # Polish with bounded Newton steps when derivative is well-conditioned
        for _ in range(10):
            f = _npv_at(cfs, r)
            df = _dnpv_at(cfs, r)
            if abs(df) < 1e-14:
                break
            nxt = r - f / df
            if nxt <= -0.999999 or not math.isfinite(nxt):
                break
            r = nxt
            if abs(f) < 1e-12:
                break

    residual = _npv_at(cfs, r)
    if abs(residual) > 1e-4 * max(1.0, max(abs(c) for c in cfs)):
        raise ValueError("IRR solver did not converge cleanly")
    return {
        "irr_pct": r * 100.0,
        "periods": len(cfs) - 1,
        "npv_residual": residual,
        "sign_changes": sign_changes,
    }


def calc_date_diff(*, start_date: str, end_date: str = "", add_days: int | None = None) -> dict:
    d0 = datetime.date.fromisoformat(str(start_date or "").strip())
    if add_days is not None:
        days = int(add_days)
        d1 = d0 + datetime.timedelta(days=days)
        return {"start_date": d0.isoformat(), "add_days": days, "result_date": d1.isoformat()}
    d1 = datetime.date.fromisoformat(str(end_date or "").strip())
    delta = (d1 - d0).days
    return {
        "start_date": d0.isoformat(),
        "end_date": d1.isoformat(),
        "days": delta,
        "approx_months": delta / 30.4375,
        "approx_years": delta / 365.25,
    }


def _parse_dated_flows(cash_flows: list[float], dates: list[str]) -> tuple[list[float], list[float]]:
    if not isinstance(cash_flows, list) or not isinstance(dates, list):
        raise ValueError("xnpv/xirr require both cash_flows and dates lists")
    if len(cash_flows) != len(dates):
        raise ValueError("cash_flows and dates must have the same length")
    if len(cash_flows) < 2 or len(cash_flows) > MAX_CASHFLOWS:
        raise ValueError(f"cash_flows/dates must have 2 to {MAX_CASHFLOWS} entries")
    cfs = [_finite(x, f"cash_flows[{i}]") for i, x in enumerate(cash_flows)]
    ds = [datetime.date.fromisoformat(str(s or "").strip()) for s in dates]
    d0 = ds[0]
    years = [(d - d0).days / 365.0 for d in ds]
    return cfs, years


def _xnpv_at(cfs: list[float], years: list[float], r: float) -> float:
    return sum(cf / math.pow(1.0 + r, t) for cf, t in zip(cfs, years))


def _dxnpv_at(cfs: list[float], years: list[float], r: float) -> float:
    return sum(-t * cf / math.pow(1.0 + r, t + 1.0) for cf, t in zip(cfs, years) if t != 0.0)


def calc_xnpv(*, rate_pct: float, cash_flows: list[float], dates: list[str]) -> dict:
    """Excel-compatible XNPV (365-day year basis)."""
    r = _finite(rate_pct, "rate_pct") / 100.0
    if r <= -1.0:
        raise ValueError("rate_pct must be > -100")
    cfs, years = _parse_dated_flows(cash_flows, dates)
    val = _xnpv_at(cfs, years, r)
    return {
        "rate_pct": rate_pct,
        "count": len(cfs),
        "start_date": str(dates[0]).strip(),
        "end_date": str(dates[-1]).strip(),
        "xnpv": val,
    }


def calc_xirr(*, cash_flows: list[float], dates: list[str]) -> dict:
    """Excel-compatible XIRR (365-day year basis, bracketed bisection + Newton polish)."""
    cfs, years = _parse_dated_flows(cash_flows, dates)
    if all(t == 0.0 for t in years):
        raise ValueError("XIRR requires at least two distinct dates")
    nonzero = [c for c in cfs if c != 0.0]
    if not nonzero or not (any(c > 0 for c in nonzero) and any(c < 0 for c in nonzero)):
        raise ValueError("XIRR requires at least one positive and one negative cash flow")
    sign_changes = sum(1 for a, b in zip(nonzero, nonzero[1:]) if (a > 0) != (b > 0))

    grid = (
        [-0.999, -0.99, -0.95, -0.9, -0.8, -0.6, -0.4, -0.2, -0.1, -0.05, 0.0]
        + [i * 0.02 for i in range(1, 51)]
        + [1.5, 2.0, 3.0, 5.0, 10.0, 25.0, 100.0]
    )
    bracket = None
    prev_r = grid[0]
    prev_v = _xnpv_at(cfs, years, prev_r)
    for g in grid[1:]:
        v = _xnpv_at(cfs, years, g)
        if abs(v) < 1e-12:
            bracket = (g, g)
            break
        if (prev_v > 0 and v < 0) or (prev_v < 0 and v > 0):
            bracket = (prev_r, g)
            break
        prev_r, prev_v = g, v
    if bracket is None:
        raise ValueError("no real XIRR root found between -99.9% and +10,000%")

    lo, hi = bracket
    if lo == hi:
        r = lo
    else:
        v_lo = _xnpv_at(cfs, years, lo)
        for _ in range(120):
            mid = 0.5 * (lo + hi)
            v_mid = _xnpv_at(cfs, years, mid)
            if abs(v_mid) < 1e-12 or abs(hi - lo) < 1e-12:
                lo = hi = mid
                break
            if (v_lo > 0 and v_mid > 0) or (v_lo < 0 and v_mid < 0):
                lo, v_lo = mid, v_mid
            else:
                hi = mid
        r = 0.5 * (lo + hi)
        for _ in range(10):
            f = _xnpv_at(cfs, years, r)
            df = _dxnpv_at(cfs, years, r)
            if abs(df) < 1e-14:
                break
            nxt = r - f / df
            if nxt <= -0.999999 or not math.isfinite(nxt):
                break
            r = nxt
            if abs(f) < 1e-12:
                break

    residual = _xnpv_at(cfs, years, r)
    if abs(residual) > 1e-4 * max(1.0, max(abs(c) for c in cfs)):
        raise ValueError("XIRR solver did not converge cleanly")
    return {
        "xirr_pct": r * 100.0,
        "count": len(cfs),
        "start_date": str(dates[0]).strip(),
        "end_date": str(dates[-1]).strip(),
        "xnpv_residual": residual,
        "sign_changes": sign_changes,
    }


def _annual_debt_constant(annual_rate_pct: float, amort_years: float, *, io_only: bool = False) -> float:
    rate = _finite(annual_rate_pct, "annual_rate_pct") / 100.0
    if rate < 0:
        raise ValueError("annual_rate_pct must be >= 0")
    if io_only:
        if rate <= 0:
            raise ValueError("io_only debt sizing requires annual_rate_pct > 0")
        return rate
    n = int(round(_finite(amort_years, "years") * 12))
    if n <= 0 or n > 1200:
        raise ValueError("amortization term must be between 1 and 1200 months")
    r = rate / 12.0
    if r == 0.0:
        return 12.0 / n
    f = math.pow(1.0 + r, n)
    return 12.0 * (r * f) / (f - 1.0)


def calc_debt_sizing(
    *,
    noi: float | None = None,
    value: float | None = None,
    loan_amount: float | None = None,
    annual_rate_pct: float | None = None,
    years: float | None = None,
    io_only: bool = False,
    max_ltv_pct: float | None = None,
    min_dscr: float | None = None,
    min_debt_yield_pct: float | None = None,
) -> dict:
    """Compute LTV, Debt Yield, DSCR, and/or constrained max loan with the binding limit named."""
    if noi is not None:
        noi = _finite(noi, "noi")
    if value is not None:
        value = _finite(value, "value")
    if loan_amount is not None:
        loan_amount = _finite(loan_amount, "loan_amount")
        if loan_amount <= 0:
            raise ValueError("loan_amount must be > 0")

    debt_const = None
    if annual_rate_pct is not None:
        debt_const = _annual_debt_constant(annual_rate_pct, 30.0 if years is None else years, io_only=bool(io_only))

    caps: dict[str, float] = {}
    if max_ltv_pct is not None:
        ltv_c = _finite(max_ltv_pct, "max_ltv_pct")
        if value is None or value <= 0 or ltv_c <= 0:
            raise ValueError("max_ltv_pct sizing requires positive value and max_ltv_pct")
        caps["max_ltv"] = value * (ltv_c / 100.0)
    if min_debt_yield_pct is not None:
        dy_c = _finite(min_debt_yield_pct, "min_debt_yield_pct")
        if noi is None or noi <= 0 or dy_c <= 0:
            raise ValueError("min_debt_yield_pct sizing requires positive noi and min_debt_yield_pct")
        caps["min_debt_yield"] = noi / (dy_c / 100.0)
    if min_dscr is not None:
        dscr_c = _finite(min_dscr, "min_dscr")
        if noi is None or noi <= 0 or dscr_c <= 0 or debt_const is None:
            raise ValueError("min_dscr sizing requires positive noi, min_dscr, and annual_rate_pct")
        caps["min_dscr"] = (noi / dscr_c) / debt_const

    if not caps and loan_amount is None:
        raise ValueError("debt_sizing requires loan_amount or at least one limit (max_ltv_pct, min_dscr, min_debt_yield_pct)")

    out: dict = {}
    if caps:
        binding = min(caps, key=lambda k: caps[k])
        max_loan = caps[binding]
        out["constraints"] = caps
        out["max_loan"] = max_loan
        out["binding_constraint"] = binding
    test_loan = loan_amount if loan_amount is not None else out["max_loan"]
    out["loan_amount"] = test_loan
    if value is not None and value > 0:
        out["ltv_pct"] = (test_loan / value) * 100.0
    if noi is not None:
        out["debt_yield_pct"] = (noi / test_loan) * 100.0
    if debt_const is not None:
        ads = test_loan * debt_const
        out["debt_constant_pct"] = debt_const * 100.0
        out["annual_debt_service"] = ads
        if noi is not None and ads > 0:
            out["dscr"] = noi / ads
    return out


def calc_equity_multiple(
    *,
    equity_invested: float | None = None,
    total_distributions: float | None = None,
    cash_flows: list[float] | None = None,
) -> dict:
    """Equity Multiple = Total Distributions / Total Equity Invested."""
    if cash_flows is not None:
        if not isinstance(cash_flows, list) or len(cash_flows) < 2 or len(cash_flows) > MAX_CASHFLOWS:
            raise ValueError(f"cash_flows must be a list of 2 to {MAX_CASHFLOWS} numbers")
        cfs = [_finite(x, f"cash_flows[{i}]") for i, x in enumerate(cash_flows)]
        eq = sum(-c for c in cfs if c < 0)
        dist = sum(c for c in cfs if c > 0)
    else:
        if equity_invested is None or total_distributions is None:
            raise ValueError("equity_multiple requires cash_flows or both equity_invested and total_distributions")
        eq = _finite(equity_invested, "equity_invested")
        dist = _finite(total_distributions, "total_distributions")
    if eq <= 0:
        raise ValueError("equity_invested must be > 0")
    em = dist / eq
    return {
        "equity_invested": eq,
        "total_distributions": dist,
        "total_profit": dist - eq,
        "equity_multiple": em,
    }


def calc_sensitivity(
    *,
    metric: str,
    row_values: list[float],
    col_values: list[float],
    noi: float | None = None,
    years: float | None = None,
    io_only: bool = False,
) -> dict:
    """Deterministic 2D CRE sensitivity grid (bounded to MAX_GRID_DIM x MAX_GRID_DIM)."""
    m = str(metric or "").strip().lower()
    m = {"exit_cap_vs_noi": "value_vs_cap_noi", "noi_vs_exit_cap": "value_vs_cap_noi", "cap_vs_noi": "value_vs_cap_noi",
         "value_vs_cap_and_noi": "value_vs_cap_noi", "dscr_vs_rate_and_loan": "dscr_vs_rate_loan"}.get(m, m)
    if m not in ("value_vs_cap_noi", "dscr_vs_rate_loan"):
        raise ValueError("sensitivity metric must be 'value_vs_cap_noi' (also named exit_cap_vs_noi) or 'dscr_vs_rate_loan'")
    if not isinstance(row_values, list) or not isinstance(col_values, list):
        raise ValueError("row_values and col_values must be lists of numbers")
    if not (1 <= len(row_values) <= MAX_GRID_DIM and 1 <= len(col_values) <= MAX_GRID_DIM):
        raise ValueError(f"row_values and col_values must each have 1 to {MAX_GRID_DIM} values")
    rows = [_finite(x, "row_values") for x in row_values]
    cols = [_finite(x, "col_values") for x in col_values]

    grid: list[list[float]] = []
    if m == "value_vs_cap_noi":
        # rows = NOI, cols = cap_rate_pct -> Value = NOI / (cap/100)
        for r_noi in rows:
            line = []
            for c_cap in cols:
                if c_cap <= 0:
                    raise ValueError("cap rate values must be > 0")
                line.append(r_noi / (c_cap / 100.0))
            grid.append(line)
        return {"metric": m, "row_label": "NOI", "col_label": "Cap %", "rows": rows, "cols": cols, "grid": grid}

    # dscr_vs_rate_loan: rows = annual_rate_pct, cols = loan_amount -> DSCR = noi / (loan * debt_const)
    if noi is None or _finite(noi, "noi") <= 0:
        raise ValueError("dscr_vs_rate_loan requires positive noi")
    n_noi = float(noi)
    amort_y = 30.0 if years is None else float(years)
    for r_rate in rows:
        dc = _annual_debt_constant(r_rate, amort_y, io_only=bool(io_only))
        line = []
        for c_loan in cols:
            if c_loan <= 0:
                raise ValueError("loan amounts must be > 0")
            line.append(n_noi / (c_loan * dc))
        grid.append(line)
    return {"metric": m, "row_label": "Rate %", "col_label": "Loan", "rows": rows, "cols": cols, "grid": grid}


def _fmt_num(x: float) -> str:
    if abs(x - round(x)) < 1e-9 and abs(x) < 1e15:
        return f"{int(round(x)):,}"
    return f"{x:,.6f}".rstrip("0").rstrip(".")


_FACT_RE = re.compile(r" \| this is -?[\d.]+[%x]?, which is (?:BELOW|ABOVE) -?[\d.]+[%x]? by [\d.]+[%x]?; "
                      r"it (?:does not reach|is past) -?[\d.]+[%x]?")


def strip_round_fact(text: str) -> str:
    """The result line as it was before the rounding fact: the fact is for the one who reads the answer, not for the record."""
    return _FACT_RE.sub("", str(text))


def _round_fact(actual: float, unit: str = "") -> str:
    """A fact about a bare number whose two-decimal reading lands on a one-decimal round figure it is not."""
    r1 = round(actual, 1)
    gap = abs(actual - r1)
    if not (1e-6 <= gap < 0.005):
        return ""
    d = 3
    while d < 9:
        if f"{math.trunc(actual * 10 ** d) / 10 ** d:.{d}f}" != f"{r1:.{d}f}":
            break
        d += 1
    short = f"{math.trunc(actual * 10 ** d) / 10 ** d:.{d}f}"
    p = 3
    while p < 9 and float(f"{gap:.{p}f}") == 0:
        p += 1
    side, verb = ("BELOW", "does not reach") if actual < r1 else ("ABOVE", "is past")
    return f"this is {short}{unit}, which is {side} {r1:.2f}{unit} by {gap:.{p}f}{unit}; it {verb} {r1:.2f}{unit}"


def _threshold_verdict(label, actual, args, *, unit: str = "") -> str:
    v = _threshold_verdict_inner(label, actual, args, unit=unit)
    if not v and round_fact_on() and args.get("threshold") is None and args.get("min_threshold") is None \
            and args.get("max_threshold") is None:
        v = _round_fact(actual, unit)
    if v:
        _note(verdict=v)
    return v


def _threshold_verdict_inner(
    label: str,
    actual: float,
    args: dict,
    *,
    unit: str = "",
) -> str:
    """Compare an exact (unrounded) metric against a named minimum/maximum covenant threshold."""
    kind = str(args.get("threshold_kind") or "").strip().lower()
    raw_t = args.get("threshold")
    if raw_t is None and args.get("min_threshold") is not None:
        raw_t = args.get("min_threshold")
        kind = "min"
    elif raw_t is None and args.get("max_threshold") is not None:
        raw_t = args.get("max_threshold")
        kind = "max"
    if raw_t is None:
        return ""
    thresh = _finite(raw_t, "threshold")
    if not kind:
        # a limit that is a CEILING by its name (LTV, leverage, vacancy ...) is a maximum, not the default minimum
        kind = "max" if re.search(r"\b(ltv|ltc|loan[- ]to[- ](value|cost)|leverage|vacancy|expense ratio|payout)\b", str(label).lower().replace("_", " ")) else "min"
    if kind not in ("min", "max"):
        raise ValueError("threshold_kind must be 'min' or 'max'")
    word = "minimum" if kind == "min" else "maximum"
    diff = actual - thresh
    eps = 1e-6
    if abs(diff) < eps:
        return f"{label} {actual:.3f}{unit} MEETS the {thresh:.3f}{unit} {word} exactly"
    margin = abs(diff)
    prec = 3
    for p in (3, 4, 5, 6):
        prec = p
        if f"{actual:.{p}f}" != f"{thresh:.{p}f}" and float(f"{margin:.{p}f}") > 0:
            break
    if diff < 0:
        return f"{label} {actual:.{prec}f}{unit} is BELOW the {thresh:.{prec}f}{unit} {word} by {margin:.{prec}f}{unit}"
    return f"{label} {actual:.{prec}f}{unit} is ABOVE the {thresh:.{prec}f}{unit} {word} by {margin:.{prec}f}{unit}"


_NUMSTR_RE = re.compile(r"^\s*[-+]?\s*\$?\s*[-+]?\d[\d,]*(?:\.\d+)?\s*%?\s*$|^\s*[-+]?\s*\$?\s*\.\d+\s*%?\s*$")


class NumberNotRead(ValueError):
    """A number-looking text whose comma is not a thousands mark: never guessed."""


_THOUSANDS_RE = re.compile(r"^[-+]?\$?[-+]?\d{1,3}(,\d{3})+(\.\d+)?%?$")


def _coerce_num(v):
    """'1,000,000', '$1,250,000.50' or '6.5%' (a string that is only a number) -> a number; anything else unchanged.
    A comma is a thousands mark only in the shape 1,234 / 12,345,678; any other comma ('1,5') is never guessed."""
    if isinstance(v, str) and _NUMSTR_RE.match(v):
        if "," in v and not _THOUSANDS_RE.match(re.sub(r"\s", "", v)):
            raise NumberNotRead(f"could not read the value '{v.strip()}' as a number (a comma must be a thousands mark like 1,234)")
        t = re.sub(r"[\s,$%]", "", v)
        try:
            f = float(t)
            return int(f) if f.is_integer() and "." not in t else f
        except ValueError:
            return v
    return v


def _coerce_numbers(a: dict) -> dict:
    skip = {"expression", "action", "label", "metric", "threshold_kind", "start_date", "end_date", "dates", "limit_kind", "unit", "value_unit", "limit_unit", "standard",
            "value_date", "limit_date", "holidays"}
    out = {}
    for k, v in a.items():
        if k in skip:
            out[k] = v
        elif isinstance(v, list):
            out[k] = [_coerce_num(x) for x in v]
        else:
            out[k] = _coerce_num(v)
    return out


def _run_inner(name: str, args: dict) -> str:
    if not _is_user():
        return "calculate works only for the person who is identified here; nothing was calculated."
    a = _coerce_numbers(args if isinstance(args, dict) else {})
    act = str(a.get("action") or "").strip().lower()
    allowed = ACTIONS if cre_extras_on() else CORE_ACTIONS
    if date_actions_on():
        allowed = allowed + DATE_ACTIONS
    if business_on():
        allowed = allowed + BUSINESS_ACTIONS
    if limit_actions_on():
        allowed = allowed + LIMIT_ACTIONS
    if act not in allowed:
        return "calculate: action must be " + ", ".join(allowed) + "."

    if act == "expr":
        val = eval_expr(str(a.get("expression") or ""))
        out = f"Result: {_fmt_num(val)} (exact: {val:.12g})"
        lbl = str(a.get("label") or "Result").strip() or "Result"
        _note(headline=_fmt_num(val), label=lbl)
        verdict = _threshold_verdict(lbl, val, a)
        return f"{out} | {verdict}" if verdict else out

    if act == "cap_rate":
        r = calc_cap_rate(
            noi=a.get("noi"),
            value=a.get("value"),
            cap_rate_pct=a.get("cap_rate_pct"),
            annual_debt_service=a.get("annual_debt_service"),
            equity_invested=a.get("equity_invested"),
        )
        parts = [
            f"Cap Rate: {r['cap_rate_pct']:.4f}%",
            f"NOI: ${r['noi']:,.2f}",
            f"Value: ${r['value']:,.2f}",
        ]
        if "cap_mismatch" in r:
            st, cp = r["cap_mismatch"]
            parts.append(f"WARNING: the stated cap rate {st:.4f}% and the computed one (NOI / value) {cp:.4f}% differ by "
                         f"{abs(st - cp):.4f} points; the figures do not agree with each other")
        if "dscr" in r:
            parts.append(f"Annual Debt Service: ${r['annual_debt_service']:,.2f}")
            parts.append(f"DSCR: {r['dscr']:.3f}x")
            parts.append(f"Annual Cash Flow: ${r['annual_cash_flow']:,.2f}")
        if "cash_on_cash_pct" in r:
            parts.append(f"Cash-on-Cash: {r['cash_on_cash_pct']:.3f}% (on ${r['equity_invested']:,.2f} equity)")
        _note(headline=("DSCR %.3fx" % r["dscr"]) if "dscr" in r else ("%.4f%%" % r["cap_rate_pct"]),
              label="DSCR" if "dscr" in r else "Cap rate")
        verdict = (
            _threshold_verdict("DSCR", r["dscr"], a, unit="x")
            if "dscr" in r
            else _threshold_verdict("Cap Rate", r["cap_rate_pct"], a, unit="%")
        )
        if verdict:
            parts.append(verdict)
        return " | ".join(parts)

    if act == "mortgage":
        r = calc_mortgage(
            principal=a.get("principal"),
            annual_rate_pct=a.get("annual_rate_pct"),
            years=a.get("years"),
            months=a.get("months"),
            after_months=a.get("after_months"),
            io_months=a.get("io_months") if cre_extras_on() else None,
        )
        _note(headline="$%s a month" % f"{r['monthly_payment']:,.2f}", label="Mortgage payment")
        parts = []
        if "io_months" in r:
            parts.append(f"IO Monthly Payment ({r['io_months']} mo): ${r['io_monthly_payment']:,.2f}")
            parts.append(f"IO Annual Debt Service: ${r['io_annual_debt_service']:,.2f}")
        parts += [
            f"Monthly Payment: ${r['monthly_payment']:,.2f}",
            f"Annual Debt Service: ${r['annual_debt_service']:,.2f}",
            f"Total Paid ({r['months'] + r.get('io_months', 0)} mo): ${r['total_paid']:,.2f}",
            f"Total Interest: ${r['total_interest']:,.2f}",
        ]
        if "remaining_balance" in r:
            parts.append(f"Remaining Balance after {r['after_months']} mo: ${r['remaining_balance']:,.2f}")
        return " | ".join(parts)

    if act == "npv":
        r = calc_npv(rate_pct=a.get("rate_pct"), cash_flows=a.get("cash_flows"))
        _note(headline="NPV $%s" % f"{r['npv_t0']:,.2f}", label="NPV")
        return (
            f"NPV (t=0..{r['periods']} at {r['rate_pct']:.4f}%): ${r['npv_t0']:,.2f} | "
            f"PV of future flows (t=1..{r['periods']}, Excel NPV convention): ${r['pv_future_t1_to_n']:,.2f} | "
            f"Initial CF0: ${r['cf0']:,.2f}"
        )

    if act == "irr":
        r = calc_irr(cash_flows=a.get("cash_flows"))
        _note(headline="IRR %.4f%%" % r["irr_pct"], label="IRR")
        msg = f"IRR (per period, t=0..{r['periods']}): {r['irr_pct']:.4f}% (NPV check residual: {r['npv_residual']:.2e})"
        verdict = _threshold_verdict("IRR", r["irr_pct"], a, unit="%")
        if verdict:
            msg += f" | {verdict}"
        if r["sign_changes"] > 1:
            msg += f" — Warning: cash flows change sign {r['sign_changes']} times; multiple IRRs may exist."
        return msg

    if act == "xnpv":
        r = calc_xnpv(rate_pct=a.get("rate_pct"), cash_flows=a.get("cash_flows"), dates=a.get("dates"))
        _note(headline="XNPV $%s" % f"{r['xnpv']:,.2f}", label="XNPV")
        return (
            f"XNPV ({r['start_date']} to {r['end_date']}, {r['count']} flows at {r['rate_pct']:.4f}%): "
            f"${r['xnpv']:,.2f}"
        )

    if act == "xirr":
        r = calc_xirr(cash_flows=a.get("cash_flows"), dates=a.get("dates"))
        _note(headline="XIRR %.4f%%" % r["xirr_pct"], label="XIRR")
        msg = (
            f"XIRR ({r['start_date']} to {r['end_date']}, {r['count']} flows): {r['xirr_pct']:.4f}% "
            f"(XNPV check residual: {r['xnpv_residual']:.2e})"
        )
        verdict = _threshold_verdict("XIRR", r["xirr_pct"], a, unit="%")
        if verdict:
            msg += f" | {verdict}"
        if r["sign_changes"] > 1:
            msg += f" — Warning: cash flows change sign {r['sign_changes']} times; multiple XIRRs may exist."
        return msg

    if act == "debt_sizing":
        r = calc_debt_sizing(
            noi=a.get("noi"),
            value=a.get("value"),
            loan_amount=a.get("loan_amount"),
            annual_rate_pct=a.get("annual_rate_pct"),
            years=a.get("years"),
            io_only=bool(a.get("io_only", False)),
            max_ltv_pct=a.get("max_ltv_pct"),
            min_dscr=a.get("min_dscr"),
            min_debt_yield_pct=a.get("min_debt_yield_pct"),
        )
        parts = []
        if "max_loan" in r:
            parts.append(f"Max Loan: ${r['max_loan']:,.2f} (binding: {r['binding_constraint']})")
            caps_s = ", ".join(f"{k}=${v:,.2f}" for k, v in r["constraints"].items())
            parts.append(f"Limits: {caps_s}")
            _note(headline="$%s max loan" % f"{r['max_loan']:,.0f}", label="Max loan")
        else:
            parts.append(f"Loan Amount: ${r['loan_amount']:,.2f}")
            _note(headline="LTV %.2f%%" % r.get("ltv_pct", 0.0), label="Debt sizing")
        if "ltv_pct" in r:
            parts.append(f"LTV: {r['ltv_pct']:.3f}%")
            if a.get("max_ltv_pct") is not None and "max_loan" not in r:
                try:
                    parts.append(_threshold_verdict("LTV", r["ltv_pct"], {"threshold": a.get("max_ltv_pct"), "threshold_kind": "max"}, unit=" %"))
                except Exception:  # noqa: BLE001
                    pass
        if "debt_yield_pct" in r:
            parts.append(f"Debt Yield: {r['debt_yield_pct']:.3f}%")
        if "dscr" in r:
            parts.append(f"DSCR: {r['dscr']:.3f}x")
            parts.append(f"Annual Debt Service: ${r['annual_debt_service']:,.2f}")
        return " | ".join(parts)

    if act == "equity_multiple":
        r = calc_equity_multiple(
            equity_invested=a.get("equity_invested"),
            total_distributions=a.get("total_distributions"),
            cash_flows=a.get("cash_flows"),
        )
        _note(headline="%.3fx EM" % r["equity_multiple"], label="Equity Multiple")
        msg = (
            f"Equity Multiple: {r['equity_multiple']:.3f}x | "
            f"Total Distributions: ${r['total_distributions']:,.2f} | "
            f"Equity Invested: ${r['equity_invested']:,.2f} | "
            f"Total Profit: ${r['total_profit']:,.2f}"
        )
        verdict = _threshold_verdict("Equity Multiple", r["equity_multiple"], a, unit="x")
        return f"{msg} | {verdict}" if verdict else msg

    if act == "sensitivity":
        r = calc_sensitivity(
            metric=str(a.get("metric") or ""),
            row_values=a.get("row_values"),
            col_values=a.get("col_values"),
            noi=a.get("noi"),
            years=a.get("years"),
            io_only=bool(a.get("io_only", False)),
        )
        _note(headline="%dx%d grid" % (len(r["rows"]), len(r["cols"])), label="Sensitivity")
        is_val = r["metric"] == "value_vs_cap_noi"
        hdr = [f"{r['row_label']} \\ {r['col_label']}"] + [
            (f"{c:.2f}%" if is_val else f"${c:,.0f}") for c in r["cols"]
        ]
        lines = [
            "| " + " | ".join(hdr) + " |",
            "| " + " | ".join("---" for _ in hdr) + " |",
        ]
        for rv, row_vals in zip(r["rows"], r["grid"]):
            rlbl = f"${rv:,.0f}" if is_val else f"{rv:.2f}%"
            cells = [(f"${v:,.0f}" if is_val else f"{v:.3f}x") for v in row_vals]
            lines.append("| " + " | ".join([rlbl] + cells) + " |")
        return "\n".join(lines)

    if act in DATE_ACTIONS or act in BUSINESS_ACTIONS:
        return _run_date(act, a)
    if act in LIMIT_ACTIONS:
        return _run_limit(a)

    r = calc_date_diff(
        start_date=str(a.get("start_date") or ""),
        end_date=str(a.get("end_date") or ""),
        add_days=a.get("add_days"),
    )
    _note(headline=str(r.get("result_date") or ("%s days" % f"{r['days']:,}")), label="Dates")
    if "result_date" in r:
        return f"{r['start_date']} + {r['add_days']} days = {r['result_date']}"
    return (
        f"{r['start_date']} to {r['end_date']}: {r['days']:,} days "
        f"(~{r['approx_months']:.2f} months / ~{r['approx_years']:.2f} years)"
    )


# ------------------------------------------------------------------ date actions (b31 date-math, CRISSA_FILL_DATE_SUMS)
# Why: a lease row that needs "the last day for the notice" or "the time left" was worked as arithmetic on year numbers (28 months where the
# time left was 19 and a half). These actions work dates as dates. Every result states its inputs, so the figure trace can prove it.
MAX_DATE_SHIFT = 10000          # years / months / days a single call may add
NO_HOLIDAY_NOTE = "public holidays are not known to this calculation, so a holiday that falls on the day is not taken out"
MONTH_END_NOTE = "the target month is shorter than the start day, so the date is that month's last day"
_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def date_actions_on(env=None) -> bool:
    """(CRISSA_FILL_DATE_SUMS, code default 0 = as before: the four date actions below are not offered). 1 = date_add, date_between,
    weekday and working_day are offered by the calculator, and the sums and fill asks of a job carry the date lines."""
    e = os.environ if env is None else env
    return str(e.get(DATE_SUMS_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def _add_date_schema(t: dict) -> None:
    f = t["function"]
    p = f["parameters"]["properties"]
    p["action"]["enum"] = list(p["action"]["enum"]) + list(DATE_ACTIONS)
    f["description"] = f["description"].replace("Works only for the identified User.", (
        "action=date_add adds years, months and days (each may be negative) to start_date (a month shorter than the start day gives that month's last day); action=date_between gives the whole months "
        "and the days left between start_date and end_date; action=weekday names the weekday of start_date; action=working_day gives the "
        "next or previous Monday-to-Friday day on or after / before start_date (direction). Dates are YYYY-MM-DD. "
        "Works only for the identified User."), 1)
    p["add_years"] = {"type": "integer", "description": "date_add: signed whole years to add to start_date"}
    p["add_months"] = {"type": "integer", "description": "date_add: signed whole months to add to start_date"}
    p["direction"] = {"type": "string", "enum": ["next", "previous"], "description": "working_day: next (default) or previous"}
    for k in ("start_date", "end_date"):
        p[k]["description"] = p[k]["description"].replace("date_diff:", "date_diff / date_add / date_between / weekday / working_day:", 1)
    p["add_days"]["description"] = p["add_days"]["description"].replace("date_diff:", "date_diff / date_add:", 1)


def _iso(text: str, what: str) -> datetime.date:
    try:
        return datetime.date.fromisoformat(str(text or "").strip())
    except ValueError:
        raise ValueError("%s must be an ISO date YYYY-MM-DD, not %r" % (what, str(text or "")[:30]))


def _long(d: datetime.date) -> str:
    return "%d %s %d" % (d.day, d.strftime("%B"), d.year)


def _show(d: datetime.date) -> str:
    """'31 July 2027 (2027-07-31, Saturday)': the date as a document writes it, as the calculator takes it, and its weekday."""
    return "%s (%s, %s)" % (_long(d), d.isoformat(), _WEEKDAYS[d.weekday()])


def add_months(d: datetime.date, n: int) -> datetime.date:
    """d plus n whole months (n may be negative). The month-end rule: when the target month is shorter than d's day, the result is that
    month's last day (31 January plus 1 month = 28 February, 29 in a leap year). Years are 12 months each, taken before the days."""
    idx = d.year * 12 + (d.month - 1) + int(n)
    y, m = divmod(idx, 12)
    if not 1 <= y <= 9998:
        raise ValueError("the date would leave the years 1 to 9998")
    last = (datetime.date(y + (m + 1) // 12, (m + 1) % 12 + 1, 1) - datetime.timedelta(days=1)).day
    return datetime.date(y, m + 1, min(d.day, last))


def _whole(x) -> int:
    if x in (None, ""):
        return 0
    f = float(x)
    if f != int(f):
        raise ValueError("an amount to add must be a whole number, not %s" % x)
    return int(f)


def calc_date_add(*, start_date: str, add_years=0, add_months=0, add_days=0) -> dict:
    d0 = _iso(start_date, "start_date")
    ny, nm, nd = (_whole(x) for x in (add_years, add_months, add_days))
    if max(abs(ny), abs(nm), abs(nd)) > MAX_DATE_SHIFT:
        raise ValueError("an amount to add is larger than %d" % MAX_DATE_SHIFT)
    mid = add_months_fn(d0, ny * 12 + nm)
    return {"start": d0, "years": ny, "months": nm, "days": nd, "result": mid + datetime.timedelta(days=nd)}


add_months_fn = add_months      # (calc_date_add has a parameter of the same name)


def calc_date_between(*, start_date: str, end_date: str) -> dict:
    """Whole calendar months from the earlier date, then the days left; total days; before=True when end_date is the earlier."""
    a, b = _iso(start_date, "start_date"), _iso(end_date, "end_date")
    before = b < a
    lo, hi = (b, a) if before else (a, b)
    m = (hi.year - lo.year) * 12 + hi.month - lo.month
    if add_months_fn(lo, m) > hi:
        m -= 1
    rest = (hi - add_months_fn(lo, m)).days
    return {"start": a, "end": b, "months": m, "days": rest, "total_days": (b - a).days, "before": before}


def calc_working_day(*, start_date: str, direction: str = "next") -> dict:
    d0 = _iso(start_date, "start_date")
    way = str(direction or "next").strip().lower()
    if way not in ("next", "previous"):
        raise ValueError("direction must be next or previous")
    step = datetime.timedelta(days=1 if way == "next" else -1)
    d1 = d0
    while d1.weekday() >= 5:
        d1 += step
    return {"start": d0, "direction": way, "result": d1}


MAX_BUSINESS_SPAN = 20000       # business days one call may move, or calendar days it may count across


def _holiday_set(raw) -> set:
    if raw in (None, ""):
        return set()
    items = raw if isinstance(raw, (list, tuple)) else [x for x in str(raw).replace(";", ",").split(",")]
    return {_iso(x, "a holiday") for x in items if str(x).strip()}


def calc_business_days(*, start_date: str, add_business_days=None, end_date: str = "", holidays=None) -> dict:
    """A date plus or minus business days (Monday to Friday, minus the holidays passed in), or the count of business days after start_date up to
    and including end_date (negative when end_date is the earlier). No calendar of its own."""
    d0 = _iso(start_date, "start_date")
    hol = _holiday_set(holidays)
    ok = lambda d: d.weekday() < 5 and d not in hol          # noqa: E731
    if add_business_days in (None, "") and str(end_date or "").strip():
        d1 = _iso(end_date, "end_date")
        lo, hi = (d0, d1) if d1 >= d0 else (d1, d0)
        if (hi - lo).days > MAX_BUSINESS_SPAN:
            raise ValueError("the span is longer than %d days" % MAX_BUSINESS_SPAN)
        n, d = 0, lo
        while d < hi:
            d += datetime.timedelta(days=1)
            n += 1 if ok(d) else 0
        return {"start": d0, "end": d1, "count": n if d1 >= d0 else -n, "holidays": sorted(hol)}
    n = _whole(add_business_days)
    if abs(n) > MAX_BUSINESS_SPAN:
        raise ValueError("the number of business days is larger than %d" % MAX_BUSINESS_SPAN)
    step = datetime.timedelta(days=1 if n >= 0 else -1)
    d, left = d0, abs(n)
    while left:
        d += step
        if ok(d):
            left -= 1
    return {"start": d0, "add": n, "result": d, "holidays": sorted(hol)}


def _plural(n: int, word: str) -> str:
    return "%d %s%s" % (n, word, "" if abs(n) == 1 else "s")


def _run_date(act: str, a: dict) -> str:
    if act == "weekday":
        d0 = _iso(a.get("start_date"), "start_date")
        _note(headline=_WEEKDAYS[d0.weekday()], label="Weekday")
        return "%s is a %s." % (_show(d0), _WEEKDAYS[d0.weekday()])
    if act == "working_day":
        r = calc_working_day(start_date=a.get("start_date"), direction=a.get("direction") or "next")
        _note(headline=r["result"].isoformat(), label="Working day")
        on_or = "on or after" if r["direction"] == "next" else "on or before"
        same = " It is already a Monday-to-Friday day." if r["result"] == r["start"] else ""
        return "The %s working day (Monday to Friday) %s %s is %s.%s Note: %s." % (
            r["direction"], on_or, _show(r["start"]), _show(r["result"]), same, NO_HOLIDAY_NOTE)
    if act == "business_days":
        r = calc_business_days(start_date=a.get("start_date"), add_business_days=a.get("add_business_days"), end_date=a.get("end_date"),
                               holidays=a.get("holidays"))
        hol = ("; days off skipped: %s" % ", ".join(h.isoformat() for h in r["holidays"])) if r["holidays"] else "; no days off were given, so none is skipped"
        if "count" in r:
            _note(headline=str(r["count"]), label="Business days")
            return "%d business day%s (Monday to Friday) after %s up to and including %s%s." % (
                r["count"], "" if abs(r["count"]) == 1 else "s", _show(r["start"]), _show(r["end"]), hol)
        _note(headline=r["result"].isoformat(), label="Date")
        return "%s %s %s business day%s (Monday to Friday) is %s%s." % (
            _show(r["start"]), "plus" if r["add"] >= 0 else "minus", abs(r["add"]), "" if abs(r["add"]) == 1 else "s", _show(r["result"]), hol)
    if act == "date_add":
        r = calc_date_add(start_date=a.get("start_date"), add_years=a.get("add_years"), add_months=a.get("add_months"),
                          add_days=a.get("add_days"))
        parts = [("%s %s" % ("plus" if n > 0 else "minus", _plural(abs(n), w))) for n, w in
                 ((r["years"], "year"), (r["months"], "month"), (r["days"], "day")) if n]
        _note(headline=r["result"].isoformat(), label="Date")
        clipped = (r["years"] or r["months"]) and add_months_fn(r["start"], r["years"] * 12 + r["months"]).day != r["start"].day
        return "%s %s is %s.%s" % (_show(r["start"]), " ".join(parts) or "plus nothing", _show(r["result"]),
                                   (" Month-end rule: %s." % MONTH_END_NOTE) if clipped else "")
    r = calc_date_between(start_date=a.get("start_date"), end_date=a.get("end_date"))
    _note(headline="%d months, %d days" % (r["months"], r["days"]), label="Dates")
    way = "before" if r["before"] else "after"
    return "%s is %s and %s %s %s (whole calendar months first, then the days left); %s days between them." % (
        _show(r["end"]), _plural(r["months"], "month"), _plural(r["days"], "day"), way, _show(r["start"]),
        "{:,}".format(abs(r["total_days"])))


# ------------------------------------------------------------------ the limit action (b31 limit-sum, CRISSA_FILL_LIMIT_SUMS)
# Why: a checklist standard 'returned within 60 days' met by a clause of forty-five days was written 'shorter than the standard, does not
# meet' in 5 of 6 first drafts (the brain had every fact and turned the comparison round). This action works the comparison as a sum and
# states it in one plain sentence. The BRAIN says which kind of limit the standard sets (limit_kind); code never reads the standard's
# words, it does the arithmetic and shows both numbers. b31 limit-direction: four kinds, each named by what satisfies the standard
# (at_most: the limit or anything under it; at_least: the limit or anything over it; more_than: only a value over the limit; less_than:
# only a value under it); the older words most / least stay accepted as inputs and read as at_most / at_least.
_KINDS = {"most": "most", "max": "most", "least": "least", "min": "least",
          "at_most": "at_most", "at_least": "at_least", "more_than": "more_than", "less_than": "less_than"}
_KIND_WORDS = {"most": "at most", "least": "at least", "at_most": "at most", "at_least": "at least", "more_than": "more than", "less_than": "less than"}
_UPPER_KINDS = ("most", "at_most", "less_than")                # the standard is met by values under the limit
_STRICT_KINDS = ("more_than", "less_than")                      # a value exactly on the limit does not meet the standard


# b31 S38 / S40 (CRISSA_FILL_LIMIT_DATES): a limit_check may also relate a day to a day. The calculator states how the two days stand to each other
# (the earlier day first) and gives no verdict and no kind: the fill reads the relation against the printed standard.


def limit_dates_on(env=None) -> bool:
    """(CRISSA_FILL_LIMIT_DATES, code default 0 = as before). 1, with the limit sums on, = limit_check also takes value_date and limit_date (two days,
    no limit_kind), and the sums ask names them."""
    e = os.environ if env is None else env
    return limit_actions_on(e) and str(e.get(LIMIT_DATES_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def limit_kind_of(word) -> str:
    """The kind a limit_kind word names ('' for a word that is none): case, spaces and hyphens do not matter."""
    return _KINDS.get("_".join(str(word or "").strip().lower().replace("-", " ").split()), "")


def limit_direction(word) -> str:
    """'upper' (met by values under the limit), 'lower' (met by values over it) or '' for a word that is no kind."""
    k = limit_kind_of(word)
    if not k:
        return ""
    return "upper" if k in _UPPER_KINDS else "lower"


def limit_actions_on(env=None) -> bool:
    """(CRISSA_FILL_LIMIT_SUMS, code default 0 = as before: limit_check is not offered). 1 = the calculator offers limit_check and the sums
    ask of a job names it and shows the rows' printed standards."""
    e = os.environ if env is None else env
    return str(e.get(LIMIT_SUMS_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def sums_actions(env=None) -> tuple:
    """The actions a job's sums step may run: the calculator's own, plus the date actions and the limit action when their switches are on."""
    return ACTIONS + (DATE_ACTIONS if date_actions_on(env) else ()) + (LIMIT_ACTIONS if limit_actions_on(env) else ())


LIMIT_DATES_TOOL_TEXT = ("limit_check also compares two days: when the standard or the clause speaks of a day (a last day, a deadline, a date), give "
                         "value_date (the day the clause gives) and limit_date (the day the standard gives), each as YYYY-MM-DD from a document or from a date "
                         "sum of this job, and a label that says what each day is; the calculator states which day is earlier and by how much. "
                         "When it speaks of an amount or a length, give value, limit and limit_kind as above. One limit_check holds numbers or days.")


def _add_limit_schema(t: dict) -> None:
    f = t["function"]
    p = f["parameters"]["properties"]
    p["action"]["enum"] = list(p["action"]["enum"]) + list(LIMIT_ACTIONS)
    f["description"] = f["description"].replace("Works only for the identified User.", (
        "action=limit_check puts a value against a limit and says in one sentence whether the value is inside or outside it: value (the "
        "number a clause gives), limit (the number a standard gives), limit_kind (how the printed standard reads: at_most, at_least, more_than or "
        "less_than) and unit. Works only for the identified User."), 1)
    p["limit"] = {"type": "number", "description": "limit_check: the number the standard sets as its limit"}
    p["limit_kind"] = {"type": "string", "enum": ["at_most", "at_least", "more_than", "less_than"],
                       "description": "limit_check: what satisfies the standard. at_most = the limit or anything under it; at_least = the limit or anything over it; more_than = only a value over the limit; less_than = only a value under the limit"}
    p["unit"] = {"type": "string", "description": "limit_check (optional): the unit of value and limit when they share it, as the documents write it (days, percent)"}
    p["value_unit"] = {"type": "string", "description": "limit_check (optional): the unit the clause gives the value in, as the clause writes it"}
    p["limit_unit"] = {"type": "string", "description": "limit_check (optional): the unit the standard gives the limit in, as the standard writes it; days, Business Days, weeks, months and years are related by the calculator itself, so each figure is given in the unit its own text writes"}
    p["value"]["description"] = p["value"]["description"] + "; limit_check: the number to put against the limit"
    if limit_dates_on():
        f["description"] = f["description"].replace("Works only for the identified User.", LIMIT_DATES_TOOL_TEXT + " Works only for the identified User.", 1)
        p["value_date"] = {"type": "string", "description": "limit_check with days: the day the clause gives, from a document or from a date sum of this job, as YYYY-MM-DD"}
        p["limit_date"] = {"type": "string", "description": "limit_check with days: the day the standard gives, from a document or from a date sum of this job, as YYYY-MM-DD"}


def _unit_key(u) -> str:
    return " ".join(str(u or "").lower().split())


_QUALIFIER = re.compile(r"\s+(?:per|of|for|in|on|under|over|within)\s+.*$|\s*[(,;/].*$")


def _unit_base(u) -> str:
    """The unit itself, as the documents write it, without what qualifies it ('dollars per claim' and 'dollars' are dollars; 'percent of the
    monthly fee' and 'percent' are percent): the words before the first qualifier, lower-cased, a plural worn to its singular."""
    t = _QUALIFIER.sub("", _unit_key(u))
    return " ".join(w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in t.split())


# TIME UNITS (tool knowledge, tested): what the calculator can truly relate. A calendar unit is a span of calendar days (a month 28 to 31,
# a year 365 or 366, a week 7); a Business Day is a Monday-to-Friday day, no holiday list (as the date actions say).
_BUSINESS_WORDS = {"business", "working", "weekday"}
_CAL_SPAN = {"day": (1, 1), "week": (7, 7), "month": (28, 31), "year": (365, 366)}


def _time_unit(u):
    """('bd', 1, 1) for a Business Day unit, ('cal', lo, hi) for a calendar unit (calendar days per one unit), None for any other unit."""
    ws = _unit_base(u).replace("-", " ").split()
    if not ws or len(ws) > 3:
        return None
    if "day" in ws and set(ws) & _BUSINESS_WORDS and set(ws) <= (_BUSINESS_WORDS | {"day"}):
        return ("bd", 1, 1)
    if "day" in ws and set(ws) <= {"calendar", "day"}:
        return ("cal",) + _CAL_SPAN["day"]
    if len(ws) == 1 and ws[0] in _CAL_SPAN:
        return ("cal",) + _CAL_SPAN[ws[0]]
    return None


def _bd_max(days: int) -> int:
    return 5 * (days // 7) + min(days % 7, 5)


def _bd_min(days: int) -> int:
    return 5 * (days // 7) + max(0, days % 7 - 2)


def _span(n: float, unit):
    """The quantity n of a time unit as an interval (lo, hi) in calendar days, or None when a calendar quantity is not whole days."""
    k, lo, hi = unit
    return (n * lo, n * hi)


def _time_relate(v: float, vt, lim: float, lt, kind: str):
    """For a value and a limit in time units that differ: (basis, (v_lo, v_hi), (l_lo, l_hi), inside) in the unit both are brought to
    (Business Days when either is one, else calendar days); inside True / False when every possible length settles it, else None.
    None when the figures are not whole days of a calendar unit."""
    if vt[0] == "bd" or lt[0] == "bd":
        basis = "Business Days"
        def to_bd(n, t):
            if t[0] == "bd":
                return (n, n)
            lo, hi = _span(n, t)
            if lo != int(lo) or hi != int(hi) or lo < 0:
                return None
            return (min(_bd_min(d) for d in range(int(lo), int(hi) + 1)), max(_bd_max(d) for d in range(int(lo), int(hi) + 1)))
        a, b = to_bd(v, vt), to_bd(lim, lt)
    else:
        basis = "calendar days"
        a, b = _span(v, vt), _span(lim, lt)
    if a is None or b is None:
        return None
    if kind == "more_than":
        inside = True if a[0] > b[1] else (False if a[1] <= b[0] else None)
    elif kind == "less_than":
        inside = True if a[1] < b[0] else (False if a[0] >= b[1] else None)
    elif kind in _UPPER_KINDS:
        inside = True if a[1] <= b[0] else (False if a[0] > b[1] else None)
    else:
        inside = True if a[0] >= b[1] else (False if a[1] < b[0] else None)
    return basis, a, b, inside


def limit_units_differ(a: dict) -> bool:
    """(b31 S65) True when a limit_check's value unit and limit unit are not one unit as calc_limit reads them (unit for both, or value_unit and limit_unit;
    a qualifier set aside: 'dollars per claim' and 'dollars' are one unit). A unit left out says nothing: False."""
    a = a if isinstance(a, dict) else {}
    vu = str(a.get("value_unit") or a.get("unit") or "").strip()[:30]
    lu = str(a.get("limit_unit") or a.get("unit") or "").strip()[:30]
    return bool(vu and lu and _unit_base(vu) != _unit_base(lu))


def calc_limit(value, limit, limit_kind, unit="", value_unit="", limit_unit="") -> dict:
    """The arithmetic of limit_check. {value, limit, kind (in its canonical word: at_most, at_least, more_than, less_than, or the older most /
    least), value_unit, limit_unit, units_differ, relation, basis, gap (>= 0), side ('under' | 'over' | 'on'), inside (bool, or None when no
    inside / outside can be given)}. A value exactly on the limit is inside for at_most / at_least (and most / least) and OUTSIDE for
    more_than / less_than. The units are the brain's own words (unit for both, or value_unit and limit_unit). RELATION: 'same' = the same unit once a
    qualifier is set aside ('dollars per claim' against 'dollars'): the numbers are compared and both units are given as worded; 'time' = two
    time units the calculator can relate (days, Business Days, weeks, months, years): both are brought to one basis and the answer is given
    when every possible length settles it; 'none' = two units it cannot relate: units_differ is True and nothing is called inside or outside.
    A value or limit that is not a number, or a kind that is not most / least, is a plain stop, never a guess."""
    kind = limit_kind_of(limit_kind)
    if not kind:
        raise ValueError("limit_check needs limit_kind at_most, at_least, more_than or less_than (what satisfies the standard)")
    nums = []
    for name, v in (("value", value), ("limit", limit)):
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise ValueError("limit_check needs %s as a plain number" % name)
        nums.append(float(v))
    v, lim = nums
    vu = str(value_unit or unit or "").strip()[:30]
    lu = str(limit_unit or unit or "").strip()[:30]
    gap = round(abs(v - lim), 10)
    side = "on" if gap == 0 else ("under" if v < lim else "over")
    out = {"value": v, "limit": lim, "kind": kind, "value_unit": vu, "limit_unit": lu, "units_differ": False, "relation": "same", "basis": "",
           "gap": gap, "side": side,
           "inside": (side != "on" and (side == "under") == (kind in _UPPER_KINDS)) if kind in _STRICT_KINDS else (side == "on" or (side == "under") == (kind in _UPPER_KINDS))}
    if vu and lu and _unit_base(vu) != _unit_base(lu):
        vt, lt = _time_unit(vu), _time_unit(lu)
        rel = _time_relate(v, vt, lim, lt, kind) if (vt and lt) else None
        if rel is None:
            out.update(units_differ=True, relation="none", inside=None)
        else:
            basis, a, b, inside = rel
            out.update(relation="time", basis=basis, v_range=a, l_range=b, inside=inside)
    return out


def calc_limit_dates(first_day, second_day) -> dict:
    """The calendar side of the day form of limit_check (CRISSA_FILL_LIMIT_DATES). {earlier, later (datetime.date), side ('earlier' | 'same'), total_days
    (>= 0), months, days (whole calendar months and the days left, from the earlier day)}. It states how the two days stand to each other and nothing
    else: no kind, no verdict, no roles; the result is the same whichever way the two days are handed over."""
    a, b = _iso(first_day, "value_date"), _iso(second_day, "limit_date")
    lo, hi = (a, b) if a <= b else (b, a)
    r = calc_date_between(start_date=lo.isoformat(), end_date=hi.isoformat())
    return {"earlier": lo, "later": hi, "side": "same" if lo == hi else "earlier", "total_days": abs(r["total_days"]), "months": r["months"], "days": r["days"]}


def _run_limit_dates(a: dict) -> str:
    if any(a.get(k) not in (None, "") for k in ("value", "limit")):
        raise RuntimeError("A limit_check holds numbers (value, limit) or days (value_date, limit_date); this one holds both.")
    if a.get("limit_kind") not in (None, ""):
        raise RuntimeError("A day comparison takes two days and nothing else (value_date, limit_date); limit_kind goes with numbers (value, limit).")
    try:
        r = calc_limit_dates(a.get("value_date"), a.get("limit_date"))
    except ValueError as exc:
        raise RuntimeError(str(exc))
    lbl = str(a.get("label") or "").strip()
    if r["side"] == "same":
        way = "the same day as"
    else:
        whole = (" (%s)" % _plural(r["months"], "month")) if r["days"] == 0 and r["months"] > 0 else ""
        way = "%s%s earlier than" % (_plural(r["total_days"], "day"), whole)
    std = " ".join(str(a.get("standard") or "").split())
    tail = (' Standard as printed: "%s".' % std) if std else ""
    _note(headline="days related", label=lbl or "Days")
    return "%s%s is %s %s.%s" % ((lbl + ": ") if lbl else "", _show(r["earlier"]), way, _show(r["later"]), tail)


def _one_of(n: float, unit: str) -> str:
    """The unit as one of it when the number is 1 (its own form: a plural worn to its singular, as _unit_base reads it)."""
    if abs(n - 1) > 1e-9 or not unit:
        return unit
    m = _QUALIFIER.search(unit)
    base, rest = (unit[:m.start()], unit[m.start():]) if m else (unit, "")
    ws = base.split(" ")
    w = ws[-1]
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        ws[-1] = w[:-1]
    return " ".join(ws) + rest


def _run_limit(a: dict) -> str:
    if limit_dates_on() and (a.get("value_date") or a.get("limit_date")):
        return _run_limit_dates(a)
    try:
        r = calc_limit(a.get("value"), a.get("limit"), a.get("limit_kind"), a.get("unit"), a.get("value_unit"), a.get("limit_unit"))
    except ValueError as exc:
        raise RuntimeError(str(exc))
    n = lambda x: _fmt_num(x)  # noqa: E731
    vu = (" " + _one_of(r["value"], r["value_unit"])) if r["value_unit"] else ""
    lu = (" " + _one_of(r["limit"], r["limit_unit"])) if r["limit_unit"] else ""
    lbl = str(a.get("label") or "").strip()
    head = "%sLimit: %s %s%s. Value: %s%s. " % ((lbl + ": ") if lbl else "", _KIND_WORDS[r["kind"]], n(r["limit"]), lu, n(r["value"]), vu)
    std = " ".join(str(a.get("standard") or "").split())            # b31 row-block: the standard as the template prints it, so the kind of limit can be read against it
    tail = (' Standard as printed: "%s".' % std) if std else ""
    if r["relation"] == "none":
        _note(headline="units not related", label=lbl or "Limit")
        return head + ("The value is in %s and the limit is in %s: the calculator relates days, Business Days, weeks, months and years and "
                       "the same unit, and states no inside or outside for these two units." % (r["value_unit"], r["limit_unit"])) + tail
    if r["relation"] == "time":
        def part(num, unit_s, t):
            rng = n(t[0]) if t[0] == t[1] else "%s to %s" % (n(t[0]), n(t[1]))
            return "%s%s %s %s %s" % (n(num), unit_s, "is" if t[0] == t[1] else "holds", rng, r["basis"])
        what = "%s; %s" % (part(r["value"], vu, r["v_range"]), part(r["limit"], lu, r["l_range"]))
        if r["basis"] == "Business Days":
            what += " (Monday to Friday; %s)" % NO_HOLIDAY_NOTE
        if r["inside"] is None:
            _note(headline="not settled by the units", label=lbl or "Limit")
            return head + "%s: the lengths overlap, so the calculator gives no inside or outside." % what + tail
        _note(headline="inside the limit" if r["inside"] else "outside the limit", label=lbl or "Limit")
        return head + "%s: %s the limit." % (what, "inside" if r["inside"] else "outside") + tail
    gu = (" " + _one_of(r["gap"], r["limit_unit"])) if r["limit_unit"] else vu          # the gap is told in the limit's own unit (a qualifier on the value's unit is not the gap's)
    way = "exactly on the limit" if r["side"] == "on" else "%s%s %s the limit" % (n(r["gap"]), gu, r["side"])
    if r["side"] == "on" and r["kind"] in _STRICT_KINDS:
        way += ", and the standard asks for a value %s the limit" % ("over" if r["kind"] == "more_than" else "under")
    _note(headline="inside the limit" if r["inside"] else "outside the limit", label=lbl or "Limit")
    return head + "%s%s is %s: %s the limit." % (n(r["value"]), vu, way, "inside" if r["inside"] else "outside") + tail


SOURCE_NOTE_ENV = "CRISSA_CALC_SOURCE_NOTE"
_LIMIT_KEYS = ("threshold", "min_threshold", "max_threshold", "min_dscr", "max_ltv_pct", "min_debt_yield_pct")
_NUM_IN_TEXT = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?")
_LIMIT_WORDS = re.compile(r"minimum|maximum|covenant|not less than|not more than|at least|at most|no less|no more", re.I)


def source_note_on(env=None) -> bool:
    """(CRISSA_CALC_SOURCE_NOTE, default 1): a limit passed to calculate that no document of the open job states is said so."""
    e = os.environ if env is None else env
    return str(e.get(SOURCE_NOTE_ENV, "1")).strip().lower() not in ("0", "false", "no", "off", "")


def _nums(text: str) -> list:
    out = []
    for m in _NUM_IN_TEXT.finditer(text or ""):
        try:
            out.append((float(m.group(0).replace(",", "")), m))
        except ValueError:
            pass
    return out


def _source_note(args: dict) -> str:
    """Why: a typed example in a tool's text once became a covenant the brain said (12-18). When the open job's documents (job_facts'
    block, the 'DOCUMENTS READ' part) do not hold the limit the call was given, the result says so, and names the figure the documents
    give for the same label when they do. No open job (no document read) = no note."""
    if not source_note_on() or not isinstance(args, dict):
        return ""
    given = [(k, args.get(k)) for k in _LIMIT_KEYS if args.get(k) not in (None, "")]
    if not given:
        return ""
    try:
        from . import job_facts
        block = job_facts.block()
    except Exception:  # noqa: BLE001
        return ""
    if "DOCUMENTS READ" not in block:
        return ""
    docs = block.split("DOCUMENTS READ", 1)[1]
    found = [v for v, _m in _nums(docs)]
    label = str(args.get("label") or ("DSCR" if "min_dscr" in dict(given) else "")).strip()
    notes = []
    for k, raw in given:
        v = _coerce_num(raw)
        try:
            v = float(v)
        except (TypeError, ValueError):
            continue
        if any(abs(v - f) < 1e-9 for f in found):
            continue
        shown = _fmt_num(v)
        word = "maximum" if (k.startswith("max") or str(args.get("threshold_kind") or "").lower() == "max") else "minimum"
        note = f"the {word} {shown} was not found in the documents read in this job: check the source"
        if label:
            for ln in docs.splitlines():
                if label.lower() in ln.lower() and _LIMIT_WORDS.search(ln):
                    hit = [m.group(0) for _v, m in _nums(ln)]
                    if hit:
                        note += f" (the documents give {hit[0]} for {label})"
                        break
        notes.append(note)
    return " | NOTE: " + "; ".join(notes) if notes else ""


def _office_open() -> bool:
    try:
        from . import file_skill_call
        return bool(file_skill_call.office())
    except Exception:  # noqa: BLE001
        return True                                      # fail closed: shape only


def _log_check(kind: str, facts: str, m: str) -> None:
    """One row in logs/calc-check.jsonl (shape only while a document is open in Office)."""
    try:
        import json
        import time
        from pathlib import Path
        from .home import HOME
        row = {"event": "calc_check", "ts": round(time.time(), 1), "mode": m, "kind": kind, "facts": facts}
        if _office_open():
            row["facts"] = len(facts)
        try:                                              # the same row to the bridge's own log (the turn's record), where the bridge set one
            from . import display_call
            fn = display_call._JWLOG["fn"]
            if fn is not None:
                fn(dict(row, event="calc_check_user_figure" if kind == "user" else "calc_check_would"))
        except Exception:  # noqa: BLE001
            pass
        p = Path(HOME) / "logs" / "calc-check.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
    except Exception:  # noqa: BLE001
        pass


LAST_CHECK: dict = {}      # b31 one road: the last call's notes (calc_check_would / calc_check_user_figure), for the turn's record; take_check() empties it


def take_check() -> dict:
    d = dict(LAST_CHECK)
    LAST_CHECK.clear()
    return d


def _one_road_check(args) -> tuple:
    """b31 CRISSA_CALC_ONE_ROAD_CHECKS: (kind, text) the calculator's input checks (calc_checks) state about this call, ('', '') for none.
    Never raises. Not asked on the job's road (the job ran the same rule on its own data before it came here)."""
    try:
        from . import calc_checks
        if calc_checks.mode() == "off" or not isinstance(args, dict):
            return "", ""
        from . import tool_gate_call
        if getattr(tool_gate_call._ROAD, "job", 0):
            return "", ""
        from . import review_ledger
        snap = review_ledger.snapshot(figs=True)
        figures = [tuple(f) for e in snap["reads"] for f in e.get("figs") or []]
        io = any(e.get("io") for e in snap["reads"])
        results = [str(e.get("result") or "") for e in snap["calcs"]]
        a = _coerce_numbers(args)
        return calc_checks.road_facts(str(a.get("action") or ""), a, results, io, figures)
    except Exception:  # noqa: BLE001
        return "", ""


def run(name: str, args: dict) -> str:
    """One call. Never raises; every return path passes through cap_tool_output (D-5)."""
    LAST_DETAIL.clear()
    LAST_CHECK.clear()
    try:
        kind, facts = _one_road_check(args)
        if kind:
            from . import calc_checks
            m = calc_checks.mode()
            key = "calc_check_user_figure" if kind == "user" else "calc_check_would"
            LAST_CHECK[key] = len(facts) if _office_open() else facts      # Office with a document open: shape, never the figures
            LAST_CHECK["mode"] = m
            _log_check(kind, facts, m)
            if kind == "refuse" and m == "on":
                return cap_tool_output(facts, MAX_RESULT_CHARS)
        raw = _run_inner(name, args)
        try:
            raw += _source_note(_coerce_numbers(args) if isinstance(args, dict) else {})
        except Exception:  # noqa: BLE001
            pass
        if _detail_on() and _is_user():
            act = str((args or {}).get("action") or "").strip().lower() if isinstance(args, dict) else ""
            inputs = {}
            for k, v in (args if isinstance(args, dict) else {}).items():
                if k in ("action", "label") or v in (None, ""):
                    continue
                inputs[str(k)] = (", ".join(str(x) for x in list(v)[:24]) if isinstance(v, (list, tuple)) else str(v))[:300]
            LAST_DETAIL.update(ok=(act in ACTIONS or act in DATE_ACTIONS or act in BUSINESS_ACTIONS or act in LIMIT_ACTIONS) and "headline" in LAST_DETAIL, action=act, inputs=inputs,
                               formula=_FORMULAS.get(act, ""))
    except NumberNotRead as exc:
        raw = f"NOT DONE: {exc}; nothing was calculated"
    except Exception as exc:  # noqa: BLE001
        raw = f"calculate stopped: {exc}"
    return cap_tool_output(raw, MAX_RESULT_CHARS)
