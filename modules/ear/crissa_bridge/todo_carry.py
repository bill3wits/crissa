"""HIS WHOLE ASK AFTER A TOOL (2026-11-27, crissa-84's Opus builder; his words: "she really should rememebr a compound
request immediately after her tool call. Can we add instinct to review prior turn at least for to do list?").

Live, 16:11:30: "Hey, can you read for me from Genesis one and put it on the screen when you do?" She put Genesis 1 on the
screen and said "Genesis one is up on the right side of your screen now." - she never read. Why: the display tool's
result is handed back to her brain with display_call.SHOWN_NOTE ("say one short sentence about it ... and do not read it
aloud", round 27, 2026-10-16), and that note was added whatever he asked; only the token cap beside it (short_after)
looked at his words. His own ask to read was overruled by the bridge's note. (The turn also missed READ_ASK_NOTE: "read
for me from" is not in READ_ALOUD_ASK.)

Three switches, each default OFF (unset = today byte for byte):

  EAR_BRIDGE_SHOWN_READ_ASKED=1  the plain fix: when his turn asked her to read (asked_to_read), the shown result carries
                                 SHOWN_READ_NOTE (read it aloud now, from its first line, word for word as shown) instead
                                 of SHOWN_NOTE, and the answer after it gets the reading budget, not the 70-token cap.
  EAR_BRIDGE_AFTER_TOOL_TODO=1   the instinct, any tool: the ask after each tool round carries AFTER_TOOL_NOTE on its
                                 system message (not in the tool result) - his whole ask again, do every part not yet
                                 done in this same answer, never say the list.
  EAR_BRIDGE_CARRY_TODO=1        the next turn: after a turn in which a tool ran, the next owner turn (once, within
                                 EAR_BRIDGE_CARRY_TODO_S, default 300 s) carries what he asked, what she did and said, so
                                 "can you start reading from it?" or "and the other thing?" lands (a turn with no tool
                                 ends the carry). When that turn asks to
                                 read, the text she showed rides along (up to CARRY_TEXT_CHARS).

The notes are instructions to her brain, never words for her voice: each one says not to say the list aloud.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time

AFTER_ENV = "EAR_BRIDGE_AFTER_TOOL_TODO"
CARRY_ENV = "EAR_BRIDGE_CARRY_TODO"
SHOWN_READ_ENV = "EAR_BRIDGE_SHOWN_READ_ASKED"
CARRY_TEXT_CHARS = 4000
ASKED_CHARS = 400


def _on(name: str) -> bool:
    return str(os.environ.get(name, "0")).strip().lower() in ("1", "true", "yes", "on")


def after_on() -> bool:
    return _on(AFTER_ENV)


def carry_on() -> bool:
    return _on(CARRY_ENV)


def shown_read_on() -> bool:
    return _on(SHOWN_READ_ENV)


# THE SHOWN TEXT RIDES ONLY ON AN ASK TO READ (b30 12-17: 12:14:30 'I was just reading the book.' carried 4,717 characters,
# the Genesis text she had shown, because any turn with 'read' / 'reading' / 'chapter' / 'page' in it counted as a reading).
# EAR_BRIDGE_CARRY_TEXT_ASKED: 1 (default) = the whole text (CARRY_TEXT_CHARS) rides only when his turn asks her to read
# (asked_to_read, the bridge's READ_ALOUD_ASK) or goes on with a reading; any other reading-shaped turn ('what was that you were
# reading?', 'the paragraph you just had up', a garbled 'read for?') gets its first MENTION_TEXT_CHARS; 0 = today (the whole
# text for any reading-shaped turn). The note without the text is ~700 characters.
TEXT_ASKED_ENV = "EAR_BRIDGE_CARRY_TEXT_ASKED"
MENTION_TEXT_CHARS = 800


def text_asked_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(TEXT_ASKED_ENV, "1")).strip().lower() not in ("0", "false", "no", "off", "")


def carry_s() -> float:
    try:
        return float(os.environ.get("EAR_BRIDGE_CARRY_TODO_S", "300") or 300)
    except ValueError:
        return 300.0


# An ask to read ALOUD, the forms the bridge's READ_ALOUD_ASK does not hold ("read for me from Genesis one", "read it to
# me", "show it and read it", "read that out loud"). "Did you read it?" is a question, not an ask.
READ_IT_ASK = re.compile(
    r"\b(?:read|recite)\b(?:\s+(?:it|that|this|them))?\s+(?:for|to)\s+(?:me|us)\b"
    r"|\b(?:read|recite)\b[^.?!]{0,40}\b(?:aloud|out loud)\b"
    r"|\b(?:read|recite)\s+(?:(?:it|that|this)\s+)?(?:for\s+(?:me|us)\s+)?from\b"
    r"|\b(?:start|begin|keep|go on)\s+reading\b"
    r"|\bread\s+(?:it|that|this|them)\b", re.I)
_READ_QUESTION = re.compile(r"\b(?:did|have|has|had)\s+(?:you|she|he|i|we)\s+(?:\w+\s+)?read\b", re.I)


def asked_to_read(text: str, also=None) -> bool:
    """Did his turn ask her to read something aloud? READ_IT_ASK, or the bridge's own READ_ALOUD_ASK (`also`)."""
    t = str(text or "")
    if not t.strip():
        return False
    if also is not None:
        try:
            if also(t):
                return True
        except Exception:  # noqa: BLE001
            pass
    if _READ_QUESTION.search(t) and not re.search(r"\b(?:aloud|out loud|to me|for me)\b", t, re.I):
        return False
    return bool(READ_IT_ASK.search(t))


SHOWN_READ_NOTE = (" - The User can see it on the screen now, and they asked you to read it aloud: read it aloud now, "
                   "from its first line, word for word as you showed it. Begin with its own first words: no announcement.")


# ---- her reading from the SHOWN text (2026-11-28, crissa-77; share DESIGN-20261128-read-from-the-shown-text.md) ----
# His question: "when she is reading something she doesn't log it. Does she need to in order to say it?" On his Wall 11-28
# 10:14 she fetched Genesis 1, wrote it into the display call, then wrote it AGAIN as her reply, and that second copy is
# what she spoke: her brain wrote on the card for the whole reading (the 1.0.22 gate's failing case: brain + voice job).
# Two switches, each default OFF (unset = today byte for byte):
#   EAR_BRIDGE_READ_FROM_SHOWN=1    when a page went up and he asked her to read it, the bridge reads the shown text itself
#                                   (the display call's own `text`, cleaned for speech) and asks her brain nothing more;
#                                   her lead-in is said first.
#   EAR_BRIDGE_INTRO_BEFORE_READ=1  today's path, the fallback: a reading turn's lead-in is never lost to the words her
#                                   first ask wrote before its tool call when those words are all self-talk (the pinned
#                                   cause: they took the lead-in's place as the head, then the reading filter dropped them).
READ_FROM_SHOWN_ENV = "EAR_BRIDGE_READ_FROM_SHOWN"
INTRO_BEFORE_READ_ENV = "EAR_BRIDGE_INTRO_BEFORE_READ"
VERSE_NUMBERS_ENV = "EAR_BRIDGE_READ_VERSE_NUMBERS"


def read_from_shown_on() -> bool:
    return _on(READ_FROM_SHOWN_ENV)


def intro_before_read_on() -> bool:
    return _on(INTRO_BEFORE_READ_ENV)


# A turn that names a PART of the text ("verses 3 to 10", "the part about the light", "the second paragraph"): v1 leaves
# it to her brain (it picks the passage); only a whole shown text is read by the bridge.
RANGE_ASK = re.compile(
    r"\b(?:verses?|lines?|paragraphs?|stanzas?|part|parts|section|sections|passage about|bit about|first|second|third|last)\b"
    r"|\b\d+\s*(?:-|to|through|thru)\s*\d+\b|:\s*\d+", re.I)


# HIS WORDS, NOT THE NOTES GLUED AFTER THEM (EAR_BRIDGE_READ_HIS_WORDS, default 1, 2026-12-19; live 11:04:48: "read for me now from
# the Iliad, chapter one, not the table of contents" -> the page was up, nothing was read). The bridge rides notes at the end of the
# User's message for her brain (own_tools.spoken_turn_note "[Bridge note: ...]", job_facts.turn_wrap "[Record kept by the bridge ...");
# RANGE_ASK found "first" / "second" in the length note, read it as a named part, and left the reading "to her brain". A rule that
# judges what he asked reads his words only: everything from the first marker on is cut. Her brain still gets the whole message.
NOTE_MARKERS = ("[Bridge note:", "[Record kept by the bridge")
HIS_WORDS_ENV = "EAR_BRIDGE_READ_HIS_WORDS"


def his_words_on(env=None) -> bool:
    env = os.environ if env is None else env
    return str(env.get(HIS_WORDS_ENV, "1")).strip().lower() not in ("0", "false", "no", "off", "")


def his_words(text) -> str:
    """The User's own words of a message: the bridge's glued notes (from the first NOTE_MARKERS mark on) are cut. Off = text as is."""
    t = str(text or "")
    if not his_words_on():
        return t
    cut = [i for i in (t.find(m) for m in NOTE_MARKERS) if i >= 0]
    return t[:min(cut)].rstrip() if cut else t


def asks_for_a_part(text: str) -> bool:
    """Does his turn name a part of the text to read? Then her brain picks it (today's path)."""
    return bool(RANGE_ASK.search(str(text or "")))


_LEAD_NUMBER = re.compile(r"^[ \t]*\d{1,3}[:.]?[ \t]+(?=\S)", re.M)
_INLINE_NUMBER = re.compile(r"(?<=[.!?;:,\"'\u201d\u2019)])(\s+)\d{1,3}\s+(?=[A-Z\"'\u201c\u2018(])")


def shown_text(ran: list[dict]) -> tuple[str, str]:
    """(title, text) of the last document a display call of this round put up (its result says shown); ("", "") if none.
    A web_read show=true call (EAR_BRIDGE_WEB_READ_SHOW, display_call._web_read_show) is one: its shown_doc."""
    for c in reversed(ran or []):
        doc = c.get("shown_doc")
        if isinstance(doc, dict) and str(doc.get("text") or "").strip():
            return str(doc.get("title") or "").strip(), str(doc["text"])
        if c.get("name") != "display" or not str(c.get("result") or "").startswith("shown"):
            continue
        try:
            a = json.loads(c.get("args") or "{}")
        except ValueError:
            continue
        if not isinstance(a, dict) or str(a.get("what") or "document") != "document":
            continue
        text = str(a.get("text") or "")
        if text.strip():
            return str(a.get("title") or "").strip(), text
    return "", ""


def text_for_voice(text: str, title: str = "", *, numbers: bool | None = None) -> tuple[str, int]:
    """The shown text as she says it: a first line that is only the title dropped; verse numbers dropped (at a line's
    start, or after a sentence end on a run-in page) unless EAR_BRIDGE_READ_VERSE_NUMBERS=1; lines joined, paragraph
    breaks kept. Nothing else is rewritten. Returns (text, numbers dropped)."""
    keep_numbers = _on(VERSE_NUMBERS_ENV) if numbers is None else bool(numbers)
    lines = str(text or "").replace("\r\n", "\n").split("\n")
    while lines and not lines[0].strip():
        lines.pop(0)
    if lines and title and lines[0].strip().rstrip(":.").lower() == title.strip().rstrip(":.").lower():
        lines.pop(0)
    body = "\n".join(lines)
    dropped = 0
    if not keep_numbers:
        body, n1 = _LEAD_NUMBER.subn("", body)
        body, n2 = _INLINE_NUMBER.subn(lambda m: m.group(1), body)
        dropped = n1 + n2
    paras = [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n\s*\n", body)]
    return "\n\n".join(p for p in paras if p), dropped


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z']+", str(text or "").lower())


def already_read(said: str, ran: list[dict], window: int = 8, need: int = 3) -> bool:
    """Has she already said the text she just showed, this turn, before the tool? (Live trial 2026-11-27: "Read me
    Psalm 23 and then put it up on the screen" - she read it, showed it, and with the read note read it all again, 3 of
    3.) True when at least `need` runs of `window` words of what she said are in a shown document's text."""
    w = _words(said)
    if len(w) < window * need:
        return False
    shown = []
    for c in ran or []:
        if isinstance(c.get("shown_doc"), dict):
            shown += [" ".join(_words(c["shown_doc"].get("text") or ""))]
            continue
        if c.get("name") != "display" or not str(c.get("result") or "").startswith("shown"):
            continue
        try:
            a = json.loads(c.get("args") or "{}")
        except (TypeError, ValueError):
            a = {}
        shown += [" ".join(_words((a or {}).get("text") if isinstance(a, dict) else ""))]
    body = " ".join(shown)
    if not body:
        return False
    hits = sum(1 for i in range(0, len(w) - window + 1, window) if " ".join(w[i:i + window]) in body)
    return hits >= need


def _quote(text: str, n: int = ASKED_CHARS) -> str:
    t = " ".join(str(text or "").split())
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0] + " ..."


def after_tool_note(asked: str, *, tools_left: bool = False, read_done: bool = False) -> str:
    """The instinct after a tool: his whole ask again; every part not yet done, in this answer, never said as a list.
    read_done (already_read): she has read the shown text aloud already this turn - it is not read again."""
    q = _quote(asked)
    if not q:
        return ""
    tool = (" If a part still needs a tool, call it now." if tools_left else "")
    read = (" You have already read it aloud: do not read it again." if read_done else
            " If they asked you to read aloud what you just showed, read it now from its first line, word for word as "
            "you showed it.")
    return (" (A tool just ran. Before you answer: look again at everything they asked: \"%s\". Do every part of it that is not done "
            "yet in this same answer.%s%s Do not redo a part that is done, do not call a tool again for it, do not repeat "
            "or sum up their request, and never say aloud a list of what is done or left: just do it.)" % (q, tool, read))


def _did(c: dict) -> tuple[str, str]:
    """(what she did, in a few words; the text she showed, if any)."""
    name = str(c.get("name") or "")
    res = " ".join(str(c.get("result") or "").split())
    try:
        args = json.loads(c.get("args") or "{}")
    except (TypeError, ValueError):
        args = {}
    args = args if isinstance(args, dict) else {}
    if res.startswith("NOT DONE"):
        return "tried %s, which failed (%s)" % (name, res[:80]), ""
    doc = c.get("shown_doc")
    if isinstance(doc, dict):                     # web_read show=true: it went on the sheet
        return "showed \"%s\" on the screen" % _quote(doc.get("title") or "a page", 80), str(doc.get("text") or "")
    if name == "display":
        what = str(args.get("what") or "")
        if what == "clear":
            return "cleared the screen", ""
        title = _quote(args.get("title") or what or "a page", 80)
        return "showed \"%s\" on the screen" % title, str(args.get("text") or "")
    if name in ("web_read", "web_read_deep"):
        return "read the page %s" % _quote(args.get("url") or "", 120), ""
    if name == "web_search":
        return "searched the web for \"%s\"" % _quote(args.get("query") or args.get("q") or "", 80), ""
    if name == "recall":
        return "looked in your notes", ""
    return "used %s" % name, ""


PAUSED_DID = "paused that work before it was finished, at their word, to answer them"


class Carry:
    """What a tool turn left behind for the next turn (CARRY_TODO)."""

    def __init__(self):
        self._lock = threading.Lock()
        self._ran: list[dict] = []
        self._last: dict | None = None

    def turn_start(self) -> None:
        with self._lock:
            self._ran = []

    def note_ran(self, ran: list[dict]) -> None:
        with self._lock:
            self._ran += [dict(c) for c in (ran or [])]

    def end_turn(self, asked: str, said: str, now: float | None = None) -> None:
        """The turn is over: a turn in which a tool ran is carried; any other turn ends the carry."""
        now = time.time() if now is None else now
        with self._lock:
            ran, self._ran = self._ran, []
            last = self._last
            if last and last.get("paused") and last.get("asked") == _quote(asked):
                # the paused turn's own end, after he said yes (paused): it stays the carry, with what its tools did
                for c in ran:
                    d, txt = _did(c)
                    if d and d not in last["did"]:
                        last["did"].insert(max(0, len(last["did"]) - 1), d)
                    if txt:
                        last["shown"] = txt
                return
            if not ran or not str(asked or "").strip():
                self._last = None
                return
            dids, shown = [], ""
            for c in ran:
                d, txt = _did(c)
                if d and d not in dids:
                    dids.append(d)
                if txt:
                    shown = txt
            self._last = {"asked": _quote(asked), "did": dids, "said": _quote(said, 240), "shown": shown,
                          "title": next((d for d in dids if d.startswith("showed")), ""), "ts": now}

    def paused(self, asked: str, said: str = "", now: float | None = None) -> None:
        """2026-11-29 (work_warning.py): he said YES to pausing her work for his new words. The paused turn is carried
        for the next turn even when its tool has not come back yet (end_turn carries only a turn whose tool ran), marked
        paused, so the next turn's note names it as not done."""
        now = time.time() if now is None else now
        if not str(asked or "").strip():
            return
        with self._lock:
            dids, shown = [], ""
            for c in self._ran:
                d, txt = _did(c)
                if d and d not in dids:
                    dids.append(d)
                if txt:
                    shown = txt
            dids.append(PAUSED_DID)
            self._last = {"asked": _quote(asked), "did": dids, "said": _quote(said, 240), "shown": shown,
                          "title": next((d for d in dids if d.startswith("showed")), ""), "ts": now, "paused": True}

    def note_for(self, text: str, *, reading: bool = False, now: float | None = None, text_chars: int | None = None) -> str:
        """The note for THIS turn: the last tool turn's ask, what she did and said ('' = nothing carried). Not used up
        here: a turn asked again (a speculative restart, his added words) gets it again; the turn's end (end_turn)
        replaces it."""
        now = time.time() if now is None else now
        with self._lock:
            last = dict(self._last) if self._last else None
        if not last or now - float(last.get("ts") or 0) > carry_s():
            return ""
        note = (" Your previous turn, %d s ago: they asked \"%s\"; you %s; you said \"%s\". If any part of that ask is "
                "still not done and this turn points back to it (for example \"start reading from it\" or \"and the other "
                "thing\"), do that part now. Otherwise just answer this turn. Do not repeat their request, and never say "
                "aloud what was or was not done."
                % (int(now - float(last["ts"])), last["asked"], "; ".join(last["did"]) or "used a tool",
                   last["said"] or "nothing"))
        shown = str(last.get("shown") or "")
        if reading and shown:
            cap = CARRY_TEXT_CHARS if text_chars is None else max(0, min(int(text_chars), CARRY_TEXT_CHARS))
            body = shown if len(shown) <= cap else shown[:cap].rsplit("\n", 1)[0]
            if len(shown) > cap and text_chars is not None:
                body = (shown[:cap].rsplit(" ", 1)[0] if len(body) < cap // 2 else body) + " ..."
                note += (" The opening of the text you showed:\n\"\"\"\n%s\n\"\"\"" % body)
            else:
                note += (" The text you showed, word for word:\n\"\"\"\n%s\n\"\"\"\nIf they want it read, read it aloud from its "
                         "first line exactly as shown." % body)
        return note

    def peek(self) -> dict | None:
        with self._lock:
            return dict(self._last) if self._last else None


def _forget(self) -> None:
    """(part Q2) An Office close: the last tool turn's note, with the text it carried, is gone."""
    with self._lock:
        self._last = None


Carry.forget = _forget
CARRY = Carry()
