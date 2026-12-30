"""26 Dec (build 31, S66): the review of a list a TALK turn made gets the period join's calculations.

With CRISSA_FILL_PERIOD_JOIN_SUMS=1 a job's review carries the join's calculations (the chain's sums were noted in the review ledger by
helpers_call._run_calc). A list made or changed in a conversation turn is reviewed from the ledger as the TURN left it (the job's calculations
are cut when the turn reads the job's own output: review_ledger.snapshot's 'switch of deal' cut), so a right figure of the join was held NOT
TRACED. The cure: review_call.join_calcs_for_record makes the join's calculations from the documents the record read, with the one
function typed_rows.run_period_join_calcs, and the check traces against them. Invented matter; nothing is read from a run folder.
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
from test_period_join_row_20261226 import FOLDER, LEASE, LEDGER, RENT_ROWS, SCHED, _matter  # noqa: E402
from crissa_bridge import review_call, review_ledger, typed_rows  # noqa: E402

# The figures of the join sentence of the invented matter (the stored pjr3 / pjr4 values: 1,627.50 a period, 11,392.50 net)
RIGHT = "7 of 12 periods differ by $1,627.50 per period, a net overcharge of $11,392.50; does not meet the standard."
WRONG = "7 of 12 periods differ by $1,627.50 per period, a net overcharge of $19,530.00; does not meet the standard."


def _talk_list(jc, monkeypatch, finding, on=True):
    """A talk turn: it reads the documents itself and writes the list (the job's ledger events are gone, as after the deal cut)."""
    monkeypatch.setenv("CRISSA_FILL_PERIOD_JOIN_SUMS", "1" if on else "0")
    monkeypatch.setenv("CRISSA_JOB_QUEUE", "0")                    # the turn fills by itself, not through a job
    _matter(jc, RENT_ROWS)
    paras = ["1.1 The Tenant shall give every notice under this lease in writing, addressed to the Landlord at the address stated in the lease schedule.",
             "1.2 The rent steps apply for 7 months of the second lease year and 5 months of the first."]    # the counts the join's calculations use stand in a document read
    RL._docx(jc / "documents" / FOLDER / LEASE, "".join("<w:p><w:r><w:t>%s</w:t></w:r></w:p>" % x for x in paras))
    review_ledger.clear()
    for name in (LEASE, SCHED, LEDGER):
        RL._bridge("read_document", {"path": "%s/%s" % (FOLDER, name)})
    vals = {"clause_1": "1.1", "finding_1": "Notices go in writing to the address the lease names.",
            "clause_2": "Schedule", "finding_2": finding}
    out = RL._bridge("fill_template", {"template_path": str(jc / "documents" / "issues.xlsx"), "output_name": "talk", "values": vals})
    assert "Wrote" in out, out
    return out


def _check(jc):
    return RL._bridge("review_deliverable", {"deliverable": "talk-DRAFT.xlsx"})


def test_a_talk_made_list_with_the_joins_figures_is_held_not_traced_without_the_mend(jc, monkeypatch):
    _talk_list(jc, monkeypatch, RIGHT, on=False)
    res = _check(jc)
    assert "NOT TRACED: finding_2" in res and "$11,392.50" in res, res


def test_with_the_switch_on_the_joins_figures_trace_in_a_talk_made_list(jc, monkeypatch):
    _talk_list(jc, monkeypatch, RIGHT)
    res = _check(jc)
    assert "NOT TRACED: finding_2" not in res, res


def test_a_wrong_figure_is_still_held_with_the_switch_on(jc, monkeypatch):
    _talk_list(jc, monkeypatch, WRONG)
    res = _check(jc)
    assert "NOT TRACED: finding_2" in res and "19,530" in res and "1,627.50" not in res.split("NOT TRACED: finding_2", 1)[1].split("\n", 1)[0].split("inside its text")[0], res


def test_the_calculations_are_made_by_the_one_function_from_the_records_documents(jc, monkeypatch):
    seen = []
    real = typed_rows.run_period_join_calcs

    def spy(d, docs, template_path, roots, fields=None, **k):
        seen.append(list(docs))
        return real(d, docs, template_path, roots, fields, **k)
    monkeypatch.setattr(typed_rows, "run_period_join_calcs", spy)
    _talk_list(jc, monkeypatch, RIGHT)
    _check(jc)
    assert seen and all(LEDGER in " ".join(x) and SCHED in " ".join(x) for x in seen), seen


def test_a_record_that_already_holds_the_joins_calculations_is_not_given_them_twice(jc, monkeypatch):
    _talk_list(jc, monkeypatch, RIGHT)
    rec = review_call.load_record(jc / "outputs" / "talk-DRAFT.xlsx")
    first = review_call.join_calcs_for_record(dict(rec, calcs=[]), roots=None)
    assert [c for c in first["calcs"] if "total billed" in str(c.get("label"))], first["calcs"]
    again = review_call.join_calcs_for_record(first, roots=None)
    assert again["calcs"] == first["calcs"]


def test_a_list_without_the_joins_figures_is_not_given_calculations(jc, monkeypatch):
    _talk_list(jc, monkeypatch, "Not stated: no document gives it.")
    rec = review_call.load_record(jc / "outputs" / "talk-DRAFT.xlsx")
    out = review_call.join_calcs_for_record(dict(rec, calcs=[]), roots=None)
    assert out["calcs"] == []


def test_at_zero_the_record_is_returned_as_it_is(jc, monkeypatch):
    _talk_list(jc, monkeypatch, RIGHT, on=False)
    rec = review_call.load_record(jc / "outputs" / "talk-DRAFT.xlsx")
    assert review_call.join_calcs_for_record(rec, roots=None) is rec


def test_a_matter_with_no_ledger_makes_no_calculation(jc, monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_PERIOD_JOIN_SUMS", "1")
    d = jc / "documents" / "deal.xlsx"
    rec = {"template_path": str(jc / "documents" / "summary-template.xlsx"), "reads": [{"path": str(d)}], "calcs": [],
           "fields": [{"name": "price", "value": "$1,627.50"}]}
    out = review_call.join_calcs_for_record(rec, roots=None)
    assert out["calcs"] == []
