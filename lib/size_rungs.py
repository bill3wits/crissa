"""THE SIZE RUNGS OF THE DRAWN HEAD (build 29, 12-15; the service's switch HOUSE_FLASHHEAD_SIZE_RUNGS, default 0 until the live drill).

His words 12-15: 'we go from pause clips to 500 pixels to 400 to 300 hi/med/low then frame rate ... then pause then tiles ... I want to see that struggle to keep
render'; and 'the rendered head resolution drop-down sequence is already hardcoded into menu options': the rungs ARE the menu's Face size sizes (Low 384, Med 448,
High 512; see FACE_SIZES below). Step 1's bench (share RESULT-20261215-b29-defence-ladder-step1-bench.md): a load about doubles a chunk's time at any size; frame
rate saves nothing; 320 moves the head (not a menu size). A size is chosen at a PIECE'S START and never inside a piece (the carried motion is size-shaped). The
ladder goes down one rung per piece while the evidence says the rung still loses (a rung holds one whole piece first), and up after it kept up.

  rungs(top, env)          -> [top, the menu's smaller sizes] (or [top])
  Ladder.choose(...)       -> the size for the piece that starts now, and a plain word ('full' / 'medium') when it changed
  lost_on_light(chunks...) -> did the last piece lose even on the light decoder"""
from __future__ import annotations

import os
import statistics

# ONE LIST: the menu's 'Face size' row (lib/wall_qt_menu_v2.py FACE_SIZES, lib/crissa_menu_v2.py FACE_SIZES; set by scripts/crissa-face-size.py). The rungs
# are these sizes below the one the menu configured; tests/test_size_rungs_20261215.py pins the three lists together so they cannot drift.
FACE_SIZES = (("low", "Low", 384), ("med", "Med", 448), ("high", "High", 512))
MULTIPLE = 16                 # the model's picture grid: 440 is refused (55 is odd)


def name_of(size: int) -> str:
    """The menu's own word for a size ('Low' / 'Med' / 'High'); a size off the menu takes the word of the largest menu size under it ('Low' under 384)."""
    best = FACE_SIZES[0][1]
    for _k, nm, sz in FACE_SIZES:
        if int(size) >= sz:
            best = nm
    return best


def switch_on(env=None) -> bool:
    env = os.environ if env is None else env
    return str(env.get("HOUSE_FLASHHEAD_SIZE_RUNGS", "0")).strip().lower() in ("1", "true", "yes", "on")


def turn_mode(env=None) -> str:
    """SIZE BY TURN (b30 12-17; HOUSE_FLASHHEAD_SIZE_TURN = report (default) | 1 | 0). His words 12-17: 'if we autodropped to mid res on first tool call we
    give 25% or more of the broadcast time per avg turn for tools turns ... It preserves continuity', and the step down is wanted 'for tools and in the fight
    sequence'. ON: a piece that starts while her brain runs a request (a tool round, her own answer still being written, another brain user) is drawn ONE
    rung down (512 -> 448), at the piece's start, no clip; the first piece that starts on a free card is the top again. Her brain no longer feeds the
    ladder's own evidence (which held the lower rung 90 s): the ladder moves only on lost pieces (448 still behind -> 384). REPORT: today's ladder, and a
    row naming the size the turn rule would pick. 0: off."""
    env = os.environ if env is None else env
    v = str(env.get("HOUSE_FLASHHEAD_SIZE_TURN", "report")).strip().lower()
    return "off" if v in ("0", "off", "false", "no") else ("on" if v in ("1", "on", "true", "yes") else "report")


def forecast_mode(env=None) -> str:
    """SIZE FORECAST (b30 12-22; HOUSE_FLASHHEAD_SIZE_FORECAST = report (default) | 1 | 0). At a piece's start the service runs the valve's own pure
    arithmetic (lib/relief_valve.py, unchanged) for this piece's length at the size the ladder chose and one rung lower. ON: a piece the valve would pause or send to
    the tiles at its size, and would carry with no pause one rung lower, is drawn on that lower rung (this piece only; the ladder's index does not move; never
    below the lowest rung the menu holds). REPORT: one `size_forecast` row per piece that would step; nothing changes. 0: off, nothing read."""
    env = os.environ if env is None else env
    v = str(env.get("HOUSE_FLASHHEAD_SIZE_FORECAST", "report")).strip().lower()
    return "off" if v in ("0", "off", "false", "no") else ("on" if v in ("1", "on", "true", "yes") else "report")


def signal_mode(env=None) -> str:
    """BRAIN SIGNAL (b30 12-18; HOUSE_FLASHHEAD_BRAIN_SIGNAL = report (default) | 1 | 0). The bridge tells the drawing service 'brain starting' just before any
    brain request (her tool round, a new turn, the judge, helpers, jobs) and 'brain done' after it. ON: the next piece STARTS one rung down (the same rung as
    SIZE BY TURN; a size is fixed for a whole piece, so it cannot step inside one) and goes back up on the first piece that starts HOLD seconds after
    'done'. Needs SIZE BY TURN on. REPORT: one 'brain_signal' row each time, saying what it would have done. 0: the signal is ignored."""
    env = os.environ if env is None else env
    v = str(env.get("HOUSE_FLASHHEAD_BRAIN_SIGNAL", "report")).strip().lower()
    return "off" if v in ("0", "off", "false", "no") else ("on" if v in ("1", "on", "true", "yes") else "report")


def signal_hold_s(env=None) -> float:
    env = os.environ if env is None else env
    return _f(env, "HOUSE_FLASHHEAD_BRAIN_SIGNAL_HOLD_S", 1.5)


def signal_first_hold_s(env=None) -> float:
    """(b30 SENTENCE START) How long after 'brain done' the FIRST piece of a session still counts the brain as busy: its answer is just ending and the card
    is still full of it (12-19 12:28: done at :48.8, the piece drew at :52.9 and its first chunk took 1.67 s). 0 = the plain hold above for every piece."""
    env = os.environ if env is None else env
    return max(0.0, _f(env, "HOUSE_FLASHHEAD_BRAIN_SIGNAL_FIRST_HOLD_S", 6.0))


def _on(env, key, default="1") -> bool:
    return str(env.get(key, default)).strip().lower() not in ("0", "off", "false", "no")


def signal_active(st: dict, now: float, hold_s: float = 1.5, ttl_s: float = 120.0) -> bool:
    """st = {"start": t or None, "done": t or None}: True from a start until hold_s after its done; a start with no done lapses after ttl_s."""
    start, done = st.get("start"), st.get("done")
    if start is None:
        return False
    if done is not None and done >= start:
        return now - done < hold_s
    return now - start < ttl_s


def _f(env, key, default):
    try:
        return float(env.get(key, default))
    except (TypeError, ValueError):
        return float(default)


SIZE_FLOOR = "HOUSE_FLASHHEAD_SIZE_FLOOR"


def floor_px(env=None) -> int:
    """(12-18 18:0x, his ruling after the 17:57 reading: 'We fallback to 440 then run some time grabbacks renders. last resort tiles') the smallest size a
    RUNG may draw: 448 (the menu's Med). Below it the ladder's next rung is the held voice + a time-buying clip, never a smaller face. 384 = the 12-16 ladder."""
    env = os.environ if env is None else env
    try:
        return int(float(env.get(SIZE_FLOOR, 448)))
    except (TypeError, ValueError):
        return 448


def rungs(top: int, env=None) -> list:
    """[top, then the menu's smaller sizes down to the floor, largest first]. His Wall 512 -> [512, 448]; a kit at 448 -> [448]; at 384 no rung (the menu's
    own size is the top, never refused). The top is whatever the menu configured (never hard-coded here). Off = [top]. HOUSE_FLASHHEAD_SIZE_FLOOR (default
    448) is the lowest rung; HOUSE_FLASHHEAD_SIZE_RUNG_LIST (comma sizes) may narrow it for a test."""
    env = os.environ if env is None else env
    top = int(top)
    if not switch_on(env):
        return [top]
    floor = floor_px(env)
    allowed = sorted((sz for _k, _n, sz in FACE_SIZES if floor <= sz < top), reverse=True)
    raw = str(env.get("HOUSE_FLASHHEAD_SIZE_RUNG_LIST", "")).replace(" ", "")
    if raw:
        want = set()
        for part in raw.split(","):
            try:
                want.add(int(part))
            except ValueError:
                pass
        allowed = [a for a in allowed if a in want]
    return [top] + [a for a in allowed if a % MULTIPLE == 0]


def label(size: int, n: int = 0) -> str:
    """The word the Wall's log shows: the menu's own ('Low' / 'Med' / 'High')."""
    return name_of(size)


def lost_on_light(chunks, chunk_s: float, *, n_min: int = 2, rho_max: float = 1.0) -> bool:
    """chunks = [(decoder, seconds the chunk took)] of the piece that just ended. True when at least n_min were drawn on the light decoder and their median
    took longer than the speech they carry (rho over rho_max): the light decoder alone did not keep up."""
    small = [float(t) for d, t in chunks if str(d) == "small"]
    if len(small) < int(n_min) or chunk_s <= 0:
        return False
    return statistics.median(small) / float(chunk_s) > float(rho_max)


class Ladder:
    """The rung state. choose() is called once at the start of a piece."""

    def __init__(self, sizes, env=None, clock=None):
        env = os.environ if env is None else env
        self.sizes = [int(s) for s in sizes]
        self.idx = 0
        self.keep_up_s = _f(env, "HOUSE_FLASHHEAD_SIZE_KEEP_UP_S", 90.0)      # kept up this long: one rung back up
        self.min_hold_s = _f(env, "HOUSE_FLASHHEAD_SIZE_MIN_HOLD_S", 0.0)     # seconds a rung holds at least (it always holds one whole piece)
        self.pieces_since = 99
        self.long_s = _f(env, "HOUSE_FLASHHEAD_SIZE_POSE_LONG_S", 8.0)        # a pose reading's first piece over this opens one rung down
        self.pose_gap_s = _f(env, "HOUSE_FLASHHEAD_SIZE_POSE_GAP_S", 6.0)     # a first piece: no piece ended within this
        self.changed_at = -1e9
        self.bad_at = -1e9
        self.rows: list = []
        self.clock = clock
        self.turn = turn_mode(env)
        self.forecast = forecast_mode(env)       # (b30 SIZE FORECAST) read by the service's _size_for; choose() does not use it
        # (b30 SENTENCE START 12-19) NO CLIMB WHILE THE CARD IS CONTESTED: no step back UP while the brain / a job / a slow chunk holds the card, and not until
        # the card has been free CLIMB_QUIET_S (12:31:05 stepped 384 -> 448 'kept up for 96 s' under a document job and lost again). 0 = as before.
        self.no_climb = _on(env, "HOUSE_FLASHHEAD_SIZE_NO_CLIMB")
        self.climb_quiet_s = _f(env, "HOUSE_FLASHHEAD_SIZE_CLIMB_QUIET_S", 20.0)
        # a piece that starts while the card is contested (its last chunk slower than the line at this size) opens one rung further DOWN, not only after it lost.
        self.contested_down = _on(env, "HOUSE_FLASHHEAD_SIZE_CONTESTED_DOWN")
        self.idle_reset_s = max(0.0, _f(env, "HOUSE_FLASHHEAD_SIZE_IDLE_RESET_S", 90.0))
        self.busy_at = -1e9

    _lost_idx = 0               # (SIZE BY TURN report) the rung the lost-piece evidence alone would hold: its own small shadow ladder
    _lost_at = -1e9

    def _lost_note(self, now: float, lost: bool) -> None:
        if lost and self._lost_idx < len(self.sizes) - 1:
            self._lost_idx, self._lost_at = self._lost_idx + 1, now
        elif (not lost) and self._lost_idx > 0 and now - self._lost_at >= self.keep_up_s:
            self._lost_idx, self._lost_at = self._lost_idx - 1, now

    @property
    def top(self) -> int:
        return self.sizes[0]

    def size(self) -> int:
        return self.sizes[self.idx]

    def choose(self, now: float, *, lost: bool = False, brain_busy: bool = False, pose_long_first: bool = False, contested: bool = False,
               idle_s: float | None = None) -> dict:
        """-> {"size", "idx", "label", "changed": bool, "why", "opened_low": bool}. The size of the piece that starts now."""
        if len(self.sizes) < 2:
            return {"size": self.top, "idx": 0, "label": label(self.top), "changed": False, "why": "no rungs", "opened_low": False}
        if self.turn == "on":
            last_size, last_idx = getattr(self, "_last_size", self.top), getattr(self, "_last_idx", 0)
            if lost and last_idx > self.idx:
                self.idx = last_idx            # the piece that lost was drawn on the turn's rung: the ladder steps on from THERE (448 behind -> 384)
            d = self._choose(now, lost=lost, brain_busy=False, pose_long_first=pose_long_first, contested=contested, hold_up=brain_busy, idle_s=idle_s)
            d.update(self.turn_pick(d, brain_busy))
            if d["turn_size"] != d["size"]:
                idx = self.sizes.index(d["turn_size"])
                d.update(size=d["turn_size"], idx=idx, label=label(d["turn_size"]), why=d["turn_why"])
            if d["size"] != last_size:
                d["changed"] = True
                d["why"] = d["why"] or d["turn_why"]
            self._last_size, self._last_idx = d["size"], d["idx"]
            return d
        d = self._choose(now, lost=lost, brain_busy=brain_busy, pose_long_first=pose_long_first, contested=contested, hold_up=brain_busy, idle_s=idle_s)
        if self.turn == "report":
            # what the turn rule would pick: the ladder without her brain as evidence (its lost-piece rung), then one rung down while busy
            base = self.sizes[min(self._lost_idx, len(self.sizes) - 1)]
            d.update(self.turn_pick(dict(d, size=base), brain_busy))
        return d

    def turn_pick(self, d: dict, brain_busy: bool) -> dict:
        """{turn_size, turn_why}: one rung under the top while her brain runs a request, else the size d already has (pure on d)."""
        size = int(d["size"])
        if brain_busy and size == self.top and len(self.sizes) > 1:
            return {"turn_size": self.sizes[1], "turn_why": "a brain or tool turn holds the card: this piece at %d" % self.sizes[1]}
        if brain_busy:
            return {"turn_size": size, "turn_why": "a brain or tool turn holds the card: already under the top"}
        return {"turn_size": size, "turn_why": "the card is free" if size == self.top else "the card is free; the ladder holds %d (lost pieces)" % size}

    def _choose(self, now: float, *, lost: bool = False, brain_busy: bool = False, pose_long_first: bool = False,
                contested: bool = False, hold_up: bool = False, idle_s: float | None = None) -> dict:
        self._lost_note(now, lost)
        idle_reset = bool(self.idle_reset_s > 0 and idle_s is not None and float(idle_s) >= self.idle_reset_s)
        contested = bool(contested and self.contested_down)
        if self.no_climb and (hold_up or brain_busy or contested):
            self.busy_at = now
        bad = bool(lost or brain_busy or contested)
        if (idle_reset and (not bad) and self._lost_idx > 0
                and not (self.no_climb and (hold_up or now - self.busy_at < self.climb_quiet_s))):
            self._lost_idx = 0
        self.pieces_since += 1
        if bad:
            self.bad_at = now
        old, why = self.idx, ""
        held_for = now - self.changed_at
        whole = self.pieces_since >= 2        # the piece after a step is drawn on the new rung; the evidence of THAT piece reaches the start after it
        if bad and self.idx < len(self.sizes) - 1 and held_for >= self.min_hold_s and whole:
            self.idx += 1
            why = "the last piece lost on the light decoder" if lost else ("the card is contested" if (contested and not brain_busy) else "her brain is busy")
        elif (idle_reset and (not bad) and self.idx > 0 and held_for >= self.min_hold_s
              and not (self.no_climb and (hold_up or now - self.busy_at < self.climb_quiet_s))):
            self.idx = 0
            why = "idle for %d s: back to %d" % (int(idle_s), self.top)
        elif ((not bad) and self.idx > 0 and held_for >= self.min_hold_s and whole and now - self.bad_at >= self.keep_up_s
              and not (self.no_climb and (hold_up or now - self.busy_at < self.climb_quiet_s))):
            self.idx -= 1
            why = "kept up for %d s" % int(now - self.bad_at)
        changed = self.idx != old
        if changed:
            self.changed_at, self.pieces_since = now, 0
            self.rows.append({"ts": now, "from": self.sizes[old], "to": self.sizes[self.idx], "label": label(self.sizes[self.idx]), "why": why})
            del self.rows[:-40]
        idx = self.idx
        opened_low = False
        if pose_long_first and idx == 0:
            idx, opened_low = 1, True              # in the pose a long first piece opens one rung down; the next piece is the ladder's own again
            why = why or "a long first piece in the pose opens on %d" % self.sizes[1]
        return {"size": self.sizes[idx], "idx": idx, "label": label(self.sizes[idx]), "changed": changed or opened_low, "why": why,
                "opened_low": opened_low}
