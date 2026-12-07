"""SHE COMES UP FOR A TYPED REPLY (build 26, R2; crissa-28 on 95's ruling, 2026-12-05).

His words (12-05, Render / the say bar): "in the render she snapped back down to work down. We have a transition for
that to smooth it out"; "Can we just give her a few seconds before revert maybe? Like the pause to hear back. Then
renderer can easily steer with a sequence of frames to her anchor"; "The anchor point is the tarnsition by design at
top of laptop worksf for up and down to land there everytime". His player log 07:4x: a typed 'hi' was drawn over
v2-work-down (151 passes, painted 104) and the picture snapped back at the piece's end: Listening was paused, nothing on
the typed road brought her up.

The player owns it (95's ruling R2), so the Connect road and her bridge road are both covered:
  - a VOICED typed ask accepted while no conversation is open marks a hold: the service's conversation flag reads true
    while it holds, so her core loops are the LISTEN set (lib/conductor core_set) and flourishes wait;
  - the way up: the listen loop is queued at the next seam of her loop (every hub clip starts and ends on the anchor
    frame), at once on accept, so the look-up hides in her brain's wait; if her voice reaches the air before that seam,
    a 0.5 s fade up is the fallback (her mouth is never drawn over work-down);
  - she stays up for GRACE_S after her last piece leaves the air (dial HOUSE_TYPED_UP_GRACE_S, default 4, hard cap 10);
    a new typed ask inside the grace keeps her up; with no voice at all the hold ends after WAIT_S;
  - then the flag falls and her loop turns to the work set at the next seam (the service's own way down: through the
    anchor, never /v1/home, which would lift her camp).
  - A text-only turn never brings her up. Listening is never reopened by any of this.
Switch HOUSE_TYPED_UP (default on; 0 = no hold, as before).
"""
from __future__ import annotations

import os
import threading
import time

GRACE_CAP_S = 10.0
WAIT_S = 45.0                 # no voice at all this long after the ask: the hold ends (an ask that failed)


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("HOUSE_TYPED_UP", "1")).strip().lower() not in ("0", "off", "false", "no")


def grace_s(env=None) -> float:
    e = os.environ if env is None else env
    try:
        g = float(e.get("HOUSE_TYPED_UP_GRACE_S", "4") or 4)
    except (TypeError, ValueError):
        g = 4.0
    return max(0.0, min(GRACE_CAP_S, g))


class TypedUp:
    """The hold of one voiced typed reply (a new ask renews it). Clock injected for tests."""

    def __init__(self, clock=time.time) -> None:
        self.clock = clock
        self.lock = threading.Lock()
        self.asked = None
        self.last_air = None
        self.faded = False
        self.last = ""

    def ask(self, now: float | None = None) -> None:
        with self.lock:
            self.asked = self.clock() if now is None else float(now)
            self.last_air = None
            self.faded = False
            self.last = "asked"

    def active(self) -> bool:
        return self.asked is not None

    def holding(self, now: float | None = None, on_air: bool = False) -> bool:
        """Is she held up now? Called every frame by the service with whether her voice is on the air."""
        now = self.clock() if now is None else float(now)
        with self.lock:
            if self.asked is None:
                return False
            if on_air:
                self.last_air = now
                return True
            if self.last_air is not None:
                if now - self.last_air <= grace_s():
                    return True
                self._end("grace over")
                return False
            if now - self.asked <= WAIT_S:
                return True
            self._end("no voice came")
            return False

    def take_fade(self, on_air: bool, camped: bool) -> bool:
        """Once per hold: her voice is on the air and she is still on a work loop (the seam did not come first)."""
        with self.lock:
            if self.asked is None or self.faded or not (on_air and camped):
                return False
            self.faded = True
            return True

    def drop(self, why: str = "refused") -> bool:
        """The ask was refused (look / busy / a caller outside the list / not connected): no voice will come, so the
        hold ends now, not after WAIT_S (95, 12-05). True when a hold was dropped."""
        with self.lock:
            if self.asked is None or self.last_air is not None:
                return False
            self._end(why)
            return True

    def _end(self, why: str) -> None:
        self.asked, self.last_air, self.faded, self.last = None, None, False, "ended: " + why

    def status(self) -> dict:
        return {"on": on(), "holding": self.asked is not None, "asked": self.asked, "last_air": self.last_air,
                "grace_s": grace_s(), "last": self.last}


def camped(graph, here: str, key: str) -> bool:
    """She is on a WORK core loop (not a listen one) of her hub. Pure but for the graph."""
    try:
        work = set(graph.core_set(here, working=True) or [])
        listen = set(graph.core_set(here, working=False) or [])
    except Exception:  # noqa: BLE001
        return False
    return bool(key) and key in work and key not in listen


def listen_loop(graph, here: str, prefer: str | None = None) -> str | None:
    """The listen core to come up to: the graph's current one when it is in the set, else the first."""
    try:
        cores = list(graph.core_set(here, working=False) or [])
    except Exception:  # noqa: BLE001
        return None
    if not cores:
        return None
    return prefer if prefer in cores else cores[0]
