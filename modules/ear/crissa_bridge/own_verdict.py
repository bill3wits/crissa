"""THE BRIDGE READS THE EAR'S OWN-VOICE VERDICT (build 30, 12-22, STEP A; EAR_OWN_VERDICT = report (default) | 1 | 0).

The ear (crissa_ear/own_verdict.py) puts ONE verdict on every turn whose episode began over the played voice
(turn["ear_facts"]["own"]: class HIS | NO_PRINT | NOBODY | UNMATCHED, the scores, the level against the learned echo level).
This is the first reader of ear_facts. It writes one `own_verdict` row per such pickup and says what mode 1 WOULD do:

  NOBODY (a print was computed, clearly low against every person, AND it is nearer the played voice's prints or at the echo level)
        -> "refuse": the turn is dropped before every road that acts on words (ear_bridge's per-turn loop, one place).
  UNMATCHED with sim_person under the low dial while a line is on the air
        -> "no_inherit": the session owner's name is not copied onto the turn (pid stays empty) and the turn carries
           `own_unknown_voice`, which user_mode reads as the unstamped twin of its low_user_sim rule (guest, no tools).
  everything else -> "none": today's road, untouched.
A stop word or her name is never reduced (`exempt`): the look lane's cut and the turn cut read words, not voices.

Mode report: rows only, nothing changes. Mode 1: the two acts above. Mode 0: nothing is read or logged.
EAR_BRIDGE_OWN_TO_JUDGE = report (default) | 1 | 0 (step B4, read only in mode 1): at 1 the print is a fact told to the judge, never a
gate (what mode 1 refuses is judged; a low print gives no guest flag); report adds one `own_to_judge_would` row.
The dial and the
echo margin are the ear's own and travel on the verdict (`low_sim`, `echo_margin_db`): no second copy here. No word list.
"""
from __future__ import annotations

import os

CLASSES = ("HIS", "NO_PRINT", "NOBODY", "UNMATCHED")


def mode(env=None) -> str:
    """Same name, same parse as crissa_ear.own_verdict.mode: "report" (default) | "1" | "0"."""
    e = os.environ if env is None else env
    v = str(e.get("EAR_OWN_VERDICT", "report")).strip().lower()
    if v in ("1", "on", "true", "yes"):
        return "1"
    if v in ("0", "off", "false", "no"):
        return "0"
    return "report"


# THE PRINT IS A FACT, EVERYWHERE, BY ONE SWITCH (build 31, 12-24). The User 12-23: "If we ignore voiceds due to embeds half of
# mine when I am moving will be too"; the pass line: no voice is dropped, demoted or asked to repeat because its print did not
# match. Step B4 cured one place behind its own switch; the others kept theirs or had none. EAR_PRINT_IS_FACT is the one name over
# all of them: report (default; any unknown value) | 1 | 0.
#   1       every place below treats the voice print as evidence: the judge decides the words, and who is recognised is decided
#           by the other evidence too (the face seen, the password hold of Secure, the open conversation). A place's own switch is
#           then not asked.
#   report  today's acts everywhere; each place writes what it WOULD have done (a row, or a `print_fact` key on the turn's verdict).
#   0       today's acts and nothing written.
# EAR_PRINT_FACT_PLACES = all (default) | a comma list: with the switch at 1, only the places named act (the others stay as
# shipped): for arming one place at a time, and the kill of a single place.
PRINT_FACT_ENV = "EAR_PRINT_IS_FACT"
PRINT_FACT_PLACES_ENV = "EAR_PRINT_FACT_PLACES"
# the bridge's places, then the ear's two (crissa_ear/own_verdict.py reads the same two names the same way), then "one_bar"
# (12-24, the foreman's ruling: ONE bar says a voice is the User's, the ear's; the bridge's ladder and the ear's post to the
# camera side stop asking the same score a second time; ear_says_user below)
PRINT_FACT_PLACES = ("verdict", "slow_stop", "answer", "recognised", "conversation", "played_voice", "pre_decode", "learner",
                     "one_bar")
# reasons user_mode gives for "not the User's voice" that say only THE PRINT DID NOT MATCH (nothing measured names another voice)
PRINT_MISS_WHYS = ("low_user_sim", "unstamped_low_sim", "is_user_uncertain_sole", "is_user_block")


def print_fact_mode(env=None) -> str:
    """EAR_PRINT_IS_FACT = report (default; any unknown value) | 1 | 0. Read per call."""
    e = os.environ if env is None else env
    # report (default) | 1 | 0: at 1 the voice print is a fact told to the judge at every place and never a gate
    v = str(e.get("EAR_PRINT_IS_FACT", "report")).strip().lower()
    if v in ("1", "on", "true", "yes"):
        return "1"
    if v in ("0", "off", "false", "no"):
        return "0"
    return "report"


def print_fact_on(place: str, env=None) -> bool:
    """Does the one switch make the print a fact at this place? Only at 1, and only for a place EAR_PRINT_FACT_PLACES names
    (all by default; a list that names nothing known arms nothing)."""
    if print_fact_mode(env) != "1":
        return False
    e = os.environ if env is None else env
    # all (default) | a comma list of places: with EAR_PRINT_IS_FACT at 1, only the places named act
    raw = str(e.get("EAR_PRINT_FACT_PLACES", "all")).strip().lower()
    if raw in ("", "all"):
        return True
    return str(place) in {p.strip() for p in raw.split(",")}


def print_fact_report(env=None) -> bool:
    """report: today's acts, and each place says what it would have done."""
    return print_fact_mode(env) == "report"


def miss_only(why: str, stamp=None) -> bool:
    """Is this "not the User's voice" reason a MISSED MATCH and nothing more? True for a low score, an unstamped low score
    and the ear's "uncertain" strip (the score under its bar, or without its margin). False when something was measured FOR
    another voice: the ear's is_user False (another known voice leads, the played voice, a film) or an open-set match to
    someone else. A miss is a fact; only the second kind is evidence against the person."""
    w = str(why or "")
    if w not in PRINT_MISS_WHYS:
        return False
    if isinstance(stamp, dict) and stamp.get("is_user") is False:
        return False                # whatever the strip was called, the ear measured this voice as not the User's
    return True


def recognised_by(*, secure: bool = False, face: bool = False, conversation: bool = False) -> str:
    """WHERE THE TWO RULES MEET (the User 12-24: "Stranger gets polite talk but no tools"; 12-23: a missed voice match never
    demotes). A person is a stranger when NOTHING recognises them, not when one voice match missed. The other evidence, in
    order: "secure" (the password / keyboard hold of Secure), "face" (the User's face seen for this turn), "conversation"
    (the open conversation the User holds, the voice or face proven in it moments ago). "" = none holds: polite talk, no tools."""
    if secure:
        return "secure"
    if face:
        return "face"
    if conversation:
        return "conversation"
    return ""


def stranger(*, voice: bool = False, secure: bool = False, face: bool = False, conversation: bool = False,
             another: bool = False) -> bool:
    """THE ONE DEFINITION OF A STRANGER (build 31; the User 12-24: "Stranger gets polite talk but no tools"; 12-23: a missed
    voice match never demotes). A turn is a stranger's when something was measured FOR another voice (`another`: a known
    other person's stamp, the ear's "another voice leads", an open-set match to someone else), or when NOTHING recognises
    the person: this turn's voice did not match (`voice`) and none of recognised_by's evidence holds. A missed match with
    the User's face seen, inside the Secure hold or inside the open conversation is never a stranger's turn. Both verdicts
    (user_mode.evaluate_turn under Security On, id_gate.owner_verdict under ID-only) put this answer on the turn as
    `stranger`, and id_gate.stranger_turn reads it there: one rule, one decision point. Reads no switch: it is a fact."""
    if another:
        return True
    return not (voice or recognised_by(secure=secure, face=face, conversation=conversation))


def ear_says_user(stamp, pid, uid) -> bool:
    """THE ONE BAR (12-24, place "one_bar"). The ear decides once whether a voice is the User's (crissa_ear/id_matrix.py:
    its score at 0.45 or better AND a margin over every other voice) and writes the answer on the stamp as `is_user`. This
    is that verdict, read: True only for the ear's own yes on a stamp that names the User and carries the score. A stamp
    with no verdict on it (an older ear), a "not sure" or a "no" is never a yes here."""
    st = stamp if isinstance(stamp, dict) else {}
    u = str(uid or "").strip().lower()
    p = str(pid or st.get("person_id") or "").strip().lower()
    if st.get("is_user") is not True or not u or p != u:
        return False
    return st.get("voice_emb_sim") is not None or st.get("self_sim") is not None


def to_judge_mode(env=None) -> str:
    """EAR_BRIDGE_OWN_TO_JUDGE = report (default; any unknown value) | 1 | 0. Read per call, and only where mode() is "1".
    1: what mode 1 refuses is JUDGED instead (the over-line judge is told the facts), and a low print gives no guest flag.
    report / 0: today's two acts; report adds one `own_to_judge_would` row. No brain call in any mode of this switch.
    EAR_PRINT_IS_FACT = 1 (place "verdict") answers 1 here whatever this switch says."""
    e = os.environ if env is None else env
    if print_fact_on("verdict", e):
        return "1"
    v = str(e.get("EAR_BRIDGE_OWN_TO_JUDGE", "report")).strip().lower()
    if v in ("1", "on", "true", "yes"):
        return "1"
    if v in ("0", "off", "false", "no"):
        return "0"
    return "report"


def read(turn) -> dict | None:
    """The ear's verdict on this turn, or None (no facts, an older ear, off the air)."""
    ef = turn.get("ear_facts") if isinstance(turn, dict) else None
    own = ef.get("own") if isinstance(ef, dict) else None
    if isinstance(own, dict) and own.get("class") in CLASSES and own.get("on_air"):
        return own
    return None


def decide(own: dict, *, exempt: bool = False) -> tuple[str, str]:
    """(would, why): what mode 1 does with this verdict. "refuse" | "no_inherit" | "none"."""
    cls = own.get("class")
    if cls == "NOBODY":
        return ("none", "name_or_stop_word_kept") if exempt else ("refuse", str(own.get("why") or "low_print_and_echo_level"))
    if cls == "UNMATCHED":
        sim, low = own.get("sim_person"), own.get("low_sim")
        if sim is not None and low is not None and float(sim) < float(low):
            return ("none", "name_or_stop_word_kept") if exempt else ("no_inherit", "low_print_not_at_echo_level")
        return "none", "mixed_band_or_no_score"
    return "none", "stamped" if cls == "HIS" else "no_print"


def would_row(t: dict, text: str, *, exempt_fn, log, held: bool = False, facts_fn=None, env=None) -> None:
    """EAR_BRIDGE_OWN_TO_JUDGE = report (with EAR_OWN_VERDICT = 1): ONE `own_to_judge_would` row for a turn the verdict would
    refuse or not let inherit the name: what the judge would be told and which road would take it. Nothing changes, no brain
    call, no wait; the facts line is the bridge's own (`facts_fn(own)` -> {"facts_line": ...}). Never raises."""
    try:
        if mode(env) != "1" or to_judge_mode(env) != "report":
            return
        own = read(t)
        if own is None:
            return
        try:
            exempt = bool(exempt_fn())
        except Exception:  # noqa: BLE001
            exempt = False
        would, why = decide(own, exempt=exempt)
        if would not in ("refuse", "no_inherit"):
            return
        line = ""
        try:
            line = str(((facts_fn(own) if facts_fn else {}) or {}).get("facts_line") or "")
        except Exception:  # noqa: BLE001 - the line is for the row only
            line = ""
        log({"event": "own_to_judge_would", "class": own.get("class"), "why": why, "sim_person": own.get("sim_person"),
             "sim_played": own.get("sim_played"), "at_echo": own.get("at_echo"), "would_today": would,
             "road": "three_word" if held else "over_line", "facts_line": line, "text": str(text)[:80]})
    except Exception:  # noqa: BLE001
        pass


def gate(t: dict, text: str, *, exempt_fn, log, env=None) -> str | None:
    """One call per turn, before any road acts on its words. Writes the `own_verdict` row. Returns "refuse" only in mode 1
    for a NOBODY turn that is not exempt (the caller drops the turn). In mode 1 a no_inherit turn gets a COPY of its stamp
    carrying `own_unknown_voice` and the flag `t["own_no_inherit"]`; the caller's session block then does not copy the
    owner's name. Mode report and the other classes: no change to `t` at all. Never raises.

    EAR_BRIDGE_OWN_TO_JUDGE (step B4; read only in mode 1): at "1" a turn `decide` would refuse returns "judge" (the caller hands
    the words to the over-line judge; nothing is dropped) and a no_inherit turn is left whole (no flag, the name is copied as
    for any voice) with one `own_fact` row; the turn then carries `own_judge` = True. At report / 0 the acts are step A's (the
    `own_to_judge_would` row of report is `would_row`, called by the bridge after this)."""
    m = mode(env)
    if m == "0":
        return None
    try:
        own = read(t)
        if own is None:
            return None
        exempt = False
        if own.get("class") == "NOBODY" or (own.get("class") == "UNMATCHED" and own.get("sim_person") is not None
                                            and own.get("low_sim") is not None
                                            and float(own["sim_person"]) < float(own["low_sim"])):
            try:
                exempt = bool(exempt_fn())
            except Exception:  # noqa: BLE001 - a failed check is not an exemption, but acts on nothing in report
                exempt = False
        would, why = decide(own, exempt=exempt)
        tj = to_judge_mode(env) if m == "1" else "0"
        act = "none"
        if m == "1" and tj != "1":
            act = "refused" if would == "refuse" else ("flagged" if would == "no_inherit" else "none")
        elif m == "1" and would == "refuse":
            act = "judged"
        log({"event": "own_verdict", "mode": m, "class": own.get("class"), "sim_person": own.get("sim_person"),
             "sim_played": own.get("sim_played"), "level_db": own.get("level_db"), "floor_db": own.get("floor_db"),
             "margin_db": own.get("margin_db"), "on_air": bool(own.get("on_air")), "looks_agree": own.get("looks_agree"),
             "text": str(text or own.get("text") or "")[:80], "would": would, "why": why, "exempt": exempt,
             "reason": own.get("why"), "pid": t.get("person_id"), "act": act})
        if m != "1":
            return None
        if tj == "1":
            if would == "refuse":
                t["own_judge"] = True
                return "judge"
            if would == "no_inherit":
                log({"event": "own_fact", "class": own.get("class"), "sim_person": own.get("sim_person"),
                     "low_sim": own.get("low_sim"), "text": str(text)[:80], "pid": t.get("person_id")})
            return None
        if would == "refuse":
            log({"event": "own_verdict_refused", "text": str(text)[:80], "class": own.get("class")})
            return "refuse"
        if would == "no_inherit":
            st = t.get("stamp") if isinstance(t.get("stamp"), dict) else {}
            t["stamp"] = dict(st, own_unknown_voice=True)
            t["own_no_inherit"] = True
        return None
    except Exception as e:  # noqa: BLE001 - a reader never deafens her
        try:
            log({"event": "own_verdict_error", "error": str(e)[:160]})
        except Exception:  # noqa: BLE001
            pass
        return None
