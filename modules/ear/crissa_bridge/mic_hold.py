"""MIC IN USE HOLDS HER (build 30, 12-16): the bridge's half.

His words 12-16 ~14:20: "she keeps interrupting me 10 or 20 words into a request. It really should be able to cancel as
quick as it interrupts or close anyway. When I am in conversation the broadcaster must key in on the quickest signal for
mic in use." Earlier (13:05): "she can take a few words but really should not complete".

THE FAULT (his Wall, 12-16 14:09-14:15): a thinking pause closed his turn, her answer started, and when he went on, the
cut waited for his new words to be decoded and judged (the over-line road, several seconds): she spoke over him.

THE RULE. The ear tells the bridge at the FIRST speech frame of a voice over her line (crissa_ear/mic_hold.py, phase
"mic_on" of /v1/barge), with its own evidence about her echo. Her line HOLDS when all of these are true: the switch is on;
the ear does not call the frame her own voice; a conversation is open; the line on the air is one of this bridge's
answer lines (barge_scope: not Setup's, not the announcer's) and her answer is open with her mouth opened; her work
warning is not on the air; the hold is not disarmed. Holding is round 17's cut, earlier: abort_mouth (her voice stops,
the drawn head is cancelled and her face goes back to listening, the cancel record keeps where she stopped) and a cut
record in asr_barge.STATE that waits for the ear's end report. Then:
  - NO WORDS (the voice stopped before an utterance opened, about 0.6 s: a cough, an "mm"; or its decode had no words):
    round 17's RESUME: she goes on by herself after asr_barge.RESUME_S, from the top of the sentence she was in (the
    cancel record), through her own "Go on." There is no pause-in-place in the kit's voice path: her audio is a stream
    of 1.4 s ahead with the drawn head, and her drawing is scheduled on the wall clock.
  - WORDS (the utterance opened; its whole decode reaches the ring with barge_id): route(), below:
      her name or a stop word: today's road (she stays stopped; her name with a request asks it);
      within the continuation window of her answer's first sound and from the turn's own speaker (continuation_yield's
        decide, unchanged, given the answer as it was at the hold): JOIN: one turn, his first part + these words, through
        continuation_yield's own start/take; never judged;
      a different known voice (a guest who does not own the turn), an acknowledgement or her own words: ASIDE: she goes
        on by herself after the quiet of the three-word road; the words go to the held road's log and judge (12-15);
      anything else (later in her answer, a one-word remark): JUDGE: the three-word road (round 28): her model says
        IGNORE (she goes on after the quiet), CONTINUE (answered after), STOP (his turn now) or PAUSE.

WHY THIS DOES NOT REOPEN THE 12-10 FAULT. The 12-10 fault was the other way round: her loudness at the microphone made
the canceller hand the ear broken pieces of his voice, so his interrupts were LOST; the open rule (over her voice only
her name or a stop word cuts her) came from round 17-18, when any word cut her on her own voice. This hold changes
neither rule: it does not open an utterance, read a word or grant a turn. It stops her voice on the frame-level
evidence that somebody else is speaking, and once she is quiet the canceller has nothing to remove, so his words reach
the ear whole. The risk it carries is the opposite one, a hold on her own echo: guarded by the ear's residue meter, by
the decode's echo check (an echo decode has no words: she goes on), and by MAX_BLIPS (holds that came to nothing
disarm it for DISARM_S).

LEARNED FIRST (b30, FAILED LIVE 12-16 15:01-15:03: held her on her own voice in a reading, 'halting'). The bridge holds
only on an onset whose ear verdict is basis "learned" (her echo level learned on this machine from her own lines,
crissa_ear/mic_hold.LEARN). Any other basis ("learning", the merged "no_history" / "residue", none from an older ear) is
report-only: mic_hold_would logs what it would have done. Kill: EAR_BRIDGE_MIC_HOLD_NEED_LEARNED=0 (the rule as merged).
EAR_BRIDGE_MIC_HOLD_REPORT_ONLY=1 (default 0; his 12-16 'put that on hold'): never holds, whatever the basis; logs only.

Kill: EAR_BRIDGE_MIC_HOLD=0 (default 1; the same name in the kit: the export renames CRISSA_ names only). Dials: EAR_BRIDGE_MIC_HOLD_AFTER_S (0 = her
whole answer; N = only within N s of its first sound), EAR_BRIDGE_MIC_HOLD_MAX_BLIPS (2), EAR_BRIDGE_MIC_HOLD_BLIP_WINDOW_S
(60), EAR_BRIDGE_MIC_HOLD_DISARM_S (60).
"""
from __future__ import annotations

import os
import threading
import time
from collections import deque

from . import continuation_yield

CUT_WHY = "mic_hold"
_SAME_TURN_NOT = ("another_voice", "unstamped_turn_known_voice", "not_session_follow")
_ASIDE_WHYS = _SAME_TURN_NOT + ("her_own_voice_or_listener", "ack_only")


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("EAR_BRIDGE_MIC_HOLD", "1")).strip().lower() not in ("0", "false", "no", "off")


def need_learned(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("EAR_BRIDGE_MIC_HOLD_NEED_LEARNED", "1")).strip().lower() not in ("0", "false", "no", "off")


def report_only_forced(env=None) -> bool:
    """(b30, his 12-16 'put that on hold') EAR_BRIDGE_MIC_HOLD_REPORT_ONLY=1: the hold only logs what it would do
    (mic_hold_would), never holds, whatever the ear's basis; the ear keeps learning. Default 0 (the kit)."""
    e = os.environ if env is None else env
    return str(e.get("EAR_BRIDGE_MIC_HOLD_REPORT_ONLY", "0")).strip().lower() in ("1", "true", "yes", "on")


def report_only(body: dict, env=None) -> bool:
    """(b30) this onset may only be logged: the hold is set report-only, or its ear has not learned her echo level on this
    machine."""
    return report_only_forced(env) or (need_learned(env) and str((body or {}).get("basis") or "") != "learned")


def report_why(body: dict, env=None) -> str:
    return "report_only" if report_only_forced(env) else "learning"


def _f(name: str, default: float, env=None) -> float:
    e = os.environ if env is None else env
    try:
        return float(e.get(name, "") or default)
    except ValueError:
        return default


def after_s(env=None) -> float:
    return max(0.0, _f("EAR_BRIDGE_MIC_HOLD_AFTER_S", 0.0, env))


MAX_BLIPS = int(_f("EAR_BRIDGE_MIC_HOLD_MAX_BLIPS", 2))
BLIP_WINDOW_S = _f("EAR_BRIDGE_MIC_HOLD_BLIP_WINDOW_S", 60.0)
DISARM_S = _f("EAR_BRIDGE_MIC_HOLD_DISARM_S", 60.0)
# (b30 12-18 R1) a hold the ear never reported an end for is not held for ever: older than this it is not 'already held'
HELD_MAX_S = _f("EAR_BRIDGE_MIC_HOLD_HELD_MAX_S", 45.0)
LEAD_S = continuation_yield.LEAD_S


class Holds:
    """The one hold in flight, and the holds that came to nothing (blips)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.cur: dict = {}
        self._blips: deque = deque(maxlen=16)
        self.disarmed_until = 0.0

    def decide(self, *, echo: bool, session_open: bool, scope: tuple, answering: bool, answer: dict | None,
               warning: bool, onset_ts: float | None, now: float | None = None, env=None) -> tuple[bool, str]:
        """(hold, why) for the ear's first speech frame over her line."""
        now = time.time() if now is None else float(now)
        if not on(env):
            return False, "off"
        if echo:
            return False, "her_own_voice"
        if not session_open:
            return False, "no_session"
        ok, why = scope
        if not ok:
            return False, str(why or "out_of_scope")
        if not answering or not answer or answer.get("first") is None or answer.get("end") is not None:
            return False, "no_open_answer"
        if warning:
            return False, "work_warning"
        s0 = float(onset_ts) if onset_ts else now
        a = after_s(env)
        if a > 0 and s0 > float(answer["first"]) + a:
            return False, "after_window"
        with self._lock:
            if now < self.disarmed_until:
                return False, "disarmed"
            if (self.cur and self.cur.get("state") == "held"
                    and now - float(self.cur.get("at") or now) <= HELD_MAX_S):
                return False, "already_held"
        return True, "voice_over_her_answer"

    def start(self, eid: str, *, onset_ts: float | None, at: float, answer: dict | None, turn: dict, why: str = "") -> dict:
        with self._lock:
            self.cur = {"id": str(eid), "onset_ts": float(onset_ts) if onset_ts else float(at), "at": float(at),
                        "answer_first": (answer or {}).get("first"), "turn": dict(turn or {}), "state": "held",
                        "why": str(why or "")}
            return dict(self.cur)

    def current(self, eid: str | None = None) -> dict:
        with self._lock:
            if eid is not None and self.cur.get("id") != str(eid):
                return {}
            return dict(self.cur)

    def settle(self, state: str) -> None:
        with self._lock:
            if self.cur:
                self.cur["state"] = state

    def blip(self, now: float | None = None) -> bool:
        """The hold came to nothing (no words): count it. True when this one disarms the hold for DISARM_S (her own
        echo is the likely cause when holds keep coming to nothing)."""
        now = time.time() if now is None else float(now)
        with self._lock:
            if self.cur:
                self.cur["state"] = "blip"
            self._blips.append(now)
            recent = [t for t in self._blips if now - t <= BLIP_WINDOW_S]
            if MAX_BLIPS > 0 and len(recent) >= MAX_BLIPS:
                self.disarmed_until = now + DISARM_S
                self._blips.clear()
                return True
        return False

    def route(self, text: str, *, s0: float | None, speaker: str | None, follow_ok: bool, word_strength: int,
              echo: bool, named: bool, stop: bool, env=None) -> tuple[str, str]:
        """What the words of a held utterance are: ("pass" | "join" | "aside" | "judge", why)."""
        if named:
            return "pass", "her_name"
        if stop:
            return "pass", "stop_word"
        cur = self.current()
        if not cur:
            return "pass", "no_hold"
        first = cur.get("answer_first")
        answer = {"first": first, "end": None} if first is not None else None
        # when his voice began: the hold's own onset (the ear's first frame), else the decode's; a voice that was already
        # going when her mouth opened is his turn going on (she began over him), so it counts from her first sound
        start = float(cur.get("onset_ts") or 0.0) or (float(s0) if s0 else time.time())
        if first is not None:
            start = max(start, float(first))
        go, why = continuation_yield.decide(
            text, s0=start, answer=answer, turn=cur.get("turn") or {}, speaker=speaker, follow_ok=follow_ok,
            word_strength=word_strength, echo=echo, named=False, stop=False, busy=True, env=env)
        if go:
            return "join", why
        if why in _ASIDE_WHYS:
            return "aside", why
        return "judge", why

    def clear(self) -> None:
        with self._lock:
            self.cur = {}
            self._blips.clear()
            self.disarmed_until = 0.0


HOLD = Holds()


def holds_now(now: float | None = None) -> bool:
    """b30 12-23: is the hold in flight still 'held' by the hold's own rule (state held AND younger than HELD_MAX_S)? The ONE test
    callers use; a bare state test kept a forgotten hold alive for ever."""
    cur = HOLD.current()
    t = time.time() if now is None else float(now)
    return cur.get("state") == "held" and t - float(cur.get("at") or t) <= HELD_MAX_S
