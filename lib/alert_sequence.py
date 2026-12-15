"""THE ALERT SEQUENCE AND THE READY WINDOW'S HOLD (build 29 part R; the owner 12-12 11:03 "these variations patched with a few fades into
endings would chain together for the up to 10 sec of working attentive"; 12-13 04:20 "can run until paused again then back to flourish mix").

Two pure things, stdlib only, dark behind ONE switch (HOUSE_ALERT_WINDOW, default 0; off = today, byte for byte):

1. A SEQUENCE is data in the library's own config (library.json key `alert_sequence`, carried from config/crissa-default-skin.json):
     {"stretches": {"A": {"clip": "v2-work-a", "first": 24, "last": 71}, ...},    # a named stretch of a clip: first and last frame, both played
      "order": ["A", "B", "C", "B", "A"],                                          # chained, then round again
      "fade_frames": 2,                                                            # the cross-fade at every change, in film frames
      "land_clip": "v2-work-a"}                                                    # the clip she is handed back to (default: the first stretch's)
   build_plan() turns it into the list of film frames the player shows, one entry per film frame, TIME IN FILM FRAMES (never an fps):
   a plain frame (clip, idx), or a blend of two real frames (clip, idx) -> (mix_clip, mix_idx) by weight w = j / (fade_frames + 1).
   The change from stretch p to stretch s replaces the first F frames of s: frame j (1..F) = the film's own frame p.last + j (the outgoing
   stretch played on) mixed toward s.first + j - 1 (the incoming stretch). The stretch keeps its length, nothing is slowed or doubled.
2. THE WINDOW: Window holds the hold time (renewed by every further notice) and the place on the plan; it says which plan entry is on at a
   time, and which entry a handing-back may be made at (a plain frame of the landing clip: the film simply goes on from idx + 1).

No mouth is ever painted on these frames: the player ends the window the moment her voice, a wake or a turn comes (conductor side).
Switches (read here, never as conductor globals: the tile key reads every uppercase conductor global):
  HOUSE_ALERT_WINDOW   (default 0; 1 = the alert sequence plays in the ready window)   -- needs the ready window (HOUSE_LIFT_READY)
  HOUSE_ALERT_HOLD_S   (default 10.0, 0.5..30: how long a notice holds her; every further notice renews it)
"""
from __future__ import annotations

import os
from typing import NamedTuple

MAX_FADE = 6
HOLD_DEFAULT_S, HOLD_MIN_S, HOLD_MAX_S = 10.0, 0.5, 30.0


def alert_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("HOUSE_ALERT_WINDOW", "0")).strip().lower() in ("1", "on", "true", "yes")


def hold_seconds(env=None) -> float:
    e = os.environ if env is None else env
    try:
        v = float(str(e.get("HOUSE_ALERT_HOLD_S", "")).strip())
        if v == v:
            return max(HOLD_MIN_S, min(HOLD_MAX_S, v))
    except ValueError:
        pass
    return HOLD_DEFAULT_S


class Entry(NamedTuple):
    clip: str
    idx: int
    mix_clip: str | None   # None = a plain frame
    mix_idx: int
    w: float               # weight of the mix frame (0 for a plain frame)
    stretch: str           # the name of the stretch this entry belongs to
    pos: int               # the entry's place in that stretch (0 = its first film frame)


class Sequence(NamedTuple):
    stretches: dict        # name -> (clip, first, last)
    order: tuple
    fade: int
    land_clip: str


def parse(cfg) -> Sequence | None:
    """The library's `alert_sequence` entry as a Sequence, or None when it is missing or wrong (the window then does not play it)."""
    try:
        if not isinstance(cfg, dict):
            return None
        raw = cfg.get("stretches")
        order = cfg.get("order")
        if not isinstance(raw, dict) or not raw or not isinstance(order, (list, tuple)) or not order:
            return None
        st = {}
        for name, row in raw.items():
            clip, a, b = str(row["clip"]), int(row["first"]), int(row["last"])
            if not clip or a < 0 or b <= a:
                return None
            st[str(name)] = (clip, a, b)
        if any(str(o) not in st for o in order):
            return None
        fade = int(cfg.get("fade_frames", 2))
        if not 0 <= fade <= MAX_FADE:
            return None
        order = tuple(str(o) for o in order)
        for o in order:                       # a stretch must be longer than its fade
            c, a, b = st[o]
            if b - a + 1 <= fade:
                return None
        land = str(cfg.get("land_clip") or st[order[0]][0])
        return Sequence(st, order, fade, land)
    except (KeyError, TypeError, ValueError):
        return None


def fits(seq: Sequence, nframes) -> bool:
    """Every film frame the plan will read exists: nframes(clip) = the clip's frame count (None = not loaded)."""
    need: dict = {}
    for name in set(seq.order):
        clip, a, b = seq.stretches[name]
        need[clip] = max(need.get(clip, 0), b + seq.fade + 1)
    for clip, top in need.items():
        n = nframes(clip)
        if n is None or int(n) < top:
            return False
    n = nframes(seq.land_clip)
    return n is not None and int(n) > 0


def build_plan(seq: Sequence) -> list:
    """The film frames of one round of the order (the round then repeats): see the module doc."""
    plan: list = []
    k = len(seq.order)
    for pos_in_order, name in enumerate(seq.order):
        clip, a, b = seq.stretches[name]
        pname = seq.order[pos_in_order - 1]               # [-1] = the last of the order: the round comes round
        pclip, pa, pb = seq.stretches[pname]
        F = seq.fade
        for p in range(0, b - a + 1):
            if p < F:
                j = p + 1
                plan.append(Entry(pclip, pb + j, clip, a + p, j / (F + 1.0), name, p))
            else:
                plan.append(Entry(clip, a + p, None, 0, 0.0, name, p))
    if k == 0:
        return []
    return plan


def entry_index(plan, clip: str, i: int) -> int | None:
    """Where on the plan the player joins when the film is on frame i of `clip`: the first PLAIN entry that is exactly that frame
    (no jump, no blend: she is already doing what the sequence shows). None = the film is not inside any stretch yet."""
    for d, e in enumerate(plan):
        if e.mix_clip is None and e.clip == clip and e.idx == int(i):
            return d
    return None


def landing_ok(e: Entry, land_clip: str) -> bool:
    """A handing-back may be made at this entry: a plain frame of the landing clip (the film goes on from idx + 1, nothing to blend)."""
    return e.mix_clip is None and e.clip == land_clip


def best_landing(plan, land_clip: str, cur, like) -> int | None:
    """Wake while a blend or another clip is on: the plain landing entry whose picture is nearest the one on the glass.
    like(entry) -> distance of that entry's picture to the glass now (smaller = more alike); cur is unused by the maths, kept for the log."""
    best = None
    for d, e in enumerate(plan):
        if not landing_ok(e, land_clip):
            continue
        v = like(e)
        if v is None:
            continue
        if best is None or v < best[0]:
            best = (v, d)
    return None if best is None else best[1]


class Window:
    """The ready window with the alert sequence: notice() opens or renews the hold; start() puts her on the plan; entry(now) says which
    film frame is shown; due(now) says the hold has run out (she then plays to the next landing entry and is handed back)."""

    def __init__(self, plan, fps: float = 24.0) -> None:
        self.plan = plan
        self.fps = float(fps)
        self.until = 0.0
        self.t0 = 0.0
        self.d0 = 0
        self.playing = False

    def notice(self, now: float, hold_s: float) -> str:
        """Open (or renew) the hold. 'open' = no window was on, 'renew' = it was and now runs from this notice for hold_s."""
        hold = max(HOLD_MIN_S, min(HOLD_MAX_S, float(hold_s)))
        was = now < self.until
        self.until = float(now) + hold
        return "renew" if was else "open"

    def start(self, now: float, d0: int) -> None:
        self.t0, self.d0, self.playing = float(now), int(d0) % len(self.plan), True

    def end(self) -> None:
        self.until, self.playing = 0.0, False

    def active(self, now: float) -> bool:
        return now < self.until

    def due(self, now: float) -> bool:
        return self.playing and now >= self.until

    def d_at(self, now: float) -> int:
        return (self.d0 + int(max(0.0, now - self.t0) * self.fps + 1e-9)) % len(self.plan)

    def entry(self, now: float) -> Entry:
        return self.plan[self.d_at(now)]
