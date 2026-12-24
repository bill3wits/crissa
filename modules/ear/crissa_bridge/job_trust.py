"""(build 30) A background job runs for the User who started it.

The document, calculator, helper and review tools check that the LAST turn came from the identified User. A job on the
background queue (job_queue.py) outlives that turn: if a guest spoke meanwhile, its sums and reads would be refused halfway.
Every job on the queue was started by an identified User's turn (the start tool, the judge's enqueue and the helpers are User
only), so the queue's worker thread runs each job inside `active()`, and those tools count calls made IN THAT THREAD as the
User's. No other thread is affected. Kill: CRISSA_JOB_TRUST=0 (the tools check the last turn only, as before).
"""
from __future__ import annotations

import os
import threading

_T = threading.local()


def enabled(env: dict | None = None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("CRISSA_JOB_TRUST", "1")).strip().lower() not in ("0", "off", "false", "no")


def on() -> bool:
    """True only inside the queue worker's job, in that thread."""
    return enabled() and bool(getattr(_T, "depth", 0))


class active:
    def __enter__(self):
        _T.depth = getattr(_T, "depth", 0) + 1
        return self

    def __exit__(self, *a):
        _T.depth = max(0, getattr(_T, "depth", 0) - 1)
        return False
