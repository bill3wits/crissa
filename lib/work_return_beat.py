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

THE FILMED RISE (build 29, HOUSE_WORK_RETURN_RISE, default 0 = the 0.5 s fade above, byte for byte): the fade shows two faces for about
0.3 s when the frozen frame is bowed (v2-work-down, tilt to -20). With the switch on, a lift from a bowed frame i jumps to the frame j on the
clip's own filmed rise (its last stretch, which ends on the anchor pose every desk loop ends on) whose head pose is nearest, hides the jump
with a short blend (HOUSE_WORK_RETURN_RISE_BLEND frames), plays the film j..end and takes the listen loop at the seam as queued: every
picture is film. rise_plan() is the pure choice; None = today's fade. Dials (read here, never as conductor globals: the tile key reads
every uppercase conductor global): _RISE_GAP (8.0 pose units), _RISE_MAX_S (2.0 s from j to the seam), _RISE_BLEND (3 frames).
Dials: HOUSE_WORK_RETURN_FLOOR (0|1), HOUSE_WORK_RETURN_FLOOR_LIFT (default 1; 0 = no fade up, the floor only, from whenever
she reached a listen loop), HOUSE_WORK_RETURN_FLOOR_EAR_URL (the ear's /health; default :CRISSA_PORT_STT).
"""
from __future__ import annotations

import json
import math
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


# ---- THE FILMED RISE (pure; no pixels) ----------------------------------------------------------------------------------
RISE_LIKE_GAP = 3.0        # frame i already this near the final pose: a fade between like poses shows no double face and is quicker
_RISE_TRACKS: dict = {}


# THE LIFT ROW (build 29 part I-3): "Lift: Smooth | Fast" in the Wall's menu, one key ("lift") in the same prefs file as Priority (read at
# each call, never cached across a change of the file: a flip takes effect on the next line, no restart). Smooth = the filmed rise AND her
# first word waits for her head to be up (HOLD_CLIPS only, at most rise_max_s()); Fast = today's quick fade and her voice at once.
# An environment switch is the kit operator's override and wins: HOUSE_WORK_RETURN_RISE pins the rise, HOUSE_WORK_RETURN_RISE_HOLD the hold.
LIFT_KEY = "lift"
HOLD_CLIPS = ("v2-work-down",)      # the heads-down clip: the only one whose first word may wait
HOLD_LOOKAHEAD_S = 0.6              # her sound's own lead (pad 0.4 + speaker 0.09 + margin): a head that bows within it is not "up" for the ask
_PREFS_CACHE: dict = {}


def _prefs_path() -> str:
    own = (os.environ.get("HOUSE_FACE_FIRST_PRIORITY_FILE") or "").strip()      # the one file the Priority row writes
    if own:
        return own
    try:
        import face_first_gate
        return str(face_first_gate.priority_path())
    except Exception:  # noqa: BLE001 - standalone
        home = (os.environ.get("CRISSA_HOME") or "").strip() or os.path.expanduser("~/.crissa")
        return (os.environ.get("HOUSE_WALL_PREFS") or "").strip() or os.path.join(os.path.expanduser(home), "house-wall-ascii.prefs.json")


def _prefs_paths() -> list:
    """The Priority file (_prefs_path) and the wall prefs file the player's menu route writes: on a kit whose unit pins
    HOUSE_FACE_FIRST_PRIORITY_FILE they are two files, and the row may have been written to either."""
    out = [_prefs_path()]
    try:
        import house_wall_prefs
        q = str(house_wall_prefs.PATH)
        if q not in out:
            out.append(q)
    except Exception:  # noqa: BLE001
        pass
    return out


def _lift_in(p):
    """(mtime_ns, "smooth"|"fast") when file p holds a lift value, else None."""
    try:
        st = os.stat(p)
        key = (st.st_mtime_ns, st.st_size)
        hit = _PREFS_CACHE.get(p)
        if hit and hit[0] == key:
            return (st.st_mtime_ns, hit[1]) if hit[1] else None
        with open(p, encoding="utf-8") as f:
            raw = json.load(f)
        v = None
        if isinstance(raw, dict) and LIFT_KEY in raw:
            v = "fast" if str(raw.get(LIFT_KEY)).strip().lower() == "fast" else "smooth"
        _PREFS_CACHE[p] = (key, v)
        return (st.st_mtime_ns, v) if v else None
    except Exception:  # noqa: BLE001
        return None


def lift_pref(path=None) -> str:
    """"smooth" (default, and for anything unreadable) or "fast", as the menu's Lift row stored it: the newest of the files that hold the key."""
    got = [g for g in (_lift_in(p) for p in ([path] if path else _prefs_paths())) if g]
    return max(got)[1] if got else "smooth"


def _env_flag(e, name):
    """True / False when the environment sets `name`, None when it does not."""
    raw = e.get(name)
    if raw is None or str(raw).strip() == "":
        return None
    return str(raw).strip().lower() in ("1", "true", "yes", "on")


def rise_pinned(env=None) -> bool:
    """The operator's environment fixes the rise: the Lift row cannot change it."""
    return _env_flag(os.environ if env is None else env, "HOUSE_WORK_RETURN_RISE") is not None


def rise_on(env=None) -> bool:
    """The filmed rise. An environment switch wins; with none, the Lift row (Smooth = on). An explicit env dict is read alone (pure)."""
    e = os.environ if env is None else env
    f = _env_flag(e, "HOUSE_WORK_RETURN_RISE")
    if f is not None:
        return f
    return False if env is not None else lift_pref() == "smooth"


def hold_on(env=None) -> bool:
    """Her first word waits for her head (the Smooth half of the row): the rise is on and HOUSE_WORK_RETURN_RISE_HOLD is not off."""
    e = os.environ if env is None else env
    f = _env_flag(e, "HOUSE_WORK_RETURN_RISE_HOLD")
    return rise_on(env) and (True if f is None else f)


def _num(name: str, default: float, env=None) -> float:
    e = os.environ if env is None else env
    try:
        v = float(str(e.get(name, "")).strip())
        return v if v == v and v >= 0 else default
    except ValueError:
        return default


def rise_gap(env=None) -> float:
    return _num("HOUSE_WORK_RETURN_RISE_GAP", 8.0, env)


def rise_max_s(env=None) -> float:
    return _num("HOUSE_WORK_RETURN_RISE_MAX_S", 2.0, env)


def rise_gain(env=None) -> float:
    """A jump is taken only when its gap is at most this share of frame i's own distance to the final pose (clamped 0.05..1.0)."""
    return max(0.05, min(1.0, _num("HOUSE_WORK_RETURN_RISE_GAIN", 0.5, env)))


def rise_up_deg(env=None) -> float:
    """HOUSE_WORK_RETURN_RISE_UP_DEG (default -10, tilt.json scale): while a rise is under way the drawn square is not painted on a
    frame of that clip whose tilt is below this."""
    e = os.environ if env is None else env
    try:
        v = float(str(e.get("HOUSE_WORK_RETURN_RISE_UP_DEG", "")).strip())
        return v if math.isfinite(v) else -10.0
    except ValueError:
        return -10.0


def rise_active(run, key, now) -> bool:
    """A rise {"key", "until"} is under way on clip `key` at time `now` (she has not left the clip and its window has not passed)."""
    try:
        return bool(run) and run.get("key") == key and float(now) < float(run.get("until"))
    except (TypeError, ValueError, AttributeError):
        return False


def up_bar_refuses(pitch, active: bool, env=None) -> bool:
    """The up bar: refuse the drawn square on this frame (its tilt `pitch`) only while a rise is active and the tilt is below the bar.
    No tilt on record = not refused."""
    return bool(active) and isinstance(pitch, (int, float)) and not isinstance(pitch, bool) and float(pitch) < rise_up_deg(env)


def rise_blend(env=None) -> int:
    return max(0, min(12, int(_num("HOUSE_WORK_RETURN_RISE_BLEND", 3, env))))


def _vec(f):
    """(pitch, yaw, roll, nose_x/4, nose_y/4, scale/4) of one head-track frame; None when any of it is missing or not a number."""
    try:
        v = (f["pose"][0], f["pose"][1], f["pose"][2], f["nose"][0] / 4.0, f["nose"][1] / 4.0, f["s"] / 4.0)
    except (TypeError, KeyError, IndexError, ValueError):
        return None
    if any(isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) for x in v):
        return None
    return tuple(float(x) for x in v)


def _dist(a, b) -> float:
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def ramp_start(frames) -> int:
    """The clip's last stretch: 24 frames before the last frame still far (over 12) from the final pose; 0 when the track is short."""
    last = _vec(frames[-1])
    far = [k for k in range(len(frames)) if (lambda v: v is not None and _dist(v, last) > 12.0)(_vec(frames[k]))]
    return max(0, (far[-1] if far else len(frames) - 1) - 24)


def rise_plan(frames, i, fps, *, n_frames=None, gap_bar=None, max_s=None, like_gap=RISE_LIKE_GAP, gain=None):
    """The filmed rise from frame i of a clip whose head track is `frames`: {"j", "gap", "seam_s", "jump"} or None (= today's fade).
    j is the frame to play on from (j == i, jump False: i is already on the rise, only the seam is waited for). None when: the track
    is missing, does not match the clip's frame count, or has a hole on i, the final frame or the last stretch; frame i is already
    within like_gap of the final pose; the best match is over gap_bar; no frame of the last stretch is within max_s of the clip's end (the candidates are only those that are)."""
    gap_bar = rise_gap() if gap_bar is None else float(gap_bar)
    gain = rise_gain() if gain is None else max(0.05, min(1.0, float(gain)))
    max_s = rise_max_s() if max_s is None else float(max_s)
    try:
        n = len(frames)
        fps = float(fps)
        i = int(i)
    except (TypeError, ValueError):
        return None
    if n < 8 or fps <= 0 or not (0 <= i < n) or (n_frames is not None and int(n_frames) != n):
        return None
    vi, vend = _vec(frames[i]), _vec(frames[-1])
    if vi is None or vend is None:
        return None
    r0 = ramp_start(frames)
    cands = []
    for k in range(max(i, r0), n):
        v = _vec(frames[k])
        if v is None:
            return None                      # a hole on the last stretch: no film to trust
        if (n - 1 - k) / fps <= max_s:       # only frames from which the seam is near enough (the time cap)
            cands.append((k, v))
    if _dist(vi, vend) <= like_gap or not cands:
        return None
    own = _dist(vi, vend)
    if i >= r0 and cands[0][0] == i:         # already on the rising stretch and the seam is near: no jump, wait for the seam
        if own <= 12.0:                      # a shallow loop has no rise to wait for: the fade
            return None
        return {"j": i, "gap": 0.0, "seam_s": (n - 1 - i) / fps, "jump": False}
    j, g = min(((k, _dist(vi, v)) for k, v in cands), key=lambda kv: kv[1])
    if g > gap_bar or g > gain * own:        # the jump must close most of the way, else today's fade
        return None
    return {"j": j, "gap": g, "seam_s": (n - 1 - j) / fps, "jump": True}


def rise_jump(frames, i, fps, **kw):
    """The frame to jump to (i itself = already on the rise) or None = today's fade."""
    p = rise_plan(frames, i, fps, **kw)
    return None if p is None else p["j"]


def load_track(pose_dir, stem):
    """<pose_dir>/<stem>.head.json's `frames`, kept against the file's mtime; None when unreadable."""
    path = os.path.join(str(pose_dir), stem + ".head.json")
    try:
        mt = os.stat(path).st_mtime_ns
        got = _RISE_TRACKS.get(path)
        if got is not None and got[0] == mt:
            return got[1]
        with open(path, encoding="utf-8") as fh:
            fr = json.load(fh).get("frames")
        fr = fr if isinstance(fr, list) else None
    except (OSError, ValueError, AttributeError):
        return None
    _RISE_TRACKS[path] = (mt, fr)
    return fr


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
        self.rising_until = 0.0        # the filmed rise is under way to the seam: the line's end on work does not end the floor

    def set_rising(self, until: float) -> None:
        with self.lock:
            self.rising_until = float(until)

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
            if self.air_camped and camped and not self.woke and now >= self.rising_until:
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
        self.rising_until = 0.0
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
