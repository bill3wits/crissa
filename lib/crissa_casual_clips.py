"""Casual clips On / Off (build 29, part V, 2026-12-13). One stored setting, in <state home>/casual_clips.json:
{"on": true | false, "by", "ts"}.

ON  (only when the file holds {"on": true}) = a casual clip (hair down, feet up, casual clothes) is dealt and played only while
    Secure or Double Secure.
OFF (the default, V2 2026-12-13: the kit ships with casual clips off, a finder turns them on; also when the file is missing,
    unreadable or says anything but true: nobody is surprised) = a casual clip is NEVER dealt and NEVER played, in any Security position, a forced play included; the walk-in / walk-out
    roles use the formal clips.
Read on every call with one stat (re-read only when the file changed), so a change reaches the running player without a
restart. Kill: CRISSA_CASUAL_SWITCH=0 = the row is hidden, the routes answer 404 and the setting always reads Off (V2: a
killed switch never starts casual clips by surprise; it used to read On). Standard library only; never raises out of a read helper; no network.
"""
from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path

SWITCH = "CRISSA_CASUAL_SWITCH"
FILE_NAME = "casual_clips.json"
HOVER = "Relaxed clips (hair down, feet up, casual clothes). On: they play, only in Secure. Off: they never play."
REFUSAL_OFF = "casual clips are switched off"


def switch_on(env: dict | None = None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(SWITCH, "1")).strip().lower() not in ("0", "false", "off", "no")


def _home(home: Path | None = None) -> Path:
    if home:
        return Path(home)
    got = str(os.environ.get("CRISSA_HOME") or "").strip()
    if got:
        return Path(got).expanduser()
    try:
        import crissa_home
        return Path(crissa_home.HOME)
    except Exception:  # noqa: BLE001
        return Path.home() / ".crissa"


def path(home: Path | None = None) -> Path:
    return _home(home) / FILE_NAME


_CACHE: dict = {}


def _read(home: Path | None = None) -> dict:
    p = path(home)
    try:
        st = p.stat()
    except OSError:
        _CACHE.pop(str(p), None)
        return {}
    key = (st.st_mtime_ns, st.st_size, st.st_ino)
    hit = _CACHE.get(str(p))
    if hit and hit[0] == key:
        return hit[1]
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        d = d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        d = {}
    _CACHE[str(p)] = (key, d)
    return d


def casual_on(home: Path | None = None, env: dict | None = None) -> bool:
    """True = casual clips may play (while Secure) only when the switch is on AND the User stored {"on": true}. Never raises."""
    try:
        if not switch_on(env):
            return False
        return _read(home).get("on") is True
    except Exception:  # noqa: BLE001
        return False


def set_casual(value: bool, by: str, home: Path | None = None, env: dict | None = None) -> tuple:
    """(ok, reason). `by` names a surface, never a person. Atomic 0600 write."""
    if not switch_on(env):
        return False, "the casual clips row is off here"
    if not str(by or "").strip():
        return False, "no one is named for this change"
    if not isinstance(value, bool):
        return False, "On or Off only"
    p = path(home)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix=".casual-")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"on": value, "by": str(by)[:40], "ts": time.time()}, f, indent=1)
        os.replace(tmp, p)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return True, ""


def view(home: Path | None = None, env: dict | None = None) -> dict:
    return {"ok": True, "on": casual_on(home, env), "hover": HOVER}


def refusal(key: str, secure: bool, home: Path | None = None, env: dict | None = None) -> str:
    """The words for a casual clip that was refused ('' when it would not be refused for a casual reason)."""
    if not casual_on(home, env):
        return REFUSAL_OFF
    if not secure:
        return "%s is a casual clip: it plays only in Secure" % key
    return ""
