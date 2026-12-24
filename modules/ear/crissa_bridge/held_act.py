"""WORDS SAID OVER A READING, JUDGED TO THE AGENT, ARE ACTED ON AT THE NEXT SENTENCE END (build 30, his words 12-16 16:1x:
'doesnt the sentence get through for her to me eval? that was design.').

THE FAULT (his Wall 12-16 16:02, a reading whose first piece ran 83 s): 'That's good.' was heard over the reading and judged TO the
agent (heard_over_to_her), then nothing: the held road waited at most 30 s for the reply to end, then handed the words to the
alone road, which marked them used and found the reading still on the air, so they were dropped without a line in the log. A
reading's next pieces are said from its text, with no turn of the model, so the words never rode a turn either.

THE ROAD NOW (EAR_BRIDGE_HELD_ACT, default 1; 0 = the road as merged 12-15):
  - during a READING (a long answer read piece by piece, a reading turn, a go-on), a TO verdict is acted on at the NEXT SENTENCE
    END of the line on the air: the line is stopped there (the place is estimated from the line's start on the air and the
    reading's own pace; at most MAX_WAIT_S, else she stops where she is and goes on later from that sentence's top);
  - his words go to the model as his turn, with a note (turn_note): what he said over the reading, to be answered in a few words;
  - an acknowledgement ('That's good.', 'Thanks', 'Correct') = a short answer in the agent's own words, then the reading goes on by
    itself from the next sentence (the existing go-on road: from the stored text, no model call);
  - anything else (a question, an instruction, a remark) = answered, then the agent offers to go on; nothing resumes by itself;
  - outside a reading the words still ride her next turn (prefix) or go alone once her reply has ended; they are never dropped
    while she is still speaking (the 30 s cap is gone; WAIT_MAX_S bounds the wait).
Her name and a stop word stay on the instant road (the ear's cut), never this one.
"""
from __future__ import annotations

import os
import re
import threading
import time

SWITCH = "EAR_BRIDGE_HELD_ACT"
MAX_WAIT_S = float(os.environ.get("EAR_BRIDGE_HELD_ACT_MAX_WAIT_S", "10") or 10)    # never wait longer for a sentence end
TAIL_S = float(os.environ.get("EAR_BRIDGE_HELD_ACT_TAIL_S", "0.3") or 0.3)          # the last word's sound after its mark
LATE_S = 0.4                 # a sentence end estimated this recently passed is the one she has just said
LEAD_S = 1.5                 # a line's sound starts this long after it is handed to the voice (when the gate names no air_at)
CPS = float(os.environ.get("EAR_BRIDGE_SPEAK_CPS", "14") or 14)                       # her speaking rate, characters a second
CPS_MIN, CPS_MAX = 6.0, 24.0
PACE_MIN_CHARS = 120         # a finished line this long or longer teaches the pace
WAIT_MAX_S = float(os.environ.get("EAR_BRIDGE_HELD_WAIT_MAX_S", "900") or 900)       # outside a reading: the longest wait
MAX_ACK_WORDS = 6
_ACK_WORDS = frozenset((
    "yes", "yeah", "yep", "yup", "ok", "okay", "right", "correct", "good", "great", "nice", "lovely", "beautiful", "perfect",
    "excellent", "wonderful", "awesome", "cool", "fine", "sure", "thanks", "thank", "you", "that's", "thats", "that", "is",
    "it's", "its", "so", "very", "really", "mhm", "mm", "hmm", "uh", "huh", "wow", "got", "it", "alright", "all", "indeed",
    "exactly", "true", "agreed", "fair", "enough", "well", "done", "oh", "ah"))
_CONTENT_ACK = frozenset(("yes", "yeah", "yep", "yup", "ok", "okay", "right", "correct", "good", "great", "nice", "lovely",
                          "beautiful", "perfect", "excellent", "wonderful", "awesome", "cool", "fine", "sure", "thanks",
                          "thank", "mhm", "wow", "alright", "indeed", "exactly", "true", "agreed", "done"))
_SENT_END = re.compile(r"[.!?…]+[\"')\]]*(?=\s|$)")
_ABBR = {"dr", "mr", "mrs", "ms", "prof", "st", "vs", "mt", "no", "jr", "sr"}

_LOCK = threading.Lock()
_STATE: dict = {"busy": False, "piece": "", "upto": None, "at": 0.0}
_READING: dict = {"n": 0, "token": None, "meta": None, "level": ""}


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(SWITCH, "1")).strip().lower() not in ("0", "off", "false", "no", "")


# -- what kind of words -----------------------------------------------------------------------------------------------------
def words(text: str) -> list:
    return [w for w in re.sub(r"[^\w'\s]", " ", str(text or "").lower().replace("’", "'")).split() if w]


def kind(text: str) -> str:
    """'ack' = praise, thanks or agreement only ('That's good.', 'Correct.', 'Thank you.'): a few words in answer and the reading
    goes on; 'say' = anything else (a question, an instruction, a remark): answered, then an offer to go on."""
    t = str(text or "")
    w = words(t)
    if not w or "?" in t or len(w) > MAX_ACK_WORDS:
        return "say"
    if all(x in _ACK_WORDS for x in w) and any(x in _CONTENT_ACK for x in w):
        return "ack"
    return "say"


# -- where the next sentence end falls ----------------------------------------------------------------------------------------
def sentence_ends(text: str) -> list:
    """Offsets just after each sentence end of `text` (an abbreviation and a mark before a lower-case word are not one); the
    line's own end is always one (a reading's pieces end at a sentence end)."""
    t = str(text or "")
    out = []
    for m in _SENT_END.finditer(t):
        e = m.end()
        head = t[:m.start()].split()
        last = head[-1].lower().strip("\"'(") if head else ""
        if m.group(0).startswith(".") and (last in _ABBR or (len(last) == 1 and last.isalpha())):
            continue
        nxt = t[e:].lstrip()[:1]
        if nxt and nxt.islower():
            continue
        out.append(e)
    n = len(t.rstrip())
    if n and (not out or out[-1] < n):
        out.append(n)
    return out


def pace(rows, since: float, now: float | None = None, default: float | None = None) -> float:
    """Her speaking rate in this answer, characters a second: the newest finished line of PACE_MIN_CHARS or more said since
    `since` (its length over its time on the air less the voice's lead); else the dial. Bounded to CPS_MIN..CPS_MAX."""
    d = CPS if default is None else float(default)
    for r in reversed(list(rows or [])):
        try:
            s, e = float(r.get("start") or 0), r.get("end")
        except (TypeError, ValueError):
            continue
        if e is None or s < since:
            continue
        n = len(str(r.get("text") or ""))
        dur = float(e) - s - (0.0 if r.get("air") else LEAD_S)
        if n >= PACE_MIN_CHARS and dur > 1.0:
            return max(CPS_MIN, min(CPS_MAX, n / dur))
    return max(CPS_MIN, min(CPS_MAX, d))


def plan(piece: str, air_at: float, now: float, cps: float, *, max_wait: float | None = None) -> dict:
    """When to stop the line `piece` (on the air from `air_at` at `cps` characters a second) so it ends on a sentence end:
    {"at": time, "upto": characters said by then, "why": "sentence_end" | "line_end" | "cap"}. With no sentence end within
    max_wait, she stops at the cap and `upto` is the start of the sentence she is in (she goes on from its top)."""
    mw = MAX_WAIT_S if max_wait is None else float(max_wait)
    cps = max(CPS_MIN, min(CPS_MAX, float(cps or CPS)))
    ends = sentence_ends(piece)
    n = len(str(piece or "").rstrip())
    for e in ends:
        t_e = float(air_at) + e / cps
        if t_e < now - LATE_S:
            continue
        if t_e - now <= mw:
            return {"at": max(now, t_e + TAIL_S), "upto": e, "why": "line_end" if e >= n else "sentence_end"}
        break
    t = now + mw
    said = (t - float(air_at)) * cps
    top = max([e for e in ends if e <= said] or [0])
    return {"at": t, "upto": top, "why": "cap"}


# -- the line on the air -------------------------------------------------------------------------------------------------------
def line_on_air(rows, gates=()) -> dict | None:
    """The line she is saying now: the newest open row of the say log (text, start) with its true start on the air when a gate
    file names it (air_at, same words). None when no line is open."""
    open_rows = [r for r in (rows or []) if r.get("end") is None and str(r.get("text") or "").strip()]
    if not open_rows:
        return None
    r = open_rows[-1]
    text = str(r.get("text") or "")
    start = float(r.get("start") or 0.0)
    air = None
    for g in gates or ():
        try:
            if not isinstance(g, dict) or not g.get("speaking") or not g.get("air_at"):
                continue
            lr = str(g.get("last_reply") or "").strip()
            if lr and (text.strip().startswith(lr[:60]) or lr.startswith(text.strip()[:60])):
                air = float(g["air_at"])
                break
        except (TypeError, ValueError):
            continue
    return {"text": text, "start": start, "air_at": air if air is not None else start + LEAD_S, "air": air is not None}


# -- the reading in hand (set by the bridge's dispatch) -----------------------------------------------------------------------
def reading_begin(token, meta: dict, level: str) -> None:
    """A reading turn is being answered (an ask to read, a go-on): its turn, to go on with after an acknowledgement."""
    with _LOCK:
        _READING.update(token=token, meta={k: v for k, v in (meta or {}).items()
                                           if k not in ("barge_resume", "resume_level", "held_act", "held_act_then",
                                                        "held_act_resumed")},
                        level=str(level or ""))


def reading_end(token=None) -> None:
    """Clear the active reading turn (at turn end, or when a non-reading turn starts on the same token)."""
    with _LOCK:
        if token is None or _READING.get("token") == token:
            _READING.update(token=None, meta=None, level="")


def reader_on(delta: int) -> None:
    """A long answer read piece by piece started (+1) or ended (-1)."""
    with _LOCK:
        _READING["n"] = max(0, int(_READING["n"]) + int(delta))


def reading_now(token) -> bool:
    with _LOCK:
        return int(_READING["n"]) > 0 or (_READING.get("token") is not None and _READING.get("token") == token)


def reading_turn(token) -> bool:
    """True only for an explicit reading turn (reading_begin), NOT a normal multi-piece streamed answer (reader_on)."""
    with _LOCK:
        return _READING.get("token") is not None and _READING.get("token") == token


def resume_meta() -> dict | None:
    """The meta of the go-on after an acknowledgement: the reading turn's own meta at its level, said by the go-on road."""
    with _LOCK:
        m = _READING.get("meta")
        if m is None:
            return None
        return {**dict(m), "barge_resume": True, "resume_level": _READING.get("level") or "", "held_act_resumed": True}


# -- one act at a time; what the stopped line had said ------------------------------------------------------------------------
def claim(now: float | None = None) -> bool:
    with _LOCK:
        if _STATE["busy"]:
            return False
        _STATE.update(busy=True, at=time.time() if now is None else float(now), piece="", upto=None)
        return True


def release() -> None:
    with _LOCK:
        _STATE["busy"] = False


def stopped_at(piece: str, upto: int) -> None:
    """The act stopped `piece` after `upto` characters (a sentence end): the reader keeps exactly that for the go-on."""
    with _LOCK:
        _STATE.update(piece=str(piece or ""), upto=int(upto), at=time.time())


def aired_override(piece: str, now: float | None = None):
    """What the reader keeps of `piece` when the act stopped it: the text to the planned sentence end, once; None = not this
    act's stop (the reader's own estimate)."""
    now = time.time() if now is None else float(now)
    with _LOCK:
        p, u = _STATE.get("piece") or "", _STATE.get("upto")
        if u is None or not p or now - float(_STATE.get("at") or 0) > 30:
            return None
        if str(piece or "").strip() != p.strip():
            return None
        _STATE.update(piece="", upto=None)
        return p[:int(u)].strip()


# -- the note for the turn ------------------------------------------------------------------------------------------------------
NOTE_ACK = (" While you were reading aloud he said: \"%s\". You stopped at the end of a sentence to take it. Reply in a few "
            "words of your own: a short thanks or acknowledgement, and nothing more. The reading carries on by itself right "
            "after your reply, from the next sentence.")
NOTE_SAY = (" While you were reading aloud he said: \"%s\". You stopped at the end of a sentence to take it. Answer what he "
            "said: a question gets its answer, a request gets done or a short plan, a remark gets a short reply. Then ask in "
            "a few words whether to go on with the reading from where you stopped.")
RESUME_NOTE = (" You stopped to take what he said and answered it. Now go on reading from where you stopped, from the start "
               "of the sentence after the last one you said.")


def turn_note(k: str, text: str) -> str:
    t = " ".join(str(text or "").split())[:300].replace('"', "'")
    return (NOTE_ACK if k == "ack" else NOTE_SAY) % t


def reset() -> None:
    with _LOCK:
        _STATE.update(busy=False, piece="", upto=None, at=0.0)
        _READING.update(n=0, token=None, meta=None, level="")
