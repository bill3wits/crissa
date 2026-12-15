"""tool_work: she goes heads down while a tool round runs, and comes up when her answer goes on the air (2026-11-29).

His words: "Especially if toolcall as we simply should animate that to heads down working." and, watching her pull up
Genesis on his Wall (W3, 2026-11-29): "let's run it for all tool calls. Like now she was pulling up genesis and just
looking around. Makes no sense". The player does the moving (lib/tool_work_down.py, POST /v1/tool-work); this side says
WHEN, for one spoken turn:

  DOWN  once a tool ROUND has started - any tool of any kind (display, web_read, web_search, recall, knowledge ...): the
        first call that streams in (display_call.Calls' on_first), every later round of the same answer (_display_round's
        loop, W3), a gateway's tool event (W3) - AND her lead-in has been said: her first clause, when one is in hand, is
        spoken first on the plate (never from the working film); when none is in hand LEAD_WAIT_S after the tool call,
        none is coming. Never while a line of hers is on the air, never while he is speaking (the ear's in_utterance /
        decoding): then nothing moves for that round. After a CALLOUT spoken mid-round (the player brings her up to say
        it) she goes DOWN again while the round still runs (W3). A second or later round of the same answer sends her
        DOWN again (W3). One DOWN a round otherwise.
  UP    (W1, EAR_BRIDGE_TOOL_WORK_UP_AT_AIR, default 1) when the round's answer goes ON THE AIR: the first line of hers
        after the round began that is not her lead-in, a callout or a scripted warning, at the moment the player's mouth
        says it is on the air (its /v1/mouth air_at), so a wait for the drawing after a fetch is spent heads down, not on
        the plate; also the turn's end (spoken, cancelled, silent), or his voice while she is down (polled every
        POLL_S): his speech wins. EAR_BRIDGE_TOOL_WORK_UP_AT_AIR=0 = the base: UP at the answer's first TEXT.
  HEARD (2026-11-29, the integrator) where the poll hears him, the turn's `heard` hook is called as well: the bridge binds
        it to stall_end (EAR_BRIDGE_STALL_END: a stall in flight on the player ends; dark, no hook = today).

A round whose answer text is in hand before she went down never sends her down. Dark: HOUSE_TOOL_WORK_DOWN=1 (the player
reads the same name); off = no thread, no post, the answer's delta callback is the same object. Dials:
HOUSE_TOOL_WORK_LEAD_WAIT_S (1.5), HOUSE_TOOL_WORK_LEAD_MAX_S (20), HOUSE_TOOL_WORK_POLL_S (0.25),
HOUSE_TOOL_WORK_UP_LEAD_S (0.0: UP this long before air_at), HOUSE_TOOL_WORK_AIR_MAX_S (20: no air_at read this long after
her answer's line started = UP anyway). The player's URL: EAR_BRIDGE_CONDUCTOR_TOOL_WORK.
"""
from __future__ import annotations

import os
import threading
import time

SWITCH = "HOUSE_TOOL_WORK_DOWN"
UP_AT_AIR_ENV = "EAR_BRIDGE_TOOL_WORK_UP_AT_AIR"

# the kinds of line speak_blocking tells the turn about: only LINE can be her answer
LINE, CALLOUT, WARNING = "line", "callout", "warning"


def on(env=None) -> bool:
    env = os.environ if env is None else env
    return str(env.get(SWITCH, "0")).strip().lower() in ("1", "true", "yes", "on")


AT_SCREEN_ENV = "CRISSA_JOB_AT_SCREEN"
DOC_TOOLS = ("list_documents", "read_document", "fill_template", "review_deliverable")     # a DOCUMENT job (a lone calculate is not one)


def at_screen_on(env=None) -> bool:
    """(14 Dec, his: 'lets ensure we have her go to screen for toolcall in next iteration'; default 1, 0 = as before) A
    document job by the identified User takes her heads-down with the player's HOLD op and keeps her there until her
    answer begins, with no working line (the line brought her up and fell behind the drawing). A cap lets her up."""
    env = os.environ if env is None else env
    return str(env.get(AT_SCREEN_ENV, "1")).strip().lower() not in ("0", "false", "no", "off")


def at_screen_cap_s(env=None) -> float:
    """CRISSA_JOB_AT_SCREEN_MAX_S (default 60): a job that hangs lets her up this long after the hold began, then the old rules."""
    env = os.environ if env is None else env
    try:
        return max(5.0, float(env.get("CRISSA_JOB_AT_SCREEN_MAX_S", "60") or 60))
    except (TypeError, ValueError):
        return 60.0


def up_at_air_on(env=None) -> bool:
    """W1 (default 1 inside the HOUSE_TOOL_WORK_DOWN path): UP when her answer is on the air, not at its first text."""
    env = os.environ if env is None else env
    return str(env.get(UP_AT_AIR_ENV, "1")).strip().lower() not in ("0", "false", "no", "off")


def _dial(name: str, default: float) -> float:
    try:
        return max(0.0, float(os.environ.get(name, str(default)) or default))
    except (TypeError, ValueError):
        return default


class Turn:
    """One spoken turn's tool rounds, as the player should see them."""

    def __init__(self, post, hearing=lambda: False, log=lambda ev: None, clock=time.time, sleep=time.sleep,
                 spawn: bool = True, air=None, heard=None, blocked=None, is_user=lambda: True) -> None:
        self.post, self.hearing, self.log = post, hearing, log
        self.is_user = is_user             # () -> the asker is the identified User (a guest never gets the job hold)
        self.job = False                   # (CRISSA_JOB_AT_SCREEN) this turn is a document job: hold, no working line
        self.held = False                  # the hold op was posted and not released
        self.job_cap_s = at_screen_cap_s()
        # () -> True while her scripted warning holds (work_warning.py): no new DOWN then; his answer decides (redown)
        self.blocked = blocked
        self.heard = heard                 # (why) -> None: the ear heard him (the bridge ends a stall in flight; None = today)
        self.clock, self.sleep, self.spawn = clock, sleep, spawn
        self.air = air                     # () -> the player's air_at for the line on its mouth (None: not known)
        self.lead_wait_s = _dial("HOUSE_TOOL_WORK_LEAD_WAIT_S", 1.5)
        self.lead_max_s = _dial("HOUSE_TOOL_WORK_LEAD_MAX_S", 20.0)
        self.poll_s = max(0.05, _dial("HOUSE_TOOL_WORK_POLL_S", 0.25))
        self.up_lead_s = _dial("HOUSE_TOOL_WORK_UP_LEAD_S", 0.0)
        self.air_max_s = _dial("HOUSE_TOOL_WORK_AIR_MAX_S", 20.0)
        self.up_at_air = up_at_air_on()
        self._lock = threading.Lock()
        self.tool_name = ""
        self.tool_at: float | None = None
        self.rounds = 0            # tool rounds opened this turn
        self.round_open = False    # a round is running and its answer is not on the air yet
        self.kicked = False        # her first clause is in hand (it will be spoken)
        self.said = False          # ... and it has been spoken (or dropped)
        self.answered = False      # this round's answer TEXT has arrived
        self.air_from: float | None = None   # this round's answer line was handed to her voice at
        self.on_air = 0            # lines of hers on the air now
        self.ended = False
        self.down = False          # she is down (a DOWN was posted and no UP since)
        self.downs = 0
        self.up = False            # the last move posted was UP
        self._waiting = False      # a waiter is running

    # ---- what the turn tells us ---------------------------------------------
    def tool(self, name: str, *, new_round: bool = False) -> bool:
        """A tool call started. Inside a round already open it changes nothing (one DOWN a round) unless `new_round`
        (a later round of the same answer, W3). True when a round was opened now."""
        with self._lock:
            if self.ended or (self.round_open and not new_round):
                return False
            first = self.tool_at is None
            if first:
                self.tool_at = self.clock()
            self.tool_name = str(name or "")
            self.rounds += 1
            self.round_open, self.answered, self.air_from = True, False, None
        self._wake("tool" if first else "round")
        return True

    def note_names(self, names) -> bool:
        """The tool names of a call or a round. A document tool makes the turn a document job (identified User only, the
        switch on): from then on DOWN is the player's HOLD, and the bridge says no working line. True = a job turn."""
        if not at_screen_on():
            return False
        hit = any(str(n or "").strip() in DOC_TOOLS for x in (names or ()) for n in str(x or "").split(","))
        if not hit:
            return self.job
        try:
            ok = bool(self.is_user())
        except Exception:  # noqa: BLE001 - unknown is not the User
            ok = False
        if not ok:
            return False
        with self._lock:
            new = not self.job
            self.job = True
            late = new and self.down and not self.held and not self.ended
        if late:                                             # a plain DOWN went out first (a skill look-up): make it a hold now
            self.held = True
            self._post({"op": "hold", "by": "document job", "tool": self.tool_name, "round": self.rounds})
        return True

    def clause_kicked(self) -> None:
        with self._lock:
            self.kicked = True

    def clause_done(self) -> None:
        with self._lock:
            self.kicked, self.said = True, True

    def answer(self) -> None:
        """This round's answer text has arrived (its first delta). W1 on: she stays down until it is on the air."""
        with self._lock:
            self.answered = True
            if not self.up_at_air:
                self.round_open = False
        if not self.up_at_air:
            self._up("answer")

    def line_on(self, kind: str = LINE) -> None:
        """A line of hers was handed to her voice (speak_blocking)."""
        with self._lock:
            self.on_air += 1
            lead = self.kicked and not self.said
            content = kind == LINE and not lead and self.round_open
            if content:
                self.round_open = False
                self.air_from = self.clock()
            known = self.air is not None
        if content and (not self.up_at_air or not known):
            self._up("on air")                            # no mouth clock to read: the line itself is the air
        elif kind != LINE:
            self._up(kind)                                # a callout / her warning: the player brings her up for it

    def line_off(self, kind: str = LINE) -> None:
        """A line of hers ended (said or stopped)."""
        with self._lock:
            self.on_air = max(0, self.on_air - 1)
            again = kind == CALLOUT and self.round_open and not self.down and not self.ended
            gone = kind == LINE and self.air_from is not None and self.down
        if gone:
            self._up("line off")                          # its air was never read: never left down after her line
        if again:
            self._wake("after callout")                   # W3: the round still runs: down again

    def lift(self, why: str) -> bool:
        """Up now (the scripted warning, work_warning.py). True when an UP was posted."""
        return self._up(why)

    def redown(self, why: str) -> bool:
        """Down again for the round still running (his NO to the scripted warning). False when nothing is to do."""
        with self._lock:
            if self.ended or not self.round_open or self.down or self.answered:
                return False
        self._wake(why)
        return True

    def end(self, why: str = "done") -> None:
        with self._lock:
            self.ended = True
        self._up(why)

    # ---- the waiter ------------------------------------------------------------
    def _wake(self, why: str) -> None:
        with self._lock:
            if self._waiting:
                return
            self._waiting = True
        if self.spawn:
            threading.Thread(target=self.run, args=(why,), name="tool-work", daemon=True).start()
        else:
            self.run(why)

    def _no_need(self) -> bool:
        with self._lock:
            return self.ended or not self.round_open or (self.answered and not self.down)

    def run(self, why: str = "tool") -> None:
        try:
            self._run(why)
        finally:
            with self._lock:
                self._waiting = False

    def _run(self, why: str) -> None:
        t0 = self.clock()
        first = why == "tool"
        while not self._no_need():                       # her lead-in first, on the plate; never over a line of hers
            with self._lock:
                kicked, said, busy = self.kicked, self.said, self.on_air > 0
            waited = self.clock() - t0
            if not busy:
                if said or not first:
                    break
                if kicked and waited > self.lead_max_s:
                    self.log({"event": "tool_work_lead_long", "waited_s": round(waited, 2)})
                    break                                # the player still waits for her mouth to be off the air
                if not kicked and waited >= self.lead_wait_s:
                    break                                # no lead-in is coming
            elif waited > self.lead_max_s:
                self.log({"event": "tool_work_line_long", "waited_s": round(waited, 2)})
                break                                    # the player still waits for her mouth to be off the air
            self.sleep(0.05)
        if self._no_need():
            return
        if why.startswith("work warning"):               # his answer to her warning has just been heard: let it end
            t1 = self.clock()
            while self._hears() and self.clock() - t1 < 2.0 and not self._no_need():
                self.sleep(0.05)
        if self._hears():
            self.log({"event": "tool_work_skipped", "why": "he is speaking", "tool": self.tool_name})
            self._heard("he speaks")
            return
        if not why.startswith("work warning") and self._blocked():
            # (candidate B's pre-check 11:05:31: a later round began while her warning was starting, and DOWN went out
            # in the middle of it) never down while she warns and listens: his answer decides (NO / silence = redown)
            self.log({"event": "tool_work_skipped", "why": "her warning holds", "tool": self.tool_name})
            return
        with self._lock:
            if self.ended or not self.round_open or self.down or self.answered:
                return
            self.down, self.up = True, False
            self.downs += 1
            n = self.rounds
        t_down = self.clock()
        if self.job and not self.held:
            self.held = True
            r = self._post({"op": "hold", "by": "document job", "tool": self.tool_name, "round": n, "reason": why})
            if isinstance(r, dict) and (r.get("why") == "no hold op" or r.get("hold_op") is False):
                self.held = False                        # the player has no hold op here: today's plain DOWN
                self._post({"op": "down", "tool": self.tool_name, "by": "tool call", "round": n, "reason": why})
        elif not self.job:
            self._post({"op": "down", "tool": self.tool_name, "by": "tool call", "round": n, "reason": why})
        while True:                                      # his voice, or her answer on the air, brings her up
            self.sleep(self.poll_s)
            with self._lock:
                if not self.down or self.ended:
                    return                               # an UP was posted elsewhere (end, answer, lift, line off)
                air_from = self.air_from
            if self.job and self.held and self.clock() - t_down > self.job_cap_s:
                self.log({"event": "job_at_screen_cap", "held_s": round(self.clock() - t_down, 1)})
                self.job = False                         # a job that hangs: she is let up, the old rules from here
                self._up("job cap")
                return
            if self._hears():
                self._up("he speaks")
                self._heard("he speaks")
                return
            if air_from is not None and self._aired(air_from):
                self._up("on air")
                return

    def _aired(self, air_from: float) -> bool:
        now = self.clock()
        try:
            a = self.air() if self.air is not None else None
            a = float(a) if a is not None else None
        except Exception:  # noqa: BLE001 - an unread mouth: the cap below
            a = None
        if a is not None and a >= air_from - 0.05 and now >= a - self.up_lead_s:
            return True
        return now - air_from > self.air_max_s

    def _blocked(self) -> bool:
        try:
            return bool(self.blocked()) if self.blocked is not None else False
        except Exception:  # noqa: BLE001
            return False

    def _hears(self) -> bool:
        try:
            return bool(self.hearing())
        except Exception:  # noqa: BLE001 - unknown: nobody is speaking (the player waits for her own mouth anyway)
            return False

    def _heard(self, why: str) -> None:
        """The ear heard him: the bridge's hook (EAR_BRIDGE_STALL_END: a stall in flight on the player ends). Never raises."""
        if self.heard is None:
            return
        try:
            self.heard(why)
        except Exception as e:  # noqa: BLE001 - a hook's fault is no fault of the turn
            self.log({"event": "tool_work_heard_hook", "error": type(e).__name__})

    def _up(self, why: str) -> bool:
        with self._lock:
            if not self.down:
                return False
            self.down, self.up = False, True
        body = {"op": "release", "why": why} if self.held else {"op": "up", "why": why}
        self.held = False                                # (a hold is lifted by a release: the player refuses a plain up while held)
        if self.spawn:          # never on the stream's thread: her answer's first words do not wait on the player
            threading.Thread(target=self._post, args=(body,), name="tool-work-up", daemon=True).start()
        else:
            self._post(body)
        return True

    def _post(self, body: dict):
        try:
            r = self.post(body) or {}
        except Exception as e:  # noqa: BLE001 - a missing player is no fault of the turn
            r = {"error": type(e).__name__}
        ev = {"event": "tool_work", "op": body.get("op"), "why": body.get("why") or body.get("tool"),
              "film": r.get("film"), "last": r.get("last"), "error": r.get("error")}
        if body.get("round"):
            ev["round"] = body.get("round")
        self.log(ev)
        return r


# ---- the bridge's hooks (no-ops with the switch off) ---------------------------------------------------------------------
TURN: Turn | None = None
_MAKE = {"fn": None}


def configure(make) -> None:
    """make() -> a Turn for this turn (the bridge binds its own post, hearing, air and log)."""
    _MAKE["fn"] = make


def turn_start() -> Turn | None:
    global TURN
    if TURN is not None:
        TURN.end("next turn")
    TURN = _MAKE["fn"]() if (on() and _MAKE["fn"] is not None) else None
    return TURN


def tool(name: str) -> None:
    if TURN is not None:
        _nn = getattr(TURN, "note_names", None)
        if _nn is not None:
            _nn([name])
        TURN.tool(name)


def note_names(names) -> bool:
    """A round's tool names (display_call's calls): a document tool makes it a job turn. False with no turn."""
    return bool(TURN is not None and TURN.note_names(names))


def job_now() -> bool:
    """This turn is a document job at the screen (hold, no working line)."""
    return bool(TURN is not None and getattr(TURN, "job", False))


JOB_LEAD_WAIT_S = 0.3


def job_round() -> None:
    """(part S3b, EAR_BRIDGE_JOB_HOLD) A document job's tool call: no wait for a lead-in that is not coming; down at once."""
    if TURN is not None:
        TURN.lead_wait_s = min(TURN.lead_wait_s, JOB_LEAD_WAIT_S)


def round_start(n: int, names=()) -> None:
    """_display_round's loop, each round (n from 1): round 1 is the call that already streamed in (tool()); a later
    round of the same answer opens a new round (W3)."""
    _nn = getattr(TURN, "note_names", None)
    if _nn is not None:
        _nn(names)
    if TURN is not None and int(n) > 1:
        TURN.tool(",".join(str(x) for x in (names or ()) if x) or "round %d" % int(n), new_round=True)


def clause_kicked() -> None:
    if TURN is not None:
        TURN.clause_kicked()


def clause_done() -> None:
    if TURN is not None:
        TURN.clause_done()


def line_on(kind: str = LINE) -> None:
    if TURN is not None:
        TURN.line_on(kind)


def line_off(kind: str = LINE) -> None:
    if TURN is not None:
        TURN.line_off(kind)


def lift(why: str) -> bool:
    return TURN.lift(why) if TURN is not None else False


def redown(why: str) -> bool:
    return TURN.redown(why) if TURN is not None else False


def turn_end(why: str = "done") -> None:
    global TURN
    t, TURN = TURN, None
    if t is not None:
        t.end(why)


def on_answer(on_delta):
    """The answer's delta callback for the rounds after a tool: with the switch off, the same object; on, the first call
    after each round tells the turn its answer's text is coming (W1 on: she stays down until it is on the air)."""
    if TURN is None:
        return on_delta
    turn = TURN
    fired = {"round": 0}

    def _delta(*a, **kw):
        n = getattr(turn, "rounds", 1) or 1
        if fired["round"] != n:
            fired["round"] = n
            turn.answer()
        return on_delta(*a, **kw)
    return _delta
