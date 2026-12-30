"""The password hold's own brake (build 31, S88; ONE implementation: both presence services import this file -- the module's
crissa_presence/hold_lockout.py is a shim onto it, never a second copy; CRISSA_PASSWORD_HOLD_LOCKOUT = 0 | report | 1, shipped report).

presence's POST /v1/visit_lamp {op: "hold", password} is the one place every login-password check of the kit ends (Double
Secure's box, the Control Panel's pick, the bridge's export proof: lib/crissa_menu.prove_with_password). Its only limit was a
2 s gap. Here, at 1:
  * five wrong passwords in a row, from any caller, shut the check for ten minutes WITHOUT calling PAM; a right password resets
    the count. When the ten minutes end the count goes back to 0: five fresh tries (one mistyped password after a lock does
    not shut the owner out again);
  * the count is kept in memory AND in a small 0600 file in the state home (counts and times only: never a password, never a
    hash of one), so a restart of presence does not reset it;
  * a request that carries an Origin header is refused unless the Origin is presence's OWN page (its own port), and a body that
    is not application/json is refused, before the body's password is read. No page of the kit posts the password to presence's
    port from a browser today (the Wall, the Control Panel and the glass post to their own servers, which call presence from
    Python with no Origin): the list of other Origins is empty.
  * a security row per wrong try and per lock (time, caller port, Origin; never the password).
report = everything as today + rows {check: "password_hold_lockout", would_refuse, why}. 0 = byte for byte today: nothing counted,
written or refused.
Standard library only; never raises out of a read helper."""
from __future__ import annotations

import json
import math
import os
import threading
import time
from pathlib import Path
from urllib.parse import urlparse

ENV = "CRISSA_PASSWORD_HOLD_LOCKOUT"
LIMIT = 5                                   # wrong passwords in a row
LOCK_S = 600.0                              # ten minutes
CHECK = "password_hold_lockout"
REASON = "Too many wrong login passwords for this account: wait ten minutes."
REASON_ORIGIN = "The password is only taken from this computer's own pages."
REASON_TYPE = "The password is only taken as JSON."
ROWS_CAP_BYTES = 262144                     # the rows file rolls past this (one older file kept): never an unbounded file
ROW_EVERY_S = 1.0                           # at most one row per kind of event per second (a lock row is always written)
LOADED = True                               # the stand-ins of the callers say False
_clock = time.time                          # tests put a clock here
_LOCK = threading.Lock()
_ROW_LOCK = threading.Lock()
_LAST_ROW: dict = {}


def mode(env=None) -> str:
    e = os.environ if env is None else env
    v = str(e.get(ENV, "report")).strip().lower()
    if v in ("0", "off", "false", "no"):
        return "0"
    if v in ("1", "on", "true", "yes"):
        return "1"
    return "report"


def now() -> float:
    return float(_clock())


def _home() -> Path:
    env = os.environ.get("CRISSA_HOME")
    if env:
        return Path(env).expanduser()
    try:
        import crissa_home
        return Path(crissa_home.HOME)
    except Exception:
        return Path.home() / ".crissa"


def header_verdict(headers, own_port: int) -> tuple:
    """('', '') = the door is this kit's own; ('origin' | 'content_type', plain words) = refuse (at 1)."""
    origin = str(headers.get("Origin") or "").strip()
    if origin:
        ok = False
        try:
            u = urlparse(origin)
            ok = (u.scheme == "http" and (u.hostname or "").lower() in ("127.0.0.1", "localhost", "::1")
                  and u.port == int(own_port) and not u.path.strip("/"))
        except Exception:
            ok = False
        if not ok:
            return "origin", REASON_ORIGIN
    ctype = str(headers.get("Content-Type") or "").split(";")[0].strip().lower()
    if ctype != "application/json":
        return "content_type", REASON_TYPE
    return "", ""


class Lockout:
    """The count. One per presence process; its file is the memory across a restart."""

    def __init__(self, home: Path | None = None):
        self.home = Path(home) if home else _home()
        self.path = self.home / "presence" / "data" / "password-hold-lockout.json"
        self.log_path = self.home / "security" / "password-hold.jsonl"
        self.fails = 0
        self.locked_until = 0.0
        self.last_wrong = 0.0
        self._load()

    @staticmethod
    def _num(v, lo: float = 0.0) -> float:
        """A finite number, else 0 (a garbled, inf, NaN or negative value is nothing)."""
        try:
            f = float(v)
        except (TypeError, ValueError):
            return 0.0
        return f if math.isfinite(f) and f >= lo else 0.0

    def _clamp(self, t: float) -> None:
        """A lock never runs longer than ten minutes from NOW whatever the file or the clock says; a last wrong try in the future
        (a clock set back) is now. Called inside _LOCK or at load."""
        t = float(t)
        if not math.isfinite(self.locked_until) or self.locked_until < 0:
            self.locked_until = 0.0
        if self.locked_until - t > LOCK_S:
            self.locked_until = t + LOCK_S
        if not math.isfinite(self.last_wrong) or self.last_wrong < 0:
            self.last_wrong = 0.0
        if self.last_wrong > t:
            self.last_wrong = t

    def _load(self) -> None:
        try:
            d = json.loads(self.path.read_text())
            self.fails = max(0, min(int(self._num(d.get("fails", 0))), 1000))
            self.locked_until = self._num(d.get("locked_until", 0.0))
            self.last_wrong = self._num(d.get("last_wrong", 0.0))
        except Exception:
            self.fails, self.locked_until, self.last_wrong = 0, 0.0, 0.0
        self._clamp(now())

    def _save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_name("%s.%d.tmp" % (self.path.name, os.getpid()))
            fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as f:
                json.dump({"v": 1, "fails": self.fails, "locked_until": self.locked_until,
                           "last_wrong": self.last_wrong}, f)
            os.chmod(str(tmp), 0o600)
            os.replace(str(tmp), str(self.path))
        except Exception:
            pass

    def row(self, event: str, *, caller: str = "", origin: str = "", mode_: str = "", would_refuse=None, why: str = "") -> None:
        """One row. A flood writes one row per kind a second (a lock row always); the file rolls past ROWS_CAP_BYTES into a
        single older file. Never raises, never holds a password or a count of tries."""
        try:
            t = now()
            with _ROW_LOCK:
                if event != "lock":
                    last = _LAST_ROW.get((str(self.log_path), event), -1e18)
                    if 0 <= t - last < ROW_EVERY_S:
                        return
                    _LAST_ROW[(str(self.log_path), event)] = t
                self.log_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                try:
                    if self.log_path.stat().st_size > ROWS_CAP_BYTES:
                        os.replace(str(self.log_path), str(self.log_path) + ".1")
                except OSError:
                    pass
                r = {"ts": round(t, 3), "check": CHECK, "event": event, "mode": mode_, "caller": str(caller)[:60],
                     "origin": str(origin)[:120]}      # no count: nothing a row says tells how many tries are left
                if would_refuse is not None:
                    r["would_refuse"] = bool(would_refuse)
                if why:
                    r["why"] = why
                fd = os.open(str(self.log_path), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
                with os.fdopen(fd, "a") as f:
                    f.write(json.dumps(r) + "\n")
        except Exception:
            pass

    def _expire(self, t: float) -> None:
        """Called inside _LOCK. The ten minutes are over: the count goes back to 0. Wrong tries older than ten minutes do not count
        either (the count decays), so tries spread over days never lock."""
        self._clamp(t)
        if self.locked_until and t >= self.locked_until:
            self.fails, self.locked_until, self.last_wrong = 0, 0.0, 0.0
            self._save()
        elif not self.locked_until and self.fails and (not self.last_wrong or t - self.last_wrong > LOCK_S):
            self.fails, self.last_wrong = 0, 0.0
            self._save()

    def locked(self, t: float) -> tuple:
        """(shut?, seconds left): shut while the ten minutes of a lock run."""
        with _LOCK:
            self._expire(t)
            left = self.locked_until - t
            return (left > 0, max(0, int(left + 0.999)) if left > 0 else 0)

    def would_refuse(self, t: float) -> tuple:
        """(would a lock refuse this now?, why): the report mode's question. The lock window, or the count standing at the limit."""
        with _LOCK:
            self._expire(t)
            if self.locked_until - t > 0:
                return True, "five wrong passwords in a row; the ten minutes are not over"
            return False, ""

    def wrong(self, t: float, *, caller: str = "", origin: str = "", mode_: str = "") -> bool:
        """One wrong password. True when this one shut the door."""
        with _LOCK:
            self._expire(t)
            self.fails += 1
            self.last_wrong = t
            shut = self.fails >= LIMIT
            if shut:
                self.locked_until = t + LOCK_S
            self._save()
        self.row("wrong", caller=caller, origin=origin, mode_=mode_)
        if shut:
            self.row("lock", caller=caller, origin=origin, mode_=mode_, would_refuse=True,
                     why="five wrong passwords in a row: shut for ten minutes")
        return shut

    def right(self) -> None:
        with _LOCK:
            had = self.fails or self.locked_until
            self.fails, self.locked_until, self.last_wrong = 0, 0.0, 0.0
            if had:
                self._save()
