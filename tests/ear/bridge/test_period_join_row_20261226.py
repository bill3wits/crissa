"""26 Dec (build 31, S54): the Period-join sums stand under the row of the template they belong to.

With CRISSA_FILL_PERIOD_JOIN_SUMS=1 the three SUM lines of a dated rate-schedule x periodic-ledger join carried a label that names no
checklist row, so they were 'unplaced': the fill showed them in the facts, the row-fix ask (which shows a row's own placed sums only) never
did, and a fix round lost the total. (1) each join is tied to its row by the tie Check 1 uses (verdict_checks._tie_row_to_ledger_by_tfidf, the
one function); (2) the tied sums are placed under that row by row_block.place; (3) the SUM lines pass the facts cap with only this switch on.
Files below are small invented ones made in the test.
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

import test_review_loop_20261214 as RL  # noqa: E402
from test_job_chain_20261216 import jc  # noqa: E402,F401
from crissa_bridge import helpers_call, job_chain, row_block, verdict_checks  # noqa: E402

FOLDER = "Projects/Invented Lease Review"
SCHED = "03_amendment_invented.xlsx"
LEDGER = "05_rent_ledger_invented.xlsx"
LEASE = "02_lease_invented.docx"
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
RENT_STD = "The rent charged each month is the rent in force under the lease"
NOTICE_STD = "Notices are given in writing to the address the lease names"
PJ_TITLE = "Period join (Base Rent: %s vs %s)"


def _matter(jc, rows):
    d = jc / "documents" / FOLDER
    d.mkdir(parents=True)
    RL._xlsx(d / SCHED, {"Rent": [["Period", "Monthly Base Rent"], ["1 August 2026 to 31 July 2027", "$54,250.00"], ["1 August 2027 to 31 July 2028", "$55,877.50"]]})
    RL._xlsx(d / LEDGER, {"Y": [["Month", "Base Rent"]] + [[m + " 2027", "55877.50"] for m in MONTHS] + [["Total", "670530.00"]]})
    paras = ["1.1 The Tenant shall give every notice under this lease in writing, addressed to the Landlord at the address stated in the lease schedule.",
             "1.2 The Landlord shall return the security deposit to the Tenant within thirty days after the lease ends."]
    RL._docx(d / LEASE, "".join("<w:p><w:r><w:t>%s</w:t></w:r></w:p>" % x for x in paras))
    table = [["#", "Checklist item", "Standard of the firm", "Clause reference", "Finding"]]
    for i, (title, std) in enumerate(rows, 1):
        table.append([i, title, std, "{{clause_%d}}" % i, "{{finding_%d}}" % i])
    RL._xlsx(jc / "documents" / "issues.xlsx", {"Issues": table})
    (jc / "jobs").mkdir(exist_ok=True)
    docs = [{"file": LEASE, "facts": [], "words": [], "calcs": []}, {"file": SCHED, "facts": [], "words": [], "calcs": []}, {"file": LEDGER, "facts": [], "words": [], "calcs": []}]
    job_chain._store("job-9", {"docs": docs, "sums": [], "values": {}})
    return {"id": "job-9", "args": {"jobs": [{"document": "%s/%s" % (FOLDER, x)} for x in (LEASE, SCHED, LEDGER)], "template": "issues.xlsx", "output_name": "issues"}}


def _sums_step(jc, monkeypatch, rows, on=True):
    monkeypatch.setenv("CRISSA_FILL_PERIOD_JOIN_SUMS", "1" if on else "0")
    monkeypatch.setattr(helpers_call, "ask_brain", lambda messages, *, timeout, max_tokens: json.dumps({"calcs": []}))
    job = _matter(jc, rows)
    job_chain.step_sums(job)
    return job, json.loads((jc / "jobs" / "job-9.chain.json").read_text())


RENT_ROWS = [("Notices", NOTICE_STD), ("Rent charged", RENT_STD)]


def test_each_join_is_tied_to_its_row_by_check_1s_own_function(jc, monkeypatch):
    seen = []
    real = verdict_checks._tie_row_to_ledger_by_tfidf
    monkeypatch.setattr(verdict_checks, "_tie_row_to_ledger_by_tfidf", lambda *a, **k: (seen.append(a), real(*a, **k))[1])
    _job, side = _sums_step(jc, monkeypatch, RENT_ROWS)
    joins = [s for s in side["sums"] if s.get("period_join")]
    assert len(joins) == 5, side["sums"]
    assert seen, "the tie of Check 1 was not the one used"
    assert {s.get("row") for s in joins} == {"Rent charged"}, joins
    assert side["period_join_ties"] == [{"column": "Base Rent", "row": "Rent charged"}] or side["period_join_ties"][0]["row"] == "Rent charged", side.get("period_join_ties")


def test_a_join_that_ties_to_no_row_stays_where_it_was_and_is_recorded_untied(jc, monkeypatch):
    _job, side = _sums_step(jc, monkeypatch, [("Notices", NOTICE_STD), ("Deposit", "The deposit is returned within thirty days")])
    joins = [s for s in side["sums"] if s.get("period_join")]
    assert len(joins) == 5
    assert all(not s.get("row") for s in joins), joins
    assert side["period_join_ties"][0]["row"] is None, side["period_join_ties"]


def test_place_puts_a_tied_sum_under_its_row_though_its_label_names_no_row():
    sums = [{"label": "Period join (Base Rent: a vs b)", "result": "7 of 12 periods differ", "period_join": True, "row": "Rent charged"},
            {"label": "Period join (Base Rent: a vs b)", "result": "x", "period_join": True}]
    p = row_block.place(sums, ["Notices", "Rent charged"])
    assert p["by_row"] == {"Rent charged": ["SUM Period join (Base Rent: a vs b) -> 7 of 12 periods differ"]}
    assert p["placed_idx"] == [0] and len(p["unplaced"]) == 1


def test_the_row_block_of_the_fill_and_of_the_fix_ask_carries_the_join(jc, monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_ROW_SUMS", "1")
    job, _side = _sums_step(jc, monkeypatch, RENT_ROWS)
    d = job_chain._load("job-9")
    args = job["args"]
    tpl, roots = job_chain.template_of(args), job_chain._roots(args)
    fields = job_chain._placeholders(tpl, roots)
    for only in (None, ["finding_2"]):
        block, _shown = job_chain.clause_whole_for_job(d, args, tpl, roots, fields, False, only_fields=only, with_sums=True)
        assert "ROW Rent charged" in block, block
        under = block.split("ROW Rent charged", 1)[1].split("\nROW ", 1)[0]
        assert len([x for x in under.splitlines() if x.startswith("SUM ")]) == 5 and "SUM Period join" in under, block
        assert "per-period difference" in under and "net difference (7 periods)" in under, block
    assert (d.get("row_sums") or {}).get("placed") == 5 and (d["row_sums"]).get("unplaced") == 0, d.get("row_sums")


def test_the_join_sums_pass_the_facts_cap_with_no_limit_and_no_date_sums(monkeypatch):
    for k in ("CRISSA_FILL_LIMIT_SUMS", "CRISSA_FILL_DATE_SUMS"):
        monkeypatch.setenv(k, "0")
    monkeypatch.setenv("CRISSA_FILL_PERIOD_JOIN_SUMS", "1")
    big = [{"fact": "f%d" % i, "figure": "x" * 60, "place": "p"} for i in range(400)]
    d = {"docs": [{"file": "a.docx", "facts": big}], "sums": [{"label": "Period join (c: a vs b)", "result": "7 of 12 periods differ", "period_join": True}]}
    t = job_chain._facts_text(d)
    assert "SUM Period join (c: a vs b) -> 7 of 12 periods differ" in t and "[cut]" in t
    assert t.index("[cut]") < t.index("SUM Period join")


def test_with_the_switch_at_zero_nothing_moves(jc, monkeypatch):
    for k in ("CRISSA_FILL_LIMIT_SUMS", "CRISSA_FILL_DATE_SUMS"):
        monkeypatch.setenv(k, "0")
    assert job_chain._sums_past_cap() is False
    monkeypatch.setenv("CRISSA_FILL_PERIOD_JOIN_SUMS", "0")
    assert job_chain._sums_past_cap() is False
    big = [{"fact": "f%d" % i, "figure": "x" * 60, "place": "p"} for i in range(400)]
    d = {"docs": [{"file": "a.docx", "facts": big}], "sums": [{"label": "Rent charged", "result": "1"}]}
    t = job_chain._facts_text(d)
    assert "SUM Rent charged" not in t and t.endswith("[cut]")
    _job, side = _sums_step(jc, monkeypatch, RENT_ROWS, on=False)
    assert side["sums"] == [] and "period_join_ties" not in side
    s = [{"label": "Rent charged", "result": "Rent charged: 5"}, {"label": "Other", "result": "3"}]
    assert row_block.place(s, ["Rent charged"]) == {"by_row": {"Rent charged": ["SUM Rent charged -> 5"]}, "placed_idx": [0], "unplaced": ["Other"], "counts": {"Rent charged": 1}}
