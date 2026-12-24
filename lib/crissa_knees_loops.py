"""The hug-knees casual pose: the conductor's rule for its way up, three loops and way down (build 29, 2026-12-13).
DARK: CRISSA_CASUAL_KNEES_LOOPS=1 turns it on; the default is off, and with it off nothing here is read or changed.

His words (12-13, frame 94): "I like eyes down but up immediately for listening loop. Add a second and third loop for eyes at screen ...
(reading, no up glance) and multitasking (one glance up per loop). ... No more than five minutes and first tool call she goes to typing. If she
is reading a long passage and casual and casual clips on then she can kick back like that to read in multitask. If paused and like that during
the 5mins then she goes to down reading loop no glances. Then returns to normal after a few loops."

THE RULE (one small state machine, asked only at a clip's end, so a change of loop is always at a loop's end and on the shared picture):
  ENTRY   at the desk anchor, a long reading aloud (continuous speech of LONG_READ_S) -> the way up, then the multitask loop.
  IN POSE speaking -> multitask loop (it carries speech); a conversation with her not speaking (listening) -> listening loop; neither
          (paused) -> reading loop, and after PAUSE_LOOPS of its passes -> the way down.
  LEAVE   a tool call after the entry, MAX_STAY_S in the pose, Secure lost, the Casual clips setting Off or this switch off -> the way down at
          the next clip end. After a leave nothing re-enters for COOLDOWN_S (the pose is dealt rarely).
  INERT   unless every one of the five clips is in the library and may be on the wall: a library without them is never touched.
Standard library only; never raises out of a helper; no network."""
from __future__ import annotations

import os
import random

SWITCH = "CRISSA_CASUAL_KNEES_LOOPS"

# The clip keys (proposed; the library's own intake names them). Each loop starts and ends on the stable position; the way up starts at the
# casual desk anchor and ends on it, the way down the reverse.
KEYS = {"up": "v2-knees-way-up", "listen": "v2-knees-loop-listen", "read": "v2-knees-loop-read",
        "multitask": "v2-knees-loop-multitask", "down": "v2-knees-way-down"}

# The dials (each an env name; the value shown is the default).
DIALS = {"CRISSA_KNEES_LONG_READ_S": 30.0,     # continuous speech that counts as a long reading (about 600 characters of text)
         "CRISSA_KNEES_MAX_STAY_S": 300.0,     # his five minutes
         "CRISSA_KNEES_PAUSE_LOOPS": 3.0,      # reading-loop passes while paused before the way down ("a few loops")
         "CRISSA_KNEES_COOLDOWN_S": 600.0,     # after a way down no new entry for this long
         "CRISSA_KNEES_SPEECH_GAP_S": 4.0,     # a gap in speech longer than this ends a reading
         # 12-14, his live words: "does not need to be for entire reading, just a shift of position during reading to last random lengths but to end
         # at any tool call or even just change of subject really. It is a repose of variable length and only long if task doesnt change".
         # A REPOSE: each way up draws a stay length from STAY_MIN_S to MAX_STAY_S (leaning short, see _pick_stay; 300 = his maximum, never above);
         # when it is up she comes down at the next loop end even if the reading goes on. It ends early at a tool call, at a NEW TURN of the person's
         # (their listening is over: the exit comes once it is dispatched), or when the reading goes quiet (1 to 3 reading passes, random per quiet;
         # an explicitly SET CRISSA_KNEES_PAUSE_LOOPS pins it exactly; an explicitly set MAX_STAY_S with no STAY_MIN_S pins the stay exactly).
         "CRISSA_KNEES_PAUSE_LOOPS_MIN": 1.0, "CRISSA_KNEES_PAUSE_LOOPS_MAX": 3.0, "CRISSA_KNEES_STAY_MIN_S": 120.0,
         "CRISSA_KNEES_MOVE_WAIT_S": 60.0}      # a pending move nobody armed (a voice that never asks the lift-hold) is done between lines after this
# THE REPOSE AS ONE MORE FLOURISH (12-14, his words: "it is really meant as a long flourish during or not during talking no different than a back
# stretch. Just a natural repose position she occasionally enjoys during casual times"). On (default, with the rule on): the entry is the flourish
# dealer's own cadence, at the moment it would deal a flourish, with a weight of its own, speaking or not; off = the old 30 s of voice trigger.
AS_FLOURISH = "CRISSA_KNEES_AS_FLOURISH"
WEIGHT = "CRISSA_KNEES_WEIGHT"             # chance, when a flourish is due on the desk hub, that this is the one dealt (default: 1 / the casual flourishes on the hub)
ENTER_ON_AIR = "CRISSA_KNEES_ENTER_ON_AIR"  # default 0 (his Wall decides after a real run): may a way up begin under her voice, at a piece start
TOOL_QUIET_S = 60.0                        # no entry within this long of a tool call (a tool job is running or has just run)


def _flag(name: str, default: str, env: dict | None = None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(name, default)).strip().lower() not in ("0", "false", "no", "off", "")


def new_turn_exit(env: dict | None = None) -> bool:
    """CRISSA_KNEES_NEW_TURN_EXIT (default 0, his ruling 12-16 / 12-23: the pose is a stay of a few minutes and the agent answers FROM it; a new turn
    is NOT a way down). 1 = a new turn of the person's ends the pose, as build 29 had it (0ef39d022). Every other exit is untouched."""
    e = os.environ if env is None else env
    return str(e.get("CRISSA_KNEES_NEW_TURN_EXIT", "0")).strip().lower() not in ("0", "false", "no", "off", "")


def move_at_piece(env: dict | None = None) -> bool:
    """CRISSA_KNEES_MOVE_AT_PIECE (default on): the way up / way down under her voice is done at a piece start, never mid-line. Off = at a loop end as before."""
    return _flag("CRISSA_KNEES_MOVE_AT_PIECE", "1", env)


ARMED_UNDER_VOICE = "CRISSA_KNEES_ARMED_MOVE_UNDER_VOICE"


def armed_move_under_voice_on(env: dict | None = None) -> bool:
    """(12-18) CRISSA_KNEES_ARMED_MOVE_UNDER_VOICE, default on: an armed way down is taken at once even while she speaks (a recovery's or a job's move has
    no leave reason of the rule's own). 0 = as before (taken only with a leave reason, or once she is quiet)."""
    return _flag(ARMED_UNDER_VOICE, "1", env)


def as_flourish(env: dict | None = None) -> bool:
    return _flag(AS_FLOURISH, "1", env)


def enter_on_air(env: dict | None = None) -> bool:
    return _flag(ENTER_ON_AIR, "0", env)


# THE POSE INSIDE A CONVERSATION (12-14, found on his live test: 'i do not see the knees rolling at all'; the pose had never been dealt while the session was
# open, and the session is open for as long as he talks with her): in an OPEN session the pose alone is exempt from the flourish hold, at a QUIET moment: no
# line of hers on the air, he has not been heard for SESSION_QUIET_S, no tool call near, the cooldown over, Secure + Casual clips On. A turn of the player's
# last-heard stamp (KneesPose.voice_at, fed by the player from the ear's voice activity and the bridge's dispatch flag) tells it; no stamp = never dealt.
IN_SESSION = "CRISSA_KNEES_IN_SESSION"
SESSION_QUIET = "CRISSA_KNEES_SESSION_QUIET_S"


def in_session_on(env: dict | None = None) -> bool:
    """CRISSA_KNEES_IN_SESSION (default 1; 0 = the pose is dealt only outside a conversation, as before)."""
    return _flag(IN_SESSION, "1", env)


def session_quiet_s(env: dict | None = None) -> float:
    e = os.environ if env is None else env
    try:
        return max(0.0, float(e.get(SESSION_QUIET, 20.0)))
    except (TypeError, ValueError):
        return 20.0


def weight(n_casual: int, env: dict | None = None) -> float:
    e = os.environ if env is None else env
    if WEIGHT in e:
        try:
            return min(1.0, max(0.0, float(e[WEIGHT])))
        except (TypeError, ValueError):
            pass
    return 1.0 / max(1, int(n_casual))


# THE GLANCE (12-14, his words: "a loop she looks at screen is better for reading ... glancing down follows our vector better ... alternate in one with
# glance occasionally"): while she SPEAKS in the pose the loop is the multitask one (eyes at the screen; its pose set's still has the eyes down) and, one
# loop pass in GLANCE_EVERY (default 4, drawn at random, never two in a row; 0 = never), the listen loop (eyes up, the other still). Changes only at a loop end.
GLANCE = "CRISSA_KNEES_GLANCE_EVERY"


def glance_every(env: dict | None = None) -> int:
    e = os.environ if env is None else env
    try:
        return max(0, int(float(e.get(GLANCE, 4))))
    except (TypeError, ValueError):
        return 4


# THE VOICE WAITS WHILE SHE PULLS BACK (12-14, his words: "we need to pause while she pulls back"): a line that BEGINS while the way up (or the reversed way
# down) is on the glass holds its first word until the film ends (GET /v1/lift-hold answers hold with the film's remaining time as its cap, for this case
# only). Default on with the rule; off = today (the voice runs under the film). The person's words end the hold at once (the player answers no hold while
# the conversation flag is set, and a cancelled draft kills the speaking process).
HOLD_VOICE = "CRISSA_KNEES_HOLD_VOICE_ON_WAY_UP"


def hold_voice_on(env: dict | None = None) -> bool:
    return _flag(HOLD_VOICE, "1", env)


STAY_CEILING_S = 300.0                     # his five minutes: no dial lifts the stay above it


# THE EXIT (12-14, his live words: "maybe we should cut the reverse transition, it did not look right"): how she leaves the pose at the end of a loop.
#   reverse (the default until he picks): the way-down film (the way up played backwards)
#   melt:    the player's own dissolve (the connection fade, 0.5 s) from the loop's last frame to the desk loop; no film is made or taken in
#   cut:     straight to the desk loop (what Casual Off does today)
# In melt and cut the drawn head paints nothing on the exit (the way-down slide's rule: her film shows).
WAY_DOWN = "CRISSA_KNEES_WAY_DOWN"
MELT_DIAL = "CRISSA_KNEES_MELT_S"          # the melt's length, 0.2 to 2.0 s (default 0.5, the player's connection fade)


def way_down_mode(env: dict | None = None) -> str:
    e = os.environ if env is None else env
    v = str(e.get(WAY_DOWN, "reverse")).strip().lower()
    return v if v in ("reverse", "melt", "cut") else "reverse"


def melt_s(env: dict | None = None) -> float:
    e = os.environ if env is None else env
    try:
        return min(2.0, max(0.2, float(e.get(MELT_DIAL, 0.5))))
    except (TypeError, ValueError):
        return 0.5


# THE MOVE STARTS AT ONCE (12-14, the foreman's rule after the reading proof: the silence at a move was 16 s reverse / 10 s melt, 9.2 s of it waiting for the loop's end):
# at the armed piece seam the film starts at once, entered by a SHORT MELT from wherever the loop is (the loops move little; the film's first picture is their anchor).
MOVE_NOW = "CRISSA_KNEES_MOVE_NOW"          # default 1; 0 = the move waits for the loop's end (as before)
ENTRY_MELT = "CRISSA_KNEES_ENTRY_MELT_S"    # the dissolve into the film, 0.1 to 1.5 s, default 0.4
MOVE_WAIT = "CRISSA_KNEES_MOVE_WAIT_S"      # a pending move nobody armed within this many seconds is done at the next moment no line is on the air (default 60)


LEAVE_FOR_JOB = "CRISSA_KNEES_LEAVE_FOR_JOB"
DROP_TAIL = "CRISSA_KNEES_DROP_TAIL"


def leave_for_job_on(env: dict | None = None) -> bool:
    """(12-14) a document job's hold ends the pose at once (default 1; 0 = the old way: the pose ends at its next loop end by the tool-call rule)."""
    return _flag(LEAVE_FOR_JOB, "1", env)


def drop_tail_on(env: dict | None = None) -> bool:
    """(12-14) a move that starts closes the old line's tail on the drawn head (its last tail picture was offered on the new film and refused)."""
    return _flag(DROP_TAIL, "1", env)


LOOP_HOLD = "CRISSA_KNEES_LOOP_HOLD_ON_AIR"


def hold_loop_on_air(cur: str, want, keys: dict, on_air: bool, env: dict | None = None) -> bool:
    """(12-15, his: 'rest face covering speech') a seam that would only CHANGE LOOP inside the pose (read -> multitask 'pose: speaking', or a glance up) never
    happens while a line is on air or announced: the loop goes round again and the change waits for a seam with no line (a piece boundary). A move OUT of the
    set (the way down, a flourish) is never held here. CRISSA_KNEES_LOOP_HOLD_ON_AIR, default 1; 0 = today."""
    if not _flag(LOOP_HOLD, "1", env) or not on_air or want is None or want == cur:
        return False
    loops = (keys.get("listen"), keys.get("read"), keys.get("multitask"))
    return cur in loops and want in loops


def move_now_on(env: dict | None = None) -> bool:
    return _flag(MOVE_NOW, "1", env)


def entry_melt_s(env: dict | None = None) -> float:
    e = os.environ if env is None else env
    try:
        return min(1.5, max(0.1, float(e.get(ENTRY_MELT, 0.4))))
    except (TypeError, ValueError):
        return 0.4


def switch_on(env: dict | None = None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(SWITCH, "0")).strip().lower() in ("1", "true", "yes", "on")


def dial(name: str, env: dict | None = None) -> float:
    e = os.environ if env is None else env
    try:
        return max(0.0, float(e.get(name, DIALS[name])))
    except (TypeError, ValueError):
        return float(DIALS[name])


class KneesPose:
    """State for one player. observe() every frame; next() at every clip end; note_tool() at a tool call."""

    def __init__(self, keys: dict | None = None, rng: "random.Random | None" = None) -> None:
        self.keys = dict(KEYS if keys is None else keys)
        self.rng = rng if rng is not None else random.Random()      # injectable: a seeded Random keeps a test or the bench exact
        self.listening = False
        self.glanced = False
        self.dealt = False
        self.absorbed_at = 0.0
        self.move: str | None = None               # (12-14) a move decided under her voice: 'up' | 'down', done at a piece start (armed by the player), never mid-line
        self.move_why = ""
        self.move_since: float | None = None       # when the pending move was decided (a move nobody arms within MOVE_WAIT_S is done between lines)
        self.handouts = 0                          # pieces handed out in this reading (the entry under a reading draws from the second on)
        self.armed = False                         # the player has a line that waits for the move (its lift-hold ask said so)                     # a turn heard before this is answered FROM the pose (it arrived during the way up); it does not end the pose
        self.voice_at: float | None = None         # (12-14) the player's stamp of the last time HE WAS HEARD (voice activity or a turn on its way); None = unknown (no deal in a session)
        self.heard_at = 0.0                        # the last time the person was being listened to (the conversation flag)
        self.session_open_at = 0.0                 # (12-14 wake fault) when the conversation flag last went up: a quiet is never counted from before it
        self._conv_prev = False
        self.line_until = 0.0                      # (12-14 wake fault) a line of hers is waiting or on the air until this time (an announced line's end)
        self.pause_target: int | None = None       # reading-loop passes of this quiet (picked at the first quiet pass)
        self.stay_cap: float | None = None         # the longest stay of this pose (picked at its way up)
        self.speech_since: float | None = None
        self.last_speech: float = 0.0
        self.last_tool: float = 0.0
        self.entered_at: float | None = None      # when the way up was asked
        self.left_at: float | None = None         # when the way down was asked
        self.read_passes = 0                      # reading-loop passes while paused
        self.why = ""

    # ---- what the player tells us -----------------------------------------------------------------------------------
    def observe(self, now: float, speaking: bool, env: dict | None = None, conversation: bool = False) -> None:
        if conversation:
            self.heard_at = now
            if not self._conv_prev:
                self.session_open_at = now             # the session just opened (a wake after any idle)
        self._conv_prev = bool(conversation)
        if speaking:
            if self.speech_since is None or now - self.last_speech > dial("CRISSA_KNEES_SPEECH_GAP_S", env):
                self.speech_since = now
            self.last_speech = now
        elif self.speech_since is not None and now - self.last_speech > dial("CRISSA_KNEES_SPEECH_GAP_S", env):
            self.speech_since = None

    def note_line(self, now: float, end: float | None = None) -> None:
        """(12-14 wake fault) a line of hers is announced (waiting to be spoken): pending until `end`, or until cancelled when no end is known (a 60 s fuse)."""
        e = float(end) if end is not None else float(now) + 60.0
        self.line_until = max(float(self.line_until), e)

    def line_cancelled(self) -> None:
        self.line_until = 0.0

    def line_pending(self, now: float) -> bool:
        """A line of hers is waiting to be spoken or is being spoken: no pose is dealt (a way up has no mouth under a playing voice)."""
        return now < float(self.line_until)

    def _quiet_since(self) -> float | None:
        """The LATEST of: the last word heard from anyone, the session's open, the end of her last line (spoken or announced). None = the heard stamp is unknown."""
        if self.voice_at is None:
            return None
        return max(float(self.voice_at), float(self.session_open_at), float(self.line_until))

    def _he_quiet(self, now: float, env: dict | None = None) -> bool:
        """(12-14) the quiet has lasted SESSION_QUIET_S, counted from the latest of the last word heard, the session's open and the end of her last line
        (an unknown stamp is not quiet)."""
        q = self._quiet_since()
        return q is not None and now - q >= session_quiet_s(env)

    def _session_deal_ok(self, now: float, speaking: bool, env: dict | None = None) -> bool:
        """(12-14) an open session lets the pose be dealt now: no line of hers on the air (nor one that ended within the quiet), he is quiet."""
        return bool(in_session_on(env) and not speaking and self._he_quiet(now, env)
                    and now - self.last_speech >= session_quiet_s(env))

    def _pick_pause(self, env: dict | None = None) -> int:
        e = os.environ if env is None else env
        if "CRISSA_KNEES_PAUSE_LOOPS" in e:                         # set = pinned exactly, as before
            return max(1, int(dial("CRISSA_KNEES_PAUSE_LOOPS", env)))
        lo = max(1, int(round(dial("CRISSA_KNEES_PAUSE_LOOPS_MIN", env))))
        hi = max(lo, int(round(dial("CRISSA_KNEES_PAUSE_LOOPS_MAX", env))))
        return self.rng.randint(lo, hi)

    def _pick_stay(self, env: dict | None = None) -> float:
        """Leans short ("only long if task doesnt change"): lo + (hi - lo) * u**3, u uniform: mean about 108 s, two thirds under two minutes,
        one in ten over four minutes. A set MAX_STAY_S with no STAY_MIN_S is the old exact dial: that many seconds."""
        e = os.environ if env is None else env
        hi = min(STAY_CEILING_S, dial("CRISSA_KNEES_MAX_STAY_S", env))
        if "CRISSA_KNEES_MAX_STAY_S" in e and "CRISSA_KNEES_STAY_MIN_S" not in e:
            return hi
        lo = min(hi, dial("CRISSA_KNEES_STAY_MIN_S", env))
        return lo + (hi - lo) * self.rng.random() ** 3

    def note_tool(self, now: float) -> None:
        self.last_tool = now

    def long_reading(self, now: float, env: dict | None = None) -> bool:
        return self.speech_since is not None and now - self.speech_since >= dial("CRISSA_KNEES_LONG_READ_S", env)

    # ---- the library -----------------------------------------------------------------------------------------------------
    def available(self, graph) -> bool:
        """All five clips are in this library and may be on the wall. Anything less = the rule does nothing at all."""
        try:
            return all(k in graph.clips and graph.compose_ok(k) for k in self.keys.values())
        except Exception:  # noqa: BLE001
            return False

    def in_pose(self, key: str) -> bool:
        return key in (self.keys["listen"], self.keys["read"], self.keys["multitask"])

    # ---- the seam --------------------------------------------------------------------------------------------------------
    def next(self, now: float, cur: str, graph, *, secure: bool, casual_on: bool, speaking: bool, conversation: bool,
             env: dict | None = None, due: bool = False, n_casual: int = 0) -> tuple[str | None, bool]:
        """Called when clip `cur` has just ended. Returns (key, owned): owned False = the rule has nothing to say (the caller does what it
        always did); owned True = the pose decides this seam: play `key` (the same key = the loop goes round again)."""
        try:
            return self._next(now, cur, graph, secure, casual_on, speaking, conversation, env, due, n_casual)
        except Exception:  # noqa: BLE001
            return None, False

    def _next(self, now, cur, graph, secure, casual_on, speaking, conversation, env, due=False, n_casual=0):
        if not self.available(graph):
            return None, False
        k = self.keys
        if not switch_on(env):                     # switched off while in the pose: the way down at this loop end, then nothing
            if cur == k["up"] or self.in_pose(cur):
                self.left_at, self.why = now, "switch off"
                return k["down"], True
            return None, False
        ok = bool(secure and casual_on)
        self.listening = bool(conversation)
        if cur == k["down"]:                       # back at the desk anchor: normal again
            self.move, self.armed = None, False
            self.entered_at = None
            self.read_passes = 0
            self.pause_target = None
            self.stay_cap = None
            if self.left_at is None:
                self.left_at = now
            return None, False
        if cur == k["up"] or self.in_pose(cur):    # on the stable position
            if self.entered_at is None:
                self.entered_at = now
            if cur == k["up"] and self.heard_at > self.entered_at:
                self.absorbed_at = self.heard_at       # he asked while the way up played: the answer is spoken from the pose; the pose ends later by its own rule
            why = self._leave_reason(now, ok, env)
            if why is None and cur == k["read"] and not (speaking or conversation) and not self.dealt:   # a dealt repose ends by its own length, not by quiet
                self.read_passes += 1
                if self.pause_target is None:              # the first quiet pass: this quiet's length is picked now, anew each time
                    self.pause_target = self._pick_pause(env)
                if self.read_passes >= self.pause_target:
                    why = "paused for %d reading passes" % self.read_passes
            elif cur != k["read"] or speaking or conversation:
                self.read_passes = 0
                self.pause_target = None
            if why is not None and speaking and ok and move_at_piece(env):
                # (12-14, his: 'pose will not leave mid-reading ... a pause at a period or a paragraph') a way down never plays under a line: it is
                # decided now and done at a piece start (a sentence end), when the player says a line waits for it
                if self.move != "down":
                    self.move, self.move_why = "down", why
                why = None
                if self.armed:
                    why = self.move_why
            elif why is None and self.move == "down" and not speaking:
                why = self.move_why or "voice over"     # the reading ended before a piece start: the quiet exit
            elif why is None and self.move == "down" and self.armed and armed_move_under_voice_on(env):
                # (12-18 17:57, his 'weird face') a way down decided by someone else (the compute recovery, a document job, a desk-drawn piece) and ARMED
                # (a line waits for it) has no leave reason of the rule's own: it is taken now, speaking or not. Before, it was answered 'pose: speaking'
                # and the glass stayed in the pose while house-speak drew every later piece for the desk (refused there: a closed mouth under her voice)
                why = self.move_why or "armed"
            if why is not None:
                self.left_at, self.why = now, why
                self.move, self.armed = None, False
                return k["down"], True
            if speaking:
                want = k["multitask"]
                g = glance_every(env)
                if g > 0 and not self.glanced and not conversation and self.rng.randrange(g) == 0:
                    want = k["listen"]                 # an occasional glance up at him
                self.glanced = want == k["listen"]
            elif conversation:
                want = k["listen"]
            else:
                want = k["read"]
            if not speaking:
                self.glanced = False
            self.why = "pose: " + ("speaking" if speaking else "listening" if conversation else "paused")
            return want, True
        # any other clip: the pose is not on. A way in only from the desk anchor, on a long reading, with every condition held.
        self.entered_at = None
        self.read_passes = 0
        self.pause_target = None
        defer = False
        if as_flourish(env):
            # the flourish dealer's turn: only when it would deal (`due`), a draw against the knees' weight, never under her voice unless allowed
            # (job B), never in a conversation's listening, never near a tool call
            if self.move == "up":
                if not ok or conversation or not speaking:      # the reading stopped or he spoke: no longer a move under a line
                    self.move, self.armed = None, False
                    if conversation or not ok or not due:
                        return None, False
                elif not self.armed:
                    return None, False                           # decided; waits for a piece start
            else:
                if self.line_pending(now):                       # (12-14 wake fault) a line is waiting or on the air: never a pose under it
                    return None, False
                sess = bool(conversation and self._session_deal_ok(now, speaking, env))     # (12-14) an open session, at a quiet moment: the pose alone is exempt
                if not ok or not (due or sess) or (conversation and not sess) or (speaking and not enter_on_air(env)):
                    return None, False
                if self.last_tool and now - self.last_tool < TOOL_QUIET_S:
                    return None, False
                if self.rng.random() >= weight(n_casual, env):
                    return None, False
                defer = bool(speaking and move_at_piece(env))   # (12-14) a way up under her voice: done at a piece start, not at this loop end
        elif not ok or not self.long_reading(now, env):
            return None, False
        if graph.hub_after(cur) != graph.start(k["up"]):
            self.move, self.armed = None, False
            return None, False
        if self.left_at is not None and now - self.left_at < dial("CRISSA_KNEES_COOLDOWN_S", env):
            self.move, self.armed = None, False
            return None, False
        if defer:
            self.move, self.move_why, self.armed = "up", "flourish dealt", False
            return None, False
        self.move, self.armed = None, False
        self.entered_at, self.left_at, self.why = now, None, ("flourish dealt" if as_flourish(env) else "long reading")
        self.dealt = as_flourish(env)              # entered as a flourish: no quiet exit (no reading to end), its own length rules
        self.stay_cap = self._pick_stay(env)       # this pose's longest stay, random (never above his five minutes)
        self.pause_target = None
        self.speech_since = None                   # one reading, one entry
        return k["up"], True

    def move_overdue(self, now: float, air: bool, env: dict | None = None) -> bool:
        """(12-14) a pending move that no piece armed within MOVE_WAIT_S (a voice that never asks the lift-hold: not house-speak) is done at the next moment no
        line is on the air (`air` False), never under a voice. Asked every frame while a move is pending; arms the move itself when overdue."""
        if self.move is None:
            self.move_since = None
            return False
        if self.move_since is None:
            self.move_since = now
        if self.armed or air:
            return False
        if now - self.move_since >= dial("CRISSA_KNEES_MOVE_WAIT_S", env):
            self.armed = True
            return True
        return False

    def entry_draw(self, now: float, cur: str, graph, *, secure: bool, casual_on: bool, speaking: bool, conversation: bool, n_casual: int = 1,
                   env: dict | None = None) -> bool:
        """(12-14, CRISSA_KNEES_ENTER_ON_AIR=1) THE ENTRY UNDER A READING HAS ITS OWN MOMENT: at each piece hand-out of a reading, from the second piece on, one draw
        against the knees' weight (Secure + Casual clips On + the cooldown + no tool call near, as at idle): a hit marks 'way up at this piece's start' (the piece
        handed out now is drawn from the pose still; the voice is held for the melt and the film). The flourish dealer is not touched. True = a move up is marked."""
        try:
            if not (switch_on(env) and as_flourish(env) and enter_on_air(env) and move_at_piece(env)):
                return False
            if not speaking:
                self.handouts = 1                        # the first piece of a reading is handed out before her voice is on the air
                return False
            self.handouts += 1
            if self.handouts < 2 or self.move is not None or not (secure and casual_on):
                return False
            if conversation and not (in_session_on(env) and self._he_quiet(now, env)):     # (12-14) an open session no longer refuses, when he is quiet
                return False
            if not self.available(graph) or cur in self.keys.values() or self.in_pose(cur):
                return False
            if self.last_tool and now - self.last_tool < TOOL_QUIET_S:
                return False
            if self.left_at is not None and now - self.left_at < dial("CRISSA_KNEES_COOLDOWN_S", env):
                return False
            if graph.hub_after(cur) != graph.start(self.keys["up"]):
                return False
            if self.rng.random() >= weight(n_casual, env):
                return False
            self.move, self.move_why, self.armed, self.move_since = "up", "entry at a piece start", False, now
            return True
        except Exception:  # noqa: BLE001
            return False

    def arm(self) -> bool:
        """The player has a line that waits for the move (a piece start): the next loop end plays the film. False = nothing to move."""
        if self.move is None:
            return False
        self.armed = True
        return True

    def _leave_reason(self, now: float, ok: bool, env) -> str | None:
        if not ok:
            return "Secure or Casual clips dropped"
        if self.entered_at is not None and self.last_tool > self.entered_at:
            return "first tool call"
        if new_turn_exit(env) and self.entered_at is not None and self.heard_at > max(self.entered_at, self.absorbed_at) and not self.listening:
            return "new turn"
        cap = self.stay_cap if self.stay_cap is not None else min(STAY_CEILING_S, dial("CRISSA_KNEES_MAX_STAY_S", env))
        if self.entered_at is not None and now - self.entered_at >= cap:
            return "repose over"
        return None
