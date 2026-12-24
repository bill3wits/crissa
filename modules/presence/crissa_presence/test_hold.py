"""The timed TEST hold: a file that lets a restart bring Double Secure back, for at most 12 hours.

Pure: no camera, no network, no password. Shipped OFF (CRISSA_SECURE_TEST_HOLD, default 0); the service reads this
file only with the switch at 1. The shipped rule stays: a keyboard hold never survives a restart. This is a test aid.
"""
from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path

MAX_HOURS = 12.0
SLACK_S = 60.0


def path() -> Path:
    from . import paths as _paths
    return _paths.DATA / "secure_test_hold.json"


def _now(now):
    return time.time() if now is None else float(now)


def write(hours, now=None) -> dict:
    h = float(hours)
    if not h > 0:
        raise ValueError("hours must be more than 0")
    h = min(h, MAX_HOURS)
    t = _now(now)
    rec = {"until": t + h * 3600.0, "made": t, "hours": h}
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".secure_test_hold.", dir=str(p.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(rec, f)
        os.chmod(tmp, 0o600)
        os.replace(tmp, p)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return rec


def clear() -> bool:
    try:
        path().unlink()
        return True
    except FileNotFoundError:
        return False
    except OSError:
        return False


def read(now=None):
    """The lock as a dict, or None. An expired or refused file is removed."""
    p = path()
    try:
        st = p.lstat()
    except OSError:
        return None
    import stat as _st
    bad = (not _st.S_ISREG(st.st_mode)) or st.st_uid != os.getuid() or bool(st.st_mode & 0o022)
    rec = None
    if not bad:
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            rec = {"until": float(d["until"]), "made": float(d["made"]), "hours": float(d.get("hours", 0))}
        except Exception:
            bad = True
    if not bad:
        t = _now(now)
        if rec["until"] <= t or rec["until"] - rec["made"] > MAX_HOURS * 3600.0 + SLACK_S or rec["made"] > t + SLACK_S:   # a lock made "in the future" is a hand-made longer lock: refused
            bad = True
    if bad:
        try:
            if _st.S_ISREG(st.st_mode) or _st.S_ISLNK(st.st_mode):
                p.unlink()
        except OSError:
            pass
        return None
    return rec
