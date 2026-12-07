"""ONE PRESENCE ON THE QT GLASS (build 26, CRISSA_RENDER_PAGE; his words 2026-12-05: "Can we make her render window front
it ... and close Wall while render is full screen? I'd like to control her presence to one render at a time").

While the Render page is FULL screen (the player's GET /v1/render/presence, which the page beats every 2 s; no beat for
6 s = left), her picture is in the page's own small fixed box under its viewer and nowhere else (his words 06:3x:
"keep her in smaller window tucked under player ... not adjustable but attached to the player"): the glass goes BLACK
and her floating window is HIDDEN (not moved, not parked). Leaving Render puts the glass back in the state it had, her
window where it was.

Read off the paint loop: the player is asked on a small thread at most every POLL_S; BlackHost.tick applies the answer.
With the switch off the route is absent and the glass asks once a minute. Kill: HOUSE_WALL_QT_RENDER_PRESENCE=0.
"""
from __future__ import annotations

import json
import os
import threading
import time
import urllib.request

POLL_S = 2.0
OFF_POLL_S = 60.0


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("HOUSE_WALL_QT_RENDER_PRESENCE", "1")).strip().lower() not in ("0", "off", "false", "no")


def is_full(p) -> bool:
    """True while the Render page is full screen. Pure."""
    return isinstance(p, dict) and p.get("state") == "full"


def step(hidden: bool, glass_state, full: bool):
    """What one tick does. hidden = her window is hidden for Render now. Returns (action, new_hidden, before): action is
    "" | "hide" (go black, hide her window; before = the glass state to go back to) | "back" (Render left). Pure."""
    if full and not hidden:
        return "hide", True, glass_state
    if not full and hidden:
        return "back", False, None
    return "", hidden, None


class Poller:
    """Holds the player's latest presence answer; asks on its own thread."""

    def __init__(self, feed: str, env=None):
        self.feed = str(feed or "").rstrip("/")
        self.on = on(env) and bool(self.feed)
        self.answer = None
        self.last = 0.0
        self.period = POLL_S
        self.busy = False

    def _run(self):
        try:
            with urllib.request.urlopen(self.feed + "/v1/render/presence", timeout=1.5) as r:  # noqa: S310  loopback
                d = json.loads(r.read(20000).decode("utf-8", "replace") or "{}")
            self.answer = d.get("presence") if d.get("ok") else None
            self.period = POLL_S
        except Exception:  # noqa: BLE001  no route (switch off) or no player: nothing is full
            self.answer = None
            self.period = OFF_POLL_S
        finally:
            self.busy = False

    def tick(self, now=None):
        now = time.monotonic() if now is None else now
        if self.on and not self.busy and now - self.last >= self.period:
            self.last = now
            self.busy = True
            threading.Thread(target=self._run, daemon=True, name="wall-render-presence").start()
        return self.answer
