"""UP ON "HEY.", ONE FULL LISTEN PASS, THEN DOWN BY THE ANCHOR (build 26, fault (pp); crissa-28's builder on foreman 95's
ruling, 2026-12-05, REFINED by his words 14:1x).

His words (live test 13:59:27): "Again after not sure that was you say it again script she snapped back to work. Maybe fine
but if it could stay still forward for just one extra beat until back to work would come off more natural." Then (14:1x):
"For sure the Hey needs to persist. Worked good under load but fell behind on the restart" / "can you add commas to get her to
loook forward? Or loop lisitener loop at least once fully on hey. Then anchor down working".

What his logs showed (bridge.log, player.log): on this desk library a wake has no close-up ("no close-up in this library: she
answers where she is"), so the heads-up is QUEUED FOR THE SEAM of the work loop she is on (VOCATIVE_AT_SEAM); every desk loop
is 259 frames (10.79 s), so "Hey." was said bowed whenever the seam was far: 13:57:35 on v2-work-a f102-122, 14:07:38 on
v2-work-down f162-204, 13:59:27's held notice on v2-work-down f53-147 (14:06:58 was lucky: v2-work-c f245, the seam came
inside "Hey."). The drawn head draws from v2-listen-screen's start stills only (flashhead.json `loops`), so a FORWARD face was
drawn over her bowed body and the picture snapped to the bowed film at the piece's end.

The ruling: on a wake she comes UP to her listening loop as "Hey." is said; that loop plays at least ONE FULL PASS before any
move back to work; then down by the loop's anchor, never a snap; the same floor after a closing line of hers with nothing
following; a next line, his speech or a new turn keeps her up.

What the player does with HOUSE_WORK_RETURN_FLOOR=1 (the player's lines in scripts/house-conductor.py):
  UP     at the wake (/v1/vocative), when she is on a work core loop: her listen loop by the 0.5 s fade AT ONCE (R2's way up,
         e4eade203), not at the work loop's seam: she is up about 1.4 s before "Hey." is heard (wake 13:57:35.08, its drawn
         piece t0 13:57:36.51). Her voice on the air over a work loop (a line with no wake) lifts her the same way.
  FLOOR  from her arrival on the listen loop (its frame 0) the conversation flag is held ONE FULL PASS of that loop (its frames
         / 24), and as long as her line (and her drawn tail, HOUSE_FLASHHEAD_TAIL_SHOWN) is on, and while he speaks (the
         ear's VAD, past 0.4 s after her sound). A new turn opens the bridge's own flag (as today).
  DOWN   then the flag falls and her loop turns to the work set at the next seam = the anchor (the service's own way down).
Off (unset / 0, the default) = no state, no lift, no hold: today byte for byte.
Dials: HOUSE_WORK_RETURN_FLOOR (0|1), HOUSE_WORK_RETURN_FLOOR_LIFT (default 1; 0 = no fade up, the floor only, from whenever
she reached a listen loop), HOUSE_WORK_RETURN_FLOOR_EAR_URL (the ear's /health; default :CRISSA_PORT_STT).
"""
from __future__ import annotations

import json
import os
import threading
import time
import urllib.request

EAR_GRACE_S = 0.4          # her own last sound may still reach the ear's VAD
EAR_POLL_S = 0.15
SEAM_MARGIN_S = 0.1        # the flag falls this long before the pass's last frame, so the seam itself turns her down
WAIT_UP_CAP_S = 25.0       # armed by a wake while still on work (no lift): the hold gives up after this


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("HOUSE_WORK_RETURN_FLOOR", "0")).strip().lower() in ("1", "true", "yes", "on")


def lift_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("HOUSE_WORK_RETURN_FLOOR_LIFT", "1")).strip().lower() not in ("0", "off", "false", "no")


def ear_url(env=None) -> str:
    e = os.environ if env is None else env
    u = (e.get("HOUSE_WORK_RETURN_FLOOR_EAR_URL") or "").strip()
    if u:
        return u
    port = (e.get("CRISSA_PORT_STT") or "").strip()
    if port.isdigit():
        return "http://127.0.0.1:%s/health" % port
    try:
        import crissa_ports as _zp  # noqa: PLC0415
        return _zp.url("stt").rstrip("/") + "/health"
    except Exception:  # noqa: BLE001 - no table: no ear watch (a next line and a new turn still keep her up)
        return ""


def ear_hears_him(health) -> bool:
    """The ear's /health says a person is speaking now (its VAD): the fields the bridge reads."""
    e = health.get("ear") if isinstance(health, dict) else None
    return bool(isinstance(e, dict) and (e.get("in_utterance") or e.get("user_speaking") is True))


class Floor:
    """One wake's or one line's floor. frame() is called every painter frame. Clock and ear injected for tests."""

    def __init__(self, clock=time.time, ear=None) -> None:
        self.clock = clock
        self.lock = threading.Lock()
        self.ear = ear                 # () -> bool his speech now; None = the ear's own /health, polled while armed
        self._ear_now = False
        self._ear_thread = None
        self.armed = False             # a wake or a line of hers: the floor applies until it is over
        self.armed_at = None
        self.up_since = None           # when the listen loop she is on started its pass (frame 0)
        self.pass_s = 0.0              # that loop's one full pass
        self.sound_end = None          # her voice's last frame on the air
        self.heard_at = None           # his speech seen while armed
        self.air_camped = False        # her voice's last frame was over a work loop (no lift): nothing forward to keep
        self.lifted = False            # the fade up was taken for this floor
        self.woke = False              # armed by a wake: the floor waits for her to come up, whatever she says on work
        self.last = ""

    def arm(self, now: float | None = None) -> None:
        """A wake: the floor starts (the lift, if any, is the player's)."""
        now = self.clock() if now is None else float(now)
        with self.lock:
            self.armed, self.armed_at, self.air_camped, self.woke = True, now, False, True
            self.last = "armed (wake)"
            self._arm_ear()

    # -- the player's frame ---------------------------------------------------------------------------------------
    def frame(self, now: float | None, *, her_air: bool, tail: bool, camped: bool, pos_s: float, pass_s: float) -> bool:
        """Is she held up now? her_air = her voice on the air (the raw mouth, not the speech-tail hold); tail = her drawn tail
        shown; camped = she is on a work core loop; pos_s = seconds into the loop she is on; pass_s = its full pass."""
        now = self.clock() if now is None else float(now)
        if not on():
            return False
        with self.lock:
            if camped:
                self.up_since = None
            elif self.up_since is None:
                self.up_since, self.pass_s = now - max(0.0, float(pos_s)), max(0.0, float(pass_s))
            if her_air:
                if not self.armed:
                    self.armed_at = now
                self.armed = True
                self.sound_end = now
                self.air_camped = bool(camped)
                self.heard_at = None
                self._arm_ear()
                return False
            if not self.armed:
                return False
            if self.air_camped and camped and not self.woke:
                self._end("her line ended on work")          # a hold now would only bring her up at the next seam
                return False
            if tail:
                return True
            if self._hears(now):
                self.heard_at = now
            if self.heard_at is not None and now - self.heard_at < EAR_POLL_S * 3:
                return True
            if camped:
                # armed by the wake, the way up still to come: the listen set is held so the queued look-up is taken
                if now - float(self.armed_at or now) < WAIT_UP_CAP_S:
                    return True
                self._end("never came up")
                return False
            if now - self.up_since < self.pass_s - SEAM_MARGIN_S:
                return True
            self._end("one full pass played")
            return False

    def take_lift(self, *, camped: bool, other_hold: bool, her_air: bool = True) -> bool:
        """Once per floor: she is on a work core loop (at a wake, or her voice on the air) and nothing else owns her move."""
        if not on() or not lift_on():
            return False
        with self.lock:
            if not (her_air and camped) or other_hold or self.lifted:
                return False
            self.lifted = True
            self.last = "lifted"
            return True

    def status(self) -> dict:
        with self.lock:
            return {"on": on(), "lift": lift_on(), "armed": self.armed, "up_since": self.up_since, "pass_s": self.pass_s,
                    "sound_end": self.sound_end, "heard_at": self.heard_at, "last": self.last}

    # -- inside ---------------------------------------------------------------------------------------------------
    def _end(self, why: str) -> None:
        self.armed = self.lifted = self.air_camped = self.woke = False
        self.sound_end = self.heard_at = self.armed_at = None
        self.last = "ended: " + why

    def _hears(self, now: float) -> bool:
        if self.sound_end is not None and now - self.sound_end < EAR_GRACE_S:
            return False
        if self.ear is not None:
            try:
                return bool(self.ear())
            except Exception:  # noqa: BLE001
                return False
        return bool(self._ear_now)

    def _arm_ear(self) -> None:
        """Lock held. The ear's /health is polled in a thread of its own while armed (never in the frame)."""
        if self.ear is not None or self._ear_thread is not None:
            return
        url = ear_url()
        if not url:
            return

        def run():
            while True:
                with self.lock:
                    armed = self.armed
                if armed:
                    try:
                        with urllib.request.urlopen(url, timeout=0.25) as r:
                            self._ear_now = ear_hears_him(json.loads(r.read() or b"{}"))
                    except Exception:  # noqa: BLE001 - an ear that does not answer keeps nobody up
                        self._ear_now = False
                else:
                    self._ear_now = False
                time.sleep(EAR_POLL_S)

        self._ear_thread = threading.Thread(target=run, name="work-return-floor-ear", daemon=True)
        self._ear_thread.start()
