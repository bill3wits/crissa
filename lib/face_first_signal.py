"""HER FACE FIRST: the pause-aware signal for the gate (2026-12-06, job 5b; DARK: nothing is published unless HOUSE_FACE_FIRST_SIGNAL
names a file).

house-speak's relief valve knows, at every poll while it waits for a piece, whether the valve owns this wait (a planned hold or her
loop is on), how many seconds of picture are in hand (bank_s) and the floor it keeps (floor_s). `publish()` writes that as one JSON
record, atomically: {t, on_air, in_pause, bank_s, floor_s}. The gate reads it with `read()`: a record older than `ttl_s` (default 3 s;
the valve polls about twice a second while it waits) is STALE and counts as no signal, so the gate falls back to the Wall's on_air
state and a dead publisher can never hold work. Never raises.
"""
from __future__ import annotations

import builtins
import json
import math
import os
import time


def _ms_floor(x: float) -> float:
    # FLOOR to 1 ms, never round up: a rounded-up t is later than the reader's own clock and read() calls a negative age stale
    return math.floor(float(x) * 1000.0) / 1000.0


def path_from_env() -> str:
    return os.environ.get("HOUSE_FACE_FIRST_SIGNAL", "").strip()


def publish(path: str, *, on_air: bool, in_pause: bool, bank_s=None, floor_s=None, now: float | None = None) -> bool:
    if not path:
        return False
    rec = {"t": _ms_floor(time.time() if now is None else float(now)), "on_air": bool(on_air), "in_pause": bool(in_pause)}
    if bank_s is not None:
        rec["bank_s"] = round(float(bank_s), 3)
    if floor_s is not None:
        rec["floor_s"] = round(float(floor_s), 3)
    tmp = "%s.%d.tmp" % (path, os.getpid())
    try:
        with builtins.open(tmp, "w") as f:
            json.dump(rec, f)
        os.replace(tmp, path)
        return True
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        return False


def read(path: str, ttl_s: float = 3.0, now: float | None = None):
    """The record, or None when absent, unreadable or stale."""
    if not path:
        return None
    try:
        with open(path) as f:
            rec = json.load(f)
        age = (time.time() if now is None else float(now)) - float(rec["t"])
        if age < 0 or age > ttl_s:
            return None
        return rec
    except (OSError, ValueError, KeyError, TypeError):
        return None


# ---- THE VOICE-TURN-OPEN RECORD (design §8): "a voice turn is open" from his words (spoken or typed) to the last piece of her reply -------
# A SEPARATE file (the valve's record above is rewritten whole every poll and would clobber a field): {t, open, reply_done}. The ear bridge
# writes open at 'heard' and reply_done when her whole reply has arrived; the gate reads it with the Wall's on_air: busy while open and
# not (reply_done and her sound is off the air). Fail open: no file, an unreadable file or one older than max_age_s is never busy.
def turn_path(sig_path: str | None = None) -> str:
    p = os.environ.get("HOUSE_FACE_FIRST_TURN_FILE", "").strip()
    if p:
        return p
    sp = path_from_env() if sig_path is None else sig_path
    return (sp + ".turn") if sp else ""


def publish_turn(path: str, *, open: bool, reply_done: bool = False, now: float | None = None) -> bool:
    if not path:
        return False
    rec = {"t": _ms_floor(time.time() if now is None else float(now)), "open": bool(open), "reply_done": bool(reply_done)}
    tmp = "%s.%d.tmp" % (path, os.getpid())
    try:
        with builtins.open(tmp, "w") as f:
            json.dump(rec, f)
        os.replace(tmp, path)
        return True
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        return False


def read_turn(path: str, max_age_s: float = 130.0, now: float | None = None):
    """The turn record when it says open and is younger than max_age_s, else None."""
    if not path:
        return None
    try:
        with open(path) as f:
            rec = json.load(f)
        age = (time.time() if now is None else float(now)) - float(rec["t"])
        if age < 0 or age > max_age_s or not rec.get("open"):
            return None
        return rec
    except (OSError, ValueError, KeyError, TypeError):
        return None
