"""NO CAMERA, EXPORTS BY THE AGENT (build 31, 12-27, S86; CRISSA_EXPORT_NO_CAMERA = report | password | voice | 0).

THE FAULT. A file or document leaving this computer by the agent needs a FRESH look at the User's face (tool_gate.decide_export). On a
computer whose camera does not answer no face can ever be fresh, so every such export was refused, with no other road; and a typed
line there was the User with no proof at all.

THE RULE, only where no camera answers (a camera that is covered or looking away still answers: the face rule stays in force there):
  (NO CAMERA is a fact about the machine, read by camera_state: the launcher's flag or presence saying it has none. Presence down or
  slow is UNKNOWN: the base rule, in every mode, and a stored pick is ignored.)
  password  an export is allowed after ONE login-password proof per session (this module's give(); the proof is the existing check,
            lib/crissa_menu.prove_with_password, presence's own PAM test). A typed line is a guest until it was given.
  voice     an export is allowed when THIS TURN's voice matched the User's at the bar the everyday level already uses (the bridge's
            id_gate._voice, VOICE_MIN_SIM; no new bar), or the password was given. A typed line still needs the password.
  report    (ships) nothing changes; the bridge writes a record line of what password and voice would have decided.
  0         nothing changes, nothing is written.
The Control Panel row writes a choice (<state home>/export_no_camera.json {"choice": "password" | "voice"}); a choice acts when the
switch is not 0: the person's pick is over the shipped value, the kill switch is over both.

THE PROOF is held in this process only (never written, never logged), ends with the session, an Office close and a bridge start,
and, for a session that never closes (a typed-only day), after MAX_AGE_S. The password is used once and never kept.
Standard library only; never raises out of a read helper; no network but presence's own password check through crissa_menu."""
from __future__ import annotations

import json
import os
import tempfile
import threading
import time
from pathlib import Path

SWITCH = "CRISSA_EXPORT_NO_CAMERA"
FILE_NAME = "export_no_camera.json"
MODES = ("report", "password", "voice", "0")
CHOICES = ("password", "voice")
MAX_AGE_S = 8 * 3600.0
IDLE_ENV = "CRISSA_EXPORT_PROOF_IDLE_MIN"          # minutes with no turn that end the proof; 30 ships, 0 = no idle end
FAIL_LIMIT = 5                                      # wrong passwords in a row, then the door is shut for LOCK_S
LOCK_S = 600.0

TITLE = "No camera on this computer: letting a file out needs"
HOVER_VOICE = ("A file may be let out when the voice of the line asking matches the User's saved voice. A voice match can be fooled by a "
               "recording, and a typed line still needs the login password.")


def idle_min(env: dict | None = None) -> float:
    e = os.environ if env is None else env
    try:
        return max(0.0, float(str(e.get(IDLE_ENV, "30")).strip()))
    except (TypeError, ValueError):
        return 30.0


def _minutes_words(n: float) -> str:
    return {30: "thirty minutes", 15: "fifteen minutes", 10: "ten minutes", 60: "sixty minutes", 45: "forty-five minutes"}.get(int(n), "%d minutes" % int(n))


def hover_password(env: dict | None = None) -> str:
    n = idle_min(env)
    ends = ("the session ends, %s pass with no turn, or eight hours pass" % _minutes_words(n)) if n > 0 else "the session ends or eight hours pass"
    return ("The login password of this computer's account is asked once a session, in the box below. After that a file may be let out "
            "until %s. While it stands, anyone typing at this computer is treated as the User." % ends)


def choice_rows(env: dict | None = None) -> list:
    return [{"choice": "password", "label": "The login password, once a session", "hover": hover_password(env)},
            {"choice": "voice", "label": "A voice match only", "hover": HOVER_VOICE}]


STATE_REPORT = "Not switched on yet: today a file cannot be let out without a camera."
STATE_OFF = "Switched off: a file cannot be let out without a camera."
STATE_PASSWORD = "On: a file is let out after the login password was given this session."
STATE_VOICE = "On: a file is let out when the voice of the line asking matches the User's."
REASON_CAMERA = "This computer has a camera: a fresh look at the User's face is what lets a file out."
REASON_UNKNOWN = "The camera's state could not be read just now: a file cannot be let out until it can."
PASSWORD_LABEL = ("This is the login password of the account %s on this computer. It is asked once a session, to let Crissa send or copy a file out; "
                  "no camera on this computer. It is checked by this computer and never kept.")
PICK_NOTE = "Changing this row needs the login password too: type it in the box, then press a choice."
LOCK_MSG = "Too many wrong passwords in a row: the password is not asked for ten minutes."
PROOF_NOTE = "No camera on this computer: tools wait for the login password (Control Panel, Security)."
ASK_PASSWORD = ("NOT DONE: %s lets a file out of this computer, and there is no camera here, so it needs the login password first. "
                "The User gives it once a session in the Control Panel row 'No camera on this computer'; then ask again.")
ASK_VOICE = ("NOT DONE: %s lets a file out of this computer, and there is no camera here, so it needs this line's voice to match the "
             "User's. A typed line or an unmatched voice does not. Ask the User to say it aloud, then ask again.")


# ------------------------------------------------------------------------------------------------ the switch and the choice
def switch(env: dict | None = None) -> str:
    e = os.environ if env is None else env
    v = str(e.get(SWITCH, "report")).strip().lower()
    if v in ("0", "off", "false", "no", ""):
        return "0"
    return v if v in ("password", "voice") else "report"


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


def choice(home: Path | None = None) -> str:
    """The panel's stored pick ('password' | 'voice'), else ''."""
    try:
        d = json.loads(path(home).read_text(encoding="utf-8"))
        c = str(d.get("choice") or "") if isinstance(d, dict) else ""
        return c if c in CHOICES else ""
    except (OSError, ValueError):
        return ""


def mode(home: Path | None = None, env: dict | None = None, state: str = "none") -> str:
    """The acting mode: 0 when the switch is 0; else the panel's pick; else the switch's value. A stored pick is IGNORED unless the
    machine is in the no-camera state (state 'none'): a camera, or a camera not known, leaves the shipped value."""
    s = switch(env)
    if s == "0":
        return "0"
    return (choice(home) or s) if state == "none" else s


def acts(m: str) -> bool:
    return m in CHOICES


def set_choice(value: str, by: str, home: Path | None = None) -> tuple:
    """(ok, reason). `by` names a surface, never a person. Atomic 0600 write."""
    if value not in CHOICES:
        return False, "password or voice only"
    if not str(by or "").strip():
        return False, "no one is named for this change"
    p = path(home)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix=".nocam-")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"choice": value, "by": str(by)[:40], "ts": time.time()}, f, indent=1)
        os.replace(tmp, p)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return True, ""


def clear_choice(by: str, home: Path | None = None) -> tuple:
    """(ok, reason): the panel's pick is taken away (the shipped value stands). `by` names a surface."""
    if not str(by or "").strip():
        return False, "no one is named for this change"
    try:
        path(home).unlink()
    except FileNotFoundError:
        pass
    except OSError as e:
        return False, "the pick could not be cleared (%s)" % type(e).__name__
    return True, ""


# ------------------------------------------------------------------------------------------------ is there a camera
def camera_state(presence: dict | None, env: dict | None = None) -> str:
    """'none' | 'camera' | 'unknown'. "No camera on this computer" is a FACT ABOUT THE MACHINE, never a timeout:
      none     the launcher's own flag CRISSA_NO_CAMERA (--no-camera; the fact Setup records as "No camera on this computer"), or
               presence ANSWERED and its Secure offer names the camera `none` (the same flag, as presence publishes it);
      camera   presence answered and shows a camera (a kind, a face block or a headcount): a covered camera or one looking away is here;
      unknown  presence unreachable, slow, erroring or silent on the camera: the base rule stands in every mode."""
    e = os.environ if env is None else env
    if str(e.get("CRISSA_NO_CAMERA") or "").strip().lower() in ("1", "true", "yes", "on"):
        return "none"
    p = presence if isinstance(presence, dict) else {}
    if not p or (p.get("error") and not isinstance(p.get("face"), dict)):
        return "unknown"
    try:
        import crissa_home
        kind = crissa_home.camera_kind_of(p)
    except Exception:  # noqa: BLE001
        return "unknown"
    if kind == "none":
        return "none"
    if kind in ("turning", "fixed") or p.get("headcount") is not None:
        return "camera"
    return "unknown"


# ------------------------------------------------------------------------------------------------ the session's proof
_LOCK = threading.Lock()
_PROOF: dict = {"t": 0.0, "last": 0.0, "why": ""}
_FAILS: dict = {"n": 0, "until": 0.0}


def _reset() -> None:
    with _LOCK:
        _PROOF.update(t=0.0, last=0.0, why="")
        _FAILS.update(n=0, until=0.0)


def state() -> dict:
    with _LOCK:
        return {"given": bool(_PROOF["t"]), "t": _PROOF["t"], "last": _PROOF["last"], "ended": _PROOF["why"]}


def _lapsed(now: float, env: dict | None = None) -> str:
    """'' while a given proof stands; else why it is over ('idle' / 'cap') (caller holds the lock)."""
    t, last = float(_PROOF["t"] or 0.0), float(_PROOF["last"] or 0.0)
    if not t:
        return "none"
    age = now - t
    if age > MAX_AGE_S:
        return "cap"
    if age < 0.0:
        return "none"
    idle = idle_min(env)
    if idle > 0 and now - max(t, last) > idle * 60.0:
        return "idle"
    return ""


def proven(now: float | None = None, env: dict | None = None) -> bool:
    """The proof stands: given, under MAX_AGE_S old, and (while the idle switch is above 0) a turn of the User or the giving within the
    idle time. A lapse ENDS the proof for good (end 'idle' / 'cap'): nothing later brings it back, only a new giving."""
    now = time.time() if now is None else float(now)
    with _LOCK:
        why = _lapsed(now, env)
        if why in ("idle", "cap"):
            _PROOF.update(t=0.0, last=0.0, why=why)
        return why == ""


def touch(now: float | None = None, env: dict | None = None) -> None:
    """A turn of the User happened: the idle clock restarts, only while a proof still stands. A proof past its idle time or cap is
    ended here and stays ended."""
    now = time.time() if now is None else float(now)
    with _LOCK:
        why = _lapsed(now, env)
        if why in ("idle", "cap"):
            _PROOF.update(t=0.0, last=0.0, why=why)
        elif why == "":
            _PROOF["last"] = now


def end(why: str = "") -> None:
    """The session is over (session end, an Office close, day-end, a screen lock): the proof goes with it."""
    with _LOCK:
        _PROOF.update(t=0.0, last=0.0, why=str(why)[:40])


def lock_left(now: float | None = None) -> float:
    now = time.time() if now is None else float(now)
    with _LOCK:
        return max(0.0, float(_FAILS["until"]) - now)


def verify(password: str, post=None, now: float | None = None) -> dict:
    """{"ok", "error", "locked"?}: is this the login password? The check Double Secure's box uses (crissa_menu.prove_with_password),
    nothing else started. Five wrong ones in a row shut the door for ten minutes (a presence that does not answer is not a wrong
    password). Used once, never kept, logged or echoed."""
    now = time.time() if now is None else float(now)
    secret = str(password or "")
    if not secret:
        return {"ok": False, "error": "Type this computer's login password."}
    if lock_left(now) > 0:
        return {"ok": False, "error": LOCK_MSG, "locked": True}
    try:
        import crissa_menu
        got = crissa_menu.prove_with_password(secret, post=post)
    except Exception as e:  # noqa: BLE001
        got = {"ok": False, "error": "The password check did not answer (%s)." % type(e).__name__}
    secret = ""
    ok = bool(got.get("ok"))
    err = str(got.get("error") or "")
    with _LOCK:
        if ok:
            _FAILS.update(n=0, until=0.0)
        elif err == "That password was not accepted.":
            _FAILS["n"] += 1
            if _FAILS["n"] >= FAIL_LIMIT:
                _FAILS.update(n=0, until=now + LOCK_S)
    if ok:
        return {"ok": True, "error": ""}
    out = {"ok": False, "error": err or "That password was not accepted."}
    if got.get("locked"):                       # presence's own count shut the door (not a wrong password of this process's count)
        out["locked"] = True
    return out


def give(password: str, post=None, now: float | None = None) -> dict:
    """{"ok", "error"}: verify() the login password; a right one starts this session's proof."""
    got = verify(password, post=post, now=now)
    if not got.get("ok"):
        return got
    t = time.time() if now is None else float(now)
    with _LOCK:
        _PROOF.update(t=t, last=t, why="")
    return {"ok": True, "error": ""}


# ------------------------------------------------------------------------------------------------ the decision's pieces
def road(m: str, *, voice_matched: bool = False, now: float | None = None) -> str:
    """The proof that lets an export go with no camera: 'password' | 'voice' | '' (only in the acting modes)."""
    if not acts(m):
        return ""
    if proven(now):
        return "password"
    if m == "voice" and voice_matched:
        return "voice"
    return ""


def would(voice_matched: bool = False, now: float | None = None) -> dict:
    """What each road would have decided now (the report line)."""
    return {"password": "allow" if proven(now) else "refuse",
            "voice": "allow" if (proven(now) or voice_matched) else "refuse"}


# ------------------------------------------------------------------------------------------------ the panel row's view
def state_line(m: str) -> str:
    return {"0": STATE_OFF, "password": STATE_PASSWORD, "voice": STATE_VOICE}.get(m, STATE_REPORT)


def view(home: Path | None = None, env: dict | None = None, camera: str = "none", account: str = "") -> dict:
    """camera: the machine's state, 'none' | 'camera' | 'unknown' (camera_state). Greyed with a reason unless it is 'none'."""
    camera = camera if camera in ("none", "camera", "unknown") else "unknown"
    m = mode(home, env, state=camera)
    acct = str(account or "").strip() or "of this computer"
    return {"ok": True, "title": TITLE, "acting": m, "choice": choice(home), "state": state_line(m),
            "greyed": camera != "none", "unknown": camera == "unknown",
            "reason": {"camera": REASON_CAMERA, "unknown": REASON_UNKNOWN}.get(camera, ""),
            "choices": choice_rows(env), "pick_note": PICK_NOTE, "account": str(account or ""),
            "password_box": {"label": PASSWORD_LABEL % acct},
            "proven": proven(), "killed": m == "0"}
