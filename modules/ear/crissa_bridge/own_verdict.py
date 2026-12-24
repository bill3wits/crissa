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


def to_judge_mode(env=None) -> str:
    """EAR_BRIDGE_OWN_TO_JUDGE = report (default; any unknown value) | 1 | 0. Read per call, and only where mode() is "1".
    1: what mode 1 refuses is JUDGED instead (the over-line judge is told the facts), and a low print gives no guest flag.
    report / 0: today's two acts; report adds one `own_to_judge_would` row. No brain call in any mode of this switch."""
    e = os.environ if env is None else env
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
