"""The rest of her reply is started while her first clause plays (round 26).

.101 2026-10-16 ("her replies still come in chunks ... seems something slowed it"; "the halting"): every piece of a
reply is its own house-speak process, and a process spends 0.61-0.72 s from its start to her voice (the interpreter,
the voice's first audio). Her first clause is spoken as soon as it streams in (TTFS), the rest after it - so between
the two there were 0.7-0.9 s of silence every time, even in a two-sentence answer.

house-speak synthesises its first audio BEFORE it takes the shared speech lock (house-speech.lock, held only while it
plays), so a second process started while the first is ON THE AIR does its start-up during her clause and then waits
on the lock: it plays the moment the clause ends. Started any earlier it could take the lock first and say the rest
before the clause, so `arm` waits until the player's mouth reports her clause on the air (air_at at or after the
clause's own start) and gives up after WAIT_AIR_S.

Only the exact text and the same turn (cancel token) take a started process; anything else - a revised remainder, a
stop, a new turn - kills it unheard (`take`, `drop`). abort_mouth drops it with the line on the air.
Kill: EAR_BRIDGE_PRESPEAK=0.

2026-11-25 (crissa-09; found by crissa-1d in G2, then 30 of 86 starts in her own bridge log of 11-09..11-23):
the line `since` named was not always her clause's. With the clause still in its quiet wait, the bridge passed the
PREVIOUS line's start, the player's air_at (kept from her last line, hours old) already passed it, and the rest started
first: he heard the rest, the clause, then the rest again. `since` may now be a callable that returns None until her
clause's own line has started in this turn (ear_bridge.prespeak_rest); the give-up is unchanged.

2026-12-05 (build 26, window E3 fix 1; EAR_BRIDGE_PRESPEAK_RECOVER, default off): in a bench reading ONE held start of
9.1 s (a planned stall before the first piece) gave `prespeak_skipped: clause_not_on_air` for EVERY later piece (5 of 5).
No state here was left poisoned (gen and item are per arm): the give-up made the next piece start COLD, so its drawing
had nothing ahead, so its own start was held again (a silent fill of 5-12 s, on the air 9.4-16.4 s after its start), so
the arm made during it gave up at 8 s too, and so on: 10-17 s of silence between pieces for the rest of the reading. With
the switch on, a give-up still skips only that piece's early speak (the next piece arms as before), and the 8 s wait is
extended while the clause's OWN line is still held, unaired, by its house-speak (`held`: the pause it holds is known to
house-speak and the player: the stall, the valve's planned hold, the redraw-late hold), up to HOLD_MAX_S
(EAR_BRIDGE_PRESPEAK_HOLD_MAX_S, default 30). The guard is unchanged: nothing starts before that line is on the air.
"""
from __future__ import annotations

import os
import signal
import threading
import time
from pathlib import Path
from typing import Any, Callable

try:
    from . import crissa_procgroup as _PG        # the pack's vendored copy (the manifest's `vendor`)
except ImportError:                              # the source tree keeps it in lib/
    import sys as _sys
    _sys.path.append(str(Path(__file__).resolve().parents[3] / "lib"))
    import crissa_procgroup as _PG

WAIT_AIR_S = 8.0
POLL_S = 0.1


def on() -> bool:
    return str(os.environ.get("EAR_BRIDGE_PRESPEAK", "1")).strip().lower() not in ("0", "off", "false", "no")


def recover_on() -> bool:
    """(E3 fix 1) EAR_BRIDGE_PRESPEAK_RECOVER=1: the wait covers a known hold of the clause's own line. Off = today."""
    return str(os.environ.get("EAR_BRIDGE_PRESPEAK_RECOVER", "0")).strip().lower() in ("1", "on", "true", "yes")


def hold_max_s() -> float:
    """(E3 fix 1) the longest a held clause is waited for, counted from the arm (EAR_BRIDGE_PRESPEAK_HOLD_MAX_S)."""
    try:
        return max(WAIT_AIR_S, float(os.environ.get("EAR_BRIDGE_PRESPEAK_HOLD_MAX_S", "30")))
    except ValueError:
        return 30.0


class Pre:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.item: dict[str, Any] | None = None
        self._gen = 0

    def arm(self, text: str, token: int, since: float | Callable[[], float | None], *, spawn: Callable[[str], tuple],
            air_at: Callable[[], float | None], token_now: Callable[[], int], log=None,
            wait_s: float = WAIT_AIR_S, sleep=time.sleep,
            held: Callable[[], bool] | None = None) -> threading.Thread | None:
        """Start `text`'s process once the line begun at `since` is on the air (a thread); None when off or empty.
        `since` as a callable: read on every poll; None = that line has not started yet (keep waiting).
        `held` (E3 fix 1, EAR_BRIDGE_PRESPEAK_RECOVER): True while that line's own process runs unaired (a known hold);
        past `wait_s` the wait goes on while it is True, up to hold_max_s()."""
        if not on() or not str(text or "").strip():
            return None
        with self._lock:
            self._gen += 1
            gen = self._gen
        recover = held is not None and recover_on()

        def _held() -> bool:
            try:
                return bool(held())
            except Exception:  # noqa: BLE001
                return False

        def _run() -> None:
            t_arm = time.time()
            end = t_arm + wait_s
            hard_end = t_arm + hold_max_s()
            extended = False
            while True:
                if token_now() != token:
                    return
                with self._lock:
                    if gen != self._gen:
                        return
                s = None
                try:
                    s = since() if callable(since) else since
                except Exception:  # noqa: BLE001
                    s = None
                a = None
                if s is not None:
                    try:
                        a = air_at()
                    except Exception:  # noqa: BLE001
                        a = None
                if a is not None and float(a) >= float(s) - 0.05:
                    break
                if time.time() > end:
                    if recover and time.time() <= hard_end and _held():
                        if not extended and log is not None:
                            log({"event": "prespeak_wait_extended", "why": "clause_held",
                                 "after_s": round(time.time() - t_arm, 2)})
                        extended = True
                    else:
                        if log is not None:
                            ev = {"event": "prespeak_skipped", "why": "clause_not_on_air"}
                            if extended:
                                ev["held_s"] = round(time.time() - t_arm, 2)
                            log(ev)
                        return
                sleep(POLL_S)
            late_s = round(time.time() - t_arm, 2) if extended else None
            proc, tmp = spawn(text)
            with self._lock:
                stale = gen != self._gen or token_now() != token
                if not stale:
                    self._kill(self.item)
                    self.item = {"text": text, "token": token, "proc": proc, "tmp": tmp, "at": time.time()}
            if stale:
                self._kill({"proc": proc, "tmp": tmp})
            elif log is not None:
                ev = {"event": "prespeak_started", "chars": len(text)}
                if late_s is not None:
                    ev["late_s"] = late_s        # (E3 fix 1) started after the wait covered a held clause
                log(ev)

        t = threading.Thread(target=_run, name="prespeak", daemon=True)
        t.start()
        return t

    def take(self, text: str, token: int):
        """(proc, tmp) started for exactly this text in this turn and still running, else None (and it is killed)."""
        with self._lock:
            self._gen += 1                       # an arm still waiting will not start one now
            it, self.item = self.item, None
        if not it:
            return None
        if it["text"] == text and it["token"] == token and it["proc"].poll() is None:
            return it["proc"], it["tmp"]
        self._kill(it)
        return None

    def drop(self) -> None:
        with self._lock:
            self._gen += 1
            it, self.item = self.item, None
        self._kill(it)

    @staticmethod
    def _kill(it) -> None:
        if not it:
            return
        p = it.get("proc")
        if p is not None and p.poll() is None:
            _PG.stop_now(p)        # b30 12-18: its own group only when it leads one, else the one process; never pid 1
        tmp = it.get("tmp")
        if tmp:
            try:
                Path(tmp).unlink(missing_ok=True)
            except Exception:  # noqa: BLE001
                pass


PRE = Pre()
