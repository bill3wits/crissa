"""(b30 12-18, share FINDING-20261218-drawn-head-knocked-by-brain-mid-line.md) THE BRAIN SIGNAL: every brain user in the bridge process
(her turn and tool-round sends, the judge, helpers, job steps) tells the drawing service 'brain starting' just before it asks her brain and
'brain done' just after, so the drawn head can start its NEXT piece one rung down instead of finding the brain busy only at a piece's start.

    with brain_signal.working("tool round"):
        ... the brain request ...

Fire and forget through card_plan's own sender thread (0.5 s timeout, a full queue drops the event): it never blocks and never raises. Calls
nest: only the first start and the last done are sent. A missing drawing service costs nothing. CRISSA_FLASHHEAD_BRAIN_SIGNAL=0 sends nothing
(the service has its own HOUSE_FLASHHEAD_BRAIN_SIGNAL = report | 1 | 0 and decides what to do with it)."""
from __future__ import annotations

import contextlib
import os
import threading

from . import card_plan

_LOCK = threading.Lock()
_DEPTH = {"n": 0}
SEND = None                    # tests: fn(event, why) called inline instead of the card_plan thread


def on() -> bool:
    return str(os.environ.get("CRISSA_FLASHHEAD_BRAIN_SIGNAL", os.environ.get("HOUSE_FLASHHEAD_BRAIN_SIGNAL", "report"))).strip().lower() \
        not in ("0", "off", "false", "no")


def _send(event: str, why: str) -> None:
    try:
        if SEND is not None:
            SEND(event, why)
        else:
            card_plan.note(event, why=why)
    except Exception:  # noqa: BLE001 - a signal never costs a turn
        pass


def begin(why: str = "") -> None:
    try:
        if not on():
            return
        with _LOCK:
            _DEPTH["n"] += 1
            first = _DEPTH["n"] == 1
        if first:
            _send("brain_start", why)
    except Exception:  # noqa: BLE001
        pass


def end(why: str = "") -> None:
    try:
        if not on():
            return
        with _LOCK:
            _DEPTH["n"] = max(0, _DEPTH["n"] - 1)
            last = _DEPTH["n"] == 0
        if last:
            _send("brain_done", why)
    except Exception:  # noqa: BLE001
        pass


@contextlib.contextmanager
def working(why: str = ""):
    begin(why)
    try:
        yield
    finally:
        end(why)


def reset() -> None:
    with _LOCK:
        _DEPTH["n"] = 0
