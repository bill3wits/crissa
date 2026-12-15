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
    if n.get("chapter"):
        out["chapter"] = n["chapter"]
    return out


def named_text(ask: str) -> Named | None:
    """The text a read ask names: "Could you read from Genesis?" -> Genesis (chapter None, scripture); "read Walden" ->
    Walden; "read If by Rudyard Kipling to me" -> If (author Rudyard Kipling). None when no title is left."""
    t = " ".join((ask or "").replace("’", "'").split())
    t = re.sub(r"[?!.]+$", "", t).strip()
    t = _AND_SHOW.sub("", t)
    m = _LEAD.match(t)
    if not m:
        return None
    rest = _clean_filler(_TAIL.sub("", t[m.end():]).strip(" ,.;:"))
    rest = FROM_MEMORY_ASK.sub("", rest).strip(" ,.;:")
    rest = re.sub(r"^(?:the\s+)?(?:book|gospel)\s+(?:of|according to)\s+", "", rest, flags=re.I)
    if last_title_on():
        bm = _BARE_CHAPTER.match(rest)
        if bm and not re.match(r"^[\s,;:]*(?:of|from|in)\b", bm.group(2), re.I):
            return Named(title="", chapter=_num(bm.group(1)), book="", author="", bare=True)      # chatter after it is no title
        if _BARE_REST.fullmatch(rest):
            return Named(title="", chapter=None, book="", author="", bare=True)
    chapter = None
    cm = _CHAPTER.search(rest)
    if cm:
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
    return Named(title=title, chapter=chapter, book=book, author=author)


def display_title(n: Named) -> str:
    t = str(n.get("title") or "")
    if n.get("chapter"):
        t += (" %d" % n["chapter"]) if n.get("book") else (", chapter %d" % n["chapter"])
    return t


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


def _lane_whole(ref: str, chapter: int | None, timeout: float, cap_chars: int) -> str:
    """A document's whole text from the lane: every part in order (or the part headed 'chapter N')."""
    outl = _lane("/v1/read?" + urllib.parse.urlencode({"ref": ref}), timeout)
    if not isinstance(outl, dict) or not outl.get("ok"):
        return ""
    parts = [o for o in outl.get("outline") or [] if isinstance(o, dict)]
    if chapter:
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
        if total >= cap_chars:
            break
    return "\n\n".join(out)[:cap_chars]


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
                text = _lane_whole(str(h["ref"]), n.get("chapter"), timeout, cap_chars)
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
                text = p.read_text(encoding="utf-8", errors="replace")[:cap_chars]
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
            text = _lane_whole(str(h["ref"]), n.get("chapter"), timeout, cap_chars)
            if text.strip():
                return _doc("knowledge", display_title(n), text, str(h["ref"]), "my knowledge")
    return None


def _host(url: str) -> str:
    return (urllib.parse.urlparse(url).hostname or "").removeprefix("www.")


def _web_doc(url: str, title: str, find: str = "") -> dict | None:
    fail, doc = _ot().web_read_doc(url, find=find, title=title)
    if doc is None or not str(doc.get("text") or "").strip():
        return None
    return _doc("web", doc.get("title") or title, str(doc["text"]), url, "the web page " + _host(url))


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


def step_web(n: Named, deadline: float, search: bool = True) -> dict | None:
    """The fixed libraries in order; then, only when `search`, the top search hit from any host."""
    ot = _ot()
    try:
        from . import tool_gate_call
        if tool_gate_call.leaf_refusal("the web step of reading a text", "calls_out"):
            return None            # (12-14) Office with a document open: the web is not reached (gap 3)
    except Exception:  # noqa: BLE001
        if str(os.environ.get("CRISSA_PRIVACY_MODE") or "").strip().lower() in ("1", "on", "true", "yes"):
            return None
    title = display_title(n)
    for kind, url in web_urls(n):
        if time.time() >= deadline:
            return None
        if kind == "scripture":
            d = _web_doc(url, title)
            if d is not None:
                return d
            continue
        if kind == "gutenberg":
            page = ot._fetch(url)
            ids = re.findall(r"/ebooks/(\d+)", page) if not page.startswith("NOT DONE") else []
            if ids and time.time() < deadline:
                find = ("CHAPTER %d" % n["chapter"]) if n.get("chapter") else ""
                d = _web_doc("https://www.gutenberg.org/ebooks/%s" % ids[0], title, find=find)
                if d is None and find:
                    d = _web_doc("https://www.gutenberg.org/ebooks/%s" % ids[0], title)
                if _names_it(n, d):
                    return d
            continue
        d = _web_doc(url, title)
        if _names_it(n, d) and not re.search(r"\b(?:may refer to|disambiguation|works by)\b", str(d["text"])[:600], re.I):
            return d
    if search and ot.search_url() and time.time() < deadline:
        res = ot.web_search(" ".join(x for x in (str(n.get("title") or ""), str(n.get("author") or ""), "full text") if x))
        m = re.search(r"^\s*1\. .*? - (https?://\S+)", res, re.M)
        if m and time.time() < deadline:
            d = _web_doc(m.group(1), title)
            if _names_it(n, d):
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


def resolve(ask: str, *, private: bool, env=None, cap_chars: int | None = None,
            title: str = "") -> tuple[dict | None, dict]:
    """(doc or None, record). private=False (a turn with no tool grant on the NO_GRANT=fetch road): the web step only,
    never his files or the lane. record = {named, tried: [{step, ms, why}], ...} for the log."""
    n = named_for(ask, title, private)
    rec: dict = {"named": dict(n) if n else None, "tried": []}
    if n is None:
        return None, rec
    c1, c2, c3 = caps(env)
    cap_chars = cap_chars or int(getattr(_ot(), "SHOW_DOC_CHARS", 20000))
    steps = []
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
        if got:
            got["text"] = str(got["text"])[:cap_chars]
            note_last(n, private)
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
