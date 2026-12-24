"""b30 12-18 THE OVER-LINE AUDIO RING (CRISSA_EAR_OVER_LINE_AUDIO; ships OFF because it records a voice; the User's yes
12-18 09:1x to turn it on on his own machine). Why: at 08:46 a line said over her reading reached the bridge without its first
word, and no audio was kept, so where the word went could not be benched (ear_facts, barge.turn_facts_on, says what the ear
knew; this keeps what it heard).

What it keeps: only the stretches someone talks over her line (an episode of barge.Probe that became an utterance), each from
PRE_S before the episode's onset to the end of the utterance, the audio the ear itself was given (after the echo canceller).
One WAV + one JSON (the turn's ear_facts and final words) per episode, named by the episode id (ear_facts["episode"]), so a
miss in the ring can be benched. At most MAX_N episodes and MAX_BYTES, oldest dropped. Folder <home>/logs/over-line-audio at
mode 700, files 600.

WHOSE VOICE, HOW LONG (b30 12-18, the Fable review 'it records guests too, with no age limit and nothing on screen'): only an
episode whose voice matched the User, or an unknown voice while the User is present (his voice matched within USER_PRESENT_S),
is kept; a known guest never is (CRISSA_EAR_OVER_LINE_USER_ONLY=0 restores 'everyone'). A clip older than MAX_AGE_S (24 h,
CRISSA_EAR_OVER_LINE_AUDIO_HOURS) is deleted at each save, at the ear's start and when the panel counts. The Privacy row shows
how many are kept and has a clear button (lib/crissa_privacy_mode.talkover_clips / clear_talkover_clips). Switching the ring
off deletes the clips (apply_switch, at the ear's start).

Never in Office: with the Privacy row on, it records only in the Home mode; Office (a document open or not) records nothing,
and an unreadable mode records nothing (fail closed). An Office close empties the folder (crissa_bridge.office_clean).
Pure Python + numpy; no network.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
import wave
from collections import deque
from pathlib import Path

import numpy as np

SWITCH = "CRISSA_EAR_OVER_LINE_AUDIO"
PRIVACY_SWITCH = "CRISSA_PRIVACY_MODE"
DIR_NAME = "over-line-audio"
PRE_S = 1.5
TAPE_S = 30.0
MAX_N = 30
MAX_BYTES = 50 * 1024 * 1024
USER_PRESENT_S = 600.0          # the User is present when his voice matched within this long
_ON = ("1", "on", "true", "yes")
_LAST_USER: dict = {"ts": 0.0}


def max_age_s(env=None) -> float:
    e = os.environ if env is None else env
    try:
        return max(0.01, float(e.get("CRISSA_EAR_OVER_LINE_AUDIO_HOURS") or 24.0)) * 3600.0
    except ValueError:
        return 24.0 * 3600.0


def user_only(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("CRISSA_EAR_OVER_LINE_USER_ONLY", "1")).strip().lower() not in ("0", "false", "no", "off")


def _who(turn, meta=None) -> str:
    """'user' | 'guest' | 'unknown' for a decoded turn (the stamp the voice print left)."""
    t = turn if isinstance(turn, dict) else {}
    st = t.get("stamp") if isinstance(t.get("stamp"), dict) else {}
    if st.get("is_user") is True:
        return "user"
    pid = str(t.get("person_id") or st.get("person_id") or (meta or {}).get("person_id") or "").strip().lower()
    if pid:
        try:
            from .id_matrix import is_user_id
            return "user" if is_user_id(pid) else "guest"
        except Exception:  # noqa: BLE001
            return "guest"
    return "guest" if st.get("is_user") is False else "unknown"


def note_turn(turn, meta=None) -> None:
    """Every decoded turn: when it was the User's voice, he is present."""
    try:
        if _who(turn, meta) == "user":
            _LAST_USER["ts"] = time.time()
    except Exception:  # noqa: BLE001
        pass


def forget_user() -> None:
    _LAST_USER["ts"] = 0.0


def voice_ok(turn, meta=None, env=None) -> bool:
    """May this episode be kept? The User's voice; an unknown voice with the User present; never a known guest."""
    if not user_only(env):
        return True
    w = _who(turn, meta)
    if w == "user":
        return True
    return w == "unknown" and time.time() - float(_LAST_USER["ts"]) <= USER_PRESENT_S


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(SWITCH) or "").strip().lower() in _ON


def folder(home=None) -> Path:
    if home is None:
        from .home import HOME as home
    return Path(home) / "logs" / DIR_NAME


def _privacy():
    try:
        from . import crissa_privacy_mode as P          # a pack's copy beside this file, if it has one
        return P
    except ImportError:
        pass
    lib = str(Path(__file__).resolve().parents[3] / "lib")   # modules/<m>/<pkg> -> lib (the source tree, a kit)
    if lib not in sys.path:
        sys.path.insert(0, lib)
    import crissa_privacy_mode as P                      # noqa: E402
    return P


def home_mode(env=None, privacy=None) -> bool:
    """May the ring record now? The Home mode only. The Privacy row off = Home. On and unreadable = no (fail closed)."""
    e = os.environ if env is None else env
    try:
        P = privacy if privacy is not None else _privacy()
    except Exception:  # noqa: BLE001
        return str(e.get(PRIVACY_SWITCH) or "").strip().lower() not in _ON
    try:
        if not P.on(e):
            return True
        p = P.state_path()
        if p.exists():
            d = json.loads(p.read_text(encoding="utf-8"))
            if not isinstance(d, dict) or str(d.get("mode") or "home").strip().lower() != "home":
                return False
        return P.mode(env=e) == "home"
    except Exception:  # noqa: BLE001 - unreadable = Office
        return False


class Tape:
    """The ear's own frames of the last TAPE_S seconds [(end_ts, wav)], written by the capture thread, cut by the decode
    thread. Kept only while the switch is on (the ear checks before pushing)."""

    def __init__(self, frame_s: float, seconds: float = TAPE_S) -> None:
        self._q: deque = deque(maxlen=max(4, int(seconds / max(float(frame_s), 0.01)) + 2))
        self._lock = threading.Lock()
        self.frame_s = float(frame_s)

    def push(self, end_ts: float, wav) -> None:
        with self._lock:
            self._q.append((float(end_ts), wav))

    def cut(self, t_from: float, t_to: float):
        """(float32 audio, start ts) of the frames that end after t_from and start before t_to; (empty, 0.0) if none."""
        with self._lock:
            keep = [(e, w) for e, w in self._q if e > t_from and e - self.frame_s < t_to]
        if not keep:
            return np.zeros(0, dtype=np.float32), 0.0
        return np.concatenate([np.asarray(w, dtype=np.float32) for _, w in keep]), keep[0][0] - self.frame_s


def _safe_id(eid: str) -> str:
    return "".join(c for c in str(eid) if c.isalnum() or c in "-_")[:64] or "episode"


def _atomic(p: Path, data: bytes) -> None:
    fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix=".ola-")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, p)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _wav_bytes(x: np.ndarray, sr: int) -> bytes:
    import io
    pcm = (np.clip(np.asarray(x, dtype=np.float32), -1.0, 1.0) * 32767.0).astype("<i2").tobytes()
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(int(sr))
        w.writeframes(pcm)
    return b.getvalue()


def save(eid: str, audio, sr: int, side: dict, *, home=None, max_n: int = MAX_N, max_bytes: int = MAX_BYTES) -> Path | None:
    """One episode: <id>.wav + <id>.json, then the oldest dropped past max_n episodes or max_bytes. None if nothing to keep."""
    if audio is None or not len(audio):
        return None
    d = folder(home)
    d.mkdir(parents=True, exist_ok=True)
    os.chmod(d, 0o700)
    stem = _safe_id(eid)
    w = d / (stem + ".wav")
    _atomic(w, _wav_bytes(audio, sr))
    _atomic(d / (stem + ".json"), json.dumps({"episode": eid, "saved_ts": round(time.time(), 3), "sr": int(sr),
                                               "seconds": round(len(audio) / float(sr), 2), **side}, default=str).encode())
    prune(d, max_n, max_bytes)
    return w


def prune(d: Path, max_n: int = MAX_N, max_bytes: int = MAX_BYTES, max_age: float | None = None) -> int:
    """Episodes older than max_age (24 h) out, then the oldest until at most max_n stay and their files total at most
    max_bytes. Returns how many went."""
    age = max_age_s() if max_age is None else float(max_age)
    try:
        eps = sorted(d.glob("*.wav"), key=lambda p: p.stat().st_mtime)
    except OSError:
        return 0

    def size(p):
        n = 0
        for q in (p, p.with_suffix(".json")):
            try:
                n += q.stat().st_size
            except OSError:
                pass
        return n

    def drop(p):
        for q in (p, p.with_suffix(".json")):
            try:
                q.unlink()
            except OSError:
                pass

    gone = 0
    now = time.time()
    while eps and now - eps[0].stat().st_mtime > age:
        drop(eps.pop(0))
        gone += 1
    total = sum(size(p) for p in eps)
    while eps and (len(eps) > max_n or total > max_bytes):
        p = eps.pop(0)
        total -= size(p)
        drop(p)
        gone += 1
    return gone


def count(home=None, d: Path | None = None, env=None) -> int:
    """Clips kept now (none older than the age cap)."""
    d = d if d is not None else folder(home)
    age = max_age_s(env)
    n = 0
    try:
        for p in d.glob("*.wav"):
            try:
                if time.time() - p.stat().st_mtime <= age:
                    n += 1
            except OSError:
                pass
    except OSError:
        pass
    return n


def apply_switch(env=None, home=None) -> int:
    """The ear's start: the ring OFF deletes every clip (returns the files removed); ON drops what is past the age cap."""
    if on(env):
        return prune(folder(home))
    return clear(home)


def clear(home=None, d: Path | None = None) -> int:
    """Every file of the ring removed (an Office close). Returns how many files went."""
    d = d if d is not None else folder(home)
    n = 0
    try:
        for p in list(d.iterdir()):
            if p.is_file():
                try:
                    p.unlink()
                    n += 1
                except OSError:
                    pass
    except OSError:
        pass
    return n


def keep_episode(tape: Tape | None, meta: dict, turn, sr: int, *, env=None, home=None, privacy=None) -> Path | None:
    """The decode loop's one call, after a turn over her line is decoded. Never raises."""
    try:
        note_turn(turn, meta)
        if tape is None or not on(env) or not home_mode(env, privacy):
            return None
        if not voice_ok(turn, meta, env):
            return None
        facts = meta.get("ear_facts") if isinstance(meta.get("ear_facts"), dict) else {}
        eid = facts.get("episode") or meta.get("barge_episode")
        if not eid:
            return None
        onset = facts.get("onset_ts") or facts.get("heard_from") or facts.get("open_ts") or meta.get("speech_start_ts")
        end = meta.get("speech_end_ts")
        if onset is None:
            return None
        t_to = (float(end) if end is not None else time.time()) + 1.0
        audio, t0 = tape.cut(float(onset) - PRE_S, t_to)
        text = turn.get("text") if isinstance(turn, dict) else None
        return save(str(eid), audio, sr, {"tape_from_ts": round(t0, 3), "onset_ts": onset, "pre_s": PRE_S,
                                          "speech_end_ts": end, "text": text, "ear_facts": facts}, home=home)
    except Exception:  # noqa: BLE001 - a recording never stops a decode
        return None
