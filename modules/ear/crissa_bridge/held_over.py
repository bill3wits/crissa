"""WHAT HE SAID OVER HER, THAT TOOK NO TURN (12-15, his words: 'my answers were not logged if I talked over her. Should not they show
up in logs no matter who is speaking or whether I interrupt her successfully?').

The ear's open rule is unchanged: an utterance over her line that never opened is a held_no_open row in the ear's drop log. Here the
ear tells the bridge its words (phase heard_over of /v1/barge) and this module keeps them, for VISIBILITY ONLY:
  (a) the Wall's log shows each as his line, quiet, marked as heard while she was speaking and not taken as a turn
      (CRISSA_HELD_LOG_LINE, default 1; read by face-shell-server's chat feed through GET /v1/heard_over);
  (b) her next turn of the same session carries one short line, 'While you were speaking he said: ...', the newest three at most,
      each once (EAR_BRIDGE_HELD_CONTEXT, default 1); all dropped at the session's end.
Never a dispatch, never an interrupt, never outside an open session, never while Office mode holds a document open (the Q2 rule:
no text of such a span in the logs), and her own echo is dropped by a text match against the lines she has just spoken."""
from __future__ import annotations

import os
import threading
import time

LOG_SWITCH = "CRISSA_HELD_LOG_LINE"            # 2a printed in the Wall's log (default 1)
EVAL_SWITCH = "EAR_BRIDGE_HELD_EVAL"           # 2b judged by the side-talk road; to her = a short acknowledgement (default 1)
PAUSE_SWITCH = "EAR_BRIDGE_HELD_PAUSE"         # 2c long talk over her pauses her line (DEFAULT 0 until benched and tried)
PAUSE_MIN_S = float(os.environ.get("EAR_BRIDGE_HELD_PAUSE_MIN_S", "2.5") or 2.5)      # held speech this long, never a one-word look
PAUSE_QUIET_S = float(os.environ.get("EAR_BRIDGE_HELD_PAUSE_QUIET_S", "2.0") or 2.0)  # quiet that ends it
PAUSE_MAX_S = float(os.environ.get("EAR_BRIDGE_HELD_PAUSE_MAX_S", "12") or 12)        # the longest pause, then she goes on
KEEP = 24
# THE LOG'S LABELS FOR THIS (one place): his line's mark, and the agent's quiet verdict note. The agent's NAME is the roll's own
# (the key below is the roll's key for her lines; the log prints the avatar's name for it), never a typed name.
HEARD_MARK = "(heard over the reply, not taken as a turn) "
NOT_TO_ME = "(not to me)"
HER_KEY = "crissa"
# 2c: the one polite line a paused line may speak when the talk was judged not to her (a TV, other people). A wording constant:
# said as it stands, no prompt, and no pronoun for the agent in it.
ASK_LINE = "Could that be turned down a little? I'll pick up where I was."
ASK_AGAIN_S = float(os.environ.get("EAR_BRIDGE_HELD_ASK_AGAIN_S", "300") or 300)
MAX_CONTEXT = 3
HER_RECENT_S = 8.0          # she was speaking (or had just stopped) this recently
ECHO_AT = 0.85              # near-identical to a line she spoke ...
ECHO_MIN_WORDS = 5          # ... and long enough that a short answer repeating her words is never taken for her echo
ALONE_S = 2.0               # her reply ended and he says nothing more: the held words go alone as his turn
ASK_MAX_TOKENS = 6
ASK_TIMEOUT_S = float(os.environ.get("EAR_BRIDGE_HELD_ASK_TIMEOUT_S", "5") or 5)
# one plain sentence for the brain's instruction when the words ride the next turn (a real-brain bench decides if it is needed)
ACK_HINT = " He answered while you were speaking; take his answer first in a few words, then go on."
MIN_CHARS = 2
SHOW_S = 600.0
_LOCK = threading.Lock()
_ROWS: list = []


def _on(name: str, env=None, default: str = "1") -> bool:
    e = os.environ if env is None else env
    return str(e.get(name, default)).strip().lower() not in ("0", "off", "false", "no", "")


def log_on(env=None) -> bool:
    return _on(LOG_SWITCH, env)


def eval_on(env=None) -> bool:
    return _on(EVAL_SWITCH, env)


def pause_on(env=None) -> bool:
    return _on(PAUSE_SWITCH, env, "0")


def her_lines(say_rows, now: float) -> list:
    """The lines she is speaking or spoke within HER_RECENT_S (own_voice.SayLog rows)."""
    out = []
    for r in say_rows or []:
        end = r.get("end")
        if end is None or float(end) >= now - HER_RECENT_S:
            if float(r.get("start") or 0) <= now + 0.5:
                out.append(str(r.get("text") or ""))
    return out


def is_echo(text: str, lines: list, match, ear_says_echo: bool = False) -> bool:
    """Her own voice heard back. Dropped when the ear's own evidence says echo (the speaker check / canceller flag the ear sends),
    or when the look is LONG (ECHO_MIN_WORDS or more) and near-identical to a line she spoke. A short answer that shares words
    with her question ('Yes, got it.' after 'Have you got it?') is kept. UNCATCHABLE: a short echo of her words with no ear
    evidence is kept, and left to the judge."""
    if ear_says_echo:
        return True
    if len(text.split()) < ECHO_MIN_WORDS:
        return False
    return any(match(text, ln) >= ECHO_AT for ln in lines if ln)


def is_noise(text: str) -> bool:
    """A look that is not words in the ear's language: nothing, or mostly letters outside the Latin range. Measured on his Wall
    12-10 to 12-15: about half of the ear's held looks were such scraps (her own voice heard back and mis-read). They are
    dropped before the log and before the judge."""
    latin = sum(1 for ch in text if ch.isascii() and ch.isalpha())
    other = sum(1 for ch in text if (not ch.isascii()) and ch.isalpha())
    return latin < 2 or other >= latin


def note(text: str, *, session_open: bool, office_active: bool, say_rows, match, now: float | None = None, env=None,
         ear_says_echo: bool = False):
    """Keep one held utterance. Returns the row, or None with nothing kept."""
    now = time.time() if now is None else float(now)
    text = " ".join(str(text or "").split())[:200]
    if len(text) < MIN_CHARS or not (log_on(env) or eval_on(env)):
        return None
    if not session_open or office_active:
        return None
    lines = her_lines(say_rows, now)
    if not lines:
        return None                         # she was not speaking: not a thing "said over her"
    if is_noise(text) or is_echo(text, lines, match, ear_says_echo):
        return None
    with _LOCK:
        if any(r["text"] == text and now - r["ts"] < 6.0 for r in _ROWS):
            return None
        row = {"text": text, "ts": now, "used": False, "to_her": None}
        _ROWS.append(row)
        del _ROWS[:-KEEP]
        return dict(row)


def log_rows(now: float | None = None, env=None) -> list:
    """Rows for the Wall's log: every held look as his line (quiet, marked); once judged not to her, the agent's quiet note
    beside it. Each keeps its own ts, so the roll shows each once. Nothing is spoken."""
    if not log_on(env):
        return []
    now = time.time() if now is None else float(now)
    out = []
    with _LOCK:
        for r in _ROWS:
            if now - r["ts"] >= SHOW_S:
                continue
            out.append({"who": "you", "text": HEARD_MARK + r["text"], "ts": r["ts"], "note": True, "log_user": True,
                        "kind": "heard_over"})
            if r["to_her"] is False:
                out.append({"who": HER_KEY, "text": NOT_TO_ME, "ts": r["ts"] + 0.001, "note": True, "kind": "heard_over"})
    return out


ASK_SYSTEM = ("You are speaking aloud to a person. Your microphone heard some words while you were speaking. Decide who the "
              "words were for. Answer TO when they are a reply or reaction to what you are saying or asking: an answer, a "
              "confirmation (yes, correct, got it), a correction, or a request to you. Answer NOT when they are talk with "
              "someone else or about something else in the room (a question about a pet or a chore, a remark to another person), "
              "or your own words coming back. Words that only share a word with your list are not a reply. Answer UNSURE when "
              "you cannot tell. Reply with exactly one word: TO, NOT or UNSURE.")


def ask_messages(text: str, lines: list) -> list:
    said = [str(x).strip()[-300:] for x in (lines or []) if str(x).strip()][-2:]
    ctx = []
    if said:
        ctx.append("The line you were speaking: \"%s\"." % said[-1])
    if len(said) > 1:
        ctx.append("The line before it: \"%s\"." % said[0])
    ctx.append("Words heard while you spoke: \"%s\"." % " ".join(str(text or "").split())[:200])
    return [{"role": "system", "content": ASK_SYSTEM}, {"role": "user", "content": " ".join(ctx)}]


def parse_ask(reply) -> str:
    """TO | NOT | UNSURE (no answer, a timeout or anything else is UNSURE)."""
    w = (str(reply or "").strip().upper().replace(".", " ").split() or [""])[0]
    return w if w in ("TO", "NOT") else "UNSURE"


def judge(text: str, verdict: str) -> None:
    """The held road's own verdict: TO = a reply to her; NOT = talk elsewhere; UNSURE (or anything else) = neither: shown as
    heard, no note, no acknowledgement. Never cuts anything."""
    v = str(verdict or "").upper()
    with _LOCK:
        for r in _ROWS:
            if r["text"] == text and r["to_her"] is None and not r.get("judged"):
                r["judged"] = True
                r["to_her"] = True if v == "TO" else (False if v == "NOT" else None)


def prefix_user(user_text: str, env=None) -> str:
    """The turn that follows carries his held words where she attends: in his voice, in time order, in front of his next words
    ('(said while you were speaking: "Correct.") Next word, please.'). Only words judged TO her, newest three, each once."""
    if not eval_on(env):
        return user_text
    with _LOCK:
        fresh = [r for r in _ROWS if not r["used"] and r["to_her"] is True]
        pick = fresh[-MAX_CONTEXT:]
        for r in fresh:
            r["used"] = True
    if not pick:
        return user_text
    return '(said while you were speaking: %s.%s) %s' % ("; ".join('"%s"' % r["text"] for r in pick), ACK_HINT, user_text)


def take_alone(text: str) -> str:
    """The held words go alone as his turn (her reply ended, he said nothing more): the plain words, once. '' = already given."""
    with _LOCK:
        for r in _ROWS:
            if r["text"] == text and not r["used"] and r["to_her"] is True:
                r["used"] = True
                return text
    return ""


def take_fresh() -> list:
    """(build 30, held_act) every held look judged TO her and not yet given, oldest first, marked given: the act at a reading's
    sentence end answers them all as one turn."""
    with _LOCK:
        fresh = [r for r in _ROWS if not r["used"] and r["to_her"] is True]
        for r in fresh:
            r["used"] = True
    return [r["text"] for r in fresh]


def followup_pending(text: str) -> bool:
    with _LOCK:
        return any(r["text"] == text and not r["used"] and r["to_her"] is True for r in _ROWS)


def pause_plan(held_s: float, words: int, *, session_open: bool, office_active: bool, line_key, state: dict, env=None) -> bool:
    """2c: pause her line for talk that is not hers? Bounds: switch on, open session, no Office document, held speech of
    PAUSE_MIN_S or more and two words or more, one pause per line (state['done'] holds the line keys; a new speaking by him
    after a resume is a new key)."""
    if not pause_on(env) or not session_open or office_active or not line_key:
        return False
    if held_s < PAUSE_MIN_S or words < 2:
        return False
    if line_key in state.setdefault("done", set()):
        return False
    state["done"].add(line_key)
    return True


def ask_plan(verdict_to_her, paused: bool, words: int, state: dict, now: float | None = None) -> bool:
    """May the paused line ask for the noise to be turned down? Only when paused for talk judged NOT to her, not for a
    one-word look, once per session, again only after ASK_AGAIN_S (the noise stopped and started again)."""
    now = time.time() if now is None else float(now)
    if verdict_to_her is not False or not paused or words < 2:
        return False
    last = state.get("asked_at")
    if last is not None and now - float(last) < ASK_AGAIN_S:
        return False
    state["asked_at"] = now
    return True


def resume_wait(paused_s: float) -> float:
    """How long to wait for quiet before she goes on: PAUSE_QUIET_S, but never past PAUSE_MAX_S in all."""
    return max(0.0, min(PAUSE_QUIET_S, PAUSE_MAX_S - float(paused_s)))


def clear() -> None:
    with _LOCK:
        _ROWS.clear()
    PAUSE_STATE.clear()                     # one ask per session


PAUSE_STATE: dict = {}
