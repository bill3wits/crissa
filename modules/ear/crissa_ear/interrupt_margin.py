"""A14 step 4 (build 28): the LEVEL CHECK for interrupts. It only advises; it never changes a volume.

MEASURED 12-10 (bench, his Wall): the person's voice must sit about 10 dB above the agent's own voice AT THE RAW
MICROPHONE for the echo canceller to let a word through over her reading. At 4 dB (today's loudness) the canceller
removed both; at +7 four of five phrases were right, at +10 four to five of five, at +13 five of five.

What the kit measured before: Setup's speaker level check (mouth_prints `_level_check`, lib/crissa_level.py,
<home>/run/level-match.json) plays the computer's alert sound and compares it with the agent's lines as the microphone
heard them, so that the agent's lines match the alert's loudness. It never looked at the PERSON's level.

This module keeps the two levels (dB, the 90th percentile of 0.3 s frames that held sound) and says in plain words if
the margin is enough:
  agent_db   the agent speaking alone, at the RAW microphone (Setup's lines at the microphone; the bench's recording)
  person_db  the person's own turns heard while the agent is silent (the ear measures these itself)
The record is <home>/run/interrupt-margin.json; the ear's /health shows `interrupt_margin`. Kill: CRISSA_EAR_MARGIN=0.
"""
from __future__ import annotations

import json
import math
import os
import threading
import time
from pathlib import Path
from typing import Any, Optional

NEED_DB = 10.0              # the margin the bench found enough (+10 dB: 95 to 100 percent of his speech frames passed)
KEEP = 20                   # recent values kept per side (the verdict reads their median)
MIN_PERSON_FRAMES = 6       # an off-air stretch of speech this long (1.8 s) is one reading of the person's level
# THE ROOM'S NOISE (fans, a machine): the level of frames with no speech while the agent is silent (never the first
# SETTLE_FRAMES after speech or the agent: the tail of a voice is not the room). Two plain limits, advice only:
#   ROOM_CEILING_DB  the ear's own energy floor (ear_loop `energy_floor`, -42 dB): a room at or above it makes every frame
#                    look like sound to that detector, so a quiet moment never reads as quiet. Today's quiet room: -47 dB.
#   ROOM_SNR_DB      the person's voice should clear the room by this much (20 dB). Today's speech frames are -14 to -20
#                    dB over a -47 dB room: 27 to 33 dB, so 7 dB of slack; a broken frame at -35 to -44 dB was not speech to
#                    the voice detector, so a voice that is only a little above the floor is lost. A judgement, not a
#                    measurement: the value is a switchable default (CRISSA_EAR_ROOM_SNR_DB).
ROOM_CEILING_DB = -42.0
ROOM_SNR_DB = 20.0
ROOM_FRAMES = 20            # quiet frames (6 s) make one reading of the room
SETTLE_FRAMES = 4           # frames skipped after speech or the agent's voice (1.2 s)


def on() -> bool:
    return os.environ.get("CRISSA_EAR_MARGIN", "1").strip().lower() not in ("0", "off", "false", "no")


def path(home: Path | str | None = None) -> Path:
    if home is None:
        from .home import HOME
        home = HOME
    return Path(home) / "run" / "interrupt-margin.json"


def frame_db(samples: Any) -> float:
    """RMS level of one frame in dB (float samples, 1.0 = full scale)."""
    import numpy as np
    a = np.asarray(samples, dtype="float64").ravel()
    if a.size == 0:
        return -120.0
    return float(20.0 * math.log10(math.sqrt(float(np.mean(a * a))) + 1e-9))


def level_of(frame_dbs: list[float], floor_db: float = -60.0) -> Optional[float]:
    """The level of a stretch: the 90th percentile of the frames above `floor_db` (None when none is above)."""
    v = sorted(float(x) for x in frame_dbs if x is not None and float(x) > floor_db)
    if not v:
        return None
    return round(v[min(len(v) - 1, int(round(0.9 * (len(v) - 1))))], 1)


def level_of_wav(samples: Any, sr: int, frame_s: float = 0.3) -> Optional[float]:
    """level_of() for a recording (float samples): what Setup or a bench calls to get `agent_db` or `person_db`."""
    import numpy as np
    a = np.asarray(samples, dtype="float64").ravel()
    n = max(1, int(sr * frame_s))
    return level_of([frame_db(a[i:i + n]) for i in range(0, len(a) - n + 1, n)])


def margin_db(agent_db: Optional[float], person_db: Optional[float]) -> Optional[float]:
    if agent_db is None or person_db is None:
        return None
    return round(float(person_db) - float(agent_db), 1)


def verdict(agent_db: Optional[float], person_db: Optional[float], need_db: float = NEED_DB) -> dict:
    """{verdict: ok | too_loud | unknown, margin_db, need_db, lower_by_db, plain}. Advice only."""
    m = margin_db(agent_db, person_db)
    if m is None:
        return {"verdict": "unknown", "margin_db": None, "need_db": need_db, "lower_by_db": 0,
                "plain": "Not measured yet: the check needs the agent's level at the microphone and your own."}
    if m >= need_db:
        return {"verdict": "ok", "margin_db": m, "need_db": need_db, "lower_by_db": 0,
                "plain": "Your voice is %.0f dB above the agent's at the microphone: interrupts get through." % m}
    by = int(math.ceil(need_db - m))
    return {"verdict": "too_loud", "margin_db": m, "need_db": need_db, "lower_by_db": by,
            "plain": ("The agent is too loud for interrupts: your voice is only %.0f dB above the agent's at the microphone "
                      "(about %.0f is needed). Lower the speaker by about %d dB, or move the microphone away." % (
                          m, need_db, by))}


def room_verdict(room_db: Optional[float], person_db: Optional[float] = None) -> dict:
    """{room_verdict: ok | too_loud | unknown, room_db, snr_db, room_plain}. Advice only."""
    try:
        need = float(os.environ.get("CRISSA_EAR_ROOM_SNR_DB", ROOM_SNR_DB))
    except ValueError:
        need = ROOM_SNR_DB
    if room_db is None:
        return {"room_verdict": "unknown", "room_db": None, "snr_db": None,
                "room_plain": "Not measured yet: the room's noise is read when nobody speaks."}
    snr = None if person_db is None else round(float(person_db) - float(room_db), 1)
    if room_db >= ROOM_CEILING_DB:
        why = "the room's noise is as loud as the ear's quietest sound"
    elif snr is not None and snr < need:
        why = "your voice is only %.0f dB above the room's noise (about %.0f is needed)" % (snr, need)
    else:
        return {"room_verdict": "ok", "room_db": room_db, "snr_db": snr,
                "room_plain": "The room is quiet enough for interrupts."}
    return {"room_verdict": "too_loud", "room_db": room_db, "snr_db": snr,
            "room_plain": "The room is too loud for interrupts: %s. Quiet the fans or move the microphone closer." % why}


_LOCK = threading.Lock()


def _read(home=None) -> dict:
    try:
        d = json.loads(path(home).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _median(v: list) -> Optional[float]:
    v = sorted(float(x) for x in v if x is not None)
    return None if not v else round(v[len(v) // 2] if len(v) % 2 else (v[len(v) // 2 - 1] + v[len(v) // 2]) / 2, 1)


def _note(side: str, db: Optional[float], src: str, home=None) -> None:
    if not on() or db is None:
        return
    try:
        with _LOCK:
            d = _read(home)
            vals = [x for x in (d.get(side + "_recent") or []) if isinstance(x, (int, float))]
            vals = (vals + [round(float(db), 1)])[-KEEP:]
            d[side + "_recent"] = vals
            d[side + "_db"] = _median(vals)
            d[side + "_src"] = src
            d[side + "_at"] = round(time.time(), 1)
            p = path(home)
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_suffix(".tmp")
            tmp.write_text(json.dumps(d), encoding="utf-8")
            os.replace(tmp, p)
    except OSError:
        pass


def note_agent(db: Optional[float], src: str = "setup", home=None) -> None:
    """The agent speaking alone at the RAW microphone (Setup's level check; a bench's recording)."""
    _note("agent", db, src, home)


def note_person(db: Optional[float], src: str = "ear", home=None) -> None:
    """The person's own turn, heard while the agent was silent."""
    _note("person", db, src, home)


def note_room(db: Optional[float], src: str = "ear", home=None) -> None:
    """The room's noise, heard while nobody speaks and the agent is silent."""
    _note("room", db, src, home)


def status(home=None) -> dict:
    """What /health shows: both levels, the margin and the plain verdict."""
    if not on():
        return {"on": False}
    d = _read(home)
    a, p = d.get("agent_db"), d.get("person_db")
    out = verdict(a, p)
    out.update(on=True, agent_db=a, person_db=p, agent_src=d.get("agent_src"), person_src=d.get("person_src"))
    out.update(room_verdict(d.get("room_db"), p))
    return out


class PersonMeter:
    """The ear's half: speech frames heard while the agent is silent make one reading of the person's level; quiet frames
    heard while the agent is silent make one reading of the room's noise."""

    def __init__(self) -> None:
        self.dbs: list[float] = []
        self.quiet: list[float] = []
        self.settle = SETTLE_FRAMES

    def frame(self, db: float, has_speech: bool, agent_on_air: bool, home=None) -> None:
        if not on():
            return
        if agent_on_air:
            self.dbs = []
            self.quiet = []
            self.settle = SETTLE_FRAMES
            return
        if has_speech:
            self.quiet = []
            self.settle = SETTLE_FRAMES
            self.dbs.append(float(db))
            return
        if len(self.dbs) >= MIN_PERSON_FRAMES:
            note_person(level_of(self.dbs), "ear", home)
        self.dbs = []
        if self.settle > 0:
            self.settle -= 1
            return
        if float(db) > -90.0:                       # digital silence is no room
            self.quiet.append(float(db))
        if len(self.quiet) >= ROOM_FRAMES:
            note_room(_median(self.quiet), "ear", home)
            self.quiet = []
