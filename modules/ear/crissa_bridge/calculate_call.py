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
"""
from __future__ import annotations

import ast
import datetime
import math
import operator
import os

from .local_docs import USER_LEVELS, cap_tool_output

NAME = "calculate"
SWITCH_ENV = "CRISSA_CALCULATE_TOOL"
ACTIONS = ("expr", "cap_rate", "mortgage", "npv", "irr", "date_diff")
MAX_RESULT_CHARS = 4000
MAX_EXPR_CHARS = 500
MAX_AST_NODES = 200
MAX_ABS_EXP = 1000.0
MAX_CASHFLOWS = 600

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
            "action=mortgage computes monthly payment, annual debt service, total interest, and optional "
            "remaining balance at after_months. "
            "action=npv computes textbook t=0 NPV (cash_flows[0] at t=0, cash_flows[1:] discounted at rate_pct) "
            "and also reports PV(t=1..n). "
            "action=irr solves internal rate of return for cash_flows (cash_flows[0] at t=0). "
            "action=date_diff computes days between start_date and end_date (YYYY-MM-DD) or adds add_days. "
            "Works only for the identified User."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": list(ACTIONS)},
                "expression": {"type": "string", "description": "expr: arithmetic expression string"},
                "noi": {"type": "number", "description": "cap_rate: annual Net Operating Income"},
                "value": {"type": "number", "description": "cap_rate: property purchase price or value"},
                "cap_rate_pct": {"type": "number", "description": "cap_rate: cap rate in percent (e.g. 6.5 for 6.5%)"},
                "annual_debt_service": {"type": "number", "description": "cap_rate (optional): annual debt service for DSCR"},
                "equity_invested": {"type": "number", "description": "cap_rate (optional): equity cash invested for cash-on-cash"},
                "principal": {"type": "number", "description": "mortgage: loan amount"},
                "annual_rate_pct": {"type": "number", "description": "mortgage: annual interest rate in percent (e.g. 6.25)"},
                "years": {"type": "number", "description": "mortgage: amortization term in years (or pass months)"},
                "months": {"type": "integer", "description": "mortgage: amortization term in months (overrides years)"},
                "after_months": {"type": "integer", "description": "mortgage (optional): remaining balance after this many payments"},
                "rate_pct": {"type": "number", "description": "npv: discount rate per period in percent (e.g. 8.0)"},
                "cash_flows": {
                    "type": "array",
                    "items": {"type": "number"},
                    "description": "npv/irr: period cash flows starting at t=0 (e.g. [-40000, 8000, 9200, 10000, 12000, 14500])",
                },
                "start_date": {"type": "string", "description": "date_diff: ISO date YYYY-MM-DD"},
                "end_date": {"type": "string", "description": "date_diff: ISO date YYYY-MM-DD"},
                "add_days": {"type": "integer", "description": "date_diff: optional signed days to add to start_date"},
                "threshold": {"type": "number", "description": "Optional covenant/target number to compare the result against (e.g. 1.20 for a 1.20x minimum DSCR, or 65 for a 65% max LTV)"},
                "threshold_kind": {
                    "type": "string",
                    "enum": ["min", "max"],
                    "description": "Optional: 'min' (default, e.g. minimum DSCR) or 'max' (e.g. maximum LTV)",
                },
                "label": {"type": "string", "description": "Optional short metric name for expr threshold verdicts (e.g. 'DSCR', 'LTV')"},
            },
            "required": ["action"],
        },
    },
}
GLOSS = "calculate (exact local math, cap rate, mortgage amortization, NPV, IRR, and date math)"

_ASKER = {"level": None, "voice": False}

# WORK ON SCREEN (build 29 part P): the structured detail of the last call for the bridge's step event (see local_docs).
# Filled only while CRISSA_WORK_ON_SCREEN is on; the return string is never touched.
LAST_DETAIL: dict = {}
_FORMULAS = {
    "expr": "the expression as written, evaluated exactly",
    "cap_rate": "cap rate = NOI / value; DSCR = NOI / annual debt service",
    "mortgage": "level payment = P * r / (1 - (1 + r)^-n), r the monthly rate, n the months",
    "npv": "NPV = sum of cash flow t / (1 + rate)^t, t = 0..n",
    "irr": "the rate at which the NPV of the cash flows is zero",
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


def tools() -> list:
    return [TOOL] if on() else []


def handles(name: str) -> bool:
    return on() and str(name or "") == NAME


def note_asker(level, user_voice) -> None:
    """Called by the bridge on every turn: who is asking."""
    _ASKER["level"], _ASKER["voice"] = level, bool(user_voice)


def _is_user() -> bool:
    return _ASKER["level"] in USER_LEVELS and bool(_ASKER["voice"])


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

    out = {"solved": solved, "noi": noi, "value": value, "cap_rate_pct": cap_rate_pct}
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
                  months: int | None = None, after_months: int | None = None) -> dict:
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

    r = (rate_yr / 100.0) / 12.0
    if r == 0.0:
        pmt = p / n
    else:
        f = math.pow(1.0 + r, n)
        pmt = p * (r * f) / (f - 1.0)
    total_paid = pmt * n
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
    if after_months is not None:
        k = int(after_months)
        if k < 0 or k > n:
            raise ValueError(f"after_months must be between 0 and {n}")
        if r == 0.0:
            bal = p * (1.0 - k / n)
        else:
            fn = math.pow(1.0 + r, n)
            fk = math.pow(1.0 + r, k)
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


def _fmt_num(x: float) -> str:
    if abs(x - round(x)) < 1e-9 and abs(x) < 1e15:
        return f"{int(round(x)):,}"
    return f"{x:,.6f}".rstrip("0").rstrip(".")


def _threshold_verdict(*a, **kw) -> str:
    v = _threshold_verdict_inner(*a, **kw)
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
        kind = "min"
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


def _run_inner(name: str, args: dict) -> str:
    if not _is_user():
        return "calculate works only for the person who is identified here; nothing was calculated."
    a = args if isinstance(args, dict) else {}
    act = str(a.get("action") or "").strip().lower()
    if act not in ACTIONS:
        return "calculate: action must be expr, cap_rate, mortgage, npv, irr, or date_diff."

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
        )
        _note(headline="$%s a month" % f"{r['monthly_payment']:,.2f}", label="Mortgage payment")
        parts = [
            f"Monthly Payment: ${r['monthly_payment']:,.2f}",
            f"Annual Debt Service: ${r['annual_debt_service']:,.2f}",
            f"Total Paid ({r['months']} mo): ${r['total_paid']:,.2f}",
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


def run(name: str, args: dict) -> str:
    """One call. Never raises; every return path passes through cap_tool_output (D-5)."""
    LAST_DETAIL.clear()
    try:
        raw = _run_inner(name, args)
        if _detail_on() and _is_user():
            act = str((args or {}).get("action") or "").strip().lower() if isinstance(args, dict) else ""
            inputs = {}
            for k, v in (args if isinstance(args, dict) else {}).items():
                if k in ("action", "label") or v in (None, ""):
                    continue
                inputs[str(k)] = (", ".join(str(x) for x in list(v)[:24]) if isinstance(v, (list, tuple)) else str(v))[:300]
            LAST_DETAIL.update(ok=act in ACTIONS and "headline" in LAST_DETAIL, action=act, inputs=inputs,
                               formula=_FORMULAS.get(act, ""))
    except Exception as exc:  # noqa: BLE001
        raw = f"calculate stopped: {exc}"
    return cap_tool_output(raw, MAX_RESULT_CHARS)
