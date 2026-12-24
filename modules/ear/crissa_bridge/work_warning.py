"""work_warning: he speaks while she is WORKING - she looks up, warns that answering pauses the work, and asks (2026-11-29).

His words (11-29): "We can always bail out to working loop after scripted warning clips. Get a few of those. That is the
one i suggested we run if the user speaks to her when she is stalling, she looks up and explains we will interupt other
work if she pauses it do I want to pause that work? Yes = priority barge to speech priority and/or fallback to tiles as
last resort." Earlier: "It gets you to down working and if user speaks then the scripted warning of stopping work if it
is important."

WORKING (the only case this changes; the bridge's other cases are today's, see ear_bridge's main loop):
  a turn of hers is in flight (dispatch busy, its cancel token current), a tool ROUND of it is running (any tool; a
  later round of the same answer too), her lead-in has been SPOKEN, no line of hers is on the air and none is since the
  round began her answer, and his words began after her last line ended. Her name, one of her cut words, a bare stop
  ("Stop." / "Wait.") or a listener's word ("yeah", "mm") never start it: those keep today's path.

When he speaks then (once per in-flight turn; a second speech during the same work is today's):
  1. his words are HELD (not sent, not side talk);
  2. she comes UP (tool_work.lift; the player may play a look-up film);
  3. she says ONE warning line from POOL, picked at random, never the one said last; it is said through speak_blocking
     like any line of hers (the say log, her_words, the mouth's gate), so its "one moment" / "stop" / "pause" are HER
     words to her own ear and to the ear's cut rule;
  4. she listens up to EAR_BRIDGE_WORK_WARNING_WAIT_S (7) for his answer (heard from the moment the line starts):
       YES (answer_of: YES_WORDS) = the in-flight turn is cancelled the way a cut-in cancels it (abort_mouth), its
           request is carried for the next turn (todo_carry.CARRY.paused, with EAR_BRIDGE_CARRY_TODO=1), and his held
           words go to her brain as the new turn;
       NO (NO_WORDS) or silence = she goes DOWN again (tool_work.redown, unless her answer is already waiting), the work
           goes on untouched, his held words are logged and dropped;
       anything else = not an answer: logged, and she keeps listening until the wait ends;
  5. the work is NOT paused or slowed while she warns and listens (her brain and its tools run on); a line of the
     answer that is ready meanwhile waits behind the warning (wait_behind, at speak_blocking's door) and plays after.

Default OFF in code: EAR_BRIDGE_WORK_WARNING=1 arms it (off = no state read, no thread, the main loop's today).
The pool can be replaced without code: EAR_BRIDGE_WORK_WARNING_LINES = lines separated by "|".
"""
from __future__ import annotations

import os
import random
import re
import threading
import time

SWITCH = "EAR_BRIDGE_WORK_WARNING"
WAIT_ENV = "EAR_BRIDGE_WORK_WARNING_WAIT_S"
LINES_ENV = "EAR_BRIDGE_WORK_WARNING_LINES"

# the owner edits the wording (his brief 11-29: "Get a few of those")
POOL = (
    "I'm in the middle of that work. If I answer now, I have to pause it. Do you want me to pause it?",
    "One moment. I'm still working on your last request. Answering now means pausing that. Should I pause it?",
    "I can stop and answer, but that pauses what I'm doing. Do you want me to pause it?",
)

# HIS ANSWER, in one place. NO is read first: "don't pause it", "no, keep going" are a no.
YES_WORDS = (
    "yes", "yeah", "yep", "yup", "yes please", "please", "go ahead", "pause it", "pause that", "pause", "stop it",
    "stop that", "stop", "do it", "answer me", "answer now", "sure", "okay", "ok", "go for it", "of course",
)
NO_WORDS = (
    "no", "nope", "nah", "keep going", "keep working", "never mind", "nevermind", "carry on", "finish it",
    "finish that", "finish", "continue", "don't", "do not", "dont", "not now", "no thanks", "it can wait",
)
# a listener's word never starts a warning (the main loop's session_skip_short list)
LISTENER_WORDS = frozenset((
    "yeah", "yes", "yep", "yup", "uh", "um", "uhhuh", "ok", "okay", "mm", "mmm", "hmm", "mmhmm", "mhm", "mhmm", "right",
    "sure", "k", "kay",
))


def on(env=None) -> bool:
    env = os.environ if env is None else env
    return str(env.get(SWITCH, "0")).strip().lower() in ("1", "true", "yes", "on")


def wait_s() -> float:
    try:
        return max(0.5, float(os.environ.get(WAIT_ENV, "7") or 7))
    except (TypeError, ValueError):
        return 7.0


def pool() -> tuple[str, ...]:
    raw = os.environ.get(LINES_ENV, "")
    got = tuple(x.strip() for x in raw.split("|") if x.strip()) if raw.strip() else ()
    return got or POOL


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z']+", str(text or "").lower().replace("’", "'"))


def _padded(text: str) -> str:
    return " %s " % " ".join(w.replace("'", "") if w in ("don't", "dont") else w for w in _words(text))


def _has(padded: str, phrase: str) -> bool:
    return (" %s " % " ".join(w.replace("'", "") for w in _words(phrase))) in padded


def answer_of(text: str) -> str:
    """'yes' | 'no' | '' (not an answer)."""
    p = _padded(text)
    if p.strip() == "":
        return ""
    if any(_has(p, w) for w in NO_WORDS):
        return "no"
    if any(_has(p, w) for w in YES_WORDS):
        return "yes"
    return ""


def listener_word(text: str) -> bool:
    t = str(text or "").lower().strip().rstrip(".!?,…").replace("-", "").replace(" ", "")
    return len(str(text or "")) < 16 and t in LISTENER_WORDS


_PICK = {"last": None}
_PICK_LOCK = threading.Lock()


def pick(rng=random) -> str:
    """One line of the pool at random, never the one said last (across turns)."""
    lines = pool()
    with _PICK_LOCK:
        choices = [x for x in lines if x != _PICK["last"]] or list(lines)
        line = rng.choice(choices)
        _PICK["last"] = line
    return line


# the kinds of line speak_blocking reports (tool_work's names: only LINE can be her answer)
LINE, CALLOUT, WARNING = "line", "callout", "warning"


class Desk:
    """Her turn in flight as the warning sees it, and the one warning it may hold."""

    def __init__(self, clock=time.time) -> None:
        self.clock = clock
        self._lock = threading.Lock()
        self._reset(None)
        self.gate = threading.Event()          # set = open: her lines go to her voice as today
        self.gate.set()

    def _reset(self, token) -> None:
        self.token = token
        self.active = token is not None
        self.asked = ""
        self.voice = None
        self.lead = ""
        self.rounds = 0
        self.round_open = False
        self.kicked = False
        self.said = False
        self.on_air = 0
        self.fired = False
        self.phase = ""                        # "" | "warning" (her line) | "listening"
        self.line_end = 0.0
        self.line_text = ""
        self.verdict = ""
        self.waiting = 0                       # her answer's lines waiting behind the warning
        self.answer_waited = False
        self.started = self.clock() if token is not None else 0.0     # b30 12-23: when the turn began (the priority row's gap_s)
        self.collector = None                  # b30 12-23 (priority_line, mode 1): takes his words in the listening wait
        self.names: tuple = ()                 # b30 12-23 (speech_wins_work): the open round's call names
        self.fill = False                      # b30 12-23 (speech_wins_work): a template was written in THIS turn
        self._heard = threading.Event()

    # ---- the turn's hooks (called by the bridge whatever the switch: cheap) ----------------------------------------
    def turn_start(self, asked: str, token: int, voice=None) -> None:
        with self._lock:
            self._end_locked("next turn")
            self._reset(int(token))
            self.asked, self.voice = str(asked or ""), voice

    def tool(self, name: str = "", *, new_round: bool = False) -> None:
        with self._lock:
            if self.active and (new_round or not self.round_open):
                self.rounds += 1
                self.round_open = True
                self.names = ()
            if self.active and name and name != "tool event" and name not in self.names:
                self.names = self.names + (str(name),)

    def round_start(self, n: int, names=()) -> None:
        if int(n) > 1:
            self.tool(new_round=True)
        for nm in names or ():
            if nm:
                self.tool(str(nm))

    def round_names(self) -> tuple:
        with self._lock:
            return tuple(self.names)

    def fill_written(self) -> None:
        """b30 12-23: the template fill wrote its file in this turn (a fact kept for speech_wins_work)."""
        with self._lock:
            if self.active:
                self.fill = True

    def fill_written_now(self) -> bool:
        with self._lock:
            return bool(self.fill)

    def clause_kicked(self) -> None:
        with self._lock:
            self.kicked = True

    def lead_in_said(self, text: str = "") -> None:
        with self._lock:
            self.kicked, self.said = True, True
            self.lead = str(text or "")

    def line_on(self, kind: str = LINE) -> None:
        with self._lock:
            self.on_air += 1
            lead = self.kicked and not self.said
            if kind == LINE and not lead and self.round_open:
                self.round_open = False        # her answer is on the air: she is answering, not working
            if kind == LINE and not lead:
                self.said = True               # (a later round after an answer line: she has spoken this turn)

    def line_off(self, kind: str = LINE) -> None:
        with self._lock:
            self.on_air = max(0, self.on_air - 1)
            if kind == WARNING:
                self.line_end = self.clock()

    def turn_end(self) -> None:
        with self._lock:
            self._end_locked("turn ended")
            self._reset(None)

    def _end_locked(self, why: str) -> None:
        if self.phase:
            self.verdict = self.verdict or ("ended:" + why)
            self._heard.set()
            self.phase = ""

    # ---- case (c) --------------------------------------------------------------------------------------------------
    def working(self, *, token: int, busy: bool, speaking: bool, s0: float | None, line_end: float) -> tuple[bool, str]:
        """Is this the WORKING case? (True, "working") or (False, why)."""
        with self._lock:
            if not self.active or self.token != int(token):
                return False, "no turn"
            if not busy:
                return False, "not busy"
            if self.fired:
                return False, "once a turn"
            if not self.round_open:
                return False, "no tool round" if self.rounds == 0 else "answering"
            if not self.said:
                return False, "no lead-in said"
            if speaking or self.on_air:
                return False, "on air"
        if s0 is not None and line_end and float(s0) < float(line_end):
            return False, "began over her line"          # his words began while she spoke: never taken for him here
        return True, "working"

    def fire(self) -> bool:
        with self._lock:
            if self.fired or not self.active:
                return False
            self.fired = True
            self.phase = "warning"
            self.verdict = ""
            self._heard.clear()
            self.gate.clear()
            return True

    # ---- his answer --------------------------------------------------------------------------------------------------
    def listening(self) -> bool:
        return bool(self.phase)

    def warning_on_air(self) -> bool:
        return self.phase == "warning"

    def hear(self, text: str, *, s0: float | None = None, log=lambda ev: None) -> bool:
        """A turn heard while she warns or listens (her name is the caller's: today's cut). True = taken here."""
        with self._lock:
            if not self.phase:
                return False
            line, end, phase = self.line_text, self.line_end, self.phase
        hw = _words(text)
        lw = set(_words(line))
        if hw and all(w in lw for w in hw) and (phase == "warning" or (s0 is not None and end and float(s0) < end + 0.5)):
            log({"event": "work_warning_heard", "what": "her own words", "text": str(text)[:80]})
            return True
        col = self.collector
        if col is not None:                    # b30 12-23 (priority_line = 1): his words are queued, never an answer
            return bool(col(text, log))
        got = answer_of(text)
        log({"event": "work_warning_heard", "what": got or "not an answer", "text": str(text)[:80]})
        if got:
            with self._lock:
                if self.phase and not self.verdict:
                    self.verdict = got
                    self._heard.set()
        return True

    # ---- the answer's lines wait behind the warning ------------------------------------------------------------------
    def wait_behind(self, cancelled, kind: str = LINE) -> bool:
        """speak_blocking's door: while a warning holds, every other line of hers waits (cancelled() = give up). True
        when it waited."""
        if self.gate.is_set() or kind == WARNING:
            return False
        with self._lock:
            self.waiting += 1
            if kind == LINE:
                self.answer_waited = True
        try:
            while not self.gate.is_set():
                if cancelled():
                    break
                self.gate.wait(0.05)
        finally:
            with self._lock:
                self.waiting -= 1
        return True

    # ---- the warning itself ------------------------------------------------------------------------------------------
    def run(self, held: str, *, speak, lift, redown, cancel, resend, carry, dropped, token_now, log,
            sleep=time.sleep) -> str:
        """One warning, on its own thread. Returns the outcome: 'yes' | 'no' | 'silence' | 'cut' | 'ended'."""
        token = self.token
        heard = self._heard
        out = "silence"
        try:
            line = pick()
            with self._lock:
                self.line_text = line
            log({"event": "work_warning", "phase": "start", "held": str(held)[:120], "line": line})
            lift("work warning")
            speak(line)
            with self._lock:
                if self.phase == "warning":
                    self.phase = "listening"
                if not self.line_end:
                    self.line_end = self.clock()
            if token_now() != token and not self.verdict:
                out = "cut"
                return out
            deadline = self.clock() + wait_s()
            while self.clock() < deadline and not heard.is_set():
                if token_now() != token or self.token != token:
                    break
                sleep(0.05)
            with self._lock:
                v = self.verdict if self.token == token else (self.verdict or "ended:turn ended")
            if v == "yes" and self.token == token:
                out = "yes"
                carry(self.asked)
                cancel()
                resend()
            elif token_now() != token:
                out = "cut"
            elif v.startswith("ended:"):
                out = "ended"
                dropped()
            else:
                out = v or "silence"
                dropped()
                with self._lock:
                    waiting = self.answer_waited
                if not waiting:
                    redown("work warning: " + out)
            return out
        finally:
            with self._lock:
                self.phase = ""
                self.gate.set()
            log({"event": "work_warning", "phase": "done", "outcome": out, "held": str(held)[:120]})


STATE = Desk()
