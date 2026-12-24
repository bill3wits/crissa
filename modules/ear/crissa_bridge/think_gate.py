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


# 12-19 (the Wall's globe, TOOLS state): a tool call really in flight.  <home>/run/tool-round.json {"since", "token", "name"}
# is written (temp file + rename) the moment a tool round's functions start to run and removed the moment they return, and
# again when the turn ends or is cancelled. The Wall ignores a mark older than 90 s. Default on (EAR_BRIDGE_TOOL_ROUND_MARK=0 = never written).
def tool_mark_on() -> bool:
    return str(os.environ.get("EAR_BRIDGE_TOOL_ROUND_MARK", "1")).strip().lower() not in ("0", "false", "no", "off")


def tool_path(home: Path | None = None) -> Path:
    return Path(home or HOME) / "run" / "tool-round.json"


def tool_begin(token: int, name: str = "", *, home: Path | None = None, now: float | None = None) -> None:
    if not tool_mark_on():
        return
    p = tool_path(home)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".%d.tmp" % os.getpid())
        tmp.write_text(json.dumps({"since": round(time.time() if now is None else float(now), 3), "token": int(token or 0),
                                   "name": str(name)[:80]}) + "\n", encoding="utf-8")
        with _LOCK:
            os.replace(tmp, p)
    except Exception:  # noqa: BLE001 - a mark for the Wall never costs a tool round
        pass


def tool_end(*, home: Path | None = None, now: float | None = None) -> None:
    """12-20: the mark is not deleted (the Wall reads at 5 Hz and a round of 80 ms would be missed): it is rewritten with
    "ended". A mark already ended is left alone. Never raises."""
    try:
        p = tool_path(home)
        with _LOCK:
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return
            if not isinstance(d, dict) or d.get("ended"):
                return
            d["ended"] = round(time.time() if now is None else float(now), 3)
            tmp = p.with_name(p.name + ".%d.tmp" % os.getpid())
            tmp.write_text(json.dumps(d) + "\n", encoding="utf-8")
            os.replace(tmp, p)
    except Exception:  # noqa: BLE001 - a mark for the Wall never costs a tool round
        pass
