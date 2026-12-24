"""MIC IN USE: the ear's half (build 30, 12-16).

His words 12-16 ~14:20: "she keeps interrupting me 10 or 20 words into a request. It really should be able to cancel as
quick as it interrupts or close anyway. When I am in conversation the broadcaster must key in on the quickest signal for
mic in use."

THE QUICKEST SIGNAL is the ear's own first speech frame of an episode over her line: the VAD's verdict on one 0.3 s frame
of the microphone AFTER the echo canceller, the same frame that begins a barge episode (ear_loop._barge_frame). No word
is waited for. The ear tells the bridge at once (/v1/barge phase "mic_on") with its own evidence about her voice; the
bridge decides (crissa_bridge/mic_hold.py) and, when it holds her, answers held: the episode is then the one that cut her
(barge.Probe.hold), so the plumbing of round 17's cut carries it: no word = she goes on; words = their turn.

HER OWN VOICE (the 12-10 lesson: what reaches the ear while she speaks is partly her own voice; measured 12-10 to 12-15,
about half of the held looks were her echo misread). Every stretch the VAD calls speech over her line is an episode, and
the look lane already judges each one against the words she is saying (barge.Probe: judge_words). This meter keeps the
level of the speech frames of the episodes the looks found to be HERS ONLY (her residue after the canceller) and calls a
new onset her echo when it is not MARGIN_DB above their median. Until it has seen her residue an onset must reach
NO_FLOOR_DB. The numbers are dials, not measurements: the talk-over bench sets them (every mic_on row in the ear's barge
log carries db, floor_db and the basis).

LEARNED FIRST (b30, his Wall 12-16 15:01-15:03: FAILED LIVE, 'halting'). The hold stopped her on her own voice: every
verdict of the reading said basis no_history (the residue above learns only from episodes the looks call hers only, and
in a reading there were none), and her own echo's first speech frames read -30.0 to -36.5 dB against the -36 dB line.
Now her echo level is LEARNED PASSIVELY from every line she plays: the level of every 0.3 s frame the ear hears while her
line is on the air (the echo canceller's residual of her voice), less the frames of any episode that turned out to be
someone else's. A line of at least LEARN_LINE_FRAMES frames gives its p95; her level is the median of the last lines' p95
(at least LEARN_LINES lines within LEARN_KEEP_S), kept in <home>/run/mic-hold-echo.json so it is THIS machine's, at THIS
speaker volume. Until it is learned the verdict's basis is "learning": the bridge never holds on it and logs what it would
have done (mic_hold_would). Once learned an onset under level + MARGIN_DB is hers. Dials: CRISSA_EAR_MIC_HOLD_LEARN_LINES
(3), CRISSA_EAR_MIC_HOLD_LEARN_KEEP_H (48).

Kill: EAR_BRIDGE_MIC_HOLD=0 (both halves; the same name in the kit). Dials: CRISSA_EAR_MIC_HOLD_MARGIN_DB (6),
CRISSA_EAR_MIC_HOLD_NO_FLOOR_DB (-36).
"""
from __future__ import annotations

import json
import os
import threading
import time
from collections import deque
from pathlib import Path


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("EAR_BRIDGE_MIC_HOLD", "1")).strip().lower() not in ("0", "false", "no", "off")


def _f(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, "") or default)
    except ValueError:
        return default


MARGIN_DB = _f("CRISSA_EAR_MIC_HOLD_MARGIN_DB", 6.0)
# before her residue is known: an onset under this is taken for hers. The ear's own level record on the developer's machine
# (<home>/run/interrupt-margin.json, 12-16): the person's speech frames at p90 -27 dB off the air, the room -79 dB; a first
# frame is often only partly speech, so the line sits 9 dB under the person's level. A judgement, not a measurement.
NO_FLOOR_DB = _f("CRISSA_EAR_MIC_HOLD_NO_FLOOR_DB", -36.0)
MIN_SPEECH_FRAMES = 3       # residue frames (her speech frames the looks found hers) for a median
KEEP_S = 120.0              # her loudness at the microphone does not change within a conversation
KEEP_N = 80
OPEN_EPISODES = 8


LEARN_LINES = max(1, int(_f("CRISSA_EAR_MIC_HOLD_LEARN_LINES", 3)))
LEARN_KEEP_S = _f("CRISSA_EAR_MIC_HOLD_LEARN_KEEP_H", 48.0) * 3600.0    # a speaker volume change is re-learned in time
LEARN_LINE_FRAMES = 20      # 6 s of her line on the air
LEARN_GAP_S = 1.5           # her line is over when the air has been off this long
LEARN_KEEP_LINES = 12
LEARN_MAX_FRAMES = 4000     # a line's frames kept (20 minutes of reading)


def _echo_path(home=None) -> Path:
    if home is None:
        from .home import HOME
        home = HOME
    return Path(home) / "run" / "mic-hold-echo.json"


def _p95(levels: list) -> float:
    v = sorted(levels)
    return v[min(len(v) - 1, int(round(0.95 * (len(v) - 1))))]


class EchoLearner:
    """Her echo level on this machine, learned from every line she plays (never from a verdict)."""

    def __init__(self, path: Path | None = None) -> None:
        self._lock = threading.Lock()
        self._path = path
        self._lines: list = []                 # [{"at", "p95", "n"}], newest last
        self._cur: list = []                   # [(db, eid)] of the line on the air
        self._last_air = 0.0
        self._done: dict = {}                  # episode -> True when it ended as her echo only, False when someone's
        self._loaded = False

    def _load(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        if self._path is None and os.environ.get("PYTEST_CURRENT_TEST"):
            return                                   # a test never reads or writes the machine's own record
        try:
            d = json.loads(self._file().read_text(encoding="utf-8"))
            self._lines = [r for r in (d.get("lines") or []) if isinstance(r, dict) and "p95" in r and "at" in r][-LEARN_KEEP_LINES:]
        except Exception:  # noqa: BLE001 - no record: learn from the next lines
            self._lines = []

    def _file(self) -> Path:
        return self._path if self._path is not None else _echo_path()

    def _save(self) -> None:
        if self._path is None and os.environ.get("PYTEST_CURRENT_TEST"):
            return
        try:
            f = self._file()
            f.parent.mkdir(parents=True, exist_ok=True)
            tmp = f.with_suffix(".tmp")
            tmp.write_text(json.dumps({"lines": self._lines, "level_db": self._level(time.time())}), encoding="utf-8")
            os.replace(tmp, f)
        except Exception:  # noqa: BLE001 - a record never takes the ear down
            pass

    def frame(self, db: float | None, on_air: bool, eid: str | None, now: float | None = None) -> None:
        """Every frame the ear hears: while her line is on the air its level is kept with its episode (None = none)."""
        now = time.time() if now is None else float(now)
        with self._lock:
            self._load()
            if on_air and db is not None:
                if self._cur and now - self._last_air > LEARN_GAP_S:
                    self._close(now)
                if len(self._cur) < LEARN_MAX_FRAMES:
                    self._cur.append((float(db), None if eid is None else str(eid)))
                self._last_air = now
            elif self._cur and now - self._last_air > LEARN_GAP_S:
                self._close(now)

    def episode_done(self, eid: str | None, someone: bool) -> None:
        """An episode over her line ended: `someone` = a look heard a word not hers, or it cut or held her line. Only the
        frames of an episode that ENDED with no one else in it are learned (one still open when her line closes is not)."""
        if eid is not None:
            with self._lock:
                self._done[str(eid)] = not someone
                if len(self._done) > 256:
                    for k in list(self._done)[:128]:
                        self._done.pop(k, None)

    def nobody(self, eid: str | None, apply: bool) -> dict:
        """b30 12-22 (own_verdict.py): an episode the ear's verdict called NOBODY (a low voice print AND the echo level) is her
        residue even though a look read it as 'someone' (a garbled leak decodes to words). With apply its frames are learned
        (episode_done(eid, False)); without, only what would change is said. {"frames", "counted", "would", "applied"}."""
        if eid is None:
            return {"frames": 0, "counted": False, "would": False, "applied": False}
        with self._lock:
            n = sum(1 for _d, e in self._cur if e == str(eid))
            counted = self._done.get(str(eid)) is True
            would = n > 0 and not counted
            if apply and would:
                self._done[str(eid)] = True
            return {"frames": n, "counted": counted, "would": would, "applied": bool(apply and would)}

    def _close(self, now: float) -> None:
        kept = [d for d, e in self._cur if e is None or self._done.get(e) is True]
        self._cur = []
        if len(kept) >= LEARN_LINE_FRAMES:
            self._lines.append({"at": round(now, 1), "p95": round(_p95(kept), 1), "n": len(kept)})
            self._lines = self._lines[-LEARN_KEEP_LINES:]
            self._save()

    def _level(self, now: float):
        recent = sorted(r["p95"] for r in self._lines if now - float(r["at"]) <= LEARN_KEEP_S)
        if len(recent) < LEARN_LINES:
            return None
        return recent[len(recent) // 2]

    def level(self, now: float | None = None):
        """Her learned echo level (dB), or None while learning."""
        now = time.time() if now is None else float(now)
        with self._lock:
            self._load()
            return self._level(now)

    def state(self, now: float | None = None) -> dict:
        now = time.time() if now is None else float(now)
        with self._lock:
            self._load()
            recent = [r for r in self._lines if now - float(r["at"]) <= LEARN_KEEP_S]
            return {"level_db": self._level(now), "lines": len(recent), "need": LEARN_LINES,
                    "line_p95": [r["p95"] for r in recent][-6:]}

    def clear(self) -> None:
        with self._lock:
            self._lines, self._cur, self._done, self._loaded = [], [], {}, True


LEARN = EchoLearner()


class ResidueMeter:
    """Her voice as the ear hears it after the canceller: the speech frames of episodes the looks found hers only."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._rows: deque = deque(maxlen=KEEP_N)          # (ts, db) of her residue
        self._open: dict = {}                             # episode -> [(ts, db), ...] of its speech frames

    def frame(self, db: float | None, has_speech: bool, on_air: bool, eid: str | None, now: float | None = None) -> None:
        """One frame: a speech frame on the air that belongs to an episode is kept with it until the episode ends."""
        if db is None or not on_air or not has_speech or eid is None:
            return
        now = time.time() if now is None else float(now)
        with self._lock:
            rows = self._open.setdefault(str(eid), [])
            if len(rows) < KEEP_N:
                rows.append((now, float(db)))
            while len(self._open) > OPEN_EPISODES:
                self._open.pop(next(iter(self._open)))

    def episode_end(self, eid: str | None, hers: bool) -> int:
        """The episode is over; `hers`: its looks found only her words (no one else's, never a cut or a hold). Its speech
        frames join her residue then. Returns how many joined."""
        if eid is None:
            return 0
        with self._lock:
            rows = self._open.pop(str(eid), [])
            if hers:
                self._rows.extend(rows)
                return len(rows)
        return 0

    def verdict(self, db: float | None, now: float | None = None, learner: "EchoLearner | None" = None) -> dict:
        """{"echo", "db", "floor_db", "basis", ...}. (b30 learned first) basis "learned": her echo level learned on this
        machine (LEARN): an onset under it + MARGIN_DB is hers, and only then may the bridge hold. Until then basis
        "learning": echo is True (the bridge never holds) and `would_echo` is what today's rule said (the episodes' residue,
        else NO_FLOOR_DB), for the log. CRISSA_EAR_MIC_HOLD_LEARNED=0 puts back the rule as merged (residue / no_history)."""
        now = time.time() if now is None else float(now)
        with self._lock:
            levels = sorted(r[1] for r in self._rows if now - r[0] <= KEEP_S)
        d = None if db is None else round(float(db), 1)
        if d is None:
            return {"echo": True, "db": None, "floor_db": None, "basis": "no_level"}
        if len(levels) >= MIN_SPEECH_FRAMES:
            floor = levels[len(levels) // 2]
            old = {"echo": d < floor + MARGIN_DB, "db": d, "floor_db": round(floor, 1), "basis": "residue"}
        else:
            old = {"echo": d < NO_FLOOR_DB, "db": d, "floor_db": None, "basis": "no_history"}
        if not learned_first_on():
            return old
        lv = (learner or LEARN).level(now)
        if lv is None:
            st = (learner or LEARN).state(now)
            return {"echo": True, "db": d, "floor_db": None, "basis": "learning", "would_echo": bool(old["echo"]),
                    "learned_lines": st["lines"], "need_lines": st["need"]}
        return {"echo": d < lv + MARGIN_DB, "db": d, "floor_db": round(lv, 1), "basis": "learned"}

    def clear(self) -> None:
        with self._lock:
            self._rows.clear()
            self._open.clear()


METER = ResidueMeter()


def learned_first_on(env=None) -> bool:
    """(b30) the hold acts only on a learned echo level. Kill: CRISSA_EAR_MIC_HOLD_LEARNED=0 (the rule as merged 5b910cf91)."""
    e = os.environ if env is None else env
    return str(e.get("CRISSA_EAR_MIC_HOLD_LEARNED", "1")).strip().lower() not in ("0", "false", "no", "off")


def body(eid: str, onset_ts: float | None, v: dict, now: float | None = None) -> dict:
    """The POST to the bridge (/v1/barge phase mic_on)."""
    now = time.time() if now is None else float(now)
    out = {"phase": "mic_on", "id": str(eid), "onset_ts": round(float(onset_ts), 3) if onset_ts else None,
           "echo": bool(v.get("echo")), "db": v.get("db"), "floor_db": v.get("floor_db"), "basis": v.get("basis"),
           "sent_at": round(now, 3)}
    for k in ("would_echo", "learned_lines", "need_lines"):
        if k in v:
            out[k] = v[k]
    return out
