"""THE SHEET SHE OPENED FOR A STOPPED READING COMES DOWN ON HIS CLOSING LINE (build 26 fault (mm), 2026-12-05).

His Wall 13:17:47-13:20:33: "Will you read from Genesis for me?" -> she put Genesis 1 on the sheet (web_read show=true)
and read it aloud; "Okay, stuff." stopped her (over_line STOP, 13:19:12); "I'm nothing. That's good. Thanks. We." ->
"You're welcome." (her whole reply), and the sheet stayed up until the session-end timer took it down at 13:20:33
(session_end + 30 s). His words: "one you're welcome but did not take it down".

The ruling (crissa-28's foreman): after a reading she did aloud is STOPPED, a closing line from him (thanks /
that's good / that's all, and the like) takes the sheet SHE opened for that reading down right after her short reply,
by the bridge's own display clear (display what=clear), not the session timer. Untouched:
  - a page he asked to keep (the bridge's keep, ear_bridge._board_pin: "leave it up");
  - a page that is not hers for that reading (he opened it, or anything else went up or came down since: the screen's
    title must still be the reading's, and any display call / clear / take-down forgets the reading's sheet);
  - a closing line with no stopped reading behind it, or one that also asks something new;
  - a guest's line (owner levels only).

One switch: EAR_BRIDGE_CLOSE_SHEET_ON_THANKS (default 0 = today: the session timer takes it down).

THE STOP BY NAME ROAD (gap found in his live test 2026-12-05 13:58): "All right, that's good, Krista. Thank you." over
her Genesis reading was a STOP by rule (stop_by_name.py, her name + only a closing): she stopped silently and NO turn
ran, so the end-of-turn above never fired; the page came down only at 13:59:05 by the session timer. The foreman's
ruling: a STOP by her name + a closing over her own reading takes that page down RIGHT AFTER she stops, under the same
conditions (her page from a reading she read aloud, not kept by him, the title on screen still hers, not a guest, the
line a real closing: thanks / that's good / that's all; a bare "stop" or "wait" leaves the page). stop_closing() is
called where the STOP is decided; the clear runs once both the STOP and her stopped reading are known (either order:
the over-line thread cuts her, the reading turn's thread notes the stop). Same switch (the same behaviour by another
road); it only ever sees a closing STOP while EAR_BRIDGE_STOP_BY_NAME is on.
"""
from __future__ import annotations

import os
import re
import threading
import time

ENV = "EAR_BRIDGE_CLOSE_SHEET_ON_THANKS"
WINDOW_S = 180.0          # a closing line counts this long after the stop
MAX_WORDS = 12

CLOSING = re.compile(
    r"\b(?:thanks|thank\s+(?:you|u)|cheers|appreciate\s+it"
    r"|that'?s\s+(?:good|great|fine|all|enough|it|perfect|plenty|nice|lovely)(?:\s+for\s+now)?"
    r"|that\s+(?:will|'?ll)\s+do|good\s+job|well\s+done|all\s+done|(?:we|i)'?(?:re|m)\s+(?:done|good|all\s+set))\b",
    re.I)
NEW_ASK = re.compile(
    r"\?|\b(?:can|could|will|would)\s+you\b|\b(?:what|how|why|where|when|who|which)\b"
    r"|\b(?:tell|show|read|open|put|play|find|look|search|give|bring|get|start|continue|go\s+on|keep\s+going|next"
    r"|another|again|more|leave|keep)\b", re.I)

PENDING_S = 15.0          # a closing STOP waits this long for her reading's thread to note the stop

# THE AGREED STOP (build 26 fault (E), his Wall 2026-12-05 17:26:52-17:27:50; his words: "she did not retract when she
# agreed to stop"). "Okay, you can stop." cut her Genesis reading (barge_cut why=stop) AND became a turn; she answered
# "All right, I'll stop there." (reading_closed new_subject), and her page and window stayed up until the session timer
# 50 s later: the line is not a closing line, so turn_end returned without a word. With EAR_BRIDGE_AGREED_STOP_SHEET_DOWN
# (default 0 = today; it rides EAR_BRIDGE_CLOSE_SHEET_ON_THANKS) a turn of his that ASKS her to stop her stopped reading
# ("you can stop", "stop reading", "that's enough", "no more") and that she AGREES to (a short reply, no question, no
# carrying on) takes her reading's page down at once, by the same display clear as the thanks, under the same conditions
# (her page, not kept, the title on screen hers, his turn). A bare "stop" / "wait" / "hold on" still leaves the page.
AGREED_ENV = "EAR_BRIDGE_AGREED_STOP_SHEET_DOWN"
AGREE_MAX_WORDS = 16
STOP_ASK = re.compile(
    r"\b(?:you\s+can\s+(?:stop|quit)(?:\s+(?:now|there|here|reading|it|that))?"
    r"|(?:please\s+)?stop\s+(?:reading|there|here|now)"
    r"|that'?s\s+enough(?:\s+for\s+(?:now|today))?|enough\s+for\s+(?:now|today)|no\s+more)\b", re.I)
NOT_STOP = re.compile(r"\b(?:don'?t|do\s+not|never|no\s+need\s+to)\s+(?:\w+\s+)?stop\b", re.I)
AGREE = re.compile(
    r"\b(?:stop|stopp(?:ed|ing)|ok(?:ay)?|all\s*right|alright|sure|of\s+course|no\s+problem|got\s+it|will\s+do"
    r"|understood|done|you\s+got\s+it)\b", re.I)
NOT_AGREE = re.compile(
    r"\?|\b(?:keep|continu\w*|go(?:ing)?\s+on|carry\s+on|but|almost|next|more|again|verse|chapter)\b", re.I)


def agreed_on(env=None) -> bool:
    e = os.environ if env is None else env
    return on(e) and str(e.get(AGREED_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def stop_ask(text: str) -> bool:
    """His line asks her to stop (not a bare 'stop' / 'wait') and asks nothing new."""
    t = " ".join(str(text or "").split())
    if not t or len(t.split()) > MAX_WORDS or NOT_STOP.search(t):
        return False
    m = STOP_ASK.search(t)
    if not m:
        return False
    rest = (t[:m.start()] + " " + t[m.end():]).strip()
    return not NEW_ASK.search(rest)


def agrees(reply: str) -> bool:
    """Her reply is a short yes to the stop: no question, no carrying on."""
    t = " ".join(str(reply or "").replace("\u2019", "'").split())
    return (bool(t) and len(t.split()) <= AGREE_MAX_WORDS and bool(AGREE.search(t)) and not NOT_AGREE.search(t))

STATE: dict = {"title": "", "opened_at": 0.0, "stopped_at": 0.0, "turn_user": "", "turn_owner": False}
_CLOSING_STOP: dict = {}  # a STOP by name + a closing waiting for her stopped reading (stop_closing)
_LOCK = threading.Lock()


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def _norm(title: str) -> str:
    return " ".join(str(title or "").split())[:80].lower()


WRAP_UP = re.compile(
    r"\b(?:(?:if\s+)?that'?s\s+all(?:\s+for\s+(?:now|today))?"
    r"|that(?:\s+will|'?ll)\s+do(?:\s+for\s+(?:now|today))?"
    r"|all\s+done|(?:we|i)'?(?:re|m)\s+(?:done|all\s+set))\b",
    re.I)


def closing_line(text: str) -> bool:
    """A short closing line (thanks / that's good / that's all) that asks nothing new."""
    t = " ".join(str(text or "").split())
    return bool(t) and len(t.split()) <= MAX_WORDS and bool(CLOSING.search(t)) and not NEW_ASK.search(t)


_WRAP_CONT = re.compile(r"\b(?:wait|hold\s+on|check|compare|actually|switch|show|read|open)\b", re.I)


def wrap_up_line(text: str) -> bool:
    """An explicit wrap-up closing line ("that's all", "if that's all", "all done", "we're done") with no new ask or continuation."""
    t = " ".join(str(text or "").split())
    return (bool(t) and len(t.split()) <= MAX_WORDS and bool(WRAP_UP.search(t))
            and not NEW_ASK.search(t) and not _WRAP_CONT.search(t))


def opened_for_reading(title: str, now: float | None = None) -> None:
    """She put a page up and reads it aloud (ear_bridge read_from_shown)."""
    STATE.update(title=_norm(title), opened_at=time.time() if now is None else float(now), stopped_at=0.0)


def reading_stopped(now: float | None = None) -> None:
    """Her reading of that page was stopped by him."""
    if STATE["title"]:
        STATE["stopped_at"] = time.time() if now is None else float(now)
    if _CLOSING_STOP:
        _fire_closing_stop(now)


def forget(why: str = "") -> None:
    """Anything else went up or came down (a display call, a clear, a take-down, the session's clear)."""
    STATE.update(title="", opened_at=0.0, stopped_at=0.0)
    _CLOSING_STOP.clear()


def turn_start(user: str, owner: bool) -> None:
    STATE.update(turn_user=str(user or ""), turn_owner=bool(owner))


def due(now: float | None = None) -> str:
    """'' when this turn takes her sheet down; else why not (for the log)."""
    now = time.time() if now is None else float(now)
    if not on():
        return "off"
    if not (STATE["title"] and STATE["stopped_at"]):
        return "no stopped reading of hers"
    if now - float(STATE["stopped_at"]) > WINDOW_S:
        return "stop too long ago"
    if not STATE["turn_owner"]:
        return "not his turn"
    if not closing_line(STATE["turn_user"]):
        return "not a closing line"
    return ""


def turn_end(*, pinned: bool, screen=None, clear=None, log=None, now: float | None = None, reply: str = "") -> bool:
    """At the end of his turn (after her reply): take the sheet down when due. `screen()` -> the player's screen dict
    ({up, title, by}); `clear()` -> (ok, result) by the display tool's own clear. True when it cleared.
    `reply` = her reply to this turn (the agreed stop, fault (E): read only with EAR_BRIDGE_AGREED_STOP_SHEET_DOWN)."""
    if agreed_on() and stop_ask(STATE["turn_user"]) and not closing_line(STATE["turn_user"]):
        return _agreed_stop_end(pinned=pinned, screen=screen, clear=clear, log=log, now=now, reply=reply)
    why = due(now)
    user, STATE["turn_user"] = STATE["turn_user"], ""
    if why in ("off", "no stopped reading of hers") or (why and not closing_line(user)):
        return False
    _log = log or (lambda ev: None)
    if why:
        _log({"event": "sheet_down_on_thanks", "skipped": why, "user": user[:80]})
        return False
    if pinned:
        _log({"event": "sheet_down_on_thanks", "skipped": "he asked to keep it", "user": user[:80]})
        return False
    try:
        scr = (screen() if screen else {}) or {}
    except Exception as e:  # noqa: BLE001 - no player answer: never clear blind
        _log({"event": "sheet_down_on_thanks", "skipped": f"screen unread: {type(e).__name__}"})
        return False
    if not scr.get("up"):
        forget("nothing up")
        _log({"event": "sheet_down_on_thanks", "skipped": "nothing up"})
        return False
    if _norm(scr.get("title")) != STATE["title"]:
        forget("another page")
        _log({"event": "sheet_down_on_thanks", "skipped": "not her reading's page",
              "title": str(scr.get("title") or "")[:60]})
        return False
    title = STATE["title"]
    ok, res = clear() if clear else (False, "no clear")
    forget("cleared")
    _log({"event": "sheet_down_on_thanks", "ok": bool(ok), "how": "display clear", "title": title[:60],
          "user": user[:80], "result": str(res)[:120]})
    return bool(ok)


def _agreed_stop_end(*, pinned: bool, screen=None, clear=None, log=None, now: float | None = None,
                     reply: str = "") -> bool:
    """Fault (E): his stop ask after her stopped reading, and her yes: her reading's page comes down now."""
    now = time.time() if now is None else float(now)
    user, owner = STATE["turn_user"], STATE["turn_owner"]
    STATE["turn_user"] = ""
    if not (STATE["title"] and STATE["stopped_at"]):
        return False                                   # no stopped reading of hers: nothing changes (nothing logged)
    _log = log or (lambda ev: None)
    base = {"event": "sheet_down_on_agreed_stop", "user": user[:80], "reply": str(reply or "")[:80]}
    if now - float(STATE["stopped_at"]) > WINDOW_S:
        _log(dict(base, skipped="stop too long ago"))
        return False
    if not owner:
        _log(dict(base, skipped="not his turn"))
        return False
    if not agrees(reply):
        _log(dict(base, skipped="she did not agree"))
        return False
    if pinned:
        _log(dict(base, skipped="he asked to keep it"))
        return False
    try:
        scr = (screen() if screen else {}) or {}
    except Exception as e:  # noqa: BLE001 - no player answer: never clear blind
        _log(dict(base, skipped=f"screen unread: {type(e).__name__}"))
        return False
    if not scr.get("up"):
        forget("nothing up")
        _log(dict(base, skipped="nothing up"))
        return False
    if _norm(scr.get("title")) != STATE["title"]:
        forget("another page")
        _log(dict(base, skipped="not her reading's page", title=str(scr.get("title") or "")[:60]))
        return False
    title = STATE["title"]
    ok, res = clear() if clear else (False, "no clear")
    forget("cleared")
    _log(dict(base, ok=bool(ok), how="display clear", title=title[:60], result=str(res)[:120]))
    return bool(ok)


def stop_closing(user: str, *, owner: bool, pinned, screen=None, clear=None, log=None,
                 now: float | None = None) -> bool:
    """A STOP by her name + only a closing over her answer (stop_by_name.rule closing=True, or the name-interrupt with a
    closing after her name). Takes her reading's page down right after she stops, under turn_end's conditions.
    `pinned` is a bool or a callable read when the clear is due. True when it cleared now; a STOP that comes before her
    reading's thread has noted the stop waits (PENDING_S) and is done by reading_stopped()."""
    if not on():
        return False
    now = time.time() if now is None else float(now)
    _log = log or (lambda ev: None)
    if not STATE["title"]:
        return False                                   # no reading page of hers: nothing changes (and nothing logged)
    if not owner:
        _log({"event": "sheet_down_on_stop", "skipped": "not his turn", "user": str(user or "")[:80]})
        return False
    if not closing_line(user):
        _log({"event": "sheet_down_on_stop", "skipped": "not a closing line", "user": str(user or "")[:80]})
        return False
    with _LOCK:
        _CLOSING_STOP.clear()
        _CLOSING_STOP.update(user=str(user or ""), at=now, pinned=pinned, screen=screen, clear=clear, log=_log)
    if STATE["stopped_at"]:
        return _fire_closing_stop(now)
    return False


def _fire_closing_stop(now: float | None = None) -> bool:
    now = time.time() if now is None else float(now)
    with _LOCK:
        cs = dict(_CLOSING_STOP)
        _CLOSING_STOP.clear()
    if not cs:
        return False
    _log = cs.get("log") or (lambda ev: None)
    user = cs.get("user", "")
    if not on():
        return False
    if now - float(cs.get("at") or 0) > PENDING_S:
        _log({"event": "sheet_down_on_stop", "skipped": "her stop came too late", "user": user[:80]})
        return False
    if not (STATE["title"] and STATE["stopped_at"]):
        _log({"event": "sheet_down_on_stop", "skipped": "no stopped reading of hers", "user": user[:80]})
        return False
    if now - float(STATE["stopped_at"]) > WINDOW_S:
        _log({"event": "sheet_down_on_stop", "skipped": "stop too long ago", "user": user[:80]})
        return False
    pinned = cs.get("pinned")
    try:
        pinned = bool(pinned()) if callable(pinned) else bool(pinned)
    except Exception:  # noqa: BLE001 - the keep unread: never clear blind
        pinned = True
    if pinned:
        _log({"event": "sheet_down_on_stop", "skipped": "he asked to keep it", "user": user[:80]})
        return False
    screen, clear = cs.get("screen"), cs.get("clear")
    try:
        scr = (screen() if screen else {}) or {}
    except Exception as e:  # noqa: BLE001 - no player answer: never clear blind
        _log({"event": "sheet_down_on_stop", "skipped": f"screen unread: {type(e).__name__}"})
        return False
    if not scr.get("up"):
        forget("nothing up")
        _log({"event": "sheet_down_on_stop", "skipped": "nothing up"})
        return False
    if _norm(scr.get("title")) != STATE["title"]:
        forget("another page")
        _log({"event": "sheet_down_on_stop", "skipped": "not her reading's page",
              "title": str(scr.get("title") or "")[:60]})
        return False
    title = STATE["title"]
    ok, res = clear() if clear else (False, "no clear")
    forget("cleared")
    _log({"event": "sheet_down_on_stop", "ok": bool(ok), "how": "display clear", "title": title[:60],
          "user": user[:80], "result": str(res)[:120]})
    return bool(ok)
