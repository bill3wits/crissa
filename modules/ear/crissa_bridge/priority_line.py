"""priority_line: under Tasks the work goes on and a short line says so; under Speech no line; his words are never dropped
(build 30, Priority stage 1 job 1, 2026-12-23).

His words (12-23): Tasks = the work comes first; Speech = speech comes first. "Still on this. Need me right now?" is good for
work with no measured time; "Sometimes only a name will be pending ... an overt request to queue the request/s".

EAR_BRIDGE_PRIORITY_LINE = report (the shipped default) | 1 | 0
  0       today's road (work_warning's three lines, its lists, the drop), byte for byte.
  report  today's road, plus one row `priority_line` for every turn that reaches the working check (refused ones too).
  1       Priority SPEECH: no line, nothing else changes. Priority TASKS, in the WORKING case (a round open, the lead-in said,
          nothing on the air, his words by session_follow_ok, not a listener's word):
            words with a request: SILENT FIRST. His words are HELD (never in the bridge's pending queue while the turn runs). If the
              tool round is still open EAR_BRIDGE_PRIORITY_LINE_WAIT_S (6.0) s after his words ended, LINE_STILL is said once; if the
              work ended first, nothing is said.
            only the name is held (the wake matcher's own `residual` is empty): LINE_QUEUE is said at once.
            Then the listening wait (work_warning.wait_s()): a stop word or the name again = today's cut (the bridge's main loop);
              any other words are ADDED to the held words in the order said. At the end Crissa goes down again; at the turn's end the
              held words, joined with anything pending, are the next turn. They are never dropped.
The fact that picks the line is the matcher's `residual`, never a word test of this file. LINE_NEARLY / LINE_NUMBER are kept for a
later job and are not said here.
"""
from __future__ import annotations

import os
import threading
import time

SWITCH = "EAR_BRIDGE_PRIORITY_LINE"
WAIT_ENV = "EAR_BRIDGE_PRIORITY_LINE_WAIT_S"

LINE_STILL = "Still on this. Need me right now?"
LINE_QUEUE = "Still on this. Tell me what you need in one go, and I'll get to it as soon as I'm done."
LINE_NEARLY = "Nearly done. Need me right now?"            # said only by speech_wins_work's showing step (case 'nearly')
LINE_NUMBER = "About {n} on this. Need me right now?"      # said only by speech_wins_work's showing step (case 'nearly')

SAID_LINES = {"queue": LINE_QUEUE, "nearly": LINE_NEARLY}       # the line each case says; any other case says LINE_STILL


def mode(env=None) -> str:
    """'report' (default; anything unknown) | '1' | '0'."""
    env = os.environ if env is None else env
    v = str(env.get(SWITCH, "report")).strip().lower()
    if v in ("1", "true", "yes", "on"):
        return "1"
    if v in ("0", "false", "no", "off"):
        return "0"
    return "report"


def wait_s() -> float:
    try:
        return max(0.5, float(os.environ.get(WAIT_ENV, "6") or 6))
    except (TypeError, ValueError):
        return 6.0


def priority(path: str | None = None) -> str:
    """'tasks' | 'speech', read the way quiet_state reads it; unreadable = speech."""
    try:
        import sys
        from pathlib import Path
        lib = str(Path(__file__).resolve().parents[3] / "lib")
        if lib not in sys.path:
            sys.path.insert(0, lib)
        import face_first_gate as F
        return "tasks" if F.priority_now(path) == "tasks" else "speech"
    except Exception:  # noqa: BLE001
        return "speech"


class Held:
    """His words held while the work runs (outside the Desk: a new turn's start never clears them; only take() does)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.clear()

    def clear(self) -> None:
        with self._lock:
            self._words: list[str] = []
            self._meta: dict = {}
            self._taking = False
            self._token = None

    def begin(self, token, text: str, meta: dict | None = None) -> None:
        with self._lock:
            self._token = token
            self._taking = True
            self._meta = dict(meta or {})
            t = str(text or "").strip()
            self._words = [t] if t else []

    def add(self, text: str) -> bool:
        t = str(text or "").strip()
        if not t:
            return False
        with self._lock:
            self._words.append(t)
        return True

    def taking(self) -> bool:
        with self._lock:
            return self._taking

    def end_taking(self) -> None:
        with self._lock:
            self._taking = False

    def words(self) -> list[str]:
        with self._lock:
            return list(self._words)

    def hear(self, text: str, log) -> bool:
        """The listening wait's collector: his words are ADDED, never an answer. True = taken."""
        if self.add(text):
            log({"event": "priority_line_heard", "what": "queued", "text": str(text)[:80]})
        return True

    def take(self):
        """(joined words, meta) and the holder is emptied; None when nothing is held."""
        with self._lock:
            words, meta = self._words, self._meta
            self._words, self._meta, self._taking, self._token = [], {}, False, None
        if not words:
            return None
        joined = " ".join(words)
        return joined, dict(meta, text=joined, priority_line_held=True)


HELD = Held()


def row(*, desk, text: str, s0, prio: str, pl_mode: str, why: str, held: str, doc_job: bool, line_said=None) -> dict:
    """The `priority_line` row: the facts of one candidate turn and what the road would do (or does)."""
    working = why == "working"
    if pl_mode == "0":
        would = "today"
    elif prio != "tasks" and pl_mode == "1":
        would = "none: speech"
    elif not working:
        would = "not: " + why
    elif held == "name only":
        would = "line now: queue"
    else:
        would = "silent first, line if still open"
    line = ""
    if working and (pl_mode == "report" or prio == "tasks"):
        line = "queue" if held == "name only" else "still"
    say = {"queue": LINE_QUEUE, "still": LINE_STILL}.get(line, "")
    try:
        gap = round(float(s0) - float(desk.started), 2) if s0 is not None and desk.started else None
    except (TypeError, ValueError):
        gap = None
    return {"event": "priority_line", "mode": pl_mode, "priority": prio, "case": why, "lead_in_said": bool(desk.said),
            "rounds": int(desk.rounds), "gap_s": gap, "doc_job": bool(doc_job), "held": held, "would": would,
            "would_say": say, "line": line, "waited_s": 0.0, "text": str(text)[:80]}


def verdict_row(*, mode_: str, line: str, verdict: str, ms, acted: str, text: str) -> dict:
    """The `priority_line_verdict` row (job 2): one reply of his in the listening wait and what became of it."""
    return {"event": "priority_line_verdict", "mode": mode_, "line": line, "verdict": verdict, "ms": ms, "acted": acted,
            "text": str(text)[:80]}


def run(desk, case: str, *, speak, lift, redown, token_now, log, sleep=time.sleep, clock=time.time,
        ask=None, cut=None, resend=None) -> str:
    """One line, on its own thread. case 'request' = silent first; 'queue' = only the name is held (line at once); 'nearly' = the showing step (line at once).
    Returns 'done in time' | 'silence' | 'heard' | 'cut' | 'ended'. Nothing is ever dropped: the words stay in HELD."""
    from . import work_warning as ww
    token = desk.token
    t0 = clock()
    out, said, would = "silence", "", ""
    inbox: list = []                                   # job 2: replies heard in the listening wait, judged here in the order said
    from . import need_now
    vm = need_now.mode() if (ask is not None and cut is not None and resend is not None) else "0"
    line_said = {"queue": "queue", "nearly": "nearly"}.get(case, "still")
    line = SAID_LINES.get(case, LINE_STILL)

    def _row(verdict, ms, acted, text):
        log(verdict_row(mode_=vm, line=line_said, verdict=verdict, ms=ms, acted=acted, text=text))

    def collect(text, hlog):
        """The listening wait's collector. A reply heard while the line is on the air is never asked (job 1's ending)."""
        t = str(text or "").strip()
        if vm == "0" or desk.phase != "listening" or not t:
            return HELD.hear(text, hlog)
        if vm == "report" and not need_now.REPORT_ASKS:
            got = HELD.hear(text, hlog)                # a report makes no brain call during a turn: the row says it was not asked
            _row("not asked", None, "queued", t)
            return got
        inbox.append(t)
        return True

    def judge(t: str) -> bool:
        """One reply, asked and acted on. True = the work was cut."""
        t1 = clock()
        v = need_now.verdict(ask, line, t)
        ms = int(round((clock() - t1) * 1000))
        if vm == "report" or v == "UNSURE":
            HELD.hear(t, log)
            _row(v, ms, "queued", t)
            return False
        if v == "NO":
            _row(v, ms, "not held", t)                 # the reply is not held, nothing more is said, the work goes on
            return False
        if token_now() != token or desk.token != token:
            HELD.hear(t, log)                          # the turn is already over: kept as a held word, never dropped
            _row(v, ms, "queued", t)
            return False
        HELD.add(t)
        got = HELD.take()                              # the held words plus this reply, in the order said: sent once, here
        _row(v, ms, "cut", t)
        cut()
        if got:
            resend(got[0], dict(got[1], priority_line_verdict_yes=True))
        return True

    def drain() -> bool:
        while inbox:
            if judge(inbox.pop(0)):
                return True
        return False

    try:
        if case == "request":
            deadline = t0 + wait_s()
            while True:
                if token_now() != token or desk.token != token:
                    out = "cut" if token_now() != token else "done in time"
                    would = "silent: done in time" if out == "done in time" else "silent: cut"
                    return out
                if not desk.round_open:
                    out, would = "done in time", "silent: done in time"
                    return out
                if clock() >= deadline:
                    break
                sleep(0.05)
        if not desk.fire():
            out, would = "ended", "no line: once a turn"
            return out
        said = line_said                                                      # b30 12-23: "nearly" = job 4's showing step
        would = "line: " + said
        with desk._lock:
            desk.line_text = line
            desk.collector = collect
        log({"event": "priority_line_line", "line": said, "text": line, "waited_s": round(clock() - t0, 2)})
        lift("priority line")
        speak(line)
        with desk._lock:
            if desk.phase == "warning":
                desk.phase = "listening"
            if not desk.line_end:
                desk.line_end = desk.clock()
        if token_now() != token:
            out = "cut"
            return out
        end = clock() + ww.wait_s()
        yes = False
        while clock() < end:
            if inbox and drain():
                yes = True
                break
            if token_now() != token or desk.token != token:
                break
            sleep(0.05)
        if not yes and inbox:
            yes = drain()
        if yes:
            out = "cut"
            return out
        if token_now() != token:
            out = "cut"
        elif desk.token != token:
            out = "ended"
        else:
            out = "heard" if len(HELD.words()) > (0 if case == "queue" else 1) else "silence"
            with desk._lock:
                waiting = desk.answer_waited
            if not waiting:
                redown("priority line: " + out)
        return out
    finally:
        with desk._lock:
            desk.collector = None
            desk.phase = ""
            desk.gate.set()
        for left in inbox:                             # a reply never judged is held, in order: never dropped
            HELD.add(left)
        HELD.end_taking()
        log({"event": "priority_line_done", "case": case, "outcome": out, "would": would or "silent: done in time",
             "line": said, "waited_s": round(clock() - t0, 2), "held_n": len(HELD.words())})
