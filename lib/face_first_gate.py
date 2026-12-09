"""HER FACE FIRST: a gate on OTHER work in front of her brain (2026-12-06, crissa-cb's job 5; DARK, off by default).

HIS IDEA 12-06 03:3x "Pause other work while she talks?": other callers of her brain (:8000) wait while she is on the air and run
in her pauses. Design and what the pinned SGLang can and cannot do: share DESIGN-20261206-her-face-first.md.

THE RULES (a failing-first test each, tests/test_face_first_gate_20261206.py):
  - off unless HOUSE_FACE_FIRST=1: every request passes, nothing logged;
  - every caller carries the header `x-house-lane: her|other`; ONLY `other` is gated; an unlabeled caller counts as `her`
    (never held by mistake) and is listed once in the log so it can be labeled;
  - her own lane, her tool rounds (tool_round=True) and anything urgent are never held;
  - an `other` request is held while she is on the air and released only into one of her pauses (state.in_pause), and only when
    the bank is over the floor (state.bank_s >= state.floor_s, when both are given); at most `release_n` (default 1) per pause;
  - the cap HOUSE_FACE_FIRST_MAX_WAIT_S (default 120 s, his word owed) lets it through whatever she is doing;
  - a request already running is never cancelled (the gate only decides when a NEW request starts);
  - a state that cannot be read never blocks work (fails open);
  - one log line per hold and one per release with the seconds waited.
The gate is CLIENT-SIDE admission: a caller calls Gate.admit(...) before it posts to :8000 (scripts/LOAD-DIAL's --lane other does).
Kill: HOUSE_FACE_FIRST unset or 0.
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time
import urllib.request
from dataclasses import dataclass

LANE_HEADER = "x-house-lane"
DEFAULT_MAX_WAIT_S = 120.0


def default_state_url() -> str:
    """The player's /v1/state from the kit's port table (an install with a port offset asks ITS player, never another one)."""
    try:
        import crissa_ports as _ports
    except ImportError:
        _here = os.path.dirname(os.path.abspath(__file__))
        if _here not in sys.path:
            sys.path.insert(0, _here)
        try:
            import crissa_ports as _ports
        except ImportError:
            return "http://127.0.0.1:8100/v1/state"
    return _ports.url("player") + "/v1/state"


PRIORITY_KEY = "priority"          # the ONE stored setting both Walls read: "speech" (default) | "tasks"


def priority_path() -> str:
    """ONE WRITER, ONE FILE: the path the menu's route writes (crissa_menu_v2.prefs_path = house_wall_prefs.PATH: HOUSE_WALL_PREFS, else
    <state home>/house-wall-ascii.prefs.json, the kit's OWN prefs name; state home = CRISSA_HOME, else the install manifest's, else
    ~/.crissa). HOUSE_FACE_FIRST_PRIORITY_FILE overrides (tests). A kit's own module is asked first, so both ends cannot disagree."""
    own = (os.environ.get("HOUSE_FACE_FIRST_PRIORITY_FILE") or "").strip()
    if own:
        return own
    try:
        import house_wall_prefs
        return str(house_wall_prefs.PATH)
    except Exception:  # noqa: BLE001 - standalone (the forwarder outside a kit): the same rule by hand
        own = (os.environ.get("HOUSE_WALL_PREFS") or "").strip()
        home = (os.environ.get("CRISSA_HOME") or "").strip() or os.path.expanduser("~/.crissa")
        return own or os.path.join(os.path.expanduser(home), "house-wall-ascii.prefs.json")


def priority_now(path: str | None = None) -> str:
    """"speech" unless the stored setting says "tasks" (read at every request and every poll, so a flip needs no restart).
    Anything unreadable or unknown is "speech" (his default, 12-06 06:38)."""
    try:
        with open(path or priority_path(), encoding="utf-8") as f:
            v = str((json.load(f) or {}).get(PRIORITY_KEY) or "speech").strip().lower()
        return "tasks" if v == "tasks" else "speech"
    except Exception:  # noqa: BLE001
        return "speech"


def enabled_from_env() -> bool:
    return os.environ.get("HOUSE_FACE_FIRST", "0").strip().lower() in ("1", "true", "on", "yes")


def max_wait_from_env() -> float:
    try:
        v = float(os.environ.get("HOUSE_FACE_FIRST_MAX_WAIT_S", DEFAULT_MAX_WAIT_S))
        return v if v > 0 else DEFAULT_MAX_WAIT_S
    except ValueError:
        return DEFAULT_MAX_WAIT_S


def lane_of(headers) -> tuple[str, bool]:
    """(lane, labeled): `other` only when the header says so; anything else is `her` (labeled False when absent or unknown)."""
    for k, v in (headers or {}).items():
        if str(k).lower() == LANE_HEADER:
            v = str(v).strip().lower()
            if v in ("her", "other"):
                return v, True
    return "her", False


def state_from_http(url: str | None = None, timeout: float = 1.5, opener=urllib.request.urlopen) -> dict:
    """She is on the air when the Wall's state says so. That state carries no pause field, so a release comes when she is OFF the
    air; a richer signal (in_pause, bank_s, floor_s from the valve record) replaces this one later. Unreadable = not on the air."""
    try:
        with opener(url or default_state_url(), timeout=timeout) as r:
            d = json.loads(r.read() or b"{}")
        return {"on_air": bool(d.get("on_air")), "in_pause": False}
    except Exception:  # noqa: BLE001 - fail open
        return {"on_air": False, "in_pause": False}


def state_from_signal(path: str, ttl_s: float = 3.0, fallback=None, now=None) -> dict:
    """The valve's published record when it is fresh (on_air, in_pause, bank_s, floor_s: lib/face_first_signal.py), else the fallback
    (the Wall's on_air). A stale or missing record is never read as 'in a pause'."""
    try:
        import face_first_signal as sig
    except ImportError:
        import importlib.util
        spec = importlib.util.spec_from_file_location("face_first_signal", os.path.join(os.path.dirname(__file__), "face_first_signal.py"))
        sig = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sig)
    rec = sig.read(path, ttl_s=ttl_s, now=now)
    if rec is not None:
        return rec
    return (fallback or state_from_http)()


def state_with_turn(inner, turn_file: str, max_age_s: float, now=None):
    """(design §8) a voice turn that is open counts as 'on the air' from his words to the end of her reply, so the thinking gap between
    his words and her first sound is held too. The release into a pause still comes from the valve's own record (in_pause), which
    only exists inside a reply. A finished reply (reply_done) stops counting once her sound is off the air. Fail open."""
    def fn():
        st = dict(inner() or {})
        try:
            import face_first_signal as sig
        except ImportError:
            import importlib.util
            spec = importlib.util.spec_from_file_location("face_first_signal", os.path.join(os.path.dirname(__file__), "face_first_signal.py"))
            sig = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(sig)
        t = sig.read_turn(turn_file, max_age_s=max_age_s, now=now)
        if t is not None and not (t.get("reply_done") and not st.get("on_air")):
            st["on_air"] = True
            st["turn_open"] = True
        return st
    return fn


def default_state_fn():
    """HOUSE_FACE_FIRST_SIGNAL set = the valve's record with the Wall's on_air behind it; unset = the Wall's on_air alone. With a signal
    file set, the voice-turn-open record beside it (HOUSE_FACE_FIRST_TURN_FILE or <signal>.turn) is read too."""
    p = os.environ.get("HOUSE_FACE_FIRST_SIGNAL", "").strip()
    if not p:
        return state_from_http
    base = (lambda: state_from_signal(p))
    tf = os.environ.get("HOUSE_FACE_FIRST_TURN_FILE", "").strip() or (p + ".turn")
    return state_with_turn(base, tf, max_wait_from_env() + 10.0)


@dataclass
class Admission:
    outcome: str      # off | her | urgent | passed | released | cap
    held_s: float = 0.0


def _stderr_log(line: str) -> None:
    path = os.environ.get("HOUSE_FACE_FIRST_LOG", "")
    if path:
        try:
            with open(path, "a") as f:
                f.write(line + "\n")
            return
        except OSError:
            pass
    print(line, file=sys.stderr, flush=True)


class Gate:
    def __init__(self, state_fn=None, clock=time.monotonic, sleep=time.sleep, log=None, enabled: bool | None = None,
                 max_wait_s: float | None = None, release_n: int | None = None, poll_s: float = 0.25):
        self.state_fn = state_fn or default_state_fn()
        self.clock, self.sleep = clock, sleep
        self.log = log or _stderr_log
        self.enabled = enabled_from_env() if enabled is None else bool(enabled)
        self.max_wait_s = max_wait_from_env() if max_wait_s is None else float(max_wait_s)
        self.release_n = max(1, int(os.environ.get("HOUSE_FACE_FIRST_RELEASE_N", "1") if release_n is None else release_n))
        self.poll_s = poll_s
        self._lock = threading.Lock()
        self._in_pause = False
        self._left = 0                 # releases still open in the pause she is in now
        self._unlabeled: set[str] = set()

    def _say(self, event: str, **kw) -> None:
        try:
            self.log(json.dumps(dict(event=event, **kw), sort_keys=True))
        except Exception:  # noqa: BLE001 - a log line never costs a request
            pass

    def _state(self) -> dict:
        try:
            return self.state_fn() or {}
        except Exception:  # noqa: BLE001 - fail open
            return {"on_air": False, "in_pause": False}

    def _pause_ok(self, st: dict) -> bool:
        b, f = st.get("bank_s"), st.get("floor_s")
        return b is None or f is None or float(b) >= float(f)

    def _try_release(self, st: dict) -> bool:
        """Lock held by caller. True when this request may start now (and uses one of the pause's releases)."""
        if not st.get("on_air"):
            self._in_pause = False
            return True                                    # she is not speaking: nothing to protect
        pause = bool(st.get("in_pause"))
        if pause and not self._in_pause:
            self._left = self.release_n                    # a new pause: the budget is open again
        self._in_pause = pause
        if pause and self._left > 0 and self._pause_ok(st):
            self._left -= 1
            return True
        return False

    def admit(self, lane: str | None = None, headers=None, urgent: bool = False, tool_round: bool = False, label: str = "") -> Admission:
        if not self.enabled:
            return Admission("off")
        labeled = True
        if lane is None:
            lane, labeled = lane_of(headers)
        lane = "her" if lane not in ("her", "other") else lane
        if not labeled and label not in self._unlabeled:
            self._unlabeled.add(label)
            self._say("face_first_unlabeled", label=label)
        if lane == "her" or tool_round:
            return Admission("her")
        if urgent:
            return Admission("urgent")
        t0 = self.clock()
        held = False
        while True:
            if priority_now() == "tasks":          # his switch: Priority Speech | Tasks; Tasks = the team is never held
                waited = round(self.clock() - t0, 3)
                if held:
                    self._say("face_first_release", label=label, waited_s=waited, outcome="tasks")
                    return Admission("released", waited)
                return Admission("passed", 0.0)
            with self._lock:
                st = self._state()
                ok = self._try_release(st)
            waited = round(self.clock() - t0, 3)
            if ok:
                if held:
                    self._say("face_first_release", label=label, waited_s=waited, outcome="released")
                    return Admission("released", waited)
                return Admission("passed", 0.0)
            if waited >= self.max_wait_s:
                self._say("face_first_release", label=label, waited_s=waited, outcome="cap")
                return Admission("cap", waited)
            if not held:
                held = True
                self._say("face_first_hold", label=label, why="she is on the air", cap_s=self.max_wait_s)
            self.sleep(self.poll_s)
