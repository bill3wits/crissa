"""A READING COMES FROM A SOURCE, NEVER FROM MEMORY (2026-12-05, his words 14:1x: "why does she Write the passage vs
lookup on web or pull doc from her workspace? She writes from memory?"; design share
DESIGN-20261205-readings-from-a-source.md; 95's ruling 14:33).

EAR_BRIDGE_READ_SOURCE=1 (default 0 = today, byte for byte): on a first ask to read a text aloud the BRIDGE finds the
text before the brain is asked, in a fixed order, each step with a deadline (EAR_BRIDGE_READ_SOURCE_CAPS, seconds,
default "1.5,1.5,8"):

  1. workspace: a file in the User's approved folders (lane source "files") or the agent's own documents (lane source
     "memory"), matched by its TITLE or file name (the words of the named text, never of the sentence); lane down = the
     agent's docs folder by file name;
  2. knowledge: any other lane document whose title names the text (a passage that only mentions it does not count);
  3. web: scripture -> bible-api.com/<book>%20<chapter>; a poem / a piece by a named author -> wikisource first; a book
     -> a Project Gutenberg search, then that ebook's text; anything else -> the first web_search (SearXNG) result.
     Every fetch goes through own_tools (the same caps, public-address checks and bible-api / Gutenberg handling as
     web_read show=true).

Found: the text goes on the sheet by the display tool's own document call and is read by the existing read-from-shown
road; the brain is asked once for a lead-in line. Not found: one line saying so, nothing recited.

FROM MEMORY, SAID SO (his words 14:4x, replacing 'only on his word'): she may recite at her judgement but OPENS by saying
it is from memory, in her own words (MEMORY_INSTINCT rides in her read-ask instructions); his "no, please pull it" right
after (PULL_ASK, within PULL_S) drops the recital and takes the source road for the same title. An ask that itself says
"from memory" (FROM_MEMORY_ASK) skips the lookup.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.parse
from pathlib import Path

from . import numwords

ENV = "EAR_BRIDGE_READ_SOURCE"
CAPS_ENV = "EAR_BRIDGE_READ_SOURCE_CAPS"
CAPS_DEFAULT = (1.5, 1.5, 8.0)
# A GUEST NEVER GETS THE SEARCH FALLBACK (95's ruling 12-05): a non-User's reading comes from the three fixed public
# libraries (bible-api, Gutenberg, Wikisource) or is "not found", so a guest cannot have any web page read aloud by
# naming its title. Default on; 0 = the top search hit for every turn (the road before the ruling).
GUEST_NO_SEARCH_ENV = "EAR_BRIDGE_READ_SOURCE_GUEST_NO_SEARCH"
OFFER_S = 120.0                      # a not-found offer ("from memory if you like") is taken within this many seconds

# HIS WORD FOR A RECITAL FROM MEMORY (the phrases; anything else takes the source road)
FROM_MEMORY_ASK = re.compile(
    r"\bfrom (?:your |my )?memory\b"
    r"|\bby heart\b"
    r"|\boff the top of your head\b"
    r"|\bfrom what you (?:know|remember)\b"
    r"|\bwithout (?:looking (?:it |that |anything )?up|a lookup|fetching(?: it)?|searching|the (?:web|internet))\b"
    r"|\b(?:do not|don'?t|no need to|you don'?t need to)\s+(?:look (?:it |that |anything )?up|fetch(?: it)?|search(?: for it)?)\b"
    r"|\b(?:just )?recite it\b", re.I)


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def guest_no_search(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(GUEST_NO_SEARCH_ENV, "1")).strip().lower() not in ("0", "false", "no", "off")


def caps(env=None) -> tuple[float, float, float]:
    e = os.environ if env is None else env
    raw = str(e.get(CAPS_ENV) or "").strip()
    try:
        a, b, c = (float(x) for x in raw.split(","))
        return (max(0.1, a), max(0.1, b), max(0.5, c))
    except (TypeError, ValueError):
        return CAPS_DEFAULT


def from_memory(text: str) -> bool:
    return bool(FROM_MEMORY_ASK.search(text or ""))


# THE NAMED TEXT -----------------------------------------------------------------------------------------------------
BIBLE_BOOKS = (
    "genesis", "exodus", "leviticus", "numbers", "deuteronomy", "joshua", "judges", "ruth", "1 samuel", "2 samuel",
    "1 kings", "2 kings", "1 chronicles", "2 chronicles", "ezra", "nehemiah", "esther", "job", "psalms", "proverbs",
    "ecclesiastes", "song of solomon", "isaiah", "jeremiah", "lamentations", "ezekiel", "daniel", "hosea", "joel", "amos",
    "obadiah", "jonah", "micah", "nahum", "habakkuk", "zephaniah", "haggai", "zechariah", "malachi", "matthew", "mark",
    "luke", "john", "acts", "romans", "1 corinthians", "2 corinthians", "galatians", "ephesians", "philippians",
    "colossians", "1 thessalonians", "2 thessalonians", "1 timothy", "2 timothy", "titus", "philemon", "hebrews", "james",
    "1 peter", "2 peter", "1 john", "2 john", "3 john", "jude", "revelation")
# A bare person's name is never a book of scripture on its own (READ_ALOUD_ASK's rule): these count only after "the
# book / gospel of" or with a chapter number.
_PERSON_BOOKS = {"job", "ruth", "mark", "luke", "john", "james", "jude", "daniel", "joel", "amos", "titus", "numbers",
                 "acts", "judges", "esther", "ezra", "jonah", "matthew"}
_ALIASES = {"psalm": "psalms", "song of songs": "song of solomon", "revelations": "revelation"}
_NUM = {w: i for i, w in enumerate(("zero one two three four five six seven eight nine ten eleven twelve thirteen "
                                    "fourteen fifteen sixteen seventeen eighteen nineteen twenty").split())}
_ORD = {"first": 1, "second": 2, "third": 3}
_STOP = {"the", "a", "an", "of", "and", "by", "to", "me", "us", "for", "please", "some", "bit", "little", "book", "text"}

_LEAD = re.compile(
    r"^.*?\b(?:read|recite|pull up|bring up|open(?: up)?|start reading|begin reading)\b"
    r"(?:\s+(?:me|us|aloud|out loud|to me|to us|for me|for us))*"
    r"(?:\s+(?:from|some of|some|a bit of|a little of|a passage from|a chapter of|a page of|"
    r"the (?:opening|start|beginning|first (?:chapter|page|lines?|verses?))(?: of)?))?\s+", re.I)
_TAIL = re.compile(r"(?:\s+(?:aloud|out loud|to me|to us|for me|for us|please|now|on the screen|on screen|again))+\s*$",
                   re.I)
# (12-06, his 'Genesis again for me, chapter 1' went to a Gutenberg search for that whole phrase and read Paradise Lost) filler words of the ASK are
# never part of a TITLE, wherever the chapter number sat: "Genesis again for me, chapter 1" = Genesis, chapter 1.
_FILLER_END = re.compile(r"[\s,;:]*\b(?:again|aloud|out loud|to me|to us|for me|for us|please|now|on the screen|on screen)\b[\s,;:.]*$", re.I)


def _clean_filler(s: str) -> str:
    prev = None
    while prev != s:
        prev, s = s, _FILLER_END.sub("", s).strip(" ,.;:")
    return s


# (12-07, record test of 26: "Please read from Genesis and put it on the screen for me" went looking for a book called
# "Genesis and put it") the ask to SHOW what is read is never part of the title.
_AND_SHOW = re.compile(
    r"[\s,;:]+(?:and|then)\s+(?:also\s+|then\s+)?(?:put|show|display|bring)\s+(?:me\s+)?(?:it|that|them|the\s+(?:text|words|page))"
    r"(?:\s+up)?(?:\s+(?:on|onto|to)\s+(?:the\s+|my\s+)?(?:screen|wall)|\s+on\s+screen)?"
    r"(?:\s+(?:to me|for me|for us|please|too|as well|when you do|when you read(?: it)?|as you (?:go|read)))*\s*$", re.I)
# (build 28) a chapter is said or written as digits or number words, tens and "twenty one" included (numwords)
_CHAPTER = re.compile(r"\b(?:chapter|ch\.?)\s+(%s)\b" % numwords.NUMBER_RE, re.I)


# (b31 12-24, his 'Read me Genesis chapters one, two and three' was titled 'Genesis chapters 1, 2, and' and nothing was found: the empty-reply
# line) a LIST or a RANGE of chapters: "chapters one, two and three", "chapters 1 to 3", "chapter 2 and 3", "chapters I, II and III". The
# title is what is left; `chapters` holds the numbers in order. Kill CRISSA_READ_CHAPTER_SPAN=0 = today's reading of the ask.
SPAN_ENV = "CRISSA_READ_CHAPTER_SPAN"
_SP_ITEM = r"(?:%s|(?-i:[IVXLC]{1,7})\b)" % numwords.NUMBER_RE
_SP_SEP = r"(?:\s*,\s*(?:and\s+)?|\s+and\s+|\s*&\s*|\s+(?:to|through|thru|until)\s+|\s*[-\u2013]\s*)"
_CH_SPAN = re.compile(r"\b(?:chapters?|ch\.?)\s+(%s(?:%s%s)+)(?![\w])" % (_SP_ITEM, _SP_SEP, _SP_ITEM), re.I)
_SP_TOK = re.compile(r"(?P<rng>\bto\b|\bthrough\b|\bthru\b|\buntil\b|[-\u2013])|(?P<n>%s)" % _SP_ITEM, re.I)
SPAN_MAX = 40


def span_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(SPAN_ENV, "1")).strip().lower() not in ("0", "false", "no", "off")


def parse_span(text: str) -> tuple[list[int], int, int] | None:
    """([chapter numbers in the order said, a range filled in], start, end of the span in `text`) or None (fewer than two)."""
    if not span_on():
        return None
    m = _CH_SPAN.search(text or "")
    if not m:
        return None
    nums: list[int] = []
    range_next = False
    for t in _SP_TOK.finditer(m.group(1)):
        if t.group("rng"):
            range_next = bool(nums)
            continue
        raw = t.group("n")
        v = _num(raw) if not re.fullmatch(r"[IVXLC]{1,7}", raw) else _roman(raw)
        if not v or v > 200:
            return None
        if range_next and nums and nums[-1] < v <= nums[-1] + SPAN_MAX:
            nums.extend(range(nums[-1] + 1, v + 1))
        elif v not in nums:
            nums.append(v)
        range_next = False
    return (nums, m.start(), m.end()) if len(nums) >= 2 else None


def _num(tok: str) -> int | None:
    return numwords.value(tok)


def _words(s: str) -> list[str]:
    raw = [w for w in re.findall(r"[a-z0-9']+", (s or "").lower().replace("’", "'")) if w not in _STOP]
    return numwords.canon_tokens(raw)             # build 28: "Catch twenty two" and "Catch-22" are one title


class Named(dict):
    """{title, chapter, book (scripture key or ''), author}."""


# 12-07, his test of 26: 'Just read chapter one, testing stuff here.' was read as the TITLE 'testing stuff here', and 'read it again' /
# 'read chapter one' with no book named did not fall back to the conversation's last reading. A BARE ask names no book (a chapter
# alone, or 'it' / 'that'); named_for() fills it from LAST, the last text this process found (plain state, no embeddings).
# Kill EAR_BRIDGE_READ_LAST_TITLE=0 = today's reading of the ask.
LAST_TTL_S = 3600.0
LAST: dict = {"named": None, "private": False, "at": 0.0}
_BARE_REST = re.compile(r"(?:it|that|this|the same|the same (?:one|thing|text|chapter|book)|that one|this one|that chapter|"
                        r"this chapter|the chapter)", re.I)
_BARE_CHAPTER = re.compile(r"^(?:chapter|ch\.?)\s+(%s)\b(.*)$" % numwords.NUMBER_RE, re.I)


def last_title_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("EAR_BRIDGE_READ_LAST_TITLE", "1")).strip().lower() not in ("0", "false", "no", "off")


def note_last(n: "Named", private: bool) -> None:
    LAST.update(named=Named(n), private=bool(private), at=time.time())


def _from_last(n: "Named", private: bool) -> "Named | None":
    last = LAST.get("named")
    if not last or time.time() - float(LAST.get("at") or 0) > LAST_TTL_S or (LAST.get("private") and not private):
        return None
    out = Named(last)
    if n.get("chapters"):
        out["chapters"], out["chapter"] = list(n["chapters"]), n["chapters"][0]
    elif n.get("chapter"):
        out["chapter"] = n["chapter"]
        out.pop("chapters", None)
    return out


# (b30 12-17, his 'Chris, will you start to read from Great Expectation? I'm sorry. Start to read from Anna Karenina.' titled the page
# with the whole of it) a self-correction followed by a new ask: the LAST ask wins; and a title never runs over a sentence end.
# Kill EAR_BRIDGE_READ_SELF_CORRECT=0 = today's reading of the ask.
_CORRECTION = re.compile(r"(?:[.?!,;]\s*|\s+)(?:i(?:'m| am) sorry|sorry|i mean|i meant|no wait|no,|actually|scratch that|never ?mind|"
                         r"correction|oops)[\s,.:;!?]+(?=.*\b(?:read|recite|pull up|bring up|open|start reading|begin reading)\b)", re.I)


def _self_correct_on() -> bool:
    return str(os.environ.get("EAR_BRIDGE_READ_SELF_CORRECT", "1")).strip().lower() not in ("0", "false", "no", "off")


def _last_ask(t: str) -> str:
    """'Start to read from Great Expectation? I'm sorry. Start to read from Anna Karenina' -> the part after the correction."""
    if not _self_correct_on():
        return t
    last = None
    for m in _CORRECTION.finditer(t):
        last = m
    if last is None:
        return t
    tail = t[last.end():].strip()
    return tail if _LEAD.match(tail) else t


def _one_sentence(t: str, start: int) -> str:
    """The title ends at a sentence end ('?', '.', '!' followed by a space and more) after the lead."""
    if not _self_correct_on():
        return t
    m = re.search(r"[?!.]+\s+\S", t[start:])
    return t[:start + m.start()] if m else t


def named_text(ask: str) -> Named | None:
    """The text a read ask names: "Could you read from Genesis?" -> Genesis (chapter None, scripture); "read Walden" ->
    Walden; "read If by Rudyard Kipling to me" -> If (author Rudyard Kipling). None when no title is left."""
    t = " ".join((ask or "").replace("’", "'").split())
    t = re.sub(r"[?!.]+$", "", t).strip()
    # (b30 12-17, his live 'Will you read from? The Iliad, Chapter One.' titled the page 'from? The Iliad'): the ear puts a
    # question mark where he paused; after 'read from / read of' it is no sentence end
    t = re.sub(r"\b(read(?:\s+me)?\s+(?:from|of))[?!.]+(?=\s)", r"\1", t, flags=re.I)
    t = _AND_SHOW.sub("", t)
    t = _last_ask(t)
    m = _LEAD.match(t)
    if not m:
        return None
    t = _one_sentence(t, m.end())
    rest = _clean_filler(_TAIL.sub("", t[m.end():]).strip(" ,.;:"))
    rest = FROM_MEMORY_ASK.sub("", rest).strip(" ,.;:")
    rest = re.sub(r"^(?:the\s+)?(?:book|gospel)\s+(?:of|according to)\s+", "", rest, flags=re.I)
    span = parse_span(rest)
    if span and last_title_on() and span[1] == 0 and not re.match(r"^[\s,;:]*(?:of|from|in)\b", rest[span[2]:], re.I):
        return Named(title="", chapter=span[0][0], chapters=span[0], book="", author="", bare=True)   # 'read chapters 2 and 3'
    if last_title_on() and not span:
        bm = _BARE_CHAPTER.match(rest)
        if bm and not re.match(r"^[\s,;:]*(?:of|from|in)\b", bm.group(2), re.I):
            return Named(title="", chapter=_num(bm.group(1)), book="", author="", bare=True)      # chatter after it is no title
        if _BARE_REST.fullmatch(rest):
            return Named(title="", chapter=None, book="", author="", bare=True)
    chapter = None
    chapters = None
    cm = _CHAPTER.search(rest)
    if span:
        chapters, chapter = span[0], span[0][0]
        rest = (rest[:span[1]] + rest[span[2]:]).strip(" ,.;:")
        rest = re.sub(r"^(?:of|from)\s+|\s+(?:of|from)$", "", rest, flags=re.I).strip()
        rest = _clean_filler(rest)
    elif cm:
        chapter = _num(cm.group(1))
        rest = (rest[:cm.start()] + rest[cm.end():]).strip(" ,.;:")
        rest = re.sub(r"^(?:of|from)\s+|\s+(?:of|from)$", "", rest, flags=re.I).strip()
        rest = _clean_filler(rest)                   # "Genesis again for me, chapter 1": the filler sat before the chapter
    author = ""
    am = re.search(r"\s+by\s+([A-Za-z][\w.'-]*(?:\s+[A-Za-z][\w.'-]*){0,3})$", rest)
    if am:
        author = am.group(1).strip()
        rest = rest[:am.start()].strip()
    rest = re.sub(r"^the\s+", "", rest, flags=re.I) if not re.match(r"^the\s+\w+$", rest, re.I) else rest
    # a trailing number is the chapter ("Genesis 1", "Genesis one", "Psalm 23")
    tm = re.search(r"\s+(%s)$" % numwords.NUMBER_RE, rest, re.I)
    if tm and chapter is None:
        chapter = _num(tm.group(1))
        rest = rest[:tm.start()].strip()
    if not rest or not _words(rest):
        return None
    low = rest.lower()
    for k, v in _ORD.items():
        low = re.sub(r"^%s\s+" % k, "%d " % v, low)
    low = _ALIASES.get(low, low)
    book = ""
    if low in BIBLE_BOOKS and (low not in _PERSON_BOOKS or chapter is not None
                               or re.search(r"\b(?:book|gospel)\s+(?:of|according to)\b", t, re.I)):
        book = low
    title = rest if not book else " ".join(w.capitalize() for w in book.split())
    out = Named(title=title, chapter=chapter, book=book, author=author)
    if chapters:
        out["chapters"] = chapters
    return out


def _span_words(chs: list[int]) -> str:
    """[1, 2, 3] -> '1-3'; [1, 3] -> '1, 3'."""
    if len(chs) > 2 and chs == list(range(chs[0], chs[-1] + 1)):
        return "%d-%d" % (chs[0], chs[-1])
    return ", ".join(str(c) for c in chs)


def display_title(n: Named) -> str:
    t = str(n.get("title") or "")
    if n.get("chapters"):
        t += (" " + _span_words(n["chapters"])) if n.get("book") else (", chapters " + _span_words(n["chapters"]))
    elif n.get("chapter"):
        t += (" %d" % n["chapter"]) if n.get("book") else (", chapter %d" % n["chapter"])
    return t


# (b31 12-24, CRISSA_READ_NOT_FOUND_PLAIN, default 1; 0 = today) A READING THAT IS NOT FOUND SAYS SO, PLAINLY. The record: a bad title found no
# source, the brain was asked with no tools, its reply emptied and Crissa said "I heard you, but I have nothing useful to say." The miss
# line is built from facts the bridge holds: the title understood, the places tried (the resolve record), the book's chapter count when it
# is a book of scripture, and the next step Crissa can really do. No word list decides anything here.
NOT_FOUND_ENV = "CRISSA_READ_NOT_FOUND_PLAIN"
BIBLE_CHAPTERS = dict(zip(BIBLE_BOOKS, (50,40,27,36,34,24,21,4,31,24,22,25,29,36,10,13,10,42,150,31,12,8,66,52,5,48,12,14,3,9,1,4,7,3,3,3,2,14,4,28,16,24,21,28,16,16,13,6,6,4,4,5,3,6,4,3,1,13,5,5,3,5,1,1,1,22)))
_STEP_WORDS = {"library": "your library", "workspace": "your files", "knowledge": "your notes"}


def not_found_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(NOT_FOUND_ENV, "1")).strip().lower() not in ("0", "false", "no", "off")


def not_found_line(name: str, n, rec: dict | None) -> str:
    """What Crissa says when a reading's text is not found: the title understood, where she looked, and what she can do next. For a
    chapter past the end of a known book she says the book's length. `rec` is resolve()'s record ({tried: [{step, why}]})."""
    n = n or {}
    total = BIBLE_CHAPTERS.get(str(n.get("book") or ""))
    asked = list(n.get("chapters") or []) + ([n["chapter"]] if n.get("chapter") else [])
    if total and asked and max(asked) > total:
        label = "%s %s %s" % (n.get("title") or name, "chapters" if len(asked) > 1 else "chapter", _span_words(sorted(set(asked))))
        return ("I could not find %s; the book has %d chapters. Tell me a chapter from 1 to %d and I will read it."
                % (label, total, total))
    tried = (rec or {}).get("tried") or []
    places = [_STEP_WORDS[t["step"]] for t in tried if t.get("step") in _STEP_WORDS]
    # (foreman 12-24) only a place really tried is named: with the web road closed (Office mode with a document open) the line
    # says so and never claims a search that was not made; a place is named in plain words, no brackets (it is spoken)
    closed = bool((rec or {}).get("web_closed"))
    if any(t.get("step") == "web" for t in tried) and not closed:
        places.append("the scripture library on the web" if n.get("book") else "the public libraries on the web")
    out = "I could not find %s." % (name,)
    if places:
        out += " I looked in %s." % (places[0] if len(places) == 1 else ", ".join(places[:-1]) + " and " + places[-1])
    if closed:
        out += " I did not look on the web: it is closed while a document is open in Office mode."
    if any(str(t.get("why") or "") not in ("miss", "hit", "") for t in tried):
        out += " Part of that did not answer in time."
    if total:
        out += " Tell me the chapter, or the book again, and I will try once more."
    else:
        out += " Tell me the title again, or the author, and I will look once more; or ask me to say it from memory."
    return out


def title_match(n: Named, title: str, ref: str = "") -> bool:
    """A document counts only when its own title or file name names the text (every word of the named title)."""
    want = set(_words(str(n.get("title") or "")))
    if not want:
        return False
    stem = re.sub(r"\.[A-Za-z0-9]{1,5}$", "", (ref or "").rsplit("/", 1)[-1])
    have = set(_words(title or "")) | set(_words(re.sub(r"[_\-]+", " ", stem)))
    return want <= have


# THE STEPS ----------------------------------------------------------------------------------------------------------
def _ot():
    from . import own_tools
    return own_tools


def _lane(path: str, timeout: float):
    return _ot()._lane_get(path, timeout=timeout)


def _lane_hits(n: Named, source: str | None, timeout: float) -> list | None:
    q = {"q": str(n.get("title") or ""), "n": 10}
    if source:
        q["source"] = source
    got = _lane("/v1/query?" + urllib.parse.urlencode(q), timeout)
    if not isinstance(got, dict) or not got.get("ok"):
        return None
    return [h for h in got.get("hits") or [] if isinstance(h, dict)]


def start_at_place(text: str, place: dict | None) -> str:
    """`text` from the asked place when it is found in the WHOLE text (the cut to the sheet's size comes after, never before);
    the text as it is when no place was asked, the switch is off or the place is not there (apply_place says so then)."""
    if not place or not place_on():
        return text
    try:
        at = find_place(text, place)
    except Exception:  # noqa: BLE001
        return text
    return text[at:].lstrip("\n") if at else text


def _lane_whole(ref: str, chapter: int | None, timeout: float, cap_chars: int, place: dict | None = None,
                chapters: list | None = None) -> str:
    """A document's whole text from the lane: every part in order (or the part headed 'chapter N'). With a `place` every part is
    read (up to PLACE_SEARCH_CHARS) so the place is found in the whole text, then the reading is cut from there."""
    outl = _lane("/v1/read?" + urllib.parse.urlencode({"ref": ref}), timeout)
    if not isinstance(outl, dict) or not outl.get("ok"):
        return ""
    parts = [o for o in outl.get("outline") or [] if isinstance(o, dict)]
    if chapters and len(chapters) > 1:
        hit = []
        for c in chapters:
            hit += [o for o in parts if re.search(r"\bchapter\s+(?:%d|%s)\b" % (c, _num_word(c)), str(o.get("heading") or ""), re.I)][:1]
        if hit:
            parts = hit
    elif chapter:
        hit = [o for o in parts if re.search(r"\bchapter\s+(?:%d|%s)\b" % (chapter, _num_word(chapter)),
                                             str(o.get("heading") or ""), re.I)]
        if hit:
            parts = hit[:1]
    out, total = [], 0
    for o in parts:
        got = _lane("/v1/read?" + urllib.parse.urlencode({"ref": ref, "part": str(o.get("part"))}), timeout)
        if not isinstance(got, dict) or not got.get("ok"):
            continue
        txt = str(got.get("text") or "").strip()
        if txt:
            out.append(txt)
            total += len(txt)
        if total >= (PLACE_SEARCH_CHARS if place else cap_chars):
            break
    return start_at_place("\n\n".join(out), place)[:cap_chars]


PLACE_SEARCH_CHARS = 4_000_000           # the most of one work read to look for the asked place


def _num_word(i: int) -> str:
    return next((w for w, v in _NUM.items() if v == i), str(i))


def _doc(step: str, title: str, text: str, ref: str, where: str) -> dict:
    return {"step": step, "title": title, "text": text, "ref": ref, "where": where}


def step_workspace(n: Named, timeout: float, cap_chars: int) -> dict | None:
    lane_up = False
    for source, where in (("files", "your files"), ("memory", "my documents")):
        hits = _lane_hits(n, source, timeout)
        if hits is None:
            continue
        lane_up = True
        for h in hits:
            if str(h.get("source") or "") == source and title_match(n, str(h.get("title") or ""), str(h.get("ref") or "")):
                text = _lane_whole(str(h["ref"]), n.get("chapter"), timeout, cap_chars, n.get("place"), n.get("chapters"))
                if text.strip():
                    return _doc("workspace", display_title(n), text, str(h["ref"]), where)
    if lane_up:
        return None
    # the lane is down: the agent's own documents folder, by file name only
    ot = _ot()
    try:
        files = sorted(p for p in Path(ot.DOCS).glob("*") if p.is_file()) if Path(ot.DOCS).is_dir() else []
    except OSError:
        files = []
    for p in files:
        if title_match(n, "", p.name):
            try:
                text = start_at_place(p.read_text(encoding="utf-8", errors="replace")[:PLACE_SEARCH_CHARS], n.get("place"))[:cap_chars]
            except OSError:
                continue
            if text.strip():
                return _doc("workspace", display_title(n), text, str(p), "my documents")
    return None


def step_knowledge(n: Named, timeout: float, cap_chars: int) -> dict | None:
    hits = _lane_hits(n, None, timeout)
    for h in hits or []:
        if str(h.get("source") or "") in ("files", "memory"):
            continue                                   # step 1's
        if title_match(n, str(h.get("title") or ""), str(h.get("ref") or "")):
            text = _lane_whole(str(h["ref"]), n.get("chapter"), timeout, cap_chars, n.get("place"), n.get("chapters"))
            if text.strip():
                return _doc("knowledge", display_title(n), text, str(h["ref"]), "my knowledge")
    return None


def _host(url: str) -> str:
    return (urllib.parse.urlparse(url).hostname or "").removeprefix("www.")


def _web_doc(url: str, title: str, find: str = "", keep_front: bool = False, place: dict | None = None) -> dict | None:
    kw = {}
    if keep_front:
        kw["keep_front"] = True
    if place:
        kw["place"] = place              # (b30 12-18) the page is searched whole for the place, then cut
    fail, doc = _ot().web_read_doc(url, find=find, title=title, **kw)
    if doc is None or not str(doc.get("text") or "").strip():
        return None
    out = _doc("web", doc.get("title") or title, str(doc["text"]), url, "the web page " + _host(url))
    out["page_title"], out["first_line"] = str(doc.get("page_title") or ""), str(doc.get("first_line") or "")
    return out


# (b30 12-17, his 'Great Expectation' search took the Cambridge Dictionary page for 'great'): the last road, a search hit from any
# host, is taken only when the page's OWN title (or first heading) holds the whole named title, and never from a word-list site.
# Kill EAR_BRIDGE_READ_STRICT_PICK=0 = today's pick.
_WORD_HOSTS = re.compile(r"(?:^|\.)(?:dictionary|thesaurus|merriam-webster|wiktionary|collinsdictionary|vocabulary|dictionary\.cambridge|"
                         r"oxfordlearnersdictionaries|oed|thefreedictionary|yourdictionary|wordnik|etymonline|urbandictionary|"
                         r"lexico|macmillandictionary)\b|dictionary|thesaurus", re.I)


def strict_pick_on() -> bool:
    return str(os.environ.get("EAR_BRIDGE_READ_STRICT_PICK", "1")).strip().lower() not in ("0", "false", "no", "off")


def word_host(url: str) -> bool:
    return bool(_WORD_HOSTS.search(_host(url)))


def _fold_words(s: str) -> list[str]:
    return [w[:-1] if len(w) > 3 and w.endswith("s") else w for w in _words(s)]      # one plural s is no difference


def page_names_title(n: Named, d: dict | None) -> bool:
    """The page's own <title>, or its first heading / line, holds every word of the named title (case, punctuation, a leading
    'The' and one plural s folded)."""
    if d is None:
        return False
    want = set(_fold_words(str(n.get("title") or "")))
    if not want:
        return False
    for key in ("page_title", "first_line"):
        have = set(_fold_words(str(d.get(key) or "")))
        if have and want <= have:
            return True
    return False


def _near_titles(title: str) -> list[str]:
    """Other spellings of a heard title for a library search: one plural s added or taken, 'The ' added or taken."""
    t = " ".join(title.split())
    out = []
    low = t.lower()
    out.append(t[:-1] if low.endswith("s") and len(t) > 4 else t + "s")
    out.append(t[4:] if low.startswith("the ") else "The " + t)
    return [x for x in out if x and x.lower() != low]


def _names_it(n: Named, d: dict | None) -> bool:
    """A fetched page counts when its title or its opening names the text (a wrong book never reads)."""
    if d is None:
        return False
    want = set(_words(str(n.get("title") or "")))
    # (12-06) the page's OWN title names it, or, when the page has no title, its first lines do: a page that merely mentions the words
    # somewhere in its first 3000 characters (a Gutenberg landing page for Paradise Lost) is a wrong book and is refused
    own = set(_words(str(d.get("title") or "")))
    head = own if own else set(_words(str(d.get("text") or "")[:400]))
    return bool(want) and want <= head


def web_urls(n: Named) -> list[tuple[str, str]]:
    """(kind, url) in the order they are tried."""
    title = str(n.get("title") or "")
    if n.get("book"):
        return [("scripture", "https://bible-api.com/%s%%20%d" % (urllib.parse.quote(str(n["book"])), n.get("chapter") or 1))]
    q = "+".join(urllib.parse.quote(w) for w in title.split())
    gut = ("gutenberg", "https://www.gutenberg.org/ebooks/search/?query=" + q
           + ("+" + "+".join(urllib.parse.quote(w) for w in str(n.get("author")).split()) if n.get("author") else ""))
    wiki = ("wikisource", "https://en.wikisource.org/wiki/" + urllib.parse.quote(title.replace(" ", "_")))
    return [wiki, gut] if n.get("author") else [gut, wiki]


def _join_words(nums: list[int]) -> str:
    w = [str(i) for i in nums]
    return w[0] if len(w) == 1 else ", ".join(w[:-1]) + " and " + w[-1]


def _scripture_span(n: Named, deadline: float, title: str) -> dict | None:
    """Each asked chapter from the scripture library, in the order asked, one text with a label line before each. A chapter that
    is not found is left out and said first ('go on' fetches it): a reading is never empty while one chapter was found."""
    parts, got, missing = [], [], []
    book = urllib.parse.quote(str(n["book"]))
    label = str(n.get("title") or "")
    for c in n["chapters"]:
        d = _web_doc("https://bible-api.com/%s%%20%d" % (book, c), "%s %d" % (label, c)) if time.time() < deadline else None
        if d is None:
            missing.append(c)
            continue
        got.append(c)
        parts.append("%s chapter %d.\n\n%s" % (label, c, str(d["text"]).strip()))
    if not parts:
        return None
    out = _doc("web", title, "\n\n".join(parts), "https://bible-api.com/%s%%20%d" % (book, got[0]), "the web page bible-api.com")
    out["first_line"], out["page_title"] = "", ""
    if missing:
        out["place_note"] = ("I could only find %s chapter %s; say go on and I'll fetch chapter %s next."
                             % (label, _join_words(got), _join_words(missing)))
    return out


def _span_doc(d: dict, chapters: list[int]) -> dict:
    """A fetched book cut to the asked chapters; when the headings cannot be found the text stays as fetched (from the first
    chapter, which the fetch already found), with a line first saying so."""
    cut = slice_chapters(str(d.get("text") or ""), chapters)
    if cut.strip():
        d["text"] = cut
    else:
        d["place_note"] = "I couldn't mark where chapter %s ends, so I'll read on from chapter %d." % (_join_words(chapters[-1:]), chapters[0])
    return d


def slice_chapters(text: str, chapters: list[int]) -> str:
    """The asked chapters of a chaptered text, in the order asked (each from its own heading to the next chapter's heading); a
    chapter whose heading is not found is left out. '' when none is found."""
    ot = _ot()
    out = []
    for c in chapters:
        a = ot.chapter_at(text, c)
        if a is None:
            continue
        b = ot.chapter_at(text, c + 1)
        out.append(text[a:b if (b is not None and b > a) else len(text)].strip())
    return "\n\n".join(out)


def step_web(n: Named, deadline: float, search: bool = True) -> dict | None:
    """The fixed libraries in order; then, only when `search`, the top search hit from any host."""
    ot = _ot()
    try:
        from . import tool_gate_call
        if tool_gate_call.leaf_refusal("the web step of reading a text", "calls_out"):
            n["_web_closed"] = True      # (b31 12-24) the miss line must not say the web was searched
            return None            # (12-14) Office with a document open: the web is not reached (gap 3)
    except Exception:  # noqa: BLE001
        if str(os.environ.get("CRISSA_PRIVACY_MODE") or "").strip().lower() in ("1", "on", "true", "yes"):
            n["_web_closed"] = True
            return None
    title = display_title(n)
    for kind, url in web_urls(n):
        if time.time() >= deadline:
            return None
        if kind == "scripture":
            if n.get("chapters"):
                d = _scripture_span(n, deadline, title)
                if d is not None:
                    return d
                continue
            d = _web_doc(url, title)
            if d is not None:
                return d
            continue
        if kind == "gutenberg":
            page = ot._fetch(url)
            ids = re.findall(r"/ebooks/(\d+)", page) if not page.startswith("NOT DONE") else []
            if not ids and strict_pick_on() and not page.startswith("NOT DONE"):
                for alt in _near_titles(str(n.get("title") or "")):         # (b30 12-17) 'Great Expectation' -> 'Great Expectations'
                    if time.time() >= deadline:
                        break
                    q2 = "+".join(urllib.parse.quote(w) for w in alt.split())
                    page = ot._fetch("https://www.gutenberg.org/ebooks/search/?query=" + q2
                                     + ("+" + "+".join(urllib.parse.quote(w) for w in str(n.get("author")).split()) if n.get("author") else ""))
                    ids = re.findall(r"/ebooks/(\d+)", page) if not page.startswith("NOT DONE") else []
                    if ids:
                        break
            if ids and time.time() < deadline:
                pl = n.get("place") or {}
                cn = n.get("chapter") or (pl.get("n") if pl.get("kind") == "chapter" else None)
                find = ("CHAPTER %d" % cn) if cn else ""
                kf = pl.get("kind") in ("preface", "beginning")
                wp = pl if (pl.get("kind") in PLACE_KINDS and not find) else None      # a chapter goes by `find` (chapter_at); the rest by the finder
                d = _web_doc("https://www.gutenberg.org/ebooks/%s" % ids[0], title, find=find, keep_front=kf, place=wp)
                if d is None and find:
                    d = _web_doc("https://www.gutenberg.org/ebooks/%s" % ids[0], title, keep_front=kf)
                if _names_it(n, d):
                    if n.get("chapters") and d is not None:
                        d = _span_doc(d, n["chapters"])
                    return d
            continue
        d = _web_doc(url, title, place=n.get("place") if (n.get("place") or {}).get("kind") in PLACE_KINDS else None)
        if _names_it(n, d) and not re.search(r"\b(?:may refer to|disambiguation|works by)\b", str(d["text"])[:600], re.I):
            return d
    if search and ot.search_url() and time.time() < deadline:
        res = ot.web_search(" ".join(x for x in (str(n.get("title") or ""), str(n.get("author") or ""), "full text") if x))
        m = re.search(r"^\s*1\. .*? - (https?://\S+)", res, re.M)
        if m and time.time() < deadline:
            if strict_pick_on() and word_host(m.group(1)):
                return None                  # a dictionary page is no book: the not-found road
            d = _web_doc(m.group(1), title, place=n.get("place") if (n.get("place") or {}).get("kind") in PLACE_KINDS else None)
            if strict_pick_on():
                if page_names_title(n, d):
                    return d
            elif _names_it(n, d):
                return d
    return None


def _timed(fn, cap: float):
    box: dict = {}

    def run():
        try:
            box["v"] = fn()
        except Exception as e:  # noqa: BLE001 - a step that fails is a miss, logged
            box["e"] = "%s: %s" % (type(e).__name__, str(e)[:120])
    th = threading.Thread(target=run, name="reading-source-step", daemon=True)
    th.start()
    th.join(cap)
    if th.is_alive():
        return None, "timeout"
    return box.get("v"), box.get("e", "")


def _library_on() -> bool:
    try:
        from . import library
        return library.on() and bool(library.load()["texts"])
    except Exception:  # noqa: BLE001
        return False


def _library_step(n: Named) -> dict | None:
    from . import library
    return library.resolve_named(n)


def resolve(ask: str, *, private: bool, env=None, cap_chars: int | None = None,
            title: str = "") -> tuple[dict | None, dict]:
    """(doc or None, record). private=False (a turn with no tool grant on the NO_GRANT=fetch road): the web step only,
    never his files or the lane. record = {named, tried: [{step, ms, why}], ...} for the log."""
    n = named_for(ask, title, private)
    rec: dict = {"named": dict(n) if n else None, "tried": []}
    if n is None:
        return None, rec
    place = parse_place(ask, env) if place_on(env) else None
    if place:
        n["place"] = place                # (b30 12-18) where he asked to start; step_web keeps the front matter for 'preface' / 'beginning'
    c1, c2, c3 = caps(env)
    cap_chars = cap_chars or int(getattr(_ot(), "SHOW_DOC_CHARS", 20000))
    steps = []
    if private and _library_on():
        steps += [("library", lambda: _library_step(n), 2.0)]       # b30 12-17 (CRISSA_LIBRARY): a text in her library is read from its file
    if private:
        steps += [("workspace", lambda: step_workspace(n, c1, cap_chars), c1),
                  ("knowledge", lambda: step_knowledge(n, c2, cap_chars), c2)]
    search = bool(private) or not guest_no_search(env)        # the search fallback: the User's turn only
    rec["search"] = search
    steps += [("web", lambda: step_web(n, time.time() + c3, search=search), c3)]
    for name, fn, cap in steps:
        t0 = time.time()
        got, why = _timed(fn, cap)
        rec["tried"].append({"step": name, "ms": int((time.time() - t0) * 1000), "why": why or ("hit" if got else "miss")})
        if name == "web" and n.get("_web_closed"):
            rec["web_closed"] = True
        if got:
            got["text"] = str(got["text"])
            if place_on(env):
                try:
                    apply_place(got, place)          # (b30 12-18) the place is found in the whole text first; the cut comes after
                except Exception:  # noqa: BLE001 - a miss here leaves the text as fetched
                    pass
            got["text"] = str(got["text"])[:cap_chars]
            note_last(n, private)
            LAST["ref"] = str(got.get("ref") or "")
            return got, rec
    return None, rec


# THE LINES ------------------------------------------------------------------------------------------------------------
LEAD_NOTE = ("%s is on the screen and is being read aloud now, from %s. Say ONE short line that leads into it and names "
             "where it came from. Do not say any of its text, and do not say anything after that line.")
# 12-07 (his: 'a habit we used to have': say a request back when unsure or it seems off, like a weird title): the miss line says what she
# understood and waits for his yes or the title again. Kill EAR_BRIDGE_SAY_BACK=0 = the old bare line.
def say_back_miss(name: str, plain: str) -> str:
    """The miss line says what she understood FIRST (cb's R1): 'I think you asked me to read <title>, and I couldn't find that. Is that
    right? If not, tell me the title again.' EAR_BRIDGE_SAY_BACK=0 = the plain line."""
    if str(os.environ.get("EAR_BRIDGE_SAY_BACK", "1")).strip().lower() in ("0", "false", "no", "off"):
        return plain
    return ("I think you asked me to read %s, and I couldn't find that. Is that right? If not, tell me the title again." % name)


NOT_FOUND_LINE = "I couldn't find %s on the web."                     # a non-User's turn: fixed, nothing recited
NOT_FOUND_NOTE = (" You could not find %s in the User's files, your knowledge or on the web. If you know it well you may "
                  "read it from memory: then OPEN by saying it is from memory, in your own words. Otherwise say in one "
                  "short line that you could not find it.")
# HIS WORDS 12-05 (relayed 14:4x): "better if she has the instinct to qualify as 'from memeory...' or 'oh good I have this
# one memorized...' I will say no please pull it." The instinct is in her instructions for a read ask, never a stored line.
MEMORY_INSTINCT = (" If you read it from memory rather than from a page you fetched, open by saying so in your own words "
                   "(that it is from memory, or that you know this one by heart).")
SAY_OR_FETCH = ("That reading came from no page you fetched and did not say it was from memory. Either fetch the text "
                "(web_read with show=true) or begin again, opening by saying it is from memory.")
_OPENER = re.compile(r"\b(?:from (?:my |your )?memory|by heart|memori[sz]ed|off the top of my head|from what i remember|"
                     r"as i remember it|if i remember (?:it )?right|i know (?:this|that) one|i remember (?:this|that|it))\b", re.I)
OPENER_CHARS = 200
PULL_ASK = re.compile(r"\b(?:pull|fetch|look)\s+(?:it|that|this|the (?:text|real one|page))?\s*(?:up)?\b"
                      r"|\b(?:look it up|get the (?:real )?text|from a (?:page|source))\b", re.I)
PULL_S = 120.0


def opens_from_memory(text: str) -> bool:
    """The answer says, near its start, that it is from memory (her own words)."""
    return bool(_OPENER.search(" ".join(str(text or "").split())[:OPENER_CHARS]))


def log_line(doc: dict) -> str:
    """(b30 12-17) The one line the log shows for a reading: 'Reading: The Iliad, chapter 1 (gutenberg.org)'."""
    t = " ".join(str(doc.get("title") or "").split()) or "the text"
    w = " ".join(str(doc.get("where") or "").split())
    return "Reading: %s%s" % (t, (" (%s)" % w) if w else "")


def lead_in_fallback(doc: dict) -> str:
    return "Here is %s, from %s." % (doc.get("title") or "the text", doc.get("where") or "the web")


def clean_lead_in(line: str, doc: dict) -> str:
    """The brain's lead-in, kept to its first sentence; '' when it starts the text itself (a recital is never kept)."""
    t = " ".join(str(line or "").split())
    if not t:
        return ""
    m = re.search(r"[.!?](?:\s|$)", t)
    t = t[:m.end()].strip() if m else t[:160]
    body = " ".join(str(doc.get("text") or "").split())[:400].lower()
    w = t.lower().split()
    for i in range(0, max(0, len(w) - 5)):
        if " ".join(w[i:i + 6]) in body:
            return ""                                  # six words of the text: a recital, not a lead-in
    return t


# A RECITAL, THEN HIS "no, please pull it": the next turn takes the source road for the same title
_LAST: dict = {}
_LOCK = threading.Lock()


def note_recital(title: str) -> None:
    with _LOCK:
        _LAST.clear()
        if title:
            _LAST.update(title=title, t=time.time())


def pull_taken(text: str) -> str:
    """The title of the recital his words ask to pull instead ('' = none); used once."""
    with _LOCK:
        if not _LAST or time.time() - float(_LAST.get("t") or 0) > PULL_S or not PULL_ASK.search(text or ""):
            return ""
        title = str(_LAST.get("title") or "")
        _LAST.clear()
        return title


def recital_clear() -> None:
    with _LOCK:
        _LAST.clear()


def named_for(ask: str, title: str = "", private: bool = False) -> "Named | None":
    n = named_text("read " + title) if title else named_text(ask)
    if n is not None and n.get("bare"):
        return _from_last(n, private)               # no book named: the last reading of this conversation, or nothing
    return n


def shown_entry(doc: dict, dargs: dict, res: str) -> dict:
    """The ran entry the read-from-shown road reads (as display_call._web_read_show builds it)."""
    from .own_tools import SHOW_LINE
    return {"id": "reading-source", "name": "web_read", "args": json.dumps({"url": doc.get("ref"), "show": True}),
            "result": SHOW_LINE % (doc["title"], len(str(doc["text"]).splitlines())), "shown_doc":
                {"title": doc["title"], "text": doc["text"]}, "display_args": json.dumps(dargs), "display_result": res}


# A READING STARTS WHERE HE ASKED (b30 12-18, his 'read me the first chapter of Pride and Prejudice' began at the preface; 'she should
# have started from chapter 1 as requested. Or at least offered a suggested starting place'). The place he named ('first chapter',
# 'chapter three', 'chapter IV', 'book two', 'the preface', 'from the beginning') is found in the fetched text, past any contents
# list (a heading counts only when prose follows it), and the reading AND the sheet start there. Not found: the first real chapter,
# with one short line first. No place named on a Gutenberg book: the first chapter, not the licence and front matter.
# CRISSA_READ_ASKED_PLACE, default 1 (0 = today).
PLACE_ENV = "CRISSA_READ_ASKED_PLACE"
# ONE number reader for every kind of place (b30 12-18, 'the twenty-first chapter' read chapter 1): digits ('21', '21st'), number words
# to ninety-nine (numwords.value), ordinal words to ninety-ninth ('twenty-first', 'thirtieth') and Roman numerals; _place_num below.
_ORD_UNITS = {w: i for i, w in enumerate(("first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth "
                                          "fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth").split(), 1)}
_ORD_TENS = {"twentieth": 20, "thirtieth": 30, "fortieth": 40, "fourtieth": 40, "fiftieth": 50, "sixtieth": 60, "seventieth": 70,
             "eightieth": 80, "ninetieth": 90}
_ORDS = {**_ORD_UNITS, **_ORD_TENS}
_ROMAN_VAL = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100}
_LONGEST = lambda ws: "|".join(sorted(ws, key=len, reverse=True))  # noqa: E731
_ORD_RE = r"(?:(?:%s)[\s-]+(?:%s)|%s|\d{1,3}(?:st|nd|rd|th))" % (
    _LONGEST(numwords.TENS), _LONGEST(w for w, i in _ORD_UNITS.items() if i < 10), _LONGEST(_ORDS))
_NUMTOK = r"(?:%s|%s|[ivxlc]{1,7}|\d{1,3})" % (_ORD_RE, numwords.NUMBER_RE)
_PLACE_KIND = r"(chapter|ch\.?|book|part|canto|act|scene)"
_AT_BEGIN = re.compile(r"\bfrom (?:the )?(?:very )?(?:beginning|start|top)\b|\bthe (?:very )?beginning of\b", re.I)
_AT_PREFACE = re.compile(r"\b(?:the |its |his |her )?(preface|foreword|introduction|prologue)\b", re.I)
_PLACE_A = re.compile(r"\b%s\s+(%s)\b(?!\s+of\s+(?:the\s+)?(?:bible|gospel))" % (_PLACE_KIND, _NUMTOK), re.I)
_PLACE_B = re.compile(r"(?<![-\w])(?:the\s+)?(%s)\s+%s\b" % (_ORD_RE, _PLACE_KIND), re.I)


PLACE_KINDS = ("chapter", "book", "part", "canto", "act", "scene")


def place_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(PLACE_ENV, "1")).strip().lower() not in ("0", "off", "false", "no", "")


def _roman(tok: str) -> int | None:
    t = tok.lower()
    if not t or any(ch not in _ROMAN_VAL for ch in t):
        return None
    total, prev = 0, 0
    for ch in reversed(t):
        v = _ROMAN_VAL[ch]
        total += -v if v < prev else v
        prev = max(prev, v)
    return total


def _place_num(tok: str, raw_ask: str = "") -> int | None:
    t = " ".join(tok.strip().lower().replace("-", " ").split())
    if t.isdigit():
        return int(t)
    m = re.fullmatch(r"(\d{1,3})(?:st|nd|rd|th)", t)
    if m:
        return int(m.group(1))
    if t in _ORDS:
        return _ORDS[t]
    parts = t.split()
    if len(parts) == 2 and parts[0] in numwords.TENS and _ORD_UNITS.get(parts[1], 99) < 10:
        return numwords.TENS[parts[0]] + _ORD_UNITS[parts[1]]
    n = _num(t)
    if n is not None:
        return n
    if t == "i" and not re.search(r"\bchapter\s+I\b(?!\s*(?:want|need|would|will|can|am|think|am))", raw_ask or ""):
        return None
    r = _roman(t)
    return r if r and r <= 100 else None


def parse_place(ask: str, env=None) -> dict | None:
    """{kind: chapter|book|part|canto|act|preface|beginning, n, word} from his words, or None when he named no place."""
    t = " ".join(str(ask or "").replace("’", "'").split())
    if not t:
        return None
    for m in list(_PLACE_A.finditer(t)) + list(_PLACE_B.finditer(t)):
        if m.re is _PLACE_A:
            kind, tok = m.group(1), m.group(2)
        else:
            tok, kind = m.group(1), m.group(2)
        n = _place_num(tok, t)
        if n:
            kind = {"ch": "chapter", "ch.": "chapter"}.get(kind.lower(), kind.lower())
            return {"kind": kind, "n": n}
    pm = _AT_PREFACE.search(t)
    if pm and re.search(r"\b(?:read|start|begin|from|open)\b", t, re.I):
        return {"kind": "preface", "n": 0, "word": pm.group(1).lower()}
    if _AT_BEGIN.search(t):
        return {"kind": "beginning", "n": 0}
    return None


_HEAD_NUM = r"(\d{1,3}|[IVXLC]{1,7}|[A-Za-z]+(?:[- ][A-Za-z]+)?)"


def _heading_lines(text: str, word: str):
    """(start, end_of_line, number) of each line that is a heading 'CHAPTER IV.' / 'Book Two: Title' for `word`."""
    pat = re.compile(r"(?im)^[ \t]*(?:%s)[ \t]+%s[ \t]*[.:\-–—]?(?:[ \t]+[^\n]{0,60})?$" % (word, _HEAD_NUM))
    for m in pat.finditer(text):
        g = m.group(1)
        n = _place_num(g) if not g.isupper() or not g.isalpha() or len(g) > 1 else _roman(g)
        if n is None:
            n = _roman(g) if g.isalpha() else None
        if n:
            yield m.start(), m.end(), n


def _prose_follows(text: str, pos: int) -> bool:
    """Prose (not a list of short entries) comes next after `pos`: the contents-list test. Up to two short heading lines may stand
    between (a BOOK heading followed by its CHAPTER I heading), then the prose."""
    rest = text[pos:pos + 3000]
    at = 0
    for _ in range(3):
        m = re.compile(r"\S.*?(?=\n[ \t]*\n|\Z)", re.S).search(rest, at)
        if not m:
            return False
        if _prose(m.group(0)):
            return True
        if len(m.group(0).split()) > 8 or "\n" in m.group(0).strip():
            return False                   # a list of entries, or a long line that is no prose: not a heading pair
        at = m.end()
    return False


def find_place(text: str, place: dict) -> int | None:
    """Offset where the asked place begins in `text`, or None. A contents entry is no heading: prose must follow it."""
    kind = place.get("kind")
    if kind == "chapter":
        try:
            at = _ot().chapter_at(text, int(place["n"]))
        except Exception:  # noqa: BLE001
            at = None
        if at is not None:
            return at
    if kind in PLACE_KINDS:
        for s, e, n in _heading_lines(text, {"chapter": "chapter|ch\\.?"}.get(kind, kind)):
            if n == place["n"] and _prose_follows(text, e):
                return s
        return None
    if kind == "preface":
        w = place.get("word") or "preface"
        for m in re.finditer(r"(?im)^[ \t]*%s[ \t]*[.:]?[ \t]*$" % re.escape(w), text):
            if _prose_follows(text, m.end()):
                return m.start()
    return None


def _place_label(place: dict) -> str:
    if place.get("kind") in ("preface", "beginning"):
        return "the " + str(place.get("word") or "beginning")
    return "%s %d" % (place["kind"], place["n"])


def apply_place(doc: dict, place: dict | None) -> dict:
    """Cut doc['text'] to start at the asked place (the sheet and the voice both read doc['text']); sets doc['place_note'] when the
    asked place was not found. Scripture and a text that is no chaptered book are left as they are."""
    text = str(doc.get("text") or "")
    ref = str(doc.get("ref") or "")
    if not text or "bible-api.com" in ref:
        return doc
    gut = "gutenberg.org" in ref
    kind = (place or {}).get("kind")
    if kind == "beginning":
        return doc
    if place:
        at = find_place(text, place)
        if at is not None:
            if at > 0:
                doc["text"], doc["place"] = text[at:].lstrip("\n"), _place_label(place)
            return doc
        if kind == "preface" or not (gut or _has_headings(text) or _has_place_headings(text, kind)):
            return doc                 # no such place and no chaptered book: as fetched
    if place and kind not in PLACE_KINDS and not gut:
        return doc
    # no place named (a Gutenberg book) or the asked place was not found: the first real chapter
    at = find_place(text, {"kind": "chapter", "n": 1})
    if place:
        where = _place_label(place)
        doc["place_note"] = ("I couldn't find %s, so I'm starting at %s."
                             % (where, "chapter 1" if at is not None else "the top"))
    if at:
        doc["text"], doc["place"] = text[at:].lstrip("\n"), "chapter 1"
    return doc


def _has_place_headings(text: str, kind: str) -> bool:
    return kind in PLACE_KINDS and any(True for _ in _heading_lines(text, kind))


def _has_headings(text: str) -> bool:
    try:
        return bool(_ot()._ch_heads(text))
    except Exception:  # noqa: BLE001
        return False


# A READING STARTS AT THE TEXT (b30 12-17, his Iliad and Odyssey read from theoi.com, bridge.log 07:32-07:36: about 2.5 min of
# the page's own notes and its 'THE ILIAD CONTENTS BOOK 1 ... BOOK 24' list were read before the poem, the poem's '[1]' '[8]'
# '[22]' line markers were said aloud, and its ALL-CAPS heading was read as capitals). His memory notes say 'skip the contents',
# but a reading goes to her voice word for word, so the rule lives here, on the way to the voice; the page shown is unchanged.
# CRISSA_READING_CLEAN, default 1 (0 = today, byte for byte):
#   - a CONTENTS list near the top (a short line ending in 'contents', then 3 or more short entry lines) is skipped with
#     everything before it (the site's notes, its menu): the reading starts at the first line after the list, unless his
#     ask names the contents;
#   - a run of 6 or more short lines after the last paragraph of prose (the site's link lists) is not read;
#   - bracketed line numbers ('[1]', '[611]') are not said;
#   - an ALL-CAPS heading line is said as words ('THE ILIAD BOOK 1, TRANSLATED BY A. T. MURRAY' -> 'The Iliad Book 1,
#     Translated by A. T. Murray'); Roman numerals and initials keep their capitals.
READING_CLEAN_ENV = "CRISSA_READING_CLEAN"
CLEAN_TOP_CHARS = 8000               # a contents list is looked for in the page's top only
CLEAN_ENTRY_WORDS = 8                # an entry / link line: at most this many words
CLEAN_MIN_ENTRIES = 3
CLEAN_TAIL_LINES = 6
CLEAN_BODY_WORDS = 200               # the text after a skipped list must hold at least this much
_CONTENTS_LINE = re.compile(r"(?i)^[^\n]{0,60}\bcontents\s*:?\s*$")
_ASKS_CONTENTS = re.compile(r"(?i)\b(?:contents|table of contents|chapter list|list of (?:chapters|books))\b")
_LINE_MARK = re.compile(r"[ \t]*\[\d{1,4}\][ \t]*")
_SMALL = {"a", "an", "and", "as", "at", "by", "for", "from", "in", "into", "of", "on", "or", "the", "to", "with"}
_ROMAN_TOKEN = re.compile(r"(?=[MDCLXVI]{2,})M{0,3}(?:CM|CD|D?C{0,3})(?:XC|XL|L?X{0,3})(?:IX|IV|V?I{0,3})")


def reading_clean_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(READING_CLEAN_ENV, "1")).strip().lower() not in ("0", "off", "false", "no", "")


def _short(line: str) -> bool:
    t = line.strip()
    return bool(t) and len(t.split()) <= CLEAN_ENTRY_WORDS and not re.search(r"[.!;:]\s*$", t)


def _prose(para: str) -> bool:
    t = " ".join(para.split())
    return len(t.split()) >= 12 and bool(re.search(r"[.!?;,]", t))


def _contents_end(text: str) -> int | None:
    """Where the reading starts after a contents list near the top (an offset into text), or None when there is none."""
    top = text[:CLEAN_TOP_CHARS]
    for m in re.finditer(r"(?m)^.*$", top):
        ln = m.group(0)
        if not _CONTENTS_LINE.match(ln.strip()) or len(ln.split()) > CLEAN_ENTRY_WORDS:
            continue
        pos, entries, first, last_short = m.end(), 0, None, None
        for e in re.finditer(r"(?m)^.*$", text[pos:]):
            s = e.group(0)
            if not s.strip():
                continue
            if _short(s):
                entries += 1
                first = first if first is not None else s.strip()
                last_short = (pos + e.start(), s.strip())
                continue
            if entries < CLEAN_MIN_ENTRIES:
                break
            at = pos + e.start()
            if last_short and first and last_short[1].lower() == first.lower() and entries > CLEAN_MIN_ENTRIES:
                at = last_short[0]            # the list's first entry again, just before the text: its own heading
            if len(text[at:].split()) < CLEAN_BODY_WORDS:
                return None
            return at
        return None
    return None


def _tail_start(text: str) -> int | None:
    """Where a run of short link lines after the last paragraph of prose starts (None when there is none)."""
    paras = [(m.start(), m.group(0)) for m in re.finditer(r"(?s)\S.*?(?=\n[ \t]*\n|\Z)", text)]
    last = max((i for i, (_s, p) in enumerate(paras) if _prose(p)), default=None)
    if last is None:
        return None
    tail = paras[last + 1:]
    lines = [ln for _s, p in tail for ln in p.splitlines() if ln.strip()]
    if len(lines) >= CLEAN_TAIL_LINES and all(_short(ln) or ln.strip().endswith("?") and len(ln.split()) <= CLEAN_ENTRY_WORDS
                                               for ln in lines):
        return tail[0][0]
    return None


def _caps_word(w: str, first: bool) -> str:
    core = re.sub(r"[^A-Za-z]", "", w)
    if len(core) <= 1 or _ROMAN_TOKEN.fullmatch(core) or any(ch.isdigit() for ch in w):
        return w                                  # an initial ('A.'), a Roman numeral, a number: as written
    low = w.lower()
    if not first and core.lower() in _SMALL:
        return low
    i = next((k for k, ch in enumerate(low) if ch.isalpha()), 0)
    return low[:i] + low[i].upper() + low[i + 1:]


def caps_line_as_words(line: str) -> str:
    """An ALL-CAPS heading line in title case (words, not letters); any other line as it is."""
    letters = [ch for ch in line if ch.isalpha()]
    words = [w for w in re.findall(r"[A-Za-z]{2,}", line)]
    if len(letters) < 4 or len(words) < 2 or sum(ch.isupper() for ch in letters) < 0.9 * len(letters):
        return line
    out, first = [], True
    for tok in re.split(r"(\s+)", line):
        if tok.strip():
            out.append(_caps_word(tok, first))
            first = tok.rstrip()[-1:] in (":", "-", "\u2013", "\u2014")      # after 'BOOK IV:' a new title starts
        else:
            out.append(tok)
    return "".join(out)


def voice_text(text: str, asked: str = "") -> tuple[str, dict]:
    """(CRISSA_READING_CLEAN) the shown text as it goes to her voice: past a contents list, without the link lists after the
    text, without bracketed line numbers, ALL-CAPS headings as words. Returns (text, what was done); off = (text, {})."""
    t = str(text or "")
    if not reading_clean_on() or not t.strip():
        return t, {}
    did: dict = {}
    if not _ASKS_CONTENTS.search(asked or ""):
        at = _contents_end(t)
        if at:
            did["front_chars"] = at
            t = t[at:]
    else:
        did["contents_asked"] = True
    end = _tail_start(t)
    if end:
        did["tail_chars"] = len(t) - end
        t = t[:end].rstrip() + "\n"
    t, n = _LINE_MARK.subn(lambda m: " " if m.start() and t[m.start() - 1:m.start()].strip() else "", t)
    if n:
        did["line_marks"] = n
    lines = t.split("\n")
    new = [caps_line_as_words(ln) for ln in lines]
    caps = sum(1 for a, b in zip(lines, new) if a != b)
    if caps:
        did["caps_lines"] = caps
    return "\n".join(new), did
