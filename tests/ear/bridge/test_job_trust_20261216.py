"""b30: a background job runs for the User who started it (job_trust). A guest speaking while a queued job runs must not
make the job's reads and sums refused halfway; nothing outside the queue's job gains the User's standing."""
from __future__ import annotations

import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import (board_call, calculate_call, helpers_call, job_queue, job_trust, judge_call,  # noqa: E402
                           local_docs, review_call)

TOOLS = (calculate_call, local_docs, helpers_call, review_call)


@pytest.fixture()
def guest_spoke_last(tmp_path, monkeypatch):
    monkeypatch.setattr(job_queue, "HOME", tmp_path)
    monkeypatch.setattr(board_call, "HOME", tmp_path)
    monkeypatch.setenv("CRISSA_JOB_QUEUE", "1")
    monkeypatch.setattr(job_queue, "HEAT_READ", lambda: None)
    job_queue.reset_for_tests()
    job_queue.note_asker("bau", True)                 # the User starts the job ...
    yield
    for m in TOOLS + (job_queue, judge_call):
        m.note_asker("bau", True) if m is not judge_call else m.note_asker("bau", True, "")
    job_queue.reset_for_tests()


def _guest_turn():
    for m in TOOLS:
        m.note_asker("guest", False)                  # ... and then a guest speaks


def test_outside_a_job_a_guest_is_a_guest(guest_spoke_last):
    _guest_turn()
    assert job_trust.on() is False
    assert [m._is_user() for m in TOOLS] == [False] * 4


def test_inside_a_queued_job_the_tools_count_it_as_the_users(guest_spoke_last):
    seen = []
    job_queue.register_kind("probe", lambda job, i, t: seen.append([m._is_user() for m in TOOLS]) or "ok")
    jid = job_queue.enqueue("probe", {}, ["one"])
    _guest_turn()
    job_queue.drain()
    assert job_queue.status(jid)["state"] == "done"
    assert seen == [[True] * 4]
    assert job_trust.on() is False                    # gone after the job


def test_the_worker_thread_runs_jobs_trusted(guest_spoke_last):
    seen, done = [], threading.Event()

    def fn(job, i, t):
        seen.append(calculate_call._is_user())
        done.set()
        return "ok"
    job_queue.register_kind("probe2", fn)
    _guest_turn()
    job_queue.start()
    job_queue.enqueue("probe2", {}, ["one"])
    assert done.wait(10)
    job_queue.stop()
    assert seen == [True]


def test_another_thread_gains_nothing_while_a_job_is_trusted(guest_spoke_last):
    _guest_turn()
    other = []
    with job_trust.active():
        t = threading.Thread(target=lambda: other.append(calculate_call._is_user()))
        t.start()
        t.join()
        assert calculate_call._is_user() is True
    assert other == [False]


def test_approving_is_never_borrowed_from_a_job(guest_spoke_last):
    judge_call.note_asker("guest", False, "")
    with job_trust.active():
        assert judge_call._is_user() is False        # APPROVED is a person speaking now, never the worker


def test_kill_switch(guest_spoke_last, monkeypatch):
    monkeypatch.setenv("CRISSA_JOB_TRUST", "0")
    _guest_turn()
    with job_trust.active():
        assert calculate_call._is_user() is False
