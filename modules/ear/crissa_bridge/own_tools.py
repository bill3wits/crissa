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
}
EXPERT_LINE = (" You are the expert on yourself, on krew and its agent framework, on your camera, on this install and on "
               "the User's indexed files: for ANY question about those, call recall FIRST and answer from what it "
               "returns, naming the file it came from (its name).")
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


def web_read_doc(url: str, find: str = "", title: str = "") -> tuple[str, dict | None]:
    """web_read show=true: fetch exactly as web_read does; ('', {"title", "text"}) for the sheet, or (today's failure
    text, None): nothing is shown."""
    got = _fetch(url)
    if got.startswith("NOT DONE"):
        return got + _miss_hint(got), None
    _note_turn("read", url.strip()[:160])
    if not got.strip():
        return ("NOT DONE: the page had no text." + _miss_hint("", empty=True)), None
    title = " ".join(str(title or "").split())[:80]
    j = _json_doc(got)
    if j is not None:
        ref, text = j
        return "", {"title": title or ref or "Reading", "text": text[:SHOW_DOC_CHARS]}
    body = got.strip()
    if " ".join((find or "").split()):           # the sheet starts where web_read's text would (uncut)
        body = _from_find(body, find)
        if body is None:
            return "NOT DONE: '%s' is not on that page" % " ".join(find.split())[:80], None
    elif re.search(r"gutenberg\.org/(?:ebooks/\d+|cache/epub/\d+/pg\d+)", url or "") and \
            os.environ.get("EAR_BRIDGE_GUTENBERG_BODY", "1") != "0":
        body = _gb_open(body)
    first = next((ln.strip() for ln in body.splitlines() if ln.strip()), "")
    return "", {"title": title or first[:80] or url.strip()[:80], "text": body.strip()[:SHOW_DOC_CHARS]}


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
    return out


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
    out, left = [], RECALL_CHARS
    for h in hits:
        piece = "[%s] %s" % (_cite(h), " ".join(str(h.get("text") or "").split()))
        out.append(piece[:left])
        left -= len(out[-1])
        if left <= 0:
            break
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


def recall(query: str) -> str:
    q = _match(query)
    if not q:
        return "NOT DONE: say what to look for"
    lane = recall_lane(query)
    if lane is not None:
        if str(os.environ.get(MEM_FILE_ENV, "0")).strip().lower() in ("1", "true", "yes", "on"):
            got = [n for n in saved_notes(query) if n not in lane]
            if got:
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
    out, left = [], RECALL_CHARS
    for kind, title, body in rows:
        piece = "[%s: %s] %s" % (kind, title, " ".join(body.split()))
        out.append(piece[:left])
        left -= len(out[-1])
        if left <= 0:
            break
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
        p = Path(os.path.expanduser(path)).resolve()
        home = Path.home().resolve()
        if home not in p.parents or not p.is_file():
            return "NOT DONE: a document must be a file in the User's home folder"
        if p.suffix.lower() not in DOC_EXT:
            return "NOT DONE: only text documents (%s)" % ", ".join(sorted(DOC_EXT))
        if p.stat().st_size > DOC_BYTES:
            return "NOT DONE: the file is over 2 MB"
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

class _Text(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "head", "nav", "footer", "form"}
    BLOCK = {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "section", "article", "pre"}

    def __init__(self, links: bool = False) -> None:
        super().__init__(convert_charrefs=True)
        self.out, self.skip, self.title, self._in_title = [], 0, "", False
        self.links, self._href = links, ""

    def handle_starttag(self, tag, attrs):
        if tag == "title":
            self._in_title = True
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

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self.skip:
            self.out.append(data)


def _html_text(raw: str, links: bool = False) -> tuple[str, str]:
    p = _Text(links)
    try:
        p.feed(raw)
    except Exception:  # noqa: BLE001
        pass
    text = re.sub(r"[ \t\r\f\v]+", " ", "".join(p.out))
    text = re.sub(r"\n\s*\n+", "\n\n", text).strip()
    return " ".join(p.title.split()), html.unescape(text)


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
    gb = re.fullmatch(r"/ebooks/(\d+)(?:\.txt(?:\.utf-8)?|\.html\.images)?/?", pr.path or "") if pr.hostname.endswith("gutenberg.org") else None
    if gb and os.environ.get("EAR_BRIDGE_GUTENBERG_GUARD", "1") != "0":     # cut 10: the model guessed numbers from memory (135, 1342, 12345) and read the wrong book; only a number a search page showed this turn is read
        if not _GB_SEEN:
            return ("NOT DONE: do not guess a book number. Search the title first: "
                    "https://www.gutenberg.org/ebooks/search/?query=<title words joined with +>, then read a number from its results")
        if gb.group(1) not in _GB_SEEN:
            return "NOT DONE: %s was not in the search results. The results gave: %s" % (gb.group(1), ", ".join(sorted(_GB_SEEN)[:8]))
    if gb:                                       # cut 10: a Gutenberg book's number always means its plain text (the book page itself has no text; .txt 404s)
        u = "https://www.gutenberg.org/cache/epub/%s/pg%s.txt" % (gb.group(1), gb.group(1))
        pr = urllib.parse.urlparse(u)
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


def _gb_open(body: str) -> str:
    """A Gutenberg plain text from where the book begins: after the licence header, past a contents list."""
    m0 = re.search(r"\*\*\* ?START OF (?:THE|THIS) PROJECT GUTENBERG EBOOK[^*]*\*\*\*", body)
    if not m0:
        return body
    body = body[m0.end():].strip()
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


def _from_find(body: str, find: str) -> str | None:
    """The page's text from where `find` appears (whitespace joined), None when it is not on the page."""
    f = " ".join((find or "").split())
    flat = " ".join(body.split())                # read from where the text appears; a first one in the page's top
    low = flat.lower()                           # 15 % with another after it is a contents line (a book's chapter
    pat = re.escape(f.lower()) + (r"(?!\d)" if f[-1:].isdigit() else "")   # title is listed first, then begins)
    pat = (r"(?<!\d)" if f[:1].isdigit() else "") + pat                    # cut 10: "CHAPTER 1" is not "CHAPTER 10"
    hits = [m.start() for m in re.finditer(pat, low)]
    if not hits:
        return None
    at = hits[1] if len(hits) > 1 and hits[0] < 0.15 * len(flat) else hits[0]
    return flat[at:]


def _page_out(got: str, find: str, gbfile: bool) -> str:
    """A page's text from where `find` appears (or a Gutenberg book from its start), at most READ_CHARS."""
    body = got.strip()
    f = " ".join((find or "").split())
    if f:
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
        elif name in ("recall", "add_document") or res.startswith("NOT DONE"):
            _note_turn(name + ":", res[:120])
        elif name == "web_search" and _on_env("EAR_BRIDGE_HISTORY_TOOL_MARK"):
            n = len(re.findall(r"(?m)^\s*\d+\.\s", str(c.get("result") or "")))
            _note_turn("web_search ->", "%d result%s" % (n, "" if n == 1 else "s"))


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
