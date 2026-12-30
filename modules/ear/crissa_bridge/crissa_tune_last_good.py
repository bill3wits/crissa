"""One reading of the player's /v1/mouth-tune answer for every reader that asks "is the drawn head on?" (build 31, 12-27).

THE FAULT (share FINDING-20261227-first-line-all-tiles-at-drill-start.md): at a wake the player went heads up to a listening
film it had not decoded yet; while it decoded, its answer to /v1/mouth-tune took longer than the 0.3 s both readers (the ear
bridge's prepare_hold.drawn_head_on and house-speak's _ask_wall) wait, and both read "no answer" as "there is no drawn head".
The line was not prepared, no pictures were waited for, no pause clip was asked, and the whole line went to the tiles.

THE CURE: a late answer is not "no drawn head". THE PLAYER WRITES THE RECORD (S95 mend 1: a record written by spoken lines is
empty or old exactly at the first line after a start or a long quiet, the case this was made for): on a 5 s beat, and once at its
start, the player writes the three facts its own answer gives about the drawn head (on, answering, service; no loop clock, no
card_held, no dials) to one small file in the state home (0600, temp + replace), and clears it at its stop. The readers (the ear
bridge's prepare step, house-speak) keep NOTHING in memory: when the player is LATE (a time-out with its port listening) they read
the file, and if it is younger than the bound they use it and say so in their log row. A refused connection (nothing listening),
no file, a file older than the bound or from the future, or a real answer "off" (which also removes the file) all mean no drawn
head - the old road at once.

CRISSA_TUNE_LAST_GOOD            0 = the old reading, nothing written | report = the old reading, the row says what WOULD have been
                                 used (the record is kept) | 1 = used.
CRISSA_TUNE_LAST_GOOD_MAX_AGE_S  how old a record may be (default 30 s = six beats: it is fresh by design now).
CRISSA_TUNE_WAIT_S               how long a reader waits for the player (default 0.3; 0.1 to 3.0).
CRISSA_TUNE_LAST_GOOD_FILE       the record's file (default <state home>/tune-last-good.json).
CRISSA_TUNE_BEAT_S               the player's write beat (default 5 s; 1 to 30).
"""
from __future__ import annotations

import json
import os
import socket
import threading
import time
import urllib.error
import uuid
from pathlib import Path
from typing import Any, Callable


def _env(env: dict | None) -> dict:
    return os.environ if env is None else env


def mode(env: dict | None = None) -> str:
    e = _env(env)
    v = str(e.get("CRISSA_TUNE_LAST_GOOD", "0")).strip().lower()
    if v in ("1", "true", "yes", "on"):
        return "1"
    return "report" if v == "report" else "0"


def _num(raw: Any, default: float, lo: float, hi: float) -> float:
    try:
        v = float(raw)
    except (TypeError, ValueError):
        v = default
    return max(lo, min(hi, v))


def wait_s(env: dict | None = None) -> float:
    e = _env(env)
    return _num(e.get("CRISSA_TUNE_WAIT_S", 0.3), 0.3, 0.1, 3.0)


def max_age_s(env: dict | None = None) -> float:
    e = _env(env)
    return _num(e.get("CRISSA_TUNE_LAST_GOOD_MAX_AGE_S", 30.0), 30.0, 1.0, 86400.0)


def beat_s(env: dict | None = None) -> float:
    e = _env(env)
    return _num(e.get("CRISSA_TUNE_BEAT_S", 5.0), 5.0, 1.0, 30.0)


def store_path(env: dict | None = None) -> Path:
    e = _env(env)
    got = str(e.get("CRISSA_TUNE_LAST_GOOD_FILE") or "").strip()
    if got:
        return Path(got).expanduser()
    try:
        import crissa_home
        return Path(crissa_home.HOME) / "tune-last-good.json"
    except Exception:  # noqa: BLE001
        return Path.home() / ".crissa" / "tune-last-good.json"


def facts(answer: Any) -> dict:
    """ONLY the three facts that stand in: on, answering, service. Never the loop clock (her film and frame), card_held or the
    dials: those are the moment's, and a stale one would start a line from the wrong picture."""
    fh = (answer or {}).get("flashhead") if isinstance(answer, dict) else None
    fh = fh if isinstance(fh, dict) else {}
    out = {"on": bool(fh.get("on")), "answering": bool(fh.get("answering"))}
    if isinstance(fh.get("service"), str) and fh.get("service"):
        out["service"] = fh["service"]
    return {"flashhead": out}


def _drawn(answer: Any) -> bool:
    fh = (answer or {}).get("flashhead") if isinstance(answer, dict) else None
    return bool(isinstance(fh, dict) and fh.get("on") and fh.get("answering"))


# ---- the player's side: the only writer ----------------------------------------------------------------------------

def write(answer: Any, now: float | None = None, env: dict | None = None) -> bool:
    """The player's record: `answer` reduced to its three facts, written whole (temp + replace, 0600; a thread-unique temp
    name). Nothing is written at mode 0. False when it could not be written (never raises)."""
    if mode(env) == "0":
        return False
    p = store_path(env)
    tmp = p.with_name("%s.%d.%s.tmp" % (p.name, os.getpid(), uuid.uuid4().hex[:8]))
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps({"at": time.time() if now is None else float(now), "answer": facts(answer)}))
        os.replace(tmp, p)
        return True
    except OSError:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        return False


def clear(env: dict | None = None) -> None:
    try:
        store_path(env).unlink(missing_ok=True)
    except OSError:
        pass


def beat_loop(get_answer: Callable[[], Any], stop: threading.Event, env: dict | None = None) -> None:
    """The player's own thread (never an HTTP thread): once at its start, then every beat, write what `get_answer()` says
    about the drawn head; at the stop, clear. `get_answer` must not wait on anything (it reads the slot's last word)."""
    clear(env)                                   # a record from an earlier run is not this run's
    try:
        while not stop.is_set():
            try:
                write(get_answer(), env=env)
            except Exception:  # noqa: BLE001 - a beat that fails is the next beat's
                pass
            stop.wait(beat_s(env))
    finally:
        clear(env)


# ---- the readers' side: read only when the player is late -----------------------------------------------------------

def load(now: float | None = None, env: dict | None = None) -> tuple[dict | None, float | None]:
    """(the player's record, its age in s) or (None, None): no file, a torn file, no number for `at`, or one from the future."""
    try:
        d = json.loads(store_path(env).read_text(encoding="utf-8"))
        at = float(d["at"])
        ans = d["answer"]
        if not isinstance(ans, dict):
            return None, None
    except (OSError, ValueError, TypeError, KeyError):
        return None, None
    t = time.time() if now is None else float(now)
    if at > t + 1.0:
        return None, None
    return facts(ans), max(0.0, t - at)


def is_late(e: BaseException) -> bool:
    """A time-out (the player's port is listening and did not answer in time). A refused connection, a reset or any other
    failure is NOT late: nobody is there to wait for."""
    if isinstance(e, (TimeoutError, socket.timeout)):
        return True
    if isinstance(e, urllib.error.URLError):
        return isinstance(e.reason, (TimeoutError, socket.timeout))
    return False


def read(fetch: Callable[[float], dict], *, who: str, log: Callable[[dict], None] | None = None,
         now: float | None = None, env: dict | None = None) -> dict:
    """The player's answer. `fetch(timeout_s)` asks it and raises when it cannot answer. A real answer is returned (an "off"
    also removes the record). A LATE answer (time-out): at 0 the old exception; at report the row says what would be used and
    the old exception follows; at 1 the player's record stands in if it is young enough. Any other failure: the old road."""
    m = mode(env)
    try:
        d = fetch(wait_s(env))
    except Exception as e:  # noqa: BLE001
        if m == "0":
            raise
        why = "no answer in %.1f s (%s)" % (wait_s(env), type(e).__name__)
        row = {"event": "tune_last_good", "who": who, "mode": m, "used": False, "would_use": False, "why": why}
        ans = None
        if not is_late(e):
            row["why"] = "the player is not listening (%s): no stand-in" % type(e).__name__
        else:
            ans, age = load(now, env)
            if ans is None:
                row["why"] = why + "; no record from the player"
            elif age > max_age_s(env):
                row.update(age_s=round(age, 1), why=why + "; the player's record is older than %d s" % int(max_age_s(env)))
                ans = None
            else:
                row.update(age_s=round(age, 1), answer_on=_drawn(ans), would_use=True)
                if m == "1":
                    row["used"] = True
        if log is not None:
            try:
                log(row)
            except Exception:  # noqa: BLE001 - a row never costs the line
                pass
        if row["used"]:
            return ans  # type: ignore[return-value]
        raise
    if m != "0" and not (isinstance(d, dict) and isinstance(d.get("flashhead"), dict) and d["flashhead"].get("on")):
        clear(env)                               # a real "off": nothing for anyone to lean on
    return d
