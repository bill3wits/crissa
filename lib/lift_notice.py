"""THE LIFT STARTS AT THE NOTICE (build 29 part I-4; the owner 12-12: "Maybe obviate the tradeoff if notice could headoff the flourish";
09:00: "glance up for ambiguous would be okay ... no flourish after a log line after a gap ... 5 secs"; 09:01: "multitasking loop a couple
times would be perfect for that period of half attention").

Two things, both under the Lift row's Smooth (Fast = today, byte for byte):

1. A FLOURISH OR GLANCE is headed off at the earliest notice (wake, typed ask, her voice about to be made): the lift's own ways only.
   flourish_plan() decides from the clip's head track AND its pictures: a 0.5 s fade between LIKE pictures (the same bar the wake's
   fade has always met on her work loops), else the filmed rise's jump to a frame of the clip's own closing stretch that looks like the
   frame she is on, else she plays on to her seam (today). Never a jump between unlike pictures, never a blended double head.
2. THE READY WINDOW: a line of room speech that is not addressed to her, after a quiet gap, holds her in a half-attention stance for a
   few seconds (no flourish starts; from heads-down she goes to her multitasking loop by the rise or the seam). ReadyGate is its pure
   gate: further lines never extend it, and it re-arms only after a stretch of quiet.

Switches (read here, never as conductor globals: the tile key reads every uppercase conductor global):
  HOUSE_LIFT_AT_NOTICE  (default on; 0 = no early lift on a flourish)        -- needs Smooth (the rise on)
  HOUSE_LIFT_READY      (default on; 0 = no ready window)                    -- needs HOUSE_LIFT_AT_NOTICE
  HOUSE_LIFT_READY_S    (default 5.0, 0.5..30: the window's length)
"""
from __future__ import annotations

import os
import threading
import time

import work_return_beat as _wrb

PIX_JUMP_BAR = 2.5     # mean grey difference (160x90) the filmed rise's jump may have: the work-down rise's own worst jump is 2.2
PIX_FADE_BAR = 3.5     # the like-picture bar for a 0.5 s fade: the loops she fades from today (v2-work-a / -b) never pass 3.4; the bowed clip sits at 5.5
QUIET_S = 30.0         # a stretch without any room line before a new window may open (his ear log: 12.6 ks held in 35 days)
THUMB_WH = (160, 90)


def _flag(env, name, default=True):
    raw = env.get(name)
    if raw is None or str(raw).strip() == "":
        return default
    return str(raw).strip().lower() not in ("0", "off", "false", "no")


def notice_on(env=None) -> bool:
    """Smooth (the rise on) and the notice switch not off."""
    e = os.environ if env is None else env
    return bool(_wrb.rise_on(env) and _flag(e, "HOUSE_LIFT_AT_NOTICE"))


def ready_on(env=None) -> bool:
    e = os.environ if env is None else env
    return bool(notice_on(env) and _flag(e, "HOUSE_LIFT_READY"))


def ready_seconds(env=None) -> float:
    e = os.environ if env is None else env
    try:
        v = float(str(e.get("HOUSE_LIFT_READY_S", "")).strip())
        if v == v:
            return max(0.5, min(30.0, v))
    except ValueError:
        pass
    return 5.0


class ReadyGate:
    """The ready window's gate. notice() is called for every line of room speech that is not addressed to her."""

    def __init__(self, clock=time.time) -> None:
        self.clock = clock
        self.lock = threading.Lock()
        self.last = None        # the last room line seen (any line, opened or not): the quiet is measured from it
        self.until = 0.0

    def notice(self, busy: bool, seconds: float, quiet: float = QUIET_S, now=None) -> dict:
        now = self.clock() if now is None else float(now)
        with self.lock:
            if busy:                      # her own voice (or its echo) is never a room line: it neither opens nor counts
                return {"open": False, "why": "her voice is on the air"}
            gap = None if self.last is None else now - self.last
            self.last = now               # every line counts for the quiet, so continuous speech opens one window, then none
            if gap is not None and gap < float(quiet):
                return {"open": False, "why": "a room line %.0f s ago (quiet needed: %.0f s)" % (gap, float(quiet))}
            self.until = now + max(0.0, float(seconds))
            return {"open": True, "until": self.until, "gap_s": gap}

    def active(self, now=None) -> bool:
        return (self.clock() if now is None else float(now)) < self.until

    def end(self) -> None:
        with self.lock:
            self.until = 0.0


def thumb(frame):
    """A frame as the small grey picture the like-picture bars are measured on (None when it cannot be made)."""
    try:
        import cv2
        import numpy as np
        f = np.asarray(frame)
        if f.ndim == 3:
            f = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY) if f.shape[2] == 3 else f[..., 0]
        return cv2.resize(f, THUMB_WH, interpolation=cv2.INTER_AREA).astype("float32")
    except Exception:  # noqa: BLE001
        return None


def pix(a, b) -> float:
    """Mean absolute grey difference of two thumbnails."""
    return float(abs(a - b).mean())


def flourish_plan(head, thumb_of, i, fps, target_thumb, *, allow_fade=True, jump_bar=None, fade_bar=None, gap_bar=None, max_s=None):
    """How she is taken off a flourish / glance that is on frame i of a clip whose head track is `head`; thumb_of(k) = frame k's thumbnail,
    target_thumb = frame 0 of the loop she goes to. One of:
      {"how": "seam",  "seam_s"}                 the clip's seam is within max_s: nothing to do, the queued look-up takes her
      {"how": "fade",  "pix"}                    a 0.5 s fade to a like picture (only with allow_fade)
      {"how": "rise",  "j", "gap", "pix", "seam_s", "jump": True}   the jump to frame j of the clip's closing stretch, then the film to the seam
      None                                       no clean way: she plays on to her seam, as today (with why in the second slot of plan_why)
    Every number is a pure function of the track and the pictures."""
    jump_bar = PIX_JUMP_BAR if jump_bar is None else float(jump_bar)
    fade_bar = PIX_FADE_BAR if fade_bar is None else float(fade_bar)
    gap_bar = _wrb.rise_gap() if gap_bar is None else float(gap_bar)
    max_s = _wrb.rise_max_s() if max_s is None else float(max_s)
    try:
        n, fps, i = len(head), float(fps), int(i)
    except (TypeError, ValueError):
        return None
    if n < 8 or fps <= 0 or not (0 <= i < n):
        return None
    seam_now = (n - 1 - i) / fps
    if seam_now <= max_s:
        return {"how": "seam", "seam_s": seam_now}
    ti = thumb_of(i)
    if ti is None:
        return None
    if allow_fade and target_thumb is not None:
        p = pix(ti, target_thumb)
        if p <= fade_bar:
            return {"how": "fade", "pix": p}
    vi = _wrb._vec(head[i])
    if vi is None:
        return None
    best = None
    for k in range(max(i + 1, _wrb.ramp_start(head)), n):
        if (n - 1 - k) / fps > max_s:
            continue
        v = _wrb._vec(head[k])
        if v is None:
            return None                                  # a hole on the closing stretch: no film to trust
        g = _wrb._dist(vi, v)
        if g > gap_bar:
            continue
        tk = thumb_of(k)
        if tk is None:
            return None
        p = pix(ti, tk)
        if best is None or p < best[0]:
            best = (p, g, k)
    if best is None or best[0] > jump_bar:
        return None
    p, g, k = best
    return {"how": "rise", "j": k, "gap": g, "pix": p, "seam_s": (n - 1 - k) / fps, "jump": True}
