"""The first word over her line stops her, straight from the ASR (round 17, the User 2026-10-13).

The User: "for barge, can we send signal DIRECTLY from ASR on word penetration? She can always start up again. Also,
be sure barge streams to her. No check on voice signature before barge makes it more natural. Be sure not to interfere
with Auth but do allow the cutoff as close as is possible to the barge words." And: "people do not continue speaking
until they figure out who interrupted you know?"

WHAT IT REPLACES (.101 round 15, RESULTS-20261013-0055 item 7): a person's words over her line waited for the utterance to
close (~1.9 s, round 16 made a short one 0.6 s), its whole decode (~1.2 s), the bridge's poll and gather (0.2 + 1.2 s)
and then the over-line model call (~2 s) before anything stopped her: "5-10 s to get through".

HOW, while one of her conversation lines is on the air (the bridge's /health says `barge`; never Setup's lines, the
announcer's board lines or Lila's, which are not the bridge's):
  - from the first frame the VAD calls speech (before the utterance even opens), the ear takes LOOKS: the newest
    audio of that stretch of speech, from one frame before it (LEAD_FRAMES) and at most WINDOW_S long, decoded by the ASR's
    look lane (X-Crissa-Probe: 1, modules/voice/scripts/crissa-asr.py: never behind a whole decode, 24 tokens at most).
    One look at a time, always the newest audio; a look that is still running when the next frame lands is followed
    by the newest window, never by a queue.
  - the words a look heard are judged against the words she is saying right now (self_echo's fresh reference, round 16,
    8f0861390), never against a voice print (judge_words, below): her echo through the speakers, whatever the echo
    canceller left and however the ASR bent its edges, reads like her line and is hers; anything else is someone's
    word. A word that alone never makes a turn ("mm-hmm", "yeah": the bridge's session_skip_short list) does not cut
    her; the next look does when more words come (BACKCHANNEL).
  - the first STRONG look (a stop or a hold, her name, two words of someone's, one long one), or a WEAK one (one short
    word of someone's) right after another, POSTs the cut to the bridge (/v1/barge, phase "cut"): the bridge stops her
    line at once (abort_mouth: the cancel record keeps where she was) and keeps its session open for the turn.
  - a stretch over her line whose looks covered it all and heard only her is not decoded again whole (skip_echo_on).
  - the utterance that cut her is not a fragment: the ear keeps capturing it as an ordinary turn (no on-air 4 s cap, no
    on-air 0.6 s hangover from the cut on), its whole decode goes to the ring with `barge_id`, and the bridge answers it
    through its normal turn path at once. When it ends with no words (her echo, a noise: the whole decode had nothing
    left after the echo check) the ear says so (phase "end", turn false) and the bridge lets her go on by herself.

INTERRUPT WORDS ONLY (round 18, .101 2026-10-13 15:05-15:07: round 17 cut her falsely on "Chapter One." (him finishing
his own request), "Thank you much." and his KEYBOARD, written "I don't know."; the User: "Interrupt words only: barge-in
straight from the ASR's first words, with no voice check, but only on interrupt words (her name, stop, wait, hold on,
one second, pause...)", and then "Id like to talk with someone else while she speaks without interrupting her"). In a
pack a look cuts her only when its words hold one of the interrupt words (config/crissa-talk.json `barge.words`, the
list he approved) or her name in a vocative form (the ear's measured spellings, round 14-16), on word boundaries, and she
is not saying it herself; anything else said over her answer is SIDE TALK: no cut, never sent to her (the bridge,
crissa_bridge/barge.py Air). The first word of a two-word interrupt ("hold", "hang", "one", "never", "excuse") or a
greeting at a look's end only holds the on-air cap for the next look (strength 1, "prefix"), never a cut by itself.
Kill: CRISSA_BARGE_WORDS_ONLY=0 (round 17's any-word cut, below); the house never (its ear is rail-stt).

Who spoke is worked out after the cut, by the normal path: the cut grants, changes and uses no identity, and the turn's
own voice decides anything identity-gated, exactly as before (the bridge, crissa_bridge/barge.py).

Kill: CRISSA_BARGE_FROM_ASR=0 (round 17 before this: the whole utterance, the over-line ask). Knobs: CRISSA_BARGE_WINDOW_S
(1.2), CRISSA_BARGE_CONFIRM_S (1.0), CRISSA_BARGE_BACKCHANNEL=0 (any word cuts), CRISSA_BARGE_SKIP_ECHO=0 (her echo is
decoded whole as before), and the ASR's CRISSA_ASR_PROBE_LANE=0. Log: <home>/logs/barge.jsonl (each cut, refusal, end).
Round 18: CRISSA_BARGE_WORDS_ONLY=0 (any word cuts again), CRISSA_SIDE_TALK=0 (words over her answer go to the over-line
ask as before round 17), and the talk settings' `barge` section (words_only, words, name, names, side_talk).
"""
from __future__ import annotations

import functools
import json
import os
import re
import threading
import time
import urllib.request
from collections import deque
from difflib import SequenceMatcher
from typing import Any, Callable

import numpy as np

from pathlib import Path

from . import self_echo
from .home import HOME


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("CRISSA_BARGE_FROM_ASR", "1")).strip().lower() not in ("0", "false", "no", "off")


def turn_facts_on(env=None) -> bool:
    """b30 12-18 THE EAR'S TURN KEEPS WHAT THE EAR KNEW (CRISSA_EAR_TURN_FACTS, on): a turn that came over her line carries
    `ear_facts` (when the ear opened, the episode's onset, the seconds trimmed off its front, each look's words and verdict),
    so a reader after the ear can see what was heard before the final words (12-18 08:46: a line said to someone else, opening with
    that person's name, reached the bridge without the name; nothing kept said where it went). Data only:
    nothing she hears or does changes. Kill: CRISSA_EAR_TURN_FACTS=0."""
    e = os.environ if env is None else env
    return str(e.get("CRISSA_EAR_TURN_FACTS", "1")).strip().lower() not in ("0", "false", "no", "off")


def skip_echo_on(env=None) -> bool:
    """SKIP_ECHO: an utterance over her line whose looks covered all of it and heard only her own words is not decoded
    again whole (measured 2026-10-13, ASR on one core: those decodes of her echo kept the core at 100 % while she spoke,
    and a look waiting beside one took 0.3-1.3 s instead of 0.2-0.4 s). Any word of anyone's, a gap between looks, a
    failed look: decoded whole, as before. Kill: CRISSA_BARGE_SKIP_ECHO=0."""
    e = os.environ if env is None else env
    return on(e) and str(e.get("CRISSA_BARGE_SKIP_ECHO", "1")).strip().lower() not in ("0", "false", "no", "off")


def _f(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, "") or default)
    except ValueError:
        return default


# A look's audio: from one frame before the first speech frame (the word's start, which the VAD may have called
# silence), the newest WINDOW_S at most. Measured 2026-10-13, one core (taskset, warm ARK-ASR INT8): 0.6 s 213 ms,
# 0.9 s 250-280 ms, 1.2 s 390 ms; a longer window costs more per look and adds nothing to the first word.
LEAD_FRAMES = 1
WINDOW_S = _f("CRISSA_BARGE_WINDOW_S", 1.2)
LOOK_TIMEOUT_S = 3.0
# THE ON-AIR CAP WAITS FOR A LOOK IN FLIGHT, up to CAP_HOLD_S (ear_loop): measured 2026-10-13, a stretch of her echo hit
# the 4 s cap while the look that heard "hang on" was still decoding, so the person's words were split across two
# utterances and the one that cut her came back with no words of theirs. 1.2 s is two looks on one core.
CAP_HOLD_S = _f("CRISSA_BARGE_CAP_HOLD_S", 1.2)
# ... and while the last look heard a word of someone's waiting for its confirming look, up to SOMEONE_HOLD_S more
# (measured 2026-10-13, ASR on one busy core: looks took 0.6-1.0 s, the 1.2 s hold ran out before the second look
# confirmed, and "Hold on a second" was chopped mid-word and lost). Her echo alone keeps the 4 s cap.
SOMEONE_HOLD_S = _f("CRISSA_BARGE_SOMEONE_HOLD_S", 4.0)
# THE UTTERANCE THAT CUT HER IS DECODED FROM WHERE SOMEONE WAS FIRST HEARD, less TRIM_LEAD_S (ear_loop): measured
# 2026-10-13 over her RAW echo, the whole decode of 5.7 s (3.7 s of her echo, then "Wait, go back a bit") came back as
# her words alone, and the cut became a false one. Kill: CRISSA_BARGE_TRIM=0 (the whole utterance).
TRIM_LEAD_S = 0.3


def trim_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("CRISSA_BARGE_TRIM", "1")).strip().lower() not in ("0", "false", "no", "off")
TELL_TIMEOUT_S = 0.5

# Words that alone never become a turn (the bridge's session_skip_short list, ear_bridge.main, and the fillers ah / oh):
# a listener's "mm-hmm" or "yeah" over her line is not an interruption, and the old path never stopped her for one.
_BACKCHANNEL = frozenset(("yeah", "yes", "yep", "yup", "uh", "um", "uhhuh", "ok", "okay", "mm", "mmm", "hmm", "mmhmm",
                          "mhm", "mhmm", "right", "sure", "k", "kay", "ah", "oh"))


def backchannel_words() -> frozenset:
    if str(os.environ.get("CRISSA_BARGE_BACKCHANNEL", "1")).strip().lower() in ("0", "false", "no", "off"):
        return frozenset()
    return _BACKCHANNEL


def _norm_words(text: str) -> list[str]:
    return self_echo._norm((text or "").replace("-", "")).split()


# ── is it hers? Words only, never a voice print ──────────────────────────────────────────────────────────────────────
# Measured 2026-10-13 on 610 looks at her echo alone (two lines, RAW room echo and what a canceller leaves, ARK-ASR on
# one core) and 24 barges over it: the ASR bends the edges of her words in a short window ("With class." for "with
# clouds", "Whenever it is a day." for "...it is a damp", "Nevi, I." for "November in my"), so round 16's whole-line
# match (self_echo.subtract's rules, with no voice print) took 18 of those 610 looks (3 %) for someone's words, and 10
# of 696 later ones: several cuts a minute of her talking. The rule here cut her on none of them and cut all 24 barges:
#   - a heard word is hers when it is close to a word of the stretch she was saying (equal; the start of her word, three
#     letters or more - a window's edge cut it; a ratio of 0.8, 0.7 from six letters; four letters in a row covering
#     60 %; the same consonant skeleton; or the same first three letters at a ratio of 0.5), or when it sits right after
#     (before) one of her content words or her own runs of two and loosely matches her NEXT (previous) word - the bent
#     word at a window's edge;
#   - STRONG (cut now): her name calling her (a name she was not saying), a stop or a hold word she was not saying (a
#     one-word stop the alignment gives her, "no" from "No-vember", is hers), a word asking for the floor she was not
#     saying ("excuse me", "sorry", "pardon", "hey", "hello"), or two or more of someone's content words outnumbering hers;
#   - WEAK (one word of someone's): cuts only when the look before it in the same stretch of speech, at most CONFIRM_S
#     earlier, was someone's too and this one has more to it (a new word, or more words) - one look later (0.25-0.4 s
#     on one core). Replayed on 2,053 looks of her echo alone (610 tuning, the rest live and held out) and 117 barge
#     sequences: no cut on her echo. A person who reuses her words ("skip the garlic" over her garlic recipe) is not cut
#     by a look; the whole turn cuts her when it is decoded (ear_bridge._barge_turn_cut).
# Function words, backchannel words and words of fewer than three letters never cut on their own.
FUNC = frozenset("""a an the and or but so to of in on at for with from by is it its i im me my we you your he she they
them his her this that these those was were be been are am as if not do does did have has had can could would will just
all there then than up out off into over about very really like well""".split())
STOP_WORDS = tuple(self_echo.STOP_WORDS) + ("no", "abort")
# a person asking for the floor (the held-out set, 2026-10-13: "Excuse me, can I ask something?" was one word to the rule)
ATTENTION = ("excuse", "pardon", "sorry", "hey", "hello")
CONFIRM_S = _f("CRISSA_BARGE_CONFIRM_S", 1.0)
NEWEST_TAIL = 400            # characters of her newest line that stand in when no stretch of hers matches a window


# ── round 18: interrupt words only (the User 2026-10-13) ──────────────────────────────────────────────────────────────
# THE LIST HE APPROVED (2026-10-13): her name and its near-names, stop, wait, hold on, hang on, one second / one sec,
# pause, quiet, enough, cancel, never mind, excuse me; left out: okay, yes, no, sorry (every reply and reading has
# them, and "no"/"okay" are what the ASR writes for a cough or a key). It lives in config/crissa-talk.json `barge.words`
# (an install's <home>/talk.json may change it); this copy stands in when neither file can be read.
DEFAULT_WORDS = ("stop", "wait", "hold on", "hang on", "one second", "one sec", "pause", "quiet", "enough", "cancel",
                 "never mind", "excuse me")
# How the ear has written those words, measured on .101, counted as the word when the word is on the list: "Kreza
# Wansan." for "Crissa, one second" (round 15, 2026-10-12), and "nevermind" (one word) for "never mind".
ASR_SPELLINGS = {"one second": ("wansan", "wonsan"), "never mind": ("nevermind",)}
# her old name is not her name in a pack (the wake dropped it 2026-10-10); a person called Zoe may be in the room
# her old name, spelled so the kit's rename (Crissa -> Crissa) leaves it alone: written plainly, the kit read
# ("crissa", "zoe", "zoie") and her own name was dropped from the barge names (round 35, the build.sh rehearsal's CI)
OLD_NAMES = frozenset(("zo" + "ey", "zoe", "zoie"))
# heard for her name only right after a greeting (wake.HEY_ONLY "Hey, Prison.", wake.BARGE_FORM_ONLY "Hey Christmas"):
# alone they are the words
GREETING_ONLY_NAMES = ("prison", "christmas")
GREETINGS = ("hey", "hi", "ok", "okay", "yo")
BARGE_DEFAULTS = {"words_only": True, "words": list(DEFAULT_WORDS), "name": True, "names": [], "side_talk": True}
PACK_ROOT = Path(__file__).resolve().parents[3]      # modules/ear/crissa_ear -> the pack (or the source tree)
_CFG: dict = {"key": None, "v": None}
_CFG_LOCK = threading.Lock()


def _off(raw) -> bool:
    return str(raw).strip().lower() in ("0", "false", "no", "off")


def _talk_files() -> tuple:
    return (PACK_ROOT / "config" / "crissa-talk.json", HOME / "talk.json")


def _read_barge_section() -> dict:
    """config/crissa-talk.json `barge` under <state home>/talk.json, read the way lib/crissa_talk layers them (that
    module when it is importable, else the two files)."""
    try:
        import sys
        lib = str(PACK_ROOT / "lib")
        if lib not in sys.path:
            sys.path.append(lib)
        import crissa_talk                           # noqa: E402
        b = crissa_talk.load(home=HOME, env={}).get("barge")
        if isinstance(b, dict):
            return dict(b)
    except Exception:  # noqa: BLE001 - the files themselves below
        pass
    out: dict = {}
    for p in _talk_files():
        try:
            sec = json.loads(p.read_text(encoding="utf-8")).get("barge")
        except (OSError, ValueError, AttributeError):
            continue
        if isinstance(sec, dict):
            out.update({k: v for k, v in sec.items() if k in BARGE_DEFAULTS and v is not None})
    return out


def barge_settings() -> dict:
    """{words_only, words, name, names, side_talk}: the talk settings' `barge` (re-read when either file changes)."""
    key = []
    for p in _talk_files():
        try:
            st = p.stat()
            key.append((str(p), st.st_mtime_ns, st.st_size))
        except OSError:
            key.append((str(p), None, None))
    key = tuple(key)
    with _CFG_LOCK:
        if _CFG["key"] == key and _CFG["v"] is not None:
            return dict(_CFG["v"])
    v = dict(BARGE_DEFAULTS)
    v.update({k: x for k, x in _read_barge_section().items() if k in BARGE_DEFAULTS})
    with _CFG_LOCK:
        _CFG.update(key=key, v=dict(v))
    return v


def reset_settings() -> None:
    with _CFG_LOCK:
        _CFG.update(key=None, v=None)


def _is_house() -> bool:
    try:
        from .turn_end import is_house
        return bool(is_house())
    except Exception:  # noqa: BLE001 - no state-home module: not the house
        return False


def words_only_on(env=None) -> bool:
    """Round 18: only an interrupt word or her name cuts her (a pack, the ASR barge on, `barge.words_only`).
    CRISSA_BARGE_WORDS_ONLY=0 is round 17's any-word cut; =1 turns it on over the setting. Never the house."""
    e = os.environ if env is None else env
    if not on(e) or _is_house():
        return False
    raw = e.get("CRISSA_BARGE_WORDS_ONLY")
    if raw is not None and str(raw).strip():
        return not _off(raw)
    return bool(barge_settings().get("words_only", True))


def side_talk_on(env=None) -> bool:
    """Round 18: what is said over her answer without an interrupt word is side talk (the bridge's Air): a pack with
    words only on and `barge.side_talk`. CRISSA_SIDE_TALK=0 sends it to the over-line ask as before round 17."""
    e = os.environ if env is None else env
    if not words_only_on(e):
        return False
    raw = e.get("CRISSA_SIDE_TALK")
    if raw is not None and str(raw).strip():
        return not _off(raw)
    return bool(barge_settings().get("side_talk", True))


def _phrase(w: str) -> str:
    return " ".join(_norm_words(w))


def interrupt_words(cfg: dict | None = None) -> list[tuple[str, str]]:
    """[(as heard, the listed word)], longest first: the list and the ASR's measured spellings of its words."""
    cfg = barge_settings() if cfg is None else cfg
    listed = [_phrase(w) for w in (cfg.get("words") or ()) if isinstance(w, str) and _phrase(w)]
    out = [(w, w) for w in listed]
    for w in listed:
        out += [(sp, w) for sp in ASR_SPELLINGS.get(w, ())]
    return sorted(dict.fromkeys(out), key=lambda x: -len(x[0]))


# A14 part 2 (build 28, measured 12-10 on his Wall over her reading): the recogniser wrote his "Crissa" as Krisa and
# Chrisa (already above) and as Kresta and Kristen; a quick probe of it with five synthetic voices wrote Chriser, Criser,
# Chrisser and Crisser (11 of 45 clips). They join the CUT list only (the judge below), never the wake tables
# (wake.CRISSA_HEARD is measured on its own and keeps Kristen out: a common name), and only while the worn agent is
# Crissa (they are spellings of that name). The near-name rule does not grow them. Kill: CRISSA_BARGE_NAME_SIBLINGS=0.
NAME_SIBLINGS = ("kresta", "kristen", "chriser", "criser", "chrisser", "crisser")


def name_siblings_on() -> bool:
    return str(os.environ.get("CRISSA_BARGE_NAME_SIBLINGS", "1")).strip().lower() not in ("0", "false", "no", "off")


def _worn_is_crissa() -> bool:
    try:
        from .turn_end import _zh
        return _phrase(_zh().her_name()) == "crissa"
    except Exception:  # noqa: BLE001 - no state home: the stock name
        return True


def her_names(cfg: dict | None = None) -> tuple[str, ...]:
    """Her name (crissa_home.her_name) and the spellings the ear has written for it: the wake's measured ones
    (wake.CRISSA_HEARD, 352 utterances) and the barge's near-names (self_echo.BARGE_NAMES: "Chris", "Krista", ...
    rounds 14-16 on .101), without her old name; plus the setting's own `names`."""
    cfg = barge_settings() if cfg is None else cfg
    names: list[str] = []
    try:
        from .turn_end import _zh
        names.append(_phrase(_zh().her_name()))
    except Exception:  # noqa: BLE001
        pass
    try:
        from crissa_bridge.wake import CRISSA_HEARD
        names += list(CRISSA_HEARD)
    except Exception:  # noqa: BLE001 - the ear without the bridge beside it
        names.append("crissa")
    names += [n for n in self_echo.BARGE_NAMES if n not in OLD_NAMES]
    names += [_phrase(n) for n in (cfg.get("names") or ()) if isinstance(n, str)]
    if name_siblings_on() and _worn_is_crissa():
        names += list(NAME_SIBLINGS)
    return tuple(n for n in dict.fromkeys(names) if n and n not in OLD_NAMES and n not in GREETING_ONLY_NAMES)


def _hers_word(w: str, her: list[str]) -> bool:
    """An interrupt word is hers only when she is saying it, a word it begins (a window's edge cut "waiting" to
    "wait", "holding" to "hold"), or a word that begins the same way and is close to it (the fixture's RAW echo bent her
    "involuntarily pausing" to "voluntarily pause"). Not hers_flags' loose likeness alone: measured 2026-10-13, that gave
    "cancel" to her "chance" (four letters in a row) and kept a real "Cancel that." from cutting."""
    return any(w == h or h.startswith(w) or (w[:3] == h[:3] and _close(w, h)) for h in her)


@functools.lru_cache(maxsize=8)
def _names_re(names: tuple[str, ...]):
    alt = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
    greet = "|".join(GREETINGS)
    form = "|".join(GREETING_ONLY_NAMES)
    # the vocative forms of round 16 (self_echo._VOCATIVE): a greeting before it, first, or last in what was heard
    return re.compile(r"\b(?:%s)\s+(?:%s|%s)\b|^(?:%s)\b|\b(?:%s)$" % (greet, alt, form, alt, alt))


# HER NAME WITH A STRAY SOUND STILL CALLS HER (the User 2026-11-12, 04:57:43: he said her name over her 42 s apology and the
# ear wrote "Ecrissa."; the name list is matched as whole words, so it was side talk and she spoke on). A heard word that
# is one of her name's spellings of NEAR_NAME_MIN letters or more with at most NEAR_NAME_EXTRA letters stuck on
# ("ecrissa", "crissah", "acrissa") counts as her name, in the same vocative places as the list (first or last word heard,
# or after a greeting), and never while she is saying it. Short spellings ("chris", "krisa") never grow ("christ",
# "krisas"). Kill: CRISSA_BARGE_NEAR_NAME=0.
NEAR_NAME_MIN = 6
NEAR_NAME_EXTRA = 2


def near_name_on() -> bool:
    return str(os.environ.get("CRISSA_BARGE_NEAR_NAME", "1")).strip().lower() not in ("0", "false", "no", "off")


def near_name(words: list[str], names, hset=frozenset()) -> str | None:
    """The heard word that is her name with a stray sound stuck on, in a vocative place, else None."""
    if not near_name_on() or not words:
        return None
    long_names = [n for n in names if " " not in n and len(n) >= NEAR_NAME_MIN and n not in NAME_SIBLINGS]
    if not long_names:
        return None
    places = {0, len(words) - 1}
    places |= {i + 1 for i, w in enumerate(words[:-1]) if w in GREETINGS}
    for i in sorted(places):
        w = words[i]
        if w in hset or w in names:
            continue
        for n in long_names:
            if n in w and 0 < len(w) - len(n) <= NEAR_NAME_EXTRA:
                return w
    return None


# HER NAME COUNTED PER SENTENCE (b30 12-17, the foreman's read of his 07:55:48 'Thanks, Chris. So you can take it half.':
# the name counts only first or last in the WHOLE heard text, or after a greeting, and the words drop punctuation, so a
# name ending his first sentence with more after it was side talk; 6 such lines over her answer since 12-05 in his
# bridge.log, every one of them to her: "That's good, Chris. Thank you.", "Okay. Thanks, Kissa. That's great."). The same
# places are also tried in EACH sentence of the raw text (split after . ? ! ...), never while she is saying the name.
# CRISSA_NAME_BY_SENTENCE: report (the default: today's verdict, and the look's row carries name_by_sentence = what it
# would have been) | 1 (it cuts, why "named", by "sentence") | 0 (today, no row). An ear change: the talk-over bench and
# his ear before 1.
_SENTENCE_END = re.compile(r"(?<=[.!?\u2026])\s+")


def name_by_sentence_mode() -> str:
    v = str(os.environ.get("CRISSA_NAME_BY_SENTENCE", "report")).strip().lower()
    return "on" if v in ("1", "true", "yes", "on") else "off" if v in ("0", "false", "no", "off", "") else "report"


def sentences(heard: str) -> list[str]:
    """The heard text's sentences, as the ASR punctuated them (one item when it has one)."""
    return [x for x in (y.strip() for y in _SENTENCE_END.split(str(heard or ""))) if x]


def name_in_a_sentence(heard: str, names, hset=frozenset()) -> tuple[str, list[str]] | None:
    """('named' | 'named_near', own) when her name stands in a vocative place of one sentence of `heard` (first or last
    in it, or after a greeting) and she is not saying it, else None. Only for text of two or more sentences: one
    sentence is today's rule."""
    parts = sentences(heard)
    if len(parts) < 2 or not names:
        return None
    rx = _names_re(tuple(names))
    for part in parts:
        ws = _norm_words(part)
        if not ws:
            continue
        if rx.search(" ".join(ws)):
            own = [w for w in ws if w in names or w in GREETING_ONLY_NAMES]
            if not any(w in hset for w in own if w not in GREETINGS):
                return "named", own
        near = near_name(ws, names, hset)
        if near:
            return "named_near", [near]
    return None


# HER NAME IN PASSING (b30 12-17, the foreman's order after the 12-17 talk-over bench: the ear cut 16 to 21 of 30 control
# clips such as "I told Chris about it.", said about her and not to her, because a look window that ENDS at her name ("I told
# Chris.") counts it as a call, and a later window that slid past "I told" STARTS with it ("Chris about it.") and counts
# again). A look whose only cue is her name LAST in the window, with no comma and no sentence end just before it, is a
# MENTION: it holds the on-air cap like a prefix (strength 1, never a cut by itself, never a confirming look) and the whole
# turn decides (the bridge's turn-level rule, where a name last in all he said is a call). In the same stretch of speech, a
# later window that STARTS with her name is that same mention when the window has slid (it starts after the stretch's first
# window did). As before: a comma or a sentence end before the name ("Thanks, Chris."), a greeting before it, a stop word,
# her name first in a window that has not slid, the near-name and per-sentence rules. Only the probe's looks use this; the
# whole-turn judge (the bridge's _barge_turn_words) is unchanged.
# CRISSA_BARGE_NAME_MENTION: report (the default: today's verdict; the look's row carries name_mention = would=hold |
# would=same) | 1 (it holds / lets pass) | 0 (today, no row). An ear change: the bench (share
# RESULT-20261217-b30-name-mention-bench.md) and his ear before 1.
def name_mention_mode() -> str:
    v = str(os.environ.get("CRISSA_BARGE_NAME_MENTION", "report")).strip().lower()
    return "on" if v in ("1", "true", "yes", "on") else "off" if v in ("0", "false", "no", "off", "") else "report"


def name_place(norm: str, names) -> str:
    """Where her name stood in a look the name rule cut on: "greet" (after a greeting), "first", else "last"."""
    alt = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
    if re.search(r"\b(?:%s)\s+(?:%s|%s)\b" % ("|".join(GREETINGS), alt, "|".join(GREETING_ONLY_NAMES)), norm):
        return "greet"
    return "first" if re.match(r"(?:%s)\b" % alt, norm) else "last"


_BREAK = ",;:.!?\u2026\u2014"


def name_after_a_break(heard: str) -> bool:
    """Does the raw heard text have a comma or a sentence end just before its last word ("Thanks, Chris.", "Good. Chris.")?"""
    toks = str(heard or "").split()
    return len(toks) >= 2 and toks[-2].rstrip("\"'\u201d)")[-1:] in _BREAK


# HIS SUBJECT / OBJECT RULE IN THE EAR (b30 12-17, his words: 'This is subject/object. If [about her] then no interrupt'). Under
# CRISSA_BARGE_NAME_MENTION, a look that STARTS with her name and goes straight on, with no comma, into a word that tells
# something ABOUT her ('Chris called me', 'Crissa is reading', 'Crissa reads well') is a mention too (kind "about"): it holds
# the on-air cap and never cuts by itself; the whole turn decides at the bridge (reading_keep.name_role). A comma after the
# name, a question word, a stop word, 'can you' / 'could you', or anything not in the list below keeps today's cut.
_ABOUT_NEXT = frozenset("""is was has had does did will would said says told tells called calls likes liked loves loved knows
knew thinks thought wants wanted gets got seems seemed sounds sounded looks looked reads keeps kept made makes went goes gave
gives isn't wasn't hasn't doesn't didn't won't wouldn't can't couldn't is's always never just also really still already
herself sent sends""".split())
_NOT_ABOUT_S = frozenset(("thanks", "please", "yes", "guess", "this", "stops", "pause", "pass", "less", "unless", "miss",
                          "kiss", "us", "yours", "plus", "whereas", "focus", "class", "process", "address", "access"))


def name_first_about(heard: str, names) -> bool:
    """Her name first in the raw look text, then (no break between) a word that tells about her."""
    toks = str(heard or "").split()
    if len(toks) < 2:
        return False
    first = re.sub(r"[^a-z']", "", toks[0].lower())
    if first not in names or toks[0].rstrip("\"'\u201d)")[-1:] in _BREAK:
        return False
    nxt = re.sub(r"[^a-z']", "", toks[1].lower())
    if not nxt:
        return False
    if nxt in _ABOUT_NEXT:
        return True
    return len(nxt) > 3 and nxt.endswith("s") and not nxt.endswith("ss") and nxt not in _NOT_ABOUT_S


def judge_interrupt(words: list[str], heard: str, her: list[str], flags: list[bool] | None,
                    out: dict) -> dict[str, Any]:
    """Round 18's verdict on a look: 2 (cut) for an interrupt word or her name she is not saying, 1 ("prefix") for the
    first word of a two-word one or a greeting at the look's end (it holds the on-air cap for the next look, never a
    cut), else 0 - whatever else is in it ("side talk": the bridge keeps it from her)."""
    cfg = barge_settings()
    flags = flags if flags is not None else [False] * len(words)
    hers_padded = " %s " % " ".join(her)
    hset = set(her)
    norm = " ".join(words)
    if cfg.get("name", True):
        names = her_names(cfg)
        if names and _names_re(names).search(norm):
            own = [w for w in words if w in names or w in GREETING_ONLY_NAMES]
            if not any(w in hset for w in own if w not in GREETINGS):
                return {**out, "strength": 2, "why": "named", "own": own, "place": name_place(norm, names)}
        near = near_name(words, names, hset) if names else None
        if near:
            return {**out, "strength": 2, "why": "named_near", "own": [near]}
        _nbs = name_by_sentence_mode()
        if _nbs != "off":
            got = name_in_a_sentence(heard, names, hset)
            if got and _nbs == "on":
                return {**out, "strength": 2, "why": "named", "own": got[1], "by": "sentence"}
            if got:
                out = {**out, "name_by_sentence": got[0]}     # report: today's verdict below, the row says what it would be
    padded = " %s " % norm
    for heard_as, listed in interrupt_words(cfg):
        if " %s " % heard_as not in padded or " %s " % heard_as in hers_padded:
            continue
        n = len(heard_as.split())
        for i in range(len(words) - n + 1):
            if " ".join(words[i:i + n]) == heard_as and not all(_hers_word(w, her) for w in words[i:i + n]):
                return {**out, "strength": 2, "why": "stop", "own": [listed]}
    if words and not flags[-1]:
        last = words[-1]
        firsts = {p.split()[0] for p, _l in interrupt_words(cfg) if " " in p}
        if last in firsts or (cfg.get("name", True) and last in GREETINGS):
            return {**out, "strength": 1, "why": "prefix", "own": [last]}
    alien = int(out.get("alien") or 0)
    # .101 round 28 (the User 2026-10-17: "build the three word barge rights ... Pause only to resume when quiet if was
    # not to her"): three or more words of someone's (not hers, not a listener's "mm-hmm") cut her like an interrupt
    # word; the bridge then asks her model whether they were to her, and she goes on by herself on quiet when they were
    # not. Fewer stay side talk. CRISSA_BARGE_WORDS_TO_CUT (3 = this rule; 0, the default since cut 7, = round 18's interrupt words only: the User 2026-11-10: a stop word or her name cuts her; "oh wow look at that" over her does not).
    n_cut = int(_f("CRISSA_BARGE_WORDS_TO_CUT", 0))
    if n_cut > 0:
        bc = backchannel_words()
        theirs = [w for w, f in zip(words, flags) if not f and w not in bc]
        if len(theirs) >= n_cut:
            return {**out, "strength": 2, "why": "three_words", "own": theirs}
    return {**out, "strength": 0, "why": "side_talk" if alien else "her_words", "own": []}


def _canon(w: str) -> str:
    w = re.sub(r"^c(?=[eiy])", "s", w)
    w = re.sub(r"^k", "c", w)
    return re.sub(r"^ph", "f", w)


def _skel(w: str) -> str:
    w = re.sub(r"[^a-z]", "", _canon(w))
    if not w:
        return ""
    sub = {"c": "k", "q": "k", "g": "k", "z": "s", "v": "f", "d": "t", "b": "p"}
    out = w[0]
    for ch in w[1:]:
        if ch in "aeiouyhw":
            continue
        ch = sub.get(ch, ch)
        if out[-1:] != ch:
            out += ch
    return out


def _close(a: str, b: str) -> bool:
    if a == b or (len(a) >= 3 and b.startswith(a)):        # equal, or a window's edge cut her word ("Nov" of November)
        return True
    sm = SequenceMatcher(None, a, b)
    if sm.ratio() >= (0.7 if len(a) >= 6 else 0.8):
        return True
    if len(a) >= 4 and sm.find_longest_match(0, len(a), 0, len(b)).size >= max(4, int(0.6 * len(a) + 0.5)):
        return True
    sk = _skel(a)
    if len(sk) >= 3 and sk == _skel(b):
        return True
    return len(a) >= 4 and a[:3] == b[:3] and sm.ratio() >= 0.5      # "Dris" of drizzly


def _loose(a: str, b: str) -> bool:
    return _canon(a)[:1] == _canon(b)[:1] or SequenceMatcher(None, a, b).ratio() >= 0.5


def hers_flags(words: list[str], her: list[str]) -> list[bool]:
    """For each heard word: is it one of hers (close to a word of her stretch, or the bent neighbour of one)? A word
    stands where the words of hers it matched stand, so a bent anchor ("Dreisley" for drizzly) still places the word
    after it ("no" of No-vember)."""
    where = [[j for j, h in enumerate(her) if _close(w, h)] for w in words]
    flags = [bool(m) for m in where]
    pairs = {(her[k], her[k + 1]) for k in range(len(her) - 1)}
    anchor = [f and (w not in FUNC or (i > 0 and (words[i - 1], w) in pairs)
                     or (i + 1 < len(words) and (w, words[i + 1]) in pairs))
              for i, (w, f) in enumerate(zip(words, flags))]
    for _ in range(2):
        for i, w in enumerate(words):
            if flags[i]:
                continue
            if i > 0 and anchor[i - 1]:
                nxt = [j + 1 for j in where[i - 1] if j + 1 < len(her) and _loose(w, her[j + 1])]
                if nxt:
                    flags[i] = anchor[i] = True
                    where[i] = nxt
                    continue
            if i + 1 < len(words) and anchor[i + 1]:
                prv = [j - 1 for j in where[i + 1] if j > 0 and _loose(w, her[j - 1])]
                if prv:
                    flags[i] = anchor[i] = True
                    where[i] = prv
    return flags


def judge_words(heard: str, spoken: str) -> dict[str, Any]:
    """How strongly a look's words are someone's over her stretch `spoken`: {"strength": 0 | 1 | 2, "why", "words",
    "own"} (0 hers or nothing, 1 weak, 2 strong; the rules above)."""
    words = _norm_words(heard)
    if not words:
        return {"strength": 0, "why": "no_words", "words": []}
    if words_only_on():
        # round 18: only an interrupt word or her name cuts; `alien` still counts every word not hers, so a look that
        # heard side talk keeps its whole decode (hers_through) and its words reach the log
        her = _norm_words(spoken) if spoken else []
        flags = hers_flags(words, her) if her else [False] * len(words)
        out = {"words": words, "alien": sum(1 for w, f in zip(words, flags) if not f and len(w) >= 3),
               "rule": "words_only"}
        return judge_interrupt(words, heard, her, flags, out)
    bc = backchannel_words()
    if not spoken:
        own = [w for w in words if w not in bc]
        return {"strength": 2 if own else 0, "why": "words" if own else "backchannel", "words": words, "own": own,
                "alien": sum(1 for w in words if len(w) >= 3)}
    her = _norm_words(spoken)
    hset = set(her)
    flags = hers_flags(words, her)
    # words of three letters or more that are not hers, whatever they are (function, listener's): her echo has none
    out: dict[str, Any] = {"words": words, "alien": sum(1 for w, f in zip(words, flags) if not f and len(w) >= 3)}
    if self_echo._calls_her(heard) and not any(w in hset for w in words if w in self_echo.BARGE_NAMES):
        return {**out, "strength": 2, "why": "named", "own": [w for w in words if w in self_echo.BARGE_NAMES]}
    padded, hers_padded = " %s " % " ".join(words), " %s " % " ".join(her)
    for st in STOP_WORDS:
        if " %s " % st in padded and " %s " % st not in hers_padded:
            if " " in st or not flags[words.index(st)]:
                return {**out, "strength": 2, "why": "stop", "own": [st]}
    for i, w in enumerate(words):
        if w in ATTENTION and w not in hset and not flags[i]:
            return {**out, "strength": 2, "why": "attention", "own": [w]}
    content = [(w, f) for w, f in zip(words, flags) if len(w) >= 3 and w not in FUNC and w not in bc]
    own = [w for w, f in content if not f]
    if not own or len(own) <= len(content) - len(own):
        return {**out, "strength": 0, "why": "her_words" if content else "backchannel", "own": own}
    if len(own) >= 2:
        return {**out, "strength": 2, "why": "words", "own": own}
    return {**out, "strength": 1, "why": "one_word", "own": own}


def words_over_her(text: str, t0: float, t1: float, *, lines: "self_echo.Lines | None" = None,
                   now: float | None = None) -> dict[str, Any]:
    """What a look heard, judged against what she was saying between t0 and t1 (self_echo.Lines: both gate files, the
    fresh reference of round 16): judge_words' verdict and her stretch; "cut" = strong. No voice print is read."""
    try:
        from .quality import is_hallucination, strip_foreign
        heard = strip_foreign(text or "")
        if is_hallucination(heard):
            return {"cut": False, "strength": 0, "why": "hallucination", "words": []}
    except Exception:  # noqa: BLE001 - the filters are a help
        heard = text or ""
    L = lines or self_echo.LINES
    now = time.time() if now is None else float(now)
    if lines is None:
        try:
            L.refresh(now)
        except Exception:  # noqa: BLE001 - no reference: every word is someone's
            pass
    spoken = L.during(t0, t1, now=now)
    if not spoken:
        # she is on the air (the bridge said so) but no stretch of hers matches the window: her pace slower than the open
        # row's cap (11 characters a second), or an ear running late. Measured 2026-10-13: with no reference every word
        # is someone's, and her own last sentence cut her. Her newest line's end stands in.
        spoken = L.newest(now)[-NEWEST_TAIL:]
    v = judge_words(heard, spoken)
    return {**v, "cut": v["strength"] >= 2, "her": spoken[:160]}


_LANG_CACHE: dict = {"at": 0.0, "code": ""}
_CJK_LANGS = ("zh", "ja", "ko")


def kit_language(now: float | None = None) -> str:
    """The kit's language code from Init (voice-tier.json facts.language.code), "" when unknown. Read at most every 30 s."""
    t = time.monotonic() if now is None else now
    if _LANG_CACHE["at"] and t - _LANG_CACHE["at"] < 30.0:
        return _LANG_CACHE["code"]
    code = ""
    try:
        rec = json.loads((HOME / "voice-tier.json").read_text(encoding="utf-8"))
        code = str((((rec.get("facts") or {}).get("language") or {}).get("code")) or "").strip().lower()
    except (OSError, ValueError, AttributeError):
        code = ""
    _LANG_CACHE.update(at=t, code=code)
    return code


def look_script_ok(text: str, language: str | None = None) -> bool:
    """False when a look's letters are mostly in a script the kit's language does not use. Known only for a language
    written in Latin letters (not zh / ja / ko): a quick listen that hears a scrap of voice comes back as Chinese
    characters on the older ear, which cannot be told a language. Unknown language: True (nothing dropped here).
    Kill: CRISSA_BARGE_LOOK_SCRIPT=0."""
    if os.environ.get("CRISSA_BARGE_LOOK_SCRIPT", "1").strip().lower() in ("0", "false", "no", "off"):
        return True
    lang = (kit_language() if language is None else language or "").strip().lower()[:2]
    if not lang or lang in _CJK_LANGS:
        return True
    from .quality import foreign_script_fraction
    return foreign_script_fraction(text or "") <= 0.3


def asr_look(url: str, pcm: bytes, sr: int, timeout: float = LOOK_TIMEOUT_S) -> dict[str, Any]:
    """One look through the ASR's look lane: {"text", "ms", "error"?}. A text in a script the kit's language does not
    use comes back empty with "dropped": "script" (the older ear takes no language)."""
    t0 = time.monotonic()
    req = urllib.request.Request(url.rstrip("/") + "/stt", data=pcm, method="POST",
                                 headers={"Content-Type": "application/octet-stream", "X-Sample-Rate": str(int(sr)),
                                          "X-Crissa-Probe": "1", "Content-Length": str(len(pcm))})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = json.loads(r.read().decode() or "{}")
    except Exception as e:  # noqa: BLE001 - a look that fails is no cut; the whole decode still comes
        return {"text": "", "ms": round((time.monotonic() - t0) * 1000.0, 1), "error": str(e)[:160]}
    text = str(body.get("text") or "").strip()
    out = {"text": text, "ms": round((time.monotonic() - t0) * 1000.0, 1),
           "asr_ms": body.get("decode_ms"), "lane": bool(body.get("probe"))}
    if text and not look_script_ok(text):
        out.update(text="", dropped="script")
    return out


def tell_bridge(body: dict, timeout: float = TELL_TIMEOUT_S) -> dict | None:
    """POST the bridge's /v1/barge; its answer, or None when it did not answer."""
    from .settings import url as _url
    target = os.environ.get("CRISSA_BARGE_URL") or _url("bridge", path="/v1/barge")
    req = urllib.request.Request(target, data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            got = json.loads(r.read().decode() or "{}")
            return got if isinstance(got, dict) else {}
    except Exception:  # noqa: BLE001 - an old bridge (404) or none: no cut, the old path stands
        return None


# b30 12-17 THE HOLD'S LOOK GATE (his 14:10 and 14:24 cuts on no words; the foreman's dial: pause at onset, cut only when a
# look hears words). The mic hold takes her line on an episode's first speech frame; with this the looks GO ON after the hold
# (a shadow: never a cut, never a refusal, never a tell) until one hears words that are not hers - the gate would CUT (row
# hold_gate would=cut, since_onset_s = the end of that look's audio after the onset) - or HOLD_GATE_S of audio after the onset /
# the episode's end with none: a blip, she would go on (would=keep). REPORT: what she does is not changed.
# ON (b30 12-18, the foreman after the 12-18 review: 5 of the 6 live holds since 12-17 stopped her on no words, 3-6 s of
# silence each): the first speech frame no longer holds her. The episode's own looks go on; the first one within HOLD_GATE_S
# of audio that hears words not hers sends the ear's first-frame notice (mic_on, its onset and echo evidence as at the first
# frame) and the bridge holds her then, by its own rules. No words by HOLD_GATE_S, or the episode ends: nothing is sent and her
# line never stopped (row hold_gate decided=keep). A look that cuts by itself (her name, a stop word) cuts as before.
# There is no pause-in-place in her voice road (mic_hold.py, bridge side), so ON trades the stop at the first frame for a
# stop at the first worded look (bench: median 0.49 s after the onset; all 31 recorded blips kept; 55 of 66 speech cut).
# CRISSA_MIC_HOLD_LOOK_GATE: report (the code's default) | 1 (on) | 0 (off, no rows). Bench: share TOOLS/HOLD-LOOK-GATE-BENCH-20261217.
HOLD_GATE_S = _f("CRISSA_MIC_HOLD_GATE_S", 1.2)
_GATE_NOT_WORDS = ("no_words", "her_words", "hallucination")


def hold_gate_mode(env=None) -> str:
    e = os.environ if env is None else env
    v = str(e.get("CRISSA_MIC_HOLD_LOOK_GATE", "report")).strip().lower()
    return "off" if v in ("0", "false", "no", "off", "") else "on" if v in ("1", "on", "true", "yes") else "report"


# b30 12-18 R2 (the Fable review; 10:00:03 'To trans.' was her own echo read as one word): the turn's LEVEL over the learned floor
# (her echo level, learned on this machine) is evidence in the gate's decision. His speech over her line measured -24 to -33 dB,
# her echo leftover -47 to -62 dB, the floor about -52.8 (bench: share TOOLS/MIC-HOLD-KEEPS-WORK-BENCH-20261218). With the
# level ON a worded look whose episode peak is under GATE_LEVEL_MARGIN_DB over the floor does not hold her (words alone do not),
# and the notice carries the episode's PEAK level, not the first (quietest) frame's. CRISSA_MIC_HOLD_GATE_LEVEL: report (the
# code's default: the hold_gate row says what the level would have done) | 1 | 0 (no level in the row). No floor learned = no
# evidence. CRISSA_MIC_HOLD_GATE_LEVEL_MARGIN_DB (11).
GATE_LEVEL_MARGIN_DB = _f("CRISSA_MIC_HOLD_GATE_LEVEL_MARGIN_DB", 11.0)


def gate_level_mode(env=None) -> str:
    e = os.environ if env is None else env
    v = str(e.get("CRISSA_MIC_HOLD_GATE_LEVEL", "report")).strip().lower()
    return "off" if v in ("0", "false", "no", "off", "") else "on" if v in ("1", "on", "true", "yes") else "report"


_GATE_LISTENER_PHRASES = ("i see", "got it", "gotcha", "thank you", "thanks", "all right", "alright", "uh huh", "mm hmm", "i know",
                          "of course", "makes sense", "sounds good", "cool", "nice", "great", "good", "exactly", "wow", "true")


def gate_listener_only(text: str) -> bool:
    """(12-18, his 08:4x 'yeah interrupted her on weather') a look that heard ONLY a listener's word ('Yeah.', 'Okay', 'I see',
    'mm-hmm') is not an interruption: the gate keeps her going. CRISSA_GATE_LISTENER_KEEP=0 restores 'any word holds'."""
    if str(os.environ.get("CRISSA_GATE_LISTENER_KEEP", "1")).strip().lower() in ("0", "false", "no", "off"):
        return False
    t = " ".join(_norm_words(text))
    if not t:
        return False
    for ph in sorted(_GATE_LISTENER_PHRASES, key=len, reverse=True):
        t = (" " + t + " ").replace(" " + ph + " ", " ").strip()
    words = t.split()
    return all(w in _BACKCHANNEL for w in words)


def gate_heard(v: dict, text: str = "") -> bool:
    """Did this look's verdict hear words that are not hers (a stop, her name, side talk, a prefix, anything worded)? A look of
    listener's words only ('Yeah.', 'I see') is not: see gate_listener_only."""
    if text and int(v.get("strength") or 0) < 2 and gate_listener_only(text):
        return False
    return str(v.get("why") or "") not in _GATE_NOT_WORDS + ("",) or int(v.get("strength") or 0) >= 1 or int(v.get("alien") or 0) > 0


def log_looks_on(env=None) -> bool:
    """(build 26, fault b) every look that does not cut writes a "look" row. CRISSA_BARGE_LOG_LOOKS (default on)."""
    e = os.environ if env is None else env
    return str(e.get("CRISSA_BARGE_LOG_LOOKS", "1")).strip().lower() not in ("0", "off", "false", "no")


def log_path():
    return HOME / "logs" / "barge.jsonl"


def record(row: dict) -> None:
    try:
        p = log_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": round(time.time(), 3), **row}) + "\n")
    except OSError:
        pass


class Probe:
    """The looks of one stretch of speech over her line (an EPISODE: from its first speech frame until the utterance it
    opened is flushed, or the VAD goes idle again). One look at a time on its own thread, always the newest window.

    look(pcm, sr) -> {"text", "ms"}; judge(text, t0, t1) -> words_over_her's verdict; tell(body) -> the bridge's answer
    (all three are the module's functions unless a test stands them in).

    The end of a cut episode is told to the bridge exactly once: by the decode of the utterance it opened (the ear's
    decode loop, after settle(): turn or no turn), or here when the episode never opened an utterance."""

    def __init__(self, asr_url: str = "", *, look: Callable | None = None, judge: Callable | None = None,
                 tell: Callable | None = None, mic: Callable | None = None):
        self._asr = asr_url
        self._look = look or (lambda pcm, sr: asr_look(self._asr, pcm, sr))
        self._judge = judge or words_over_her
        self._tell = tell or tell_bridge
        # build 30 (mic_hold.py): the first-frame notice goes to the bridge; a probe built with a stand-in bridge and no
        # stand-in for this sends it nowhere (a test never reaches a live bridge)
        self._mic = mic if mic is not None else (tell_bridge if tell is None else (lambda body, timeout=None: None))
        self._cv = threading.Condition()
        self._slot: tuple | None = None
        self._eid: str | None = None              # the episode being heard now
        self._fired: deque = deque(maxlen=16)     # episodes that cut her
        self._refused: deque = deque(maxlen=16)   # episodes the bridge would not cut for (out of scope)
        self._ended: dict[str, str] = {}          # episode -> "decode" | "idle"
        self._told: deque = deque(maxlen=16)      # episodes whose end the bridge has heard
        self._decoding: deque = deque(maxlen=32)  # episodes whose decode has passed its fired() check (b30 12-22 wind-down tag)
        self._busy: str | None = None
        self._cut_why: dict[str, str] = {}        # episode -> what the cutting look heard (stop, named, words, ...)
        self._prev: dict[str, tuple] = {}         # the last look's strength and window end, for its episode
        self._cover: dict[str, dict] = {}         # episode -> what its looks covered and found (hers_through)
        self._last_text: dict[str, str] = {}      # episode -> what its newest look read (the held_no_open row, A14 part 2)
        self._last_verdict: dict[str, dict] = {}  # b30 12-19: newest look verdict per episode (filters her_words/hallucination on heard_over)
        self._mention: dict[str, bool] = {}       # episodes in which a look heard her name in passing (name_mention)
        self._shadow: dict[str, dict] = {}        # b30 12-17: held episodes whose looks go on for the gate's report
        self._gate: dict[str, dict] = {}          # b30 12-18: (gate ON) episodes whose hold waits for a worded look
        self._peak: dict[str, float] = {}         # b30 12-18 R2: the loudest frame of each episode so far (dB)
        self._n = 0
        self.stats: dict[str, Any] = {"looks": 0, "cuts": 0, "refused": 0, "look_ms_last": None, "last": None}
        self._thread = threading.Thread(target=self._run, name="ear-barge-probe", daemon=True)
        self._thread.start()

    def begin(self, now: float | None = None) -> str:
        """A new episode: its id."""
        with self._cv:
            self._n += 1
            self._eid = "b%d-%d" % (int((time.time() if now is None else now) * 1000), self._n)
            return self._eid

    def end(self, eid: str | None, how: str = "decode") -> None:
        """The episode is over: "decode" (its utterance was flushed; the decode tells the bridge) or "idle" (no
        utterance: when it cut her, the bridge hears now that no turn will come)."""
        if eid is None:
            return
        s = self._shadow.get(eid)
        if s and not s["done"]:
            self._gate_row(eid, "keep", "the episode ended with no words (%s)" % how, None)
        g = self._gate.get(eid)
        if g and not g["done"]:
            self._gate_decide(eid, "keep", "the episode ended with no words (%s)" % how, None)
        with self._cv:
            if self._eid == eid:
                self._eid = None
            self._ended[eid] = how
            while len(self._ended) > 32:
                self._ended.pop(next(iter(self._ended)))
            tell = how == "idle" and eid in self._fired and eid not in self._told
            if tell:
                self._told.append(eid)
        if tell:
            self.tell_end(eid, {}, why="no_utterance")

    def last_text(self, eid: str | None) -> str | None:
        """What this episode's newest look read, or None."""
        return self._last_text.get(eid) if eid else None

    def last_heard_over(self, eid: str | None) -> tuple[str, dict]:
        """(text, verdict) for an episode that never opened an utterance. Empty text + echo=True when the newest look
        judged the audio as her own words, no words, or an ASR hallucination (prevents 1-frame typing/echo leaks)."""
        if not eid:
            return "", {}
        lv = self._last_verdict.get(eid)
        if not lv:
            return "", {}
        why = str(lv.get("why") or "")
        strength = int(lv.get("strength") or 0)
        alien = int(lv.get("alien") or 0)
        if why in _GATE_NOT_WORDS + ("",) or (strength == 0 and alien == 0):
            return "", {**lv, "echo": True}
        return str(lv.get("text") or ""), dict(lv)

    def fired(self, eid: str | None) -> bool:
        return eid is not None and eid in self._fired

    def mic_on(self, body: dict, timeout: float = 0.5) -> dict | None:
        """Build 30: tell the bridge of a voice's first frame over her line; its answer (None = no answer). Under pytest
        the real bridge is never told unless CRISSA_BARGE_URL names one (a test must not hold a live line)."""
        if self._mic is tell_bridge and os.environ.get("PYTEST_CURRENT_TEST") and not os.environ.get("CRISSA_BARGE_URL"):
            return None
        try:
            return self._mic(body, timeout=timeout)
        except TypeError:
            return self._mic(body)

    def note_level(self, eid: str | None, db: float | None) -> None:
        """b30 12-18 R2: one frame's level of this episode; its loudest so far is the gate's level evidence."""
        if eid is None or db is None:
            return
        with self._cv:
            self._peak[eid] = max(float(db), self._peak.get(eid, -200.0))
            while len(self._peak) > 32:
                self._peak.pop(next(iter(self._peak)))

    def peak_db(self, eid: str | None) -> float | None:
        """b30 12-22 (own_verdict.py): the loudest frame of this episode so far (dB), or None. Reads only."""
        if eid is None:
            return None
        with self._cv:
            return self._peak.get(eid)

    def gate_db(self, eid: str | None, first_db: float | None) -> float | None:
        """The level the first-frame notice carries: the episode's peak with the level evidence ON, else the first frame's."""
        if gate_level_mode() == "on" and eid is not None and eid in self._peak:
            return self._peak[eid]
        return first_db

    def gate_start(self, eid: str | None, onset_ts: float | None, send: Callable[[], None],
                   floor_db: float | None = None) -> bool:
        """b30 12-18 (the hold's look gate ON): this episode's first speech frame over her line. Nothing is told now; `send`
        (the ear's first-frame notice to the bridge) runs only when a look within HOLD_GATE_S hears words not hers."""
        if eid is None:
            return False
        with self._cv:
            self._gate[eid] = {"onset": float(onset_ts) if onset_ts else time.time(), "looks": 0, "done": False,
                               "send": send, "floor": floor_db}
            while len(self._gate) > 16:
                self._gate.pop(next(iter(self._gate)))
        record({"event": "hold_gate_wait", "id": eid, "gate_s": HOLD_GATE_S, "mode": "on"})
        return True

    def gate_open(self, eid: str | None) -> bool:
        """b30 12-18: is this episode's hold still waiting for its gate (gate ON)?"""
        g = self._gate.get(eid) if eid else None
        return bool(g and not g["done"])

    def _gate_decide(self, eid: str, decided: str, why: str, since: float | None, text: str = "") -> None:
        """b30 12-18 (gate ON): once per episode. "hold" sends the first-frame notice now (the bridge holds her by its own
        rules); "keep" sends nothing (her line never stopped); "cut" = the look cut her by itself (her name, a stop word)."""
        with self._cv:
            g = self._gate.get(eid)
            if not g or g["done"]:
                return
            g["done"] = True
            send = g.get("send")
            looks = g["looks"]
            floor = g.get("floor")
            peak = self._peak.get(eid)
        lv: dict = {}
        lmode = gate_level_mode()
        if decided == "hold" and lmode != "off":     # b30 12-18 R2: the level over the learned floor, as evidence
            over = None if (peak is None or floor is None) else round(float(peak) - float(floor), 1)
            lv = {"level_mode": lmode, "peak_db": None if peak is None else round(float(peak), 1),
                  "floor_db": None if floor is None else round(float(floor), 1), "over_floor_db": over}
            if over is not None:
                lv["level_would"] = "keep" if over < GATE_LEVEL_MARGIN_DB else "hold"
                if lmode == "on" and over < GATE_LEVEL_MARGIN_DB:
                    decided, why = "keep", "level %.1f dB over the floor, under %.0f: words alone do not hold" % (
                        over, GATE_LEVEL_MARGIN_DB)
        record({"event": "hold_gate", "id": eid, "decided": decided, "why": why, "looks": looks,
                "since_onset_s": None if since is None else round(since, 2), "text": text[:80], "mode": "on", **lv})
        if decided == "hold" and send is not None:
            try:
                send()
            except Exception:  # noqa: BLE001 - a notice never takes the ear down
                pass

    def shadowing(self, eid: str | None) -> bool:
        """b30 12-17 (the hold's look gate, report): is this held episode still being looked at for the report?"""
        s = self._shadow.get(eid) if eid else None
        return bool(s and not s["done"] and eid == self._eid)

    def _gate_row(self, eid: str, would: str, why: str, since: float | None, text: str = "") -> None:
        s = self._shadow.get(eid)
        if not s or s["done"]:
            return
        s["done"] = True
        record({"event": "hold_gate", "id": eid, "would": would, "why": why, "looks": s["looks"],
                "since_onset_s": None if since is None else round(since, 2), "text": text[:80], "mode": "report"})

    def hold(self, eid: str | None, why: str = "mic_hold", onset_ts: float | None = None) -> bool:
        """Build 30 (mic_hold.py): the bridge held her line on this episode's first speech frame. The episode is from
        now on the one that cut her (no more looks; no on-air cap or hangover; its decode carries barge_id; its end is
        told once). An episode that already went idle is told now that no turn comes (she goes on). True when taken."""
        if eid is None:
            return False
        with self._cv:
            if eid in self._fired:
                return False
            self._fired.append(eid)
            self._cut_why[eid] = str(why)
            while len(self._cut_why) > 16:
                self._cut_why.pop(next(iter(self._cut_why)))
            self.stats["holds"] = int(self.stats.get("holds") or 0) + 1
            tell = self._ended.get(eid) == "idle" and eid not in self._told
            if tell:
                self._told.append(eid)
        record({"event": "mic_hold", "id": eid, "why": why})
        if hold_gate_mode() == "report":
            with self._cv:
                self._shadow[eid] = {"onset": float(onset_ts) if onset_ts else time.time(), "looks": 0, "done": False}
                while len(self._shadow) > 16:
                    self._shadow.pop(next(iter(self._shadow)))
        if tell:
            self.tell_end(eid, {}, why="no_utterance")
        return True

    def mark_decoding(self, eid: str | None) -> None:
        """The decode of this episode's utterance has reached its fired() check: a hold told after this can no longer make the
        decode carry barge_id (see tag)."""
        if eid is not None:
            with self._cv:
                self._decoding.append(eid)

    def tag(self, eid: str | None, why: str = "wind_down", onset_ts: float | None = None) -> dict:
        """b30 12-22 (the wind-down's tell): the BRIDGE paused her line for a voice that was already going and names its
        episode. From now on it is the one that cut her, exactly as hold() makes it for a first-frame notice (no more looks, the
        decode carries barge_id, one end is told; an episode that already went idle is told \"no utterance\" at once).
        {ok, how}: how = fired already | idle (end told now) | live (its decode will carry barge_id).
        ok False = nothing was done and the bridge must let her line go on: unknown (no such episode here), decode_passed
        (its utterance is already past the check that adds barge_id, so no end would ever come)."""
        if not eid:
            return {"ok": False, "how": "unknown", "why": "no id"}
        with self._cv:
            known = eid == self._eid or eid in self._ended or eid in self._fired
            if not known:
                return {"ok": False, "how": "unknown", "why": "no such episode"}
            if eid in self._fired:
                return {"ok": True, "how": "fired already"}
            if eid in self._decoding:
                return {"ok": False, "how": "decode_passed", "why": "its decode went by before the tell"}
            idle = self._ended.get(eid) == "idle"
        self.hold(eid, why, onset_ts=onset_ts)
        return {"ok": True, "how": "idle" if idle else "live"}

    def wants(self, eid: str | None) -> bool:
        """Still looking in this episode (the one being heard, not cut, not refused by the bridge)."""
        return eid is not None and eid == self._eid and (eid not in self._fired and eid not in self._refused
                                                          or self.shadowing(eid))

    def offer(self, eid: str, wav: np.ndarray, sr: int, t0: float, t1: float, onset_ts: float | None = None) -> bool:
        """The newest window of the episode; replaces one not yet looked at."""
        with self._cv:
            if not self.wants(eid):
                return False
            self._slot = (eid, wav, int(sr), float(t0), float(t1), onset_ts, time.time())
            self._cv.notify_all()
            return True

    def hers_through(self, eid: str | None, speech_end: float | None) -> bool:
        """Did this episode's looks cover all its speech, without a gap, up to `speech_end`, and find only her words
        (no word of anyone's, not even a weak one, no failed look, no cut, no refusal)? Then the whole utterance is her
        own line heard back and need not be decoded (ear_loop: SKIP_ECHO)."""
        if eid is None or eid in self._fired or eid in self._refused:
            return False
        c = self._cover.get(eid)
        if not c or not c["looks"] or c["gap"] or c["someone"]:
            return False
        return speech_end is None or c["until"] >= float(speech_end) - 0.05

    def hers_only(self, eid: str | None) -> bool:
        """Build 30 (mic_hold.py): did this episode's looks (one or more) find only her words: no word of anyone's, no
        failed look, never a cut, a hold or a refusal? Its frames are then her residue after the canceller."""
        if eid is None or eid in self._fired or eid in self._refused:
            return False
        c = self._cover.get(eid)
        return bool(c and c["looks"] and not c["someone"])

    def someone_heard(self, eid: str | None) -> bool:
        """(b30 learned first) did a look of this episode hear a word that was not hers, or did it cut or hold her line?
        Its frames are then not her echo."""
        if eid is None:
            return False
        if eid in self._fired:
            return True
        c = self._cover.get(eid)
        return bool(c and c.get("someone"))

    def turn_facts(self, eid: str | None) -> dict:
        """b30 12-18 (turn_facts_on): what this episode's looks knew: its onset, where someone was first heard, whether it
        cut her, and each look's words with its window. Empty when the episode is unknown."""
        if not eid:
            return {}
        with self._cv:
            c = dict(self._cover.get(eid) or {})
            g = self._gate.get(eid) or self._shadow.get(eid) or {}
        out = {"episode": eid, "looks": list(c.get("seen") or []), "heard_from": c.get("heard_from"),
               "fired": eid in self._fired}
        if g.get("onset"):
            out["onset_ts"] = round(float(g["onset"]), 3)
        return out

    def heard_from(self, eid: str | None) -> float | None:
        """The start of the first window of this episode in which a look heard a word that was not hers."""
        c = self._cover.get(eid) if eid else None
        return c.get("heard_from") if c else None

    def holds_cap(self, eid: str | None, utter_s: float, on_air_max_s: float) -> bool:
        """Should the on-air cap wait for this stretch (utter_s long)? A look still deciding (CAP_HOLD_S), or the last
        look heard a word of someone's that is waiting for its confirming look (SOMEONE_HOLD_S). When the looks are back
        to her words alone the cap applies again, so a turn the looks never cut reaches the whole decode (and the
        turn-level cut) as soon as before (measured: held to 8 s, "Hang on, is that right?" reached the bridge 11.6 s
        after its first word)."""
        if eid is None or eid in self._fired or eid in self._refused:
            return False
        last = self._prev.get(eid)
        if last is not None and last[0] >= 1 and utter_s < on_air_max_s + SOMEONE_HOLD_S:
            return True
        return utter_s < on_air_max_s + CAP_HOLD_S and self.pending(eid)

    def pending(self, eid: str | None) -> bool:
        """A look of this episode is running or waiting (its answer may still cut her)."""
        if eid is None or eid in self._fired or eid in self._refused:
            return False
        with self._cv:
            return self._busy == eid or (self._slot is not None and self._slot[0] == eid)

    def settle(self, eid: str | None, timeout: float = LOOK_TIMEOUT_S + TELL_TIMEOUT_S) -> None:
        """Wait until no look of this episode is waiting or running (the decode reads fired() after this)."""
        if eid is None or eid in self._shadow:     # b30 12-17: a held episode is decided; its report looks never delay a turn
            return
        end = time.time() + timeout
        with self._cv:
            while (self._busy == eid or (self._slot is not None and self._slot[0] == eid)) and time.time() < end:
                self._cv.wait(0.02)

    def idle(self, timeout: float = 5.0) -> bool:
        """For tests and the measurement: True once no look is running or waiting."""
        end = time.time() + timeout
        with self._cv:
            while (self._slot is not None or self._busy) and time.time() < end:
                self._cv.wait(0.02)
            return self._slot is None and not self._busy

    def tell_end(self, eid: str, turn: dict, *, why: str = "") -> None:
        """The bridge hears how the utterance that cut her ended: with words (its turn is on the ring with barge_id), or
        with none (her echo, a noise: she goes on by herself)."""
        text = str((turn or {}).get("text") or "").strip()
        body = {"id": eid, "phase": "end", "turn": bool(text), "why": why or str((turn or {}).get("reason") or ""),
                "cut_why": self._cut_why.get(eid, "")}
        record({"event": "end", **body, "text": text[:120]})
        threading.Thread(target=self._tell, args=(body,), name="ear-barge-end", daemon=True).start()

    def _run(self) -> None:
        while True:
            with self._cv:
                while self._slot is None:
                    self._cv.wait()
                eid, wav, sr, t0, t1, onset_ts, offered = self._slot
                self._slot = None
                self._busy = eid
            try:
                self._one(eid, wav, sr, t0, t1, onset_ts, offered)
            except Exception as e:  # noqa: BLE001 - a look never takes the ear down
                record({"event": "look_error", "id": eid, "error": "%s: %s" % (type(e).__name__, str(e)[:160])})
            finally:
                with self._cv:
                    self._busy = None
                    self._cv.notify_all()

    def _name_mention(self, eid, v: dict, text: str, t0: float) -> dict:
        """CRISSA_BARGE_NAME_MENTION on a look's verdict (the block above name_mention_mode)."""
        if v.get("why") != "named" or int(v.get("strength") or 0) < 2 or v.get("by") == "sentence":
            return v
        mode = name_mention_mode()
        if mode == "off":
            return v
        c = self._cover.get(eid)
        slid = c is not None and float(t0) > float(c["from"]) + 0.05
        kind = None
        if v.get("place") == "last" and not name_after_a_break(text):
            kind = "hold"
            self._mention[eid] = True
            while len(self._mention) > 16:
                self._mention.pop(next(iter(self._mention)))
        elif v.get("place") == "first" and slid and self._mention.get(eid):
            kind = "same"
        elif v.get("place") == "first" and name_first_about(text, her_names(barge_settings())):
            kind = "hold"                                  # his subject / object rule: 'Chris called me', 'Crissa is reading'
            self._mention[eid] = True
        if kind is None:
            return v
        if mode == "on":
            return {**v, "strength": 1 if kind == "hold" else 0, "why": "name_mention" if kind == "hold" else "same_mention",
                    "name_mention": kind}
        return {**v, "name_mention": "would=" + kind}

    def _shadow_look(self, eid, wav, sr, t0, t1) -> None:
        """b30 12-17 (the hold's look gate, report): one look of a held episode; a row, never a cut."""
        s = self._shadow[eid]
        pcm = (np.clip(np.asarray(wav, dtype=np.float32), -1.0, 1.0) * 32767.0).astype("<i2").tobytes()
        got = self._look(pcm, sr) or {}
        self.stats["looks"] += 1
        text = str(got.get("text") or "")
        v = self._judge(text, t0, t1)
        s["looks"] += 1
        since = float(t1) - float(s["onset"])
        record({"event": "hold_gate_look", "id": eid, "text": text[:120], "why": v.get("why"),
                "strength": int(v.get("strength", 0) or 0), "since_onset_s": round(since, 2), "look_ms": got.get("ms")})
        if got.get("error"):
            return
        if gate_heard(v, text):
            self._gate_row(eid, "cut", str(v.get("why") or "words"), since, text)
        elif since >= HOLD_GATE_S:
            self._gate_row(eid, "keep", "no words in %.1f s" % HOLD_GATE_S, since)

    def _one(self, eid, wav, sr, t0, t1, onset_ts, offered) -> None:
        if eid in self._shadow and not self._shadow[eid]["done"]:
            self._shadow_look(eid, wav, sr, t0, t1)
            return
        if eid in self._fired or eid in self._refused:
            return
        pcm = (np.clip(np.asarray(wav, dtype=np.float32), -1.0, 1.0) * 32767.0).astype("<i2").tobytes()
        got = self._look(pcm, sr) or {}
        self.stats["looks"] += 1
        self.stats["look_ms_last"] = got.get("ms")
        text = str(got.get("text") or "")
        self._last_text[eid] = text[:80]
        while len(self._last_text) > 32:
            self._last_text.pop(next(iter(self._last_text)))
        v = self._judge(text, t0, t1)
        v = self._name_mention(eid, v, text, t0)
        strength = int(v.get("strength", 2 if v.get("cut") else 0))
        self._last_verdict[eid] = {"text": text[:80], "why": str(v.get("why") or ""), "strength": strength,
                                   "alien": int(v.get("alien") or 0)}
        while len(self._last_verdict) > 32:
            self._last_verdict.pop(next(iter(self._last_verdict)))
        own = frozenset(v.get("own") or ())
        n_words = len(v.get("words") or ())
        prev = self._prev.get(eid)
        self._prev = {eid: (strength, t1, own, n_words)}
        with self._cv:
            c = self._cover.setdefault(eid, {"from": t0, "until": t0, "gap": False, "someone": False, "looks": 0,
                                             "heard_from": None})
            c["gap"] = c["gap"] or t0 > c["until"] + 0.05
            c["until"] = max(c["until"], t1)
            heard = strength >= 1 or int(v.get("alien") or 0) > 0
            c["someone"] = c["someone"] or heard or bool(got.get("error"))
            if heard and c["heard_from"] is None:
                c["heard_from"] = t0
            c["looks"] += 1
            seen = c.setdefault("seen", [])
            if len(seen) < 8:          # b30 12-18 (turn_facts_on): each look's words, for the turn's own record
                seen.append({"t0": round(float(t0), 3), "t1": round(float(t1), 3), "text": text[:80],
                             "why": v.get("why"), "strength": strength})
            while len(self._cover) > 16:
                self._cover.pop(next(iter(self._cover)))
        # one word of someone's cuts only when the look before it (CONFIRM_S) was someone's too and this one has more to
        # it (a word that one did not have, or more words): a person goes on talking, a bend of her echo decoded twice
        # says the same thing
        # round 18: a "prefix" (the first word of "hold on", a greeting) only holds the on-air cap; never a cut by itself
        cut = strength >= 2 or (strength == 1 and v.get("why") not in ("prefix", "name_mention") and prev is not None and prev[0] >= 1
                                and t1 - prev[1] <= CONFIRM_S + 1e-6 and (bool(own - prev[2]) or n_words > prev[3]))
        self.stats["last"] = {"text": text[:80], "strength": strength, "cut": cut, "why": v.get("why")}
        g = self._gate.get(eid)
        if g and not g["done"] and not got.get("error"):
            g["looks"] += 1
            since = float(t1) - float(g["onset"])
            if cut:
                self._gate_decide(eid, "cut", str(v.get("why") or "words"), since, text)
            elif gate_heard(v, text):
                self._gate_decide(eid, "hold", str(v.get("why") or "words"), since, text)
            elif since >= HOLD_GATE_S:
                self._gate_decide(eid, "keep", "no words in %.1f s" % HOLD_GATE_S, since)
        if not cut and log_looks_on():          # fault (b) 12-05: a look that did not cut is on record too
            record({"event": "look", "id": eid, "text": text[:120], "strength": strength, "why": v.get("why"),
                    "look_ms": got.get("ms"), "window_s": round(t1 - t0, 2),
                    **({"name_by_sentence": "would=" + str(v["name_by_sentence"])} if v.get("name_by_sentence") else {}),
                    **({"name_mention": v["name_mention"]} if v.get("name_mention") else {})})
        if not cut or eid in self._fired or eid in self._refused:
            return
        heard_at = time.time()
        ans = self._tell({"id": eid, "phase": "cut", "text": text[:200], "words": list(v.get("own") or [])[:12],
                          "why": v.get("why") if strength >= 2 else "one_word_twice", "t0": round(t0, 3), "t1": round(t1, 3),
                          "onset_ts": round(onset_ts, 3) if onset_ts else None, "look_ms": got.get("ms"),
                          "offered_at": round(offered, 3), "heard_at": round(heard_at, 3)})
        cut = bool(ans and ans.get("cut"))
        tell = False
        with self._cv:
            if cut:
                self._fired.append(eid)
                self._cut_why[eid] = str(v.get("why") or "")
                while len(self._cut_why) > 16:
                    self._cut_why.pop(next(iter(self._cut_why)))
                self.stats["cuts"] += 1
                tell = self._ended.get(eid) == "idle" and eid not in self._told
                if tell:
                    self._told.append(eid)
            else:
                self._refused.append(eid)          # out of the bridge's scope, or no bridge: no more looks this time
                self.stats["refused"] += 1
        record({"event": "cut" if cut else "not_cut", "id": eid, "text": text[:120], "why": v.get("why"),
                **({"name_mention": v["name_mention"]} if v.get("name_mention") else {}),
                "bridge": (ans or {}).get("why") if ans is not None else "no answer", "look_ms": got.get("ms"),
                "window_s": round(t1 - t0, 2), "since_onset_s": round(heard_at - onset_ts, 3) if onset_ts else None})
        if tell:
            self.tell_end(eid, {}, why="no_utterance")


def window(frames, start_seq: int, frame_s: float) -> tuple[np.ndarray, float, float]:
    """The newest audio of an episode from `frames` [(seq, end_ts, wav), ...]: the frames from `start_seq` on, the newest
    WINDOW_S of them; (wav, t0, t1). By frame number, not by clock, so a late frame never pulls older ones in."""
    keep = [(e, w) for q, e, w in frames if q >= start_seq]
    if not keep:
        return np.zeros(0, dtype=np.float32), 0.0, 0.0
    n = max(1, int(round(WINDOW_S / max(frame_s, 0.05))))
    keep = keep[-n:]
    wav = np.concatenate([np.asarray(w, dtype=np.float32) for _, w in keep])
    return wav, keep[0][0] - frame_s, keep[-1][0]
