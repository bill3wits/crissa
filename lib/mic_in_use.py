"""BARE-METAL MIC IN USE FLAG (build 30, 12-19): one atomic flag file from the ear to every TTS broadcaster.

HIS WORDS 12-19: "could you help us make Crissa hold her TTS broadcast when I am sending her speech on the mic? Just give
her a flag at bare metal for mic in use" / "she starts new sentences when I am speaking. Usually we swallow a loaded
sentence until the other person finishes. Then 'Got it. I was going to say...'".

WHY AT BARE METAL (measured on his Wall 12-19 10:48-11:04): 8 of 10 over-line episodes with a logged air_at (and ~11 of 14
total) began 0.12-4.03 s BEFORE Crissa's sound hit the speakers. The bridge's gates ran at speak_blocking entry, before
house-speak spent 1.7-20.0 s in pre-air silence (synthesis, FlashHead first-chunk draw, relief-valve hold, speech lock).
He heard silence, started speaking, and house-speak then broadcasted straight over him.

THE ONE FLAG (<home>/run/mic-in-use.json, override HOUSE_MIC_FLAG):
  - Written ONLY by the ear loop (crissa_ear/ear_loop.py) on its 0.3 s frames and utterance flush/decode transitions.
  - Same echo discipline as turn_end.note_voice / mic_hold.LEARN: while her line is on the air, a frame counts as human
    speech only when her echo level is learned and db >= echo_db + margin_db. Her own echo never sets in_use.
  - Immune to a single-frame click or keystroke: in_use requires 2+ human-speech frames in the last 3 frames, an open
    human-speech utterance, or an in-flight ASR decode of human speech.
  - Zero writes while quiet: writes only on in_use transitions and every 0.3 s frame while in_use is True.
  - Fail-open on stale (> STALE_S without update), missing, unreadable, or switch off: a dead ear never hangs TTS.

SWITCHES:
  - CRISSA_MIC_IN_USE_FLAG = 1 (default) | 0 (ear writes nothing; flag reads free).
  - HOUSE_SPEAK_MIC_HOLD = report (default: log mic_broadcast_hold would_hold and change nothing) | 1 (hold/yield) | 0 (off).
  - HOUSE_SPEAK_MIC_HOLD_QUIET_S = 0.6 (trailing quiet after a real in_use speech stretch before mic reads free).
  - HOUSE_SPEAK_MIC_HOLD_MAX_S = 8.0 (cap for in-place broadcast hold when caller does not pass --yield-on-mic).
"""
from __future__ import annotations

import json
import os
import tempfile
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any

SCHEMA = "house_mic_in_use/v1"
YIELD_RC = 75               # EX_TEMPFAIL: house-speak yielded before airing any sound (--yield-on-mic)
STALE_S = 3.0               # an in_use flag older than this is stale (a crashed ear never hangs TTS)
DEFAULT_QUIET_S = 0.6
DEFAULT_MAX_S = 8.0
DEFAULT_MARGIN_DB = 6.0


def flag_on(env=None) -> bool:
    """Is the bare-metal mic-in-use flag enabled? Kill CRISSA_MIC_IN_USE_FLAG=0."""
    e = os.environ if env is None else env
    return str(e.get("CRISSA_MIC_IN_USE_FLAG", "1")).strip().lower() not in ("0", "false", "no", "off", "")


def speak_mode(env=None) -> str:
    """HOUSE_SPEAK_MIC_HOLD = '0' | 'report' (default) | '1'. A new gate ships report-only."""
    e = os.environ if env is None else env
    v = str(e.get("HOUSE_SPEAK_MIC_HOLD", "report")).strip().lower()
    if v in ("1", "true", "yes", "on"):
        return "1"
    if v in ("0", "false", "no", "off", ""):
        return "0"
    return "report"


def _env_float(name: str, default: float, lo: float, hi: float, env=None) -> float:
    e = os.environ if env is None else env
    try:
        v = float(e.get(name, "") or default)
    except (TypeError, ValueError):
        v = default
    return max(lo, min(hi, v))


def quiet_s(env=None) -> float:
    return _env_float("HOUSE_SPEAK_MIC_HOLD_QUIET_S", DEFAULT_QUIET_S, 0.0, 5.0, env)


def hold_max_s(env=None) -> float:
    return _env_float("HOUSE_SPEAK_MIC_HOLD_MAX_S", DEFAULT_MAX_S, 1.0, 30.0, env)


def _state_home(env=None) -> Path:
    e = os.environ if env is None else env
    h = str(e.get("CRISSA_HOME") or "").strip()
    if h:
        return Path(h).expanduser()
    try:
        import crissa_home as H
        return Path(H.HOME)
    except Exception:  # noqa: BLE001
        return Path.home() / ".crissa"


def flag_path(home: Path | str | None = None, env=None) -> Path:
    """Where the bare-metal flag lives: HOUSE_MIC_FLAG override, else <home>/run/mic-in-use.json."""
    e = os.environ if env is None else env
    raw = str(e.get("HOUSE_MIC_FLAG") or "").strip()
    if raw and home is None:
        return Path(raw).expanduser()
    base = Path(home).expanduser() if home is not None else _state_home(e)
    return base / "run" / "mic-in-use.json"


def _pytest_unpinned(path: Path | None, env=None) -> bool:
    """In pytest, never read or write the machine's live flag unless path / HOUSE_MIC_FLAG / CRISSA_HOME is set."""
    if path is not None:
        return False
    e = os.environ if env is None else env
    if not e.get("PYTEST_CURRENT_TEST"):
        return False
    return not (str(e.get("HOUSE_MIC_FLAG") or "").strip() or str(e.get("CRISSA_HOME") or "").strip())


def write_state(payload: dict[str, Any], path: Path | str | None = None, env=None) -> bool:
    """Atomic write of the flag file. Never raises."""
    if not flag_on(env) or _pytest_unpinned(Path(path) if path is not None else None, env):
        return False
    target = Path(path) if path is not None else flag_path(env=env)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        data = (json.dumps(payload, separators=(",", ":")) + "\n").encode("utf-8")
        fd, tmp = tempfile.mkstemp(prefix=".mic-in-use-", suffix=".json", dir=str(target.parent))
        try:
            os.write(fd, data)
            os.close(fd)
            os.replace(tmp, target)
        except Exception:
            try:
                os.close(fd)
            except OSError:
                pass
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
        return True
    except OSError:
        return False


def read_state(path: Path | str | None = None, env=None) -> dict[str, Any] | None:
    """Read the flag file; None when off, absent, or unreadable."""
    if not flag_on(env) or _pytest_unpinned(Path(path) if path is not None else None, env):
        return None
    target = Path(path) if path is not None else flag_path(env=env)
    try:
        d = json.loads(target.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def is_busy(
    state: dict[str, Any] | None = None,
    *,
    now: float | None = None,
    quiet: float | None = None,
    path: Path | str | None = None,
    env=None,
) -> tuple[bool, str, dict[str, Any]]:
    """(busy, why, state): True when human speech is active on the mic (or just ended within quiet_s)."""
    if not flag_on(env):
        return False, "flag_off", {}
    st = read_state(path=path, env=env) if state is None else state
    if not isinstance(st, dict) or not st:
        return False, "no_flag", {}
    t = time.time() if now is None else float(now)
    try:
        updated = float(st.get("updated_ts") or 0.0)
    except (TypeError, ValueError):
        updated = 0.0
    if bool(st.get("in_use")):
        if not updated or (t - updated) > STALE_S:
            return False, "stale", st
        if st.get("in_utterance"):
            return True, "in_utterance", st
        if int(st.get("speech_frames") or 0) >= 2:
            return True, "speech_frames", st
        if st.get("decoding"):
            return True, "decoding", st
        return True, "mic_in_use", st
    q = quiet_s(env) if quiet is None else max(0.0, float(quiet))
    if q > 0.0:
        try:
            tail = float(st.get("last_in_use_at") or 0.0)
        except (TypeError, ValueError):
            tail = 0.0
        if tail > 0.0 and 0.0 <= (t - tail) < q:
            return True, "voice_tail", st
    return False, "quiet", st


class MicTracker:
    """Single-source-of-truth bare-metal mic-in-use state machine (owned by ear_loop.py)."""

    def __init__(self, path: Path | str | None = None, *, margin_db: float = DEFAULT_MARGIN_DB) -> None:
        self._lock = threading.Lock()
        self._path = Path(path) if path is not None else None
        self._margin_db = float(margin_db)
        self._win: deque[bool] = deque(maxlen=3)
        self._utter_human = False
        self._decoding_human = 0
        self._in_use = False
        self._last_written_in_use: bool | None = None
        self._voice_at = 0.0
        self._last_in_use_at = 0.0
        self._last_db: float | None = None
        self._last_echo_db: float | None = None
        self._last_basis = "off_air"
        self._last_on_air = False
        self._last_in_utterance = False

    def _payload(self, now: float) -> dict[str, Any]:
        return {
            "schema": SCHEMA,
            "in_use": bool(self._in_use),
            "voice_at": round(self._voice_at, 3) if self._voice_at else 0.0,
            "last_in_use_at": round(self._last_in_use_at, 3) if self._last_in_use_at else 0.0,
            "speech_frames": int(sum(self._win)),
            "in_utterance": bool(self._last_in_utterance and self._utter_human),
            "decoding": bool(self._decoding_human > 0),
            "on_air": bool(self._last_on_air),
            "db": None if self._last_db is None else round(float(self._last_db), 1),
            "echo_db": None if self._last_echo_db is None else round(float(self._last_echo_db), 1),
            "basis": self._last_basis,
            "updated_ts": round(now, 3),
        }

    def _commit(self, now: float, *, force: bool = False, write: bool = True, clear_tail: bool = False) -> dict[str, Any]:
        prev = self._in_use
        self._in_use = bool(
            sum(self._win) >= 2
            or (self._last_in_utterance and self._utter_human)
            or self._decoding_human > 0
        )
        if clear_tail:
            self._last_in_use_at = 0.0
        elif self._in_use or (prev and not self._in_use):
            self._last_in_use_at = now
        changed = self._last_written_in_use is None or self._in_use != self._last_written_in_use
        should_write = force or changed or self._in_use
        payload = self._payload(now)
        if should_write:
            self._last_written_in_use = self._in_use
            if write:
                write_state(payload, path=self._path)
        return payload

    def frame(
        self,
        has_speech: bool,
        db: float | None,
        on_air: bool,
        echo_db: float | None,
        *,
        in_utterance: bool = False,
        margin_db: float | None = None,
        now: float | None = None,
        write: bool = True,
    ) -> dict[str, Any]:
        """Update from one 0.3 s mic frame. On air: requires learned echo_db and db >= echo_db + margin_db."""
        t = time.time() if now is None else float(now)
        m = self._margin_db if margin_db is None else float(margin_db)
        human = False
        basis = "off_air"
        if on_air:
            basis = "learned" if echo_db is not None else "learning"
        if has_speech:
            if not on_air:
                human = True
            elif db is not None and echo_db is not None:
                try:
                    human = float(db) >= float(echo_db) + m
                except (TypeError, ValueError):
                    human = False
        with self._lock:
            self._win.append(human)
            self._last_on_air = bool(on_air)
            self._last_db = db
            self._last_echo_db = echo_db
            self._last_basis = basis
            self._last_in_utterance = bool(in_utterance)
            if human:
                self._voice_at = t
            if in_utterance:
                if human or sum(self._win) >= 2:
                    self._utter_human = True
            else:
                self._utter_human = False
            return self._commit(t, write=write)

    def flush(self, *, now: float | None = None, write: bool = True) -> bool:
        """Utterance queued for ASR decode. Returns True when the utterance carried human speech."""
        t = time.time() if now is None else float(now)
        with self._lock:
            was_human = bool(self._utter_human or sum(self._win) >= 2)
            self._win.clear()
            self._last_in_utterance = False
            self._utter_human = False
            if was_human:
                self._decoding_human += 1
            self._commit(t, write=write)
            return was_human

    def decode_done(self, was_human: bool, *, now: float | None = None, write: bool = True) -> dict[str, Any]:
        """Queued utterance finished decoding (or was dropped before decode)."""
        t = time.time() if now is None else float(now)
        with self._lock:
            if was_human:
                self._decoding_human = max(0, self._decoding_human - 1)
            return self._commit(t, write=write)

    def clear(self, *, now: float | None = None, write: bool = True) -> dict[str, Any]:
        """Ear loop closed: mark mic free immediately."""
        t = time.time() if now is None else float(now)
        with self._lock:
            self._win.clear()
            self._utter_human = False
            self._decoding_human = 0
            self._last_in_utterance = False
            self._in_use = False
            return self._commit(t, force=True, write=write, clear_tail=True)

    def snapshot(self, *, now: float | None = None) -> dict[str, Any]:
        t = time.time() if now is None else float(now)
        with self._lock:
            return self._payload(t)


TRACKER = MicTracker()
