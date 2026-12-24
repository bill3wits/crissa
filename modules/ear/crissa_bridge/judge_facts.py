"""WHAT THE BRIDGE KNOWS WHEN IT ASKS A "TO ME?" JUDGE (build 30, 12-23, STEP B1; EAR_BRIDGE_JUDGE_FACTS = 1 (default) | 0).

Two pure functions and no I/O:

  collect(own, *, wind_down_paused, wd_db, facing, facing_age_s, n_faces, reading, position) -> dict
      the facts of one ask, as measured: the ear's own-voice verdict (crissa_bridge/own_verdict.read, or None), whether the
      slow stop already paused for this voice, the facing fact, the faces in view, a reading, where she is in the line.
  line(facts) -> str
      what WOULD be told to a judge: at most five plain sentences, a sentence only when its fact is known and decisive.

B1 only LOGS both (a `facts` and a `facts_line` field on each judge row). No model reads the line yet; nothing here gates
anything: a voice is never dropped, demoted or asked to repeat because its print did not match.

Rules kept: the ear's dial and margins are READ from the verdict (`low_sim`, `echo_margin_db`, `at_echo`), never copied; no
number is put in a sentence; no name is typed ("the person you are talking with"); `looks_agree`, the raw scores and the
level go in the dict only. A sentence says what was measured, nothing more.
"""
from __future__ import annotations

import os

# the same freshness the slow stop gives the facing fact (wind_down.FACING_FRESH_S)
FACING_FRESH_S = 2.0


def on(env=None) -> bool:
    """EAR_BRIDGE_JUDGE_FACTS: 1 (default) = collect and log; 0 = nothing collected."""
    e = os.environ if env is None else env
    return str(e.get("EAR_BRIDGE_JUDGE_FACTS", "1")).strip().lower() not in ("0", "off", "false", "no")


def _num(v):
    try:
        return None if v is None else float(v)
    except (TypeError, ValueError):
        return None


def collect(own, *, wind_down_paused=None, wd_db=None, facing=None, facing_age_s=None, n_faces=None, reading=None,
            position=None) -> dict:
    """The facts, as a plain dict (JSON-safe). Unknown stays None; nothing is guessed."""
    o = own if isinstance(own, dict) else {}
    pos = position if isinstance(position, dict) else {}
    cls = o.get("class") if o else None
    return {
        "class": cls,
        "why": o.get("why") if o else None,
        "sim_person": _num(o.get("sim_person")),
        "sim_played": _num(o.get("sim_played")),
        "low_sim": _num(o.get("low_sim")),
        "level_db": _num(o.get("level_db")),
        "floor_db": _num(o.get("floor_db")),
        "margin_db": _num(o.get("margin_db")),
        "echo_margin_db": _num(o.get("echo_margin_db")),
        "at_echo": o.get("at_echo") if isinstance(o.get("at_echo"), bool) else None,
        "looks_agree": o.get("looks_agree") if isinstance(o.get("looks_agree"), bool) else None,
        "wind_down_paused": None if wind_down_paused is None else bool(wind_down_paused),
        "wd_db": _num(wd_db),
        "facing": None if facing is None else bool(facing),
        "facing_age_s": _num(facing_age_s),
        "n_faces": None if n_faces is None else _int(n_faces),
        "reading": None if reading is None else bool(reading),
        "spoken_chars": _int(pos.get("spoken_chars")) if pos.get("spoken_chars") is not None else None,
    }


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def sentences(facts) -> list:
    """The sentences, in order, for these facts (at most five)."""
    f = facts if isinstance(facts, dict) else {}
    out = []
    cls = f.get("class")
    sim, low = f.get("sim_person"), f.get("low_sim")
    if cls == "HIS":
        out.append("The voice matched the person you are talking with.")
    elif cls == "UNMATCHED":
        if sim is not None and low is not None:
            if sim >= low:
                out.append("The voice may be the person you are talking with, or someone else in the room.")
            else:
                out.append("The voice matched nobody you know.")
    elif cls == "NOBODY":
        out.append("The voice matched nobody you know and resembled your own voice coming back from the speaker.")
    elif cls == "NO_PRINT":
        out.append("The sound was too short to tell whose voice it was.")
    if f.get("at_echo") is True and cls != "NOBODY":
        out.append("It was as quiet as your own voice coming back from the speaker.")
    if f.get("wind_down_paused") is True:
        out.append("You have already paused, because the voice went on for about a second at speaking level.")
    age = f.get("facing_age_s")
    if f.get("facing") is True and age is not None and age <= FACING_FRESH_S:
        out.append("The person is facing the screen.")
    nf = f.get("n_faces")
    if nf is not None and nf > 1:
        out.append("More than one person is in view.")
    return out[:5]


def line(facts) -> str:
    """The facts line a judge WOULD be told ("" when nothing is known and decisive)."""
    return " ".join(sentences(facts))
