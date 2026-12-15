"""turn_lines: two short scripted lines of hers in a spoken turn, no brain call (build 26, his words of 2026-12-05).

(gg) THE READY LINE after the auth on a BARE wake. His words: "after her 'hang on' for auth, it gave me User mode, she
started listening, but felt like she should have said 'Okay. What's up?' once I was authed and she was Listening ...
Get the user input for the LLM if only Crissa was wake word. If request is already issued, she should not say what's up
but just come back like she did with the answer, she already got that hang on out."
  Said ONCE, only when ALL hold: the wake was her name alone (no request with it, no other mouth addressed); an auth
  wait happened (the ear's hear gate put the wake on guest rails: the User's ready voice was not yet his, and the
  identity gate is on); her short wake line ('Hey.' / 'Hang on.') has been said; the auth then GRANTS the User level
  (bau / allow / legacy: never Guest) within READY_WAIT_S of that line's end; no words of his reached her since the wake
  and he is not speaking; no turn of his is under way. Then 'Okay. What's up?' (talk file `ear.wake_ready`), with the
  same ack window the short line has (wake_answer.ACK: his words over it are his turn; it is never an answer to stop);
  the listening window counts from the END of the line. Switch EAR_BRIDGE_WAKE_READY_LINE (default 0: dark).

(hh) THE WORKING LINE in a tool call. His words: "She could come back if already in a tool call to say working on it ...
scripted 'working on it' or 'on it' or 'be right back with that.' randomly".
  In a SPOKEN turn at a User level (never typed, never a guest), when a tool call starts and she has said nothing in
  this turn (no lead-in said or in hand, no line of hers on the air) and nothing of her answer is in hand BEAT_S after
  the call started, she says ONE of the talk file's `reply.tool_working` lines at random, never the one she said last
  time, once per turn. Dropped, never queued, when he is speaking, her mouth is busy, the turn was cancelled, or her
  scripted work warning holds. Switch EAR_BRIDGE_TOOL_WORKING_LINE (default 0: dark); the beat EAR_BRIDGE_TOOL_WORKING_BEAT_S
  (2.5 s: the tool turns on his Wall 12-01..12-05 spoke within 2.42 s of the turn when a tool was fast or a lead-in came;
  the slow ones took 7.5 to 16 s). The player's working_filler ('One moment.' every 20 s) belongs to the player's own
  /v1/ask road (scripts/house-conductor.py), which a bridge turn never takes; on this road a scripted line is dropped
  whenever any line is on her mouth, so the two never sound together.

The bridge binds the speaking (configure); this module holds the rules, so they test without a port or a voice.
"""
from __future__ import annotations

import os
import random
import threading
import time

READY_ENV = "EAR_BRIDGE_WAKE_READY_LINE"
READY_WAIT_ENV = "EAR_BRIDGE_WAKE_READY_WAIT_S"
WORKING_ENV = "EAR_BRIDGE_TOOL_WORKING_LINE"
BEAT_ENV = "EAR_BRIDGE_TOOL_WORKING_BEAT_S"

READY_LINE = "Okay. What's up?"
WORKING_LINES = ("Working on it.", "On it.", "Be right back with that.")
READY_WAIT_S = 8.0          # the auth must grant within this of her short line's end
READY_QUIET_MAX_S = 1.5     # the ear busy (no words yet) after the grant: wait this long for quiet, else no line
BEAT_S = 2.5
USER_LEVELS = ("bau", "allow", "legacy")     # the User's levels; guest / soft / silent / deny are not

_ON = ("1", "true", "yes", "on")


def _flag(name: str, env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(name, "0")).strip().lower() in _ON


def ready_on(env=None) -> bool:
    return _flag(READY_ENV, env)


def working_on(env=None) -> bool:
    return _flag(WORKING_ENV, env)


def _dial(name: str, default: float, env=None) -> float:
    e = os.environ if env is None else env
    try:
        return max(0.0, float(e.get(name, default)))
    except (TypeError, ValueError):
        return float(default)


def beat_s(env=None) -> float:
    return _dial(BEAT_ENV, BEAT_S, env)


def ready_wait_s(env=None) -> float:
    return _dial(READY_WAIT_ENV, READY_WAIT_S, env)


def _lines(cfg, sec: str, key: str, default):
    try:
        got = [str(x).strip() for x in ((cfg or {}).get(sec) or {}).get(key) or [] if str(x).strip()]
    except (AttributeError, TypeError):
        got = []
    return tuple(got) or tuple(default)


def ready_line(cfg=None) -> str:
    """The talk file's ear.wake_ready (its first line), else 'Okay. What's up?'."""
    return _lines(cfg, "ear", "wake_ready", (READY_LINE,))[0]


def working_lines(cfg=None) -> tuple:
    """The talk file's reply.tool_working, else the three of his words."""
    return _lines(cfg, "reply", "tool_working", WORKING_LINES)


def user_level(level) -> bool:
    return str(level or "").strip().lower() in USER_LEVELS


_PICK_LOCK = threading.Lock()
_LAST = {"line": ""}


def pick(lines=WORKING_LINES, rng=None) -> str:
    """One working line at random, never the one said last time (kept in memory, by the process)."""
    r = rng or random
    with _PICK_LOCK:
        options = [x for x in lines if x != _LAST["line"]] or list(lines)
        line = r.choice(options)
        _LAST["line"] = line
        return line


def forget() -> None:
    with _PICK_LOCK:
        _LAST["line"] = ""


# ---- (gg) the ready line ----------------------------------------------------------------------------------------------

def ready_wanted(meta: dict, *, short: bool, addressed, gating: bool) -> str:
    """'' when the ready line may follow this wake, else why not (for the log)."""
    if not ready_on():
        return "off"
    if not short:
        return "no_short_line"
    if addressed:
        return "addressed"
    if meta.get("has_ask"):
        return "asked"
    if not gating:
        return "no_identity_gate"
    if not meta.get("guest_rails"):
        return "no_auth_wait"
    return ""


def ready_after_auth(*, granted, words, n0: int, hearing, busy, speak, log=lambda ev: None,
                     clock=time.time, sleep=time.sleep, wait_s: float | None = None, poll_s: float = 0.25,
                     line: str = READY_LINE) -> str:
    """After her short wake line has ended: wait for the auth to grant the User, then say the ready line once.

    granted() -> bool (the User's level now); words() -> the count of his heard turns (n0 = the count at the wake);
    hearing() -> the ear is in an utterance; busy() -> a turn of his is under way or a line of hers is on the air;
    speak(line) says it. Returns why it ended: 'said' | 'asked' | 'busy' | 'speaking' | 'not_granted'."""
    wait = ready_wait_s() if wait_s is None else float(wait_s)
    t0 = clock()
    why = "not_granted"
    while clock() - t0 <= wait:
        if words() != n0:
            why = "asked"
            break
        if busy():
            why = "busy"
            break
        ok = False
        try:
            ok = bool(granted())
        except Exception:  # noqa: BLE001 - presence unread: not granted yet
            ok = False
        if ok:
            why = ""
            break
        sleep(poll_s)
    if not why:
        t1 = clock()
        while hearing():                                   # the ear is busy: words may be coming
            if words() != n0:
                why = "asked"
                break
            if clock() - t1 > READY_QUIET_MAX_S:
                why = "speaking"
                break
            sleep(0.05)
    if not why and (words() != n0 or busy()):
        why = "asked" if words() != n0 else "busy"
    waited = round(clock() - t0, 2)
    if why:
        log({"event": "wake_ready_skipped", "why": why, "waited_s": waited})
        return why
    log({"event": "wake_ready_line", "line": line, "waited_s": waited})
    speak(line)
    return "said"


# ---- (hh) the working line --------------------------------------------------------------------------------------------

class WorkTurn:
    """One spoken turn: has she said anything, is her answer in hand, has the working line gone out."""

    def __init__(self, token, *, eligible: bool, ctx=None, clock=time.time) -> None:
        self.token, self.eligible, self.ctx, self.clock = token, bool(eligible), ctx, clock
        self._lock = threading.Lock()
        self.said = False        # a line of hers went on the air in this turn
        self.kicked = False      # her first clause (lead-in or answer) is in hand
        self.tool_at = None
        self.fired = False
        self.ended = False

    def note_line(self) -> None:
        with self._lock:
            self.said = True

    def note_clause(self) -> None:
        with self._lock:
            self.kicked = True

    def end(self) -> None:
        with self._lock:
            self.ended = True

    def tool(self) -> bool:
        """A tool call started. True the first time in an eligible turn with nothing of hers said or in hand."""
        with self._lock:
            if not self.eligible or self.ended or self.tool_at is not None:
                return False
            self.tool_at = self.clock()
            return not (self.said or self.kicked)

    def why_not(self) -> str:
        with self._lock:
            if self.ended:
                return "turn_ended"
            if self.fired:
                return "once"
            if self.said:
                return "she_spoke"
            if self.kicked:
                return "answer_in_hand"
            return ""

    def take(self) -> bool:
        with self._lock:
            if self.fired or self.ended or self.said or self.kicked:
                return False
            self.fired = True
            return True


_DEPS: dict = {"speak": None, "hearing": lambda: False, "busy": lambda: False, "cancelled": lambda tok: False,
               "blocked": lambda: False, "log": lambda ev: None, "lines": lambda: WORKING_LINES,
               "sleep": time.sleep, "spawn": True}
TURN: WorkTurn | None = None


def configure(**deps) -> None:
    """The bridge binds speak(line, token, ctx), hearing(), busy() (a line on her mouth), cancelled(token), blocked()
    (her scripted work warning holds), log(ev), lines() (the talk file's list)."""
    _DEPS.update({k: v for k, v in deps.items() if v is not None or k == "speak"})


def turn_start(token, *, spoken: bool, level, ctx=None) -> WorkTurn:
    """dispatch: a new turn. Eligible for the working line only when the switch is on, the turn is spoken and his."""
    global TURN
    if TURN is not None:
        TURN.end()
    TURN = WorkTurn(token, eligible=bool(working_on() and spoken and user_level(level)), ctx=ctx)
    return TURN


def turn_end() -> None:
    global TURN
    t, TURN = TURN, None
    if t is not None:
        t.end()


def line_on() -> None:
    """speak_blocking: a line of hers went on the air."""
    t = TURN
    if t is not None:
        t.note_line()


def clause_kicked() -> None:
    """dispatch's _kick_clause: her first clause is in hand (a lead-in, or the answer after the tool)."""
    t = TURN
    if t is not None:
        t.note_clause()


def quiet() -> None:
    """(CRISSA_JOB_AT_SCREEN) this turn is a document job done at the screen: no working line, not now and not later (a
    waiter already running finds the line taken and says nothing)."""
    t = TURN
    if t is not None:
        with t._lock:
            t.fired = True


def tool(name: str = "") -> None:
    """A tool call started streaming in (the bridge's first-call hook)."""
    t = TURN
    if t is None or not t.tool():
        return
    if _DEPS.get("spawn", True):
        threading.Thread(target=_waiter, args=(t, name), name="working-line", daemon=True).start()
    else:
        _waiter(t, name)


def _waiter(t: WorkTurn, name: str = "") -> str:
    d = _DEPS
    log = d["log"]
    end = (t.tool_at or t.clock()) + beat_s()
    while t.clock() < end:
        if t.why_not() or d["cancelled"](t.token):
            break
        d["sleep"](0.05)
    why = t.why_not() or ("cancelled" if d["cancelled"](t.token) else "")
    if not why:
        if d["hearing"]():
            why = "he_speaks"
        elif d["busy"]():
            why = "mouth_busy"
        elif d["blocked"]():
            why = "work_warning"
    if not why and not t.take():
        why = t.why_not() or "taken"
    if why:
        log({"event": "tool_working_skipped", "why": why, "tool": name})
        return why
    line = pick(d["lines"]())
    log({"event": "tool_working_line", "line": line, "tool": name, "beat_s": beat_s()})
    if d["speak"] is not None:
        d["speak"](line, t.token, t.ctx)
    return "said"
