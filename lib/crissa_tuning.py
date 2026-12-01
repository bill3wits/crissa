"""HIS TUNED VALUES AS CONFIG, NEVER CODE (G13, the User 2026-11-08: "I want to not miss anything I had in house when I start using main ...
the structure should be the same in house as much as can be standardized").

The house tuned its ear, its door watch, its presence and its camera through ~60 environment values in unit drop-ins
(`ear-bridge.service.d`, `rail-stt.service.d`, `rail-presence.service.d`, `rail-camera.service.d`). The kit reads the SAME names (87 of 97
measured 11-08) but had nowhere for a person's own values to live except a shell profile. This is that place:

    <state home>/tuning.local.json   (CRISSA_TUNING_LOCAL names another)
    {"env": {"RAIL_STT_SILERO_THR": "0.35", ...}, "why": {"RAIL_STT_SILERO_THR": "his words / the drop-in it came from"}}

`apply()` runs at the launcher's start, BEFORE the person's environment is captured (scripts/crissa.py PERSON_ENV), so the values reach
the launcher's children and a launcher service alike. The environment WINS: a name already set (the shell, a unit) is never overwritten,
so a one-off `RAIL_STT_SILERO_THR=0.5 crissa.py` is still a one-off. Not a guard: a file that cannot be read or a bad entry is named in the
launcher's log and skipped - nothing refuses to start. The machine's own environment (PATH, HOME, LD_*, the session bus) is not tuning and
is refused by name. Kill CRISSA_TUNING_LOCAL=0 (CRISSA_TUNING_LOCAL in the kit). `crissa.py --plan` lists what applied.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

SWITCH = "CRISSA_TUNING_LOCAL"
NAME = re.compile(r"[A-Z][A-Z0-9_]{1,80}")
REFUSED = re.compile(r"(PATH|HOME|USER|LOGNAME|SHELL|LANG|DISPLAY|XAUTHORITY|XDG_.*|DBUS_.*|PULSE_.*|LD_.*|PYTHON.*|VIRTUAL_ENV|SSH_.*)")


def path(env=None) -> Path:
    e = os.environ if env is None else env
    got = str(e.get("CRISSA_TUNING_PATH") or "").strip()
    if got:
        return Path(got).expanduser()
    try:
        import crissa_home
        return Path(crissa_home.HOME) / "tuning.local.json"
    except Exception:  # noqa: BLE001
        return Path.home() / ".crissa" / "tuning.local.json"


def load(env=None) -> "tuple[dict, list]":
    """({name: value}, problems). Absent file = ({}, [])."""
    e = os.environ if env is None else env
    if str(e.get(SWITCH, "1")).strip().lower() in ("0", "off", "false", "no"):
        return {}, []
    p = path(e)
    if not p.exists():
        return {}, []
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        raw = d.get("env") if isinstance(d, dict) else None
        if not isinstance(raw, dict):
            raise ValueError('expected {"env": {"NAME": "value"}}')
    except (OSError, ValueError) as ex:
        return {}, [f"{p} is not usable ({ex}): none of your tuned values applied"]
    out, problems = {}, []
    for k, v in raw.items():
        if not isinstance(k, str) or not NAME.fullmatch(k):
            problems.append(f"{p}: {k!r} is not an environment name")
        elif REFUSED.fullmatch(k):
            problems.append(f"{p}: {k} is the machine's environment, not a tuned value (refused)")
        elif isinstance(v, (dict, list)) or v is None:
            problems.append(f"{p}: {k} needs a text or number value")
        else:
            out[k] = v if isinstance(v, str) else (("1" if v else "0") if isinstance(v, bool) else str(v))
    return out, problems


# THE KIT'S DEFAULTS ARE HIS WALL (foreman 84's ruling 2026-11-28, the WALL PARITY TABLE: "Do I need to request that all parts of
# what I just used be included? Really?"). config/crissa-wall-defaults.json ships with the kit, {"env": {...}, "why": {...}}: build
# 23's switches and his conversation's features, as his Wall runs them. Applied AFTER the person's own tuning.local.json and only
# where nothing is set, so the order is: the environment (a unit drop-in, a shell) > tuning.local.json > the shipped defaults. One
# source of truth: a feature found at fault is switched off in that file, for him and for strangers alike. Kill CRISSA_WALL_DEFAULTS=0.
DEFAULTS_SWITCH = "CRISSA_WALL_DEFAULTS"
DEFAULTS_FILE = "crissa-wall-defaults.json"


def defaults_path(env=None) -> Path:
    e = os.environ if env is None else env
    got = str(e.get("CRISSA_WALL_DEFAULTS_PATH") or "").strip()
    return Path(got).expanduser() if got else Path(__file__).resolve().parents[1] / "config" / DEFAULTS_FILE


def load_defaults(env=None) -> "tuple[dict, list]":
    """The kit's shipped defaults ({name: value}, problems) by load()'s rules; ({}, []) when CRISSA_WALL_DEFAULTS=0 or no file."""
    e = os.environ if env is None else env
    if str(e.get(DEFAULTS_SWITCH, "1")).strip().lower() in ("0", "off", "false", "no"):
        return {}, []
    p = defaults_path(e)
    return load(dict(e, CRISSA_TUNING_PATH=str(p), **{SWITCH: "1"})) if p.exists() else ({}, [])


def apply(env=None, log=None) -> dict:
    """Put the tuned values into `env` (default os.environ) where nothing is set yet, then the kit's shipped defaults where still
    nothing is set. {"path", "applied", "kept", "problems", "defaults_path", "defaults_applied"}"""
    target = os.environ if env is None else env
    vals, problems = load(target)
    applied, kept = [], []
    for k, v in sorted(vals.items()):
        if k in target:
            kept.append(k)
        else:
            target[k] = v
            applied.append(k)
    dvals, dproblems = load_defaults(target)
    dapplied = []
    for k, v in sorted(dvals.items()):
        if k not in target:
            target[k] = v
            dapplied.append(k)
    out = {"path": str(path(target)), "applied": applied, "kept": kept, "problems": problems + dproblems,
           "defaults_path": str(defaults_path(target)), "defaults_applied": dapplied}
    if log:
        for pr in problems + dproblems:
            log("tuning  " + pr)
        if applied:
            log("tuning  %d tuned value(s) from %s" % (len(applied), out["path"]))
        if dapplied:
            log("tuning  %d kit default(s) from %s" % (len(dapplied), out["defaults_path"]))
    return out
