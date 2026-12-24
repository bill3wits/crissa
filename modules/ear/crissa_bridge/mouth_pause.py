"""A HOLD PAUSES HER VOICE, NOT HER WORK (build 30, 12-18).

THE FAULT (his Wall, 12-18 11:20-11:28, a deal analysis): the mic hold judged his words right (9 of 13 were remarks to the
room) and still lost the work: 22 replies cancelled, 5 said. The hold stopped her voice with abort_mouth, and abort_mouth
moves the cancel token; the brain call of the turn stops on a moved token (EAR_BRIDGE_ABANDON_HELD), so the tool chain died
mid-flight, and the aside's resume asked her model "Go on." as a new turn, which started the work again from nothing.

THE RULE (his 12-15 design: words over her pause the VOICE; the verdict says whether they were to her; a remark to the room
lets her go on from the top of the sentence she was in while the WORK runs on; only a real new ask replaces the work).
With EAR_BRIDGE_MIC_HOLD_KEEPS_WORK=1 the hold PAUSES her line instead of cancelling the turn:
  - her voice and the drawn pieces of the line stop at once and her face goes back to listening, as before;
  - the cancel token does not move: the brain call and its tool rounds go on; lines that come while she is paused wait;
  - where she stopped is kept, not written: the cancel record is written only if the pause becomes a cancel;
  - the verdict ends the pause through the cut record of the barge state (barge.STATE), the road every hold already takes:
      went on (an aside, a blip, IGNORE / CONTINUE of the judge): she says the cut line again from the top of the sentence
        she was in, and no "Go on." turn is asked;
      took / dropped / lost (her name, a stop word, his turn joined, STOP / PAUSE of the judge, another turn): the pause
        becomes today's cancel (abort_mouth), at that moment;
      no outcome within PAUSE_MAX_S: today's cancel.
Nothing was on the air (the line had ended): no pause; today's cancel.

Switch: EAR_BRIDGE_MIC_HOLD_KEEPS_WORK (default 0 = today: the hold cancels the turn). Dial: EAR_BRIDGE_MIC_HOLD_PAUSE_MAX_S
(30). The same names in the kit (the export renames CRISSA_ names only).

WORDS OVER HER WORK (EAR_BRIDGE_WORDS_OVER_WORK, its OWN switch, default 0): his words while she works on a tool turn and
says nothing (no hold: nothing of hers is on the air) are a continuation of his turn by the turn-taking rule, and the rule
throws the turn's stream away and asks again (12-18 11:23:01: 1,430 characters of a finished walkthrough, after
fill_template, lost to "She's analyzed two properties." said to the room). 'report' logs what a "to me?" verdict would
have done (words_over_work); '1' keeps the work when the verdict says the words were not to her (they go to the room's log),
and any other verdict keeps today's rule. Bending the turn-taking rule is his ruling: 'report' first.
"""
from __future__ import annotations

import os
import re
import threading
import time


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("EAR_BRIDGE_MIC_HOLD_KEEPS_WORK", "0")).strip().lower() in ("1", "true", "yes", "on")


def _f(name: str, default: float, env=None) -> float:
    e = os.environ if env is None else env
    try:
        return float(e.get(name, "") or default)
    except ValueError:
        return default


def max_s(env=None) -> float:
    return max(1.0, _f("EAR_BRIDGE_MIC_HOLD_PAUSE_MAX_S", 30.0, env))


def words_over_work(env=None) -> str:
    """'0' (default: today's rule), 'report' (log the verdict's would) or '1' (act on a not-to-her verdict)."""
    e = os.environ if env is None else env
    v = str(e.get("EAR_BRIDGE_WORDS_OVER_WORK", "0")).strip().lower()
    if v in ("1", "true", "yes", "on"):
        return "1"
    if v == "report":
        return "report"
    return "0"


# the barge states that end a pause, and how (barge.Barge's states)
GO_ON_STATES = ("resume", "resumed")
CANCEL_STATES = ("took", "dropped", "lost")

_SENT_END = re.compile(r"[.!?…][\"')\]]*$")


def rest_from_sentence_top(piece: str, said: str) -> str:
    """What she says again after a pause: the line from the top of the sentence she was in. `said` is what was heard of it
    (ear_bridge.aired_part: whole sentences, else whole words). Whole sentences said: the rest after them; else the whole
    line again (the sentence she was in is its first)."""
    piece = piece or ""
    s = (said or "").strip()
    if not s:
        return piece
    head = piece.lstrip()
    if not head.startswith(s) or not _SENT_END.search(s):
        return piece
    return head[len(s):].lstrip()


class Pause:
    """The one pause in flight: {"id", "why", "at", "token", "pid", "rows", "state"}; states paused -> go_on | cancel."""

    def __init__(self) -> None:
        self._cv = threading.Condition()
        self.cur: dict = {}

    def start(self, bid: str, *, why: str, at: float, token: int, pid: int | None, rows: list | None = None) -> dict:
        with self._cv:
            self.cur = {"id": str(bid or ""), "why": str(why or ""), "at": float(at), "token": int(token),
                        "pid": pid, "rows": list(rows or []), "state": "paused", "cut_pid": pid}
            self._cv.notify_all()
            return dict(self.cur)

    def current(self) -> dict:
        with self._cv:
            return dict(self.cur)

    def paused(self) -> bool:
        with self._cv:
            return self.cur.get("state") == "paused"

    def cut_line(self, pid: int | None) -> dict | None:
        """The pause that stopped the voice process `pid` (once: the speaker takes it), else None."""
        with self._cv:
            if pid is not None and self.cur and self.cur.get("cut_pid") == pid:
                self.cur["cut_pid"] = None
                return dict(self.cur)
        return None

    def go_on(self, why: str = "") -> bool:
        with self._cv:
            if self.cur.get("state") != "paused":
                return False
            self.cur.update(state="go_on", end_why=str(why or ""), end_at=time.time())
            self._cv.notify_all()
            return True

    def cancel(self, why: str = "") -> dict | None:
        """The pause becomes a cancel: the pause as it was (for the deferred cancel record), or None when none was open."""
        with self._cv:
            if self.cur.get("state") != "paused":
                return None
            self.cur.update(state="cancel", end_why=str(why or ""), end_at=time.time())
            self._cv.notify_all()
            return dict(self.cur)

    def wait(self, token_ok, timeout: float) -> str:
        """Block the speaker until the pause ends: 'go_on', 'cancel', or 'timeout'. token_ok() False = 'cancel'."""
        end = time.time() + float(timeout)
        with self._cv:
            while True:
                st = self.cur.get("state")
                if st == "go_on":
                    return "go_on"
                if st == "cancel" or not token_ok():
                    return "cancel"
                left = end - time.time()
                if left <= 0:
                    return "timeout"
                self._cv.wait(min(left, 0.25))

    def settle(self, barge_state: str, barge_id: str, *, due: bool, now: float, env=None) -> str | None:
        """What the barge record says for this pause: 'go_on', 'cancel' or None (wait). `due`: the barge's resume time has
        come and nobody is talking."""
        with self._cv:
            if self.cur.get("state") != "paused":
                return None
            if barge_id != self.cur.get("id"):
                return "cancel"                       # another cut replaced the one that paused her
            if now - float(self.cur.get("at") or now) > max_s(env):
                return "cancel"
        if barge_state in CANCEL_STATES:
            return "cancel"
        if barge_state in GO_ON_STATES and due:
            return "go_on"
        return None

    def clear(self) -> None:
        with self._cv:
            self.cur = {}
            self._cv.notify_all()


PAUSE = Pause()
