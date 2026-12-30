"""b31 S60: the limit direction's acting road (CRISSA_FILL_LIMIT_DIRECTION=1) and the three data mends (report and 1).

The mends: (a) an answered entry whose limit is no figure of the row's printed standard is unknown ('limit not printed') and never a kind;
(b) a number limit sum whose label names no row is counted 'no_row' (not unknown) and keeps today's road; (c) every number limit sum the
8-calculation cap cuts gets a would line marked cut.
The acting road: a number limit sum of a row whose derived kind matches its limit RUNS with the row's kind, the brain's own kind kept beside
it (limit_direction_applied), the result line saying so; the prior guard keeps the sum that agrees with the row's kind; unknown = today.
At 0 and at report every ask equals the base to the character.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_limit_direction_20261226 as LD  # noqa: E402
import test_law_quote_20261224 as LQ  # noqa: E402
import test_row_block_20261224 as RB  # noqa: E402
from test_job_chain_20261216 import jc  # noqa: E402,F401  (the fixture)
from test_row_block_20261224 import law  # noqa: E402,F401  (the fixture)
from crissa_bridge import job_chain  # noqa: E402

SW = "CRISSA_FILL_LIMIT_DIRECTION"
GOLDEN = ROOT / "tests" / "fixtures" / "limit_direction_act_asks_base_20261226.json"        # captured from the BASE code (a wrong-kind listing, every ask)
LIAB = RB.LIABILITY
NOTE = " Kind used: at least, worked out once for this row from its printed standard (the listing gave at most)."


def need():
    return LD.need()


STD = "Cap of no less than 12 months of fees paid or payable"


def _rec(title, standard, entries):
    return {"row": 1, "title": title, "standard": standard, "limits": entries, "asked_at": 1.0}


# ------------------------------------------------------------------ 1(a): only a printed figure gets a kind
def test_a_limit_the_printed_standard_does_not_hold_is_unknown_limit_not_printed_and_never_a_kind():
    m = need()
    v = {"title": "Estoppel certificates", "standard": "Tenant answers within at least 10 Business Days"}
    obj = {"items": [{"n": 1, "limits": [LD._entry(10, "Business Days", 15, 5, True), LD._entry(0, "days", 0, 1, True, "days of silence treated as agreement")]}]}
    recs, unj = m.read_answer(obj, [v], [12], 1.0)
    assert unj == []
    ten, zero = recs[0]["limits"]
    assert ten["kind"] == "at_least" and ten["why"] == ""
    assert zero["kind"] == "unknown" and zero["why"] == "limit not printed"
    assert m.kind_for(recs, [], "Estoppel certificates", 0.0) == ("unknown", "limit not printed")
    assert m.kind_for(recs, [], "Estoppel certificates", 10.0) == ("at_least", "")


def test_a_stored_record_with_a_kind_on_an_unprinted_limit_is_read_as_unknown_too():
    m = need()
    r = [_rec("Estoppel certificates", "Tenant answers within at least 10 Business Days",
              [{"limit": 0, "limit_unit": "days", "kind": "at_most", "why": ""}, {"limit": 10, "limit_unit": "Business Days", "kind": "at_least", "why": ""}])]
    assert m.kind_for(r, [], "Estoppel certificates", 0.0) == ("unknown", "limit not printed")
    assert m.kind_for(r, [], "Estoppel certificates", 10.0) == ("at_least", "")


def test_a_percent_and_a_number_with_a_sign_are_printed_figures_by_the_same_reader_the_ask_uses():
    m = need()
    r = [_rec("Base rent increase", "no yearly increase of more than 3 percent", [{"limit": 3, "limit_unit": "percent", "kind": "at_most", "why": ""}])]
    assert m.kind_for(r, [], "Base rent increase", 3.0) == ("at_most", "")


# ------------------------------------------------------------------ 1(b): a sum whose label names no row is 'no_row'
def test_a_sum_that_names_no_row_is_counted_no_row_and_not_unknown():
    m = need()
    r = [_rec("Liability cap", STD, [{"limit": 12, "limit_unit": "months", "kind": "at_least", "why": ""}])]
    w = m.would(r, [], {"label": "Operating expenses: controllable cap 4% vs 5%", "title": None, "value": 4.0, "limit": 5.0, "kind": "at_most"})
    assert w["would"] == "no_row" and w["row"] is None and w["why"] == "the sum names no row of the checklist"
    w2 = m.would(r, [], {"label": "x", "title": "Nothing", "value": 4.0, "limit": 5.0, "kind": "at_most"})
    assert w2["would"] == "unknown"                    # a row that was never asked stays unknown


def test_at_report_a_sum_with_no_row_runs_as_listed_and_the_line_says_no_row(law, monkeypatch):
    monkeypatch.setenv(SW, "report")
    LD._wrap(monkeypatch, LD._liab)
    other = {"label": "Zebra pens: 3 months vs 12", "action": "limit_check", "args": {"value": 3, "limit": 12, "limit_kind": "most", "value_unit": "months", "limit_unit": "months"}}
    _r, side, _st = LD._first(law, monkeypatch, [other])
    assert [x["would"] for x in side["limit_direction_would"]] == ["no_row"]


# ------------------------------------------------------------------ 1(c): the cap's cut sums get a would line, marked cut
def test_a_number_limit_sum_the_cap_cuts_gets_a_would_line_marked_cut(law, monkeypatch):
    monkeypatch.setenv(SW, "report")
    LD._wrap(monkeypatch, LD._liab)
    fillers = [{"label": "Filler %d" % i, "action": "expr", "args": {"expression": "%d * 3" % (i + 2)}} for i in range(job_chain.MAX_CALCS)]
    _r, side, _st = LD._first(law, monkeypatch, fillers + [LD._calc("most")])
    w = side["limit_direction_would"]
    assert len(w) == 1 and w[0]["cut"] is True and w[0]["would"] == "would_override" and w[0]["row_kind"] == "at_least" and w[0]["round"] == 1
    assert not any(LIAB == s["label"] for s in side["sums"])             # it never ran; only the record is new


def test_a_sum_that_was_not_cut_has_no_cut_mark(law, monkeypatch):
    monkeypatch.setenv(SW, "report")
    LD._wrap(monkeypatch, LD._liab)
    _r, side, _st = LD._first(law, monkeypatch, [LD._calc("most")])
    assert "cut" not in side["limit_direction_would"][0]


# ------------------------------------------------------------------ 2: the acting road
def test_at_one_a_sum_listed_the_wrong_way_runs_with_the_rows_kind_and_both_are_kept(law, monkeypatch):
    monkeypatch.setenv(SW, "1")
    seen, _b = LD._wrap(monkeypatch, LD._liab)
    _r, side, st = LD._first(law, monkeypatch, [LD._calc("most")])
    assert st["state"] == "done" and "limit_direction_not_built" not in side and len(seen["dir"]) == 1
    res = [s["result"] for s in side["sums"] if "Limit:" in s["result"]]
    assert len(res) == 1 and "Limit: at least 12 months. Value: 3 months. 3 months is 9 months under the limit: outside the limit." in res[0]
    assert res[0].endswith(NOTE), res[0]
    assert side["limit_direction_applied"] == [{"label": LIAB, "row": "Liability cap", "listed": "at_most", "used": "at_least"}]
    assert "|at_least|" in [s for s in side["sums"] if "Limit:" in s["result"]][0]["limit_key"]
    assert [x["would"] for x in side["limit_direction_would"]] == ["would_override"]          # the would line still names the listed kind


def test_at_one_a_sum_that_agrees_runs_untouched_and_nothing_is_applied(law, monkeypatch):
    monkeypatch.setenv(SW, "1")
    LD._wrap(monkeypatch, LD._liab)
    _r, side, _st = LD._first(law, monkeypatch, [LD._calc("least")])
    res = [s["result"] for s in side["sums"] if "Limit:" in s["result"]][0]
    assert "Kind used" not in res and "limit_direction_applied" not in side
    assert "Limit: at least 12 months. Value: 3 months." in res


def test_at_report_the_wrong_listing_still_runs_as_listed_and_nothing_is_applied(law, monkeypatch):
    monkeypatch.setenv(SW, "report")
    LD._wrap(monkeypatch, LD._liab)
    _r, side, _st = LD._first(law, monkeypatch, [LD._calc("most")])
    res = [s["result"] for s in side["sums"] if "Limit:" in s["result"]][0]
    assert "Limit: at most 12 months." in res and "Kind used" not in res and "limit_direction_applied" not in side


def _apply_state():
    return {"row_index": [{"title": "Liability cap", "standard": STD}, {"title": "Muddled", "standard": "no more than 7 days"}],
            "limit_direction": [_rec("Liability cap", STD, [{"limit": 12, "limit_unit": "months", "kind": "at_least", "why": ""}]),
                                _rec("Muddled", "no more than 7 days", [{"limit": 7, "limit_unit": "days", "kind": "unknown", "why": "both examples stand on one side of the limit"}])],
            "limit_direction_unjudged": []}


def test_at_one_a_sum_whose_row_has_no_kind_or_whose_limit_does_not_match_or_that_names_no_row_runs_as_today(monkeypatch):
    monkeypatch.setenv(SW, "1")
    d = _apply_state()
    other_limit = json.loads(json.dumps(LD._calc("most")))
    other_limit["args"]["limit"] = 24                          # the row's answer holds 12 only
    no_row = {"label": "Zebra pens: 3 months vs 12", "action": "limit_check", "args": {"value": 3, "limit": 12, "limit_kind": "most"}}
    no_kind = {"label": "Muddled: 5 days vs 7", "action": "limit_check", "args": {"value": 5, "limit": 7, "limit_kind": "most"}}
    junk = json.loads(json.dumps(LD._calc("sideways")))
    day = {"label": LIAB, "action": "limit_check", "args": {"value_date": "2026-01-02", "limit_date": "2026-01-09"}}
    calcs = [other_limit, no_row, no_kind, junk, day]
    before = json.loads(json.dumps(calcs))
    assert job_chain._limit_direction_apply(d, calcs) == [] and calcs == before and "limit_direction_applied" not in d
    monkeypatch.setenv(SW, "report")
    right = json.loads(json.dumps(LD._calc("most")))
    assert job_chain._limit_direction_apply(d, [right]) == [] and right["args"]["limit_kind"] == "most"


def test_the_sum_repair_road_applies_the_rows_kind_too(law, monkeypatch):
    """The repair road shares the one function that applies a kind: a sum listed there the wrong way is run with the row's kind."""
    monkeypatch.setenv(SW, "1")
    d = {"row_index": [{"title": "Liability cap", "standard": STD}],
         "limit_direction": [_rec("Liability cap", STD, [{"limit": 12, "limit_unit": "months", "kind": "at_least", "why": ""}])], "limit_direction_unjudged": []}
    c = json.loads(json.dumps(LD._calc("most")))
    job_chain._limit_direction_apply(d, [c])
    assert c["args"]["limit_kind"] == "at_least" and d["limit_direction_applied"][0]["listed"] == "at_most"
    src = Path(job_chain.__file__).read_text()
    assert src.count("_limit_direction_apply(d, calcs") >= 2      # the sums step and the sum repair both call it


def test_two_listings_of_one_row_that_now_run_with_one_kind_are_no_disagreement(law, monkeypatch):
    monkeypatch.setenv(SW, "1")
    LD._wrap(monkeypatch, LD._liab)
    _r, side, _st = LD._first(law, monkeypatch, [LD._calc("most"), LD._calc("at_least")])
    assert not side.get("limit_contradicted") and not side.get("limit_prior_refused")
    assert len([s for s in side["sums"] if "Limit:" in s["result"]]) == 1
    monkeypatch.setenv(SW, "report")
    _r, side0, _st = LD._first(law, monkeypatch, [LD._calc("most"), LD._calc("at_least")])
    assert side0.get("limit_contradicted")                    # the base road: the two listings cancel each other


# ------------------------------------------------------------------ the prior guard judged against the row's kind
def _guard_state(row_kind_present=True, first_dir="upper"):
    d = {"row_index": [{"title": "Liability cap", "standard": STD}], "limit_prior": {}, "sums": [],
         "limit_direction": [_rec("Liability cap", STD, [{"limit": 12, "limit_unit": "months", "kind": "at_least", "why": ""}])] if row_kind_present else [],
         "limit_direction_unjudged": []}
    fresh = json.loads(json.dumps(LD._calc("least")))
    fresh_key = job_chain._limit_key_for(fresh, d)
    first_key = fresh_key.replace("|least|", "|most|" if first_dir == "upper" else "|least|")
    fk, _ = job_chain._limit_figures_key(fresh_key)
    d["limit_prior"] = {fk: {"key": first_key, "dir": first_dir, "label": LIAB, "result": "Limit: at most 12 months."}}
    d["sums"] = [{"label": LIAB, "result": "Limit: at most 12 months. first", "limit_key": first_key}]
    return d, fresh, first_key, fresh_key


def test_at_one_the_sum_that_agrees_with_the_rows_kind_is_the_one_kept_when_the_first_jobs_sum_was_turned(monkeypatch):
    monkeypatch.setenv(SW, "1")
    monkeypatch.setenv("CRISSA_FILL_LIMIT_SUMS", "1")
    d, fresh, first_key, _fk = _guard_state()
    out = job_chain._limit_prior_refuse(d, [fresh])
    assert out == [fresh] and not d.get("limit_contradicted") and not d.get("limit_prior_refused")
    assert d["sums"] == [] and d["limit_prior_replaced"][0]["dropped"] == first_key       # the turned first sum is no longer shown


def test_at_one_a_fresh_sum_that_disagrees_while_the_first_agrees_is_dropped_alone(monkeypatch):
    monkeypatch.setenv(SW, "1")
    monkeypatch.setenv("CRISSA_FILL_LIMIT_SUMS", "1")
    d, fresh, _first_key, _fk = _guard_state(first_dir="lower")
    fresh["args"]["limit_kind"] = "most"
    out = job_chain._limit_prior_refuse(d, [fresh])
    assert out == [] and not d.get("limit_contradicted") and len(d["sums"]) == 1 and d["limit_direction_drops"][0]["agrees"] == "kept"


def test_at_one_with_no_kind_for_the_row_the_guard_is_today_both_sums_go(monkeypatch):
    monkeypatch.setenv(SW, "1")
    monkeypatch.setenv("CRISSA_FILL_LIMIT_SUMS", "1")
    d, fresh, first_key, fresh_key = _guard_state(row_kind_present=False)
    out = job_chain._limit_prior_refuse(d, [fresh])
    assert out == [] and d["limit_contradicted"] and d["limit_prior_refused"][0]["refused"] == fresh_key and d["sums"] == [] and first_key in d["limit_unproven_keys"]


def test_at_report_the_guard_is_today_even_when_the_rows_kind_is_known(monkeypatch):
    monkeypatch.setenv(SW, "report")
    monkeypatch.setenv("CRISSA_FILL_LIMIT_SUMS", "1")
    d, fresh, _first_key, fresh_key = _guard_state()
    out = job_chain._limit_prior_refuse(d, [fresh])
    assert out == [] and d["limit_contradicted"] and d["limit_prior_refused"][0]["refused"] == fresh_key and "limit_prior_replaced" not in d


# ------------------------------------------------------------------ at 0 and at report every ask is the base, to the character
def _scenario_wrong(law, monkeypatch) -> dict:
    LD.RB._on(monkeypatch, *LD.LIMIT_SWITCHES)
    monkeypatch.delenv("CRISSA_FILL_FIX_ROWS", raising=False)
    r1: dict = {}
    RB._go(law, monkeypatch, r1, sums_calcs=lambda n, u: [LD._calc("most")] if n == 1 else [])
    monkeypatch.setenv("CRISSA_FILL_FIX_ROWS", "1")
    r2: dict = {}
    RB._go(law, monkeypatch, r2, answers=[{k: LQ.BAR[k] for k in ("finding_4", "finding_6", "finding_8")}], sums_calcs=lambda n, u: [LD._calc("most")] if n == 1 else [])
    return {"sums1": r1["sums"], "fill1": r1["fill"], "sums2": r2["sums"], "fix2": r2["fix"]}


def test_capture_the_base_asks_of_a_wrong_listing(law, monkeypatch):
    """Run with LIMIT_DIRECTION_ACT_CAPTURE=<path> on the BASE code to write the golden; otherwise a no-op."""
    path = os.environ.get("LIMIT_DIRECTION_ACT_CAPTURE")
    if not path:
        pytest.skip("capture only")
    Path(path).write_text(json.dumps(_scenario_wrong(law, monkeypatch), indent=1, sort_keys=True))


def test_at_zero_and_at_report_every_ask_of_a_wrong_listing_equals_the_base_to_the_character(law, monkeypatch):
    gold = json.loads(GOLDEN.read_text())
    for v in ("0", "report"):
        monkeypatch.setenv(SW, v)
        LD._wrap(monkeypatch, LD._liab)
        got = _scenario_wrong(law, monkeypatch)
        assert json.loads(json.dumps(got, sort_keys=True)) == gold, "an ask moved at %s" % v
