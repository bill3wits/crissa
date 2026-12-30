"""b31 S65: the limit direction (CRISSA_FILL_LIMIT_DIRECTION=1) acts only on a REVERSED direction.

A sum runs with the row's kind only when the listed kind and the row's kind point opposite ways (at_most / less_than against at_least / more_than).
A difference of strictness alone (at_least against more_than, at_most against less_than) keeps the listed kind and is recorded
(limit_direction_strictness). A sum whose value unit is not its limit's unit, as the calculator reads them, keeps the listed kind too and is
recorded (limit_direction_unit). The would lines at report say the same three things. At 0 and at report every ask equals the base.
Invented text only; the values are copied from the stored invented runs.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_limit_direction_20261226 as LD  # noqa: E402
import test_limit_direction_act_20261226 as ACT  # noqa: E402
from test_job_chain_20261216 import jc  # noqa: E402,F401  (the fixture)
from test_row_block_20261224 import law  # noqa: E402,F401  (the fixture)
from crissa_bridge import calculate_call, job_chain  # noqa: E402

SW = "CRISSA_FILL_LIMIT_DIRECTION"
EST = "Estoppel certificates"
EST_STD = "Tenant answers within at least 10 Business Days"
BASE_STD = "no yearly increase of more than 3 percent"


def _state(kind, title="Liability cap", std=ACT.STD, limit=12, unit="months"):
    return {"row_index": [{"title": title, "standard": std}],
            "limit_direction": [ACT._rec(title, std, [{"limit": limit, "limit_unit": unit, "kind": kind, "why": ""}])], "limit_direction_unjudged": []}


def _sum(label, value, limit, kind, vu="months", lu="months"):
    return {"label": label, "action": "limit_check", "args": {"value": value, "limit": limit, "limit_kind": kind, "value_unit": vu, "limit_unit": lu}}


# ------------------------------------------------------------------ the calculator's own unit reading, as a question
def test_the_calculator_says_when_a_sums_two_units_differ():
    f = calculate_call.limit_units_differ
    assert f({"value_unit": "days", "limit_unit": "Business Days"})
    assert f({"value_unit": "days", "limit_unit": "months"})
    assert f({"unit": "days", "limit_unit": "months"})
    assert not f({"value_unit": "months", "limit_unit": "months"})
    assert not f({"unit": "days"})
    assert not f({"value_unit": "dollars per claim", "limit_unit": "dollars"})
    assert not f({"value_unit": "percent of the monthly fee", "limit_unit": "percent"})
    assert not f({"value": 3, "limit": 4})                      # no unit given: nothing says they differ


# ------------------------------------------------------------------ 1: a reversal acts, a strictness-only difference does not
@pytest.mark.parametrize("listed,row", [("at_most", "at_least"), ("at_most", "more_than"), ("less_than", "at_least"), ("less_than", "more_than"),
                                       ("at_least", "at_most"), ("at_least", "less_than"), ("more_than", "at_most"), ("more_than", "less_than"),
                                       ("most", "at_least"), ("least", "less_than")])
def test_at_one_a_reversed_direction_runs_with_the_rows_kind(monkeypatch, listed, row):
    monkeypatch.setenv(SW, "1")
    d = _state(row)
    c = _sum(ACT.LIAB, 3, 12, listed)
    assert job_chain._limit_direction_apply(d, [c]) == [c]
    assert c["args"]["limit_kind"] == row and d["limit_direction_applied"][0]["used"] == row
    assert "limit_direction_strictness" not in d and "limit_direction_unit" not in d


@pytest.mark.parametrize("listed,row", [("at_least", "more_than"), ("more_than", "at_least"), ("at_most", "less_than"), ("less_than", "at_most"),
                                       ("least", "more_than"), ("most", "less_than")])
def test_at_one_a_difference_of_strictness_alone_keeps_the_listed_kind_and_is_recorded(monkeypatch, listed, row):
    monkeypatch.setenv(SW, "1")
    d = _state(row, EST, EST_STD, 10, "Business Days")
    c = _sum("Estoppel certificates: 15 vs 10", 15, 10, listed, "Business Days", "Business Days")
    before = json.loads(json.dumps(c))
    assert job_chain._limit_direction_apply(d, [c]) == [] and c == before
    assert "limit_direction_applied" not in d and "_limit_kind_listed" not in c
    assert d["limit_direction_strictness"] == [{"label": "Estoppel certificates: 15 vs 10", "row": EST, "listed": job_chain._limit_direction().canon(listed), "derived": row}]


# ------------------------------------------------------------------ 2: no acting across units
@pytest.mark.parametrize("vu,lu", [("days", "Business Days"), ("calendar days", "Business Days"), ("days", "months"), ("months", "days"), ("weeks", "months")])
def test_at_one_a_sum_whose_units_differ_keeps_the_listed_kind_even_when_the_direction_is_reversed(monkeypatch, vu, lu):
    monkeypatch.setenv(SW, "1")
    d = _state("at_most", "Renewal option", "notice up to 9 months before the term ends", 9, "months")
    c = _sum("Renewal option: 92 days vs 9 months", 92, 9, "at_least", vu, lu)
    before = json.loads(json.dumps(c))
    assert job_chain._limit_direction_apply(d, [c]) == [] and c == before and "limit_direction_applied" not in d
    assert d["limit_direction_unit"] == [{"label": "Renewal option: 92 days vs 9 months", "row": "Renewal option", "value_unit": vu, "limit_unit": lu}]
    assert "limit_direction_strictness" not in d


def test_at_one_units_that_are_the_same_once_a_qualifier_is_set_aside_or_that_are_not_given_still_act(monkeypatch):
    monkeypatch.setenv(SW, "1")
    d = _state("at_most", "Base rent", BASE_STD, 3, "percent")
    d["row_index"] = [{"title": "Base rent", "standard": BASE_STD}]
    for vu, lu in (("percent of the monthly fee", "percent"), ("", ""), ("percent", "")):
        c = _sum("Base rent: 4 vs 3", 4, 3, "at_least", vu, lu)
        assert job_chain._limit_direction_apply(dict(d), [c]) == [c] and c["args"]["limit_kind"] == "at_most"


# ------------------------------------------------------------------ at 1 the result line of a kept kind is the report line
def test_at_one_a_strictness_only_sum_has_the_very_line_it_has_at_report(law, monkeypatch):
    def liab_more(n, title, std):
        return {"limits": [LD._entry(12, "months", 18, 3, False)]} if title == "Liability cap" else {"limits": []}
    lines = {}
    for v in ("report", "1"):
        monkeypatch.setenv(SW, v)
        LD._wrap(monkeypatch, liab_more)
        _r, side, _st = LD._first(law, monkeypatch, [LD._calc("least")])
        lines[v] = ([s["result"] for s in side["sums"] if "Limit:" in s["result"]], side.get("limit_direction_would"))
        if v == "1":
            assert side["limit_direction_strictness"] == [{"label": ACT.LIAB, "row": "Liability cap", "listed": "at_least", "derived": "more_than"}]
            assert "limit_direction_applied" not in side
    assert lines["1"][0] == lines["report"][0] and "Kind used" not in lines["1"][0][0]


# ------------------------------------------------------------------ 3: the would lines say the same three things
def test_the_would_line_names_a_reversal_a_strictness_difference_and_a_unit_difference_apart():
    m = LD.need()
    r = [ACT._rec(EST, EST_STD, [{"limit": 10, "limit_unit": "Business Days", "kind": "at_least", "why": ""}])]
    base = {"label": "x", "title": EST, "value": 15.0, "limit": 10.0}
    assert m.would(r, [], dict(base, kind="at_most"))["would"] == "would_override"
    assert m.would(r, [], dict(base, kind="less_than"))["would"] == "would_override"
    assert m.would(r, [], dict(base, kind="more_than"))["would"] == "strictness"
    assert m.would(r, [], dict(base, kind="at_least"))["would"] == "agree"
    assert m.would(r, [], dict(base, kind="at_most", value_unit="days", limit_unit="Business Days"))["would"] == "unit"
    assert m.would(r, [], dict(base, kind="more_than", value_unit="days", limit_unit="Business Days"))["would"] == "unit"
    assert m.would(r, [], dict(base, kind="at_least", value_unit="days", limit_unit="Business Days"))["would"] == "agree"
    assert m.would(r, [], dict(base, kind="at_most", value_unit="months", limit_unit="months"))["would"] == "would_override"


def test_the_job_writes_the_unit_and_strictness_would_lines_at_report(law, monkeypatch):
    monkeypatch.setenv(SW, "report")
    LD._wrap(monkeypatch, LD._liab)
    c = LD._calc("more_than")
    c["args"]["limit_unit"] = "months"
    _r, side, _st = LD._first(law, monkeypatch, [c])
    assert [x["would"] for x in side["limit_direction_would"]] == ["strictness"]
    c2 = LD._calc("most")
    c2["args"]["value_unit"] = "days"
    _r, side, _st = LD._first(law, monkeypatch, [c2])
    assert [x["would"] for x in side["limit_direction_would"]] == ["unit"]


# ------------------------------------------------------------------ the prior guard acts on a reversal only, and not across units
def test_the_prior_guard_does_not_pick_a_side_when_the_units_differ(monkeypatch):
    monkeypatch.setenv(SW, "1")
    monkeypatch.setenv("CRISSA_FILL_LIMIT_SUMS", "1")
    d, fresh, first_key, fresh_key = ACT._guard_state()
    fresh["args"]["value_unit"] = "days"
    fresh_key = job_chain._limit_key_for(fresh, d)
    fk, _ = job_chain._limit_figures_key(fresh_key)
    d["limit_prior"] = {fk: {"key": first_key, "dir": "upper", "label": ACT.LIAB, "result": "Limit: at most 12 months. first"}}
    out = job_chain._limit_prior_refuse(d, [fresh])
    assert out == [] and d["limit_contradicted"] and "limit_prior_replaced" not in d          # today's road: both go
