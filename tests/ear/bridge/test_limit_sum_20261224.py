"""24 Dec (build 31, wave 10, S5 limit-sum): a number against a limit is worked as a sum, and the row is held to its own sum.

The fault (cause A of the hand grading of the CHECKED law lists): a standard that reads 'returned within 60 days' and a clause that says
forty-five days; 5 of 6 first drafts wrote '45 days is shorter than the standard of 60 days and does not meet it'. The brain had every fact
and turned the comparison round. Behind CRISSA_FILL_LIMIT_SUMS (code default 0): the calculator has one action, limit_check (the value,
the limit, which KIND of limit the brain says it is, the unit); the sums ask names it and shows the rows' printed standards; the
result is one plain sentence that reaches the fill as a SUM line. Behind CRISSA_REVIEW_LIMIT_CALL (report): the record names the row
for which a limit sum was made. Code does arithmetic and shows it; no phrase list decides which way a standard runs.
Invented figures only. No network, no brain (a fake brain records the asks)."""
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
import test_review_loop_20261214 as RL  # noqa: E402
from test_job_chain_20261216 import jc  # noqa: E402,F401  (the fixture)
from crissa_bridge import calculate_call as C, helpers_call, job_chain, job_queue, local_docs, review_call, review_limits, template_fill  # noqa: E402

GOLDEN = ROOT / "tests" / "fixtures" / "date_math_asks_base_20261224.json"      # the finance chain's asks captured from the base code
STD = "The deposit is returned within 60 days after the lease ends"


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("CRISSA_CALCULATE_TOOL", "1")
    for k in ("CRISSA_FILL_LIMIT_SUMS", "CRISSA_REVIEW_LIMIT_CALL", "CRISSA_FILL_DATE_SUMS", "CRISSA_REVIEW_DATE"):
        monkeypatch.delenv(k, raising=False)
    for m in (C, local_docs, template_fill, review_call):
        m.note_asker("bau", True)


def _on(monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_LIMIT_SUMS", "1")


def _lim(**k):
    return dict({"action": "limit_check", "value": 45, "limit": 60, "limit_kind": "most", "unit": "days", "label": "Security deposit"}, **k)


# ------------------------------------------------------------------ the calculator
def test_forty_five_days_against_a_most_of_sixty_is_inside_by_fifteen(monkeypatch):
    _on(monkeypatch)
    r = C.run("calculate", _lim())
    assert "at most 60 days" in r and "45 days" in r and "15 days under the limit" in r and "inside the limit" in r, r
    assert "outside" not in r and "Security deposit" in r


def test_a_value_over_a_most_is_outside_and_a_least_runs_the_other_way(monkeypatch):
    _on(monkeypatch)
    r = C.run("calculate", _lim(value=75))
    assert "15 days over the limit" in r and "outside the limit" in r and "inside" not in r, r
    r = C.run("calculate", _lim(value=45, limit=30, limit_kind="least"))
    assert "at least 30 days" in r and "15 days over the limit" in r and "inside the limit" in r, r
    r = C.run("calculate", _lim(value=20, limit=30, limit_kind="least"))
    assert "10 days under the limit" in r and "outside the limit" in r, r


def test_a_value_exactly_on_the_limit_is_inside_and_says_so(monkeypatch):
    _on(monkeypatch)
    for kind in ("most", "least"):
        r = C.run("calculate", _lim(value=60, limit_kind=kind))
        assert "exactly on the limit" in r and "inside the limit" in r and "outside" not in r, r


def test_percent_and_decimal_values_and_no_unit(monkeypatch):
    _on(monkeypatch)
    r = C.run("calculate", {"action": "limit_check", "value": "4", "limit": "5", "limit_kind": "most", "unit": "percent", "label": "Operating expenses"})
    assert "at most 5 percent" in r and "1 percent under the limit" in r and "inside the limit" in r, r
    r = C.run("calculate", {"action": "limit_check", "value": 1.25, "limit": 1.5, "limit_kind": "least"})
    assert "at least 1.5" in r and "0.25 under the limit" in r and "outside the limit" in r, r


def test_the_kind_is_the_brains_to_say_and_a_missing_one_is_a_stop_not_a_guess(monkeypatch):
    _on(monkeypatch)
    for bad in ({"limit_kind": None}, {"limit_kind": ""}, {"limit_kind": "about"}):
        r = C.run("calculate", _lim(**bad))
        assert r.startswith("calculate stopped") and "most" in r and "least" in r, r
    assert C.run("calculate", _lim(limit=None)).startswith("calculate stopped")
    assert C.run("calculate", _lim(value="forty-five")).startswith("calculate stopped")


def test_the_inputs_ride_in_the_result_and_in_the_trace(monkeypatch):
    _on(monkeypatch)
    args = _lim()
    assert [v for v, _d, _r in review_call.calc_inputs(args)] == [45.0, 60.0]
    assert review_call.rerun(args) == C.run("calculate", args)                    # the judge's re-run gives the line the job got


def test_switch_off_the_action_is_not_offered_and_the_tool_text_is_as_before(monkeypatch):
    assert C.run("calculate", _lim()).startswith("calculate: action must be")
    assert "limit_check" not in json.dumps(C.tools())
    _on(monkeypatch)
    t = json.dumps(C.tools())
    assert "limit_check" in t and "limit_kind" in t
    monkeypatch.delenv("CRISSA_FILL_LIMIT_SUMS")
    assert "limit_kind" not in json.dumps(C.tools())


def test_a_guest_gets_no_limit_calculation(monkeypatch):
    _on(monkeypatch)
    C.note_asker("guest", False)
    assert "works only for the person" in C.run("calculate", _lim())


# ------------------------------------------------------------------ the sums road runs it (and the date actions: the road refused them)
def test_the_sums_road_runs_a_limit_sum_and_a_date_sum_when_their_switches_are_on(monkeypatch):
    r = helpers_call._run_calc({"label": "Security deposit", "action": "limit_check", "args": {"value": 45, "limit": 60, "limit_kind": "most", "unit": "days"}})
    assert r["result"].startswith("not run: unknown action")
    _on(monkeypatch)
    r = helpers_call._run_calc({"label": "Security deposit", "action": "limit_check", "args": {"value": 45, "limit": 60, "limit_kind": "most", "unit": "days"}})
    assert "inside the limit" in r["result"] and r["args"]["label"] == "Security deposit", r        # the row's label rides in the args
    monkeypatch.setenv("CRISSA_FILL_DATE_SUMS", "1")
    r = helpers_call._run_calc({"label": "Notice", "action": "date_add", "args": {"start_date": "2027-07-31", "add_days": 1}})
    assert "2027-08-01" in r["result"] or "1 August 2027" in r["result"], r


# ------------------------------------------------------------------ what the asks carry
def test_the_sums_text_names_the_action_only_with_the_switch_on(monkeypatch):
    assert job_chain._sums_system() == job_chain.SUMS_SYSTEM
    _on(monkeypatch)
    s = job_chain._sums_system()
    assert s.startswith(job_chain.SUMS_SYSTEM) and "limit_check" in s and "limit_kind" in s
    monkeypatch.setenv("CRISSA_FILL_DATE_SUMS", "1")
    both = job_chain._sums_system()
    assert "date_between" in both and "limit_check" in both and both.startswith(job_chain.SUMS_SYSTEM)


def _capture(monkeypatch):
    got: dict = {}
    base = JC._brain()

    def ask(messages, *, timeout, max_tokens):
        s, u = messages[0]["content"], messages[1]["content"]
        got.setdefault("sums" if s.startswith("You prepare the calculations") else "fill" if s.startswith("You fill") else "other", []).append([s, u])
        return base(messages, timeout=timeout, max_tokens=max_tokens)
    monkeypatch.setattr(helpers_call, "ask_brain", ask)
    return got


def test_the_finance_asks_are_byte_for_byte_what_they_were_with_the_switches_off(jc, monkeypatch):
    got = _capture(monkeypatch)
    JC._run(JC._args())
    assert {"sums": got["sums"], "fill": got["fill"]} == json.loads(GOLDEN.read_text()), "an ask changed with CRISSA_FILL_LIMIT_SUMS=0"


def test_switch_on_the_finance_user_text_does_not_move_and_the_sums_system_only_grows(jc, monkeypatch):
    _on(monkeypatch)
    got = _capture(monkeypatch)
    JC._run(JC._args())
    gold = json.loads(GOLDEN.read_text())
    assert [u for _s, u in got["sums"]] == [u for _s, u in gold["sums"]]            # no printed standard in a finance template: nothing is added
    assert [u for _s, u in got["fill"]] == [u for _s, u in gold["fill"]]
    assert all(s.startswith(gs) and len(s) > len(gs) for (s, _u), (gs, _gu) in zip(got["sums"], gold["sums"]))
    assert [s for s, _u in got["fill"]] == [s for s, _u in gold["fill"]]


def _lease_brain(seen: dict, sums_calcs):
    def ask(messages, *, timeout, max_tokens):
        system, user = messages[0]["content"], messages[1]["content"]
        if system.startswith("You are a careful reader"):
            return json.dumps({"facts": [
                {"fact": "Security deposit return period", "figure": "forty-five (45) days", "place": "Lease!B2", "quote": "forty-five (45) days"}],
                "calcs": [], "not_found": []})
        if system.startswith("You prepare the calculations"):
            seen.setdefault("sums", []).append(user)
            return json.dumps({"calcs": [] if "SUM Security" in user else sums_calcs})
        seen.setdefault("fill", []).append(user)
        return json.dumps({"values": {"finding_1": "Clause 6.3: forty-five (45) days. 45 days is inside the 60 day standard, so it meets the row.", "clause_1": "6.3"}})
    return ask


def _lease(jc):
    RL._xlsx(jc / "documents" / "lease.xlsx", {"Lease": [["Clause", "Text"], ["6.3", "The deposit is returned within forty-five (45) days"]]})
    RL._xlsx(jc / "documents" / "issues.xlsx", {"Issues": [
        ["#", "Checklist item", "Standard of the firm", "Clause reference", "Finding"],
        [1, "Security deposit", STD, "{{clause_1}}", "{{finding_1}}"]]})
    return {"jobs": [{"document": "lease.xlsx", "brief": "the security deposit", "calculate": True}], "template": "issues.xlsx", "output_name": "issues"}


CALC = [{"label": "Security deposit", "action": "limit_check", "args": {"value": 45, "limit": 60, "limit_kind": "most", "unit": "days"}}]


def test_the_checklist_sums_ask_shows_the_standards_and_the_limit_sum_reaches_the_fill(jc, monkeypatch):
    _on(monkeypatch)
    seen: dict = {}
    monkeypatch.setattr(helpers_call, "ask_brain", _lease_brain(seen, CALC))
    jid, j = JC._run(_lease(jc))
    assert "PRINTED CELLS OF THE TABLE ROWS" in seen["sums"][0] and STD in seen["sums"][0]
    fill = seen["fill"][0]
    assert "- SUM Security deposit -> Security deposit" in fill and "15 days under the limit" in fill and "inside the limit" in fill, fill
    rec = json.loads(next((jc / "outputs").glob("issues-DRAFT.review.json")).read_text())
    assert [c["args"]["action"] for c in rec["calcs"]] == ["limit_check"]


def test_switch_off_the_checklist_sums_ask_has_no_printed_cells_and_the_limit_sum_is_refused(jc, monkeypatch):
    seen: dict = {}
    monkeypatch.setattr(helpers_call, "ask_brain", _lease_brain(seen, CALC))
    JC._run(_lease(jc))
    assert "PRINTED CELLS" not in seen["sums"][0]
    assert "limit_check" not in seen["fill"][0] and "inside the limit" not in seen["fill"][0]


def test_a_limit_the_standard_does_not_print_is_refused_before_it_runs(jc, monkeypatch):
    _on(monkeypatch)
    seen: dict = {}
    calc = [{"label": "Security deposit", "action": "limit_check", "args": {"value": 45, "limit": 90, "limit_kind": "most", "unit": "days"}}]
    monkeypatch.setattr(helpers_call, "ask_brain", _lease_brain(seen, calc))
    JC._run(_lease(jc))
    assert "inside the limit" not in seen["fill"][0] and "DID NOT RUN" in seen["sums"][1] and "90" in seen["sums"][1]


# ------------------------------------------------------------------ the checker
LEASE = {"file": "02_lease.docx", "place": "clause 6.3", "form": False, "ocr": False, "text": "6.3 The deposit is returned within forty-five (45) days."}
FORM = {"file": "checklist.xlsx", "place": "Issues!C2", "form": True, "ocr": False, "text": STD}


def _sum(**k):
    a = _lim(**k)
    return {"args": a, "result": review_call.rerun(a), "label": "Security deposit"}


def _would(fields, calcs, units=(LEASE, FORM)):
    rows = [{"status": "OK"} for _ in calcs]
    return review_limits.limit_call(fields, calcs, rows, list(units))


def test_a_row_that_carries_the_sums_two_numbers_is_named_with_the_sums_own_words(monkeypatch):
    _on(monkeypatch)
    hit, = _would([{"name": "finding_9", "value": "Clause 6.3: 45 days is shorter than the 60 days standard, so it does not meet."}], [_sum()])
    assert hit["field"] == "finding_9" and hit["kind"] == "carried" and hit["inside"] is True and "inside the limit" in hit["says"], hit


def test_a_limit_sum_no_row_carries_is_named_as_not_carried(monkeypatch):
    _on(monkeypatch)
    hit, = _would([{"name": "finding_9", "value": "Not stated."}], [_sum()])
    assert hit["kind"] == "not_carried" and hit["field"] == "Security deposit" and hit["inside"] is True


def test_no_limit_sum_no_name_and_a_failed_sum_names_nothing(monkeypatch):
    _on(monkeypatch)
    assert _would([{"name": "f", "value": "45 days within 60 days"}], []) == []
    assert review_limits.limit_call([{"name": "f", "value": "45 days within 60 days"}], [_sum()], [{"status": "NOT TRACED"}], [LEASE]) == []


def _check(tmp_path, value, calcs):
    (tmp_path / "d.txt").write_text("x")
    rec = {"calcs": list(calcs), "fields": [{"name": "finding_9", "value": value}], "reads": []}
    return review_call.check(rec, tmp_path / "d.txt", units=[LEASE, FORM])


def test_the_record_names_it_and_holds_nothing_in_report_mode(tmp_path, monkeypatch):
    _on(monkeypatch)
    r = _check(tmp_path, "45 days is shorter than the 60 days standard; it does not meet.", [_sum()])
    assert [(h["field"], h["kind"]) for h in r["limit_call_would"]] == [("finding_9", "carried")]
    assert not [f for f in r["flags"] if "LIMIT" in f.upper()] and any("limit sum" in n for n in r["notes"])


def test_mode_0_is_off_and_mode_1_is_the_same_as_report_until_a_call_can_be_read(tmp_path, monkeypatch):
    _on(monkeypatch)
    monkeypatch.setenv("CRISSA_REVIEW_LIMIT_CALL", "0")
    assert _check(tmp_path, "45 days against 60 days", [_sum()])["limit_call_would"] == []
    monkeypatch.setenv("CRISSA_REVIEW_LIMIT_CALL", "1")
    r = _check(tmp_path, "45 days against 60 days", [_sum()])
    assert r["limit_call_would"] and not [f for f in r["flags"] if "LIMIT" in f.upper()]


def test_the_mode_reader(monkeypatch):
    assert review_limits.call_mode() == "report"
    for v, want in (("1", "1"), ("on", "1"), ("0", "0"), ("off", "0"), ("report", "report"), ("", "report")):
        monkeypatch.setenv("CRISSA_REVIEW_LIMIT_CALL", v)
        assert review_limits.call_mode() == want, v


def test_a_file_with_no_limit_sum_has_an_empty_name_list(tmp_path):
    assert _check(tmp_path, "Not stated.", [])["limit_call_would"] == []


# ------------------------------------------------------------------ units that differ (the coordinator's fact: estoppel, row 12)
def test_units_the_calculator_cannot_relate_give_one_plain_fact_and_no_inside_or_outside(monkeypatch):
    """b31 limit-clean (12-25): the line states facts, nothing addressed to the reader; days against Business Days is now a computed answer."""
    _on(monkeypatch)
    r = C.run("calculate", {"action": "limit_check", "value": 2, "limit": 1, "limit_kind": "most", "value_unit": "forum type", "limit_unit": "days",
                            "label": "Forum"})
    assert "Limit: at most 1 day. Value: 2 forum type." in r and "The value is in forum type and the limit is in days" in r, r
    assert "say which" not in r and "before calling" not in r and "inside the limit" not in r and "outside the limit" not in r
    assert C.calc_limit(2, 1, "most", "", "forum type", "days")["inside"] is None


def test_the_same_unit_words_after_trimming_case_and_spaces_are_compared_by_number(monkeypatch):
    _on(monkeypatch)
    r = C.run("calculate", {"action": "limit_check", "value": 45, "limit": 60, "limit_kind": "most", "value_unit": " Days ", "limit_unit": "days"})
    assert "inside the limit" in r and "units differ" not in r, r
    r = C.run("calculate", {"action": "limit_check", "value": 45, "limit": 60, "limit_kind": "most", "value_unit": "days"})
    assert "inside the limit" in r                                       # one unit given: nothing to differ from
    assert C.calc_limit(5, 10, "most", "weeks")["units_differ"] is False


def test_a_days_against_business_days_sum_is_named_for_its_row_with_its_computed_answer(monkeypatch):
    _on(monkeypatch)
    a = {"action": "limit_check", "value": 10, "limit": 10, "limit_kind": "least", "value_unit": "days", "limit_unit": "Business Days", "label": "Estoppel"}
    c = {"args": a, "result": review_call.rerun(a), "label": "Estoppel"}
    hit, = _would([{"name": "finding_12", "value": "The 10-day period against 10 Business Days."}], [c])
    assert hit["inside"] is False and "outside the limit" in hit["says"]          # b31 limit-clean: days against Business Days is computed


def test_the_sums_text_names_both_units(monkeypatch):
    _on(monkeypatch)
    assert "value_unit" in job_chain._sums_system() and "limit_unit" in job_chain._sums_system()
