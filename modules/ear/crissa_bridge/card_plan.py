"""(b30 12-17, S1 of share PLAN-20261217-card-turn-taking.md) THE CARD PLAN, REPORT ONLY: the bridge tells the drawing service
where her turn is (his mic opened or closed, her brain was asked, her first clause is in hand, a tool round, the turn ended), and the
service only LOGS what it would do with the card ('card_plan' rows: hold / draw the next piece one size down / go, and the
time the card would be free until). Nothing is held, nothing changes size. To be read against his next drill, before
S3 (hold / go) is built.

    POST <flashhead>/card/plan {"event": "...", "token": n, "why": "...", "t": epoch}

Sent from a daemon thread (a slow or absent service never costs a turn: 0.5 s timeout, a full queue drops the event).
EAR_BRIDGE_CARD_PLAN = report (default) | 0 (off: nothing is sent)."""
from __future__ import annotations

import json
import os
import queue
import threading
import time
import urllib.request

from . import settings

EVENTS = ("mic_on", "mic_end", "brain_busy", "first_clause", "tool_round", "turn_end", "brain_start", "brain_done")   # b30 12-18: the last two = brain_signal.py
_Q: "queue.Queue" = queue.Queue(maxsize=64)
_LOCK = threading.Lock()
_WORKER: list = []


def on() -> bool:
    return str(os.environ.get("EAR_BRIDGE_CARD_PLAN", "report")).strip().lower() not in ("0", "off", "false", "no", "")


def _url() -> str:
    return settings.url("flashhead", path="/card/plan")


def _post(body: dict) -> None:
    req = urllib.request.Request(_url(), data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=0.5) as r:
            r.read(256)
    except Exception:  # noqa: BLE001 - a report never costs a turn
        pass


def _run() -> None:
    while True:
        body = _Q.get()
        if body is None:
            return
        _post(body)


def names(calls) -> str:
    """The tool names of a round, for the report's why ('' when none can be read)."""
    out = []
    try:
        items = list(calls or [])
    except TypeError:                          # a round's calls as one object (not a list): no names
        items = []
    for c in items:
        try:
            f = c.get("function") if isinstance(c, dict) else None
            n = (c.get("name") if isinstance(c, dict) else None) or (f.get("name") if isinstance(f, dict) else None)
        except Exception:  # noqa: BLE001
            n = None
        if n:
            out.append(str(n))
    return ",".join(out)[:80]


def note(event: str, token=None, why: str = "", *, now: float | None = None, send=None) -> dict | None:
    """Queue one turn event for the drawing service's report. Returns the body queued (None when off or unknown)."""
    if not on() or event not in EVENTS:
        return None
    body = {"event": event, "why": str(why or "")[:80], "t": round(time.time() if now is None else float(now), 3)}
    if token is not None:
        try:
            body["token"] = int(token)
        except (TypeError, ValueError):
            pass
    if send is not None:                       # tests: the sender, called inline
        send(body)
        return body
    with _LOCK:
        if not _WORKER or not _WORKER[0].is_alive():
            t = threading.Thread(target=_run, name="card-plan", daemon=True)
            t.start()
            _WORKER[:] = [t]
    try:
        _Q.put_nowait(body)
    except queue.Full:
        return None
    return body
