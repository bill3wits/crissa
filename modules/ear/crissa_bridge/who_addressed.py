"""WHO WAS SPOKEN TO: the evidence the bridge holds, for the judge of words said over a line (build 31, 12-24, job K1;
EAR_BRIDGE_OVER_LINE_WHO = report (default) | 1 | 0).

The record test of 2.0.0: "Did you feed the cat?", said to another person over a reading, was judged a STOP. The judge was
told the words and (since build 30) whose voice it was, and nothing about WHO was addressed. The bridge holds more: whether
Crissa's name was in the words, whether the words carry the name of a person it knows, whether the voice was stamped as a
person OTHER than the one in conversation, whether a conversation is open and since when, and how many people the camera sees.

Two pure functions and no I/O:

  collect(words, *, name_role, partner_names, other_names, voice_person, partner, session_open, since_turn_s, n_people,
          people_age_s) -> dict        the facts of one ask, as measured; unknown stays None, nothing is guessed.
  line(base, facts) -> str              the facts line of build 30 (`base`) with the WHO sentences added: a sentence only
                                        when its fact is known and says something about who was addressed.

  report  the judge's row gains `who` (the dict) and `would_who_line`; the judge reads what it read before, byte for byte.
  1       the judge's facts line is `line(base, facts)` (only where the facts line is told at all:
          EAR_BRIDGE_OVER_LINE_FACTS = 1).
  0       nothing is collected.

Rules kept from the facts line: every sentence states what was measured; no number is put in a sentence; no name is typed
(names come from the identity store and the presence read, and are never written into a sentence); the print is a fact, never
a gate: nothing here drops, demotes or refuses a voice. No list of phrases decides anything: the judge reads the words.
"""
from __future__ import annotations

import os
import re

ENV = "EAR_BRIDGE_OVER_LINE_WHO"
# the people count is said only when the presence read is this fresh
PEOPLE_FRESH_S = 3.0

S_OTHER_VOICE = "The voice matched another person you know, not the person you are talking with."
S_NAME_NOT = "Your name was not said."
S_NAME_ABOUT = "Your name was said about you, not as a call to you."
S_NAME_TO = "Your name was said as a call to you."
S_NAMES_OTHER = "The words name another person you know."
S_NAMES_PARTNER = "The words name the person you are talking with."
S_ONE = "One person is in view."
S_MANY = "More than one person is in view."          # the facts line's own sentence, word for word (a test pins it)
# the principle that joins the sentences when company is told (build 31 M3): said as what to do, no phrase list, no example
ROOM_PRINCIPLE = ("A request or question that only a person in the room could carry out or answer, because it needs hands or "
                  "knowledge of the room that you do not have, is talk between the people here, not for you.")
_HIS = "The voice matched the person you are talking with."   # the facts line's sentence this module may correct


def mode(env=None) -> str:
    """report (default; also any value not understood) | 1 | 0. Read per call."""
    e = os.environ if env is None else env
    v = str(e.get(ENV, "report")).strip().lower()   # who the words over a line were said to: report = the evidence on the judge's row only; 1 = the judge is told (needs EAR_BRIDGE_OVER_LINE_FACTS=1); 0 = off
    if v in ("1", "on", "true", "yes"):
        return "1"
    if v in ("0", "off", "false", "no"):
        return "0"
    return "report"


def name_tokens(names) -> set:
    """The first names in `names`, lower case: letters only, three or more (a slot label or an initial names nobody)."""
    out = set()
    for n in names or ():
        first = (str(n or "").strip().split() or [""])[0]
        tok = re.sub(r"[^a-z]", "", first.lower())
        if len(tok) >= 3 and tok == first.lower().strip(".,'\u2019"):
            out.add(tok)
    return out


def names_in(words: str, names) -> bool:
    """One of `names` is a whole word of `words`."""
    toks = name_tokens(names)
    if not toks:
        return False
    heard = set(re.findall(r"[a-z]+", str(words or "").lower().replace("\u2019", "'")))
    return bool(toks & heard)


def _int(v):
    try:
        return None if v is None else int(v)
    except (TypeError, ValueError):
        return None


def _num(v):
    try:
        return None if v is None else round(float(v), 1)
    except (TypeError, ValueError):
        return None


def collect(words: str, *, name_role=None, partner_names=(), other_names=(), voice_person=None, partner=None,
            session_open=None, since_turn_s=None, n_people=None, people_age_s=None) -> dict:
    """The WHO facts of one ask (JSON-safe).
    name_role     how Crissa's name sits in the words, as the bridge's own reader says: "" (not in them) | "about" |
                  "to_her" | "alone"; None = not read.
    partner       the id of the person Crissa is talking with (whose turn is being answered); partner_names = that
                  person's names. other_names = the names of the other people the bridge knows (store and room).
    voice_person  the id the ear STAMPED on this pickup (a print, a face); None = not stamped (nothing is inferred)."""
    role = None if name_role is None else str(name_role)
    name_said = {None: None, "": "no", "about": "about", "to_her": "to", "alone": "alone"}.get(role, None)
    p_tok, o_tok = name_tokens(partner_names), name_tokens(other_names)
    o_tok -= p_tok
    vp = str(voice_person or "").strip().lower() or None
    pt = str(partner or "").strip().lower() or None
    voice = None
    if vp and pt:
        voice = "partner" if vp == pt else "other_known"
    return {
        "name_said": name_said,
        "names_partner": names_in(words, p_tok) if p_tok else None,
        "names_other": names_in(words, o_tok) if o_tok else None,
        "voice": voice,
        "session_open": None if session_open is None else bool(session_open),
        "since_turn_s": _num(since_turn_s),
        "n_people": _int(n_people),
        "people_age_s": _num(people_age_s),
    }


def sentences(facts) -> list:
    """The WHO sentences for these facts, in order (at most four)."""
    f = facts if isinstance(facts, dict) else {}
    out = []
    if f.get("voice") == "other_known":
        out.append(S_OTHER_VOICE)
    ns = f.get("name_said")
    if ns == "no":
        out.append(S_NAME_NOT)
    elif ns == "about":
        out.append(S_NAME_ABOUT)
    elif ns in ("to", "alone"):
        out.append(S_NAME_TO)
    if f.get("names_other") is True:
        out.append(S_NAMES_OTHER)
    elif f.get("names_partner") is True and f.get("voice") != "partner":
        out.append(S_NAMES_PARTNER)
    n, age = f.get("n_people"), f.get("people_age_s")
    if n is not None and age is not None and age <= PEOPLE_FRESH_S:
        if n == 1:
            out.append(S_ONE)
        elif n > 1:
            out.append(S_MANY)
    return out[:4]


def line(base: str, facts, room: bool = False) -> str:
    """The facts line with the WHO sentences. A voice stamped as ANOTHER known person corrects the line's first sentence
    (the ear's class says "stamped as a person", not which one); a sentence the line already has is not said twice.
    room=True (the bridge; build 31 M3): when company is told (S_MANY is among the sentences) the line ends with ROOM_PRINCIPLE.
    room=False is the line as before, byte for byte."""
    b = " ".join(str(base or "").split())
    sents = sentences(facts)
    if S_OTHER_VOICE in sents and b.startswith(_HIS):
        b = b[len(_HIS):].strip()
    lead = [S_OTHER_VOICE] if S_OTHER_VOICE in sents else []
    rest = [s for s in sents if s != S_OTHER_VOICE and s not in b]
    tail = [ROOM_PRINCIPLE] if (room and S_MANY in sents) else []
    return " ".join(x for x in (" ".join(lead), b, " ".join(rest), " ".join(tail)) if x)
