"""b31 S108 LABELS (CRISSA_READ_EVERY_PAPER): every label of the template reaches a helper for every paper. 102 labels, stand-in readers."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_review_loop_20261214 as RL  # noqa: E402
from test_job_chain_20261216 import jc  # noqa: E402,F401  (the fixture)
from crissa_bridge import helpers_call, job_chain, read_every_paper  # noqa: E402

N = 102
ENV = "CRISSA_READ_EVERY_PAPER"


def _setup(jc, monkeypatch, mode):
    monkeypatch.setenv(ENV, mode)
    RL._xlsx(jc / "documents" / "big.xlsx", {"Out": [["Label %03d" % i, "{{f%03d}}" % i] for i in range(N)]})
    RL._xlsx(jc / "documents" / "second.xlsx", {"S": [["Rent", 5]]})
    calls = []

    def fake(items, cfg=None, user=True, gate=None):
        calls.append([dict(x) for x in items])
        res = []
        for x in items:
            k = x["brief"]
            res.append({"ok": True, "document": x["document"], "file": x["document"], "facts": [{"fact": "F %s" % k[-40:], "figure": "1", "place": "S!A1", "quote": "1", "file": x["document"]}],
                        "unverified": [], "calcs": [], "not_found": [], "not_found_all": [], "empty": 0, "parts": 1, "cut": False, "seconds": 1.0, "notes": []})
        return {"ok": True, "results": res, "held": [], "page": "p", "seconds": 1.0}

    monkeypatch.setattr(helpers_call, "run_helpers", fake)
    args = {"jobs": [{"document": "deal.xlsx", "brief": "x"}, {"document": "second.xlsx", "brief": "y"}], "template": "big.xlsx", "output_name": "big"}
    return calls, args


def _step(args):
    try:
        return helpers_call.job_step({"id": "job-x", "args": args}, 0, "t")
    except job_chain.ChainStop:
        return None


def test_at_one_every_label_is_in_some_call_for_every_paper(jc, monkeypatch):
    calls, args = _setup(jc, monkeypatch, "1")
    _step(args)
    items = [x for c in calls for x in c]
    assert len(items) == 4                                   # 2 papers x 2 parts
    for doc in ("deal.xlsx", "second.xlsx"):
        text = " ".join(x["brief"] for x in items if x["document"] == doc)
        for i in range(N):
            assert "Label %03d" % i in text, (doc, i)
    assert max(len(x["fields"]) for x in items) <= job_chain.LABELS_PER_CALL


def test_at_one_the_first_call_is_the_one_of_today(jc, monkeypatch):
    calls1, args = _setup(jc, monkeypatch, "1")
    _step(args)
    calls0, args = _setup(jc, monkeypatch, "0")
    _step(args)
    assert calls1[0][0]["brief"] == calls0[0][0]["brief"] and calls1[0][1]["brief"] == calls0[0][1]["brief"]


@pytest.mark.parametrize("mode", ["0", "report"])
def test_at_zero_and_report_the_calls_are_the_base_ones(jc, monkeypatch, mode):
    calls, args = _setup(jc, monkeypatch, mode)
    _step(args)
    items = [x for c in calls for x in c]
    assert len(items) == 2
    assert "Label 059" in items[0]["brief"] and "Label 060" not in items[0]["brief"]


def test_at_report_the_note_names_the_count(jc, monkeypatch):
    rows = []
    monkeypatch.setattr(read_every_paper, "log", lambda event, **kw: rows.append((event, kw)))
    calls, args = _setup(jc, monkeypatch, "report")
    _step(args)
    assert ("labels_not_asked", {"job": "job-x", "labels_not_asked": N - 60, "papers": 2, "per_call": 60}) in rows


def test_a_paper_that_answered_nothing_in_the_first_part_is_still_asked_the_rest(jc, monkeypatch):
    calls, args = _setup(jc, monkeypatch, "1")
    _step(args)
    parts = [x for c in calls for x in c if x["document"] == "second.xlsx"]
    assert len(parts) == 2 and "Label 060" in parts[1]["brief"]


def test_the_results_are_one_per_paper_and_hold_the_facts_of_every_part(jc, monkeypatch):
    calls, args = _setup(jc, monkeypatch, "1")
    seen = {}
    real = helpers_call.gather_page
    monkeypatch.setattr(helpers_call, "gather_page", lambda res, held, limit=0: (seen.update(n=len(res), facts=[len(r["facts"]) for r in res]), real(res, held, limit=limit))[1])
    _step(args)
    assert seen["n"] == 2 and seen["facts"] == [2, 2]


# ------------------------------------------------------------------ MEND 3 (L1): the merge keeps every counter of the single-call read
def _one(parts=2, answered=2, cut_parts=0, dropped=0, empty=0, facts=(), nf=(), nfa=(), words=()):
    return {"ok": True, "document": "a.pdf", "file": "a.pdf", "facts": [dict(f, file="a.pdf") for f in facts], "unverified": [], "calcs": [], "not_found": list(nf),
            "not_found_all": list(nfa), "empty": empty, "parts": parts, "answered": answered, "cut_parts": cut_parts, "dropped": dropped, "cut": False,
            "seconds": 1.0, "waited_s": 0.5, "notes": [], "words": list(words), "reply_record": [{"part": 1}], "fact_field": {"tagged": 1, "untagged": 0}}


def test_two_fully_answered_batches_merge_into_a_fully_read_paper():
    from crissa_bridge import not_read
    a = _one(facts=[{"fact": "Rent", "place": "p1", "figure": "1"}], nf=["Term"], nfa=["Term"], words=[{"place": "p1", "clause": "1", "text": "the rent is one"}])
    b = _one(facts=[{"fact": "Term", "place": "p2", "figure": "2"}, {"fact": "Rent", "place": "p1", "figure": "1"}], nf=["Rent"], nfa=["Rent", "Tax"],
             words=[{"place": "p2", "clause": "2", "text": "the term is two"}, {"place": "p1", "clause": "1", "text": "the rent is one"}])
    r = {"results": [a, b], "held": [], "page": "", "seconds": 2.0, "ok": True}
    m = helpers_call._merge_label_parts(r, 1, {"result_chars": 5000})["results"]
    assert len(m) == 1
    x = m[0]
    assert (x["parts"], x["answered"], x["cut_parts"], x["dropped"], x["empty"]) == (4, 4, 0, 0, 0)
    assert [w["place"] for w in x["words"]] == ["p1", "p2"] and [f["fact"] for f in x["facts"]] == ["Rent", "Term"]
    assert x["not_found"] == [] and x["not_found_all"] == ["Tax"]
    assert x["seconds"] == 2.0 and x["waited_s"] == 1.0 and x["fact_field"]["tagged"] == 2 and len(x["reply_record"]) == 1
    assert not_read.of_job({"docs": [x]}, {}) == []                       # fully answered: not "read in part"


def test_a_batch_that_was_cut_or_dropped_makes_the_paper_read_in_part():
    from crissa_bridge import not_read
    a = _one()
    b = _one(answered=1, cut_parts=1)
    m = helpers_call._merge_label_parts({"results": [a, b], "held": [], "page": "", "seconds": 2.0}, 1, {"result_chars": 5000})["results"][0]
    assert (m["parts"], m["answered"], m["cut_parts"]) == (4, 3, 1)
    assert [e["why"] for e in not_read.of_job({"docs": [m]}, {})] == ["part"]


def test_a_merged_result_equals_what_one_call_over_all_labels_records(jc, monkeypatch):
    from crissa_bridge import not_read
    calls, args = _setup(jc, monkeypatch, "1")

    def fake(items, cfg=None, user=True, gate=None):
        res = [_one(parts=2, answered=2, facts=[{"fact": "F%d" % i, "place": "p%d" % i, "figure": "1"}]) for i, x in enumerate(items)]
        for x, r in zip(items, res):
            r["document"] = r["file"] = x["document"]
        return {"ok": True, "results": res, "held": [], "page": "p", "seconds": 1.0}

    monkeypatch.setattr(helpers_call, "run_helpers", fake)
    seen = {}
    real = helpers_call.gather_page
    monkeypatch.setattr(helpers_call, "gather_page", lambda res, held, limit=0: (seen.update(res=[dict(r) for r in res]), real(res, held, limit=limit))[1])
    _step(args)
    assert [r["parts"] for r in seen["res"]] == [4, 4] and [r["answered"] for r in seen["res"]] == [4, 4]
    assert all(not_read.of_job({"docs": [r]}, {}) == [] for r in seen["res"])
