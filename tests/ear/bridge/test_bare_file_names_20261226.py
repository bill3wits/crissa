"""26 Dec (build 31, S51): the two typed-row switches read the documents by the paths the job was given.

The helpers' kept facts (d["docs"][i]["file"]) hold a file's bare name; a document that sits in a project folder is found only by the path
the job's own arguments carry (job_chain._job_docs). CRISSA_FILL_PERIOD_JOIN_SUMS (step_sums) and CRISSA_FILL_TYPED_ROWS (step_fill) handed
the bare names on, so the reopen found no file and both came out empty without a word. Files below are small invented ones made in the test.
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
from crissa_bridge import helpers_call, job_chain, typed_rows  # noqa: E402

FOLDER = "Projects/Invented Lease Review"
SCHED = "03_amendment_invented.xlsx"
LEDGER = "05_rent_ledger_invented.xlsx"
LEASE = "02_lease_invented.docx"
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
STD = "Notices are given in writing to the address the lease names"


def _matter(jc):
    """Two documents in a project folder, a checklist template beside them, and a job file that keeps the BARE names (as the helpers keep them)."""
    d = jc / "documents" / FOLDER
    d.mkdir(parents=True)
    RL._xlsx(d / SCHED, {"Rent": [["Period", "Monthly Base Rent"], ["1 August 2026 to 31 July 2027", "$54,250.00"], ["1 August 2027 to 31 July 2028", "$55,877.50"]]})
    RL._xlsx(d / LEDGER, {"Y": [["Month", "Base Rent"]] + [[m + " 2027", "55877.50"] for m in MONTHS] + [["Total", "670530.00"]]})
    paras = ["1.1 The Tenant shall give every notice under this lease in writing, addressed to the Landlord at the address stated in the lease schedule.",
             "1.2 The Landlord shall return the security deposit to the Tenant within thirty days after the lease ends."]
    RL._docx(d / LEASE, "".join("<w:p><w:r><w:t>%s</w:t></w:r></w:p>" % x for x in paras))
    RL._xlsx(jc / "documents" / "issues.xlsx", {"Issues": [
        ["#", "Checklist item", "Standard of the firm", "Clause reference", "Finding"],
        [1, "Notices", STD, "{{clause_1}}", "{{finding_1}}"]]})
    (jc / "jobs").mkdir(exist_ok=True)
    docs = [{"file": LEASE, "facts": [], "words": [], "calcs": []}, {"file": SCHED, "facts": [], "words": [], "calcs": []}, {"file": LEDGER, "facts": [], "words": [], "calcs": []}]
    job_chain._store("job-9", {"docs": docs, "sums": [], "values": {}})
    return {"id": "job-9", "args": {"jobs": [{"document": "%s/%s" % (FOLDER, LEASE)}, {"document": "%s/%s" % (FOLDER, SCHED)}, {"document": "%s/%s" % (FOLDER, LEDGER)}],
                                    "template": "issues.xlsx", "output_name": "issues"}}


def test_the_period_join_sums_are_injected_from_documents_in_a_project_folder(jc, monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_PERIOD_JOIN_SUMS", "1")
    monkeypatch.setattr(helpers_call, "ask_brain", lambda messages, *, timeout, max_tokens: json.dumps({"calcs": []}))
    job = _matter(jc)
    job_chain.step_sums(job)
    side = json.loads((jc / "jobs" / "job-9.chain.json").read_text())
    joins = [s for s in side["sums"] if s.get("period_join")]
    assert len(joins) >= 1, side["sums"]


def test_the_typed_catalogue_is_built_from_the_documents_in_a_project_folder(jc, monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_TYPED_ROWS", "1")
    monkeypatch.setenv("CRISSA_FILL_QUOTE", "1")
    job = _matter(jc)
    seen = {}

    def spy(reads, template, roots, chain_data, read_as=None):
        seen["reads"] = list(reads)
        seen["real"] = real(reads, template, roots, chain_data, read_as=read_as)
        raise RuntimeError("stop after the catalogue")
    real = typed_rows.build_catalog
    monkeypatch.setattr(typed_rows, "build_catalog", spy)
    assert job_chain.quote_job(job["args"]), "the stand-in matter must be a checklist-shaped job"
    with pytest.raises(job_chain.ChainStop):
        job_chain.step_fill(job)
    assert [r["path"] for r in seen["reads"]] == ["%s/%s" % (FOLDER, x) for x in (LEASE, SCHED, LEDGER)], seen["reads"]
    assert len(seen["real"].docs) > 0, "the catalogue holds no document"
