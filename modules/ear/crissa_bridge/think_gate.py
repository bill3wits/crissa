"""Her brain is thinking her first clause: a file the drawing service reads (2026-11-25, crissa-09 with crissa-1d;
dd's order after A7: her brain runs at about 50 tok/s instead of 122 while FlashHead draws, so the service primes nothing
while it is there).

    <home>/run/brain-busy.json  {"since": epoch, "token": n, "why": "first_clause"}

Written (temp file + rename) when a turn goes to her brain - speculative drafts and every re-send included - and removed
the moment her first clause is in hand, or when the turn ends (cancel, error, done). The service stats it per tick and
treats a 'since' older than 8 s as stale (HOUSE_FLASHHEAD_THINK_FILE), so a crashed bridge never freezes her drawing.
Dark: EAR_BRIDGE_BRAIN_BUSY_SIGNAL=1 (off = no file, and an old one is never written or read by the bridge)."""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

from .home import HOME

_LOCK = threading.Lock()


def on() -> bool:
    return str(os.environ.get("EAR_BRIDGE_BRAIN_BUSY_SIGNAL", "0")).strip().lower() in ("1", "true", "yes", "on")


def path(home: Path | None = None) -> Path:
    return Path(home or HOME) / "run" / "brain-busy.json"


def busy(token: int, why: str = "first_clause", *, home: Path | None = None, now: float | None = None) -> None:
    """Her brain starts thinking this turn's first clause."""
    if not on():
        return
    p = path(home)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".%d.tmp" % os.getpid())
        tmp.write_text(json.dumps({"since": round(time.time() if now is None else float(now), 3), "token": int(token),
                                   "why": str(why)}) + "\n", encoding="utf-8")
        with _LOCK:
            os.replace(tmp, p)
    except OSError:
        pass


def done(*, home: Path | None = None) -> None:
    """Her first clause is in hand, or the turn is over: the file goes."""
    if not on():
        return
    try:
        with _LOCK:
            path(home).unlink()
    except OSError:
        pass
