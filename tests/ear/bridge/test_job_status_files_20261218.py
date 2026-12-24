"""12-18 demo rehearsal, cause D: job_status of the helpers job printed its stored line 'Done: the X is filled as a draft; the checker is on it.'
for ever, even when the check had finished and a CHECKED copy was written. The status now states the files' true state from the
records, through job_facts.deliverables (the same lines the turn's facts block gives)."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "modules" / "ear") not in sys.path:
    sys.path.insert(0, str(ROOT / "modules" / "ear"))

from crissa_bridge import job_queue, local_docs, review_ledger, template_fill  # noqa: E402

LINE = "Done: the underwriting summary is filled as a draft, 1 of 25 fields said Not stated; the checker is on it."


@pytest.fixture()
def home(tmp_path, monkeypatch):
    docs = tmp_path / "documents" / "Projects" / "Deal One"
    docs.mkdir(parents=True)
    (docs / "template_summary.xlsx").write_bytes(b"x")
    (docs / "02_t12.xlsx").write_bytes(b"x")
    (tmp_path / "outputs").mkdir()
    monkeypatch.setattr(local_docs, "HOME", str(tmp_path))
    monkeypatch.setattr(template_fill, "HOME", str(tmp_path), raising=False)
    monkeypatch.setenv("CRISSA_TEMPLATE_OUT_DIR", str(tmp_path / "outputs"))
    monkeypatch.delenv("CRISSA_JOB_FACTS", raising=False)
    review_ledger.clear()
    yield tmp_path
    review_ledger.clear()


def _job():
    steps = [{"title": "Helpers read 02_t12.xlsx", "state": "done"}, {"title": "Fill the underwriting summary as a draft", "state": "done"}]
    return {"id": "job-1", "kind": "helpers", "title": "Helpers read the documents", "state": "done", "steps": steps, "error": "",
            "line": LINE, "args": {"jobs": [{"document": "Projects/Deal One/02_t12.xlsx"}]}}


def _record(home, **kw):
    src, _e = local_docs.resolve_readable_file("Projects/Deal One/02_t12.xlsx")
    rec = {"template": "template_summary.xlsx", "output": "summary-DRAFT.xlsx", "status": "DRAFT", "made_at": time.time(), "reviews": 0,
           "deals": [review_ledger.deal_key(str(src))]}
    rec.update(kw)
    (home / "outputs" / "summary-DRAFT.xlsx").write_bytes(b"x")
    (home / "outputs" / "summary-DRAFT.review.json").write_text(json.dumps(rec))


def test_status_says_checked_copy_written_when_it_is(home):
    _record(home, reviews=1, last_flags=[])
    (home / "outputs" / "summary-CHECKED.xlsx").write_bytes(b"x")
    t = job_queue._describe(_job())
    assert "CHECKED copy written (summary-CHECKED.xlsx)" in t, t


def test_status_says_draft_check_not_run_before_the_check(home):
    _record(home)
    t = job_queue._describe(_job())
    assert "DRAFT written (summary-DRAFT.xlsx); the check has not run yet" in t, t


def test_status_says_held_with_reasons(home):
    _record(home, reviews=1, last_flags=["MISMATCH: rentable_sqft = 21,600 under a different label"])
    t = job_queue._describe(_job())
    assert "NOT checked: the check held it with 1 flag (MISMATCH: rentable_sqft" in t, t


def test_the_stored_line_is_kept_but_marked_as_written_then(home):
    _record(home, reviews=1, last_flags=[])
    t = job_queue._describe(_job())
    assert "1 of 25 fields said Not stated" in t and "written when the job finished" in t


def test_no_record_of_a_file_says_so_and_another_kind_prints_as_before(home):
    t = job_queue._describe(_job())
    assert "template summary: not started" in t                 # the records name no file: that is the true state
    j = _job(); j["kind"] = "judge"
    t2 = job_queue._describe(j)
    assert "THE FILES NOW" not in t2 and "What it says it did: " + LINE in t2


def test_job_status_tool_text_names_no_typed_job_id(monkeypatch):
    """The tool's own text carried 'e.g. job-3'; a brain that had started no job called job_status with {"job": "job-3"} as its first move
    (accept-d0-10). The text states when it applies and where the id comes from."""
    monkeypatch.setenv("CRISSA_JOB_QUEUE", "1")
    t = next(x for x in job_queue.tools() if x["function"]["name"] == "job_status")
    txt = json.dumps(t)
    assert "job-3" not in txt and "start_background_job" in txt
