"""b30 12-18 talkfix: a typed example VALUE in a tool's text became a fact the brain said (1.25 for a 1.20x covenant)."""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import calculate_call as C, job_facts, review_ledger  # noqa: E402

TYPED = re.compile(r"(\be\.g\.|\bfor example\b|\bsuch as\b)[^)]*\d", re.I)


def _descs():
    props = C.TOOL["function"]["parameters"]["properties"]
    for k, v in props.items():
        yield k, v.get("description", "")


def test_no_typed_numeric_example_in_any_calculate_parameter_description():
    bad = {k: d for k, d in _descs() if TYPED.search(d)}
    assert not bad, bad


def test_threshold_says_the_value_comes_from_a_document_read_in_the_job():
    props = C.TOOL["function"]["parameters"]["properties"]
    for k in ("threshold", "min_dscr"):
        low = props[k]["description"].lower()
        assert "document" in low and "never a default" in low, k


@pytest.fixture
def job(monkeypatch):
    monkeypatch.setenv("CRISSA_CALCULATE_TOOL", "1")
    monkeypatch.setenv("CRISSA_JOB_FACTS", "1")
    monkeypatch.delenv("CRISSA_CALC_SOURCE_NOTE", raising=False)
    C.note_asker("user", True)
    job_facts.clear()
    review_ledger.clear()
    job_facts.note_ran([{"name": "read_document", "args": {"path": "/x/loan-terms.txt"},
                         "result": "Loan terms\nMinimum DSCR covenant: 1.20x tested quarterly\nLoan amount 1,000,000"}])
    yield
    job_facts.clear()
    review_ledger.clear()


def _call(th):
    return C.run("calculate", {"action": "expr", "expression": "552800 / 461049.04", "label": "DSCR", "threshold": th})


def test_a_threshold_found_in_no_document_gets_a_plain_note_naming_the_documents_figure(job):
    out = _call(1.25)
    assert "minimum 1.25 was not found in the documents read in this job" in out and "check the source" in out
    assert "1.20" in out.split("check the source", 1)[1]            # the job's own covenant for that label is named


def test_a_threshold_the_documents_state_gets_no_note(job):
    assert "not found in the documents" not in _call(1.2)


def test_no_open_job_no_note(monkeypatch):
    monkeypatch.setenv("CRISSA_CALCULATE_TOOL", "1")
    C.note_asker("user", True)
    job_facts.clear()
    review_ledger.clear()
    assert "not found in the documents" not in _call(1.25)


def test_switch_off(job, monkeypatch):
    monkeypatch.setenv("CRISSA_CALC_SOURCE_NOTE", "0")
    assert "not found in the documents" not in _call(1.25)
