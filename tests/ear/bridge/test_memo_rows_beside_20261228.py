"""memo_rows.memo_beside the way the job calls it (a relative template path as the job holds it, no roots), and the sums ask end to end at
CRISSA_MEMO_ROWS_WORKED_OUT=1 on a staged folder (a list template and a memo template beside it). b31 memo-vs-list mend 5, 28 Dec."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_limit_dates_20261226 as LD  # noqa: E402
import test_review_loop_20261214 as RL  # noqa: E402
from test_job_chain_20261216 import jc  # noqa: E402,F401
from crissa_bridge import display_call, helpers_call, job_chain, memo_rows, review_ledger  # noqa: E402

WENV = "CRISSA_MEMO_ROWS_WORKED_OUT"
REL = "Projects/Matter/issues.xlsx"


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    from crissa_bridge import calculate_call as C, local_docs, review_call, template_fill
    monkeypatch.setenv("CRISSA_CALCULATE_TOOL", "1")
    for k in ("CRISSA_FILL_LIMIT_SUMS", "CRISSA_FILL_LIMIT_DATES", "CRISSA_REVIEW_LIMIT_CALL", "CRISSA_FILL_DATE_SUMS", "CRISSA_REVIEW_DATE"):
        monkeypatch.delenv(k, raising=False)
    for m in (C, local_docs, template_fill, review_call):
        m.note_asker("bau", True)


def _stage(jc, with_memo=True):
    d = jc / "documents" / "Projects" / "Matter"
    d.mkdir(parents=True, exist_ok=True)
    if not with_memo and (d / "memo.docx").exists():
        (d / "memo.docx").unlink()
    RL._xlsx(d / "issues.xlsx", {"Issues": [
        ["#", "Checklist item", "Standard of the firm", "Clause reference", "Finding"],
        [1, LD.ROW_T, LD.STD, "{{clause_1}}", "{{finding_1}}"],
        [2, "Base rent", "Rent is reviewed at most every 9 months", "{{clause_2}}", "{{finding_2}}"]]})
    if with_memo:
        RL._docx(d / "memo.docx", "<w:p><w:r><w:t>Recommendation: {{recommendation}}</w:t></w:r></w:p>")
    (jc / "jobs").mkdir(exist_ok=True)
    docs = [{"file": "lease.xlsx", "facts": [{"fact": "Renewal notice", "figure": "twelve (12) months", "place": "Lease!B4", "quote": "twelve (12) months"}],
             "words": [], "calcs": []}]
    job_chain._store("job-9", {"docs": docs, "sums": [], "values": {}})
    return {"id": "job-9", "args": {"jobs": [], "template": REL, "output_name": "issues"}}


def test_memo_beside_resolves_a_relative_template_path_through_the_fills_own_roots(jc):
    job = _stage(jc)
    assert memo_rows.memo_beside(REL, job_chain._roots(job["args"])) is True          # the call the job makes: a relative path, roots None
    assert memo_rows.memo_beside(REL, None) is True


def test_memo_beside_is_false_with_no_memo_template_and_a_failure_is_logged_as_a_row(jc, monkeypatch):
    _stage(jc, with_memo=False)
    rows = []
    monkeypatch.setitem(display_call._JWLOG, "fn", rows.append)
    assert memo_rows.memo_beside(REL, None) is False
    assert rows == []                                                                   # no template beside is an answer, not an error
    assert memo_rows.memo_beside("Projects/Nowhere/x.xlsx", None) is False
    assert [r["event"] for r in rows] == ["memo_rows_beside_error"] and set(rows[0]) <= {"event", "stage", "kind"}
    assert "Nowhere" not in json.dumps(rows)                                            # shape only: no path, no file name


def test_the_sums_ask_at_1_names_the_rows_and_a_sum_with_a_row_key_lands_under_that_row_in_the_memos_ask(jc, monkeypatch):
    monkeypatch.setenv(WENV, "1")
    monkeypatch.setenv("CRISSA_FILL_LIMIT_SUMS", "1")
    job = _stage(jc)
    review_ledger.clear()
    calc = dict(LD._numc("at_most"), row=LD.ROW_T)
    seen, ask = LD._script([[calc]])
    monkeypatch.setattr(helpers_call, "ask_brain", ask)
    job_chain.step_sums(job)
    assert "THE CHECKLIST'S ROWS: " + LD.ROW_T in seen[0]                                 # the row titles reached the ask the brain reads
    cs = review_ledger.snapshot()["calcs"]
    review_ledger.clear()
    assert [c.get("row") for c in cs] == [LD.ROW_T]
    found = {"file": "issues.xlsx", "status": "DRAFT", "reviews": 0, "record": {"calcs": cs},
             "rows": [{"title": LD.ROW_T, "printed": [], "cells": [("Finding", "x", "finding_1")]},
                      {"title": "Base rent", "printed": [], "cells": [("Finding", "y", "finding_2")]}]}
    t = memo_rows.rows_text(found)
    first, second = t.split("ROW 2:")
    assert "limit" in first.split("ROW 1:")[1] and "limit" not in second.split("\n\n")[0]
    assert memo_rows.OTHER_HEAD not in t


def test_the_sums_ask_is_the_base_at_0_and_with_no_memo_template_beside(jc, monkeypatch):
    job = _stage(jc)
    monkeypatch.setenv("CRISSA_FILL_LIMIT_SUMS", "1")
    seen0, ask0 = LD._script([[]])
    monkeypatch.setattr(helpers_call, "ask_brain", ask0)
    job_chain.step_sums(job)
    monkeypatch.setenv(WENV, "1")
    job = _stage(jc, with_memo=False)
    seen1, ask1 = LD._script([[]])
    monkeypatch.setattr(helpers_call, "ask_brain", ask1)
    job_chain.step_sums(job)
    assert seen0[0] == seen1[0] and "THE CHECKLIST'S ROWS" not in seen1[0]
