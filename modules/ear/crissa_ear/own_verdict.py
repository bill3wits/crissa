"""ONE OWN-VOICE VERDICT PER PICKUP OVER THE PLAYED VOICE (build 30, 12-22, STEP A; EAR_OWN_VERDICT = report (default) | 1 | 0).

His words 12-22: "phantom interrupt no sounds even here". A pickup of 1.8 s ("Please.") scored 0.085 against his voice print and was
stamped for nobody; the open session then named him the speaker and the judge was told "he said". The ear held five separate
own-voice detectors, each for one road after one incident; no gate between the microphone and the judge asked WHOSE VOICE a pickup
over the played voice was. This module is the ear's half of the answer: the ear makes ONE verdict from what it already measures at
the turn's close and puts it on the turn (ear_facts["own"]); the bridge (crissa_bridge/own_verdict.py) reads it.

CLASSES (only for a pickup whose episode began while a line was on the air; off the air nothing is made):
  HIS      stamped as a person (a voice print, a face, a name): as today.
  NO_PRINT too short or no embedding: no print was computed. Today's roads, unchanged.
  NOBODY   a print was computed, it is clearly low against every person (dial EAR_OWN_LOW_SIM, 0.15), a line was on the air,
           AND a second measurement agrees: the print is nearer the played voice's own prints than any person's
           (EAR_OWN_NEARER_PLAYED, 12-22 afternoon), or the episode's loudest frame is at the learned echo level (the meter's
           own margin, mic_hold.MARGIN_DB, read, never copied). Two measurements must agree.
  UNMATCHED every other computed-and-unstamped pickup (a guest, him far off or murmuring, a loud leak).

Mode report (default): the verdict is written on the turn and logged by the bridge; nothing is acted on. Mode 1: the bridge acts
(crissa_bridge/own_verdict.py says how) and the echo-level learner takes the frames of a NOBODY episode. Mode 0: nothing is
computed beyond what the ear did before this build, nothing is logged.
"""
from __future__ import annotations

import os
import re

DEFAULT_LOW_SIM = 0.15

HIS = "HIS"
NO_PRINT = "NO_PRINT"
NOBODY = "NOBODY"
UNMATCHED = "UNMATCHED"


def mode(env=None) -> str:
    """"report" (default; also any value not understood) | "1" | "0". The bridge reads the same name the same way."""
    e = os.environ if env is None else env
    v = str(e.get("EAR_OWN_VERDICT", "report")).strip().lower()
    if v in ("1", "on", "true", "yes"):
        return "1"
    if v in ("0", "off", "false", "no"):
        return "0"
    return "report"


def print_fact_mode(env=None) -> str:
    """EAR_PRINT_IS_FACT = report (default; any unknown value) | 1 | 0 (build 31): the one switch that makes the voice print a
    fact everywhere. The bridge reads the same name the same way (crissa_bridge/own_verdict.py says what each value does)."""
    e = os.environ if env is None else env
    # report (default) | 1 | 0: at 1 the voice print is a fact told to the judge at every place and never a gate
    v = str(e.get("EAR_PRINT_IS_FACT", "report")).strip().lower()
    if v in ("1", "on", "true", "yes"):
        return "1"
    if v in ("0", "off", "false", "no"):
        return "0"
    return "report"


def print_fact_on(place: str, env=None) -> bool:
    """Does the one switch act at this place of the ear ("pre_decode", "learner")? Only at 1, and only for a place
    EAR_PRINT_FACT_PLACES names (all by default)."""
    if print_fact_mode(env) != "1":
        return False
    e = os.environ if env is None else env
    # all (default) | a comma list of places: with EAR_PRINT_IS_FACT at 1, only the places named act
    raw = str(e.get("EAR_PRINT_FACT_PLACES", "all")).strip().lower()
    if raw in ("", "all"):
        return True
    return str(place) in {p.strip() for p in raw.split(",")}


def stamp_match(stamp, env=None):
    """ONE BAR, THE EAR'S END (build 31, 12-24; EAR_PRINT_IS_FACT at 1, place "one_bar"). The ear decides once whether a
    voice is the User's (id_matrix: 0.45 with its margin) and writes it on the stamp as `is_user`; its post to the camera
    side then left that verdict out, and the camera side asked the same score again at its own 0.48. Returns True when the
    one bar is armed and the stamp carries the ear's own yes: the post then says `match` and no second bar is asked. None in
    every other case (report, 0, a place not named, "not sure", "no"): the post is today's and the camera side reads the
    score as before, so nothing that passed before is refused."""
    if not print_fact_on("one_bar", env):
        return None
    st = stamp if isinstance(stamp, dict) else {}
    return True if st.get("is_user") is True else None


def low_sim(env=None) -> float:
    """EAR_OWN_LOW_SIM (default 0.15): 'clearly low against every person'. A provisional dial; the bench sets it."""
    e = os.environ if env is None else env
    try:
        return float(str(e.get("EAR_OWN_LOW_SIM", "0.15")).strip() or DEFAULT_LOW_SIM)
    except ValueError:
        return DEFAULT_LOW_SIM


def echo_margin_db() -> float:
    """The meter's own margin (mic_hold.MARGIN_DB, CRISSA_EAR_MIC_HOLD_MARGIN_DB): read here, never a second copy."""
    from . import mic_hold
    return float(mic_hold.MARGIN_DB)


_WORD = re.compile(r"[a-z0-9']+")


def _words(text: str) -> list[str]:
    return _WORD.findall(str(text or "").lower())


def looks_agree(looks) -> bool | None:
    """Did the looks of the episode agree with each other? Real speech reads the same as the window grows (an earlier read is
    inside the later one); a leak the recogniser garbles reads differently each time. None = fewer than two looks with words
    (cannot say). A candidate feature: logged, never a decider."""
    seq = []
    for lk in looks or []:
        w = _words(lk.get("text") if isinstance(lk, dict) else lk)
        if w:
            seq.append(w)
    if len(seq) < 2:
        return None
    for a, b in zip(seq, seq[1:]):
        sa, sb = set(a), set(b)
        if not (sa <= sb or sb <= sa):
            return False
    return True


def nearer_played(env=None) -> bool:
    """EAR_OWN_NEARER_PLAYED (b30 12-22, default 1): a low print that scores HIGHER against the played voice's own prints than
    against any person is NOBODY whatever its level (the User, live 15:28: 'I'm in.' 0.063 vs 0.187, 9.8 dB over the echo
    level, answered as his; his word: phantom). The day's nine on-air rows: the three leaks 0.063-0.137 vs 0.149-0.193, his
    six lines 0.30-0.70 vs 0.016-0.134. 0 = the level rule alone, as step A was."""
    e = os.environ if env is None else env
    return str(e.get("EAR_OWN_NEARER_PLAYED", "1")).strip().lower() not in ("0", "off", "false", "no")


def classify(*, stamped: bool, print_computed: bool, print_why: str | None, sim_person, sim_played, level_db, floor_db,
             on_air: bool, margin: float, low: float, agree, nearer: bool = False) -> dict:
    """The verdict from the measurements (pure: numbers in, a dict out). `margin` is the echo margin (dB)."""
    margin_db = None if (level_db is None or floor_db is None) else round(float(level_db) - float(floor_db), 1)
    at_echo = None if margin_db is None else bool(margin_db < float(margin))
    out = {"class": UNMATCHED, "why": "", "sim_person": sim_person, "sim_played": sim_played, "level_db": level_db,
           "floor_db": floor_db, "margin_db": margin_db, "echo_margin_db": float(margin), "at_echo": at_echo,
           "on_air": bool(on_air), "looks_agree": agree, "low_sim": float(low)}
    if stamped:
        out["class"], out["why"] = HIS, "stamped"
    elif not print_computed:
        out["class"], out["why"] = NO_PRINT, str(print_why or "no_print")
    elif sim_person is None:
        out["why"] = "no_person_score"
    elif float(sim_person) >= float(low):
        out["why"] = "sim_not_low"
    elif not on_air:
        out["why"] = "not_on_air"
    elif nearer and sim_played is not None and float(sim_played) > float(sim_person):
        out["class"], out["why"] = NOBODY, "low_print_and_nearer_the_played_voice"   # two prints agree; the level is not asked
    elif at_echo is None:
        out["why"] = "no_level_evidence"          # the echo level is not learned yet (or no frame level): never NOBODY
    elif not at_echo:
        out["why"] = "level_above_echo"           # a person at room level, or a loud leak: never NOBODY
    else:
        out["class"], out["why"] = NOBODY, "low_print_and_echo_level"
    return out


def inputs_for_episode(probe, eid, learner=None) -> dict | None:
    """What the ear knows of the level of this episode at the turn's close: the loudest frame, the learned echo level.
    None when there is nothing to say (no episode)."""
    if not eid:
        return None
    from . import mic_hold
    peak = None
    try:
        if hasattr(probe, "peak_db"):
            peak = probe.peak_db(eid)
    except Exception:  # noqa: BLE001
        peak = None
    try:
        floor = (learner or mic_hold.LEARN).level()
    except Exception:  # noqa: BLE001
        floor = None
    return {"peak_db": None if peak is None else round(float(peak), 1),
            "floor_db": None if floor is None else round(float(floor), 1)}


def attach(turn: dict, stamp: dict, voice_emb, meta: dict, text: str = "") -> dict | None:
    """The server's one call: put the verdict on the turn's ear_facts ("own") when the decode carries the episode's level
    (meta["own_in"], set by the ear loop). Returns the verdict or None. Never raises; mode 0 and off the air do nothing."""
    try:
        own_in = meta.get("own_in") if isinstance(meta, dict) else None
        if not isinstance(own_in, dict) or not isinstance(turn.get("ear_facts"), dict):
            return None
        v = build(turn, stamp, voice_emb, own_in, text=text)
        if v is not None:
            turn["ear_facts"]["own"] = v
        return v
    except Exception:  # noqa: BLE001 - data only
        return None


def build(turn: dict, stamp: dict, voice_emb, own_in: dict | None, *, text: str = "", env=None) -> dict | None:
    """The verdict for one decoded turn, or None (mode 0, or the pickup has no episode: off the air). Never raises."""
    if mode(env) == "0" or not isinstance(own_in, dict):
        return None
    try:
        st = stamp if isinstance(stamp, dict) else {}
        ef = turn.get("ear_facts") if isinstance(turn.get("ear_facts"), dict) else {}
        stamped = bool(st.get("person_id")) and str(st.get("source") or "") != "tts_echo_veto"
        skip = st.get("voice_skip")
        computed = voice_emb is not None and not skip
        sim_p = st.get("voice_emb_sim")
        if sim_p is None:
            sim_p = st.get("user_sim")
        sim_p = None if sim_p is None else round(float(sim_p), 4)
        played = None
        if voice_emb is not None:
            try:
                from . import stamp as _stamp
                emb = voice_emb if isinstance(voice_emb, list) else [float(x) for x in list(voice_emb)]
                played = _stamp.tts_best_sim(emb)
            except Exception:  # noqa: BLE001
                played = None
        out = classify(
            stamped=stamped, print_computed=computed,
            print_why=("short_clip" if skip else ("no_embedding" if voice_emb is None else None)),
            sim_person=sim_p, sim_played=played, level_db=own_in.get("peak_db"), floor_db=own_in.get("floor_db"),
            on_air=bool(own_in.get("on_air", True)), margin=echo_margin_db(), low=low_sim(env),
            agree=looks_agree(ef.get("looks")), nearer=nearer_played(env))
        out["air_now"] = own_in.get("air_now")
        out["text"] = " ".join(str(text or turn.get("text") or "").split())[:80]
        out["episode"] = ef.get("episode")
        return out
    except Exception:  # noqa: BLE001 - a verdict never stops a turn
        return None
