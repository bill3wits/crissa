"""12-26 drill (S52): 'is it checked?' asked while a fill runs. job_status with no job id listed the six newest jobs OLDEST FIRST with
the running fill last and no sentence that it runs; the brain answered from the newest finished copy. CRISSA_JOB_STATUS_RUNNING:
report (log the text it would return) | 1 (return it: running jobs first, said plainly) | 0 (the text of before, to the character).
Stand-in records are shaped like job-17..job-22 of the drill (invented demo project)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "modules" / "ear") not in sys.path:
    sys.path.insert(0, str(ROOT / "modules" / "ear"))

from crissa_bridge import display_call, job_queue  # noqa: E402

HSTEPS = ["Helpers read 01_offering_memo.pdf, 02_t12.xlsx", "Run the sums the underwriting summary needs", "Fill the underwriting summary as a draft"]


def _helpers(n, state, steps_done):
    st = [{"title": t, "state": "done" if i < steps_done else ("running" if i == steps_done else "open")} for i, t in enumerate(HSTEPS)]
    return {"id": "job-%d" % n, "seq": n, "kind": "helpers", "title": "Helpers read the documents", "state": state, "steps": st, "error": "",
            "line": "Done: the underwriting summary is filled as a draft; the checker is on it." if state == "done" else "",
            "args": {"jobs": [{"document": "Projects/Deal/01.pdf"}], "template": "underwriting_summary_template.xlsx",
                     "output_name": "underwriting summary filled %d" % ((n - 18) // 2 + 4)}}


def _judge(n, copy):
    return {"id": "job-%d" % n, "seq": n, "kind": "judge", "title": "check of underwriting summary filled %d DRAFT.xlsx" % copy, "state": "done",
            "steps": [{"title": "Check the figures in underwriting summary filled %d DRAFT.xlsx" % copy, "state": "done"}], "error": "",
            "line": "Done. The file underwriting summary filled %d CHECKED.xlsx is checked: 39 figures traced to the documents." % copy,
            "args": {"name": "underwriting-summary-filled-%d-DRAFT.xlsx" % copy}}


@pytest.fixture()
def jobs(tmp_path, monkeypatch):
    monkeypatch.setattr(job_queue, "HOME", str(tmp_path))
    monkeypatch.setenv(job_queue.ENV, "1")
    monkeypatch.setitem(job_queue._ASKER, "level", "bau")
    monkeypatch.setitem(job_queue._ASKER, "voice", True)
    monkeypatch.delenv("CRISSA_JOB_STATUS_RUNNING", raising=False)
    for j in (_judge(17, 3), _helpers(18, "done", 3), _judge(19, 4), _helpers(20, "done", 3), _judge(21, 5), _helpers(22, "running", 2)):
        job_queue._save(j)
    logged = []
    monkeypatch.setitem(display_call._JWLOG, "fn", logged.append)
    return logged


def test_old_text_lists_the_running_job_last_and_never_says_it_runs(jobs):
    # the cause, reproduced: the running fill is the LAST of six oldest-first blocks and a finished copy's line leads
    out = job_queue.run("job_status", {})
    assert out.index("job-17") < out.index("job-22")
    assert out.startswith("job-17 (check of underwriting summary filled 3 DRAFT.xlsx): done")


def test_switch_off_is_the_old_text_to_the_character(jobs, monkeypatch):
    base = job_queue.run("job_status", {})
    monkeypatch.setenv("CRISSA_JOB_STATUS_RUNNING", "0")
    assert job_queue.run("job_status", {}) == base


def test_report_returns_the_old_text_and_logs_the_new(jobs, monkeypatch):
    base = job_queue.run("job_status", {})
    monkeypatch.setenv("CRISSA_JOB_STATUS_RUNNING", "report")
    assert job_queue.run("job_status", {}) == base
    ev = [e for e in jobs if e.get("event") == "job_status_running_would"]
    assert ev and ev[0]["running"] == 1 and ev[0]["text"].startswith("NOT FINISHED")


def test_on_puts_the_running_job_first_and_says_what_it_makes(jobs, monkeypatch):
    monkeypatch.setenv("CRISSA_JOB_STATUS_RUNNING", "1")
    out = job_queue.run("job_status", {})
    assert out.startswith("NOT FINISHED")
    head = out.split("\nFINISHED")[0]
    assert "job-22" in head and "is running" in head and "underwriting summary filled 6" in head and "not written yet" in head
    assert "job-17" not in head
    rest = out.split("\nFINISHED", 1)[1]
    assert rest.index("job-21") < rest.index("job-19") < rest.index("job-17")        # newest first
    assert "39 figures traced" in rest


def test_on_names_a_finished_copy_with_its_state_from_the_files(jobs, monkeypatch, tmp_path):
    monkeypatch.setenv("CRISSA_JOB_STATUS_RUNNING", "1")
    out_dir = tmp_path / "outputs"
    out_dir.mkdir()
    (out_dir / "underwriting-summary-filled-5-CHECKED.xlsx").write_bytes(b"x")
    (out_dir / "underwriting-summary-filled-4-DRAFT.xlsx").write_bytes(b"x")
    for n, c in ((21, 5), (19, 4)):
        j = job_queue._load("job-%d" % n)
        j["args"]["out_dir"] = str(out_dir)
        job_queue._save(j)
    rest = job_queue.run("job_status", {}).split("\nFINISHED", 1)[1]
    assert "job-21 made a CHECKED copy: underwriting-summary-filled-5-CHECKED.xlsx" in rest
    assert "job-19 made no CHECKED copy: underwriting-summary-filled-4-DRAFT.xlsx stays a DRAFT" in rest


def test_on_with_nothing_running_lists_finished_only(jobs, monkeypatch):
    monkeypatch.setenv("CRISSA_JOB_STATUS_RUNNING", "1")
    j = job_queue._load("job-22")
    j["state"] = "done"
    job_queue._save(j)
    out = job_queue.run("job_status", {})
    assert "NOT FINISHED" not in out and out.startswith("FINISHED")


def test_on_keeps_a_running_job_older_than_the_six_newest(jobs, monkeypatch):
    monkeypatch.setenv("CRISSA_JOB_STATUS_RUNNING", "1")
    job_queue._save(_helpers(10, "running", 1))
    out = job_queue.run("job_status", {})
    assert "job-10" in out.split("\nFINISHED")[0]


def test_a_named_job_is_unchanged(jobs, monkeypatch):
    base = job_queue.run("job_status", {"job": "job-22"})
    monkeypatch.setenv("CRISSA_JOB_STATUS_RUNNING", "1")
    assert job_queue.run("job_status", {"job": "job-22"}) == base


def test_a_queued_check_is_waiting_not_running(jobs, monkeypatch):
    # MEND 2: one running fill + its queued check + older finished jobs
    monkeypatch.setenv("CRISSA_JOB_STATUS_RUNNING", "1")
    q = _judge(23, 6)
    q["state"] = "queued"
    q["line"] = ""
    job_queue._save(q)
    out = job_queue.run("job_status", {})
    head = out.split("\nFINISHED")[0]
    assert out.startswith("NOT FINISHED (running or waiting to start:")
    assert "job-22 is running: it is making" in head
    assert "job-23 is waiting to start: it will make the check of underwriting-summary-filled-6-DRAFT.xlsx." in head
    assert "job-23 is running" not in head
    assert head.index("job-22 is running") < head.index("job-23 is waiting")       # running before waiting
    assert "job-17" not in head


def test_report_log_counts_running_and_waiting_apart(jobs, monkeypatch):
    monkeypatch.setenv("CRISSA_JOB_STATUS_RUNNING", "report")
    q = _judge(23, 6)
    q["state"] = "queued"
    job_queue._save(q)
    job_queue.run("job_status", {})
    ev = [e for e in jobs if e.get("event") == "job_status_running_would"][0]
    assert ev["running"] == 1 and ev["waiting"] == 1
