"""Her air window, read from EVERY gate file (b30 2026-12-16).

Measured on a live Wall: the ear's on-air readers (ear_loop.her_air_now and veto_first's speak gate) read only
`<home>/house-tts-gate.json`, the name lib/audio_sink gives the gate when HOUSE_TTS_GATE is unset. The bridge's own
settings seed HOUSE_TTS_GATE with `<home>/tts-gate.json`, and the voice it starts for each line inherits that, so on
every live line her air window (air_at / air_until) is written to tts-gate.json and house-tts-gate.json is touched only
by a voice run outside the bridge (a drill, a tester). The on-air readers saw a stale file all day: the echo learner
never learned, the interrupt margin had no level for her, and the short-line hangover, the on-air cap, the on-air open
guard and the her-line veto never saw her talking. self_echo (round 14) already reads both files; this is the same
list (self_echo.gate_paths: the file HOUSE_TTS_GATE names, tts-gate.json, house-tts-gate.json) for the air readers.
Her line is on the air when ANY gate file says so.

Kill: CRISSA_EAR_AIR_GATE_BOTH=0 (house-tts-gate.json alone, as before).
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from .home import HOME

SINGLE = "house-tts-gate.json"


def both_on() -> bool:
    return os.environ.get("CRISSA_EAR_AIR_GATE_BOTH", "1").strip().lower() not in ("0", "false", "no", "off")


def paths() -> list[Path]:
    """The gate files that may hold her air window, in self_echo's order (the switch off: house-speak's file only)."""
    if not both_on():
        return [HOME / SINGLE]
    from .self_echo import gate_paths

    return list(dict.fromkeys(gate_paths()))


def read_gates(paths_: list[Path] | None = None) -> list[dict[str, Any]]:
    """Every readable gate file, as dicts (a missing or broken file is left out)."""
    out: list[dict[str, Any]] = []
    for p in (paths() if paths_ is None else paths_):
        try:
            g = json.loads(Path(p).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(g, dict):
            out.append(g)
    return out


def air_on(g: dict[str, Any], now: float) -> bool:
    """One gate's rule (ear_loop's since round 14): from 0.3 s before air_at to 0.6 s after air_until; with no end yet,
    while it says speaking. A gate that says speaking with no end and no write for the stuck-gate time is stale."""
    try:
        at = float(g.get("air_at") or 0.0)
        until = float(g.get("air_until") or 0.0)
        updated = float(g.get("updated_ts") or 0.0)
    except (TypeError, ValueError):
        return False
    if not at or at - 0.3 > now:
        return False
    if until:
        return now <= until + 0.6
    if not g.get("speaking"):
        return False
    if updated and both_on():
        from .tts_gate import STUCK_GATE_S

        if now - updated > STUCK_GATE_S:
            return False
    return True


def air_now(now: float, paths_: list[Path] | None = None) -> bool:
    """Is one of her lines on the air by any gate file?"""
    return any(air_on(g, now) for g in read_gates(paths_))
