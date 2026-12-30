"""The password hold's own brake, for this module's service (build 31, S88). ONE implementation: lib/crissa_hold_lockout.py, which
the stdlib presence lamp (lib/crissa_presence.py) imports too. This file only reaches it (never a second copy): first the vendored
copy beside this module (the manifest's `vendor` map lays it, as it does crissa_home), then <pack>/lib.

IF NEITHER LOADS (a lay that missed the file, a stale copy, anything raised while loading) THIS FILE NEVER RAISES: a stand-in answers
as mode 0 (nothing counted, written or refused: the password hold is exactly as it was before the brake) and ONE log line says
`hold lockout not loaded: <why>`. LOADED says which one is here."""
from __future__ import annotations

import sys
import time

LOADED = False
_WHY = ""
_impl = None
try:
    from . import crissa_hold_lockout as _impl            # the vendored copy beside this module
except Exception as _e1:                                  # noqa: BLE001 (ImportError, or anything raised while loading it)
    try:
        from . import paths as _paths
        _lib = str(_paths.PACK / "lib")
        if _lib not in sys.path:
            sys.path.insert(0, _lib)
        import crissa_hold_lockout as _impl                 # noqa: F811  (the pack's lib)
    except Exception as _e2:                               # noqa: BLE001
        _impl = None
        _WHY = "%s: %s; %s: %s" % (type(_e1).__name__, str(_e1)[:80], type(_e2).__name__, str(_e2)[:80])

# THE STAND-IN FIRST (always): mode 0, nothing counted, written or refused.
ENV = "CRISSA_PASSWORD_HOLD_LOCKOUT"
LIMIT, LOCK_S, CHECK = 5, 600.0, "password_hold_lockout"
REASON = REASON_ORIGIN = REASON_TYPE = ""


def mode(env=None) -> str:                                  # the stand-in: always 0
    return "0"


def now() -> float:
    return time.time()


def header_verdict(headers, own_port: int) -> tuple:
    return "", ""


class Lockout:                                              # never built at mode 0
    def __init__(self, *a, **k):
        raise RuntimeError("hold lockout not loaded")


if _impl is not None:
    try:                                                    # a copy that loads but lacks a name is the stand-in too (all or nothing)
        _a = (_impl.ENV, _impl.LIMIT, _impl.LOCK_S, _impl.CHECK, _impl.REASON, _impl.REASON_ORIGIN, _impl.REASON_TYPE)
        _b = (_impl.Lockout, _impl.header_verdict, _impl.mode, _impl.now)
        ENV, LIMIT, LOCK_S, CHECK, REASON, REASON_ORIGIN, REASON_TYPE = _a
        Lockout, header_verdict, mode, now = _b
        LOADED = True
    except Exception as _e3:                               # noqa: BLE001
        _WHY = "%s: %s" % (type(_e3).__name__, str(_e3)[:100])
if not LOADED:
    import os as _os
    print("hold lockout not loaded: %s (the switch reads %r; the hold works as at 0)"
          % (_WHY, _os.environ.get("CRISSA_PASSWORD_HOLD_LOCKOUT", "report")), flush=True)  # ONE line, when this file is first imported
