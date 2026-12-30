"""b31 12-27: the calculator's ONE road (CRISSA_CALC_ONE_ROAD_CHECKS). The fill job's debt-service input check lives in calc_checks; a
spoken or typed turn's call meets it too. Replays sp2-palms-5 turn 1 (rehearsal 12-27): the brain handed the calculator loan x rate (the
interest alone) as the divisor and said 1.42x; the true figure is 1.199x."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "modules" / "ear") not in sys.path:
    sys.path.insert(0, str(ROOT / "modules" / "ear"))

from crissa_bridge import calc_checks, calculate_call as C, display_call, helpers_call, job_chain, office_clean, review_ledger, tool_gate_call  # noqa: E402

TERM_SHEET = """[Source: 03_loan_term_sheet_pacific_palms_invented.pdf (pdf) | pages=1]
Proposed Senior Acquisition Loan Terms:
- Purchase Price Basis:     $9,600,000
- Loan Amount:            $6,240,000 (65.0% Loan-to-Value / LTV)
- Interest Rate:        6.25% fixed
- Amortization Schedule: 30 years (360 monthly payments)
- Minimum DSCR Covenant: 1.20x trailing-12-month actual NOI
"""
# the two calls of the record (report.jsonl, turn 1), as the brain made them
WRONG = {"action": "expr", "expression": "552800 / (6240000*0.0625)", "label": "DSCR on actual T-12 NOI", "threshold": 1.2}
MORTGAGE = {"action": "mortgage", "principal": 6240000, "annual_rate_pct": 6.25, "years": 30}
RIGHT = {"action": "expr", "expression": "552800 / 461049.04", "label": "DSCR on actual T-12 NOI", "threshold": 1.2}
FACTS = ("the divisor given, 390,000, equals one figure read from the papers times a percentage read from the papers; "
         "it is the Annual Debt Service of no mortgage result of this session and is stated by no figure read from the papers")
EXPECT_FACTS = "NOT DONE: nothing was computed; " + FACTS
TERM_PATH = "Projects/Pacific Palms/03_loan_term_sheet_pacific_palms_invented.pdf"


@pytest.fixture(autouse=True)
def _session(monkeypatch, tmp_path):
    from crissa_bridge import home
    monkeypatch.setattr(home, "HOME", tmp_path)
    review_ledger.clear()
    calc_checks.clear_user()
    C.note_asker("bau", True)
    C.LAST_CHECK.clear()
    review_ledger.note_read({"path": TERM_PATH}, TERM_SHEET)
    yield
    review_ledger.clear()
    calc_checks.clear_user()
    C.note_asker("guest", False)


def _mode(monkeypatch, v):
    if v is None:
        monkeypatch.delenv(calc_checks.ENV, raising=False)
    else:
        monkeypatch.setenv(calc_checks.ENV, v)


def test_report_notes_the_facts_and_the_answer_is_unchanged(monkeypatch, tmp_path):
    _mode(monkeypatch, None)                                   # the shipped value
    out = C.run(C.NAME, dict(WRONG))
    assert "1.417" in out and "ABOVE" in out                    # today's answer, untouched
    would = C.take_check().get("calc_check_would", "")
    assert would == EXPECT_FACTS
    rows = (tmp_path / "logs" / "calc-check.jsonl").read_text().splitlines()
    assert json.loads(rows[0])["mode"] == "report"


def test_on_refuses_with_facts_and_returns_no_ratio(monkeypatch):
    _mode(monkeypatch, "1")
    out = C.run(C.NAME, dict(WRONG))
    assert out == EXPECT_FACTS                                   # the exact text the brain reads
    assert "1.417" not in out and "Result:" not in out and "ABOVE" not in out
    low = out.lower()
    for w in ("use ", "run ", "needs", "should", "mortgage first", "principal and interest", "rate"):
        assert w not in low, w                                  # facts only: never which answer to give, no claim the code cannot know


def test_off_is_today_exactly(monkeypatch):
    _mode(monkeypatch, "0")
    out = C.run(C.NAME, dict(WRONG))
    assert "1.417" in out and C.take_check() == {}


@pytest.mark.parametrize("v", [None, "1", "0"])
def test_the_true_debt_service_passes_at_every_value(monkeypatch, v):
    _mode(monkeypatch, v)
    mort = C.run(C.NAME, dict(MORTGAGE))
    review_ledger.note_calc(dict(MORTGAGE), mort)
    assert "461,049.04" in mort
    out = C.run(C.NAME, dict(RIGHT))
    assert "1.199" in out and "BELOW" in out and not out.startswith("NOT DONE")
    ok = C.run(C.NAME, {"action": "cap_rate", "noi": 552800, "value": 9600000, "annual_debt_service": 461049.04})
    assert "DSCR" in ok and not ok.startswith("NOT DONE")
    assert C.take_check() == {}


def test_after_the_mortgage_result_the_interest_alone_is_still_refused(monkeypatch):
    _mode(monkeypatch, "1")
    review_ledger.note_calc(dict(MORTGAGE), C.run(C.NAME, dict(MORTGAGE)))
    out = C.run(C.NAME, dict(WRONG))
    assert out.startswith("NOT DONE: nothing was computed; ") and out.endswith("it is not the Annual Debt Service of this session's mortgage result")
    assert "461,049.04" not in out                              # no figure to pass


def test_cap_rate_with_a_made_up_debt_service_is_refused_at_1(monkeypatch):
    _mode(monkeypatch, "1")
    out = C.run(C.NAME, {"action": "cap_rate", "noi": 552800, "value": 9600000, "annual_debt_service": 454320})
    assert out == ("NOT DONE: nothing was computed; the annual debt service given is 454,320; it is the Annual Debt Service of no mortgage result "
                   "of this session and is stated by no figure read from the papers")


def test_no_documents_read_no_judgement(monkeypatch):
    _mode(monkeypatch, "1")
    review_ledger.clear()
    out = C.run(C.NAME, dict(WRONG))
    assert "1.417" in out                                      # a figure the person said aloud has no read to be tested against


def test_ordinary_division_by_a_product_is_not_touched(monkeypatch):
    _mode(monkeypatch, "1")
    assert "Result:" in C.run(C.NAME, {"action": "expr", "expression": "552800 / (21600*0.5)"})
    assert "Result:" in C.run(C.NAME, {"action": "expr", "expression": "552800 / 9600000"})


def test_interest_only_loan_is_left_alone(monkeypatch):
    _mode(monkeypatch, "1")
    review_ledger.clear()
    review_ledger.note_read({"path": TERM_PATH}, TERM_SHEET + "- Payments: interest-only for the term\n")
    assert "Result:" in C.run(C.NAME, dict(WRONG))


def test_job_real_road_is_not_asked_and_writes_no_row(monkeypatch, tmp_path):
    """F1: helpers_call._run_calc (the job's and the helpers' own call path) at 1: the calculator's answer is today's, no row, no note."""
    _mode(monkeypatch, "1")
    monkeypatch.setattr(tool_gate_call, "decide_call", lambda *a, **k: None)
    r = helpers_call._run_calc({"action": "expr", "args": {"expression": WRONG["expression"], "label": "x"}})
    assert "1.417" in r["result"] and not r["result"].startswith("NOT DONE")
    assert C.take_check() == {} and not (tmp_path / "logs" / "calc-check.jsonl").exists()


def test_refusal_is_not_noted_as_a_calculation(monkeypatch):
    """F4"""
    _mode(monkeypatch, "1")
    out = C.run(C.NAME, dict(WRONG))
    n = len(review_ledger.snapshot()["calcs"])
    review_ledger.note_calc(dict(WRONG), out)
    assert len(review_ledger.snapshot()["calcs"]) == n
    review_ledger.note_calc(dict(RIGHT), "Result: 1.199")
    assert len(review_ledger.snapshot()["calcs"]) == n + 1


def test_turn_record_gets_the_note_through_display_call(monkeypatch):
    """F2: the note reaches the bridge's log through display_call's own calculate road."""
    _mode(monkeypatch, None)
    monkeypatch.setenv(C.SWITCH_ENV, "1")
    rows = []
    display_call.set_job_work_log(rows.append)
    try:
        calls = display_call.Calls()
        calls.fold([{"index": 0, "id": "c1", "function": {"name": "calculate", "arguments": json.dumps(WRONG)}}])
        out = display_call.run(calls, "")
    finally:
        display_call.set_job_work_log(None)
    assert "1.417" in out[0]["result"]
    assert rows and rows[0]["event"] == "calc_check_would" and rows[0]["facts"] == EXPECT_FACTS


def test_office_note_is_shape_and_the_close_clears_it(monkeypatch):
    """F3"""
    _mode(monkeypatch, None)
    from crissa_bridge import file_skill_call
    monkeypatch.setattr(file_skill_call, "office", lambda *a, **k: True)
    C.run(C.NAME, dict(WRONG))
    assert C.LAST_CHECK["calc_check_would"] == len(EXPECT_FACTS)              # a length, never the figures
    assert "390" not in json.dumps(C.LAST_CHECK)
    calc_checks.note_user_text("390,000")
    done = office_clean.clear_holders()
    assert C.LAST_CHECK == {} and not calc_checks._USER
    assert not any("figs" in e for e in review_ledger.snapshot()["reads"])
    assert "calculator check note" in done


def test_the_users_own_figure_wins_and_is_noted(monkeypatch):
    """F6: a figure the User said or typed (this turn or earlier) is computed; the note says it differs from the papers."""
    _mode(monkeypatch, "1")
    tool_gate_call.note_turn({"level": "bau", "user_voice": True}, "Use 390,000 as the debt service please")      # the hook, digits compared as numbers
    out = C.run(C.NAME, dict(WRONG))
    assert "1.417" in out and not out.startswith("NOT DONE")
    note = C.take_check()
    assert note["calc_check_user_figure"].startswith("the divisor given, 390,000, is a figure the User gave; it is the Annual Debt Service of no mortgage")
    ok = C.run(C.NAME, {"action": "cap_rate", "noi": 552800, "value": 9600000, "annual_debt_service": 390000})
    assert "DSCR" in ok and not ok.startswith("NOT DONE")
    other = C.run(C.NAME, {"action": "cap_rate", "noi": 552800, "value": 9600000, "annual_debt_service": 454320})
    assert other.startswith("NOT DONE: nothing was computed;")           # the brain's own made-up figure is still refused


def test_a_figure_only_the_brain_made_is_refused_though_the_user_spoke_others(monkeypatch):
    _mode(monkeypatch, "1")
    calc_checks.note_user_text("What is the coverage on 552,800 of income?")
    assert C.run(C.NAME, dict(WRONG)).startswith("NOT DONE: nothing was computed;")


def test_divisor_already_multiplied_out_is_caught(monkeypatch):
    """The divisor written as the one number 390000 (the likeliest form) equals a read figure times a read percentage: caught like the product."""
    _mode(monkeypatch, "1")
    out = C.run(C.NAME, {"action": "expr", "expression": "552800 / 390000", "label": "x"})
    assert out == EXPECT_FACTS
    assert C.run(C.NAME, {"action": "expr", "expression": "552800 / (6240000*6.25/100)"}) == EXPECT_FACTS
    assert "Result:" in C.run(C.NAME, {"action": "expr", "expression": "552800 / 391000"})      # a different number is not guessed at (known miss: a rounded product)


# ---- the job path is unchanged: the moved function is the one it calls ----
def _d(sums=(), facts=()):
    return {"sums": [{"result": r} for r in sums], "docs": [{"facts": list(facts), "calcs": []}]}


def test_job_wrapper_calls_the_moved_function(monkeypatch):
    seen = []
    real = calc_checks.payment_disagrees
    monkeypatch.setattr(calc_checks, "payment_disagrees", lambda *a, **k: (seen.append(a) or real(*a, **k)))
    bad = {"action": "cap_rate", "args": {"noi": 1, "value": 2, "annual_debt_service": 390000}}
    why = job_chain._payment_disagrees(bad, _d())
    assert seen and "run mortgage first" in why and "comes from no mortgage SUM" in why        # the job's words, byte for byte
    pay = "Monthly Payment: $38,420.75 | Annual Debt Service: $461,049.04"
    assert "(461,049.04)" in job_chain._payment_disagrees(bad, _d(sums=[pay]))
    assert job_chain._payment_disagrees({"action": "cap_rate", "args": {"annual_debt_service": 461049.04}}, _d(sums=[pay])) == ""


def test_job_inputs_check_calls_the_moved_function(monkeypatch):
    seen = []
    real = calc_checks.inputs_without_source
    monkeypatch.setattr(calc_checks, "inputs_without_source", lambda *a, **k: (seen.append(a) or real(*a, **k)))
    d = _d(facts=[{"fact": "NOI", "figure": "$552,800", "quote": ""}])
    bad = job_chain._inputs_without_source({"action": "cap_rate", "args": {"noi": 552800, "value": 454320}}, d)
    assert seen and bad                                        # 454320 is in no fact and no SUM


def test_hook_in_note_turn_user_counts_guest_does_not(monkeypatch):
    _mode(monkeypatch, "1")
    tool_gate_call.note_turn({"level": "guest", "user_voice": False}, "390,000")
    assert C.run(C.NAME, dict(WRONG)).startswith("NOT DONE: nothing was computed;")
    tool_gate_call.note_turn({"level": "bau", "user_voice": False}, "390,000")             # no voice proof: not the User's
    assert C.run(C.NAME, dict(WRONG)).startswith("NOT DONE")
    tool_gate_call.note_turn({"level": "bau", "user_voice": True}, "use 390,000 as debt service")
    assert "1.417" in C.run(C.NAME, dict(WRONG)) and "calc_check_user_figure" in C.take_check()


@pytest.mark.parametrize("div", ["2", "4", "12", "100", "365", "1000", "360"])
def test_unit_divisors_are_never_a_product_of_read_figures(monkeypatch, div):
    """THE RULE: a divisor that is a whole number up to 1,000, or is itself a read figure, is never 'a product of read figures'."""
    _mode(monkeypatch, "1")
    review_ledger.note_read({"path": TERM_PATH + "2"}, TERM_SHEET + "- Occupancy: 95.0%\n- Expense ratio: 40%\n- Reserve: 2%\n- Cap: 5.5%\n")
    out = C.run(C.NAME, {"action": "expr", "expression": "552800 / " + div})
    assert "Result:" in out and not out.startswith("NOT DONE")


def test_a_true_interest_only_product_is_refused_unless_the_user_gave_it(monkeypatch):
    _mode(monkeypatch, "1")
    assert C.run(C.NAME, dict(WRONG)) == EXPECT_FACTS
    tool_gate_call.note_turn({"level": "bau", "user_voice": True}, "390,000")
    assert "1.417" in C.run(C.NAME, dict(WRONG))
