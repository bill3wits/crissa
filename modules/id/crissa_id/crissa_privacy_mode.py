"""Privacy row: Home / Office (build 29, part Q, slice A, 2026-12-13). DARK behind CRISSA_PRIVACY_MODE (default 0).

Two general modes (the User 2026-12-12: "two general modes, home use vs legal office"):
  HOME   today's behaviour exactly. A local document being open changes nothing.
  OFFICE while any local document is open (shown on screen or not), the kit's existing keep-on-your-network switch is
         held ON (lib/crissa_egress.killed() asks locked_fast() first), a send is paused (may_send), and when the
         documents close the lock lifts and the copy-and-paste buffer is cleared.

The lock is its own state: it never writes the User's own kill-search setting nor any environment variable, and it lifts
by itself when the documents close. State lives in <state home>/privacy_mode.json (0600, written atomically):
{"mode": "home" | "office", "docs": [paths open now], "by", "ts"}. The list of what went out is
<state home>/logs/outside_lookups.jsonl (0600), one JSON line per outside lookup or upload.

With the switch off nothing is read or written and every function says "home / not locked / ok to send".
FAILS CLOSED (build 31, CRISSA_OFFICE_FAIL_CLOSED, default 1; 0 = as before): a state file that is THERE and cannot be read
(not opened, not JSON, not a table) is taken as Office with one document open, by every reader and every writer here, until the
User closes the documents or picks a mode on the Control Panel. No state file at all = nobody ever chose a mode = Home.
Office needs a brain on THIS computer; the card memory figure for it is NOT MEASURED (config/crissa-card-memory.json row
OFFICE_ROW): while it is not measured, eligibility is the local-brain check alone and no number is ever printed.
Standard library only here; the agent, card and home modules are imported inside the functions that need them
(crissa_agent imports crissa_egress, which asks this module: no import cycle at load). No network, never raises out of
the read helpers.
"""
from __future__ import annotations

import fcntl
import ipaddress
import json
import os
import shutil
import subprocess
import tempfile
import time
import urllib.parse
from pathlib import Path

SWITCH = "CRISSA_PRIVACY_MODE"
STATE_NAME = "privacy_mode.json"
LOG_NAME = "outside_lookups.jsonl"
MODES = ("home", "office")
OFFICE_ROW = "office-mode-document-brain"
LOG_TAIL_DEFAULT = 50
LOG_TAIL_MAX = 200
LOG_MAX_BYTES = 2_000_000
WORDS_MAX = 300
PAUSED = "paused while documents are open"
FENCE_PAUSED = "paused for the rest of this turn because a private file was opened"
FENCE_KEY = "fence"
FENCE_MAX_S = 300.0          # a fence the next turn never cleared (a crash) lifts by itself after this long
_ON = ("1", "on", "true", "yes")
_OFF = ("0", "off", "false", "no")
FAIL_CLOSED_SWITCH = "CRISSA_OFFICE_FAIL_CLOSED"
UNREADABLE_DOC = "(the privacy state could not be read)"


def on(env: dict | None = None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(SWITCH) or "").strip().lower() in _ON


def fail_closed(env: dict | None = None) -> bool:
    """Build 31: a state that is there and cannot be read holds the lock. Kill: CRISSA_OFFICE_FAIL_CLOSED=0 (as before: Home)."""
    e = os.environ if env is None else env
    return str(e.get(FAIL_CLOSED_SWITCH, "1")).strip().lower() not in _OFF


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


def state_path(home: Path | None = None) -> Path:
    return _home(home) / STATE_NAME


def log_path(home: Path | None = None) -> Path:
    return _home(home) / "logs" / LOG_NAME


def _load(home: Path | None = None) -> tuple:
    """(state, how): how is 'ok', 'absent' (no file: nobody ever chose a mode) or 'unreadable' (the file is there and its
    answer cannot be had: not opened, not JSON, not a table)."""
    try:
        d = json.loads(state_path(home).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}, "absent"
    except (OSError, ValueError):
        return {}, "unreadable"
    return (d, "ok") if isinstance(d, dict) else ({}, "unreadable")


def unreadable(home: Path | None = None, env: dict | None = None) -> bool:
    """The switch is on, the state file is there and it cannot be read: Office could be in force and nobody can say."""
    return on(env) and _load(home)[1] == "unreadable"


def _read(home: Path | None = None, env: dict | None = None) -> dict:
    """The state every reader and writer works from. A file that cannot be read is Office with one document open (fail closed), so
    a writer that goes on from it writes Office back, never Home."""
    d, how = _load(home)
    if how == "unreadable" and fail_closed(env):
        return {"mode": "office", "docs": [UNREADABLE_DOC]}
    return d


def _write(d: dict, home: Path | None = None) -> None:
    """Atomic, 0600: a temp file beside it, then os.replace."""
    p = state_path(home)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix=".privacy-")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(d, f, indent=1)
        os.replace(tmp, p)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


class _Locked:
    """One writer at a time across processes (a read-change-write of the state file)."""

    def __init__(self, home):
        self.p = state_path(home).with_name(STATE_NAME + ".lock")

    def __enter__(self):
        self.p.parent.mkdir(parents=True, exist_ok=True)
        self.f = open(self.p, "a")
        fcntl.flock(self.f, fcntl.LOCK_EX)
        return self

    def __exit__(self, *a):
        try:
            fcntl.flock(self.f, fcntl.LOCK_UN)
        finally:
            self.f.close()


def mode(home: Path | None = None, env: dict | None = None) -> str:
    """'home' or 'office'. Always 'home' while the switch is off or the file says anything else; a file that is there and cannot
    be read is 'office' (build 31, fail closed)."""
    if not on(env):
        return "home"
    m = str(_read(home, env).get("mode") or "home").strip().lower()
    return m if m in MODES else "home"


# THE TWO DOCUMENT RULES BY MODE (b30 12-17, his ~09:3x "that is all Office mode ... decide on Home setting in security section",
# the foreman's recommendation he leans to): RULE 1, the Secure room for his documents said aloud or shown, is an OFFICE rule;
# RULE 2, a fresh face before words or a file leave this computer while a document is open, holds in Home AND Office. ONE choice
# on the Privacy row sets both; Custom (by email) can set each, and shows them as read-outs. The checks' own switches
# (CRISSA_SECURE_ROOM_DOCS, CRISSA_EXPORT_FRESH_FACE) still decide report / on / off.
def rules(home: Path | None = None, env: dict | None = None) -> dict:
    m = mode(home, env)
    return {"secure_room": m == "office", "fresh_face_exports": True}


def enforcement(env: dict | None = None) -> dict:
    """b30 12-18 (review S1): what each document rule really does, from its own switch: 'on' (refuses), 'report' (only logs a row,
    lets the call go) or 'off'. The panel says 'Watching only' for report, never 'On'. Unset = the code default, report."""
    e = os.environ if env is None else env
    out = {}
    for key, name in (("secure_room", "CRISSA_SECURE_ROOM_DOCS"), ("fresh_face_exports", "CRISSA_EXPORT_FRESH_FACE")):
        v = str(e.get(name, "report")).strip().lower()
        out[key] = "on" if v in ("1", "true", "yes", "on") else "off" if v in ("0", "false", "no", "off", "") else "report"
    return out


def documents_open(home: Path | None = None, env: dict | None = None) -> list:
    if not on(env):
        return []
    d = _read(home, env).get("docs")
    return [str(x) for x in d] if isinstance(d, list) else []


def locked(home: Path | None = None, env: dict | None = None) -> bool:
    """OFFICE and at least one local document open."""
    return on(env) and mode(home, env) == "office" and bool(documents_open(home, env))


def fenced(home: Path | None = None, env: dict | None = None, now: float | None = None) -> bool:
    """HER FILE SKILL's turn fence (CRISSA_FILE_SKILL_TURN_FENCE): a private file was opened this turn in Home, so every lane
    that asks lib/crissa_egress.killed() pauses until the next turn clears it (or FENCE_MAX_S passes)."""
    if not on(env):
        return False
    f = _read(home, env).get(FENCE_KEY)
    try:
        ts = float(f.get("ts")) if isinstance(f, dict) else 0.0
    except (TypeError, ValueError):
        ts = 0.0
    now = time.time() if now is None else now
    return ts > 0 and (now - ts) < FENCE_MAX_S


def fence_set(home: Path | None = None, env: dict | None = None, now: float | None = None) -> bool:
    if not on(env):
        return False
    with _Locked(home):
        d = _read(home, env)
        d[FENCE_KEY] = {"ts": time.time() if now is None else now}
        _write(d, home)
    return True


def fence_clear(home: Path | None = None, env: dict | None = None) -> bool:
    if not on(env) or not state_path(home).exists():
        return False
    with _Locked(home):
        d = _read(home, env)
        if FENCE_KEY not in d:
            return False
        d.pop(FENCE_KEY, None)
        _write(d, home)
    return True


def matter_set(path: str, by: str, home: Path | None = None, env: dict | None = None) -> bool:
    """HER FILE SKILL: the matter folder the User named for this job, on the same session state as the open documents."""
    if not on(env) or by not in ("user_words", "panel"):
        return False
    with _Locked(home):
        d = _read(home, env)
        d["matter"] = {"path": str(path), "by": by, "ts": time.time()}
        _write(d, home)
    return True


def matter_get(home: Path | None = None, env: dict | None = None) -> str:
    if not on(env):
        return ""
    m = _read(home, env).get("matter")
    return str(m.get("path") or "") if isinstance(m, dict) else ""


def matter_clear(home: Path | None = None, env: dict | None = None) -> bool:
    if not on(env) or not state_path(home).exists():
        return False
    with _Locked(home):
        d = _read(home, env)
        if "matter" not in d:
            return False
        d.pop("matter", None)
        _write(d, home)
    return True


_CACHE: dict = {}


def locked_fast(home: Path | None = None, env: dict | None = None) -> bool:
    """locked(), cheap enough for lib/crissa_egress.killed(), which is called often: one stat, and the file is read
    again only when its modification time or size changed. Never raises. FAILS CLOSED (build 31): no file = Home = not locked;
    a file that is there and cannot be looked at or read, or any error on the way, = locked."""
    try:
        if not on(env):
            return False
    except Exception:  # noqa: BLE001
        return False
    closed = True
    try:
        closed = fail_closed(env)
        p = state_path(home)
        try:
            st = p.stat()
        except FileNotFoundError:
            _CACHE.pop(str(p), None)
            return False
        except OSError:
            _CACHE.pop(str(p), None)
            return closed
        key = (st.st_mtime_ns, st.st_size, st.st_ino, closed)
        hit = _CACHE.get(str(p))
        if hit and hit[0] == key:
            return hit[1] or (hit[2] > 0 and (time.time() - hit[2]) < FENCE_MAX_S)
        d = _read(home, env)
        val = str(d.get("mode") or "home").strip().lower() == "office" and bool(d.get("docs"))
        f = d.get(FENCE_KEY)
        try:
            fts = float(f.get("ts")) if isinstance(f, dict) else 0.0
        except (TypeError, ValueError):
            fts = 0.0
        _CACHE[str(p)] = (key, val, fts)
        return val or (fts > 0 and (time.time() - fts) < FENCE_MAX_S)
    except Exception:  # noqa: BLE001
        return closed


# ---------------------------------------------------------------- Office eligibility

def _is_loopback(host: str) -> bool:
    h = str(host or "").strip().strip("[]").lower()
    if h == "localhost":
        return True
    try:
        return ipaddress.ip_address(h).is_loopback
    except ValueError:
        return False


def office_need_gb(table_path=None):
    """The card memory figure the table holds for Office, or None while it is not measured."""
    try:
        import crissa_card_memory as cm
        r = cm.row(OFFICE_ROW, table_path) if table_path else cm.row(OFFICE_ROW)
    except Exception:  # noqa: BLE001
        return None
    n = (r or {}).get("free_gb_needed")
    return n if isinstance(n, (int, float)) and not isinstance(n, bool) else None


def _card_total_gb():
    try:
        import crissa_voice_tiers as vt
        g = (vt.probe().get("gpu") or {})
        t = g.get("total_gb")
        return t if isinstance(t, (int, float)) else None
    except Exception:  # noqa: BLE001
        return None


def brain_where(home: Path | None = None, env: dict | None = None) -> tuple:
    """('this' | 'network' | 'cloud' | 'none', host) for the connected brain."""
    try:
        import crissa_agent
        cfg = crissa_agent.load(_home(home), env)
        url = str(cfg.get("url") or "").strip()
        if not url and str(cfg.get("preset") or "") == "local":
            url = crissa_agent.KINDS["local"]["url"]
    except Exception:  # noqa: BLE001
        return "none", ""
    if not url:
        return "none", ""
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    if not host:
        return "none", ""
    if _is_loopback(host):
        return "this", host
    try:
        import crissa_net
        if crissa_net.is_lan(host, home=_home(home), resolve=False):
            return "network", host
    except Exception:  # noqa: BLE001
        pass
    return "cloud", host


# THE BRAIN STAYS ON THIS COMPUTER WHILE OFFICE IS ON (build 31; audit 12-23 finding 4). office_eligibility() asks where the brain
# is ONCE, when Office is chosen; a brain connected afterwards was never asked again. brain_refusal() is the same question asked
# where words leave for a brain: the bridge's wires, the kit's agent wire, the night run, and a saved connection. It judges the
# ADDRESS BEING CALLED (not the stored connection: a launcher override or a hand edit is caught too). Office with no document
# open refuses as well: that is what Office promised when it was chosen. Kill: CRISSA_OFFICE_BRAIN_HERE=0.
BRAIN_SWITCH = "CRISSA_OFFICE_BRAIN_HERE"
BRAIN_NOT_HERE = ("Office mode is on and it needs a brain on this computer; this one is somewhere else, so nothing was sent to it. "
                  "Connect a brain on this computer, or choose Home on the Privacy row first.")


def brain_here_on(env: dict | None = None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(BRAIN_SWITCH, "1")).strip().lower() not in _OFF     # build 31: in Office no words go to a brain that is not on this computer; 0 = as before


def brain_refusal(url, home: Path | None = None, env: dict | None = None) -> str:
    """'' = words may go to the brain at this address. Else the plain reason: Office is on (or its state cannot be read) and
    the address is not this computer. An address on this computer is never refused and reads no state. Never raises."""
    try:
        if not on(env) or not brain_here_on(env):
            return ""
        try:
            host = (urllib.parse.urlsplit(str(url or "")).hostname or "").lower()
        except ValueError:
            host = ""
        if host and _is_loopback(host):
            return ""
        return BRAIN_NOT_HERE if mode(home, env) == "office" else ""
    except Exception:  # noqa: BLE001 - the answer cannot be had: nothing is sent
        return BRAIN_NOT_HERE


# the address a Custom request goes to; the panel's Custom key copies it on a click (his 12-13: "let them copy")
ENQUIRY_EMAIL = "crissa@crissa.ai"

def hover_text(what: str, need_gb=None) -> str:
    """The words under each control. need_gb is None while the card figure is not measured: then no number is printed."""
    card = "" if need_gb is None else " and at least %g GB of card memory" % need_gb
    return {
        "home": "Home: full agency, hands free. Local documents do not pause outside tools, and Crissa decides when to look something up.",
        "office": "Office: built for client and firm files. Needs a local brain on this computer%s. While any local document is open, outside tools pause and traffic stays on your network." % card,
        "office_cloud": "Office is unavailable while the brain is a cloud brain. Switch to a local brain on this computer%s so local documents stay on this machine." % card,
        "office_network": "Office is unavailable while the brain runs on another computer. Switch to a local brain on this computer%s." % card,
        "office_none": "Office is unavailable until a brain is connected. It needs a local brain on this computer%s." % card,
        "office_card": "Office is unavailable on this computer: it needs a graphics card with at least %s GB of memory to run a local brain with the face up." % ("%g" % need_gb if need_gb is not None else "the measured amount of"),
        "custom": "Custom (coming later): bespoke settings for a firm's own requirements, setting Secure documents and Who says yes separately. Request by email: crissa@crissa.ai. Click to copy the address.",
        "secure_documents": "Secure documents, as the mode sets it (Home: Off. Office: On). On means opening any local document, shown on screen or not, pauses outside tools and keeps traffic on your network until the document closes. To change it, pick Home or Office above. To set it separately: Custom, by email crissa@crissa.ai",
        "secure_room": "Secure room for documents, as the mode sets it (Home: Off. Office: On). On: a local document is read aloud or shown on screen only while the room is Secure; when someone comes in and the room stops being Secure, the screen hides it until the room is Secure again. Double Secure (held by the password) never hides it.",
        "fresh_face_exports": "Fresh face for exports (Home and Office: On). While a local document is open, nothing goes out of this computer until the camera sees the User's face, each time, or once for a whole list. The Secure room does not change this.",
        "who_says_yes": "Who says yes, as the mode sets it (Home: Crissa. Office: the User). It decides whether Crissa may approve outside lookups and uploads, or the User must say yes before anything goes out. To change it, pick Home or Office above. To set it separately: Custom, by email crissa@crissa.ai",
        "outside": "What went out: every outside lookup or upload, with the time, the words and where it went. Newest first.",
    }[what]


def office_eligibility(home: Path | None = None, env: dict | None = None, *, table_path=None, card_total=None) -> tuple:
    """(ok, reason). reason is '' when ok, else a plain sentence (the same words as the greyed Office hover)."""
    need = office_need_gb(table_path)
    where, _host = brain_where(home, env)
    if where != "this":
        return False, hover_text({"cloud": "office_cloud", "network": "office_network"}.get(where, "office_none"), need)
    if need is not None:
        total = card_total if card_total is not None else _card_total_gb()
        if total is None or total < need:
            return False, hover_text("office_card", need)
    return True, ""


# ---------------------------------------------------------------- changing the mode

def set_mode(m: str, by: str, home: Path | None = None, env: dict | None = None, **kw) -> tuple:
    """(ok, reason). `by` names who asked (a surface, never a person); the Control Panel's route has already passed the
    face check, so only the proven User gets here. Office is refused when not eligible, with the reason."""
    m = str(m or "").strip().lower()
    if not on(env):
        return False, "the privacy row is off here"
    if not str(by or "").strip():
        return False, "no one is named for this change"
    if m == "custom":
        return False, "Custom is coming later"
    if m not in MODES:
        return False, "unknown mode"
    if m == "office":
        ok, why = office_eligibility(home, env, **kw)
        if not ok:
            return False, why
    with _Locked(home):
        d = _read(home, env)
        d["mode"] = m
        d["by"] = str(by)[:40]
        d["ts"] = time.time()
        d.setdefault("docs", [])
        _write(d, home)
    return True, ""


# ---------------------------------------------------------------- documents

def note_doc_opened(path, home: Path | None = None, env: dict | None = None) -> int:
    """A local document was opened (shown or not). Only the path is kept, never its content. Returns how many are open."""
    if not on(env):
        return 0
    s = str(path or "").strip()
    if not s:
        return len(documents_open(home, env))
    with _Locked(home):
        d = _read(home, env)
        docs = d.get("docs") if isinstance(d.get("docs"), list) else []
        if s not in docs:
            docs.append(s)
        d["docs"] = docs
        d.setdefault("mode", "home")
        _write(d, home)
        return len(docs)


def clear_copy_buffer(run=subprocess.run, which=shutil.which) -> str:
    """wl-copy --clear, else xclip, else nothing. Never raises. Returns 'wl-copy' | 'xclip' | 'none'."""
    try:
        if which("wl-copy"):
            run(["wl-copy", "--clear"], timeout=3, check=False, capture_output=True)
            return "wl-copy"
        if which("xclip"):
            run(["xclip", "-selection", "clipboard", "-i", os.devnull], timeout=3, check=False, capture_output=True)
            return "xclip"
    except Exception:  # noqa: BLE001
        return "none"
    return "none"


def close_documents(home: Path | None = None, env: dict | None = None) -> dict:
    """Every local document is closed: the list empties (the lock lifts with it) and, in Office only, the copy-and-paste
    buffer is cleared once. Returns {"closed": [paths], "mode", "buffer": 'wl-copy' | 'xclip' | 'none' | ''}."""
    if not on(env):
        return {"closed": [], "mode": "home", "buffer": ""}
    with _Locked(home):
        d = _read(home, env)
        closed = d.get("docs") if isinstance(d.get("docs"), list) else []
        m = str(d.get("mode") or "home")
        if closed or "matter" in d:
            d["docs"] = []
            d.pop("matter", None)          # the matter folder ends with the documents (and the session / the bridge's start)
            _write(d, home)
    buf = ""
    if closed and m == "office":
        buf = clear_copy_buffer()
    return {"closed": [str(x) for x in closed], "mode": m if m in MODES else "home", "buffer": buf}


# ---------------------------------------------------------------- sending and the list of what went out

def may_send(what: str, where_to: str, home: Path | None = None, env: dict | None = None) -> tuple:
    """(ok, reason): Office while locked pauses a send (no yes-popup in this slice); Home says yes."""
    if locked(home, env):
        return False, PAUSED
    if fenced(home, env):
        return False, FENCE_PAUSED
    return True, ""


def _line(s, n: int) -> str:
    return " ".join(str(s or "").split())[:n]


def log_outside(words: str, where_to: str, outcome: str, home: Path | None = None, env: dict | None = None) -> bool:
    """One JSON line: time, the words, where to, mode, outcome. 0600. Returns False when off or the write failed."""
    if not on(env):
        return False
    row = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "words": _line(words, WORDS_MAX),
           "where_to": _line(where_to, 200), "mode": mode(home, env), "outcome": _line(outcome, 120)}
    p = log_path(home)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        try:
            if p.stat().st_size > LOG_MAX_BYTES:
                os.replace(p, p.with_name(p.name + ".1"))
        except OSError:
            pass
        fd = os.open(str(p), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            os.fchmod(fd, 0o600)
            os.write(fd, (json.dumps(row, ensure_ascii=False) + "\n").encode("utf-8"))
        finally:
            os.close(fd)
        return True
    except OSError:
        return False


def recent_outside(n: int = LOG_TAIL_DEFAULT, home: Path | None = None) -> list:
    """The last n rows, newest first (at most LOG_TAIL_MAX); reads only the end of the file."""
    n = max(1, min(int(n or LOG_TAIL_DEFAULT), LOG_TAIL_MAX))
    p = log_path(home)
    try:
        with open(p, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - 64 * 1024))
            raw = f.read().decode("utf-8", "replace")
    except OSError:
        return []
    out = []
    for ln in reversed(raw.splitlines()):
        try:
            r = json.loads(ln)
        except ValueError:
            continue
        if isinstance(r, dict):
            out.append(r)
        if len(out) >= n:
            break
    return out


# ---------------------------------------------------------------- what the Control Panel draws

# b30 12-18 R8: the over-line audio ring (crissa_ear/over_line_audio, CRISSA_EAR_OVER_LINE_AUDIO) is shown on this row: how many
# clips are kept (none older than 24 h) and a clear button. The files are the ring's own: <home>/logs/over-line-audio/*.wav|json.
TALKOVER_DIR = "over-line-audio"
TALKOVER_HOURS = 24


def _talkover_folder(home: Path | None = None) -> Path:
    return _home(home) / "logs" / TALKOVER_DIR


def talkover_clips(home: Path | None = None, env: dict | None = None) -> dict:
    """{"on", "count", "hours"}: the ring's switch as this process sees it, the clips kept now (none past the age cap)."""
    e = os.environ if env is None else env
    n = 0
    try:
        for p in _talkover_folder(home).glob("*.wav"):
            try:
                if time.time() - p.stat().st_mtime <= TALKOVER_HOURS * 3600.0:
                    n += 1
            except OSError:
                pass
    except OSError:
        pass
    return {"on": str(e.get("CRISSA_EAR_OVER_LINE_AUDIO") or "").strip().lower() in ("1", "on", "true", "yes"),
            "count": n, "hours": TALKOVER_HOURS}


def clear_talkover_clips(home: Path | None = None) -> int:
    """The clear button: every clip of the ring (its .wav and .json files only) removed. Returns how many files went."""
    n = 0
    try:
        for p in list(_talkover_folder(home).iterdir()):
            if p.is_file() and (p.suffix in (".wav", ".json") or p.name.startswith(".ola-")):
                try:
                    p.unlink()
                    n += 1
                except OSError:
                    pass
    except OSError:
        pass
    return n


def view(home: Path | None = None, env: dict | None = None, **kw) -> dict:
    """The row's data for the panel. Never raises."""
    need = office_need_gb()
    ok, why = office_eligibility(home, env, **kw)
    return {
        "ok": True, "mode": mode(home, env), "office_ok": ok, "office_reason": why,
        "locked": locked(home, env), "documents_open": len(documents_open(home, env)),
        "hover": {"home": hover_text("home"), "office": hover_text("office", need), "custom": hover_text("custom"),
                  "secure_documents": hover_text("secure_documents"), "who_says_yes": hover_text("who_says_yes"),
                  "outside": hover_text("outside"), "secure_room": hover_text("secure_room"),
                  "fresh_face_exports": hover_text("fresh_face_exports")},
        "custom": {"greyed": True, "secure_documents": mode(home, env) == "office",
                   "who_says_yes": "the User" if mode(home, env) == "office" else "Crissa",
                   **rules(home, env)},
        "enforcement": enforcement(env),
        "outside": recent_outside(LOG_TAIL_DEFAULT, home),
        "enquiry_email": ENQUIRY_EMAIL,
        "talkover_clips": talkover_clips(home, env),
    }
