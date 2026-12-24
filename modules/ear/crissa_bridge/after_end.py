"""AFTER THE SESSION ENDS SHE STILL HAS EARS (b30 12-17, his 14:1x: 'i am talking in paused but none of it was deemed as to
her?? ... shouldn't she have evalled that as relevant?'; his design 14:2x: 'i dont want it to be machine like so maybe have
her eval for some time like 3mins after pause if no outside (two party) conversations start. If still relevant and paused she
can verify with "the User is that to me?" then yes, then the answer as if in line with logs to her for all the printed'; and
'so paused means back to work but not ignore but she still has ears').

TWO PARTS, each with its own switch:

(1) THE IDLE CLOCK COUNTS FROM THE END OF HER VOICE (EAR_BRIDGE_IDLE_FROM_VOICE, default 1). Today the quiet window is set
    when a reply ends; a line said after it (the job-done line, a callout) did not move it, so at 14:12:12 the session ended
    6 s after her last word. keep_until() gives the later of the window and (her voice's end + the quiet window); while a
    job is running or was just reported, at least JOB_IDLE_MIN_S (60 s) from her voice's end.

(2) THE WINDOW AFTER THE END (EAR_BRIDGE_AFTER_END: 1 on, the default | report | 0 off). For AFTER_END_JUDGE_S (180 s) after
    the session ends (the quiet window, or a pause), every line of the User's is still heard, logged and judged:
      - a line on the work or to her (a question or a request: 'tell me what the reviewer found', 'did you run the
        analysis?'; or a line on the open job, project or document when one is open) is RELEVANT;
      - a remark about her ('Crissa is reading') is not (his subject / object rule); nor is a bare remark;
      - at the first relevant line she asks ONE check by the User's name: 'the User, is that to me?' (never twice a window);
      - his yes ('yes', 'yeah', 'it is', 'go on') reopens the session and every line of his since the end is answered as
        ONE turn, in order, as if said to her; his no ('no', 'not you', 'never mind') ends the window quietly;
      - a second voice in the room (another known person or a guest) ends the window: a two-party conversation started;
      - a plain call by her name reopens as today (the bridge's own road) and ends the window.
    'report' logs what would have been asked and reopened, and does nothing.
    While the window is live the end does not throw away the open job's kept results or clear the board: those wait for the
    window's end (the bridge asks hold_clears()). A job she runs is never stopped by an end.

Pure state and text: no sound, no network. The bridge speaks the check and makes the reopen. Standard library only.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path

SWITCH_ENV = "EAR_BRIDGE_AFTER_END"
JUDGE_S_ENV = "EAR_BRIDGE_AFTER_END_JUDGE_S"
VOICE_ENV = "EAR_BRIDGE_IDLE_FROM_VOICE"
OWNS_ENV = "EAR_BRIDGE_AFTER_END_OWNS_ANSWER"
JOB_MIN_ENV = "EAR_BRIDGE_JOB_IDLE_MIN_S"
JUDGE_S = 180.0
JOB_IDLE_MIN_S = 60.0
MAX_LINES = 30
MAX_CHARS = 2400
OPENS_ON = ("timeout", "pause_request", "voice_pause")      # a voice switched off ('voice_edge') opens nothing

_LOCK = threading.RLock()
_W: dict = {}


def _env(name: str, default: str, env=None) -> str:
    e = os.environ if env is None else env
    return str(e.get(name, default)).strip().lower()


def mode(env=None) -> str:
    v = _env(SWITCH_ENV, "1", env)
    if v in ("0", "off", "false", "no"):
        return "off"
    if v == "report":
        return "report"
    return "on"


def judge_s(env=None) -> float:
    try:
        return max(0.0, float(_env(JUDGE_S_ENV, str(JUDGE_S), env)))
    except ValueError:
        return JUDGE_S


def voice_clock_on(env=None) -> bool:
    return _env(VOICE_ENV, "1", env) not in ("0", "off", "false", "no")


def owns_answer_on(env=None) -> bool:
    """b30 12-22 (EAR_BRIDGE_AFTER_END_OWNS_ANSWER, default 1; 0 = today): once the window has asked its check, the answer
    belongs to the window; the question-opens rule does not open a session on the check line (that open closed the window
    and threw the held line away)."""
    return _env(OWNS_ENV, "1", env) not in ("0", "off", "false", "no")


def owns_answer(now: float | None = None, env=None) -> bool:
    """True while the window is live, in 'on' mode, and has asked its check: nothing but its own clock, a wake word, a
    second voice or his no may end it."""
    if not owns_answer_on(env):
        return False
    with _LOCK:
        return bool(_W.get("open") and _W.get("mode") == "on" and _W.get("asked")) and live(now)


def job_min_s(env=None) -> float:
    try:
        return max(0.0, float(_env(JOB_MIN_ENV, str(JOB_IDLE_MIN_S), env)))
    except ValueError:
        return JOB_IDLE_MIN_S


# ── (1) the idle clock ──────────────────────────────────────────────────────────────────────────────────────────────
def keep_until(session_until: float, voice_end: float, idle_s: float, *, job: bool = False, env=None) -> float:
    """When the session may end: the later of today's window and (her voice's end + the quiet window); around a job at
    least job_min_s() after her voice's end (or after the window's own start when she has not spoken)."""
    if not voice_clock_on(env) or not session_until:
        return session_until
    until = float(session_until)
    ve = float(voice_end or 0.0)
    if ve:
        until = max(until, ve + float(idle_s))
    if job:
        base = ve or (float(session_until) - float(idle_s))
        until = max(until, base + job_min_s(env))
    return until


# ── (2) the window after the end ────────────────────────────────────────────────────────────────────────────────────
_YES = re.compile(r"^\W*(?:(?:oh|um|uh|well)\W+)?(?:yes|yeah|yep|yup|yah|ya|sure|correct|right|it\s+is|it\s+was|that\s+is|"
                  r"that'?s\s+(?:right|to\s+you)|go\s+on|go\s+ahead|to\s+you|of\s+course|"
                  r"uh[\s-]*huh|mm[\s-]*hm+)\b[\s,.!]*", re.I)
_NO = re.compile(r"^\W*(?:(?:oh|um|uh|well)\W+)?(?:no|nope|nah|not\s+you|not\s+to\s+you|never\s*mind|forget\s+it|"
                 r"i\s+wasn'?t|it\s+wasn'?t|it\s+isn'?t|wasn'?t\s+you|not\s+(?:now|yet))\b", re.I)
# the open work: a line on it is relevant when a job, project or document is open
_WORK = re.compile(r"\b(?:review(?:er|ed|ing)?|judge|analys[ie]s|analy[sz]e|draft|template|folder|project|document|doc|file|"
                   r"packet|package|report|summary|sheet|spreadsheet|deck|slide|board|deliverable|numbers|figures|"
                   r"memo|letter|plan|properties|property|deal|job|task|it\s+done|finished)\b", re.I)
_ELSEWHERE = re.compile(r"^\W*(?:hey|hi|hello)\s+(?!there\b)([a-z]+)\b", re.I)
_ASKS = ("question", "request", "correction")


def _rk():
    from . import reading_keep
    return reading_keep


def relevant(text: str, *, work_open: bool = False) -> tuple[bool, str]:
    """Is this line, heard after the end, for her? (True, why) for a question or request to her, or a line on the open
    work; (False, why) for a remark about her, a greeting to someone else, a bare remark."""
    t = str(text or "").strip()
    if not t:
        return False, "empty"
    rk = _rk()
    try:
        if rk.about_mode() != "off" and rk.name_role(t) == "about":
            return False, "about_her"
    except Exception:  # noqa: BLE001
        pass
    m = _ELSEWHERE.match(t)
    if m:
        try:
            names = {n.lower() for n in rk._names()}
        except Exception:  # noqa: BLE001
            names = set()
        if m.group(1).lower() not in names:
            return False, "to_someone_else"
    try:
        hit, why = rk.may_stop(t, named=False)
    except Exception:  # noqa: BLE001
        hit, why = False, ""
    if hit and why in _ASKS:
        return True, why
    if work_open and _WORK.search(t):
        return True, "on_the_work"
    return False, "remark"


def user_name(uid: str, root: str | None = None) -> str:
    """The User's name as she says it: the identity store's display name, else the id with a capital (never a fixed name)."""
    u = str(uid or "").strip().lower()
    if not u or u == "user":
        return ""
    base = Path(root or os.environ.get("CRISSA_IDENTITY") or os.environ.get("HOUSE_ID_ROOT")
                or str(Path.home() / ".crissa" / "identity"))
    try:
        p = json.loads((base / "people" / u / "person.json").read_text(encoding="utf-8")) or {}
        for k in ("display_name", "first_name", "name"):
            v = str(p.get(k) or "").strip()
            if v:
                return v.split()[0][:1].upper() + v.split()[0][1:]
    except Exception:  # noqa: BLE001
        pass
    return u[:1].upper() + u[1:]


def check_line(name: str) -> str:
    return ("%s, is that to me?" % name) if name else "Is that to me?"


def reset() -> None:
    with _LOCK:
        _W.clear()


def note_end(now: float, why: str, *, env=None) -> bool:
    """The session ended: open the window (True) for an idle end or a pause; nothing for a voice switched off."""
    with _LOCK:
        _W.clear()
        m = mode(env)
        if m == "off" or str(why or "") not in OPENS_ON:
            return False
        span = judge_s(env)
        if span <= 0:
            return False
        _W.update(open=True, mode=m, start=float(now), until=float(now) + span, why=str(why), lines=[], asked=0.0,
                  closed="")
        return True


def live(now: float | None = None) -> bool:
    with _LOCK:
        if not _W.get("open"):
            return False
        return (time.time() if now is None else float(now)) <= float(_W.get("until") or 0.0)


def state() -> dict:
    with _LOCK:
        return {k: (list(v) if isinstance(v, list) else v) for k, v in _W.items()}


def close(why: str) -> dict:
    """End the window. Returns what it held (lines, why) for the log."""
    with _LOCK:
        if not _W.get("open"):
            return {}
        out = {"why": why, "lines": len(_W.get("lines") or []), "asked": bool(_W.get("asked")),
               "open_s": round(time.time() - float(_W.get("start") or time.time()), 1)}
        _W.update(open=False, closed=str(why))
        return out


def _keep(text: str, now: float) -> None:
    lines = _W.setdefault("lines", [])
    lines.append((float(now), str(text).strip()))
    while len(lines) > MAX_LINES:
        lines.pop(0)


def _joined(lines: list) -> str:
    out = " ".join(t for _ts, t in lines if t)
    if len(out) > MAX_CHARS:
        out = out[-MAX_CHARS:]
        out = out[out.find(" ") + 1:] if " " in out else out
    return out


def hear(text: str, *, pid: str | None, uid: str, now: float | None = None, wake: bool = False,
         work_open: bool = False, env=None) -> dict:
    """One line heard while the session is closed. Returns {"act": ...}:
      none     the window is not live (today's road: crissa_skip)
      log      kept in the window, nothing said (a remark, or a line after the check)
      ask      relevant: say {"say"} once; the line is kept
      reopen   his yes: open the session and send {"turn"} (every line since the end, in order)
      close    the window ended ({"why"}: no / two_party / called); nothing is said
    In report mode 'ask' and 'reopen' come back with "report": True (the bridge only logs them)."""
    now = time.time() if now is None else float(now)
    with _LOCK:
        if not _W.get("open"):
            return {"act": "none", "why": "no_window"}
        if now > float(_W.get("until") or 0.0):
            close("timed_out")
            return {"act": "none", "why": "timed_out"}
        rep = _W.get("mode") == "report"
        p = str(pid or "").strip().lower()
        u = str(uid or "").strip().lower()
        if wake:
            return {"act": "close", "why": "called", **close("called")}
        if p and u and p != u:
            return {"act": "close", "why": "two_party", "pid": p, **close("two_party")}
        if not p or p != u:
            return {"act": "none", "why": "not_the_user"}
        t = str(text or "").strip()
        if not t:
            return {"act": "none", "why": "empty"}
        if _W.get("asked"):
            if _NO.match(t):
                return {"act": "close", "why": "no", **close("no")}
            if _YES.match(t):
                rest = _YES.sub("", t, count=1).strip()
                lines = list(_W.get("lines") or [])
                if rest:
                    lines.append((now, rest))
                turn = _joined(lines)
                n = len(lines)
                close("yes")
                return {"act": "reopen", "why": "to_her_after_end", "turn": turn, "lines": n, "report": rep}
            _keep(t, now)
            return {"act": "log", "why": "after_check"}
        rel, why = relevant(t, work_open=work_open)
        if why == "to_someone_else":
            return {"act": "close", "why": "two_party", "line": t[:80], **close("two_party")}
        _keep(t, now)
        if not rel:
            return {"act": "log", "why": why}
        _W["asked"] = now
        return {"act": "ask", "why": why, "say": check_line(user_name(u)), "report": rep}


def hold_clears(now: float | None = None) -> bool:
    """True while the window is live: the end's clears (the job's kept results, the board) wait for its end."""
    return live(now)
