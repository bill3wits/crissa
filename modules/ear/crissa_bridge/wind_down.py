"""WIND DOWN ON A SUSTAINED, LOUD-ENOUGH VOICE (build 30, 12-22).

HIS WORDS 12-22: "i would like her to wind down to stop if a sustained sentence is on angle to her volume, relevant and
maybe soon if I am looking at screen" / "like any human with maybe loud enough voice would tend to pause at least until
not me" / "'not to me' judgement made".

WHAT IS MISSING. A line already sounding is stopped today only when his whole sentence has been decoded and judged (or by
her name / a stop word). The first-frame hold acted too early (coughs, her own echo). This sits between: a SUSTAINED voice
that is LOUD ENOUGH over her learned echo level pauses her, gently, and the pause ends by the existing judgement.

THE EVIDENCE is the bare-metal mic flag only (lib/mic_in_use.py): no words, no model, no word list.
  - in_use true, fresh, basis "learned" (her echo level is known on this machine);
  - db >= echo_db + EAR_BRIDGE_WIND_DOWN_MARGIN_DB (16: his voice sits 21-31 dB over the learned echo, room talk about 12,
    her own leftover at most about 7); no learned echo level = no evidence = never acts;
  - held without a break for EAR_BRIDGE_WIND_DOWN_SUSTAIN_S (0.9), or EAR_BRIDGE_WIND_DOWN_SUSTAIN_FACING_S (0.45) while a
    fresh "facing the screen" fact is true (EAR_BRIDGE_WIND_DOWN_FACING=0 ignores the fact).

Switch EAR_BRIDGE_WIND_DOWN = report (DEFAULT: rows only) | 1 (pause) | 0 (nothing consulted).

THE ACT (mode 1) is the mouth_pause road: voice stops after a short fade, the line's drawn pieces stop, the work goes on,
the cancel token does not move; a hold starts in mic_hold.HOLD with why "wind_down", so what follows is the existing road
(words -> route -> pass / join / aside / judge; no words -> she goes on from the top of the sentence).

GUARDS: one wind-down per line; two that ended with no words inside 60 s disarm it for 60 s; any error = today.

This file is pure logic plus the fade; the bridge wires it (ear_bridge.py: _wind_down_*).
"""
from __future__ import annotations

import os
import re
import subprocess
import threading
import time
from collections import deque

CUT_WHY = "wind_down"
FLAG_FRESH_S = 1.0           # the flag is rewritten every 0.3 s while in_use: a frame older than this is not evidence
MAX_NOWORD = 2
NOWORD_WINDOW_S = 60.0
DISARM_S = 60.0
FACING_FRESH_S = 2.0
_OFF = ("0", "false", "no", "off", "")


def mode(env=None) -> str:
    e = os.environ if env is None else env
    v = str(e.get("EAR_BRIDGE_WIND_DOWN", "report")).strip().lower()
    if v in ("1", "true", "yes", "on"):
        return "1"
    if v in _OFF:
        return "0"
    return "report"


def _f(name: str, default: float, env=None) -> float:
    e = os.environ if env is None else env
    try:
        return float(e.get(name, "") or default)
    except (TypeError, ValueError):
        return default


def margin_db(env=None) -> float:
    return _f("EAR_BRIDGE_WIND_DOWN_MARGIN_DB", 16.0, env)


def sustain_s(env=None) -> float:
    return max(0.0, _f("EAR_BRIDGE_WIND_DOWN_SUSTAIN_S", 0.9, env))


def sustain_facing_s(env=None) -> float:
    return max(0.0, _f("EAR_BRIDGE_WIND_DOWN_SUSTAIN_FACING_S", 0.45, env))


def heard_s(env=None) -> float:
    """EAR_BRIDGE_WIND_DOWN_HEARD_S (2.0): how long a cut whose words have come ('heard') still counts as a cut in flight.
    Live 12-23 06:12-06:15: a name-led turn goes the wake road, which never says 'took', so 'heard' stood for minutes and
    the rule was out of scope for the next reading (three seconds of the User's voice, 29 dB over: no row). A large value = as before."""
    return max(0.0, _f("EAR_BRIDGE_WIND_DOWN_HEARD_S", 2.0, env))


def fade_ms(env=None) -> float:
    return max(0.0, _f("EAR_BRIDGE_WIND_DOWN_FADE_MS", 180.0, env))


def facing_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("EAR_BRIDGE_WIND_DOWN_FACING", "1")).strip().lower() not in _OFF


def ear_tags_episode(env=None) -> bool:
    """The ear takes the bridge's tell (POST /v1/ear/hold -> barge.Probe.tag) that a voice already going is the episode that
    paused her, so its decode carries barge_id and its end is told. BUILT 12-22 (acting): default ON; EAR_BRIDGE_WIND_DOWN_EAR_TAGS=0
    is the kill (mode 1 then refuses to pause and says so in the row, as before the tell existed)."""
    e = os.environ if env is None else env
    return str(e.get("EAR_BRIDGE_WIND_DOWN_EAR_TAGS", "1")).strip().lower() not in _OFF


def tag_timeout_s(env=None) -> float:
    """The tell to the ear never waits longer than this (an own thread; the pause is already done)."""
    return max(0.1, _f("EAR_BRIDGE_WIND_DOWN_TAG_TIMEOUT_S", 0.5, env))


def unknown_mode(env=None) -> str:
    """EAR_BRIDGE_WIND_DOWN_UNKNOWN = resume (default) | route. A paused episode whose own-voice verdict is NOBODY, or UNMATCHED
    with a print under the ear's low dial (and no name / stop word in the words) gets her line RESUMED and its words go the road a
    voice with no hold would have gone (not his guidance). route = the words take the hold's road as for any held voice.
    EAR_PRINT_IS_FACT = 1 (place "slow_stop", build 31) answers route whatever this switch says: a low print undoes no pause."""
    e = os.environ if env is None else env
    try:
        from . import own_verdict
        if own_verdict.print_fact_on("slow_stop", e):
            return "route"
    except Exception:  # noqa: BLE001 - the switch of this place alone
        pass
    return "route" if str(e.get("EAR_BRIDGE_WIND_DOWN_UNKNOWN", "resume")).strip().lower() == "route" else "resume"


# ---------------------------------------------------------------- the evidence

def evidence(state: dict | None, now: float, env=None) -> tuple[bool, str, dict]:
    """(loud_and_human, why, info) from one read of the mic flag. Never raises."""
    try:
        st = state if isinstance(state, dict) else {}
        if not st:
            return False, "no_flag", {}
        if not st.get("in_use"):
            return False, "quiet", {}
        try:
            upd = float(st.get("updated_ts") or 0.0)
        except (TypeError, ValueError):
            upd = 0.0
        if not upd or (now - upd) > FLAG_FRESH_S:
            return False, "stale", {}
        if str(st.get("basis") or "") != "learned":
            return False, "basis_%s" % (st.get("basis") or "none"), {}
        db, echo = st.get("db"), st.get("echo_db")
        if db is None or echo is None:
            return False, "no_level", {}
        db, echo = float(db), float(echo)
        over = db - echo
        info = {"db": db, "echo_db": echo, "over_db": round(over, 1)}
        if over < margin_db(env):
            return False, "under_margin", info
        return True, "loud", info
    except Exception:  # noqa: BLE001 - any error = no evidence
        return False, "error", {}


class Watch:
    """The pure state machine: one call per read of the flag (about every 50 ms) while a line sounds."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.since: float | None = None
        self.fired_lines: deque = deque(maxlen=32)
        self._noword: deque = deque(maxlen=8)
        self.disarmed_until = 0.0
        self.ep: dict = {}                       # the episode awaiting its outcome

    def reset_clock(self) -> None:
        self.since = None

    def feed(self, now: float, state: dict | None, *, line_key, in_scope: bool, facing: bool | None = None,
             facing_ts: float | None = None, env=None) -> dict | None:
        """None, or the decision row {act: 'fire', sustain_s, db, echo_db, over_db, facing, ...} (once per line)."""
        m = mode(env)
        if m == "0":
            self.since = None
            return None
        if not in_scope or line_key is None:
            self.since = None
            return None
        with self._lock:
            if now < self.disarmed_until:
                self.since = None
                return None
            if line_key in self.fired_lines:
                return None
        ok, why, info = evidence(state, now, env)
        if not ok:
            self.since = None
            return None
        if self.since is None:
            self.since = now
        fc = None
        if facing_on(env) and facing is not None and facing_ts is not None:
            fc = bool(facing) and (now - float(facing_ts)) <= FACING_FRESH_S
        need = sustain_facing_s(env) if fc else sustain_s(env)
        held = now - self.since
        if held < need:
            return None
        with self._lock:
            self.fired_lines.append(line_key)
            row = {"id": "wd-%d" % int(now * 1000), "held_s": round(held, 2), "need_s": need, "facing": fc,
                   "at": now, **info, "mode": m}
            self.ep = {"id": row["id"], "at": now, "act": "would", "done": False}
        self.since = None
        return row

    def mark_acted(self, act: str) -> None:
        with self._lock:
            if self.ep:
                self.ep["act"] = act

    def open_id(self, now: float, max_age_s: float = 40.0) -> str | None:
        with self._lock:
            ep = self.ep
            if ep and not ep.get("done") and (now - float(ep["at"])) <= max_age_s:
                return ep["id"]
        return None

    def outcome(self, now: float, *, route: str = "", action: str = "", to_her: bool | None = None,
                no_words: bool = False, count: bool = False, env=None) -> dict | None:
        """The one outcome row of the open episode (None when none is open). A paused episode that ended with no words
        counts toward the disarm; so does count=True (an unknown voice's or a refused NOBODY pause: repeated leaks must not keep pausing the line)."""
        with self._lock:
            ep = self.ep
            if not ep or ep.get("done"):
                return None
            ep["done"] = True
            row = {"id": ep["id"], "act": ep.get("act"), "route": route or ("no_words" if no_words else ""),
                   "action": action or ("no_words" if no_words else ""), "to_her": to_her,
                   "after_s": round(now - float(ep["at"]), 2)}
            if (no_words or count) and ep.get("act") == "paused":
                self._noword.append(now)
                recent = [t for t in self._noword if now - t <= NOWORD_WINDOW_S]
                if len(recent) >= MAX_NOWORD:
                    self.disarmed_until = now + DISARM_S
                    self._noword.clear()
                    row["disarmed_s"] = DISARM_S
            return row

    def clear(self) -> None:
        with self._lock:
            self.since = None
            self.fired_lines.clear()
            self._noword.clear()
            self.disarmed_until = 0.0
            self.ep = {}


def to_her_from_judge(action: str) -> bool | None:
    """The judge's verdict as 'was it to her': STOP / PAUSE / CONTINUE = yes, IGNORE = no (no word list: the verdict is the
    existing judge's)."""
    a = str(action or "").upper()
    if a == "IGNORE":
        return False
    if a in ("STOP", "PAUSE", "CONTINUE"):
        return True
    return None


# ---------------------------------------------------------------- the fade

_INPUT = re.compile(r"^Sink Input #(\d+)", re.M)
_PID = re.compile(r'application\.process\.id\s*=\s*"(\d+)"')
_VOL = re.compile(r"Volume:.*?(\d+)%")


def _pactl(args: list, timeout: float) -> str | None:
    try:
        r = subprocess.run(["pactl"] + list(args), capture_output=True, text=True, timeout=timeout)
        return r.stdout if r.returncode == 0 else None
    except Exception:  # noqa: BLE001
        return None


def descendants(pid: int) -> set:
    """pid and its child processes (the speaker's own player), from /proc. Never raises."""
    out = {int(pid)}
    todo = [int(pid)]
    try:
        while todo:
            p = todo.pop()
            for tdir in os.listdir("/proc/%d/task" % p):
                try:
                    with open("/proc/%d/task/%s/children" % (p, tdir)) as fh:
                        for c in fh.read().split():
                            c = int(c)
                            if c not in out:
                                out.add(c)
                                todo.append(c)
                except OSError:
                    continue
    except OSError:
        pass
    return out


def find_stream(pids: set, run=None, budget_s: float = 0.04) -> tuple[int, int] | None:
    """(sink-input index, its volume percent) of the stream owned by one of `pids`, or None. `run(args, timeout)` -> text."""
    run = run or _pactl
    txt = run(["list", "sink-inputs"], budget_s)
    if not txt:
        return None
    parts = re.split(r"(?m)^(?=Sink Input #)", txt)
    for blk in parts:
        m = _INPUT.match(blk)
        pm = _PID.search(blk)
        if not (m and pm):
            continue
        if int(pm.group(1)) in pids:
            vm = _VOL.search(blk)
            return int(m.group(1)), (int(vm.group(1)) if vm else 100)
    return None


def fade(pid: int | None, *, ms: float | None = None, steps: int = 5, run=None, sleep=time.sleep, clock=time.monotonic,
         pids=None, env=None) -> dict:
    """Ramp the speaker's own sink input to zero over `ms` (never the sink's master volume). {"faded": bool, ...}; the whole
    thing is bounded by ms + 60 ms and never raises. ms 0 = no pactl call. Stream not found = no fade (stop as today)."""
    t0 = clock()
    ms = fade_ms(env) if ms is None else float(ms)
    try:
        if ms <= 0 or pid is None:
            return {"faded": False, "why": "no_fade", "ms": 0}
        run = run or _pactl
        got = find_stream(pids if pids is not None else descendants(int(pid)), run=run)
        if got is None:
            return {"faded": False, "why": "no_stream", "ms": round((clock() - t0) * 1000, 1)}
        idx, start = got
        n = max(4, min(6, int(steps)))
        gap = ms / 1000.0 / n
        for i in range(1, n + 1):
            if (clock() - t0) * 1000.0 > ms + 60.0 - 15.0:
                break
            run(["set-sink-input-volume", str(idx), "%d%%" % int(round(start * (1.0 - i / n)))], 0.05)
            sleep(gap)
        return {"faded": True, "why": "ok", "index": idx, "steps": n, "ms": round((clock() - t0) * 1000, 1)}
    except Exception as e:  # noqa: BLE001
        return {"faded": False, "why": "error:%s" % type(e).__name__, "ms": round((clock() - t0) * 1000, 1)}
