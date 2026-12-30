"""26 Dec (build 31, S61): the figure reader's sign, and the join sentence's totals.

(1) A dash separated from a figure by a space is the dash of a list item, a range or a sentence ("... - $55,877.50 per month"), not a
minus sign: the trace read it as -55,877.50 and found no fact that holds it, so the row went to Not stated. A true negative ("-$500",
"-5%", "($500)" with no number words before it) stays negative. (2) With CRISSA_FILL_PERIOD_JOIN_SUMS=1 the join sentence's "total billed"
and "total scheduled" are each a checked calculation tied to the row, so every figure of the sentence traces. Invented figures only.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from test_job_chain_20261216 import jc  # noqa: E402,F401
import test_period_join_row_20261226 as PJ  # noqa: E402
from crissa_bridge import job_chain, review_call  # noqa: E402


def _vals(text):
    return [v for v, _d, _r in review_call.numbers(text)]


def test_a_spaced_dash_before_a_figure_is_not_a_minus():
    assert _vals("for that period - $55,877.50 per month") == [55877.5]
    assert _vals("- $42.00 per square foot") == [42.0]
    assert _vals("rates - 3 percent and 5 - 7 months") == [3.0, 5.0, 7.0]
    assert _vals("a range 10 - 20") == [10.0, 20.0]
    assert _vals("a list\n- 100 items\n-  $1,200.00") == [100.0, 1200.0]


def test_a_true_negative_stays_negative():
    assert _vals("a loss of -$500 in the year") == [-500.0]
    assert _vals("down -5% on last year") == [-5.0]
    assert _vals("a variance of ($1,200) in March") == [-1200.0]
    assert _vals("net -12.50 for the month") == [-12.5]
    assert _vals("the term of 10-20 years") == [10.0, 20.0]


def test_the_raw_of_a_spaced_dash_figure_holds_no_dash():
    (v, _d, raw), = review_call.numbers("per month - $55,877.50 for August")
    assert v == 55877.5 and "-" not in raw


def test_the_stored_value_of_the_lease_run_traces_through_the_fills_own_origin():
    doc = review_call.numbers("Base rent billed $55,877.50 a month; scheduled $42.00 per rentable square foot")
    value = 'The table - $55,877.50 per month for August, and - $42.00 per foot'
    origin, bad = job_chain._origin(value, doc, [], "")
    assert bad == [] and origin == "document"
    origin, bad = job_chain._origin("a loss of -$55,877.50", doc, [], "")
    assert bad == ["-$55,877.50"]


def _sums(jc, monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_ROW_SUMS", "1")
    return PJ._sums_step(jc, monkeypatch, PJ.RENT_ROWS)


def test_the_join_sentences_totals_have_their_own_calculations(jc, monkeypatch):
    _job, side = _sums(jc, monkeypatch)
    by = {s["label"]: s for s in side["sums"] if s.get("period_join")}
    tb = [s for l, s in by.items() if "total billed" in l.lower()]
    ts = [s for l, s in by.items() if "total scheduled" in l.lower()]
    assert len(tb) == 1 and len(ts) == 1, list(by)
    assert "670,530" in tb[0]["result"] and "659,137.5" in ts[0]["result"], (tb, ts)
    assert tb[0].get("row") == "Rent charged" and ts[0].get("row") == "Rent charged"


def test_every_figure_of_the_join_sentence_traces_to_a_sum(jc, monkeypatch):
    _job, side = _sums(jc, monkeypatch)
    join = [s for s in side["sums"] if s["label"].startswith("Period join")][0]
    assert "total billed 670,530" in join["result"] and "total scheduled 659,137.50" in join["result"]
    others = {"sums": [s for s in side["sums"] if s is not join]}
    _doc, calc_others = job_chain._source_numbers(dict(others, docs=[]))
    doc = review_call.numbers("Base Rent 55,877.50 ... 54,250.00")        # the two per-period amounts are the documents' own cells
    origin, bad = job_chain._origin(join["result"], doc, calc_others, "")
    assert bad == [], bad
    # and without the totals' calculations the same sentence has figures nothing gives (the fault seen in the stored lease run)
    few = [s for s in side["sums"] if s is not join and "total" not in s["label"].lower()]
    _d2, calc_few = job_chain._source_numbers({"docs": [], "sums": few})
    assert job_chain._origin(join["result"], doc, calc_few, "")[1] == ["670,530", "659,137.50"]


def test_the_totals_sit_under_the_row_with_the_other_join_sums(jc, monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_ROW_SUMS", "1")
    job, _side = PJ._sums_step(jc, monkeypatch, PJ.RENT_ROWS)
    d = job_chain._load("job-9")
    args = job["args"]
    tpl, roots = job_chain.template_of(args), job_chain._roots(args)
    fields = job_chain._placeholders(tpl, roots)
    block, _s = job_chain.clause_whole_for_job(d, args, tpl, roots, fields, False, only_fields=None, with_sums=True)
    under = block.split("ROW Rent charged", 1)[1].split("\nROW ", 1)[0]
    assert "total billed" in under.lower() and "total scheduled" in under.lower(), under
    assert d["row_sums"]["unplaced"] == 0, d["row_sums"]


def test_with_the_switch_at_zero_no_total_is_made(jc, monkeypatch):
    _job, side = PJ._sums_step(jc, monkeypatch, PJ.RENT_ROWS, on=False)
    assert side["sums"] == []
