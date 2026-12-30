"""25 Dec (build 31, wave 11, S10 limit-direction): the kinds of a limit sum read as the standard reads, and a contradiction makes no verdict.

r39 (arm B) gave the lease's printed standard 'More than 12 months of the term remain at the date of review' limit_kind 'most' in 8 of 16 sums
and 'least' in the other 8, same figures: the 'most' line read '19 months is 7 months over the limit: outside the limit' and the fill copied
it. The kinds now are at_most, at_least, more_than, less_than (what satisfies the standard); the older most / least are still accepted;
a value on the limit is OUTSIDE for the strict kinds; one row's figures with two opposite kinds make neither sum. Values copied from r39."""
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
import test_limit_sum_20261224 as LS  # noqa: E402
import test_review_loop_20261214 as RL  # noqa: E402
from test_job_chain_20261216 import jc  # noqa: E402,F401
from crissa_bridge import calculate_call as C, helpers_call, job_chain, local_docs, review_call, review_limits, template_fill  # noqa: E402


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("CRISSA_CALCULATE_TOOL", "1")
    for k in ("CRISSA_FILL_LIMIT_SUMS", "CRISSA_REVIEW_LIMIT_CALL", "CRISSA_FILL_DATE_SUMS", "CRISSA_REVIEW_DATE", "CRISSA_FILL_CALC_BY_STRUCTURE"):
        monkeypatch.delenv(k, raising=False)
    for m in (C, local_docs, template_fill, review_call):
        m.note_asker("bau", True)


def _line(**a):
    return C._run_limit(dict({"label": "Term remaining"}, **a))


# ------------------------------------------------------------------ (1) the kinds
def test_more_than_12_months_with_19_months_left_is_inside():
    t = _line(value=19, limit=12, limit_kind="more_than", unit="months")
    assert "Limit: more than 12 months. Value: 19 months." in t and "19 months is 7 months over the limit: inside the limit." in t


def test_more_than_12_months_with_12_months_left_is_outside_and_says_why():
    t = _line(value=12, limit=12, limit_kind="more_than", unit="months")
    assert "exactly on the limit" in t and "asks for a value over the limit" in t and t.endswith("outside the limit.") and ": inside the limit" not in t


def test_less_than_mirrors_it():
    assert "inside the limit" in _line(value=5, limit=12, limit_kind="less_than", unit="days")
    t = _line(value=12, limit=12, limit_kind="less_than", unit="days")
    assert "outside the limit" in t and "asks for a value under the limit" in t
    assert "outside the limit" in _line(value=13, limit=12, limit_kind="less_than", unit="days")


@pytest.mark.parametrize("kind,value,inside", [("at_most", 12, True), ("at_most", 13, False), ("at_least", 12, True), ("at_least", 11, False)])
def test_at_most_and_at_least_keep_a_value_on_the_limit_inside(kind, value, inside):
    r = C.calc_limit(value, 12, kind, "", "months", "months")
    assert r["inside"] is inside


def test_the_older_words_read_as_before_and_print_as_before():
    assert C.calc_limit(60, 60, "most")["inside"] is True and C.calc_limit(61, 60, "most")["inside"] is False
    assert C.calc_limit(60, 60, "least")["inside"] is True and C.calc_limit(59, 60, "least")["inside"] is False
    t = _line(value=45, limit=60, limit_kind="most", unit="days")
    assert t.startswith("Term remaining: Limit: at most 60 days. Value: 45 days. 45 days is 15 days under the limit: inside the limit.")
    assert _line(value=45, limit=60, limit_kind="least", unit="days").startswith("Term remaining: Limit: at least 60 days.")
    assert _line(value=45, limit=60, limit_kind="at_most", unit="days") == t


def test_a_word_that_is_no_kind_is_a_plain_stop():
    with pytest.raises(RuntimeError):
        _line(value=1, limit=2, limit_kind="roughly", unit="days")


def test_the_time_relation_carries_the_strict_kinds():
    # 10 Business Days against 10 calendar days: 10 calendar days hold 6 to 8 Business Days, so strictly more than 10 Business Days is never met
    r = C.calc_limit(10, 10, "more_than", "", "days", "Business Days")
    assert r["relation"] == "time" and r["inside"] is False
    r = C.calc_limit(21, 10, "more_than", "", "days", "Business Days")
    assert r["inside"] is True
    r = C.calc_limit(10, 10, "less_than", "", "Business Days", "Business Days")
    assert r["inside"] is False


def test_the_tool_offers_the_four_kinds_and_names_them_in_the_text(monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_LIMIT_SUMS", "1")
    t = C.tools()
    lk = json.dumps(t)
    assert '"enum": ["at_most", "at_least", "more_than", "less_than"]' in lk
    monkeypatch.setenv("CRISSA_FILL_LIMIT_SUMS", "1")
    assert "more_than" in review_limits.LIMIT_SUMS_TEXT and '"most" when' not in review_limits.LIMIT_SUMS_TEXT


# ------------------------------------------------------------------ (4) singular
def test_a_gap_of_one_is_told_in_the_units_singular_form():
    t = _line(value=2, limit=3, limit_kind="at_most", unit="years")
    assert "2 years is 1 year under the limit" in t and "1 years" not in t
    t = _line(value=12, limit=11, limit_kind="at_most", value_unit="Business Days", limit_unit="Business Days")
    assert "1 Business Day over the limit" in t
    assert "2 years is 2 years" not in _line(value=3, limit=1, limit_kind="at_most", unit="years")


# ------------------------------------------------------------------ (2) a contradiction makes no verdict
TERM = "More than 12 months of the term remain at the date of review"


def _term_template(jc):
    RL._xlsx(jc / "documents" / "lease.xlsx", {"Lease": [["Clause", "Text"], ["2.1", "The term ends in nineteen (19) months"]]})
    RL._xlsx(jc / "documents" / "issues.xlsx", {"Issues": [
        ["#", "Checklist item", "Standard of the firm", "Clause reference", "Finding"],
        [1, "Term remaining", TERM, "{{clause_1}}", "{{finding_1}}"]]})
    return {"jobs": [{"document": "lease.xlsx", "brief": "the term", "calculate": True}], "template": "issues.xlsx", "output_name": "issues"}


def _brain(seen, calcs):
    def ask(messages, *, timeout, max_tokens):
        system, user = messages[0]["content"], messages[1]["content"]
        if system.startswith("You are a careful reader"):
            return json.dumps({"facts": [{"fact": "Term remaining", "figure": "nineteen (19) months", "place": "Lease!B2", "quote": "nineteen (19) months"}],
                               "calcs": [], "not_found": []})
        if system.startswith("You prepare the calculations"):
            seen.setdefault("sums", []).append(user)
            return json.dumps({"calcs": calcs if len(seen["sums"]) == 1 else []})
        seen.setdefault("fill", []).append(user)
        return json.dumps({"values": {"finding_1": "Clause 2.1: 19 months remain.", "clause_1": "2.1"}})
    return ask


def _c(kind, value=19):
    return {"label": "Term remaining", "action": "limit_check", "args": {"value": value, "limit": 12, "limit_kind": kind, "unit": "months"}}


def _run(jc, monkeypatch, calcs):
    monkeypatch.setenv("CRISSA_FILL_LIMIT_SUMS", "1")
    seen: dict = {}
    monkeypatch.setattr(helpers_call, "ask_brain", _brain(seen, calcs))
    jid, _j = JC._run(_term_template(jc))
    return json.loads((jc / "jobs" / (jid + ".chain.json")).read_text()), seen


def test_two_sums_of_one_row_with_opposite_kinds_make_no_sum_and_are_counted(jc, monkeypatch):
    d, seen = _run(jc, monkeypatch, [_c("more_than"), _c("at_most")])
    assert not [s for s in d.get("sums") or [] if s.get("limit_key")]
    assert d["limit_proof"]["reasons"].get("two sums for one row point opposite ways") == 1
    assert d["limit_contradicted"] and len(d["limit_unproven_keys"]) == 2
    assert "outside the limit" not in seen["fill"][0] and "inside the limit" not in seen["fill"][0]


def test_the_old_words_count_for_the_direction_too(jc, monkeypatch):
    d, seen = _run(jc, monkeypatch, [_c("more_than"), _c("most")])
    assert not [s for s in d.get("sums") or [] if s.get("limit_key")] and d["limit_contradicted"]


def test_two_sums_that_agree_in_direction_are_not_a_contradiction(jc, monkeypatch):
    d, seen = _run(jc, monkeypatch, [_c("more_than"), _c("at_least")])
    assert len([s for s in d["sums"] if s.get("limit_key")]) == 2 and not d.get("limit_contradicted")


def test_other_figures_for_the_same_row_are_not_a_contradiction(jc, monkeypatch):
    d, seen = _run(jc, monkeypatch, [_c("more_than"), _c("at_most", value=18)])
    assert not d.get("limit_contradicted")


def test_a_held_sum_and_a_later_opposite_one_make_neither(monkeypatch):
    d = {"sums": [{"label": "Term remaining", "result": "x", "limit_key": "19.0|12.0|more_than|months|none|none|row:0"}], "row_index": [{"title": "Term remaining"}]}
    monkeypatch.setenv("CRISSA_FILL_LIMIT_SUMS", "1")
    out = job_chain._limit_disagree(d, [_c("at_most")])
    assert out == [] and d["sums"] == [] and d["limit_contradicted"]


def test_switch_off_nothing_is_dropped():
    d = {"sums": [], "row_index": [{"title": "Term remaining"}]}
    cs = [_c("more_than"), _c("at_most")]
    assert job_chain._limit_disagree(d, cs) is cs and "limit_contradicted" not in d
