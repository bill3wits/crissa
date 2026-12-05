"""Build 25 item 24 (a): one line for every utterance the ear drops, and why (<home>/logs/ear-drops.jsonl).

Until now a heard utterance could vanish with no record (rehearsal 12-03: 'Go on.' and 'Crissa, stop.' left nothing in
any log). Each drop site calls note(why, dur_s, ...). Switch CRISSA_EAR_DROP_LOG (code default off; the shipped
defaults turn it on), kill 0. Logging only: nothing about a drop changes."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from .home import HOME

ON_ENV = "CRISSA_EAR_DROP_LOG"


def on() -> bool:
    return os.environ.get(ON_ENV, "0").strip().lower() in ("1", "true", "yes", "on")


def log_path() -> Path:
    return HOME / "logs" / "ear-drops.jsonl"


def note(why: str, dur_s: float | None = None, **extra) -> None:
    if not on():
        return
    row = {"ts": round(time.time(), 3), "why": why}
    if dur_s is not None:
        try:
            row["dur_s"] = round(float(dur_s), 2)
        except (TypeError, ValueError):
            pass
    row.update({k: v for k, v in extra.items() if v is not None})
    try:
        p = log_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError:
        pass
