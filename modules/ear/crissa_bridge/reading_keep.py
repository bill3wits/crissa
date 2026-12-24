"""A READING GOES ON UNDER A REMARK (b30 12-17, his 12:1x: 'I said "oh it is just crissa reading the book" and it interrupted
her'; his design 12-15: words over her are logged, judged 'to me?', tagged onto her reply; only a long talk-over pauses her).

While a READING is on the air (crissa_bridge.held_act.reading_now: a long answer read piece by piece, an ask to read, a go-on),
words said over it stop or pause it ONLY when they are
  (a) a stop word or a command to stop or hold: 'stop', 'wait', 'hold on', 'pause', 'that's enough', 'one second', ...
  (b) her name used to call her: the bridge's own name rules (wake_match / barge_match: a greeting before it, first, last, or
      per sentence), given by the caller as `named`;
  (c) a question or a request clearly to her: a question that says 'you' or opens with a question word ('what time is it?',
      'did you see that?'), an ask to do something ('read the next one', 'can you go slower', 'you can pull it down');
  (d) a correction of what she reads ('that's not what I asked for', 'wrong chapter': the model's PAUSE in other words).
A remark, a comment, a bare 'yes' / 'yeah' / 'okay' keeps the reading going: the bridge logs it (event reading_kept) and the
road it came by takes it after the reading, as it takes any words over her line (over_line: CONTINUE, queued behind her
line; heard_over: held_over's wait, riding her next turn or alone once she is done).
Both roads ask this module: the over-line model's STOP / PAUSE, and heard_over's act at the next sentence end.

EAR_BRIDGE_READING_KEEPS: 1 (the default, his 12-17 test) | report (today's verdict, a reading_kept row says it would) |
0 (today, no row). Standard library only.
"""
from __future__ import annotations

import os
import re

ENV = "EAR_BRIDGE_READING_KEEPS"

# (a) anywhere in what he said: a command to stop or hold ('no' and 'enough' alone are not: 'no idea', 'fair enough')
_COMMAND = re.compile(
    r"\b(?:stop(?:\s+(?:talking|reading|there|it))?|wait|hold\s+on|hang\s+on|hold\s+up|pause|cancel|abort|that'?s\s+enough|"
    r"enough\s+(?:now|of\s+that|for\s+now)|be\s+quiet|quiet|hush|shh+|shush|never\s*mind|one\s+(?:second|sec|moment|minute)|"
    r"(?:just\s+)?a\s+(?:second|sec|moment|minute)|let\s+me\s+(?:speak|talk|finish|think)|no,?\s+listen|"
    r"that'?s\s+(?:it|all)|that\s+will\s+do|that'?ll\s+do)\b", re.I)
# a closing with thanks ('That's good. Thank you.', 'All right, thanks'): the end of what she reads; a bare 'that's good' is an ack
_THANKS = re.compile(r"\b(?:thank\s+you|thanks)\b", re.I)
_CLOSING_WORDS = re.compile(r"\b(?:thank\s+you|thanks|that'?s\s+(?:good|great|fine|plenty)|all\s+right|alright|okay|ok|good|great|"
                            r"so|very\s+much|perfect)\b", re.I)
# (d) a correction of what she is reading or said ('that's not what I asked for', 'wrong chapter', 'you skipped a verse')
_CORRECTION = re.compile(r"\bnot\s+what\s+I\s+(?:asked|wanted|meant|said)\b|\bwrong\s+(?:one|book|chapter|page|verse|thing|file)\b|"
                         r"\bthat'?s\s+not\s+(?:it|right)\b|"
                         r"^(?:you|you'?ve|you\s+have)\s+(?:said|told|keep|kept|lost|didn'?t|did\s+not|missed|skipped|forgot|answered|"
                         r"misread|got\s+it\s+wrong|are\s+wrong|'?re\s+wrong|read\s+the\s+wrong)\b", re.I)
# a bare call over her: a greeting and at most two more words
_CALL = re.compile(r"^\W*(?:hello|hi|hey|excuse\s+me|yo)\b", re.I)
# a go-on ('continue', 'keep going', 'go on', 'go ahead'): the reading already goes on
_GO_ON = re.compile(r"^(?:please\s+)?(?:continue|keep\s+(?:going|reading)|go\s+on|go\s+ahead|carry\s+on)\b", re.I)

# (c) a question word that opens a question, an ask to do something
_QUESTION_FIRST = frozenset("""what why how where when who which whose can could would will should shall do does did is are
was were have has may might what's how's where's who's when's why's isn't aren't wasn't don't doesn't didn't can't won't
couldn't wouldn't shouldn't""".split())
_ASK_FIRST = frozenset("""can could would will please read show put display open skip play find search tell give make write
send start turn print close check save set change switch type copy bring pull repeat explain spell look review fill summarize
summarise compare translate list count calculate add remove draft email go""".split())
_DO_OBJECT = re.compile(r"^do\s+(?:a|an|the|it|that|this|my|some)\b", re.I)
_YOU = re.compile(r"\b(?:you|your|yourself|you're|you've|you'll|you'd)\b", re.I)
_YOU_ASK = re.compile(r"^(?:you|you'?ll)\s+(?:can|could|should|need\s+to|have\s+to|may|must|might\s+want\s+to)\b", re.I)
_FILLER_FIRST = frozenset(("okay", "ok", "so", "and", "but", "oh", "now", "um", "uh", "hey", "alright", "well", "just", "here",
                           "then", "also", "actually", "right", "yeah", "yes", "no"))
_FILLER_LEAD = re.compile(r"^(?:(?:%s)\b[\s,]*)+" % "|".join(sorted(_FILLER_FIRST, key=len, reverse=True)), re.I)


def mode(env: dict | None = None) -> str:
    e = os.environ if env is None else env
    v = str(e.get(ENV, "1")).strip().lower()
    return "off" if v in ("0", "false", "no", "off", "") else "report" if v == "report" else "on"


def _sentences(text: str) -> list[tuple[str, bool]]:
    """(sentence with its lead filler taken off, ends with '?')."""
    out = []
    for m in re.finditer(r"[^.?!…]+[.?!…]*", text):
        raw = m.group(0).strip()
        core = _FILLER_LEAD.sub("", raw.strip(" ,;:-")).strip(" ,;:-")
        if core:
            out.append((core, raw.rstrip().endswith("?")))
    return out


def _first_word(core: str) -> str:
    w = re.findall(r"[a-z']+", core.lower())
    return w[0] if w else ""


def may_stop(text: str, named: bool = False) -> tuple[bool, str]:
    """(True, why) when words said over a reading may stop or pause it: "stop" (a), "name" (b), "question" / "request" (c),
    "correction" (d), "call" (a bare greeting); else (False, "remark")."""
    t = " ".join(str(text or "").split())
    if not t:
        return False, "remark"
    if _COMMAND.search(t):
        return True, "stop"
    if named and (about_mode() == "off" or name_role(t) != "about"):
        return True, "name"
    words = re.findall(r"[a-z']+", t.lower())
    if _CALL.match(t) and len(words) <= 3:
        return True, "call"                    # 'Hello. Hello.', 'Hey, Chrissy.' (a spelling of her name no list has), 'Excuse me'
    if len(words) >= 2 and all(w == "no" for w in words):
        return True, "stop"                    # 'No, no, no.' (a single 'No.' is a remark: 'No. Right.')
    if _THANKS.search(t) and not re.sub(r"[^a-z]+", "", _CLOSING_WORDS.sub(" ", _names().sub(" ", t).lower())):
        return True, "stop"
    for core, asked in _sentences(t):
        if _GO_ON.search(core):
            continue
        if _CORRECTION.search(core) or _CORRECTION.search(t):
            return True, "correction"
        first = _first_word(core)
        if asked and (_YOU.search(core) or first in _QUESTION_FIRST):
            return True, "question"
        if _YOU_ASK.search(core) or _DO_OBJECT.search(core):
            return True, "request"
        if first in _ASK_FIRST and not asked and first not in ("can", "could", "would", "will"):
            return True, "request"
        if first in ("can", "could", "would", "will") and _YOU.search(core):
            return True, "request"
    if re.search(r"\bplease\b", t, re.I) and not _GO_ON.search(_FILLER_LEAD.sub("", t)):
        return True, "request"
    return False, "remark"


# -- HIS NAME RULE (12-17 12:2x, his words: 'This is subject/object. If [about her] then no interrupt. If her name alone, stop. If
# to her not about her then stop'). CRISSA_NAME_ABOUT_HER: 1 (default) = talk ABOUT her never interrupts her | report (a row,
# today's verdict) | 0 = today. Sentence by sentence: the name ALONE (greetings, fillers, a stop word around it) = "alone";
# the name set off by a comma, or first with a call / ask / stop after it, or after a greeting ('Thanks, Crissa', 'Hey
# Crissa'), or in a question that says 'you' = "to_her"; the name as a sentence's subject or object with no comma
# ('it is just Crissa reading the book', 'I told Crissa', 'Crissa reads well') = "about".
ABOUT_ENV = "CRISSA_NAME_ABOUT_HER"
_GREET = re.compile(r"^(?:hey|hi|hello|okay|ok|oh|so|well|yo|thanks|thank\s+you|alright|all\s+right|now|and|but|please|"
                    r"excuse\s+me|sorry|good\s+(?:morning|afternoon|evening|night))$", re.I)


# a greeting that calls whoever is named next ('Okay Crissa that is good', 'Hey Crissa what time is it')
_CALL_GREET = re.compile(r"(?:^|\s)(?:hey|hi|hello|okay|ok|thanks|thank\s+you|excuse\s+me|sorry|yo|morning|evening|afternoon)$", re.I)


def about_mode(env: dict | None = None) -> str:
    e = os.environ if env is None else env
    v = str(e.get(ABOUT_ENV, "1")).strip().lower()
    return "off" if v in ("0", "false", "no", "off", "") else "report" if v == "report" else "on"


def _names_re():
    try:
        from .wake import CRISSA_HEARD, BARGE_EXTRA
        names = list(CRISSA_HEARD) + list(BARGE_EXTRA)
    except Exception:  # noqa: BLE001
        names = ["crissa"]
    return re.compile(r"(?i)\b(?:%s)\b" % "|".join(re.escape(a) for a in sorted(set(names), key=len, reverse=True)))


_NAMES_RE = None


def _names():
    global _NAMES_RE
    if _NAMES_RE is None:
        _NAMES_RE = _names_re()
    return _NAMES_RE


def name_role(text: str) -> str:
    """"alone" | "to_her" | "about" | "" (no name of hers in it)."""
    global _NAMES_RE
    if _NAMES_RE is None:
        _NAMES_RE = _names_re()
    t = " ".join(str(text or "").split())
    roles = []
    for m in re.finditer(r"[^.?!…]+[.?!…]*", t):
        sent = m.group(0).strip()
        hit = _NAMES_RE.search(sent)
        if not hit:
            continue
        before = sent[:hit.start()].rstrip()
        after = sent[hit.end():].strip()
        b_words = re.findall(r"[a-z']+", before.lower())
        a_core = after.strip(" .?!…")
        a_words = re.findall(r"[a-z']+", a_core.lower())
        rest = (before + " " + a_core).strip(" ,;:-")
        if not re.sub(r"[^a-z]+", "", _FILLER_LEAD.sub("", re.sub(r"\b(?:hey|hi|hello|thanks|thank\s+you|please|excuse\s+me)\b",
                                                                    " ", rest, flags=re.I).strip(" ,;:-")).lower()):
            roles.append("alone")
            continue
        if not a_words and _COMMAND.search(rest):
            roles.append("alone")                                  # 'Stop, Crissa.', 'Wait Crissa'
            continue
        comma_before = before.endswith((",", ";", ":", "—", "-"))
        comma_after = after.startswith((",", ";", ":", "—", "-", "!", "?", "."))
        greeted = bool(b_words) and bool(_GREET.match(" ".join(b_words[-2:]))) or (len(b_words) == 1 and bool(_GREET.match(b_words[0])))
        strong = bool(b_words) and bool(_CALL_GREET.search(" ".join(b_words[-2:])))
        if (comma_before and (not a_words or comma_after)) or (not b_words and comma_after) or (greeted and (comma_after or not a_words)) \
                or strong:
            roles.append("to_her")
            continue
        if not b_words and a_words:
            ok, _why = may_stop(a_core, named=False)
            first = _first_word(_FILLER_LEAD.sub("", a_core))
            wh = first in ("what", "why", "how", "where", "when", "who", "which", "what's", "how's", "where's", "who's")
            asked = sent.rstrip().endswith("?") and first in _QUESTION_FIRST
            roles.append("to_her" if ok or wh or asked or (first in _ASK_FIRST and first not in _QUESTION_FIRST) else "about")              # 'Crissa stop' / 'Crissa what time is it' vs 'Crissa reads well'
            continue
        if sent.rstrip().endswith("?") and _YOU.search(sent):
            roles.append("to_her")                                 # 'are you there Crissa?'
            continue
        roles.append("about")
    if not roles:
        return ""
    for r in ("alone", "to_her"):
        if r in roles:
            return r
    return "about"


# -- A BACKCHANNEL OVER HER (12-17 12:2x, his words: 'my small replies get posted but ignored. Usually yeah or i see or the like
# can just be same back or nothing at all maybe a pause then keep going after agree yeah'). 'yeah', 'I see', 'right', 'got it',
# 'mm-hm' said over her line, in a reading or an ordinary answer: posted to the log, never a stop, never her line re-sent,
# never answered; at most the mic hold's short pause while his voice is on, then she goes on. Words after it are judged as any
# ('Yeah, and you can react like...'). CRISSA_BACKCHANNEL_QUIET: 1 (default) | report | 0 = today.
BACKCHANNEL_ENV = "CRISSA_BACKCHANNEL_QUIET"
_BACKCHANNEL = re.compile(
    r"\b(?:i\s+see|got\s+it|gotcha|makes\s+sense|that\s+makes\s+sense|sounds\s+good|uh[\s-]*huh|mm[\s-]*hm+|m+[\s-]*hm+|"
    r"all\s+right|alright|of\s+course|fair\s+enough|i\s+agree|agreed|that'?s\s+(?:right|true|good|great|interesting|nice)|"
    r"i\s+know|ok(?:ay)?|yeah|yes|yep|yup|yea|ya|right|sure|cool|nice|true|exactly|good|great|wow|interesting|really|indeed|"
    r"totally|absolutely|definitely|correct|uh|um|mm+|hmm+|mhm+|huh|ah+|oh+|k|kay|wonderful|lovely|perfect|then|so|and|"
    r"thank\s+you|thanks)\b", re.I)


def backchannel_mode(env: dict | None = None) -> str:
    e = os.environ if env is None else env
    v = str(e.get(BACKCHANNEL_ENV, "1")).strip().lower()
    return "off" if v in ("0", "false", "no", "off", "") else "report" if v == "report" else "on"


def backchannel(text: str) -> bool:
    """Only a listener's reply ('Yeah.', 'I see.', 'Okay, got it.', 'Mm-hm, right.'): nothing else is in it. A thanks
    with nothing more is a closing (may_stop's 'stop'), never a backchannel."""
    t = " ".join(str(text or "").split())
    if not t or _THANKS.search(t):
        return False
    rest = re.sub(r"[^a-z]+", "", _BACKCHANNEL.sub(" ", t.lower()))
    return not rest and bool(re.search(r"[a-z]", t.lower()))
