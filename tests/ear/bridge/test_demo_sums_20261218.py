"""b30 12-18 (demo-ready, sumsure): the sums step of the document job, from the LIVE record of the 22:00 take (invented deal; the record is
fixtures/sums_live_20261218.json). Cause: a field counts as stated by a sum only by the sum's RESULT; when a round came back with no
calculation while derived fields were still uncovered the step stopped, so debt service, DSCR and cash-on-cash read Not stated and the
memo's cap rate beat the job's own. Fake brain, no port."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_review_loop_20261214 as RL  # noqa: E402
from test_job_chain_20261216 import jc  # noqa: E402,F401  (the fixture)
from crissa_bridge import helpers_call, job_chain, review_call  # noqa: E402

LIVE = json.loads((Path(__file__).parent / "fixtures" / "sums_live_20261218.json").read_text())
LABELS = [("property_name", "Property Name"), ("purchase_price", "Asking / Purchase Price"), ("loan_amount", "Loan Amount"),
          ("t12_noi", "Actual T-12 NOI"), ("annual_debt_service", "Annual Debt Service"), ("dscr_t12", "T-12 DSCR"),
          ("cash_on_cash_t12", "T-12 Cash-on-Cash Return"), ("going_in_cap_rate_t12", "Going-In Cap Rate (T-12)"),
          ("key_risks_and_open_questions", "Key Risks and Open Questions")]
ROUND1 = [{"label": "Equity invested (purchase price minus loan amount)", "action": "expr", "args": {"expression": "9600000 - 6240000"}},
          {"label": "Annual debt service, DSCR, and cash-on-cash return (T-12)", "action": "cap_rate", "args": {"noi": 552800, "value": 9600000}}]
MORTGAGE = {"label": "Annual debt service", "action": "mortgage", "args": {"principal": 6240000, "annual_rate_pct": 6.25, "years": 30}}
FULL = {"label": "Cap rate, DSCR and cash-on-cash", "action": "cap_rate",
        "args": {"noi": 552800, "value": 9600000, "annual_debt_service": 461049.04, "equity_invested": 3360000}}


def _side(h, sums):
    (h / "jobs").mkdir(exist_ok=True)
    job_chain._store("job-9", {"docs": LIVE["docs"], "sums": list(sums), "values": {}})


def _template(h):
    RL._xlsx(h / "documents" / "uw.xlsx", {"Out": [[lab, "{{%s}}" % name] for name, lab in LABELS]})


def _job():
    return {"id": "job-9", "args": {"jobs": [], "template": "uw.xlsx", "output_name": "uw"}}


def _brain(rounds, script):
    def ask(messages, *, timeout, max_tokens):
        rounds.append(messages[1]["content"])
        n = len(rounds)
        return json.dumps({"calcs": script[n - 1] if n <= len(script) else []})
    return ask


def test_a_label_never_covers_a_field_only_a_result_does(jc):
    _template(jc)
    labels = job_chain.field_labels("uw.xlsx")
    d = {"docs": [], "sums": [LIVE["sums"][1]]}                       # label bundles three fields; the RESULT is a cap rate only
    miss = job_chain.uncovered_fields([n for n, _ in LABELS], labels, d)
    assert {"annual_debt_service", "dscr_t12", "cash_on_cash_t12"} <= set(miss) and "going_in_cap_rate_t12" not in miss
    d2 = {"docs": [{"facts": [], "calcs": [{"label": "DSCR and debt service", "result": "Result: 1.2"}]}], "sums": []}   # a helper's calc label is no result
    assert "dscr_t12" in job_chain.uncovered_fields(["dscr_t12"], labels, d2)


def test_a_round_with_no_calculation_does_not_end_the_step_while_derived_fields_are_uncovered(jc, monkeypatch):
    _template(jc)
    _side(jc, [])
    rounds = []
    monkeypatch.setattr(helpers_call, "ask_brain", _brain(rounds, [ROUND1, [], [MORTGAGE], [FULL]]))   # the live fault: round 2 says nothing
    r = job_chain.step_sums(_job())
    assert len(rounds) == 4, len(rounds)
    assert "annual_debt_service" in rounds[2] and "dscr_t12" in rounds[2] and "ONE calculation" in rounds[2]
    side = json.loads((jc / "jobs" / "job-9.chain.json").read_text())
    assert not job_chain.uncovered_fields([n for n, _ in LABELS if n != "key_risks_and_open_questions"], job_chain.field_labels("uw.xlsx"), side)
    assert "0 not run" in r["result"], r


def test_what_no_round_covers_is_reported_in_the_result_line(jc, monkeypatch):
    _template(jc)
    _side(jc, [])
    rounds = []
    monkeypatch.setattr(helpers_call, "ask_brain", _brain(rounds, [ROUND1]))
    r = job_chain.step_sums(_job())
    assert len(rounds) == job_chain.MAX_SUM_ROUNDS
    assert "not run: " in r["result"] and "dscr_t12" in r["result"] and "annual_debt_service" in r["result"], r
    assert "going_in_cap_rate_t12" not in r["result"]


def test_a_text_field_does_not_keep_the_step_asking(jc, monkeypatch):
    _template(jc)
    _side(jc, LIVE["sums"] + [{"label": "x", "result": "Monthly Payment: $38,420.75 | Annual Debt Service: $461,049.04"},
                              {"label": "y", "result": "Cap Rate: 5.7583% | NOI: $552,800.00 | Value: $9,600,000.00 | Annual Debt Service: $461,049.04 | DSCR: 1.199x | Cash-on-Cash: 1.2% (on $3,360,000.00 equity)"}])
    rounds = []
    monkeypatch.setattr(helpers_call, "ask_brain", _brain(rounds, []))
    r = job_chain.step_sums(_job())
    assert len(rounds) == 1 and "not run" in r["result"] and "key_risks" not in r["result"]


def _fill_brain(values):
    def ask(messages, *, timeout, max_tokens):
        return json.dumps({"values": values})
    return ask


def test_the_jobs_own_calculation_outranks_a_documents_claim_of_the_same_figure(jc, monkeypatch):
    _template(jc)
    (jc / "jobs").mkdir(exist_ok=True)
    full = LIVE["sums"] + [{"label": "debt", "result": "Monthly Payment: $38,420.75 | Annual Debt Service: $461,049.04"}]
    job_chain._store("job-9", {"docs": LIVE["docs"], "sums": full, "values": {}})
    vals = {n: "Not stated" for n, _ in LABELS}
    vals.update(property_name="Pacific Palms Courtyard Apartments", going_in_cap_rate_t12="5.97%", key_risks_and_open_questions="Roof warranty is not provided.")
    monkeypatch.setattr(helpers_call, "ask_brain", _fill_brain(vals))
    job_chain.step_fill(_job())
    side = json.loads((jc / "jobs" / "job-9.chain.json").read_text())
    v = side["values"]
    assert v["going_in_cap_rate_t12"] == "5.7583%", v
    assert v["annual_debt_service"] == "$461,049.04", v                 # the brain wrote Not stated; a sum of the job states it
    assert "5.97%" in v["key_risks_and_open_questions"] and "5.7583%" in v["key_risks_and_open_questions"]
    assert {o["field"]: o["was"] for o in side["overrides"]}["going_in_cap_rate_t12"] == "5.97%"
    assert v["dscr_t12"] == "Not stated"                               # no sum names it: still not stated


def test_a_document_figure_is_kept_where_no_sum_of_the_job_states_the_field(jc, monkeypatch):
    _template(jc)
    vals = {n: "Not stated" for n, _ in LABELS}
    (jc / "jobs").mkdir(exist_ok=True)
    _side(jc, [])
    vals.update(going_in_cap_rate_t12="5.97%", loan_amount="$6,240,000")
    monkeypatch.setattr(helpers_call, "ask_brain", _fill_brain(vals))
    job_chain.step_fill(_job())                                          # the side file has the helpers' docs and no sums
    v = json.loads((jc / "jobs" / "job-9.chain.json").read_text())["values"] if (jc / "jobs" / "job-9.chain.json").exists() else {}
    assert not v or v.get("going_in_cap_rate_t12") == "5.97%"


def test_the_check_reason_carries_the_calculations_real_inputs(jc, monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_BULK_TO_JOB", "0")
    monkeypatch.setenv("CRISSA_JUDGE_BACKGROUND", "0")
    RL._tmpl(jc)
    RL._job(jc, dict(RL.GOOD, cap="6.9%"))
    out = RL._bridge("review_deliverable", {"deliverable": "summary-DRAFT.xlsx"})
    assert "calculation 1 (Cap rate: 1,040,000 / 16,000,000) gives 6.5000%" in out, out
    rec = json.loads((jc / "outputs" / "summary-DRAFT.review.json").read_text())
    spoken = review_call.spoken_first(rec["last_reasons"], "summary-DRAFT.xlsx")
    assert "1,040,000 / 16,000,000" in spoken and len(spoken) <= 380, spoken


def test_input_text_per_action():
    t = review_call.calc_inputs_text
    assert t({"action": "cap_rate", "noi": 552800, "value": 9600000}) == "552,800 / 9,600,000"
    assert t({"action": "expr", "expression": "552800 / 461049.04"}) == "552,800 / 461,049.04"
    m = t({"action": "mortgage", "principal": 6240000, "annual_rate_pct": 6.25, "years": 30})
    assert "6,240,000" in m and "6.25" in m and "30" in m
    assert "equity_invested 3,360,000" in t({"action": "cap_rate", "noi": 1, "value": 2, "equity_invested": 3360000})
