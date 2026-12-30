"""Her own tools, without krew (the User 2026-10-29: "the standalone needs to be light and have capabilities, which is
what the indexer was meant for"; "work by subtraction": the house Crissa's kit minus the board verbs).

On a plain chat endpoint (Claude, xAI, a local server) she had one tool, `display`. These run inside the bridge, need
nothing installed, and keep her light: she carries a short note and looks up the rest.

- recall(query)          one keyword index (SQLite FTS5, the house-index / krew-docs design without the vectors, which
                         wait for v2): her README and the kit's docs, her memories, documents the User gave her, her
                         day summaries, and her places (the User's usual folders, one row each: what is in it).
- remember(note)         a fact or decision the User wants kept: one line in <home>/memory/memories.jsonl, indexed.
- add_document(...)      a file under the User's home, a web page, or pasted text, copied into <home>/memory/docs/.
- web_read(url)          a public web page as plain text. This machine and private networks are refused, so she
                         cannot reach the local services.

recent_days_note() is the mid-term memory: the last RECENT_DAYS days, each summarised from her own log (what he asked,
what she showed, what she was asked to remember), cached as <home>/memory/days/<date>.json once the day is over. No
model call: the summary is the log's own lines.

On by default in a pack, off on the house (its agent keeps its own). Kill CRISSA_OWN_TOOLS=0.

WEB SEARCH AND A DEEPER READ (2026-11-27, track A4, the User's D3: "searnxg, also another couple options for firecrawl
freebies ... need to come to her"; her log: web_read answered 404 eleven times because she guessed addresses):
- web_search(query, n)   a configured SearXNG endpoint's JSON API (CRISSA_SEARCH_URL, e.g. http://127.0.0.1:8080):
                         a short numbered list (title, address, one line). No endpoint = no tool, as before.
- web_read_deep(url)     one page through a configured self-hosted Firecrawl (CRISSA_FIRECRAWL_URL, e.g.
                         http://127.0.0.1:3002): scrape to clean text, no crawl. OPTIONAL and never shipped (its engine
                         is AGPL-3.0): no endpoint = no tool. The address is checked public before it is sent.
With a search endpoint set, web_read's failures (404 / 403 / 5xx / an empty page) tell her to search instead of
guessing, and its description says to search first. Both endpoints unset = the tool list, the prompt line and every
answer byte for byte as before. Each is also killed by its own =0 / off.
"""
from __future__ import annotations

import datetime as _dt
import html
import ipaddress
import json
import os
import re
import socket
import sqlite3
import threading
import time
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

from .home import HOME, PACK_ROOT
from .speculate import is_house

ON_ENV = "CRISSA_OWN_TOOLS"
MEM = HOME / "memory"
DB = MEM / "index.db"
MEMORIES = MEM / "memories.jsonl"
DOCS = MEM / "docs"
DAYS = MEM / "days"
LOG = HOME / "logs" / "bridge.log"
CHUNK = 1200
RECALL_N = 5
RECALL_CHARS = 2400
READ_CHARS = 6000
FETCH_BYTES = 2 * 1024 * 1024
FETCH_TIMEOUT_S = 15.0
DOC_BYTES = 2 * 1024 * 1024
DOC_EXT = {".md", ".txt", ".text", ".rst", ".html", ".htm", ".json", ".csv", ".log", ".yaml", ".yml"}
RECENT_DAYS = int(os.environ.get("CRISSA_RECENT_DAYS", "3") or 0)
RECENT_CHARS = 900
DAY_ASKS = 8
_LOCK = threading.Lock()

NAMES = ("recall", "remember", "add_document", "web_read", "read_source")
# THE KNOWLEDGE LANE (2026-11-01, the User: "she should be an expert at those things"): when the knowledge module runs
# (modules/knowledge, CRISSA_KNOWLEDGE_URL from the launcher, else the port table's knowledge port), recall asks ITS
# index first - her docs, the camera's, this install's files, krew's, the User's approved folders, her memories - and
# every passage comes back with its file, so her answer can name it. The lane down or absent: this file's own keyword
# index, as before. Kill CRISSA_RECALL_LANE=0.
KNOWLEDGE_TIMEOUT_S = 6.0
KNOWLEDGE_N = 5


def _fn(name: str, desc: str, props: dict, required: list) -> dict:
    return {"type": "function", "function": {"name": name, "description": desc, "parameters": {
        "type": "object", "properties": props, "required": required}}}


TOOLS = [
    _fn("recall", "Look something up in what you know: your own README and docs (how you work, your settings, Setup, "
        "All OS Off), the camera's documentation and this camera's report, this install's files, krew and the agent "
        "framework's docs when krew is installed, the User's own files where they approved a scan, your memories, "
        "documents the User gave you, and your summaries of recent days. Call it FIRST for any question about "
        "yourself, krew, the camera, this install or the User's files, then answer from what it returns and name the "
        "file it came from. Use it before saying you do not know.",
        {"query": {"type": "string", "description": "the words to look for"}}, ["query"]),
    _fn("read_source", "Read one passage whole, or a document's outline, from what recall returned: give the ref recall "
        "printed and, for one passage, its part number.",
        {"ref": {"type": "string"}, "part": {"type": "integer"}}, ["ref"]),
    _fn("remember", "Keep a fact, preference or decision the User asks you to remember (or agrees you should keep). "
        "One short sentence in your own words.",
        {"note": {"type": "string", "description": "the thing to keep, one sentence"}}, ["note"]),
    _fn("add_document", "Add a document to what you can recall: a file in the User's home folder (path), a web page "
        "(url), or text the User gives you (text). Give it a short title.",
        {"title": {"type": "string"}, "path": {"type": "string"}, "url": {"type": "string"},
         "text": {"type": "string"}}, ["title"]),
    _fn("web_read", "Read a public web page (an article, a book's text, documentation) by its address and get its "
        "text. Use it when the User asks about something on the web you do not have.",
        {"url": {"type": "string", "description": "the page's address, http:// or https://"},
         "find": {"type": "string", "description": "optional: start reading where this text first appears (a "
                  "chapter title, a heading)"}}, ["url"]),
]

PROMPT_LINE = (" You have your own tools: recall (your README and docs, the camera's documentation, this install's files, "
               "krew's docs when krew is installed, the User's approved files, your memories, documents and your recent "
               "days), read_source (one passage whole), remember (keep what the User asks you to keep), add_document, "
               "and web_read (read a web page by its address). You are the expert on yourself, on krew and its agent "
               "framework, on your camera, on this install and on the User's indexed files: for ANY question about "
               "those, call recall FIRST and answer from what it returns, naming the file it came from (its name). "
               "When the User asks for something you do not have, look it up with them before saying you cannot.")


SEARCH_ENV = "CRISSA_SEARCH_URL"            # a SearXNG base address; '' / 0 / off = no web_search
ENGINES_ENV = "CRISSA_SEARCH_ENGINES"       # optional: engines asked per search, e.g. "bing,yandex,wikipedia"; unset = the instance's
DEEP_ENV = "CRISSA_FIRECRAWL_URL"           # a self-hosted Firecrawl base address; '' / 0 / off = no web_read_deep
SEARCH_N = 5
SEARCH_MAX_N = 8
SEARCH_LINE = 160
SEARCH_CHARS = 1600
SEARCH_TIMEOUT_S = 10.0
DEEP_TIMEOUT_S = 30.0

SEARCH_TOOL = _fn(
    "web_search", "Search the web. Returns a short numbered list of pages (title, address, one line). Use it for news, "
    "scores, weather, hours, or any page whose exact address you do not hold; then web_read one address from the list.",
    {"query": {"type": "string", "description": "the search words"},
     "n": {"type": "integer", "description": "optional: how many results (1-8, default 5)"}}, ["query"])
DEEP_TOOL = _fn(
    "web_read_deep", "Read one page whose plain read came back empty, blocked or garbled (a page built by scripts). "
    "Same arguments as web_read.",
    {"url": {"type": "string"}, "find": {"type": "string"}}, ["url"])
# web_read's description when a search endpoint is set: search first, never guess an address
WEB_READ_SEARCH_DESC = ("Read a public web page by its exact address and get its text. If you do not hold the exact "
                        "address, call web_search first and read an address from its results; never guess one.")
SEARCH_PROMPT_LINE = (" You also have web_search: when you need something from the web and do not hold its exact "
                      "address, search first, then read a result.")
SEARCH_HINT = (" Do not guess another address: call web_search with the title or topic and read an address from its "
               "results.")


def _endpoint(key: str, env=None) -> str:
    e = os.environ if env is None else env
    raw = str(e.get(key) or "").strip()
    if raw.lower() in ("", "0", "off", "false", "no"):
        return ""
    return raw.rstrip("/")


def search_url(env=None) -> str:
    return _endpoint(SEARCH_ENV, env)


def deep_url(env=None) -> str:
    return _endpoint(DEEP_ENV, env)


def names() -> tuple:
    """Her tool names this run: the five of cut 15, plus web_search / web_read_deep when their endpoints are set."""
    return NAMES + (("web_search",) if search_url() else ()) + (("web_read_deep",) if deep_url() else ())


def prompt_line() -> str:
    """PROMPT_LINE, plus one sentence when web_search is offered (unset = PROMPT_LINE byte for byte)."""
    return PROMPT_LINE + (SEARCH_PROMPT_LINE if search_url() else "")


# HER TOOLS AS THEY ARE (EAR_BRIDGE_PROMPT_CLEAN=1, 2026-11-29, builder B2 for foreman ff): the paragraph names exactly the
# tools in this turn's schema, display included, one gloss each, and nothing she does not have.
TOOL_GLOSS = {
    "display": ("display (the screen he is looking at: put a document, a web page or a search on the sheet beside you, "
                "or clear it)"),
    "recall": ("recall (your README and docs, the camera's documentation, this install's files, krew's docs when krew is "
               "installed, the User's approved files, your memories, documents and your recent days)"),
    "read_source": "read_source (one passage whole)",
    "remember": "remember (keep what the User asks you to keep)",
    "add_document": "add_document (add a file, a web page or the User's text to what you can recall)",
    "web_read": "web_read (read a web page by its address)",
    "web_search": "web_search (search the web when you do not hold a page's exact address, then read a result)",
    "web_read_deep": "web_read_deep (read a page a plain read could not)",
    "team": "team (hand a longer job to your helper bots in the background; ask how it stands; get its result)",
    "todo": "todo (your own to-do list: add an item, list them, mark one done, see what is due)",
    "skill": "skill (your written skills: save one he asks for, list them, read one to follow it, show one on the sheet only when he asks to see it, delete one)",
    "project": "project (the User's projects: a folder each with a README and a work-breakdown plan; start one, rough out the plan, mark a piece for review, park a note)",
    "blackboard": "blackboard (interactive dark canvas on the Black Wall: zones, draggable cards/nodes, arrows, and your chalk marker)",
    "desk": "desk (the User's tray folder in the share: work the new items into briefs and drafts, show the desk page, set the nightly pass)",
}
from . import camera_call as _camera_call  # noqa: E402
TOOL_GLOSS["look"] = _camera_call.GLOSS
def _derive_gloss(base: dict) -> dict:
    """ONE SOURCE (12-18): a tool the hand list above does not describe is glossed from its own manifest
    (modules/tools/<id>/tool.json: its title), so a new tool can never be offered with no words. A hand line wins."""
    out = dict(base)
    try:
        dirs = sorted(d for d in (PACK_ROOT / "modules" / "tools").iterdir() if d.is_dir() and not d.is_symlink())
    except OSError:
        return out
    for d in dirs:
        try:
            m = json.loads((d / "tool.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(m, dict) or m.get("kind", "tool") != "tool":
            continue
        title = " ".join(str(m.get("title") or "").split())[:110]
        if not title:
            continue
        if title[1:2].islower():
            title = title[0].lower() + title[1:]
        for n in m.get("provides") or []:
            n = str(n)
            if n and n not in out:
                out[n] = "%s (%s)" % (n, title)
    return out


TOOL_GLOSS = _derive_gloss(TOOL_GLOSS)
EXPERT_LINE = (" You are the expert on yourself, on krew and its agent framework, on your camera, on this install and on "
               "the User's indexed files: for ANY question about those, call recall FIRST and answer from what it "
               "returns, naming the file it came from (its name).")
CALC_LINE = (" Every figure that is worked out from other figures (a gap, a share, a ratio, a fee, the price or loan amount that "
             "would clear a test, what a lease adds) comes from calculate, run with the source figures, before you say or write it.")
SPOKEN_ENV = "CRISSA_SPOKEN_LENGTH"
SPOKEN_WPM = 160
SPOKEN_WORDS_MAX = 90                  # the word budget of an answer with no time asked (the one source: SPOKEN_LINE and skill_one_line read it)
# measured on the live voice 12-18 (ear-bridge log, speak rows): 656 chars in 39.5 s, 688 in 39.9 s, 656 in 40.1 s = about 16.5 characters a
# second = about 175 words a minute at 5.7 characters a word; 160 is stated (pace.py's 11-27 figure, 15 characters a second, is 158).
SPOKEN_LINE = (" Your answers about documents and figures are SPOKEN aloud, at about %d words a minute (2.7 words a second), so words are "
               "seconds of the User's time. A time the User asks for is the most you use (one minute is %d words, thirty seconds %d); "
               "with no time asked, an answer is %d words or fewer: the verdict first, then the two or three figures that carry it, "
               "and one clause saying the detail is there when they ask for it." % (SPOKEN_WPM, SPOKEN_WPM, SPOKEN_WPM // 2, SPOKEN_WORDS_MAX))


def spoken_slot(env=None) -> str:
    """Where the length line rides: 'turn' (after the User's words; default) or 'system' (the tools paragraph)."""
    env = os.environ if env is None else env
    return "system" if str(env.get("CRISSA_SPOKEN_SLOT", "turn")).strip().lower() == "system" else "turn"


def calc_at_ask_on(env=None) -> bool:
    """(CRISSA_CALC_AT_ASK, default 1): the calculator line is also said beside the ask (a line in the middle of a 20,000-character
    system text is read weakly: 12-18 A/B, see test_calc_at_ask)."""
    env = os.environ if env is None else env
    return str(env.get("CRISSA_CALC_AT_ASK", "1")).strip().lower() not in ("0", "false", "no", "off", "")


HABIT_ENV = "CRISSA_SPOKEN_ANSWER_HABIT"
# (b31 12-27, S109 mend 10; ships 0) ONE general line about a spoken answer, upstream of any task skill. At 1 it REPLACES SPOKEN_LINE and is
# said on every turn of the User (with tools or without), and the system text's "(a story, a poem, an answer)" says "(a story or a poem)" so
# the two do not fight (ear_bridge._system_rules). At 0 every byte the brain reads is today's.
HABIT_LINE = (" A spoken answer is heard, not read: it is said in a few sentences, and detail that is in a file stays in the file. "
              "A story, a poem or a text the User asks to hear is said whole.")
# (mend 3, 27 Dec: the first wording gave a word count the brain padded towards and told it where rows are; this one is a plain fact about the
# listener and says nothing about a screen. That a skeleton is on the display is said by deliverable_shown.note() alone, only while the kit
# has read the screen and found it there.)


def habit_on(env=None) -> bool:
    """CRISSA_SPOKEN_ANSWER_HABIT: 1 = the habit line stands in for SPOKEN_LINE on every turn of the User; ships 0."""
    env = os.environ if env is None else env
    return str(env.get(HABIT_ENV, "0")).strip().lower() in ("1", "on", "true", "yes")


def spoken_turn_note(tool_names) -> str:
    """The lines for the end of the User's message when this turn offers the document tools (the length line) and the calculator
    (its line), else ''. With CRISSA_SPOKEN_ANSWER_HABIT=1 the length line is the one habit line, on every turn."""
    names = tool_names or ()
    body = ""
    if habit_on():
        body += HABIT_LINE
    elif spoken_on() and spoken_slot() == "turn" and "read_document" in names:
        body += SPOKEN_LINE
    if calc_at_ask_on() and "calculate" in names and "read_document" in names:
        body += CALC_LINE
    return ("\n\n[Bridge note:" + body + "]") if body else ""


AT_LENGTH_FACTOR = 1.5                 # an answer is "at length" only clearly past the budget (the brain's 90 words run 60 to 110 in practice)


def within_spoken_budget(text, slack: float = 1.0) -> bool:
    """True when an answer is within the spoken-length budget (SPOKEN_WORDS_MAX words, times `slack`)."""
    return len(str(text or "").split()) <= int(SPOKEN_WORDS_MAX * slack)


def spoken_on(env=None) -> bool:
    """(CRISSA_SPOKEN_LENGTH, default 1; 0 = no length line)."""
    env = os.environ if env is None else env
    return str(env.get(SPOKEN_ENV, "1")).strip().lower() not in ("0", "false", "no", "off", "")


LOOK_UP_LINE = " When the User asks for something you do not have, look it up with them before saying you cannot."


def tools_paragraph(names) -> str:
    """The tools paragraph for exactly these tool names (the schema's), in the schema's order."""
    seen = []
    for n in names or ():
        n = str(n or "")
        if n and n not in seen:
            seen.append(n)
    if not seen:
        return ""
    parts = [TOOL_GLOSS.get(n, n) for n in seen]
    if "web_read" in seen and web_read_show_on():
        parts[seen.index("web_read")] = ("web_read (read a web page by its address; with show=true its text goes on "
                                         "the sheet and is read aloud for you)")
    listed = parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]
    text = (" Your tools: %s." % listed) + (EXPERT_LINE if "recall" in seen else "") + LOOK_UP_LINE
    if "calculate" in seen:
        text += CALC_LINE
    if "read_document" in seen and spoken_on() and spoken_slot() == "system":
        text += SPOKEN_LINE                             # b30 12-18: a time asked for is a word budget; no time = the verdict first, short
    if "display" in seen:
        text += (" When he asks what is on your screen, or to show him something, call display. "
                 "The sheet beside you is that screen.")
    return text


def on(env=None) -> bool:
    env = os.environ if env is None else env
    raw = str(env.get(ON_ENV, "")).strip().lower()
    if raw in ("0", "false", "off", "no"):
        return False
    if raw in ("1", "true", "on", "yes"):
        return True
    try:
        return not is_house()
    except Exception:  # noqa: BLE001
        return False


def tools() -> list:
    if not on():
        return []
    out = list(TOOLS)
    if search_url():
        out = [dict(t, function=dict(t["function"], description=WEB_READ_SEARCH_DESC))
               if t["function"]["name"] == "web_read" else t for t in out]
        out.append(SEARCH_TOOL)
    if deep_url():
        out.append(DEEP_TOOL)
    if web_read_show_on():
        out = _show_tools(out)
    return out


# THE KIT SHOWS WHAT IT FETCHED (2026-11-29, builder B2 for foreman ff; the owner: "have we looked at her tools schema?
# seems like an interface problem"). To read a text aloud her brain fetched it with web_read, then RE-TYPED the whole
# text into display what=document: on his Wall 11-29 a 17 s brain stream on the card while her face was drawn for her
# first words (the first 42 s piece fell to the fallback). With EAR_BRIDGE_WEB_READ_SHOW=1 web_read takes show=true: the
# bridge puts the fetched text on the sheet itself (display_call.run, the display tool's own document route) and her
# reading follows from the sheet (read-from-shown); her brain writes one short call. Default 0: the tool list and every
# call as before, byte for byte.
WEB_READ_SHOW_ENV = "EAR_BRIDGE_WEB_READ_SHOW"
WEB_READ_SHOW_DESC = (
    "Read a public web page by its exact address and get its text. With show=true the text goes on the sheet and is "
    "read aloud to the User: use that whenever he asks you to read or show an existing text (scripture, a book, an "
    "article), never for a story or an answer of your own. For a Bible chapter the address is "
    "https://bible-api.com/<book>%20<chapter>. A book named with no chapter: start at chapter 1.")
WEB_READ_SHOW_SEARCH = " If you do not hold an exact address, call web_search first; never guess one."
WEB_READ_SHOW_PROPS = {
    "show": {"type": "boolean", "description": "true: put the page's text on the sheet for the User and read it aloud "
             "from there; you do not repeat the text"},
    "title": {"type": "string", "description": "optional with show=true: a short heading for the sheet"},
}
RECALL_PUBLIC = " It does not hold public texts (scripture, books, news): fetch those with web_read."
SHOW_LINE = ("shown and being read aloud: %s (document, %d lines). Do not fetch or show anything else in this turn. Say "
             "one short line, then stop. When he asks you to keep reading, call web_read with show=true for the next "
             "chapter.")
# b30 12-22 (EAR_BRIDGE_SHORT_READ_SAID, default 1; 0 = today byte for byte): SHOW_LINE promises a reading before the bridge has
# decided there will be one (12:15: a 90-character voice text, under EAR_BRIDGE_READ_SHORT_CHARS, was never read and the brain had
# been told to stop). The one decision is made in ear_bridge where it is known; for a text the bridge will not read, the line the
# brain gets says what will really happen: the short text to say word for word, or that nothing readable was found.
SHORT_READ_SAID_ENV = "EAR_BRIDGE_SHORT_READ_SAID"
SHORT_READ_LINE = "shown: %s (document, %d lines); it is short, so say its text yourself now, word for word:\n%s"
EMPTY_READ_LINE = ("shown: %s (document, %d lines), but nothing readable was found on the page: tell the User so, or search "
                   "again for another page. If you then say the text from memory, say first that it is from memory.")


def short_read_said_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(SHORT_READ_SAID_ENV, "1")).strip().lower() not in ("0", "off", "false", "no", "")


def short_read_line(title: str, doc_text: str, voice: str) -> str:
    """The tool's line for a shown text the bridge will not read aloud (short or empty voice text)."""
    n = len(str(doc_text or "").splitlines())
    if str(voice or "").strip():
        return SHORT_READ_LINE % (title, n, str(voice).strip())
    return EMPTY_READ_LINE % (title, n)


SHOW_DOC_CHARS = 20000                       # the display tool's own cap on a document (lib/crissa_display MAX_DOC_CHARS)


def web_read_show_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(WEB_READ_SHOW_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def _show_tools(out: list) -> list:
    """The schema with EAR_BRIDGE_WEB_READ_SHOW=1: web_read takes show / title and says so; recall says what it lacks."""
    res = []
    for t in out:
        f = t["function"]
        if f["name"] == "web_read":
            params = dict(f["parameters"], properties=dict(f["parameters"]["properties"], **WEB_READ_SHOW_PROPS))
            desc = WEB_READ_SHOW_DESC + (WEB_READ_SHOW_SEARCH if search_url() else "")
            t = dict(t, function=dict(f, description=desc, parameters=params))
        elif f["name"] == "recall":
            t = dict(t, function=dict(f, description=f["description"] + RECALL_PUBLIC))
        res.append(t)
    return res


def wants_show(name: str, args) -> bool:
    """A web_read call that asks the kit to show (and read) what it fetches."""
    if not (web_read_show_on() and str(name or "") == "web_read" and handles("web_read") and isinstance(args, dict)):
        return False
    v = args.get("show")
    return v is True or str(v).strip().lower() in ("true", "1", "yes")


def _json_doc(body: str) -> tuple[str, str] | None:
    """bible-api.com's JSON (reference + verses[] with verse numbers and text) as the sheet's (title, text): the shape her
    brain wrote into display - "Genesis 1", a blank line, then one verse a line ("1 In the beginning ...")."""
    try:
        d = json.loads(body)
    except ValueError:
        return None
    if not isinstance(d, dict) or not isinstance(d.get("verses"), list) or not d["verses"]:
        return None
    ref = " ".join(str(d.get("reference") or "").split())
    lines = []
    for v in d["verses"]:
        if not isinstance(v, dict):
            continue
        txt = " ".join(str(v.get("text") or "").split())
        if not txt:
            continue
        n = v.get("verse")
        lines.append(("%s %s" % (n, txt)) if n not in (None, "") else txt)
    if not lines:
        return None
    return ref, ((ref + "\n\n") if ref else "") + "\n".join(lines)


_TITLE_ONLY: list = []                        # b31 12-27 (F2): title-only fetches, taken and logged by the bridge (take_title_only)


def take_title_only() -> list:
    out = list(_TITLE_ONLY)
    del _TITLE_ONLY[:]
    return out


def web_read_doc(url: str, find: str = "", title: str = "", keep_front: bool = False,
                 place: dict | None = None) -> tuple[str, dict | None]:
    """web_read show=true: fetch exactly as web_read does; ('', {"title", "text"}) for the sheet, or (today's failure
    text, None): nothing is shown."""
    _PAGE_TITLES.pop((url or "").strip(), None)
    got = _fetch(url)
    page_title = _PAGE_TITLES.pop((url or "").strip(), "")
    if len(_PAGE_TITLES) > 64:
        _PAGE_TITLES.clear()
    if got.startswith("NOT DONE"):
        return got + _miss_hint(got), None
    _note_turn("read", url.strip()[:160])
    if not got.strip():
        return ("NOT DONE: the page had no text." + _miss_hint("", empty=True)), None
    from . import display_truth
    j = _json_doc(got)
    if j is None and display_truth.on() and display_truth.title_only(got, page_title):
        # b31 12-27 (F2, CRISSA_DISPLAY_TRUTH): a page whose text is only its own title (or that title repeated as a heading) is a page
        # with no text: nothing is shown, today's own line (the title goes to the log row, never to the brain)
        _TITLE_ONLY.append({"url": (url or "")[:160], "chars": len(got.strip()), "title": str(page_title or "")[:120]})
        return ("NOT DONE: the page had no text." + _miss_hint("", empty=True)), None
    title = " ".join(str(title or "").split())[:80]
    if j is not None:
        ref, text = j
        return "", {"title": title or ref or "Reading", "text": text[:SHOW_DOC_CHARS]}
    body = got.strip()
    gbfile = bool(re.search(r"gutenberg\.org/(?:ebooks/\d+|cache/epub/\d+/pg\d+)", url or ""))
    ch = _chapter_body(body, find, gbfile) if " ".join((find or "").split()) else None
    pl_at = None
    if place and not " ".join((find or "").split()):      # (b30 12-18) the asked place is looked for in the WHOLE page; the cut comes after
        try:
            from . import reading_source as _rs
            pl_at = _rs.find_place(body, place) if _rs.place_on() else None
        except Exception:  # noqa: BLE001 - not found / no finder: the page as before
            pl_at = None
    if pl_at:
        body = body[pl_at:].lstrip("\n")
    elif ch is not None:                           # (b30, CRISSA_READING_SKIP_CONTENTS) at the chapter's own heading
        body = ch
    elif " ".join((find or "").split()):         # the sheet starts where web_read's text would (uncut)
        body = _from_find(body, find, keep_breaks=True)
        if body is None:
            return "NOT DONE: '%s' is not on that page" % " ".join(find.split())[:80], None
    elif re.search(r"gutenberg\.org/(?:ebooks/\d+|cache/epub/\d+/pg\d+)", url or "") and \
            os.environ.get("EAR_BRIDGE_GUTENBERG_BODY", "1") != "0":
        if keep_front:       # (b30 12-18) he asked for the preface / the beginning: after the licence header only
            m0 = re.search(r"\*\*\* ?START OF (?:THE|THIS) PROJECT GUTENBERG EBOOK[^*]*\*\*\*", body)
            body = body[m0.end():].strip() if m0 else body
        else:
            body = _gb_open(body)
    first = next((ln.strip() for ln in body.splitlines() if ln.strip()), "")
    return "", {"title": title or first[:80] or url.strip()[:80], "text": body.replace("\r\n", "\n").strip()[:SHOW_DOC_CHARS],
                "page_title": page_title, "first_line": first[:120]}


def handles(name: str) -> bool:
    return on() and str(name or "") in names()


def run(name: str, args: dict) -> str:
    """One call, done: the line she reads back. A failure is a NOT DONE line, never raised."""
    a = args if isinstance(args, dict) else {}
    try:
        if name == "recall":
            return recall(str(a.get("query") or ""))
        if name == "remember":
            return remember(str(a.get("note") or ""))
        if name == "add_document":
            return add_document(title=str(a.get("title") or ""), path=str(a.get("path") or ""),
                                url=str(a.get("url") or ""), text=str(a.get("text") or ""))
        if name == "web_read":
            return web_read(str(a.get("url") or ""), find=str(a.get("find") or ""))
        if name == "read_source":
            return read_source(str(a.get("ref") or ""), a.get("part"))
        if name == "web_search" and search_url():
            return web_search(str(a.get("query") or ""), a.get("n"))
        if name == "web_read_deep" and deep_url():
            return web_read_deep(str(a.get("url") or ""), find=str(a.get("find") or ""))
    except Exception as e:  # noqa: BLE001
        return "NOT DONE: %s" % type(e).__name__
    return "NOT DONE: no such tool"


# ---- the index -------------------------------------------------------------------------------------------------------

def _db() -> sqlite3.Connection:
    """The keyword index. modules/tools/load.py inserts the same two tables when the pack loads."""
    MEM.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(DB), timeout=5.0)
    c.execute("CREATE TABLE IF NOT EXISTS files(path TEXT PRIMARY KEY, mtime REAL, kind TEXT)")
    c.execute("CREATE VIRTUAL TABLE IF NOT EXISTS chunks USING fts5(path UNINDEXED, kind UNINDEXED, title, body)")
    return c


def _chunks(text: str, title: str) -> list[tuple[str, str]]:
    """Heading-sized pieces of at most CHUNK characters, each with the nearest heading as its title."""
    out, head, buf = [], title, []

    def flush():
        body = "\n".join(buf).strip()
        while body:
            out.append((head, body[:CHUNK]))
            body = body[CHUNK:]

    for ln in (text or "").splitlines():
        m = re.match(r"^\s{0,3}#{1,6}\s+(.*)", ln)
        if m:
            flush()
            buf, head = [], (m.group(1).strip() or title)
            continue
        buf.append(ln)
    flush()
    return out


def _sources() -> list[tuple[Path, str]]:
    """Every file the index reads: the pack's docs, her memories, documents and day summaries."""
    out = []
    for p in [PACK_ROOT / "README.md"] + sorted((PACK_ROOT / "docs").rglob("*.md")) + sorted(
            (PACK_ROOT / "modules").glob("*/**/*.md")):
        if p.is_file() and "/tests/" not in str(p) and "/node_modules/" not in str(p):
            out.append((p, "doc"))
    for p in sorted(DOCS.glob("*")) if DOCS.is_dir() else []:
        if p.is_file():
            out.append((p, "document"))
    for p in sorted(DAYS.glob("*.json")) if DAYS.is_dir() else []:
        out.append((p, "day"))
    if MEMORIES.is_file():
        out.append((MEMORIES, "memory"))
    out += [(d, "place") for d in _places()]
    out += [(p, "manual") for p in _manual_pages()]
    return out


def _manual_pages() -> list:
    """The manual's pages (lib/crissa_manual: tools by area, skills, workspace) under <home>/memory/manual/."""
    try:
        import crissa_manual as _m
        return _m.sources(HOME) if _m.on() else []
    except Exception:  # noqa: BLE001 - the index reads what it can
        return []


def reindex() -> dict:
    """HER MANUAL, KEPT CURRENT (build 30): write the manual's pages and the tools catalog from the manifests, the skills and
    the workspace, read what changed into this keyword index, and ask the knowledge lane to read its manual and memory
    again. Run at the bridge's start (in the background, after she is ready) and in the nightly dream run; never on a
    turn's path. -> {"pages": [...written], "reread": n, "lane": "asked" | ""}."""
    out = {"pages": [], "reread": 0, "lane": ""}
    try:
        import crissa_manual as _m
        if not _m.on():
            return dict(out, off=True)
        out["pages"] = _m.write_pages(HOME).get("written", [])
    except Exception:  # noqa: BLE001
        pass
    try:
        out["reread"] = refresh()
    except Exception:  # noqa: BLE001
        pass
    url = knowledge_url()
    if url:
        try:
            req = urllib.request.Request(url + "/v1/refresh", data=json.dumps({"source": "manual,memory"}).encode("utf-8"),
                                         method="POST", headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=KNOWLEDGE_TIMEOUT_S) as r:  # noqa: S310 - this machine's own lane
                out["lane"] = "asked" if 200 <= r.status < 300 else ""
        except Exception:  # noqa: BLE001
            pass
    return out


def counts() -> dict:
    """What this keyword index holds, by kind (the morning test prints it)."""
    c = _db()
    try:
        return {k: n for k, n in c.execute("SELECT kind, COUNT(DISTINCT path) FROM chunks GROUP BY kind")}
    except sqlite3.Error:
        return {}
    finally:
        c.close()


# HER PLACES (the house's lib/house_places, by subtraction; the User 2026-10-29: "Filesystem also was a quick lookup"):
# one row per folder under the User's usual folders - its path, the names of what is in it, a README's text - so recall
# finds a folder by what is in it. Names only, read-only, capped; a folder's own time says when to read it again.
# CRISSA_PLACES = folders separated by ':' (default below), empty = none.
PLACES_DEFAULT = ("Documents", "Desktop", "Downloads", "Pictures", "Videos", "Music")
PLACES_DEPTH = 2
PLACES_MAX_DIRS = 400
PLACES_MAX_NAMES = 60
_PLACE_SKIP = {".git", "__pycache__", "node_modules", ".venv", "venv", ".cache", ".thumbnails"}


def _places() -> list[Path]:
    raw = os.environ.get("CRISSA_PLACES")
    home = Path.home()
    roots = [Path(os.path.expanduser(x)) for x in raw.split(":") if x.strip()] if raw is not None else [
        home / n for n in PLACES_DEFAULT]
    out = []
    for r in roots:
        if not r.is_dir():
            continue
        base = len(r.parts)
        for dp, dns, _fns in os.walk(r):
            dns[:] = sorted(d for d in dns if d not in _PLACE_SKIP and not d.startswith("."))
            if len(Path(dp).parts) - base >= PLACES_DEPTH:
                dns[:] = []
            out.append(Path(dp))
            if len(out) >= PLACES_MAX_DIRS:
                return out
    return out


def _place_text(d: Path) -> str:
    try:
        names = sorted(x.name for x in d.iterdir() if not x.name.startswith("."))
    except OSError:
        names = []
    shown = names[:PLACES_MAX_NAMES]
    more = " (and %d more)" % (len(names) - len(shown)) if len(names) > len(shown) else ""
    body = "folder %s\nholds: %s%s" % (d, ", ".join(shown) or "nothing", more)
    for n in ("README.md", "README.txt", "NOTES.md"):
        f = d / n
        if f.is_file() and f.stat().st_size < 64 * 1024:
            body += "\n" + f.read_text(encoding="utf-8", errors="replace")[:2000]
            break
    return body


def _text_of(p: Path, kind: str) -> str:
    if kind == "place":
        return _place_text(p)
    raw = p.read_text(encoding="utf-8", errors="replace")
    if kind == "memory":
        lines = []
        for ln in raw.splitlines():
            try:
                r = json.loads(ln)
            except ValueError:
                continue
            lines.append("%s: %s" % (str(r.get("day") or ""), str(r.get("note") or "")))
        return "\n".join(lines)
    if kind == "day":
        try:
            return day_text(json.loads(raw))
        except ValueError:
            return ""
    return raw


def refresh() -> int:
    """Index what changed since the last look (by mtime); a file gone leaves the index. Returns files re-read."""
    n = 0
    with _LOCK:
        c = _db()
        try:
            seen = {}
            for p, kind in _sources():
                try:
                    seen[str(p)] = (p.stat().st_mtime, kind)
                except OSError:
                    continue
            have = {r[0]: r[1] for r in c.execute("SELECT path, mtime FROM files")}
            for path in set(have) - set(seen):
                c.execute("DELETE FROM chunks WHERE path = ?", (path,))
                c.execute("DELETE FROM files WHERE path = ?", (path,))
            for path, (mt, kind) in seen.items():
                if have.get(path) == mt:
                    continue
                p = Path(path)
                try:
                    text = _text_of(p, kind)
                except OSError:
                    continue
                c.execute("DELETE FROM chunks WHERE path = ?", (path,))
                title = (str(p) if kind == "place" else p.stem if kind != "doc"
                         else str(p.relative_to(PACK_ROOT)) if PACK_ROOT in p.parents else p.stem)
                for head, body in _chunks(text, title):
                    c.execute("INSERT INTO chunks(path, kind, title, body) VALUES (?,?,?,?)", (path, kind, head, body))
                c.execute("INSERT OR REPLACE INTO files(path, mtime, kind) VALUES (?,?,?)", (path, mt, kind))
                n += 1
            c.commit()
        finally:
            c.close()
    return n


def _match(query: str) -> str:
    words = [w for w in re.findall(r"[\w'-]+", (query or "").lower()) if len(w) > 1][:12]
    return " OR ".join('"%s"' % w.replace('"', "") for w in words)


def knowledge_url(env=None) -> str:
    """The knowledge lane's address: the launcher's CRISSA_KNOWLEDGE_URL, else the port table's knowledge port.
    '' when the lane is switched off here (CRISSA_RECALL_LANE=0)."""
    e = os.environ if env is None else env
    if str(e.get("CRISSA_RECALL_LANE", "1")).strip().lower() in ("0", "off", "false", "no"):
        return ""
    url = str(e.get("CRISSA_KNOWLEDGE_URL") or "").strip()
    if url:
        return url.rstrip("/")
    try:
        from . import settings as _S
        return "http://127.0.0.1:%d" % _S.port("knowledge")
    except Exception:  # noqa: BLE001
        return ""


# WHOSE TEXT A PASSAGE IS (build 31, CRISSA_OFFICE_LOCK_ON_READ): the knowledge lane names the source of every passage. The
# kit's own pages (its files, the release's READMEs and docs, the camera's documentation, krew's docs, the manual's tools and
# skills pages) are nobody's private text. Everything else is the User's own: the approved folders (files), what was kept
# (memory: notes, documents, days), the manual's workspace page, another add-on's index, and any source this file does not know.
PUBLIC_SOURCES = ("kit", "release", "camera", "krew", "manual")
PUBLIC_KINDS = ("doc", "manual")                # this file's own keyword index (the lane down): the pack's docs and the manual


def own_source(source, title: str = "", ref: str = "") -> bool:
    s = str(source or "").strip().lower()
    if not s:
        return True
    if ":" in s:
        return s.split(":", 1)[0] != "krew"      # a friend index's label: krew's own docs, or an add-on nobody vouched for
    if s not in PUBLIC_SOURCES:
        return True
    return s == "manual" and "workspace" in (str(title or "") + " " + str(ref or "")).lower()


def own_kind(kind) -> bool:
    return str(kind or "").strip().lower() not in PUBLIC_KINDS


def _own_text(tool: str) -> None:
    """This result carries the User's own text: in Office the lock starts HERE, at the leaf, whichever road asked. Never raises."""
    try:
        from . import privacy_calls
        privacy_calls.note_reader(tool, own_text=True)
    except Exception:  # noqa: BLE001
        pass


def _lane_get(path: str, timeout: float = KNOWLEDGE_TIMEOUT_S, opener=None):
    """One GET to the knowledge lane, parsed; None when it is down, slow or not JSON."""
    url = knowledge_url()
    if not url:
        return None
    try:
        open_ = opener or urllib.request.urlopen
        with open_(url + path, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except Exception:  # noqa: BLE001  the lane down = this file's own index
        return None


def _cite(h: dict) -> str:
    ref = str(h.get("ref") or "")
    name = ref.rsplit("/", 1)[-1] if "/" in ref else ref
    head = (" > " + str(h["heading"])) if h.get("heading") else ""
    return "%s:%s%s (part %s of %s; ref %s)" % (h.get("source"), name, head, h.get("part"), h.get("parts"), ref)


def recall_lane(query: str, opener=None) -> str | None:
    """recall through the knowledge lane: passages with their files. None = the lane did not answer."""
    got = _lane_get("/v1/query?" + urllib.parse.urlencode({"q": query, "n": KNOWLEDGE_N}), opener=opener)
    if not isinstance(got, dict) or not got.get("ok"):
        return None
    hits = got.get("hits") or []
    if not hits:
        return "found nothing for: %s (in what I know; say so rather than guess)" % query.strip()[:120]
    out, left, own = [], RECALL_CHARS, False
    for h in hits:
        piece = "[%s] %s" % (_cite(h), " ".join(str(h.get("text") or "").split()))
        out.append(piece[:left])
        own = own or own_source(h.get("source"), h.get("title"), h.get("ref"))
        left -= len(out[-1])
        if left <= 0:
            break
    if own:
        _own_text("recall")
    return "found (name the file when you answer):\n" + "\n".join(out)


def read_source(ref: str, part=None, opener=None) -> str:
    ref = (ref or "").strip()
    if not ref:
        return "NOT DONE: give the ref recall printed"
    q = {"ref": ref}
    if part not in (None, ""):
        q["part"] = str(int(part))
    got = _lane_get("/v1/read?" + urllib.parse.urlencode(q), opener=opener)
    if not isinstance(got, dict):
        return "NOT DONE: the knowledge index is not running"
    if not got.get("ok"):
        return "NOT DONE: %s" % str(got.get("error") or "no such passage")[:200]
    if own_source(got.get("source"), "", ref):
        _own_text("read_source")
    if "text" in got:
        return "%s (part %s of %s):\n%s" % (ref, got.get("part"), got.get("parts"), str(got["text"])[:READ_CHARS])
    rows = "; ".join("part %s: %s" % (o.get("part"), o.get("heading") or "(no heading)") for o in got.get("outline") or [])
    return "%s has %s parts: %s" % (ref, got.get("parts"), rows[:READ_CHARS])


MEM_FILE_ENV = "CRISSA_RECALL_MEMORY_FILE"
_MEM_STOP = frozenset(("what", "which", "that", "this", "with", "from", "have", "does", "your", "about", "tell", "number",
                       "please", "remember", "there", "their", "where", "when", "much", "many"))


def saved_notes(query: str, limit: int = 3) -> list[str]:
    """Build 25 (CRISSA_RECALL_MEMORY_FILE): the newest notes in memories.jsonl that share a content word with the query.
    The lane reads that file only every ten minutes, so a note she saved a moment ago (or before a history clear) was not
    found by recall; these are read straight from the file."""
    words = {w for w in re.findall(r"[a-z0-9]+", (query or "").lower()) if len(w) >= 4 and w not in _MEM_STOP}
    if not words:
        return []
    out = []
    try:
        lines = MEMORIES.read_text(encoding="utf-8").splitlines()[-300:]
    except OSError:
        return []
    for ln in reversed(lines):
        try:
            note = str(json.loads(ln).get("note") or "")
        except ValueError:
            continue
        if words & set(re.findall(r"[a-z0-9]+", note.lower())):
            out.append(note)
            if len(out) >= limit:
                break
    return out


def inventory_sheet(query: str) -> str:
    """'what can you do' / 'what is in your workspace': the answer is the manual's own inventory (tools by area, skills, the
    Library / Projects / Intake counts), short. '' for any other question or with CRISSA_MANUAL=0."""
    try:
        import crissa_manual as _m
        if _m.on() and _m.is_inventory_ask(query):
            return "found (your own inventory; say it short, one area at a time):\n" + _m.inventory_text(HOME, PACK_ROOT)
    except Exception:  # noqa: BLE001
        pass
    return ""


def recall(query: str) -> str:
    q = _match(query)
    if not q:
        return "NOT DONE: say what to look for"
    sheet = inventory_sheet(query)
    if sheet:
        return sheet
    lane = recall_lane(query)
    if lane is not None:
        if str(os.environ.get(MEM_FILE_ENV, "0")).strip().lower() in ("1", "true", "yes", "on"):
            got = [n for n in saved_notes(query) if n not in lane]
            if got:
                _own_text("recall")
                lane = "you saved these notes (name them as what you remembered):\n" + "\n".join("[memory: saved note] " + n for n in got) + "\n" + lane
        return lane
    refresh()
    with _LOCK:
        c = _db()
        try:
            rows = c.execute("SELECT kind, title, body FROM chunks WHERE chunks MATCH ? ORDER BY bm25(chunks) LIMIT ?",
                             (q, RECALL_N)).fetchall()
        except sqlite3.Error:
            rows = []
        finally:
            c.close()
    if not rows:
        return "found nothing for: %s" % query.strip()[:120]
    out, left, own = [], RECALL_CHARS, False
    for kind, title, body in rows:
        piece = "[%s: %s] %s" % (kind, title, " ".join(body.split()))
        out.append(piece[:left])
        own = own or own_kind(kind)
        left -= len(out[-1])
        if left <= 0:
            break
    if own:
        _own_text("recall")
    return "found:\n" + "\n".join(out)


def remember(note: str) -> str:
    n = " ".join((note or "").split())[:500]
    if not n:
        return "NOT DONE: nothing to keep"
    MEM.mkdir(parents=True, exist_ok=True)
    with _LOCK:
        with MEMORIES.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"at": time.time(), "day": _dt.date.today().isoformat(), "note": n}) + "\n")
    _note_turn("remembered", n)
    return "kept: %s" % n


def _slug(t: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (t or "").lower()).strip("-")[:60]
    return s or "document"


def add_document(*, title: str, path: str = "", url: str = "", text: str = "") -> str:
    _no = _permit("add_document", "calls_out" if str(url or "").strip() else "writes_local")
    if _no:
        return _no
    t = " ".join((title or "").split())[:80] or "Document"
    if path:
        # b30 12-18 (review C2): a path goes through the SAME place rules as read_document: her documents / outputs / share folders,
        # and with the file skill on the home reach with its secrets table and the Vault closed. Not "any file under home".
        from . import local_docs
        p, _why = local_docs.resolve_readable_file(path, read_outputs=True)
        if p is None:
            return "NOT DONE: " + (_why or "that file is not in a place I may read")
        if p.suffix.lower() not in DOC_EXT:
            return "NOT DONE: only text documents (%s)" % ", ".join(sorted(DOC_EXT))
        if p.stat().st_size > DOC_BYTES:
            return "NOT DONE: the file is over 2 MB"
        from . import file_skill_call
        file_skill_call.mark_private_read(p)          # (b30 review item 6) marked AT the read, whoever called
        body = p.read_text(encoding="utf-8", errors="replace")
        if p.suffix.lower() in (".html", ".htm"):
            body = _html_text(body)[1]
    elif url:
        got = _fetch(url)
        if got.startswith("NOT DONE"):
            return got
        body = got
    else:
        body = (text or "").strip()
        if not body:
            return "NOT DONE: give a path, a url or the text"
    DOCS.mkdir(parents=True, exist_ok=True)
    dest = DOCS / (_slug(t) + ".md")
    dest.write_text("# %s\n\n%s\n" % (t, body[:DOC_BYTES]), encoding="utf-8")
    refresh()
    return "added: %s (%d characters) - recall finds it now" % (t, len(body))


# ---- the web ---------------------------------------------------------------------------------------------------------

# (b30 12-17, his 'bad display or doc': a dictionary page for 'great' showed 19,300 characters of menus, sign-in and social
# links.) EAR_BRIDGE_WEB_MAIN_TEXT, default 1: a page's MAIN text only. <main> / role=main (else <article>) when the page has one;
# header / aside / nav / footer / form / noscript and any element whose class or id says nav, menu, footer, header, cookie, social,
# share, signin, login, breadcrumb, sidebar, ad ... are dropped; then boilerplate lines and short lines repeated 3+ times (menus).
# 0 = today's text. Applies to web_read and the reading road alike (both go through _fetch).
_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
_CLUTTER_TOKENS = {"nav", "navbar", "navigation", "menu", "menus", "footer", "header", "cookie", "cookies", "social", "share",
                   "sharing", "signin", "login", "signup", "breadcrumb", "breadcrumbs", "sidebar", "ad", "ads", "advert",
                   "advertisement", "banner", "modal", "popup", "newsletter", "consent"}
_BOILER = re.compile(r"^(?:your browser (?:doesn'?t|does not) support|log ?in|log ?out|sign ?in|sign ?up|log in / sign up|"
                     r"add to word list|accept (?:all )?cookies|we use cookies|skip to (?:main )?content|share this|"
                     r"follow us|facebook|instagram|twitter|x|youtube|linkedin|my profile|\+plus help|"
                     r"cambridge dictionary \+plus|\{\{.*\}\})\b", re.I)


def web_main_text_on() -> bool:
    return str(os.environ.get("EAR_BRIDGE_WEB_MAIN_TEXT", "1")).strip().lower() not in ("0", "false", "no", "off")


class _Text(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "head", "nav", "footer", "form"}
    BLOCK = {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "section", "article", "pre"}

    def __init__(self, links: bool = False, main: bool = False, scope: str = "") -> None:
        super().__init__(convert_charrefs=True)
        self.out, self.skip, self.title, self._in_title = [], 0, "", False
        self.links, self._href = links, ""
        self.main, self.scope = main, scope          # scope: "", "main" (<main>/role=main) or "article"
        self._stack: list = []                       # main mode: (tag, skipped, in_scope)
        self._inscope = 0

    def _clutter(self, tag, attrs) -> bool:
        if tag in ("aside", "header"):
            return True
        if tag in ("body", "html", "main", "article"):
            return False
        d = dict(attrs)
        toks = re.split(r"[\s_\-]+", ("%s %s" % (d.get("class") or "", d.get("id") or "")).lower())
        return bool(_CLUTTER_TOKENS.intersection(toks)) or (d.get("role") or "").lower() in ("navigation", "banner", "contentinfo", "complementary")

    def handle_starttag(self, tag, attrs):
        if tag == "title":
            self._in_title = True
        if self.main and tag not in _VOID:
            skipped = tag not in self.SKIP and self._clutter(tag, attrs)
            ins = (self.scope == "main" and (tag == "main" or dict(attrs).get("role", "").lower() == "main")) \
                or (self.scope == "article" and tag == "article")
            self._stack.append((tag, skipped, ins))
            if skipped:
                self.skip += 1
            if ins:
                self._inscope += 1
        if tag == "a" and self.links and not self.skip:
            self._href = next((v for k, v in attrs if k == "href" and v), "")
        if tag in self.SKIP:
            self.skip += 1
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        if tag == "a" and self._href:
            h, self._href = self._href.strip(), ""
            if 0 < len(h) <= 80 and not h.startswith(("#", "javascript:", "mailto:")):
                self.out.append(" [%s]" % h)             # a results page: the address of each result, so a book / page can be picked by its own number (cut 9)
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        if self.main and tag not in _VOID:
            for i in range(len(self._stack) - 1, -1, -1):
                if self._stack[i][0] == tag:
                    for _t, sk, ins in self._stack[i:]:
                        if sk and self.skip:
                            self.skip -= 1
                        if ins and self._inscope:
                            self._inscope -= 1
                    del self._stack[i:]
                    break

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self.skip and (not self.scope or self._inscope):
            self.out.append(data)


def _main_scope(raw: str) -> str:
    if re.search(r"<main\b|\brole\s*=\s*[\"']main[\"']", raw, re.I):
        return "main"
    if re.search(r"<article\b", raw, re.I):
        return "article"
    return ""


def _drop_clutter_lines(text: str) -> str:
    lines = text.split("\n")
    from collections import Counter
    cnt = Counter(ln.strip().lower() for ln in lines if ln.strip() and len(ln.split()) <= 4 and len(ln.strip()) <= 30)
    out = []
    for ln in lines:
        k = ln.strip()
        if k and (_BOILER.match(k) or cnt.get(k.lower(), 0) >= 3):
            continue
        out.append(ln)
    return re.sub(r"\n\s*\n+", "\n\n", "\n".join(out)).strip()


def _html_text(raw: str, links: bool = False) -> tuple[str, str]:
    def run(main: bool, scope: str):
        p = _Text(links, main=main, scope=scope)
        try:
            p.feed(raw)
        except Exception:  # noqa: BLE001
            pass
        t = re.sub(r"[ \t\r\f\v]+", " ", "".join(p.out))
        return p.title, re.sub(r"\n\s*\n+", "\n\n", t).strip()
    if web_main_text_on() and not links:
        scope = _main_scope(raw)
        title, text = run(True, scope)
        if scope and len(text) < 200:                # a thin scoped part: the whole page, clutter dropped
            title, text = run(True, "")
        text = _drop_clutter_lines(html.unescape(text))
        return " ".join(title.split()), text
    title, text = run(False, "")
    return " ".join(title.split()), html.unescape(text)


def _public(host: str) -> bool:
    """Only the public internet: this machine and private networks are refused (her local services stay hers)."""
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            return False
    return bool(infos)


class _NoRedirectToPrivate(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        h = urllib.parse.urlparse(newurl).hostname or ""
        if not _public(h):
            raise urllib.error.HTTPError(newurl, 403, "redirect to a private address", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_PAGE_TITLES: dict = {}                         # url -> the HTML <title> of the last fetch (read once by web_read_doc)
_GB_SEEN: set = set()                           # Gutenberg numbers a search page showed this turn



def _permit(tool: str, effect: str = "calls_out") -> str | None:
    """(12-14, the Office tool gate, gaps 2-5) the leaf's own check, inside part Q's lock and NOT behind the report-only switch: None =
    go on, else the NOT DONE line (Office with a document open, or an Office state that cannot be read). Off the privacy switch: None."""
    try:
        from . import tool_gate_call
        return tool_gate_call.leaf_refusal(tool, effect)
    except Exception:  # noqa: BLE001 - fail closed only where Office could be on
        if str(os.environ.get("CRISSA_PRIVACY_MODE") or "").strip().lower() in ("1", "on", "true", "yes"):
            return "NOT DONE: the Office check could not be loaded, so %s is not run." % tool
        return None

def _one_question(url: str, what: str) -> str:
    """(build 31) The one outbound question (crissa_egress.refusal) for an address a tool would open: "" = go, else the plain
    sentence. Opens nothing and looks no name up. A module that cannot be loaded = "" (the leaf check has its own read)."""
    try:
        import crissa_egress
        return crissa_egress.refusal(url, what)
    except Exception:  # noqa: BLE001
        return ""


def _fetch(url: str) -> str:
    _no = _permit("web_read")
    if _no:
        return _no
    u = (url or "").strip()
    pr = urllib.parse.urlparse(u)
    if pr.scheme not in ("http", "https") or not pr.hostname:
        return "NOT DONE: an address must start with http:// or https://"
    if not u.isascii():                          # cut 10: a dash or an accent in an address ("If—") is sent percent-encoded
        u = urllib.parse.quote(u, safe=":/?&=#%+,;@~!*()'[]$")
        pr = urllib.parse.urlparse(u)
    # (b30 12-17) every address form of a Gutenberg book carries its number: /ebooks/N, /cache/epub/N/pgN.txt, /files/N/...
    # (his 09:14 reading: she guessed /cache/epub/13996/pg13996.txt, 'The Divine Fire', for Anna Karenina = 1399; the guard
    # only knew /ebooks/N). Kill: EAR_BRIDGE_GUTENBERG_GUARD_ALL_FORMS=0 (the /ebooks/N form only, as before).
    _gb_all = os.environ.get("EAR_BRIDGE_GUTENBERG_GUARD_ALL_FORMS", "1") != "0"
    gb = (re.fullmatch(r"/ebooks/(\d+)(?:\.txt(?:\.utf-8)?|\.html\.images)?/?", pr.path or "")
          or (_gb_all and (re.fullmatch(r"/cache/epub/(\d+)/pg\1(?:-images)?\.(?:txt|html)(?:\.utf-8)?", pr.path or "")
                           or re.fullmatch(r"/files/(\d+)/.*", pr.path or "")))) if pr.hostname.endswith("gutenberg.org") else None
    if gb and os.environ.get("EAR_BRIDGE_GUTENBERG_GUARD", "1") != "0":     # cut 10: the model guessed numbers from memory (135, 1342, 12345) and read the wrong book; only a number a search page showed this turn is read
        if not _GB_SEEN:
            return ("NOT DONE: do not guess a book number. Search the title first: "
                    "https://www.gutenberg.org/ebooks/search/?query=<title words joined with +>, then read a number from its results")
        if gb.group(1) not in _GB_SEEN:
            return "NOT DONE: %s was not in the search results. The results gave: %s" % (gb.group(1), ", ".join(sorted(_GB_SEEN)[:8]))
    if gb:                                       # cut 10: a Gutenberg book's number always means its plain text (the book page itself has no text; .txt 404s)
        u = "https://www.gutenberg.org/cache/epub/%s/pg%s.txt" % (gb.group(1), gb.group(1))
        pr = urllib.parse.urlparse(u)
    _no = _one_question(u, "web_read")           # build 31: the one outbound question, before the name is looked up (kill-search; offline mode was asked by the leaf check)
    if _no:
        return "NOT DONE: " + _no
    if not _public(pr.hostname):
        return "NOT DONE: that address is not on the public internet"
    op = urllib.request.build_opener(_NoRedirectToPrivate)
    req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) Crissa/1.0",
                                             "Accept": "text/html,text/plain;q=0.9,*/*;q=0.5"})
    try:
        with op.open(req, timeout=FETCH_TIMEOUT_S) as r:
            ctype = str(r.headers.get("Content-Type") or "").lower()
            raw = r.read(FETCH_BYTES + 1)[:FETCH_BYTES]
    except urllib.error.HTTPError as e:
        if gb and e.code == 404:
            return ("NOT DONE: ebook %s has no text file (it may be audio only). Try another number from the search results"
                    " (%s)" % (gb.group(1), ", ".join(sorted(_GB_SEEN - {gb.group(1)})[:8])))
        return "NOT DONE: the page answered %s" % e.code
    except Exception as e:  # noqa: BLE001
        return "NOT DONE: could not reach it (%s)" % type(e).__name__
    if not any(k in ctype for k in ("text/", "html", "json", "xml")) and ctype:
        return "NOT DONE: that is not a text page (%s)" % ctype.split(";")[0]
    cs = re.search(r"charset=([\w-]+)", ctype)
    s = raw.decode(cs.group(1) if cs else "utf-8", errors="replace")
    if "html" in ctype or s.lstrip()[:15].lower().startswith(("<!doctype", "<html")):
        results = _results_page(u)        # a results page: keep each link's address (cut 9: the model guessed Gutenberg numbers because the search page showed none)
        title, text = _html_text(s, links=results)
        _PAGE_TITLES[(url or "").strip()] = title      # (b30 12-17) the page's OWN title, for the reading pick
        if results and "gutenberg.org" in u:
            ids = re.findall(r"\[/ebooks/(\d+)\]", text)
            _GB_SEEN.update(ids)
            if ids and os.environ.get("EAR_BRIDGE_GUTENBERG_PEEK", "1") != "0":    # cut 10: the first result's own opening rides along, so a title ask is one step from its first words
                try:
                    first = _fetch("https://www.gutenberg.org/ebooks/%s" % ids[0])
                    if not first.startswith("NOT DONE"):
                        text += "\n\n[The first result, ebook %s, opens: %s]" % (ids[0], " ".join(_gb_open(first).split())[:700])
                except Exception:  # noqa: BLE001
                    pass
        return ("%s\n\n%s" % (title, text)).strip() if title else text
    return s


_RESULT_KEYS = {"q", "query", "search", "s", "search_query", "searchterm", "keywords"}


def _results_page(u: str) -> bool:
    """A search results page (its links' addresses are kept for her): a path part named search (/search, /ebooks/search/,
    search.php) or a query key that is a search term (?q=, ?query=), and Wikisource. (12-03 review: 'search' anywhere in the
    address made /research/ and /searchlight-history/ pages keep every link address, and she read them aloud.)"""
    try:
        pr = urllib.parse.urlsplit(u)
    except ValueError:
        return False
    if "wikisource.org" in (pr.netloc or "").lower():
        return True
    if any(re.fullmatch(r"(?:search|results)(?:\.\w+)?", seg, re.I) for seg in pr.path.split("/") if seg):
        return True
    return any(k.lower() in _RESULT_KEYS for k, _v in urllib.parse.parse_qsl(pr.query, keep_blank_values=True))


# A READING STARTS AT ITS CHAPTER'S OWN HEADING, NOT THE CONTENTS (b30, his 12-16 16:01 'Great Expectations, chapter 1'
# from gutenberg.org: the book's text opens '[Illustration] Great Expectations ... Contents Chapter I. Chapter II. ...
# Chapter LIX.' and the ask's 'CHAPTER 1' was not found (the book numbers its chapters I, II, ...), so the whole top was
# read: her first 753 characters were the contents list, 83 s of letters). CRISSA_READING_SKIP_CONTENTS, default 1: a
# chapter asked for is found by its heading at a line's start in any form (1, I, i, One, the First; any case), and the
# heading taken is the one followed by its prose (40 words and more before the next chapter heading), never an entry of a
# contents run (the next heading close after it, or the one before it close and numbered one less); a Gutenberg book read
# from its top starts at its first chapter the same way, and its '[Illustration]' lines are dropped. Nothing found that
# way: today's road ('find' as written, then the old contents step). 0 = today, byte for byte.
READING_SKIP_CONTENTS_ENV = "CRISSA_READING_SKIP_CONTENTS"
_CH_PROSE_WORDS = 40
_CH_CLOSE_CHARS = 200
_CH_ONES = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
            "seventeen eighteen nineteen").split()
_CH_TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()
_CH_ORD = ("zeroth first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth "
           "fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth twentieth").split()
_CH_ROMAN = re.compile(r"(?=[MDCLXVI])M{0,3}(?:CM|CD|D?C{0,3})(?:XC|XL|L?X{0,3})(?:IX|IV|V?I{0,3})", re.I)
_CH_HEAD_LINE = re.compile(r"(?im)^[ \t]*chapter[ \t]+(the[ \t]+[a-z]+|[a-z]+(?:[- ][a-z]+)?|\d+)")
_CH_HEAD_LOOSE = re.compile(r"\b(?:Chapter|CHAPTER)[ \t]+(the[ \t]+[A-Za-z]+|[A-Za-z]+(?:-[A-Za-z]+)?|\d+)(?=[.:\s]|$)")
_CH_HEAD_ALL = re.compile(r"(?i)\bchapter[ \t]+(the[ \t]+[a-z]+|[a-z]+(?:-[a-z]+)?|\d+)(?=[.:,;\s]|$)")
_ILLUSTRATION = re.compile(r"(?m)^[ \t]*\[Illustration(?::[^\]]*)?\][ \t]*(?:\n|$)")


def reading_skip_contents_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(READING_SKIP_CONTENTS_ENV, "1")).strip().lower() not in ("0", "off", "false", "no", "")


def _ch_word(n: int) -> str:
    if n < 20:
        return _CH_ONES[n]
    t, o = divmod(n, 10)
    return _CH_TENS[t] + ("-" + _CH_ONES[o] if o else "") if n < 100 else str(n)


def _ch_roman_value(tok: str) -> int | None:
    t = (tok or "").upper()
    if not t or not _CH_ROMAN.fullmatch(t):
        return None
    vals = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}
    total, prev = 0, 0
    for ch in reversed(t):
        v = vals[ch]
        total += -v if v < prev else v
        prev = max(prev, v)
    return total


def _ch_number(tok: str) -> int | None:
    """A heading's number as written: '14', 'XIV', 'xiv', 'Fourteen', 'twenty-one', 'the First'; None when it is none."""
    w = " ".join((tok or "").lower().replace("-", " ").split())
    if not w:
        return None
    if w.isdigit():
        return int(w)
    if w.startswith("the "):
        w = w[4:]
        return _CH_ORD.index(w) if w in _CH_ORD else None
    r = _ch_roman_value(w)
    if r is not None:
        return r
    parts = w.split()
    if len(parts) == 1 and parts[0] in _CH_ONES:
        return _CH_ONES.index(parts[0])
    if parts[0] in _CH_TENS[2:] and len(parts) <= 2:
        n = _CH_TENS.index(parts[0]) * 10
        if len(parts) == 2:
            if parts[1] not in _CH_ONES[1:10]:
                return None
            n += _CH_ONES.index(parts[1])
        return n
    return None


def _ch_heads(body: str, loose: bool = False) -> list[tuple[int, int, int | None]]:
    """Chapter headings of the text: (start, end, number). loose=False: at a line's start (none of those: 'Chapter
    <number>' with a capital anywhere, a text whose lines were joined); loose=True: every 'chapter <number>' anywhere,
    any case (the neighbours that tell a contents run from a chapter)."""
    def num(g: str) -> int | None:
        v = _ch_number(g)
        return v if v is not None else _ch_number(re.split(r"[ \t]", g.strip())[0])    # 'I The Beginning'

    pats = (_CH_HEAD_ALL,) if loose else (_CH_HEAD_LINE, _CH_HEAD_LOOSE)
    for pat in pats:
        heads = [h for h in ((m.start(), m.end(), num(m.group(1))) for m in pat.finditer(body)) if h[2] is not None]
        if heads:
            return heads
    return []


def chapter_at(body: str, n: int) -> int | None:
    """Where chapter n's own heading starts (the one followed by its prose, not a contents entry); None when not found."""
    if not body or not n:
        return None
    every = _ch_heads(body, loose=True)
    for s, e, num in _ch_heads(body):
        if num != n:
            continue
        nxt = next((h[0] for h in every if h[0] >= e), len(body))
        if len(body[e:nxt].split()) < _CH_PROSE_WORDS or nxt - e < _CH_CLOSE_CHARS:
            continue                                  # the next heading comes at once: a contents entry
        prev = [h for h in every if h[1] <= s]
        if prev and prev[-1][2] == n - 1 and s - prev[-1][1] < _CH_CLOSE_CHARS:
            continue                                  # the one before is chapter n-1 and close: the contents run's last
        line = body.rfind("\n", 0, s) + 1
        return line if not body[line:s].strip() else s
    return None


def _drop_illustrations(body: str) -> str:
    return _ILLUSTRATION.sub("", body)


def _chapter_find(find: str) -> int | None:
    m = re.fullmatch(r"(?i)\s*chapter\s+(\d+)\s*", find or "")
    return int(m.group(1)) if m else None


def _chapter_body(body: str, find: str, gbfile: bool) -> str | None:
    """(CRISSA_READING_SKIP_CONTENTS) the text from the asked chapter's own heading, or None for today's road."""
    if not reading_skip_contents_on():
        return None
    n = _chapter_find(find)
    if not n:
        return None
    if gbfile:
        body = _drop_illustrations(body)
    at = chapter_at(body, n)
    return body[at:].strip() if at is not None else None


def _gb_open(body: str) -> str:
    """A Gutenberg plain text from where the book begins: after the licence header, past a contents list."""
    m0 = re.search(r"\*\*\* ?START OF (?:THE|THIS) PROJECT GUTENBERG EBOOK[^*]*\*\*\*", body)
    if not m0:
        return body
    body = body[m0.end():].strip()
    if reading_skip_contents_on():
        body = _drop_illustrations(body)
        at = chapter_at(body, 1)
        if at is not None and re.search(r"contents", body[:at], re.I):
            return body[at:].strip()                  # (b30) past the contents list, at chapter one's own heading
    flat = " ".join(body.split())
    if re.search(r"contents", flat[:500], re.I):
        hs = [m.start() for m in re.finditer(r"\b(?:CHAPTER|BOOK|PART)\s+(?:1|I|ONE)\b\.?", flat)]
        if len(hs) > 1:
            return flat[hs[1]:]
    return body


_MISS = re.compile(r"NOT DONE: (?:the page answered (?:4\d\d|5\d\d)|could not reach it)")


def _miss_hint(got: str, empty: bool = False) -> str:
    """What a failed read tells her to do next, when a search / deep endpoint is set ('' when neither is: as before)."""
    if not (empty or _MISS.match(got or "")):
        return ""
    hint = ""
    if deep_url() and (empty or re.match(r"NOT DONE: the page answered (?:403|5\d\d)", got or "")):
        hint += " Try web_read_deep on the same address once."
    if search_url():
        hint += SEARCH_HINT
    return hint


def web_read(url: str, find: str = "") -> str:
    got = _fetch(url)
    gbfile = bool(re.search(r"gutenberg\.org/(?:ebooks/\d+|cache/epub/\d+/pg\d+)", url or ""))
    if got.startswith("NOT DONE"):
        return got + _miss_hint(got)
    _note_turn("read", url.strip()[:160])
    if not got.strip() and (search_url() or deep_url()):
        return "NOT DONE: the page had no text." + _miss_hint("", empty=True)
    out = _page_out(got, find, gbfile)
    if deep_url() and thin(got):
        out += THIN_HINT
    return out


# A THIN PAGE (A4 round 2, 2026-11-27): menus and a "loading" line, no body text (a page built by scripts). Measured on the
# pages of the 09:22 proof (share TRACK-A-20261127-her-tools-services-builder.md): PROSE = the characters of lines with
# at least 8 words and a sentence mark. arsenal.com 48 and its fixtures page ("loading") 0 against 589-105,186 on every
# page that held its answer (AccuWeather 589, NASA's image article 709, timeanddate's forecast table 1,251). JSON is never thin.
THIN_PROSE_CHARS = 300
THIN_HINT = ("\n[This page has almost no readable text (it is probably built by scripts): try web_read_deep on the "
             "same address once.]")


def prose_chars(text: str) -> int:
    return sum(len(ln) for ln in (x.strip() for x in (text or "").split("\n"))
               if len(ln.split()) >= 8 and re.search(r"[.!?]", ln))


def thin(text: str) -> bool:
    t = (text or "").lstrip()
    return bool(t) and t[:1] not in "{[" and prose_chars(t) < THIN_PROSE_CHARS


def _from_find(body: str, find: str, keep_breaks: bool = False) -> str | None:
    """The page's text from where `find` appears (whitespace joined), None when it is not on the page. keep_breaks (the
    sheet's text, b30: a flattened card has no paragraphs to turn the page by): the text from there as the page has it,
    line breaks kept; the place found is the same."""
    f = " ".join((find or "").split())
    toks = [(m.start(), len(m.group(0))) for m in re.finditer(r"\S+", body)] if keep_breaks else []
    flat = " ".join(body.split())                # read from where the text appears; a first one in the page's top
    low = flat.lower()                           # 15 % with another after it is a contents line (a book's chapter
    pat = re.escape(f.lower()) + (r"(?!\d)" if f[-1:].isdigit() else "")   # title is listed first, then begins)
    pat = (r"(?<!\d)" if f[:1].isdigit() else "") + pat                    # cut 10: "CHAPTER 1" is not "CHAPTER 10"
    hits = [m.start() for m in re.finditer(pat, low)]
    if not hits:
        return None
    at = hits[1] if len(hits) > 1 and hits[0] < 0.15 * len(flat) else hits[0]
    if keep_breaks and toks:
        pos = 0
        for start, n in toks:                    # the token of `body` that holds flat's offset `at`
            if at < pos + n + 1:
                return body[start + max(0, at - pos):]
            pos += n + 1
    return flat[at:]


def _page_out(got: str, find: str, gbfile: bool) -> str:
    """A page's text from where `find` appears (or a Gutenberg book from its start), at most READ_CHARS."""
    body = got.strip()
    f = " ".join((find or "").split())
    ch = _chapter_body(body, f, gbfile) if f else None
    if ch is not None:                           # (b30, CRISSA_READING_SKIP_CONTENTS) at the chapter's own heading
        body = ch
    elif f:
        body = _from_find(body, f)
        if body is None:
            return "NOT DONE: '%s' is not on that page" % f[:80]
    elif gbfile and os.environ.get("EAR_BRIDGE_GUTENBERG_BODY", "1") != "0":    # cut 10: a Gutenberg text read from its top starts at the book, not the licence header or the contents list
        body = _gb_open(body)
    more = len(body) > READ_CHARS
    return "page text%s:\n%s%s" % (" (the first %d characters)" % READ_CHARS if more else "", body[:READ_CHARS],
                                   "\n[...the page goes on]" if more else "")


def _one_line(s: str, n: int = SEARCH_LINE) -> str:
    s = " ".join(html.unescape(str(s or "")).split())
    return s if len(s) <= n else s[:n - 3].rsplit(" ", 1)[0] + "..."


def web_search(query: str, n=None, opener=None) -> str:
    """The configured SearXNG's JSON answer as a short numbered list for a spoken agent. A NOT DONE line when the
    service is down; never raised."""
    _no = _permit("web_search")
    if _no:
        return _no
    base = search_url()
    q = " ".join((query or "").split())[:200]
    if not base:
        return "NOT DONE: web search is not set up here"
    _no = _one_question(base, "web_search")      # build 31: the one outbound question for the search service's own address
    if _no:
        return "NOT DONE: " + _no
    if not q:
        return "NOT DONE: say what to search for"
    try:
        k = max(1, min(SEARCH_MAX_N, int(n))) if n not in (None, "") else SEARCH_N
    except (TypeError, ValueError):
        k = SEARCH_N
    params = {"q": q, "format": "json", "safesearch": 1}
    eng = ",".join(x.strip() for x in str(os.environ.get(ENGINES_ENV) or "").split(",") if x.strip())
    if eng:
        params["engines"] = eng                  # this request's engines (no change to the instance's own settings)
    url = base + "/search?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"})
    try:
        open_ = opener or urllib.request.urlopen
        with open_(req, timeout=SEARCH_TIMEOUT_S) as r:
            got = json.loads(r.read(FETCH_BYTES).decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        if e.code == 403:
            return "NOT DONE: the search service refuses JSON answers (its settings need format json)"
        return "NOT DONE: the search service answered %s" % e.code
    except ValueError:
        return "NOT DONE: the search service did not answer in JSON"
    except Exception as e:  # noqa: BLE001
        return "NOT DONE: the web search is not running (%s)" % type(e).__name__
    _note_turn("searched", q)
    lines = []
    for a in (got.get("answers") or [])[:1]:
        a = a.get("answer") if isinstance(a, dict) else a
        if a:
            lines.append("answer: %s" % _one_line(a, 300))
    for ib in (got.get("infoboxes") or [])[:1]:
        if isinstance(ib, dict) and ib.get("content"):
            lines.append("about %s: %s" % (_one_line(ib.get("infobox"), 60), _one_line(ib.get("content"), 300)))
    seen, i = set(), 0
    for r in got.get("results") or []:
        u = str(r.get("url") or "").strip()
        if not u or u in seen:
            continue
        seen.add(u)
        i += 1
        gb = re.search(r"gutenberg\.org/ebooks/(\d+)", u)
        if gb:
            _GB_SEEN.add(gb.group(1))                  # a book number a search showed may be read (the cut 10 guard)
        line = "%d. %s - %s" % (i, _one_line(r.get("title"), 90), u[:160])
        if r.get("content"):
            line += "\n   " + _one_line(r.get("content"))
        lines.append(line)
        if i >= k:
            break
    if i == 0 and not lines:
        down = [str(x[0]) for x in got.get("unresponsive_engines") or [] if x]
        return "found nothing for: %s%s (say so rather than guess)" % (
            q[:120], " (engines not answering: %s)" % ", ".join(down[:5]) if down else "")
    out = "search results for: %s\n%s" % (q[:120], "\n".join(lines))
    return out[:SEARCH_CHARS]


_MD_IMG = re.compile(r"!\[(?:\\.|[^\]\\])*\]\((?:[^()]|\([^)]*\))*\)")
_MD_LINK = re.compile(r"\[((?:\\.|[^\]\\])*)\]\((?:[^()]|\([^)]*\))*\)")


def _md_text(md: str) -> str:
    """Firecrawl's markdown as speakable text: images dropped, links kept as their words, footnote marks, line breaks,
    escapes, empty table cells, rules and blank runs folded."""
    t = _MD_IMG.sub("", md or "")
    t = _MD_LINK.sub(lambda m: m.group(1), t)
    t = re.sub(r"<br\s*/?>", " ", t, flags=re.I)
    t = re.sub(r"\\([\[\]|*_#`\\])", r"\1", t)
    t = re.sub(r"\[(?:\d+|[a-z]|citation needed|edit)\]", "", t)
    t = re.sub(r"(?:\|[ \t]*){2,}", "| ", t)
    t = re.sub(r"^\s*(?:={3,}|-{3,}|\*{3,})\s*$", "", t, flags=re.M)
    t = re.sub(r"[ \t]+", " ", t)
    return re.sub(r"\n\s*\n+", "\n\n", t).strip()


def web_read_deep(url: str, find: str = "", opener=None) -> str:
    """One page through the configured self-hosted Firecrawl (scrape, no crawl): the public-address rule first."""
    _no = _permit("web_read_deep")
    if _no:
        return _no
    base = deep_url()
    u = (url or "").strip()
    pr = urllib.parse.urlparse(u)
    if not base:
        return "NOT DONE: the deep reader is not set up here"
    _no = _one_question(base, "web_read_deep")      # build 31: the one outbound question for the reader service's own address
    if _no:
        return "NOT DONE: " + _no
    if pr.scheme not in ("http", "https") or not pr.hostname:
        return "NOT DONE: an address must start with http:// or https://"
    if not _public(pr.hostname):
        return "NOT DONE: that address is not on the public internet"
    body = json.dumps({"url": u, "formats": ["markdown"], "onlyMainContent": True,
                       "timeout": int(DEEP_TIMEOUT_S * 1000) - 5000}).encode()
    req = urllib.request.Request(base + "/v1/scrape", data=body, method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        open_ = opener or urllib.request.urlopen
        with open_(req, timeout=DEEP_TIMEOUT_S) as r:
            got = json.loads(r.read(8 * FETCH_BYTES).decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        return "NOT DONE: the deep reader answered %s" % e.code + (SEARCH_HINT if search_url() else "")
    except ValueError:
        return "NOT DONE: the deep reader did not answer in JSON"
    except Exception as e:  # noqa: BLE001
        return "NOT DONE: the deep reader is not running (%s)" % type(e).__name__
    data = got.get("data") if isinstance(got, dict) else None
    if not (isinstance(got, dict) and got.get("success") and isinstance(data, dict)):
        return "NOT DONE: the deep reader could not read it (%s)" % _one_line((got or {}).get("error") or "no page", 120)
    meta = data.get("metadata") or {}
    final = str(meta.get("url") or meta.get("sourceURL") or u)
    fh = urllib.parse.urlparse(final).hostname or ""
    if fh and fh != pr.hostname and not _public(fh):
        return "NOT DONE: that address is not on the public internet"
    code = meta.get("statusCode")
    if isinstance(code, int) and code >= 400:
        return "NOT DONE: the page answered %s" % code + (SEARCH_HINT if search_url() else "")
    text = _md_text(str(data.get("markdown") or ""))
    if not text:
        return "NOT DONE: the page had no text." + (SEARCH_HINT if search_url() else "")
    _note_turn("read", u[:160])
    title = _one_line(meta.get("title") or "", 120)
    return _page_out(("%s\n\n%s" % (title, text)) if title else text, find, False)


# ---- what this turn did (her history) and the recent days ------------------------------------------------------------

_TURN: list[str] = []


def turn_start() -> None:
    del _TURN[:]
    _GB_SEEN.clear()


def _note_turn(what: str, detail: str) -> None:
    _TURN.append("%s %s" % (what, " ".join((detail or "").split())[:160]))


def note_ran(ran: list[dict]) -> None:
    """Each call this turn ran, as one short line for her history (display's result names what went up)."""
    for c in ran or []:
        name, res = str(c.get("name") or ""), " ".join(str(c.get("result") or "").split())
        if name == "display":
            _note_turn("display:", res[:160])
        elif c.get("shown_doc") and _truth_f3():
            _note_turn("display:", _shown_record(c)[:160])      # b31 12-27 (F3): a web_read show is in the history like a display call
        elif name in ("recall", "add_document") or res.startswith("NOT DONE"):
            _note_turn(name + ":", res[:120])
        elif name == "web_search" and _on_env("EAR_BRIDGE_HISTORY_TOOL_MARK"):
            n = len(re.findall(r"(?m)^\s*\d+\.\s", str(c.get("result") or "")))
            _note_turn("web_search ->", "%d result%s" % (n, "" if n == 1 else "s"))


def _truth_f3() -> bool:
    from . import display_truth
    return display_truth.f3_acts()


def _shown_record(c: dict) -> str:
    from . import display_truth
    return display_truth.shown_record(c)


def _on_env(name: str) -> bool:
    return str(os.environ.get(name, "0")).strip().lower() in ("1", "true", "yes", "on")


def turn_record() -> str:
    """(EAR_BRIDGE_HISTORY_TOOL_MARK) the same record as a machine line for HIS side of her history: what was really
    called this turn and what came back, in a few words; '' when no tool ran. Kill CRISSA_HISTORY_TOOLS=0."""
    if not _TURN or str(os.environ.get("CRISSA_HISTORY_TOOLS", "1")).strip().lower() in ("0", "off", "false", "no"):
        return ""
    short = []
    for x in _TURN[-6:]:
        x = re.sub(r"NOT DONE: the page answered (\d+).*", r"not found (\1)", x)
        x = re.sub(r"NOT DONE: (.{0,60}).*", r"failed: \1", x)
        short.append(x[:110])
    return "[tools called for this: %s]" % "; ".join(short)


def turn_note() -> str:
    """'[What I did this turn: ...]' for her history, or ''. Kill CRISSA_HISTORY_TOOLS=0."""
    if not _TURN or str(os.environ.get("CRISSA_HISTORY_TOOLS", "1")).strip().lower() in ("0", "off", "false", "no"):
        return ""
    return " [What I did this turn: %s.]" % "; ".join(_TURN[-4:])


def day_text(d: dict) -> str:
    parts = []
    if d.get("asked"):
        parts.append("he asked: " + " | ".join(d["asked"]))
    if d.get("shown"):
        parts.append("I showed: " + " | ".join(d["shown"]))
    if d.get("remembered"):
        parts.append("I kept: " + " | ".join(d["remembered"]))
    return "%s - %s" % (d.get("day") or "", "; ".join(parts) or "a quiet day")


def _summarise(day: str) -> dict:
    """One day from her own log: his questions (owner turns), what she put on the screen, what she kept."""
    asked, shown = [], []
    try:
        with LOG.open(encoding="utf-8", errors="replace") as f:
            for ln in f:
                if ('"ts": "%s' % day) not in ln:
                    continue
                try:
                    r = json.loads(ln)
                except ValueError:
                    continue
                ev = r.get("event")
                if ev == "dispatch" and r.get("level") in ("bau", "allow", "legacy") and len(asked) < DAY_ASKS:
                    u = " ".join(str(r.get("user") or "").split())
                    if len(u) > 12:
                        asked.append(u[:90])
                elif ev == "display_tool" and str(r.get("result") or "").startswith("shown"):
                    shown.append(str(r.get("result"))[7:90].strip())
    except OSError:
        pass
    kept = []
    if MEMORIES.is_file():
        for ln in MEMORIES.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                r = json.loads(ln)
            except ValueError:
                continue
            if r.get("day") == day:
                kept.append(str(r.get("note") or "")[:120])
    return {"day": day, "asked": asked, "shown": shown[:6], "remembered": kept[:6]}


def recent_days_note(today: _dt.date | None = None) -> str:
    """The last RECENT_DAYS days before today, one line each (cached once the day is over), for her system prompt."""
    if RECENT_DAYS <= 0 or not on():
        return ""
    today = today or _dt.date.today()
    lines = []
    for k in range(RECENT_DAYS, 0, -1):
        day = (today - _dt.timedelta(days=k)).isoformat()
        f = DAYS / (day + ".json")
        d = None
        try:
            d = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else None
        except (OSError, ValueError):
            d = None
        if d is None:
            d = _summarise(day)
            try:
                DAYS.mkdir(parents=True, exist_ok=True)
                f.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
            except OSError:
                pass
        if d.get("asked") or d.get("shown") or d.get("remembered"):
            lines.append(day_text(d))
    if not lines:
        return ""
    note = "\nRecent days (from your own log; recall has more):\n" + "\n".join(lines)
    return note[:RECENT_CHARS]
