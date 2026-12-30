"""25 Dec (build 31, wave 11, S7 limit-clean): the four faults of the limit work seen in arm B of the back-to-back A/B r35, cured at their causes.

(1) A sum overwrote a whole finding with a bare number (Harborview, 2 of 12 runs with the limit switches on): job_chain.prefer_calculations chose
    its fields with a word list (service, payment, cap ...), so the table rows 'Liability cap', 'Payment terms', 'Service levels' counted as
    calculated fields. Now: a field of a table row (the template's own structure) is never one, and a field that holds prose is not a figure cell.
(2) The calculator's refusal was an order ('say which the clause means before calling this') and was copied into a finding: now facts only;
    days, Business Days, weeks, months and years are related by the calculator; a qualifier on a unit is not a different unit.
(3) A limit sum on a thing that is not a quantity: a limit sum is made only for a limit the row's own standard prints and a value the documents state.
(4) An invented conversion ('10 calendar days = 7.142857 Business Days'): the road for it exists now, the sums text says so.
(5) _sums_past_cap: the SUM lines stand past the facts cap when the date sums are on as well.
Values below are copied from the stored r35 records (invented matters); no test reads those folders."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_job_chain_20261216 as JC  # noqa: E402
import test_law_quote_20261224 as LQ  # noqa: E402
import test_limit_sum_20261224 as LS  # noqa: E402
import test_review_loop_20261214 as RL  # noqa: E402
from test_job_chain_20261216 import jc  # noqa: E402,F401  (the fixture)
from crissa_bridge import calculate_call as C, helpers_call, job_chain, local_docs, review_call, review_limits, template_fill  # noqa: E402

LIAB = {"label": "Liability cap: 3 months as drafted vs standard of no less than 12 months",
        "result": "Liability cap: 3 months as drafted vs standard of no less than 12 months: Limit: at least 12 months. Value: 3 months. 3 months is 9 months under the limit: outside the limit. Standard as printed: \"Cap of no less than 12 months of fees paid or payable (and no less than the cap the client was promised)\"."}
PAY = {"label": "Payment terms: 30 days in clause 6.2 vs standard of Net 45 or longer",
       "result": "Payment terms: 30 days in clause 6.2 vs standard of Net 45 or longer: Limit: at least 45 days. Value: 30 days. 30 days is 15 days under the limit: outside the limit. Standard as printed: \"One consistent term, Net 45 or longer; no conflict between clauses and schedules\"."}
SLA = {"label": "Service levels: 99.9 percent vs standard of at least 99.5 percent",
       "result": "Service levels: 99.9 percent vs standard of at least 99.5 percent: Limit: at least 99.5 percent. Value: 99.9 percent. 99.9 percent is 0.4 percent over the limit: inside the limit. Standard as printed: \"Availability of at least 99.5 percent, with service credits\"."}
LAW_FIELDS = ["clause_3", "finding_3", "note_3", "clause_6", "finding_6", "note_6", "clause_11", "finding_11", "note_11"]
LAW_LABELS = {"clause_3": "Liability cap: Clause reference", "finding_3": "Liability cap: Finding", "note_3": "Liability cap: Note",
              "clause_6": "Payment terms: Clause reference", "finding_6": "Payment terms: Finding", "note_6": "Payment terms: Note",
              "clause_11": "Service levels: Clause reference", "finding_11": "Service levels: Finding", "note_11": "Service levels: Note"}
LAW_VALUES = {"clause_3": "12.1", "finding_3": "Clause 12.1 caps the Vendor's total aggregate liability at the Fees paid in the three (3) months before the claim.",
              "note_3": "Not stated", "clause_6": "6.2", "finding_6": "Clause 6.2 states each invoice is payable within thirty (30) days of the invoice date (Net 30).",
              "note_6": "Not stated", "clause_11": "4.1", "finding_11": "Clause 4.1 requires the Vendor to make the hosted software available at least 99.9 percent of the time.",
              "note_11": "Not stated"}


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("CRISSA_CALCULATE_TOOL", "1")
    for k in ("CRISSA_FILL_LIMIT_SUMS", "CRISSA_REVIEW_LIMIT_CALL", "CRISSA_FILL_DATE_SUMS", "CRISSA_REVIEW_DATE", "CRISSA_FILL_CALC_BY_STRUCTURE"):
        monkeypatch.delenv(k, raising=False)
    for m in (C, local_docs, template_fill, review_call):
        m.note_asker("bau", True)


# ------------------------------------------------------------------ (1) a sum never overwrites a table row's cell
def test_the_table_rows_cells_of_the_stored_harborview_run_take_no_sum_override():
    """The 9 overrides of r35B3-law-2 job-1 (finding, clause and note cells of three rows) do not happen: the cells are a table row's."""
    values = dict(LAW_VALUES)
    d = {"sums": [dict(LIAB), dict(PAY), dict(SLA)]}
    tables = set(LAW_FIELDS)
    assert job_chain.prefer_calculations(values, LAW_FIELDS, LAW_LABELS, d, tables) == []
    assert values == LAW_VALUES


def test_a_real_checklist_template_names_its_finding_clause_and_note_cells_as_table_fields(jc):
    LQ._issues(jc)
    tf = job_chain.table_fields("issues.xlsx", None)
    fields = job_chain._placeholders("issues.xlsx", None)
    assert fields and set(fields) <= tf, sorted(set(fields) - tf)


def test_the_finance_override_that_happened_still_happens_and_a_prose_field_is_left_alone():
    """morning-c3: annual_debt_service held 390,000 (a figure cell), the mortgage SUM names 461,049.04: the sum's value is written."""
    d = {"sums": [{"label": "Annual Debt Service (mortgage payment x 12)",
                   "result": "Monthly Payment: $38,420.75 | Annual Debt Service: $461,049.04 | Total Paid (360 mo): $13,831,471.19"}]}
    values = {"annual_debt_service": "390,000", "key_risks_and_open_questions": "Debt service is stated as 390,000 in one document."}
    labels = {"annual_debt_service": "Annual Debt Service", "key_risks_and_open_questions": "Key risks and open questions"}
    ch = job_chain.prefer_calculations(values, list(values), labels, d, set())
    assert [(c["field"], c["was"], c["now"]) for c in ch] == [("annual_debt_service", "390,000", "$461,049.04")]
    assert values["annual_debt_service"] == "$461,049.04"


def test_the_stored_finance_values_with_the_calculators_figures_change_nothing():
    d = {"sums": [{"label": "Cap", "result": "Cap Rate: 5.7583% | NOI: $552,800.00 | Value: $9,600,000.00 | Annual Debt Service: $461,049.04 | DSCR: 1.199x"}]}
    values = {"annual_debt_service": "$461,049.04", "dscr_t12": "1.199x", "going_in_cap_rate_t12": "5.7583%", "t12_noi": "$552,800", "purchase_price": "$9,600,000",
              "rent_discrepancy_summary": "The OM states $831,000 against $792,000 in the rent roll."}
    labels = {"annual_debt_service": "Annual Debt Service", "dscr_t12": "DSCR (T-12)", "going_in_cap_rate_t12": "Going-In Cap Rate (T-12)", "t12_noi": "Actual T-12 NOI",
              "purchase_price": "Asking / Purchase Price", "rent_discrepancy_summary": "Rent / Occupancy Discrepancy"}
    assert job_chain.prefer_calculations(values, list(values), labels, d, set()) == []


@pytest.mark.parametrize("on", ["0", "1"])
def test_guard_a_is_on_at_both_values_of_the_switch(monkeypatch, on):
    monkeypatch.setenv("CRISSA_FILL_CALC_BY_STRUCTURE", on)
    values = dict(LAW_VALUES)
    d = {"sums": [dict(LIAB), dict(PAY), dict(SLA)]}
    assert job_chain.prefer_calculations(values, LAW_FIELDS, LAW_LABELS, d, set(LAW_FIELDS)) == [] and values == LAW_VALUES


@pytest.mark.parametrize("on", ["0", "1"])
def test_the_finance_override_of_the_stored_run_happens_at_both_values(monkeypatch, on):
    monkeypatch.setenv("CRISSA_FILL_CALC_BY_STRUCTURE", on)
    d = {"sums": [{"label": "Annual Debt Service", "result": "Monthly Payment: $38,420.75 | Annual Debt Service: $461,049.04"}]}
    values = {"annual_debt_service": "390,000"}
    ch = job_chain.prefer_calculations(values, list(values), {"annual_debt_service": "Annual Debt Service"}, d, set())
    assert [(c["field"], c["now"]) for c in ch] == [("annual_debt_service", "$461,049.04")]


@pytest.mark.parametrize("on", ["0", "1"])
def test_the_hedged_prose_value_of_the_stored_finance_run_is_left_alone_at_both_values(monkeypatch, on):
    monkeypatch.setenv("CRISSA_FILL_CALC_BY_STRUCTURE", on)
    d = {"sums": [{"label": "Cap", "result": "Cap Rate: 5.7583% | NOI: $552,800.00"}]}
    v = "5.97% (broker stated); corrected cap rate per calculator: 5.7583%"
    values = {"going_in_cap_rate_t12": v}
    assert job_chain.prefer_calculations(values, list(values), {"going_in_cap_rate_t12": "Going-In Cap Rate (T-12)"}, d, set()) == [] and values["going_in_cap_rate_t12"] == v


def test_a_figure_field_with_no_derived_word_takes_a_sum_only_with_the_switch_on(monkeypatch):
    d = {"sums": [{"label": "Cap", "result": "Cap Rate: 5.7583% | NOI: $552,800.00"}]}
    labels = {"t12_noi": "Actual T-12 NOI"}
    values = {"t12_noi": "$500,000"}
    assert job_chain.prefer_calculations(values, ["t12_noi"], labels, d, set()) == [] and values["t12_noi"] == "$500,000"      # the list of words, as before
    monkeypatch.setenv("CRISSA_FILL_CALC_BY_STRUCTURE", "1")
    ch = job_chain.prefer_calculations(values, ["t12_noi"], labels, d, set())
    assert [(c["field"], c["now"]) for c in ch] == [("t12_noi", "$552,800.00")]


def test_the_sum_repair_road_does_not_make_a_limit_sum_the_job_holds_again(jc, monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_LIMIT_SUMS", "1")
    d = {"sums": [{"label": "Security deposit", "result": "x", "limit_key": "k1"}], "limit_unproven_keys": ["k2"], "row_index": []}
    assert job_chain._limit_keys_held(d) == {"k1", "k2"}
    c = {"label": "Row", "action": "limit_check", "args": {"value": 1, "limit": 2, "limit_kind": "most", "unit": "days"}}
    assert job_chain._limit_key_for(c, d).startswith("1.0|2.0|most")
    monkeypatch.delenv("CRISSA_FILL_LIMIT_SUMS")
    assert job_chain._limit_key_for(c, d) == ""


def test_derived_uncovered_is_the_word_list_with_the_switch_off_and_empty_with_it_on(monkeypatch):
    d = {"docs": [], "sums": []}
    labels = {"finding_3": "Liability cap: Finding", "dscr": "DSCR"}
    assert job_chain.derived_uncovered(["finding_3", "dscr"], labels, d) == ["finding_3", "dscr"]       # the old road, unchanged
    monkeypatch.setenv("CRISSA_FILL_CALC_BY_STRUCTURE", "1")
    assert job_chain.derived_uncovered(["finding_3", "dscr"], labels, d) == []
    assert "List ONE calculation" not in job_chain.uncovered_line(["finding_3", "dscr"], labels, d)       # the brain's own judgement wording stands


# ------------------------------------------------------------------ (2) units: facts, and the time units related
def _lim(**k):
    return C.run("calculate", dict({"action": "limit_check", "value_unit": "days", "limit_unit": "days", "limit_kind": "least", "label": "Row"}, **k))


def test_days_against_business_days_is_a_computed_answer_in_both_directions(monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_LIMIT_SUMS", "1")
    r = _lim(value=10, limit=10, value_unit="days", limit_unit="Business Days")
    assert "10 days holds 6 to 8 Business Days" in r and "10 Business Days is 10 Business Days" in r and "outside the limit" in r, r
    assert "Monday to Friday" in r and "holiday" in r and "say which" not in r
    r = _lim(value=10, limit=10, value_unit="Business Days", limit_unit="calendar days")
    assert "inside the limit" in r, r                       # ten Business Days span more than ten calendar days
    r = _lim(value=10, limit=10, limit_kind="most", value_unit="Business Days", limit_unit="days")
    assert "outside the limit" in r, r


def test_a_weekend_free_case_is_settled_too_and_an_overlap_is_said_as_an_overlap(monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_LIMIT_SUMS", "1")
    r = _lim(value=3, limit=3, value_unit="Business Days", limit_unit="calendar days", limit_kind="most")
    assert "overlap" in r, r                              # 3 calendar days hold 1 to 3 Business Days: 3 Business Days may or may not be more
    r = _lim(value=90, limit=3, limit_kind="most", value_unit="days", limit_unit="months")
    assert "overlap" in r and "inside the limit" not in r and "outside the limit" not in r, r
    r = _lim(value=100, limit=3, limit_kind="most", value_unit="days", limit_unit="months")
    assert "outside the limit" in r, r
    r = _lim(value=60, limit=3, limit_kind="most", value_unit="days", limit_unit="months")
    assert "inside the limit" in r, r
    r = _lim(value=2, limit=1, limit_kind="most", value_unit="weeks", limit_unit="years")
    assert "inside the limit" in r, r


def test_a_qualifier_on_the_same_unit_is_not_a_different_unit(monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_LIMIT_SUMS", "1")
    r = _lim(value=5000, limit=10000, limit_kind="most", value_unit="dollars per claim", limit_unit="dollars")
    assert "Value: 5000 dollars per claim" in r.replace("5,000", "5000") and "inside the limit" in r and "5,000 dollars under the limit" in r, r
    r = _lim(value=8, limit=5, limit_kind="most", value_unit="percent of the monthly fee", limit_unit="percent")
    assert "outside the limit" in r and "3 percent over the limit" in r, r
    assert C.calc_limit(1, 2, "most", "", "dollars per claim", "dollars")["relation"] == "same"


def test_two_units_it_cannot_relate_are_one_plain_fact_line(monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_LIMIT_SUMS", "1")
    r = _lim(value=1, limit=2, limit_kind="most", value_unit="forum type", limit_unit="forum type of the client")
    assert "inside the limit" in r                                         # the same base once the qualifier is set aside
    r = _lim(value=1, limit=2, limit_kind="most", value_unit="dollars", limit_unit="days")
    assert "The value is in dollars and the limit is in days" in r and "no inside or outside" in r, r
    for bad in ("say which", "before calling", "must", "should"):
        assert bad not in r


def test_the_calculators_result_never_addresses_the_reader(monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_LIMIT_SUMS", "1")
    for vu, lu in (("days", "Business Days"), ("dollars", "days"), ("months", "days"), ("weeks", "Business Days")):
        r = _lim(value=4, limit=5, value_unit=vu, limit_unit=lu)
        assert "say which" not in r and "before calling" not in r, r


# ------------------------------------------------------------------ (3) the proof of a limit sum
STD = "Cap of no less than 12 months of fees paid or payable (and no less than the cap the client was promised)"


def _doc(*facts):
    return {"docs": [{"file": "msa.docx", "facts": [{"fact": f, "figure": g} for f, g in facts]}], "sums": []}


def _lc(value, limit, label="Liability cap: 3 months as drafted vs standard of no less than 12 months"):
    return {"label": label, "action": "limit_check", "args": {"value": value, "limit": limit, "limit_kind": "least", "value_unit": "months", "limit_unit": "months"}}


def test_a_limit_the_standard_prints_and_a_value_the_documents_state_pass():
    d = _doc(("Liability cap", "three (3) months of fees"))
    assert review_limits.limit_unproven(_lc(3, 12), d, STD) == ""


def test_a_limit_the_standard_does_not_print_fails():
    d = _doc(("Liability cap", "$54,000"), ("Promised cap", "$216,000"))
    assert "limit is not a figure of the row's standard" in review_limits.limit_unproven(_lc(54000, 216000), d, STD)
    assert review_limits.limit_unproven(_lc(3, 12), _doc(("Liability cap", "three (3) months")), "") == "the row prints no figure in its standard"


def test_a_value_in_no_document_fails_and_an_invented_conversion_is_one():
    conv = {"label": "Notice", "action": "limit_check", "args": {"value": 7.142857, "limit": 10, "limit_kind": "least", "value_unit": "Business Days", "limit_unit": "Business Days"}}
    d = _doc(("Notice of estoppel", "ten (10) days"))
    d["sums"] = [{"label": "10 calendar days in Business Days", "result": "Result: 7.142857 (exact: 7.142857)"}]        # an expr sum over printed figures is no document
    assert "value is not a figure of the documents read" in review_limits.limit_unproven(conv, d, "Delivered within 10 Business Days")
    d["sums"][0]["date_calc"] = True                                                    # the result of a date action is a figure worked from dates
    assert review_limits.limit_unproven(conv, d, "Delivered within 10 Business Days") == ""


def test_things_that_are_not_quantities_fail_for_want_of_a_figure():
    forum = {"label": "Governing forum", "action": "limit_check", "args": {"value": 1, "limit": 2, "limit_kind": "most", "value_unit": "forum type", "limit_unit": "forum type"}}
    assert review_limits.limit_unproven(forum, _doc(("Forum", "vendor's home forum")), "Disputes in the client's home forum") != ""


def test_a_failed_proof_makes_no_sum_counts_it_and_is_not_asked_again(jc, monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_LIMIT_SUMS", "1")
    seen: dict = {}
    calcs = [{"label": "Security deposit", "action": "limit_check", "args": {"value": 45, "limit": 60, "limit_kind": "most", "unit": "days"}},
             {"label": "Security deposit (invented)", "action": "limit_check", "args": {"value": 45, "limit": 30, "limit_kind": "most", "unit": "days"}}]
    monkeypatch.setattr(helpers_call, "ask_brain", LS._lease_brain(seen, calcs))
    jid, _j = JC._run(LS._lease(jc))
    d = json.loads((jc / "jobs" / (jid + ".chain.json")).read_text())
    assert [s["label"] for s in d["sums"]] == ["Security deposit"]                      # 45 against 60 passes; 30 is no figure of the standard
    lp = d["limit_proof"]
    assert lp["made"] == 1 and lp["unproven"] == 1 and lp["reasons"] == {"the limit is not a figure of the row's standard": 1}
    assert "SUM Security deposit (invented)" not in seen["fill"][0]


def test_a_failed_proof_listed_every_round_is_asked_for_once(jc, monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_LIMIT_SUMS", "1")
    seen: dict = {}
    calcs = [{"label": "Security deposit", "action": "limit_check", "args": {"value": 45, "limit": 30, "limit_kind": "most", "unit": "days"}}]
    monkeypatch.setattr(helpers_call, "ask_brain", LS._lease_brain(seen, calcs))
    jid, _j = JC._run(LS._lease(jc))
    d = json.loads((jc / "jobs" / (jid + ".chain.json")).read_text())
    assert not d.get("sums") and d["limit_proof"]["unproven"] >= 1 and d["limit_repeats"] >= 1
    assert len([u for u in seen["sums"] if "FIELDS:" in u]) <= 3                         # round 1, the repeat that ends the step, and at most the repair ask


def test_a_label_that_names_no_row_fails_the_proof(jc, monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_LIMIT_SUMS", "1")
    seen: dict = {}
    calcs = [{"label": "Something else", "action": "limit_check", "args": {"value": 45, "limit": 60, "limit_kind": "most", "unit": "days"}}]
    monkeypatch.setattr(helpers_call, "ask_brain", LS._lease_brain(seen, calcs))
    jid, _j = JC._run(LS._lease(jc))
    d = json.loads((jc / "jobs" / (jid + ".chain.json")).read_text())
    assert not d.get("sums") and d["limit_proof"]["unproven"] >= 1


# ------------------------------------------------------------------ (4) the sums text
def test_the_sums_text_carries_the_unit_line_with_the_switch_on_and_not_a_character_with_it_off(monkeypatch):
    off = job_chain._sums_system()
    assert off == job_chain.SUMS_SYSTEM
    monkeypatch.setenv("CRISSA_FILL_LIMIT_SUMS", "1")
    on = job_chain._sums_system()
    assert "the calculator itself relates days, Business Days, weeks, months and years" in on
    assert "say which the clause" not in on and "calls nothing" not in on and "never converted" not in on
    t = json.dumps(C.tools())
    assert "related by the calculator itself" in t and "calls nothing inside or outside" not in t


# ------------------------------------------------------------------ (5) the SUM lines past the cap
def test_the_sum_lines_stand_past_the_cap_with_either_the_limit_or_the_date_sums_on(monkeypatch):
    assert job_chain._sums_past_cap() is False
    monkeypatch.setenv("CRISSA_FILL_DATE_SUMS", "1")
    assert job_chain._sums_past_cap() is True
    monkeypatch.delenv("CRISSA_FILL_DATE_SUMS")
    monkeypatch.setenv("CRISSA_FILL_LIMIT_SUMS", "1")
    assert job_chain._sums_past_cap() is True


def test_a_date_sum_late_in_the_sums_is_cut_with_both_off_and_stands_with_the_date_sums_on(monkeypatch):
    d = {"docs": [{"file": "a.docx", "facts": [{"fact": "F%d" % i, "figure": "x" * 200, "place": "p"} for i in range(120)], "calcs": []}],
         "sums": [{"label": "Notice", "result": "2027-08-01 is a Sunday."}]}
    off = job_chain._facts_text(d)
    assert "SUM Notice" not in off and off.endswith("[cut]")
    monkeypatch.setenv("CRISSA_FILL_DATE_SUMS", "1")
    on = job_chain._facts_text(d)
    assert on.endswith("- SUM Notice -> 2027-08-01 is a Sunday.") and "[cut]" in on
