"""b31 calculator one road (CRISSA_CALC_ONE_ROAD_CHECKS): the input checks of the fill job's sums, kept in ONE place so that every caller of
the calculator (the job, a spoken or typed turn) meets the same rule.

Moved from job_chain.py, not copied: payment_disagrees (a debt service no mortgage result gives) and inputs_without_source (an input in no
fact and no earlier result). job_chain keeps thin wrappers that read its job data and call these; its refusal words are unchanged.

The road (calculate_call.run) uses road_facts(): for a call of a turn it states FACTS only (never which answer to give):
  - an annual_debt_service argument that no mortgage result of the session gives and no figure read states;
  - a divisor written as a product of two figures that the session's reads state as a principal and a percentage rate: that product is the
    interest alone; a mortgage result's Annual Debt Service differs from it.
No word list decides anything: the test reads the figures, the calculator's own results and the operation's argument names. The one text
test, 'interest-only', is the job's own (moved with it). Ships `report`: the bridge log gets a calc_check_would row; nothing is refused. A figure the User said or typed is never refused (note_user_text)."""
from __future__ import annotations

import ast
import re

ENV = "CRISSA_CALC_ONE_ROAD_CHECKS"
PAY_RE = re.compile(r"Monthly Payment:.*?Annual Debt Service:\s*\$?([\d,]+(?:\.\d+)?)")
IO_RE = re.compile(r"interest[- ]only", re.I)


def mode(env=None) -> str:
    """'report' (default) | 'on' (1: the calculator refuses with the facts) | 'off' (0)."""
    import os
    e = os.environ if env is None else env
    v = str(e.get(ENV, "report")).strip().lower()
    if v in ("0", "false", "no", "off"):
        return "off"
    return "on" if v in ("1", "true", "yes", "on") else "report"


def payment_disagrees(got, results, io: bool, figures, style: str = "job") -> str:
    """'' = fine. got = the annual debt service a calculation takes; results = the texts of this session's calculations; io = a fact or read
    calls the loan interest-only; figures = [(value, decimals, raw)] a document states. style 'job' = the job's refusal words (unchanged);
    'facts' = the same finding as facts only. A session whose mortgage results give two payments is left alone; so is an interest-only loan."""
    try:
        from . import review_call
        gv = float(str(got).replace(",", "").replace("$", ""))
        pays = set()
        for res in results:
            m = PAY_RE.search(str(res or ""))
            if m:
                pays.add(m.group(1).replace(",", ""))
        if len(pays) > 1:
            return ""
        if len(pays) == 1:
            pay = float(next(iter(pays)))
            if abs(gv - pay) <= 0.5:
                return ""
            if style == "facts":
                return "it is not the Annual Debt Service of this session's mortgage result"
            return "annual_debt_service %s is not the Annual Debt Service the mortgage SUM gives (%s): use the mortgage SUM's figure" % (
                got, review_call._commas("%.2f" % pay))
        if io:
            return ""
        for v, dd, raw in figures:
            if abs(v - gv) <= 0.5:
                return ""
        if style == "facts":
            return "it is the Annual Debt Service of no mortgage result of this session and is stated by no figure read from the papers"
        return ("annual_debt_service %s comes from no mortgage SUM and no document states it: run mortgage first (principal, annual_rate_pct, "
                "years = the amortization period) and use its Annual Debt Service" % got)
    except Exception:  # noqa: BLE001 - never worse than no rule
        return ""


def inputs_without_source(c: dict, doc: list, calc: list) -> list:
    """The inputs of a requested calculation that are neither a figure of the documents (doc) nor of an earlier result (calc): a divisor
    or a calendar number is not a figure. [(value, decimals, raw)] lists as review_call.numbers gives."""
    try:
        from . import review_call
        args = dict(c.get("args") if isinstance(c.get("args"), dict) else {}, action=str(c.get("action") or ""))
        have = list(doc) + list(calc)
        bad = []
        for v, dd, raw in review_call.calc_inputs(args):
            if abs(v) in review_call.UNIT_CONSTANTS and float(v).is_integer():
                continue
            if not any(review_call._match(v, dd, raw, sv, sd, sr) for sv, sd, sr in have):
                bad.append(raw)
        return bad
    except Exception:  # noqa: BLE001
        return []


REFUSAL_HEAD = "NOT DONE: nothing was computed; "
USER_KEEP = 12                       # the User's own turns whose figures are kept (this conversation, newest last)
_USER: list = []


def is_refusal(text) -> bool:
    """A calculator answer that is this road's refusal: no calculation, so never noted for the judge as one."""
    return str(text or "").startswith(REFUSAL_HEAD)


def note_user_text(text) -> None:
    """The figures of a turn the identified User spoke or typed (digits as numbers, by the review's own number reader; no words)."""
    try:
        from . import review_call
        figs = [v for v, d, raw in review_call.numbers(str(text or ""))]
        _USER.append(figs)
        del _USER[:-USER_KEEP]
    except Exception:  # noqa: BLE001
        pass


def clear_user() -> None:
    _USER.clear()


def user_gave(v: float) -> bool:
    return any(abs(u - v) <= 0.5 or abs(u - v) <= 1e-9 * max(1.0, abs(v)) for fs in _USER for u in fs)


def _const(node):
    """The value of an expression made only of written numbers and + - * /, else None."""
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        v = _const(node.operand)
        return -v if v is not None else None
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
        a, b = _const(node.left), _const(node.right)
        if a is None or b is None:
            return None
        try:
            return a + b if isinstance(node.op, ast.Add) else a - b if isinstance(node.op, ast.Sub) else a * b if isinstance(node.op, ast.Mult) else a / b
        except ZeroDivisionError:
            return None
    return None


def divisors(expression: str) -> list:
    """[value] of every division's divisor that is made only of written numbers (a bare 390000, 6240000*0.0625, 6240000*6.25/100)."""
    out = []
    try:
        tree = ast.parse(str(expression or "").strip(), mode="eval")
    except Exception:  # noqa: BLE001
        return out
    for n in ast.walk(tree):
        if isinstance(n, ast.BinOp) and isinstance(n.op, (ast.Div, ast.FloorDiv)):
            v = _const(n.right)
            if v is not None and v > 0:
                out.append(v)
    return out


def product_of_read_figures(d: float, figures) -> bool:
    """THE RULE: d is not a whole number up to 1,000 and not itself a read figure, and equals (relative 1e-4) one read figure times a read percentage."""
    if float(d).is_integer() and d <= 1000:            # a whole number up to 1,000 is a count or a unit a person divides by, never a total
        return False
    if any(abs(p - d) <= 1e-4 * d for p, dd, raw in figures):     # a figure the papers state themselves
        return False
    rates = {v for v, dd, raw in figures if "%" in str(raw) and 0 < v < 100}
    for r in rates:
        for p, dd, raw in figures:
            if p > 0 and abs(p * r / 100.0 - d) <= 1e-4 * d:
                return True
    return False


def road_facts(action: str, args: dict, results, io: bool, figures) -> tuple:
    """('', '') = nothing to say; ('refuse', facts) = the papers disagree and no User figure explains it; ('user', note) = the value is
    the User's own, differs from the papers: the answer is computed and the note says so. facts / note state what the code knows, never
    which answer to give. Only a session that has read a document is judged."""
    if not figures:
        return "", ""
    a = args if isinstance(args, dict) else {}
    act = str(action or "").strip().lower()
    from . import review_call
    c = lambda v: review_call._commas("%.2f" % v).rstrip("0").rstrip(".")  # noqa: E731
    got = a.get("annual_debt_service")
    if act in ("cap_rate", "debt_sizing") and got not in (None, ""):
        why = payment_disagrees(got, results, io, figures, style="facts")
        if why:
            try:
                gv = float(str(got).replace(",", "").replace("$", ""))
            except ValueError:
                return "", ""
            if user_gave(gv):
                return "user", "the annual debt service given is %s, a figure the User gave; %s" % (c(gv), why)
            return "refuse", REFUSAL_HEAD + "the annual debt service given is %s; %s" % (c(gv), why)
    if act == "expr":
        for D in divisors(a.get("expression")):
            if not product_of_read_figures(D, figures):
                continue
            why = payment_disagrees(D, results, io, figures, style="facts")
            if why:
                if user_gave(D):
                    return "user", "the divisor given, %s, is a figure the User gave; %s" % (c(D), why)
                return "refuse", REFUSAL_HEAD + "the divisor given, %s, equals one figure read from the papers times a percentage read from the papers; %s" % (c(D), why)
    return "", ""
