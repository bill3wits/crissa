"""Her first line is prepared while his turn may still go on, and held until it is final (2026-11-24, DARK).

The owner 2026-11-24 ("1.7s is forever ... No loading screens"; "She can start thinking once my fragment is sent and so it
can be rendered ... The tax disappears into normal processing time and polite wait for end of speech signal"). Round 17's
speculation (speculate.py) already asks her turn of the brain while his words land and opens her mouth only once his turn
is final. When the drawn head (FlashHead) is on and answering, the first clause's house-speak is started as soon as the
clause exists, with `--prepare-hold`: it fetches her voice and hands its sound to the drawing service, and plays nothing.
When her mouth's gate opens (the same `_wait_speak_quiet` as today) the bridge releases it ("go" on its stdin) and it plays
as a started line does today (speak_blocking takes it, as it takes a prespeak process). Anything else - the speculation
cancelled (restart, a tool restart, a refusal), his continuation held the clause, a stop, a new turn - kills it unheard:
house-speak leaves no row, no gate write, no mouth post while held, and the drawing service drops the prepared line.

Only the exact text and the same turn (cancel token) take a prepared process, as prespeak. Off unless
EAR_BRIDGE_PREPARE_HOLD=1 (dark); with the drawn head off or not answering nothing of this runs, unless
EAR_BRIDGE_PREPARE_HOLD_TILES=1 (2026-11-25, dark): then tiles prepare and hold her clause the same way (`wanted`).
"""
from __future__ import annotations

import json
import os
import signal
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any, Callable

try:
    from . import crissa_procgroup as _PG        # the pack's vendored copy (the manifest's `vendor`)
except ImportError:                              # the source tree keeps it in lib/
    import sys as _sys
    _sys.path.append(str(Path(__file__).resolve().parents[3] / "lib"))
    import crissa_procgroup as _PG

try:
    from . import crissa_tune_last_good as _TL   # the pack's vendored copy (the manifest's `vendor`)
except ImportError:                              # the source tree keeps it in lib/
    try:
        import crissa_tune_last_good as _TL
    except ImportError:                          # a lay that missed both: the old ask below, never a bridge that cannot start
        _TL = None


def on() -> bool:
    return str(os.environ.get("EAR_BRIDGE_PREPARE_HOLD", "0")).strip().lower() in ("1", "true", "yes", "on")


def tiles_on() -> bool:
    """2026-11-25 (dd's go; 1d measured tiles' first sound 4.5-5.3 s against the drawn route's 3.5-4.0, because only the
    drawn route prepared her voice while his turn might go on): EAR_BRIDGE_PREPARE_HOLD_TILES=1 prepares and holds her first
    clause on TILES too (the drawn head off or not answering). Dark; off = today. The cost: a clause Turbo renders that
    nobody hears when he goes on talking (accepted)."""
    return str(os.environ.get("EAR_BRIDGE_PREPARE_HOLD_TILES", "0")).strip().lower() in ("1", "true", "yes", "on")


def wanted(player: str, post=None, log=None) -> bool:
    """Prepare and hold this clause? The drawn route under EAR_BRIDGE_PREPARE_HOLD (as before); tiles - the drawn head off or
    not answering - under EAR_BRIDGE_PREPARE_HOLD_TILES. Both off: False without asking the player anything (today)."""
    hold, tiles = on(), tiles_on()
    if not (hold or tiles):
        return False
    drawn = drawn_head_on(player, post=post, log=log)
    return (hold and drawn) or (tiles and not drawn)


def drawn_head_on(player: str, timeout: float | None = None, post=None, log=None) -> bool:
    """The player's own answer (its /v1/mouth-tune `flashhead` block): the drawn head is on and its service answers.
    12-27 (build 31): "no answer in the wait" is no longer "no drawn head" when the last good answer is young enough
    (CRISSA_TUNE_LAST_GOOD, lib/crissa_tune_last_good.py; `log` gets its row). `timeout` None = the shared setting (0.3 s)."""
    def fetch(wait: float) -> dict:
        if post is not None:
            return post()
        req = urllib.request.Request(player.rstrip("/") + "/v1/mouth-tune", data=b"{}",
                                     headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=wait if timeout is None else timeout) as r:
            return json.loads(r.read() or b"{}")
    box: dict = {}

    def traced(wait: float) -> dict:                 # what the plain ask saw, so a fault in the shared reading never costs the answer
        try:
            box["d"] = fetch(wait)
            return box["d"]
        except Exception as e:  # noqa: BLE001
            box["exc"] = e
            raise
    try:
        d = None
        if _TL is not None:
            try:
                d = _TL.read(traced, who="prepare_hold", log=log)
            except Exception:  # noqa: BLE001
                if "exc" in box:
                    raise                            # the player did not answer and nothing stands in: today's path
                d = box.get("d")                     # the shared reading itself failed: use the answer it fetched, else ask plainly
        if d is None:
            d = fetch(0.3 if timeout is None else timeout)
        fh = (d or {}).get("flashhead") or {}
        return bool(fh.get("on") and fh.get("answering"))
    except Exception:  # noqa: BLE001 - no answer: today's path
        return False


class Prep:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.item: dict[str, Any] | None = None

    def start(self, text: str, token: int, *, spawn: Callable[[str], tuple], log=None,
              expect: float | None = None) -> bool:
        """Start `text`'s held process now (any earlier one is killed). False when there is nothing to start. `expect`
        (2026-11-25, B3): when the bridge expects to release it (epoch s), kept to log the guess's error at the release."""
        if not str(text or "").strip():
            return False
        proc, tmp = spawn(text)
        with self._lock:
            old, self.item = self.item, {"text": text, "token": token, "proc": proc, "tmp": tmp, "expect": expect}
        self._kill(old)
        if log is not None:
            log(dict({"event": "prepare_started", "chars": len(text)},
                     **({"expect_release_at": round(float(expect), 3)} if expect else {})))
        return True

    def take(self, text: str, token: int, log=None):
        """(proc, tmp) released for exactly this text in this turn and still running, else None (and it is killed)."""
        with self._lock:
            it, self.item = self.item, None
        if not it:
            return None
        if it["text"] == text and it["token"] == token and it["proc"].poll() is None:
            try:
                it["proc"].stdin.write("go\n")
                it["proc"].stdin.flush()
            except Exception:  # noqa: BLE001 - it could not hear the release: never played, today's path instead
                self._kill(it)
                return None
            if log is not None:
                ex = it.get("expect")
                log(dict({"event": "prepare_used", "chars": len(text)},
                         **({"release_late_ms": int((time.time() - float(ex)) * 1000)} if ex else {})))
            return it["proc"], it["tmp"]
        self._kill(it)
        return None

    def drop_if(self, text: str) -> bool:
        """Drop the held line only when it is this text (build 26 (jj): the wake's ready line never kills his turn's clause)."""
        with self._lock:
            it = self.item
            if not it or it.get("text") != text:
                return False
            self.item = None
        self._kill(it)
        return True

    def drop(self) -> None:
        with self._lock:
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


PREP = Prep()
