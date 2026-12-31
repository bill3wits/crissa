"""wake_state: her answer to her name chosen by STATE, not at random (build 26, fault (jj); switch EAR_BRIDGE_WAKE_ACK_BY_STATE,
code default off = build 25's random 'Hey.' / 'Hang on.' and (gg)'s ready line as they are).

His live test 2026-12-05 13:17 ("weird test as se said Hey not hang on. Then when I was talking with add on she said hey whats
up") and 13:2x ("Warm after pause she now says hang on everytime? I thought only under load"). The foreman's ruling v2:
  1. BARE WAKE: "Hey." at once, always. If the User's grant is there by the end of "Hey." + GRACE_S (0.5): nothing more,
     she listens ("Hey." is the go). Else "Hang on." once (now it is true), then "Okay. What's up?" when the grant arrives,
     within the ready wait (EAR_BRIDGE_WAKE_READY_WAIT_S, 8 s) after "Hang on." ends, else silence. The ready line is
     PREPARED while "Hang on." plays (prepare_hold's held house-speak), so it starts at once at the grant. A grant that
     lands while "Hang on." is still playing still gets the ready line (he is waiting on the promise).
     The ready line (and "Hang on." itself) is DROPPED, never queued, once the ear has heard his speech BEGIN since "Hey."
     ended: the ear's own VAD stamp `speech_at` on its status (crissa_ear/turn_end.py: a 0.3 s speech frame, never one
     inside her own line's air), or any words of his reaching the bridge.
  2. NAME + REQUEST: "Hang on." only for a real wait: said when her first clause is not in hand HANG_ON_WAIT_S (2.0) after
     the wake; never "Okay. What's up?" on this path.
  3. The log says why each line was said or not: grant_ms, first_clause_ms, speech_begun.

The bridge binds the parts (ear_bridge.bare_wake_ack); the rules live here and test without a port or a voice.

THE ARRIVAL SCRIPT (build 26, fault (qq); switch EAR_BRIDGE_HELD_RESEND, default 0 = the above as it is, the held line as
today). His live test 13:59:27 ("She actually did get my face a second later, can we resend the last sentence once locked and
she can answer as first exchange"), his amendments ("once auth after FF the request resends as if first ... send a 'Got it' to
interrupt them then resend message without askjing for repeat"; "one script handles the FF mode fully"; "just wait for Got
it ... maybe just hang on is fine until FF ID comes in"). ONE script owns every line from her name until the grant or the
give-up:
  3. NOT GRANTED: a turn held await_voice that was addressed to her (name + request, or inside an open session) is KEPT (one,
     the newest); "Hang on." once (unless already said in this arrival), then silence while the look runs. The held line
     "I'm not sure that was you. Say it again?" is NOT said under the switch.
  4. THE GRANT (the ready line's own test: presence's FaceID lock of the User at a User level, and his face at the camera):
     "Got it." whenever "Hang on." was said or he has begun to speak again (said over him on purpose: never a barge of
     hers), then the kept request is dispatched AS IF FIRST at the level the lock grants (held_resend {grant_ms, cut_in,
     dropped_repeat}). His words after that: a repeat of the kept request is dropped; anything else is his next turn after
     the answer. A grant already in at the first look: no line, the answer itself is the reply.
  5. GIVE-UP (no grant within EAR_BRIDGE_HELD_RESEND_WAIT_S, 8 s): the kept request is answered at the GUEST level by the
     guest road exactly as a guest's turn (stand-ins, the attempt counted), no extra line.
  Never kept for another enrolled voice, a guest, or a turn not addressed to her; never resent when the face at the camera is
  not his; a new complete turn of his dispatched at a real level before the grant ends the keep (the newest wins). A kept
  request never reaches her brain before the grant (no consider ask, no speculative dispatch) except as the give-up's guest
  turn. In one sentence, for the parity page (the foreman's words; the window is the dial, 8 s by default):
  a sentence in a voice not recognised is acted on when the User's face is confirmed within 8 s (EAR_BRIDGE_HELD_RESEND_WAIT_S)
"""
from __future__ import annotations

import difflib
import os
import random
import re
import threading
import time

ON_ENV = "EAR_BRIDGE_WAKE_ACK_BY_STATE"
GRACE_ENV = "EAR_BRIDGE_WAKE_GRANT_GRACE_S"
HANG_ON_WAIT_ENV = "EAR_BRIDGE_WAKE_HANG_ON_WAIT_S"
SPOKEN_ENV = "EAR_BRIDGE_WAKE_HANG_ON_SPOKEN"   # b31 12-25 (S26): 1 = the late name + request 'Hang on.' is SPOKEN, as before; default 0 = silent
WAKE_ACK_LINES_ENV = "EAR_BRIDGE_WAKE_SHORT_LINES"

HEY = "Hey."
WAKE_ACK_DEFAULT_LINES = ("Hey.", "Hi.", "What's up?", "Yes?", "Hey, what can I do for you?")
HANG_ON = "Hang on."
GRACE_S = 0.5
HANG_ON_WAIT_S = 2.0          # 2.5 until 12-07 (cb's ruling after record test 2: name + request worst 4.08 s over its 4.0 line). 95 12-05 from share RESULT-20261205-wake-to-first-clause.md: name + request median 0.36 s,
                              # 5 % over 2.0 s; at 1.2 s it fired before a reading's own waiting line (his "only under load")
QUIET_MAX_S = 1.5            # the ear busy (no stamp, no words) at the grant: wait this long for quiet, else no line
POLL_S = 0.05


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(ON_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def _dial(name: str, default: float, env=None) -> float:
    e = os.environ if env is None else env
    try:
        return max(0.0, float(e.get(name, default)))
    except (TypeError, ValueError):
        return float(default)


def hang_on_spoken(env=None) -> bool:
    """(b31 12-25, EAR_BRIDGE_WAKE_HANG_ON_SPOKEN, default 0) the late first clause of a name + request is filled by her face's
    silent pause clip, never a spoken 'Hang on.' (the standing ruling). 1 = the spoken line, as before the cure."""
    e = os.environ if env is None else env
    return str(e.get(SPOKEN_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def grace_s(env=None) -> float:
    return _dial(GRACE_ENV, GRACE_S, env)


def hang_on_wait_s(env=None) -> float:
    return _dial(HANG_ON_WAIT_ENV, HANG_ON_WAIT_S, env)


def hey_lines(env=None) -> tuple[str, ...]:
    """Pool of bare-wake acknowledgements (EAR_BRIDGE_WAKE_SHORT_LINES, '|'-separated). Empty/unset = legacy ('Hey.',)."""
    e = os.environ if env is None else env
    raw = str(e.get(WAKE_ACK_LINES_ENV, "") or "").strip()
    if not raw:
        return (HEY,)
    if raw.lower() == "default":
        return WAKE_ACK_DEFAULT_LINES
    opts = tuple(x.strip() for x in raw.split("|") if x.strip())
    return opts or (HEY,)


def pick_hey(env=None, rng=None) -> str:
    """Pick one bare-wake acknowledgement with equal chance across hey_lines(env)."""
    opts = hey_lines(env)
    return opts[0] if len(opts) == 1 else (rng or random).choice(opts)


# ---- her first clause (name + request) -----------------------------------------------------------------------------------

_CLAUSE = {"t": 0.0}
_CLAUSE_LOCK = threading.Lock()


def note_first_clause(now: float | None = None) -> None:
    """The bridge: a clause of her answer is in hand (clause_stamps)."""
    with _CLAUSE_LOCK:
        _CLAUSE["t"] = time.time() if now is None else float(now)


def clause_since(t0: float) -> float | None:
    with _CLAUSE_LOCK:
        t = float(_CLAUSE["t"])
    return t if t >= t0 else None


# ---- the speech signal ---------------------------------------------------------------------------------------------------

def speech_begun(since: float, *, status, words, n0: int) -> str:
    """'' when the ear has NOT heard him begin since `since`; else 'words' (a heard turn) or 'vad' (its speech_at stamp)."""
    if words() != n0:
        return "words"
    try:
        st = status()
    except Exception:  # noqa: BLE001 - the ear unread: nothing heard
        st = None
    if isinstance(st, dict) and st.get("speech_at") is not None:
        try:
            if float(st.get("speech_at") or 0.0) > float(since):
                return "vad"
        except (TypeError, ValueError):
            pass
    return ""


def _ms(a, b) -> int | None:
    return None if a is None or b is None else int(round((float(a) - float(b)) * 1000))


# ---- 1. the bare wake, after "Hey." --------------------------------------------------------------------------------------

def after_hey(*, t_hey_end: float, granted, status, words, n0: int, hearing, busy, say, prepare, drop, log,
              ready_line: str, wait_s: float, clock=time.time, sleep=time.sleep, grace: float | None = None,
              started=None, poll_s: float = POLL_S) -> str:
    """Run once "Hey." has ended. Returns 'hey_only' | 'said' | why the ready line was not said.

    granted() -> the User's level now; status() -> the ear's status dict (speech_at); words() -> his heard turns (n0 at the
    wake); hearing() -> the ear in an utterance; busy() -> a turn or a line of hers under way; say(line) speaks (blocking);
    prepare(line) -> a handle (or None) for the held line; drop(handle) kills it; started(t_call, t_grant) watches the start."""
    g = grace_s() if grace is None else float(grace)
    t_grant = None

    def _begun() -> str:
        return speech_begun(t_hey_end, status=status, words=words, n0=n0)

    def _granted() -> bool:
        try:
            return bool(granted())
        except Exception:  # noqa: BLE001 - presence unread: not granted yet
            return False

    while True:                                           # the grace: is "Hey." the go?
        why = _begun()
        if why:
            log({"event": "wake_ready_skipped", "why": "speech_begun", "speech": why, "speech_begun": True,
                 "grant_ms": None, "stage": "after_hey"})
            return "speech_begun"
        if _granted():
            t_grant = clock()
            log({"event": "wake_ready_skipped", "why": "granted", "grant_ms": _ms(t_grant, t_hey_end),
                 "speech_begun": False, "stage": "after_hey"})
            return "hey_only"
        if clock() - t_hey_end >= g:
            break
        sleep(poll_s)
    if busy():
        log({"event": "wake_ready_skipped", "why": "busy", "grant_ms": None, "speech_begun": False, "stage": "after_hey"})
        return "busy"
    handle = prepare(ready_line)
    log({"event": "wake_hang_on", "why": "no_grant", "grace_s": g, "grant_ms": None, "speech_begun": False,
         "prepared": handle is not None})
    say(HANG_ON)
    ARRIVAL.note_hang_on(clock())
    t_h = clock()
    why = ""
    while True:
        b = _begun()
        if b:
            why = "speech_begun"
            break
        if busy():
            why = "busy"
            break
        if _granted():
            t_grant = clock()
            break
        if clock() - t_h > wait_s:
            why = "not_granted"
            break
        sleep(poll_s)
    if not why:
        t_q = clock()
        while hearing():                                  # the ear busy with no stamp yet: words may be coming
            if _begun():
                why = "speech_begun"
                break
            if clock() - t_q > QUIET_MAX_S:
                why = "speaking"
                break
            sleep(poll_s)
    if not why and _begun():
        why = "speech_begun"
    b = _begun()
    if why:
        drop(handle)
        log({"event": "wake_ready_skipped", "why": why, "speech": b or None, "speech_begun": bool(b),
             "grant_ms": _ms(t_grant, t_hey_end), "waited_s": round(clock() - t_h, 2), "stage": "after_hang_on"})
        return why
    t_call = clock()
    log({"event": "wake_ready_line", "line": ready_line, "grant_ms": _ms(t_grant, t_hey_end),
         "after_hang_on_ms": _ms(t_grant, t_h), "waited_s": round(t_call - t_h, 2), "speech_begun": False,
         "prepared": handle is not None})
    if started is not None:
        started(t_call, t_grant)
    say(ready_line)
    return "said"


# ---- 2. name + request ---------------------------------------------------------------------------------------------------

def request_hang_on(*, t0: float, speaking, say, log, wait_s: float, clock=time.time, sleep=time.sleep,
                    poll_s: float = POLL_S, script=None, job=None, spoken=None) -> str:
    """Her name with a request: 'Hang on.' only when her first clause is not in hand `wait_s` after the wake (t0), and she is
    not already speaking. Returns 'clause' (nothing said) | 'said'. script() true (qq): the arrival script holds his request
    and owns the lines of this phase: nothing said here ('script')."""
    while True:
        if script is not None and script():
            log({"event": "wake_hang_on_skipped", "why": "arrival_script", "first_clause_ms": None, "wait_s": wait_s})
            return "script"
        if job is not None and job():                  # part S3b: a document job's tool call is in: her face fills the wait
            log({"event": "wake_hang_on_skipped", "why": "job", "first_clause_ms": None, "wait_s": wait_s})
            return "clause"
        c = clause_since(t0)
        if c is not None or speaking():
            log({"event": "wake_hang_on_skipped", "why": "first_clause" if c is not None else "speaking",
                 "first_clause_ms": _ms(c, t0), "wait_s": wait_s})
            return "clause"
        if clock() - t0 >= wait_s:
            break
        sleep(poll_s)
    if not (hang_on_spoken() if spoken is None else spoken):     # S26: the wait is her face's silent pause clip
        log({"event": "wake_hang_on_skipped", "why": "silent_wait", "first_clause_ms": None, "wait_s": wait_s})
        return "clause"
    log({"event": "wake_hang_on", "why": "first_clause_late", "first_clause_ms": None, "wait_s": wait_s,
         "speech_begun": None})
    say(HANG_ON)
    ARRIVAL.note_hang_on(clock())
    return "said"


# ---- 3-5. the arrival script: keep, the grant, the resend, the give-up (qq) ----------------------------------------------

HELD_RESEND_ENV = "EAR_BRIDGE_HELD_RESEND"
HELD_WAIT_ENV = "EAR_BRIDGE_HELD_RESEND_WAIT_S"
HELD_WAIT_S = 8.0
GOT_IT = "Got it."
REPEAT_GRACE_S = 3.0          # his repeat may end a little after her answer: still dropped this long after it
HANG_ON_FRESH_S = 12.0        # a 'Hang on.' said this recently belongs to this arrival


def held_resend_on(env=None) -> bool:
    """The keep and the resend are part of the script: both switches."""
    e = os.environ if env is None else env
    return on(e) and str(e.get(HELD_RESEND_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def held_wait_s(env=None) -> float:
    return _dial(HELD_WAIT_ENV, HELD_WAIT_S, env)


def _norm(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9' ]+", " ", str(text or "").lower()).split())


def near_equal(a: str, b: str) -> bool:
    """His words a repeat of the kept request (a name in front, an article changed, a word lost to the ear)."""
    x, y = _norm(a), _norm(b)
    if not x or not y:
        return False
    if len(x) >= 8 and len(y) >= 8 and (x in y or y in x):
        return True
    return difflib.SequenceMatcher(None, x, y).ratio() >= 0.8


class Arrival:
    """The script's state: the kept request (one, the newest), the 'Hang on.' said, the resend's window for his repeat."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.reset()

    def reset(self) -> None:
        with self._lock:
            self.kept = None
            self.running = False
            self.hang_on_at = None
            self.resend = None
            self.cancel_why = ""

    def note_hang_on(self, t: float) -> None:
        with self._lock:
            self.hang_on_at = float(t)

    def hang_on_said(self, since: float) -> bool:
        with self._lock:
            h = self.hang_on_at
        return h is not None and h >= since - HANG_ON_FRESH_S

    def keep(self, user: str, meta: dict, *, ev: dict, t: float, n0: int) -> bool:
        """Keep his request (the newest replaces). True = no script runs yet: the caller starts one."""
        with self._lock:
            old = self.kept
            self.kept = {"user": user, "meta": dict(meta or {}), "ev": dict(ev or {}), "t": float(t), "n0": int(n0),
                         "t_first": float(old["t_first"]) if old else float(t),
                         "repeat": bool(old and near_equal(old["user"], user))}
            self.resend = None
            self.cancel_why = ""
            start = not self.running
            self.running = True
            return start

    def has_kept(self) -> bool:
        with self._lock:
            return self.kept is not None

    def peek(self):
        with self._lock:
            return dict(self.kept) if self.kept else None

    def take(self):
        with self._lock:
            k, self.kept = self.kept, None
            return k

    def cancel(self, why: str = "") -> bool:
        """Drop the kept request; `why` is what the running script logs as its 'cancelled' line."""
        with self._lock:
            had = self.kept is not None
            self.kept = None
            if had:
                self.cancel_why = str(why or "") or "new_turn"
            return had

    def cancelled_why(self) -> str:
        with self._lock:
            return self.cancel_why or "new_turn"

    def stop(self) -> None:
        with self._lock:
            self.running = False

    def active(self) -> bool:
        with self._lock:
            return self.kept is not None or self.running

    def open_resend(self, k: dict, *, t_grant: float, cut_in: bool) -> None:
        with self._lock:
            self.resend = {"user": k["user"], "t_grant": float(t_grant), "cut_in": bool(cut_in), "done_at": None,
                           "dropped": False}

    def resend_done(self, t: float) -> None:
        with self._lock:
            if self.resend is not None and self.resend.get("done_at") is None:
                self.resend["done_at"] = float(t)

    def incoming(self, text: str, now: float) -> str:
        """His words reaching the bridge after the grant: 'drop' (a repeat of the kept request) | 'next' (his next turn
        after the answer) | '' (no resend window: the normal road)."""
        with self._lock:
            r = self.resend
            if r is None:
                return ""
            done = r.get("done_at")
            if done is not None and now - float(done) > REPEAT_GRACE_S:
                self.resend = None
                return ""
            if near_equal(r["user"], text):
                r["dropped"] = True
                return "drop"
            return "next"


ARRIVAL = Arrival()


def run_held(*, arrival: Arrival, grant, begun, say, resend, give_up, log, wait_s: float, clock=time.time,
             sleep=time.sleep, poll_s: float = POLL_S) -> str:
    """States 3-5 for a kept request. grant() -> the User's level ('' none); begun(since, n0) -> '' | 'words' | 'vad';
    say(line) speaks over him (blocking, never a barge); resend(user, meta, level, info) dispatches as if first;
    give_up(k) answers it at the guest level. Returns 'resent' | 'gave_up' | 'cancelled'."""
    k = arrival.peek()
    if k is None:
        arrival.stop()
        return "cancelled"
    t0 = float(k["t_first"])

    def _st(state: str, why: str = "", **kw) -> None:
        log(dict({"event": "arrival", "state": state, "why": why, "ms": int(round((clock() - t0) * 1000))}, **kw))

    _st("kept", "await_voice")

    def _grant() -> str:
        try:
            return str(grant() or "")
        except Exception:  # noqa: BLE001 - presence unread: not granted
            return ""

    level = _grant()
    if not level:
        if arrival.hang_on_said(t0):
            _st("hang_on", "already_said")
        else:
            _st("hang_on", "no_grant")
            say(HANG_ON)
            arrival.note_hang_on(clock())
        while True:
            if not arrival.has_kept():
                _st("cancelled", arrival.cancelled_why())
                arrival.stop()
                return "cancelled"
            level = _grant()
            if level:
                break
            if clock() - t0 >= wait_s:
                k = arrival.take()
                arrival.stop()
                if k is None:
                    _st("cancelled", arrival.cancelled_why())
                    return "cancelled"
                _st("gave_up", "no_grant", wait_s=wait_s)
                give_up(k)
                return "gave_up"
            sleep(poll_s)
    t_grant = clock()
    k = arrival.take()
    if k is None:
        arrival.stop()
        _st("cancelled", arrival.cancelled_why())
        return "cancelled"
    _st("granted", level)
    b = ""
    try:
        b = begun(float(k["t"]), int(k["n0"]))
    except Exception:  # noqa: BLE001
        b = ""
    hang = arrival.hang_on_said(t0)
    cut_in = bool(b)
    arrival.open_resend(k, t_grant=t_grant, cut_in=cut_in)
    if hang or cut_in:
        _st("got_it", "speech_begun" if cut_in else "hang_on_said")
        say(GOT_IT)
    info = {"grant_ms": int(round((t_grant - t0) * 1000)), "cut_in": cut_in, "dropped_repeat": bool(k.get("repeat"))}
    arrival.stop()
    resend(k["user"], k["meta"], level, info)
    _st("resent", level, **info)
    return "resent"
