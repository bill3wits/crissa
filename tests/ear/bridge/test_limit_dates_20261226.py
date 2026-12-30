"""26 Dec (build 31, wave 11, S38, CRISSA_FILL_LIMIT_DATES): the limit sum compares a day with a day, in the standard's own direction.

S37 found that a standard printed as a day ('up to 9 months before the term ends; an earlier last day does not meet the standard') was compared
as a length: the brain chose 'at least 9 months' for a 12-month notice in 11 of 48 runs and the sum read '3 months over the limit: inside the
limit'. With the switch at 1 limit_check also takes value_date, limit_date and on_or_after / on_or_before / after / before. At 0 everything is as
before, to the character (the golden file is captured from the base code, 4690a5b8e). Days below are invented lease days."""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_job_chain_20261216 as JC  # noqa: E402
import test_limit_sum_20261224 as LS  # noqa: E402
import test_review_loop_20261214 as RL  # noqa: E402
from test_job_chain_20261216 import jc  # noqa: E402,F401
from crissa_bridge import calculate_call as C, helpers_call, job_chain, local_docs, review_call, review_limits, template_fill  # noqa: E402

GOLDEN = ROOT / "tests" / "fixtures" / "limit_dates_asks_base_20261226.json"
STD = "The tenant may give its renewal notice up to 9 months before the term ends; an earlier last day does not meet the standard"


@pytest.fixture(autouse=True)
def _env(monkeypatch, request):
    if os.environ.get("S38_MAKE_GOLDEN") and "make_the_golden" not in request.node.name:
        pytest.skip("golden being written")
    monkeypatch.setenv("CRISSA_CALCULATE_TOOL", "1")
    for k in ("CRISSA_FILL_LIMIT_SUMS", "CRISSA_FILL_LIMIT_DATES", "CRISSA_REVIEW_LIMIT_CALL", "CRISSA_FILL_DATE_SUMS", "CRISSA_REVIEW_DATE"):
        monkeypatch.delenv(k, raising=False)
    for m in (C, local_docs, template_fill, review_call):
        m.note_asker("bau", True)


def _on(monkeypatch, dates=True):
    monkeypatch.setenv("CRISSA_FILL_LIMIT_SUMS", "1")
    if dates:
        monkeypatch.setenv("CRISSA_FILL_LIMIT_DATES", "1")


def _day(first, second, **k):
    return C._run_limit(dict({"label": "Renewal option", "value_date": first, "limit_date": second}, **k))


# ------------------------------------------------------------------ S40: the sentence states how the two days stand, no roles, no verdict
R67 = ("Renewal option: 31 July 2027 (2027-07-31, Saturday) is 92 days (3 months) earlier than 31 October 2027 (2027-10-31, Sunday).")


def test_the_r67_pair_reads_the_same_in_both_hand_over_orders(monkeypatch):
    _on(monkeypatch)
    one, two = _day("2027-07-31", "2027-10-31"), _day("2027-10-31", "2027-07-31")
    assert one == two == R67, (one, two)
    t = _day("2027-07-31", "2027-10-31", standard=STD)
    assert t == R67 + ' Standard as printed: "%s".' % STD, t
    assert not re.search(r"limit|value|inside|outside", t.split("Standard as printed")[0], re.I)


def test_the_same_day_is_said_so_in_either_order(monkeypatch):
    _on(monkeypatch)
    t = _day("2027-10-31", "2027-10-31")
    assert t == "Renewal option: 31 October 2027 (2027-10-31, Sunday) is the same day as 31 October 2027 (2027-10-31, Sunday).", t


def test_a_day_apart_in_days_and_months_only_where_whole(monkeypatch):
    _on(monkeypatch)
    t = _day("2027-11-01", "2027-10-31")
    assert t.startswith("Renewal option: 31 October 2027 (2027-10-31, Sunday) is 1 day earlier than 1 November 2027 (2027-11-01, Monday)."), t
    t = _day("2027-11-15", "2027-10-31")
    assert "is 15 days earlier than 15 November 2027" in t and "month" not in t, t


def test_month_ends_and_a_leap_day(monkeypatch):
    _on(monkeypatch)
    assert "is 91 days (3 months) earlier than 29 February 2028" in _day("2028-02-29", "2027-11-30")
    assert "is 1 day earlier than 29 February 2028" in _day("2028-02-28", "2028-02-29")
    assert "is 59 days (2 months) earlier than 28 February 2027" in _day("2027-02-28", "2026-12-31")
    assert "is 58 days earlier than 27 February 2027" in _day("2027-02-27", "2026-12-31")
    assert "is 92 days (3 months) earlier than 31 January 2028" in _day("2028-01-31", "2027-10-31")
    assert C.calc_limit_dates("2028-02-29", "2028-02-29")["side"] == "same"
    with pytest.raises(RuntimeError, match="ISO date"):
        _day("2027-02-29", "2027-10-31")


def test_days_with_a_limit_kind_are_refused_with_a_plain_reason(monkeypatch):
    _on(monkeypatch)
    for kind in ("on_or_after", "at_most", "before"):
        with pytest.raises(RuntimeError, match="takes two days and nothing else"):
            _day("2027-07-31", "2027-10-31", limit_kind=kind)
        assert "takes two days and nothing else" in review_limits.dates_unproven(_dc("2027-07-31", "2027-10-31", limit_kind=kind)["args"], _doc(("a", "31 October 2027")))


# ------------------------------------------------------------------ numbers or days, never mixed
def test_numbers_and_days_in_one_limit_check_are_refused_with_a_plain_reason(monkeypatch):
    _on(monkeypatch)
    with pytest.raises(RuntimeError, match=r"holds numbers \(value, limit\) or days \(value_date, limit_date\); this one holds both"):
        C._run_limit({"label": "Renewal option", "value": 12, "limit": 9, "value_date": "2027-07-31", "limit_date": "2027-10-31"})
    assert "holds both" in review_limits.dates_unproven({"value": 12, "value_date": "2027-07-31", "limit_date": "2027-10-31"}, {})


def test_numbers_with_the_four_old_kinds_stay_as_they_are(monkeypatch):
    _on(monkeypatch)
    t = C._run_limit({"label": "Renewal option", "value": 12, "limit": 9, "limit_kind": "at_most", "unit": "months"})
    assert "12 months is 3 months over the limit: outside the limit." in t
    assert C.limit_direction("at_most") == "upper" and C.limit_direction("at_least") == "lower"


def test_the_four_date_kinds_are_gone_a_number_limit_takes_the_number_kinds_only(monkeypatch):
    _on(monkeypatch)
    for kind in ("on_or_after", "on_or_before", "after", "before"):
        with pytest.raises(RuntimeError):
            C._run_limit({"label": "x", "value": 12, "limit": 9, "limit_kind": kind})
        assert C.limit_direction(kind) == ""
    assert not hasattr(C, "date_kind_of")


# ------------------------------------------------------------------ the proof
def _dc(value_date, limit_date, **k):
    return {"label": "Renewal option", "action": "limit_check", "args": dict({"value_date": value_date, "limit_date": limit_date}, **k)}


def _doc(*facts, words=()):
    return {"docs": [{"file": "amend.docx", "facts": [{"fact": f, "figure": g} for f, g in facts], "words": [{"text": w} for w in words]}], "sums": []}


def test_a_day_printed_in_a_document_and_a_day_of_a_date_sum_pass(monkeypatch):
    _on(monkeypatch)
    d = _doc(("Landlord letter, last day for notice", "31 October 2027"))
    d["sums"] = [{"label": "Last day: 12 months before the end", "result": "31 July 2028 (2028-07-31, Monday) minus 12 months is 31 July 2027 (2027-07-31, Saturday).", "date_calc": True}]
    assert review_limits.limit_unproven(_dc("2027-07-31", "2027-10-31"), d, STD) == ""
    d2 = _doc((("Term ends"), "the term ends on 31 July 2028"))
    assert review_limits.limit_unproven(_dc("2028-07-31", "2028-07-31"), d2, STD) == ""
    d3 = _doc(words=["Clause 3.3: notice not later than 31 July 2027."])
    d3["sums"] = [{"label": "9 months before", "result": "x 31 October 2027 (2027-10-31, Sunday)", "date_calc": True}]
    assert review_limits.limit_unproven(_dc("2027-07-31", "2027-10-31"), d3, STD) == ""


def test_a_day_that_is_neither_printed_nor_a_date_sum_is_unproven(monkeypatch):
    _on(monkeypatch)
    d = _doc(("Landlord letter", "31 October 2027"))
    assert "value day is not a day" in review_limits.limit_unproven(_dc("2027-07-31", "2027-10-31"), d, STD)
    d["sums"] = [{"label": "a plain sum", "result": "31 July 2027 (2027-07-31, Saturday)"}]            # not a date sum
    assert "value day is not a day" in review_limits.limit_unproven(_dc("2027-07-31", "2027-10-31"), d, STD)
    assert "limit day is not a day" in review_limits.limit_unproven(_dc("2027-10-31", "2027-09-30"), d, STD)
    assert review_limits.limit_unproven(_dc("not a day", "2027-10-31"), d, STD).startswith("no day")


def test_the_proof_takes_the_two_days_in_either_order(monkeypatch):
    _on(monkeypatch)
    d = _doc(("Landlord letter", "31 October 2027"))
    d["sums"] = [{"label": "Last day", "result": "31 July 2027 (2027-07-31, Saturday)", "date_calc": True}]
    assert review_limits.limit_unproven(_dc("2027-07-31", "2027-10-31"), d, STD) == ""
    assert review_limits.limit_unproven(_dc("2027-10-31", "2027-07-31"), d, STD) == ""


def test_at_0_a_day_form_is_not_proved_as_a_day_it_falls_to_the_old_figure_proof(monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_LIMIT_SUMS", "1")
    assert review_limits.limit_unproven(_dc("2027-07-31", "2027-10-31"), _doc(("a", "31 October 2027")), STD) == "no figure"


def test_the_proof_reaches_the_sums_road_and_counts_the_refusal(jc, monkeypatch):
    _on(monkeypatch)
    d: dict = {"docs": [], "sums": [], "row_index": []}
    r, why = job_chain._run_guarded_calc(_dc("2027-07-31", "2027-10-31"), d)
    assert r is None and why is None
    assert d["limit_proof"]["reasons"] and "value day is not a day" in list(d["limit_proof"]["reasons"])[0]


# ------------------------------------------------------------------ a day relation has no kind, so no direction and no opposite-kinds rule
def _row_titles(d):
    d["row_index"] = [{"title": "Renewal option", "standard": STD}]


def _opp(v="2027-07-31", l="2027-10-31"):
    return {"label": "Renewal option: last day", "action": "limit_check", "args": {"value_date": v, "limit_date": l, "label": "Renewal option: last day"}}


def _num(kind, v=12, lim=9, label="Renewal option: last day"):
    return {"label": label, "action": "limit_check", "args": {"value": v, "limit": lim, "limit_kind": kind, "unit": "months", "label": label}}


def test_a_day_relation_has_no_direction_and_two_orders_make_one_key(monkeypatch):
    _on(monkeypatch)
    from crissa_bridge import row_block
    titles = ["Renewal option"]
    k1, k2 = row_block.limit_key(_opp(), titles), row_block.limit_key(_opp("2027-10-31", "2027-07-31"), titles)
    assert k1 == k2 and k1.split("|")[:3] == ["2027-07-31", "2027-10-31", "days"] and k1.endswith("|row:0")
    assert job_chain._limit_figures_key(k1)[1] == ""
    d: dict = {}
    _row_titles(d)
    both = [_opp(), _opp("2027-08-31")]
    assert job_chain._limit_disagree(d, both) == both
    n = {"action": "limit_check", "label": "Renewal option", "args": {"value": 12, "limit": 9, "limit_kind": "at_most", "unit": "months"}}
    assert row_block.limit_key(n, titles) == "12.0|9.0|at_most|months|none|none|row:0"


# ------------------------------------------------------------------ what the brain reads
FORBIDDEN = re.compile(r"\b(not|no|never|her|she|he|his)\b|n't", re.I)


def test_the_new_text_the_brain_reads_has_facts_and_a_do_only(monkeypatch):
    _on(monkeypatch)
    t = C.tools()[0]["function"]
    new = [review_limits.LIMIT_DATES_TEXT.replace(review_limits.LIMIT_SUMS_TEXT, " "), C.LIMIT_DATES_TOOL_TEXT,      # the base number text is quoted to the character (S41)
           t["parameters"]["properties"]["value_date"]["description"],
           t["parameters"]["properties"]["limit_date"]["description"]]
    assert t["parameters"]["properties"]["limit_kind"]["description"].endswith("only a value under the limit")
    for x in new:
        assert not FORBIDDEN.search(x), (FORBIDDEN.search(x).group(0), x)


def test_at_1_the_schema_and_the_sums_text_gain_the_day_form(monkeypatch):
    _on(monkeypatch, dates=False)
    before = json.dumps(C.tools(), sort_keys=True)
    sums0 = job_chain._sums_system()
    monkeypatch.setenv("CRISSA_FILL_LIMIT_DATES", "1")
    t = C.tools()[0]["function"]
    p = t["parameters"]["properties"]
    assert p["limit_kind"]["enum"] == ["at_most", "at_least", "more_than", "less_than"]
    assert "value_date" in p and "limit_date" in p and "One limit_check holds numbers or days." in t["description"]
    s = job_chain._sums_system()
    assert s == sums0.replace(review_limits.LIMIT_SUMS_TEXT, review_limits.LIMIT_DATES_TEXT) and "value_date" in s and "on_or_before" not in s      # S41: the day form is read first, the number text follows to the character
    monkeypatch.setenv("CRISSA_FILL_LIMIT_DATES", "0")
    assert json.dumps(C.tools(), sort_keys=True) == before


def test_the_day_form_needs_the_limit_sums_as_well(monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_LIMIT_DATES", "1")
    assert not C.limit_dates_on() and "value_date" not in json.dumps(C.tools()) and job_chain._sums_system() == job_chain.SUMS_SYSTEM


def test_the_calculator_runs_the_day_form_through_its_own_road(monkeypatch):
    _on(monkeypatch)
    r = helpers_call._run_calc(_dc("2027-07-31", "2027-10-31", label="Renewal option"))
    assert r["result"] == R67, r
    r = C.run("calculate", {"action": "limit_check", "label": "Renewal option", "value_date": "2027-10-31", "limit_date": "2027-07-31"})
    assert r == R67, r


# ------------------------------------------------------------------ switch 0 = today, to the character (golden from the base code)
def _lease(jc):
    RL._xlsx(jc / "documents" / "lease.xlsx", {"Lease": [["Clause", "Text"], ["3.3", "The Tenant may exercise the renewal option by notice not later than twelve (12) months before the Expiration Date"]]})
    RL._xlsx(jc / "documents" / "issues.xlsx", {"Issues": [
        ["#", "Checklist item", "Standard of the firm", "Clause reference", "Finding"],
        [1, "Renewal option: last day for notice", STD, "{{clause_1}}", "{{finding_1}}"]]})
    return {"jobs": [{"document": "lease.xlsx", "brief": "the renewal option", "calculate": True}], "template": "issues.xlsx", "output_name": "issues"}


CALC = [{"label": "Renewal option: last day for notice", "action": "limit_check", "args": {"value": 12, "limit": 9, "limit_kind": "at_most", "unit": "months"}}]


def _lease_brain(seen):
    def ask(messages, *, timeout, max_tokens):
        system, user = messages[0]["content"], messages[1]["content"]
        if system.startswith("You are a careful reader"):
            return json.dumps({"facts": [{"fact": "Renewal notice", "figure": "twelve (12) months", "place": "Lease!B2", "quote": "twelve (12) months"}], "calcs": [], "not_found": []})
        if system.startswith("You prepare the calculations"):
            seen.setdefault("sums", []).append([system, user])
            return json.dumps({"calcs": [] if "SUM Renewal" in user else CALC})
        seen.setdefault("fill", []).append([system, user])
        return json.dumps({"values": {"finding_1": "Clause 3.3: twelve (12) months.", "clause_1": "3.3"}})
    return ask


def _snapshot(jc, monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_LIMIT_SUMS", "1")
    seen: dict = {}
    monkeypatch.setattr(helpers_call, "ask_brain", _lease_brain(seen))
    JC._run(_lease(jc))
    line = C._run_limit({"label": "Renewal option: last day for notice", "value": 12, "limit": 9, "limit_kind": "at_most", "unit": "months", "standard": STD})
    line2 = C._run_limit({"label": "Renewal option: last day for notice", "value": 12, "limit": 9, "limit_kind": "at_least", "value_unit": "months", "limit_unit": "months"})
    return {"tools": C.tools(), "sums_system": job_chain._sums_system(), "limit_sums_text": review_limits.LIMIT_SUMS_TEXT, "sums": seen["sums"], "fill": seen["fill"],
            "sum_lines": [line, line2]}


@pytest.mark.skipif(not os.environ.get("S38_MAKE_GOLDEN"), reason="writes the golden file from the BASE code, once")
def test_make_the_golden_file_from_the_base_code(jc, monkeypatch):
    GOLDEN.write_text(json.dumps(_snapshot(jc, monkeypatch), indent=1, sort_keys=True) + "\n")


@pytest.mark.skipif(bool(os.environ.get("S38_MAKE_GOLDEN")), reason="golden being written")
def test_at_0_the_schema_every_ask_and_every_sum_line_equal_the_base_to_the_character(jc, monkeypatch):
    snap = _snapshot(jc, monkeypatch)
    gold = json.loads(GOLDEN.read_text())
    for k in gold:
        assert snap[k] == gold[k], "%s changed with CRISSA_FILL_LIMIT_DATES=0" % k
    assert "SUM Renewal option" in snap["fill"][0][1] and "outside the limit" in snap["fill"][0][1]
    assert "value_date" not in json.dumps(snap) and "on_or_after" not in json.dumps(snap)


@pytest.mark.skipif(bool(os.environ.get("S38_MAKE_GOLDEN")), reason="golden being written")
def test_at_1_only_the_tool_and_the_sums_system_grow_and_the_users_asks_and_number_lines_do_not_move(jc, monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_LIMIT_DATES", "1")
    snap = _snapshot(jc, monkeypatch)
    gold = json.loads(GOLDEN.read_text())
    assert snap["sum_lines"] == gold["sum_lines"] and snap["limit_sums_text"] == gold["limit_sums_text"]
    assert [u for _s, u in snap["sums"]] == [u for _s, u in gold["sums"]] and snap["fill"] == gold["fill"]
    for (s, _u), (gs, _gu) in zip(snap["sums"], gold["sums"]):
        assert s == (gs.replace(review_limits.LIMIT_SUMS_TEXT, review_limits.LIMIT_DATES_TEXT) if review_limits.LIMIT_SUMS_TEXT in gs else gs)      # S41: the day form comes first; an ask that never carried the limit text still does not


# ================================================================== S40: days win over a number limit sum of the same row, and are carried into a fix round
ROW_T = "Renewal option"


def _side_d(jc, sums=()):
    """A job file with the lease's facts (both days are days of the documents) and a template whose first row is the renewal row."""
    RL._xlsx(jc / "documents" / "issues.xlsx", {"Issues": [
        ["#", "Checklist item", "Standard of the firm", "Clause reference", "Finding"],
        [1, ROW_T, STD, "{{clause_1}}", "{{finding_1}}"],
        [2, "Base rent", "Rent is reviewed at most every 9 months", "{{clause_2}}", "{{finding_2}}"]]})
    (jc / "jobs").mkdir(exist_ok=True)
    docs = [{"file": "lease.xlsx", "facts": [{"fact": "Renewal notice, last day", "figure": "31 July 2027", "place": "Lease!B2", "quote": "31 July 2027"},
                                             {"fact": "Standard's latest last day", "figure": "31 October 2027", "place": "Lease!B3", "quote": "31 October 2027"},
                                             {"fact": "Renewal notice", "figure": "twelve (12) months", "place": "Lease!B4", "quote": "twelve (12) months"}],
             "words": [], "calcs": []}]
    job_chain._store("job-9", {"docs": docs, "sums": list(sums), "values": {}})


def _job9():
    return {"id": "job-9", "args": {"jobs": [], "template": "issues.xlsx", "output_name": "issues"}}


def _script(rounds):
    seen = []

    def ask(messages, *, timeout, max_tokens):
        seen.append(messages[1]["content"])
        n = len(seen)
        return json.dumps({"calcs": rounds[n - 1] if n <= len(rounds) else []})
    return seen, ask


def _label(x=""):
    return ROW_T + (": " + x if x else "")


def _dayc(v="2027-07-31", l="2027-10-31", label=None):
    return {"label": label or _label("last day"), "action": "limit_check", "args": {"value_date": v, "limit_date": l, "label": label or _label("last day")}}


def _numc(kind="at_least", label=None):
    return {"label": label or _label("notice"), "action": "limit_check", "args": {"value": 12, "limit": 9, "limit_kind": kind, "unit": "months", "label": label or _label("notice")}}


def test_s40_a_number_limit_sum_of_a_row_with_a_day_relation_is_withheld_in_the_same_round(jc, monkeypatch):
    _on(monkeypatch)
    _side_d(jc)
    seen, ask = _script([[_numc(), _dayc()]])                       # the number sum is asked first and the day relation after it
    monkeypatch.setattr(helpers_call, "ask_brain", ask)
    job_chain.step_sums(_job9())
    side = json.loads((jc / "jobs" / "job-9.chain.json").read_text())
    lines = [x["result"] for x in side["sums"]]
    assert lines and all("earlier than" in x for x in lines) and not any("12 months" in x for x in lines), lines
    assert [(w["reason"], w["label"]) for w in side["limit_withheld"]] == [("day_relation_stands", _label("notice"))]
    assert side["sums"][0]["result"].startswith("%s: 31 July 2027 (2027-07-31, Saturday) is 92 days (3 months) earlier than 31 October 2027" % _label("last day"))


def test_s40_a_later_round_number_sum_is_withheld_and_an_earlier_one_is_taken_out(jc, monkeypatch):
    _on(monkeypatch)
    _side_d(jc)
    seen, ask = _script([[_numc("at_most")], [_dayc()], [_numc("at_least")]])
    monkeypatch.setattr(helpers_call, "ask_brain", ask)
    job_chain.step_sums(_job9())
    side = json.loads((jc / "jobs" / "job-9.chain.json").read_text())
    assert [x["label"] for x in side["sums"]] == [_label("last day")], side["sums"]
    assert [w["reason"] for w in side["limit_withheld"]] == ["day_relation_stands", "day_relation_stands"], side["limit_withheld"]


def test_s40_a_row_with_no_day_relation_keeps_its_number_sum_to_the_character(jc, monkeypatch):
    _on(monkeypatch)
    _side_d(jc)
    other = _numc("at_most", label="Base rent: months")
    seen, ask = _script([[_dayc(), _numc("at_most"), other]])
    monkeypatch.setattr(helpers_call, "ask_brain", ask)
    job_chain.step_sums(_job9())
    side = json.loads((jc / "jobs" / "job-9.chain.json").read_text())
    got = {x["label"]: x["result"] for x in side["sums"]}
    assert list(got) == [_label("last day"), "Base rent: months"], got
    assert got["Base rent: months"] == C._run_limit(dict(other["args"], standard="Rent is reviewed at most every 9 months"))
    assert len(side["limit_withheld"]) == 1 and side["limit_withheld"][0]["label"] == _label("notice")


def test_s40_at_0_the_number_sum_stands_beside_a_day_form_that_is_not_there(jc, monkeypatch):
    _on(monkeypatch, dates=False)
    _side_d(jc)
    seen, ask = _script([[_numc("at_most")]])
    monkeypatch.setattr(helpers_call, "ask_brain", ask)
    job_chain.step_sums(_job9())
    side = json.loads((jc / "jobs" / "job-9.chain.json").read_text())
    assert [x["label"] for x in side["sums"]] == [_label("notice")] and "limit_withheld" not in side


def _held(monkeypatch, calcs):
    monkeypatch.setenv("CRISSA_FILL_FIX_ROWS", "1")
    monkeypatch.setattr(job_chain, "quote_job", lambda args: True)
    monkeypatch.setattr(job_chain, "held_draft", lambda *a, **k: {"rec": {"calcs": calcs}, "named": ["finding_1"], "round": 0})


def test_s40_the_chains_day_relation_is_carried_into_a_fix_round_and_its_number_sum_is_withheld(jc, monkeypatch):
    _on(monkeypatch)
    _side_d(jc)
    old = dict(_dayc()["args"], limit_kind="on_or_before", standard=STD)             # a held draft made by the S38 form: its kind is dropped when carried
    _held(monkeypatch, [{"args": dict(old, action="limit_check"), "result": "an older sentence"}, {"args": dict(_numc("at_least")["args"], action="limit_check"), "result": "x"}])
    seen, ask = _script([[_numc("at_least")]])                                      # the fix round asks for a number sum of the row
    monkeypatch.setattr(helpers_call, "ask_brain", ask)
    job_chain.step_sums(_job9())
    side = json.loads((jc / "jobs" / "job-9.chain.json").read_text())
    assert [x["result"] for x in side["sums"]] == [R67.replace("Renewal option:", _label("last day") + ":") + ' Standard as printed: "%s".' % STD], side["sums"]
    assert side["sums"][0]["carried"] is True
    assert [w["reason"] for w in side["limit_withheld"]] == ["day_relation_stands"]
    from crissa_bridge import row_block
    placed = row_block.place(side["sums"], [ROW_T, "Base rent"])
    assert list(placed["by_row"]) == [ROW_T] and placed["by_row"][ROW_T][0].startswith("SUM %s -> 31 July 2027" % _label("last day"))


def test_s40_a_carried_day_relation_is_not_made_twice_when_the_fix_round_asks_it_again(jc, monkeypatch):
    _on(monkeypatch)
    _side_d(jc)
    _held(monkeypatch, [{"args": dict(_dayc()["args"], action="limit_check"), "result": "x"}])
    seen, ask = _script([[_dayc("2027-10-31", "2027-07-31")]])
    monkeypatch.setattr(helpers_call, "ask_brain", ask)
    job_chain.step_sums(_job9())
    side = json.loads((jc / "jobs" / "job-9.chain.json").read_text())
    assert len(side["sums"]) == 1 and side["sums"][0]["carried"] is True


def test_s40_with_the_switch_off_nothing_is_carried(jc, monkeypatch):
    _on(monkeypatch, dates=False)
    _side_d(jc)
    _held(monkeypatch, [{"args": dict(_dayc()["args"], action="limit_check"), "result": "x"}])
    seen, ask = _script([[]])
    monkeypatch.setattr(helpers_call, "ask_brain", ask)
    job_chain.step_sums(_job9())
    side = json.loads((jc / "jobs" / "job-9.chain.json").read_text())
    assert side["sums"] == []


# ================================================================== S41: a refused day ask may be asked again; the words put the day form first
def _forms_script(first, second):
    return _script([[first], [second]])


def _chain_side(jc):
    return json.loads((jc / "jobs" / "job-9.chain.json").read_text())


def test_s41_the_r69_refused_day_ask_with_a_kind_does_not_make_its_days_held_and_the_right_ask_runs(jc, monkeypatch):
    """r69B1-lease-2 job-3: the pair with limit_kind at_least was refused; the same pair clean one round later was dropped as a repeat."""
    _on(monkeypatch)
    _side_d(jc)
    label = "Renewal option: last day for notice \u2014 limit check against 9 months before term ends"
    bad = {"label": label, "action": "limit_check", "args": {"value_date": "2027-07-31", "limit_date": "2027-10-31", "limit_kind": "at_least", "value_unit": "date", "limit_unit": "date"}}
    good = {"label": "Renewal option: last day for notice \u2014 gap between lease last day (31 July 2027) and firm standard (9 months before Expiration Date = 31 October 2027)",
            "action": "limit_check", "args": {"value_date": "2027-07-31", "limit_date": "2027-10-31", "label": "Renewal option: last day for notice \u2014 lease last day vs firm standard last day"}}
    seen, ask = _forms_script(bad, good)
    monkeypatch.setattr(helpers_call, "ask_brain", ask)
    job_chain.step_sums(_job9())
    side = _chain_side(jc)
    assert len(side["sums"]) == 1 and "earlier than" in side["sums"][0]["result"], side["sums"]
    assert not side.get("limit_repeats"), side.get("limit_repeats")
    assert not side.get("limit_unproven_keys"), side.get("limit_unproven_keys")


def test_s41_the_refusal_reason_reaches_the_did_not_run_text_of_the_next_round(jc, monkeypatch):
    _on(monkeypatch)
    _side_d(jc)
    seen, ask = _forms_script(_dayc(l="2027-10-31") | {"args": dict(_dayc()["args"], limit_kind="at_least")}, _dayc())
    monkeypatch.setattr(helpers_call, "ask_brain", ask)
    job_chain.step_sums(_job9())
    assert len(seen) >= 2
    assert "DID NOT RUN" in seen[1] and "a day comparison takes two days and nothing else, and this one holds a limit_kind" in seen[1], seen[1][-900:]
    assert "DID NOT RUN" not in seen[0]


@pytest.mark.parametrize("bad_args,reason", [
    ({"value": 12, "limit": 9}, "a limit sum holds numbers or days, and this one holds both"),
    ({"limit_date": ""}, "no day (limit_date)"),
])
def test_s41_the_other_form_refusals_are_told_too_and_leave_no_held_key(jc, monkeypatch, bad_args, reason):
    _on(monkeypatch)
    _side_d(jc)
    bad = {"label": _label("last day"), "action": "limit_check", "args": dict(_dayc()["args"], **bad_args)}
    seen, ask = _forms_script(bad, _dayc())
    monkeypatch.setattr(helpers_call, "ask_brain", ask)
    job_chain.step_sums(_job9())
    side = _chain_side(jc)
    assert reason in seen[1], seen[1][-900:]
    assert not side.get("limit_unproven_keys")
    assert len(side["sums"]) == 1 and "earlier than" in side["sums"][0]["result"]


def test_s41_a_day_that_is_no_day_of_the_documents_is_still_filed_as_held(jc, monkeypatch):
    """Only a refusal for the FORM is told and left open; a day the documents do not hold stays an unproven key, as before."""
    _on(monkeypatch)
    _side_d(jc)
    seen, ask = _forms_script(_dayc("2027-01-02", "2027-10-31"), _dayc("2027-01-02", "2027-10-31"))
    monkeypatch.setattr(helpers_call, "ask_brain", ask)
    job_chain.step_sums(_job9())
    side = _chain_side(jc)
    assert side.get("limit_unproven_keys") and side.get("limit_repeats") == 1 and not side.get("sums")


def test_s41_a_form_refusal_at_0_is_as_before(jc, monkeypatch):
    _on(monkeypatch, dates=False)
    _side_d(jc)
    bad = {"label": _label("last day"), "action": "limit_check", "args": dict(_dayc()["args"], limit_kind="at_least")}
    seen, ask = _forms_script(bad, bad)
    monkeypatch.setattr(helpers_call, "ask_brain", ask)
    job_chain.step_sums(_job9())
    assert "DID NOT RUN" not in "".join(seen)


# ---- the words: the day form first
TWO_FORMS = ("A row's limit sum takes one of two forms.",)


def test_s41_at_1_the_limit_text_reads_the_day_form_before_the_number_form(monkeypatch):
    _on(monkeypatch)
    s = job_chain._sums_system()
    t = review_limits.LIMIT_DATES_TEXT
    assert s.endswith(t) and t.startswith(" A row's limit sum takes one of two forms.")
    assert t.index("a day") < t.index("an amount or a length") < t.index("limit_kind")
    assert s.index("value_date") < s.index("limit_kind") and s.index("compares two days") < s.index("at_most")
    assert review_limits.LIMIT_SUMS_TEXT in t and t.rstrip().endswith("One row, one limit sum, in one form.")
    assert "which day is earlier and by how much" in t and "the answer the fill reads against the printed standard for that row" in t


def test_s41_the_new_day_words_hold_no_negation_and_no_pronoun_and_the_tool_line_says_compares(monkeypatch):
    _on(monkeypatch)
    t = review_limits.LIMIT_DATES_TEXT
    new = t.replace(review_limits.LIMIT_SUMS_TEXT, " ")                       # the base number text is quoted to the character and is not new
    assert not FORBIDDEN.search(new), (FORBIDDEN.search(new).group(0), new)
    assert "compares two days" in C.LIMIT_DATES_TOOL_TEXT and "relates" not in C.LIMIT_DATES_TOOL_TEXT and not FORBIDDEN.search(C.LIMIT_DATES_TOOL_TEXT)
    assert "compares two days" in C.tools()[0]["function"]["description"]


def test_s41_at_0_the_limit_text_is_the_base_to_the_character(monkeypatch):
    _on(monkeypatch, dates=False)
    gold = json.loads(GOLDEN.read_text())
    assert job_chain._sums_system() == gold["sums_system"] and review_limits.LIMIT_SUMS_TEXT == gold["limit_sums_text"]
    assert json.dumps(C.tools(), sort_keys=True) == json.dumps(gold["tools"], sort_keys=True)
