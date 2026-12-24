"""THE QUIET GATE FOR BACKGROUND BRAIN WORK (build 30, live fault F1, 12-16).

WHAT HAPPENED (his closing test 11:29-11:30): the Priority gate (lib/face_first_gate.py, lane 'other') asks only 'is she on the air
THIS INSTANT'. Between two lines of ONE reply of hers (the 5 s her next line takes to draw) she is not on the air, so three
helper chats started, then ran on into her next line: the brain served them while her line drew and the drawn face fell to tiles.

THE RULE (this file): background brain work (helper chats, a job step that uses the brain, the judge's brain work) may START only when
  (a) she is not on a line (the bridge's own speak call, not only the Wall's on_air),
  (b) no reply of hers is in flight: from the turn's dispatch to the end of its last line (+ settle_s),
  (c) he has not been heard for heard_s seconds,
  (d) and the Wall does not say she is on the air.
While a conversation is open (he was heard in the last session_s seconds or a turn is open) a kind that fans out starts at most ONE
brain chat at a time (width_for()). Priority 'Tasks' (his switch) skips all of it, like the gate. A state that was never fed (a
test, a bridge that has not started a turn) is quiet. Every wait is capped (max_wait_s) and fails open: it never blocks forever.

Kill switch: CRISSA_QUIET_START=0 (default on). Knobs: CRISSA_QUIET_SETTLE_S (2.0), CRISSA_QUIET_HEARD_S (5.0),
CRISSA_QUIET_SESSION_S (90.0), CRISSA_QUIET_TURN_MAX_S (180: a turn open longer than this is a lost end, never a block).

OWN TURN (12-21): a helper run inside the turn's own tool call (ask_helpers) is part of that reply: it passes own_turn=True and is never held by
(b) or the whole-reply rule of its OWN turn (the reply cannot end until the helper returns: 176 s dead wait live 12-21 09:22). It still waits on
(a), the settle time, (c) and (d). A helper started by a background job passes nothing and keeps every rule.
Kill switch: CRISSA_QUIET_OWN_TURN_PASS=0 (default on) = own_turn is ignored.
"""
from __future__ import annotations

import os
import threading
import time

from .home import PACK_ROOT

SWITCH_ENV = "CRISSA_QUIET_START"
OWN_TURN_ENV = "CRISSA_QUIET_OWN_TURN_PASS"
NOW = time.time
SLEEP = time.sleep
_LOCK = threading.Lock()
_S = {"turn_at": 0.0, "turn_open": False, "lines": 0, "line_end": 0.0, "heard_at": 0.0, "reply_open_at": 0.0}
ON_AIR_FN = None                      # tests set it; None = the Wall's own state (face_first_gate.state_from_http)
LOG = None                            # fn(dict) the bridge sets; None = silent


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(SWITCH_ENV, "1")).strip().lower() not in ("0", "false", "no", "off", "")


def own_turn_pass_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(OWN_TURN_ENV, "1")).strip().lower() not in ("0", "false", "no", "off", "")


def _f(name: str, default: float) -> float:
    try:
        v = float(os.environ.get(name, default))
        return v if v >= 0 else default
    except ValueError:
        return default


def settle_s() -> float:
    return _f("CRISSA_QUIET_SETTLE_S", 2.0)


def heard_s() -> float:
    return _f("CRISSA_QUIET_HEARD_S", 5.0)


def session_s() -> float:
    return _f("CRISSA_QUIET_SESSION_S", 90.0)


def turn_max_s() -> float:
    return _f("CRISSA_QUIET_TURN_MAX_S", 180.0)


# ---- the bridge feeds these (each never raises) -------------------------------------------------------------------------------
def turn_begin() -> None:
    with _LOCK:
        _S.update(turn_at=NOW(), turn_open=True)


def turn_end() -> None:
    with _LOCK:
        _S.update(turn_open=False, reply_open_at=0.0)


def line_begin() -> None:
    with _LOCK:
        _S["lines"] = int(_S["lines"]) + 1


def line_end() -> None:
    with _LOCK:
        _S["lines"] = max(0, int(_S["lines"]) - 1)
        _S["line_end"] = NOW()


def heard() -> None:
    with _LOCK:
        _S["heard_at"] = NOW()
        _S["reply_open_at"] = NOW()          # b30 12-18: his words are heard; the reply is open until the turn ends (or the cap)


def reset() -> None:
    with _LOCK:
        _S.update(turn_at=0.0, turn_open=False, lines=0, line_end=0.0, heard_at=0.0, reply_open_at=0.0)


# ---- the questions ------------------------------------------------------------------------------------------------------------
def _turn_in_flight(now: float) -> bool:
    return bool(_S["turn_open"]) and (now - float(_S["turn_at"])) <= turn_max_s()


def conversation_open(now: float | None = None) -> bool:
    now = NOW() if now is None else now
    with _LOCK:
        return _turn_in_flight(now) or (_S["heard_at"] > 0 and now - float(_S["heard_at"]) <= session_s())


def whole_reply_mode(env=None) -> str:
    """CRISSA_JOB_WAIT_WHOLE_REPLY = report (default) | 1 | 0. ON: background brain work also waits from the moment his words are heard (before the
    turn is dispatched) until the turn ends, capped by CRISSA_JOB_WAIT_WHOLE_REPLY_CAP_S (30). REPORT: a 'job_wait_whole_reply' row when it would have held."""
    e = os.environ if env is None else env
    v = str(e.get("CRISSA_JOB_WAIT_WHOLE_REPLY", "report")).strip().lower()
    return "off" if v in ("0", "off", "false", "no") else ("on" if v in ("1", "on", "true", "yes") else "report")


def _reply_open(now: float) -> bool:
    at = float(_S["reply_open_at"])
    return at > 0 and now - at <= _f("CRISSA_JOB_WAIT_WHOLE_REPLY_CAP_S", 30.0)


def width_for(requested: int) -> int:
    """How many background brain chats may run at once: ONE while a conversation is open, else the requested number."""
    if not on():
        return int(requested)
    return 1 if conversation_open() else max(1, int(requested))


def _wall_on_air() -> bool:
    try:
        if ON_AIR_FN is not None:
            return bool(ON_AIR_FN())
        import sys
        lib = str(PACK_ROOT / "lib")
        if lib not in sys.path:
            sys.path.insert(0, lib)
        import face_first_gate as F
        return bool(F.state_from_http().get("on_air"))
    except Exception:  # noqa: BLE001 - fail open
        return False


def _tasks_first() -> bool:
    try:
        import sys
        lib = str(PACK_ROOT / "lib")
        if lib not in sys.path:
            sys.path.insert(0, lib)
        import face_first_gate as F
        return F.priority_now() == "tasks"
    except Exception:  # noqa: BLE001
        return False


def why_not(now: float | None = None, *, own_turn: bool = False, skipped: list | None = None) -> str:
    """'' when background brain work may start now; else the reason (a short plain phrase). own_turn=True (and the switch on): the reasons that
    are the caller's own reply (in flight, whole reply) are skipped; each is appended to `skipped` when a list is given."""
    if not on():
        return ""
    now = NOW() if now is None else now
    own = bool(own_turn) and own_turn_pass_on()
    with _LOCK:
        if int(_S["lines"]) > 0:
            return "she is on a line"
        if _turn_in_flight(now):
            if not own:
                return "a reply of hers is in flight"
            if skipped is not None:
                skipped.append("a reply of hers is in flight")
        if _S["line_end"] and now - float(_S["line_end"]) < settle_s():
            return "her last line has just ended"
        if _S["heard_at"] and now - float(_S["heard_at"]) < heard_s():
            return "he was just heard"
    if _wall_on_air():
        return "she is on the air"
    mode = whole_reply_mode()
    if mode != "off":
        with _LOCK:
            open_ = _reply_open(now)
        if open_ and own:
            if skipped is not None and mode == "on":
                skipped.append("his words are heard and her reply has not ended")
        elif open_:
            if mode == "on":
                return "his words are heard and her reply has not ended"
            if LOG:
                LOG({"event": "job_wait_whole_reply", "mode": "report", "would": "hold: his words are heard and her reply has not ended"})
    return ""


def wait_quiet(label: str = "background", max_wait_s: float = 120.0, poll_s: float = 0.4, *, own_turn: bool = False) -> str:
    """Hold until background brain work may start. Returns 'off' | 'passed' | 'released' | 'cap'. Never raises, never blocks past the cap."""
    try:
        if not on() or _tasks_first():
            return "off"
        t0 = NOW()
        held, last = False, ""
        logged_skip = False
        while True:
            sk: list = []
            w = why_not(own_turn=own_turn, skipped=sk)
            if sk and not logged_skip:
                logged_skip = True
                if LOG:
                    try:
                        LOG({"event": "quiet_own_turn_pass", "label": label, "skipped": sk[0]})
                    except Exception:  # noqa: BLE001
                        pass
            if not w:
                if held and LOG:
                    LOG({"event": "quiet_release", "label": label, "waited_s": round(NOW() - t0, 2), "outcome": "released"})
                return "released" if held else "passed"
            if NOW() - t0 >= float(max_wait_s):
                if LOG:
                    LOG({"event": "quiet_release", "label": label, "waited_s": round(NOW() - t0, 2), "outcome": "cap", "why": w})
                return "cap"
            if not held or w != last:
                held, last = True, w
                if LOG:
                    LOG({"event": "quiet_hold", "label": label, "why": w})
            SLEEP(poll_s)
    except Exception:  # noqa: BLE001
        return "off"
