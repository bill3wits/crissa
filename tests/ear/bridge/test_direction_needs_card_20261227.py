"""b31 S80: the limit direction cure (CRISSA_FILL_LIMIT_DIRECTION=1) acts only for a row whose clause lines were in its ask.

Cause: with the row card off the ask's CLAUSES: line is empty for every row, the brain reads the printed standard alone and read a renewal limit the wrong
way in 3 of 3 stored runs (hg1B), and the acting road then turned a right sum. Here the record keeps how many clause lines each row's ask carried
(clauses_shown, written only at value 1); at 1 a row with none gives no kind ('no clause lines'), the sum runs as listed and the fact is kept
(direction_not_judged). At 0 and at report nothing moves. A record with no clauses_shown (made before this) reads as before.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_limit_direction_20261226 as LD  # noqa: E402
import test_limit_direction_act_20261226 as ACT  # noqa: E402
import test_row_block_20261224 as RB  # noqa: E402
from test_job_chain_20261216 import jc  # noqa: E402,F401  (the fixture)
from test_row_block_20261224 import law  # noqa: E402,F401  (the fixture)
from crissa_bridge import job_chain  # noqa: E402

SW = "CRISSA_FILL_LIMIT_DIRECTION"
CARD = "CRISSA_FILL_ROW_CARD"
STD = ACT.STD
NO = "no clause lines"


def _rec(shown=None):
    r = ACT._rec("Liability cap", STD, [{"limit": 12, "limit_unit": "months", "kind": "at_least", "why": ""}])
    if shown is not None:
        r["clauses_shown"] = shown
    return r


def _ask_one(monkeypatch, clauses):
    m = LD.need()
    v = {"title": "Liability cap", "standard": STD}
    obj = {"items": [{"n": 1, "limits": [LD._entry(12, "months", 18, 3, True)]}]}
    new, unj, _c = m.run([v], lambda _v: clauses, [], [], lambda s, u, f: obj, now=1.0)
    assert unj == []
    return new[0]


# ------------------------------------------------------------------ the record
def test_at_one_the_record_keeps_how_many_clause_lines_the_rows_ask_carried(monkeypatch):
    monkeypatch.setenv(SW, "1")
    assert _ask_one(monkeypatch, [])["clauses_shown"] == 0
    assert _ask_one(monkeypatch, [("msa.docx", "12.1", "The Vendor's liability will not exceed the Fees."), ("msa.docx", "12.2", "x")])["clauses_shown"] == 2


def test_at_report_and_zero_the_record_is_as_before_no_new_key(monkeypatch):
    for v in ("report", "0"):
        monkeypatch.setenv(SW, v)
        assert "clauses_shown" not in _ask_one(monkeypatch, [("msa.docx", "12.1", "x")]) and "clauses_shown" not in _ask_one(monkeypatch, [])


# ------------------------------------------------------------------ the kind
def test_at_one_a_row_asked_with_no_clause_lines_gives_no_kind(monkeypatch):
    m = LD.need()
    monkeypatch.setenv(SW, "1")
    assert m.kind_for([_rec(0)], [], "Liability cap", 12.0) == ("unknown", NO)
    assert m.kind_for([_rec(2)], [], "Liability cap", 12.0) == ("at_least", "")
    assert m.kind_for([_rec(None)], [], "Liability cap", 12.0) == ("at_least", "")        # a record made before this reads as before


def test_at_report_the_same_record_still_gives_its_kind_data_only(monkeypatch):
    m = LD.need()
    monkeypatch.setenv(SW, "report")
    assert m.kind_for([_rec(0)], [], "Liability cap", 12.0) == ("at_least", "")
    w = m.would([_rec(0)], [], {"label": "Liability cap: 3 vs 12", "title": "Liability cap", "value": 3, "limit": 12, "kind": "most"})
    assert w["would"] == "would_override"


def test_at_one_the_would_line_and_the_drop_side_say_unknown_for_such_a_row(monkeypatch):
    m = LD.need()
    monkeypatch.setenv(SW, "1")
    w = m.would([_rec(0)], [], {"label": "Liability cap: 3 vs 12", "title": "Liability cap", "value": 3, "limit": 12, "kind": "most"})
    assert w["would"] == "unknown" and w["why"] == NO
    assert m.drop_side([_rec(0)], [], "Liability cap", 12.0, "at_least", "at_most") == "unknown"


# ------------------------------------------------------------------ the acting road
def test_at_one_a_sum_of_a_row_with_no_clause_lines_runs_as_listed_and_the_fact_is_kept(monkeypatch):
    monkeypatch.setenv(SW, "1")
    d = {"row_index": [{"title": "Liability cap", "standard": STD}], "limit_direction": [_rec(0)], "limit_direction_unjudged": []}
    c = json.loads(json.dumps(ACT.LD._calc("most")))
    before = json.loads(json.dumps(c))
    assert job_chain._limit_direction_apply(d, [c]) == [] and c == before and "limit_direction_applied" not in d
    assert d["direction_not_judged"] == [{"label": ACT.LIAB, "row": "Liability cap", "listed": "at_most", "why": NO}]


def test_at_one_a_sum_of_a_row_with_clause_lines_is_applied_as_before_and_no_fact_is_kept(monkeypatch):
    monkeypatch.setenv(SW, "1")
    d = {"row_index": [{"title": "Liability cap", "standard": STD}], "limit_direction": [_rec(3)], "limit_direction_unjudged": []}
    c = json.loads(json.dumps(ACT.LD._calc("most")))
    job_chain._limit_direction_apply(d, [c])
    assert c["args"]["limit_kind"] == "at_least" and "direction_not_judged" not in d


def test_at_report_nothing_is_kept_about_it(monkeypatch):
    monkeypatch.setenv(SW, "report")
    d = {"row_index": [{"title": "Liability cap", "standard": STD}], "limit_direction": [_rec(0)], "limit_direction_unjudged": []}
    job_chain._limit_direction_apply(d, [json.loads(json.dumps(ACT.LD._calc("most")))])
    assert "direction_not_judged" not in d


def test_at_one_the_prior_guard_is_today_when_the_row_was_asked_with_no_clause_lines(monkeypatch):
    monkeypatch.setenv(SW, "1")
    monkeypatch.setenv("CRISSA_FILL_LIMIT_SUMS", "1")
    d, fresh, first_key, fresh_key = ACT._guard_state()
    d["limit_direction"][0]["clauses_shown"] = 0
    out = job_chain._limit_prior_refuse(d, [fresh])
    assert out == [] and d["limit_contradicted"] and d["limit_prior_refused"][0]["refused"] == fresh_key and "limit_prior_replaced" not in d


# ------------------------------------------------------------------ through the job
def test_in_a_job_with_the_row_card_off_the_wrong_listing_runs_as_listed_and_with_it_on_it_is_turned(law, monkeypatch):
    monkeypatch.setenv(SW, "1")
    monkeypatch.delenv(CARD, raising=False)
    LD._wrap(monkeypatch, LD._liab, default_card=False)
    _r, side, _st = LD._first(law, monkeypatch, [LD._calc("most")])
    res = [s["result"] for s in side["sums"] if "Limit:" in s["result"]]
    assert len(res) == 1 and "Limit: at most 12 months." in res[0] and "Kind used" not in res[0]
    assert side["limit_direction"][0]["clauses_shown"] == 0 and "limit_direction_applied" not in side
    assert side["direction_not_judged"][0]["why"] == NO
    monkeypatch.setenv(CARD, "report")
    LD._wrap(monkeypatch, LD._liab, card_rule=lambda n, t, s: {"clauses": [{"doc": "msa.docx", "clause": "12.1"}]} if t == "Liability cap" else {"clauses": []})
    _r, side1, _st = LD._first(law, monkeypatch, [LD._calc("most")])
    assert side1["limit_direction"][0]["clauses_shown"] >= 1 and side1["limit_direction_applied"][0]["used"] == "at_least"
    assert "direction_not_judged" not in side1
