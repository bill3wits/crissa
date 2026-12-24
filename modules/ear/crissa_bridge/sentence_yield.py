"""THE SENTENCE YIELD (build 30, 12-19): she lets him finish, at the sentence boundary, where a person does it.

HIS WORDS 12-19, after a live session: "she starts new sentences when I am speaking. Usually we swallow a loaded sentence
until the other person finishes. Then 'Got it. I was going to say...'". Earlier the same morning: "interruptions still a
problem", "tricky i know with turns", "She will not stop her work or can't i guess".

WHY NOT THE MIC HOLD. The mic hold (mic_hold.py) stops her voice at the first speech frame, in the middle of a sentence. On
his Wall it is report-only by his 12-18 word ("only her name or stop stops her"). This rule never cuts sound. It acts only
where a sentence of her answer is about to START.

THE RULE.
  1. WHEN. Before the bridge starts the next sentence (piece) of an answer, and before the first one, it asks: is somebody
     else's voice on the microphone right now, by the ear's own evidence? The evidence is the notice the ear sends at the
     first speech frame over her line (phase "mic_on" of /v1/barge, the same one the mic hold reads): its basis must be
     "learned" (her echo level learned on this machine) and the ear must not call the frame her own voice; the end report
     of that voice has not come, and the ear's live mic stamp (voice_at, the one the start-on-quiet wait reads) is not stale.
     Also: a conversation is open, the line is one of this bridge's answer lines, an answer is in hand, her work warning is
     not on the air, no mic hold holds her, no pause of the mic hold is in flight, and the answer is not a reading.
     If yes: the sentence is NOT started. It is swallowed (kept, not spoken). A sentence already on the air is finished.
  2. WHILE HELD her face is listening as between turns (nothing is started, so nothing is drawn), and the rest of the answer
     and any work in hand are KEPT: nothing here moves the cancel token. The prespoken rest (round 26, which plays by itself
     when the clause before it ends) is dropped unheard at the notice, so it cannot start on its own. A cap ends the wait
     (EAR_BRIDGE_SENTENCE_YIELD_MAX_S, 8): at the cap she goes on.
  3. WHEN HE HAS FINISHED his words are routed with the existing mic_hold route() (no new judge) and, for a remark to her,
     the existing three-word judge (over_line.decide):
       her name / a stop word ..... today's road, unchanged (she stays stopped; the swallowed rest goes with the cut)
       JOIN (his turn goes on) .... today's continuation road: the swallowed answer is dropped, the whole turn asked again
       judge STOP ................. the swallowed rest is dropped; his ask is answered
       judge PAUSE ................ the swallowed rest is dropped; she stays quiet, nothing asked
       judge CONTINUE, an acknowledgement (ack_only, a backchannel) ... "Got it. I was going to say," and the swallowed
                                    sentence from its first word, then the rest; a CONTINUE ask is answered after
       judge IGNORE, not to her (another voice, her own words, a listener's word), no words (a cough) ... she goes on with
                                    the swallowed sentence plainly, without "Got it."
  4. SWITCH EAR_BRIDGE_SENTENCE_YIELD = 0 | report | 1. Code default "report": it logs `sentence_yield` rows (would hold,
     waited_s where it can be known, the outcome it would have taken) and changes nothing. "1" acts. "0" is silent: exactly
     today's call sequence.

Pure state and rules are here; the speak-path gate and the turn intercept are in ear_bridge.py (_sentence_yield_gate,
_sentence_yield_turn).
"""
from __future__ import annotations

import os
import threading
import time

from . import mic_hold

RESUME_WORDS = "Got it. I was going to say,"        # his words 12-19; one constant, said once per held stretch
ONSET_MAX_S = 45.0          # a voice whose end report never came is not 'on the microphone' for ever (mic_hold.HELD_MAX_S)
VOICE_STALE_S = 2.0         # the ear's live voice stamp older than this: the voice has stopped (no end report seen)
DECODE_WAIT_S = 4.0         # after his end report with words: the decode is awaited this long at a boundary
TURN_ARRIVE_S = 0.8         # grace after bare-metal mic_in_use clears so the poll thread delivers his decoded turn


def mode(env=None) -> str:
    """'0' | 'report' | '1'. Code default 'report' (a new gate ships report-only)."""
    e = os.environ if env is None else env
    v = str(e.get("EAR_BRIDGE_SENTENCE_YIELD", "report")).strip().lower()
    if v in ("1", "true", "yes", "on"):
        return "1"
    if v in ("0", "false", "no", "off", ""):
        return "0"
    return "report"


def _f(name: str, default: float, env=None) -> float:
    e = os.environ if env is None else env
    try:
        return float(e.get(name, "") or default)
    except ValueError:
        return default


def max_s(env=None) -> float:
    return max(1.0, _f("EAR_BRIDGE_SENTENCE_YIELD_MAX_S", 8.0, env))


def judge_s(env=None) -> float:
    """How much longer than the cap a verdict in flight is awaited (his words are in, the judge is asking her model)."""
    return max(1.0, _f("EAR_BRIDGE_SENTENCE_YIELD_JUDGE_S", 6.0, env))


# the outcome words (what the waiting sentence does)
PLAIN = "plain"        # she goes on with the swallowed sentence, without "Got it."
GOT_IT = "got_it"      # "Got it. I was going to say," + the swallowed sentence
DROP = "drop"          # the swallowed rest is dropped (the turn moved: stop, join, his ask)
PASS = "pass"          # her name / a stop word: today's road decides (she stays stopped if it cuts her)


class Gate:
    """The ear's evidence of a voice over her line, the one hold in flight, and the report-mode would-hold."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.onset: dict = {}        # {"id", "ts", "at", "ended", "turn", "end_at", "basis"}
        self.hold: dict = {}         # {"id", "at", "words_at", "judging", "outcome", "why", "state"}
        self.would: dict = {}        # report mode: {"id", "at"}
        self.route = mic_hold.Holds()   # route() only: its own instance, so the mic hold's own state is never touched
        self.unsaid: dict = {}       # {"piece", "at"}: a swallowed piece the turn dropped (aired_part says none of it)

    # -- the ear's notices ------------------------------------------------------------------------------------------
    def note_onset(self, eid: str, body: dict, now: float | None = None) -> bool:
        """The ear's first speech frame of a voice over her line. True = it counts as somebody else's voice (basis
        "learned", not her own echo); anything else never holds."""
        now = time.time() if now is None else float(now)
        body = body or {}
        we = body.get("would_echo")
        echo = bool(body.get("echo") if we is None else we)
        ok = (not echo) and str(body.get("basis") or "") == "learned" and bool(eid)
        with self._lock:
            if ok:
                try:
                    ts = float(body.get("onset_ts")) if body.get("onset_ts") is not None else now
                except (TypeError, ValueError):
                    ts = now
                self.onset = {"id": str(eid), "ts": ts, "at": now, "ended": False, "turn": False, "end_at": 0.0,
                              "basis": body.get("basis")}
        return ok

    def note_end(self, eid: str, turn: bool, now: float | None = None) -> bool:
        """The ear's end report. True = it ended the voice on record."""
        now = time.time() if now is None else float(now)
        with self._lock:
            if self.onset and str(self.onset.get("id")) == str(eid):
                self.onset.update(ended=True, turn=bool(turn), end_at=now)
                return True
        return False

    def voice_now(self, now: float | None = None, status: dict | None = None,
                  mic_flag: dict | None = None) -> tuple[bool, str]:
        """(active, why): somebody else's voice is on the microphone now (bare-metal mic-in-use flag OR ear mic_on
        notice), or his words are in the decode."""
        now = time.time() if now is None else float(now)
        if mic_flag is not None:
            busy, mwhy = _mic_flag_busy(mic_flag, now)
            if busy:
                return True, "mic_" + mwhy
        with self._lock:
            o = dict(self.onset)
        if not o:
            return False, "no_voice"
        if not o.get("ended"):
            if now - float(o.get("at") or 0) > ONSET_MAX_S:
                return False, "onset_stale"
            va = _voice_at(status)
            if va is not None and now - va > VOICE_STALE_S and now - float(o.get("at") or 0) > VOICE_STALE_S:
                return False, "voice_gone"
            return True, "voice_on_the_mic"
        if o.get("turn") and now - float(o.get("end_at") or 0) <= DECODE_WAIT_S and not self._routed(o.get("id")):
            return True, "words_in_decode"
        return False, "voice_ended"

    def _routed(self, eid) -> bool:
        with self._lock:
            return bool(self.hold.get("id") == str(eid) and self.hold.get("outcome"))

    # -- the hold ---------------------------------------------------------------------------------------------------
    def hold_start(self, eid: str, *, answer_first, turn: dict, now: float | None = None, state: str = "held",
                   piece: str = "", inline: bool = False, announce: bool = False) -> dict:
        now = time.time() if now is None else float(now)
        with self._lock:
            self.hold = {"id": str(eid), "at": now, "words_at": 0.0, "judging": False, "outcome": None, "why": "",
                         "state": state, "piece": str(piece or ""), "inline": bool(inline),
                         "announce": bool(announce)}
            h = dict(self.hold)
        self.route.clear()
        self.route.start(str(eid), onset_ts=(self.onset or {}).get("ts"), at=now,
                         answer={"first": answer_first, "end": None} if answer_first is not None else None, turn=turn or {})
        return h

    def holding(self) -> bool:
        with self._lock:
            return bool(self.hold) and self.hold.get("state") == "held" and not self.hold.get("outcome")

    def current(self) -> dict:
        with self._lock:
            return dict(self.hold)

    def words_in(self, now: float | None = None, judging: bool = False) -> None:
        with self._lock:
            if self.hold:
                self.hold["words_at"] = time.time() if now is None else float(now)
                self.hold["judging"] = bool(judging)

    def settle(self, outcome: str, why: str = "") -> None:
        with self._lock:
            if self.hold and not self.hold.get("outcome"):
                self.hold.update(outcome=outcome, why=why, judging=False)

    def end_hold(self, state: str = "done") -> dict:
        with self._lock:
            self.hold["state"] = state
            h = dict(self.hold)
        self.route.clear()
        return h

    def clear(self) -> None:
        with self._lock:
            self.onset, self.hold, self.would, self.unsaid = {}, {}, {}, {}
        self.route.clear()

    # -- the swallowed piece the turn dropped -------------------------------------------------------------------------
    def mark_unsaid(self, piece: str, now: float | None = None) -> None:
        with self._lock:
            self.unsaid = {"piece": str(piece or "").strip(), "at": time.time() if now is None else float(now)}

    def take_unsaid(self, piece: str, now: float | None = None) -> bool:
        """True once for the swallowed piece the turn dropped: none of it was said, whatever the clock says."""
        now = time.time() if now is None else float(now)
        with self._lock:
            u = self.unsaid
            if u and u.get("piece") and str(piece or "").strip().endswith(u["piece"]) and now - float(u.get("at") or 0) < 60:
                self.unsaid = {}
                return True
        return False

    # -- report mode ------------------------------------------------------------------------------------------------
    def would_start(self, eid: str, now: float | None = None) -> bool:
        """First would-hold of this voice: True once per voice (so a long voice is one row, not one per sentence)."""
        now = time.time() if now is None else float(now)
        with self._lock:
            if self.would.get("id") == str(eid):
                return False
            self.would = {"id": str(eid), "at": now}
            return True

    def would_current(self) -> dict:
        with self._lock:
            return dict(self.would)


def _voice_at(status: dict | None):
    if not status:
        return None
    try:
        va = float(status.get("voice_at") or 0.0)
    except (TypeError, ValueError):
        return None
    return va or None


def _mic_flag_busy(mic_flag: dict | None, now: float) -> tuple[bool, str]:
    """Read bare-metal mic-in-use state dict via lib/mic_in_use.is_busy. Never raises."""
    if not isinstance(mic_flag, dict) or not mic_flag:
        return False, "no_flag"
    try:
        import sys
        from pathlib import Path
        lib = str(Path(__file__).resolve().parents[3] / "lib")
        if lib not in sys.path:
            sys.path.insert(0, lib)
        import mic_in_use as M
        busy, why, _ = M.is_busy(mic_flag, now=now)
        return bool(busy), str(why)
    except Exception:  # noqa: BLE001
        return False, "error"


def mic_eid(mic_flag: dict | None, now: float | None = None) -> str:
    """Stable episode id for a bare-metal mic stretch when no mic_on id exists (dedups report rows per speech burst)."""
    t = time.time() if now is None else float(now)
    st = mic_flag if isinstance(mic_flag, dict) else {}
    va = float(st.get("voice_at") or st.get("last_in_use_at") or t)
    # bucket to 5 s stretch if voice_at moves slightly during one utterance
    return "mic:%d" % int(va // 5.0)


def outcome_for_route(act: str, why: str) -> str:
    """What the route() of mic_hold means here (before any model judge): the outcome word, or "judge"."""
    if act == "pass":
        return PASS
    if act == "join":
        return DROP
    if act == "aside":
        return GOT_IT if why == "ack_only" else PLAIN
    return "judge"


def outcome_for_judge(action: str) -> str:
    """The three-word judge's action -> the outcome word. CONTINUE: Got it, and his ask after; STOP / PAUSE drop the rest."""
    a = str(action or "").upper()
    if a == "CONTINUE":
        return GOT_IT
    if a in ("STOP", "PAUSE"):
        return DROP
    return PLAIN


def resume_text(text: str) -> str:
    return RESUME_WORDS + " " + str(text or "").lstrip()


GATE = Gate()
