"""THE REWORKED REPLY AFTER A CUT (b30 12-17, his words: 'If she could simply hold until I have stopped speaking and rework the
cancelled message. Not ignore it, add it to her next reply ... As you know I keep you sometimes with rapid fire context additions.
She may need to manage it in her context mechanism. Like she could say "...and about that ... if you want more let me know"';
12:3x: 'could it be put there [her to-do] and culled as not needed').

A small to-do of her cut answer, carried in her turn note (the cancel note's slot: one note, never two), culled when done:
  finish  her cut point: what she was answering, what reached the air, the sentence she stopped after (cancels.record);
  answer  each addition of his after the cut, in order (rapid fire: three additions = three entries, one reply); a coalesced
          turn that grows ('A' then 'A B') replaces its entry.
The note gives facts and what to do: answer his additions first, in one reply; then close her cut point in one short line
('and about <point>: <one line>; if you want more, let me know').
CULLED: when a reply that carried it ends unstopped (done); when his words make it moot (a stop, a closing, 'never mind',
'skip it', 'forget it'); when no turn of his starts within START_S of the cut; when it has ridden MAX_TURNS turns or is older
than MAX_AGE_S. Never for a cut READING (the reading's own go-on road owns it), a pause, or a stop of hers by tool or timer.
Bounded: MAX_ADDS entries, each ADD_CHARS; her text SAID_CHARS; the whole note at most ~1,200 characters.

CRISSA_CUT_REWORK: 1 (default, his design) | report (a row says what the note would be; today's cancel note) | 0 = today.
"""
from __future__ import annotations

import os
import re
import threading
import time

ENV = "CRISSA_CUT_REWORK"
START_S = 60.0
MAX_AGE_S = 300.0
MAX_TURNS = 3
MAX_ADDS = 4
ADD_CHARS = 200
MAX_UNSENTS = 4
UNSENT_CHARS = 240
SAID_CHARS = 300
# the cuts made by his words over her answer (a turn of his follows); a pause resumes by itself, a tool / timer cut is not his
HIS_CUTS = ("over_line_stop", "mic_hold", "continuation_yield", "barge_turn", "barge_asr", "name_interrupt",
            "mic_in_use_cancel", "sentence_yield_stop", "sentence_yield_join",
            "priority_line_yes", "speech_wins_work")   # b30 12-23: the two cuts of the Priority line (cut_work_todo reads this list too)
MOOT = re.compile(r"\b(?:never\s*mind|skip\s+it|forget\s+(?:it|that|about\s+it)|drop\s+it|doesn'?t\s+matter|not\s+important|"
                  r"no\s+need|leave\s+it)\b", re.I)

_LOCK = threading.Lock()
_S: dict = {"rec": None, "adds": [], "unsents": [], "turns": 0, "carried": False}


def mode(env: dict | None = None) -> str:
    e = os.environ if env is None else env
    v = str(e.get(ENV, "1")).strip().lower()
    return "off" if v in ("0", "false", "no", "off", "") else "report" if v == "report" else "on"


def _q(text: str, n: int) -> str:
    t = " ".join(str(text or "").split())
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0] + " ..."


def clear() -> None:
    with _LOCK:
        _S.update(rec=None, adds=[], unsents=[], turns=0, carried=False)


def pending() -> dict | None:
    with _LOCK:
        if not _S["rec"]:
            return None
        out = dict(_S["rec"])
        if _S["unsents"]:
            out["unsents"] = list(_S["unsents"])
        return out


def _append_unsent(text: str) -> bool:
    """Under _LOCK: append a non-empty unsent message (bounded, deduplicated)."""
    short = _q(text, UNSENT_CHARS)
    if not short:
        return False
    uns = _S["unsents"]
    if any(u == short or short in u for u in uns):
        return False
    if uns and uns[-1] in short:
        uns[-1] = short
    else:
        uns.append(short)
    del uns[:-MAX_UNSENTS]
    return True


def collect_unsent(text: str, *, request: str = "", why: str = "mic_in_use_cancel",
                   reading: bool = False, now: float | None = None) -> bool:
    """Collect an unsent / held-back reply line into her to-do list so her next reply to his interruption
    can address both his message and what she held back."""
    if mode() == "off" or reading:
        return False
    short = _q(text, UNSENT_CHARS)
    if not short:
        return False
    now = time.time() if now is None else float(now)
    with _LOCK:
        old = _S["rec"]
        if not old or now - float(old.get("at") or 0) > MAX_AGE_S:
            _S.update(
                rec={"at": now, "request": _q(request, 200), "said": "", "last": "", "next": short, "why": str(why or "")},
                adds=[], unsents=[], turns=0, carried=False,
            )
        else:
            if not old.get("request") and request:
                old["request"] = _q(request, 200)
            if _S["carried"]:
                _S["carried"] = False
        return _append_unsent(short)


def on_cut(rec: dict | None, why: str, reading: bool, now: float | None = None, unsent: str = "") -> bool:
    """Her answer was cut (abort_mouth's cancel record). True = it is now her 'finish' item. A cut of the reworked reply
    itself keeps her FIRST point (still not closed) and his additions."""
    if mode() == "off" or not rec:
        return False
    now = time.time() if now is None else now
    if reading or not any(str(why or "").startswith(h) for h in HIS_CUTS):
        return False
    with _LOCK:
        old = _S["rec"]
        if old and now - float(old.get("at") or 0) <= MAX_AGE_S and (_S["carried"] or _S["unsents"]):
            if not old.get("said") and rec.get("said"):
                old["said"] = str(rec.get("said") or "")[-SAID_CHARS:]
            if not old.get("last") and rec.get("last_sentence"):
                old["last"] = _q(rec.get("last_sentence"), 200)
            if not old.get("request") and rec.get("request"):
                old["request"] = _q(rec.get("request"), 200)
            if unsent:
                _append_unsent(unsent)
            _S["carried"] = False                    # the rework was cut in turn: the first point stays, his words stay
            return True
        _S.update(rec={"at": now, "request": _q(rec.get("request"), 200), "said": str(rec.get("said") or "")[-SAID_CHARS:],
                       "last": _q(rec.get("last_sentence"), 200), "next": _q(rec.get("next_sentence"), 200), "why": why},
                  adds=[], unsents=[], turns=0, carried=False)
        if unsent:
            _append_unsent(unsent)
    return True


def note_for(user: str, now: float | None = None, resume: bool = False) -> tuple[str, str]:
    """(note, why) for THIS turn of his. The turn's words are his newest addition (a restarted turn's grown words replace
    it). note '' = nothing pending, or culled now (why says which). resume: the turn is the resume road's (a cut with no
    words of his, 14:10:17 12-17): her point goes on as it was, so the rework is culled (why 'resume')."""
    now = time.time() if now is None else now
    u = " ".join(str(user or "").split())
    with _LOCK:
        rec = _S["rec"]
        if not rec:
            return "", ""
        if resume:
            _S.update(rec=None, adds=[], unsents=[], turns=0, carried=False)
            return "", "resume"
        age = now - float(rec["at"])
        if not _S["carried"] and _S["turns"] == 0 and not _S["adds"] and age > START_S:
            _S.update(rec=None, adds=[], unsents=[], turns=0, carried=False)
            return "", "no_turn_in_time"
        if age > MAX_AGE_S or _S["turns"] >= MAX_TURNS:
            _S.update(rec=None, adds=[], unsents=[], turns=0, carried=False)
            return "", "aged_out"
        if u and _moot(u):
            _S.update(rec=None, adds=[], unsents=[], turns=0, carried=False)
            return "", "moot"
        adds = _S["adds"]
        if u:
            short = _q(u, ADD_CHARS)
            if adds and (u.startswith(adds[-1]["full"]) or adds[-1]["full"].startswith(u)):
                adds[-1] = {"full": u, "text": short}       # the same turn, grown (a speculative restart, coalesced words)
            elif not adds or adds[-1]["full"] != u:
                adds.append({"full": u, "text": short})
            del adds[:-MAX_ADDS]
        _S["carried"] = True
        rec = dict(rec)
        texts = [a["text"] for a in adds]
        unsents = list(_S["unsents"])
    return _note(rec, texts, unsents), "carried"


def _moot(u: str) -> bool:
    if MOOT.search(u):
        return True
    try:
        from .wake import stop_only
        from . import stop_by_name
        return bool(stop_only(u) or stop_by_name.closing_only(u))
    except Exception:  # noqa: BLE001
        return False


def _note(rec: dict, adds: list, unsents: list | None = None) -> str:
    parts = [" [Your interrupted reply]"]
    if rec.get("request"):
        parts.append(' You were answering: "%s".' % rec["request"])
    if rec.get("said"):
        parts.append(' What reached the User before the cut (its end): "%s".' % rec["said"])
    if rec.get("last"):
        parts.append(' You stopped after: "%s".' % rec["last"])
    if unsents:
        parts.append(" Collected unsent lines you held back when the User spoke on the mic: %s." % "; ".join(
            '%d) "%s"' % (i + 1, u) for i, u in enumerate(unsents)))
    if adds:
        parts.append(" While you spoke the User added, in order: %s." % "; ".join(
            '%d) "%s"' % (i + 1, a) for i, a in enumerate(adds)))
    # 12-23 (the foreman): the wording his Wall has run since 12-19. The 12-21 rewording ("one inline reply that weaves ...
    # without restarting or repeating") was never laid; on 36 replies of the brain (share TOOLS/REWORK-WORDING-AB-B30-20261223)
    # it gave no gain and repeated what had reached him a little more often (7 of 18 against 4 of 18). What ships = his Wall.
    parts.append(" Give one reply. Answer the User's additions first. Then close your interrupted point in one short line in your "
                 "own words, in the shape: and about <your point>: <one line>; if you want more, let me know. If the additions "
                 "already cover your point, leave the closing out.")
    return "".join(parts)


def turn_done(stopped: bool) -> str:
    """A turn of his has ended. '' or why the to-do was culled: 'done' (a reply that carried it ended unstopped). The turn
    that was cut (it carried nothing) counts for nothing."""
    with _LOCK:
        if not _S["rec"] or not _S["carried"]:
            return ""
        if not stopped:
            _S.update(rec=None, adds=[], unsents=[], turns=0, carried=False)
            return "done"
        _S["turns"] += 1
        return ""
