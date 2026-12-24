"""(b30 12-17, his words: 'Maybe lets give a good logical structure to her workspace so User and she can align. Let's say library
contains books, articles, studies folders and what a json keeps track of where we are if reading?' and 'an intake folder acts like a
share for her to retrieve and process') HER LIBRARY AND HER INTAKE.

    <documents>/Library/Books/  Articles/  Studies/   one plain .txt per text, named '<Title> - <Author>.txt'
    <documents>/Library/library.json                   one entry per text: id, title, author, kind, file, source, added, chapters,
                                                       and THE PLACE {chapter, char, block_text_start, at, by}
    <documents>/Intake/  (Done/  Refused/)             the drop folder he fills from the file manager

SAVE ('save this book', 'keep a copy', 'add it to the library'): the whole text is fetched once through the existing guarded fetch
(own_tools._fetch: the Gutenberg number guard, the Office gate) and filed; one line says where it went.
BOOKMARK: while a library text is on the sheet a small watcher keeps the place the reading has reached (the player's /v1/screen
'reading' span); 'keep reading <title>' / 'carry on with the Iliad' / 'where were we' starts from the LIBRARY file at that paragraph,
no web fetch. 'Read from here' on the page moves the place too.
INTAKE ('what's in my intake', 'take in the new files'): each file goes through the existing file intake (intake.gate: type from
the bytes, the outside-reaching scan, the record in intake.jsonl) and is then FILED: a long plain text -> Library/<kind>; any other
document -> Intake/Done/ with the verdict beside it, not into the library; a refused file -> Intake/Refused/ with a reason file.
Nothing is deleted and nothing is watched: it runs only on his ask.

CRISSA_LIBRARY, default 1 (0 = today: no library, no intake, the reading roads as they were). Plain files and a json; no embeddings."""
from __future__ import annotations

import json
import os
import re
import shutil
import threading
import time
from pathlib import Path

from .home import HOME

ENV = "CRISSA_LIBRARY"
KINDS = {"book": "Books", "article": "Articles", "study": "Studies"}
STRETCH = 20000                              # the sheet's own cap (own_tools.SHOW_DOC_CHARS)
LONG_TEXT = 20000                            # a dropped plain text this long is a library text; shorter stays in Done
BOOK_CHARS = 60000
_LOCK = threading.RLock()


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(ENV, "1")).strip().lower() not in ("0", "off", "false", "no", "")


def docs_dir() -> Path:
    return Path(HOME) / "documents"


def root() -> Path:
    return docs_dir() / "Library"


def intake_dir() -> Path:
    return docs_dir() / "Intake"


def ensure() -> None:
    for k in KINDS.values():
        (root() / k).mkdir(parents=True, exist_ok=True)
    for s in ("Done", "Refused"):
        (intake_dir() / s).mkdir(parents=True, exist_ok=True)


# ---- the json --------------------------------------------------------------------------------------------------------
def index_path() -> Path:
    return root() / "library.json"


def load() -> dict:
    try:
        d = json.loads(index_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    if not isinstance(d, dict) or not isinstance(d.get("texts"), list):
        d = {"texts": []}
    return d


def save(d: dict) -> None:
    with _LOCK:
        ensure()
        p = index_path()
        tmp = p.with_name(".%s.%d.tmp" % (p.name, os.getpid()))
        tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, p)


def _words(s: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", (s or "").lower())


_SKIP = {"the", "a", "an", "of", "and", "my", "our", "book", "text", "story"}


def find(query: str) -> dict | None:
    """The library text a title names: every word of the query (the, a, of dropped) is in its title; the exact title wins."""
    want = [w for w in _words(query) if w not in _SKIP]
    if not want:
        return None
    best = None
    for t in load()["texts"]:
        have = set(_words(t.get("title", "")))
        if set(want) <= have:
            if len(have) == len(set(want)):
                return t
            best = best or t
    return best


def get(tid: str) -> dict | None:
    return next((t for t in load()["texts"] if t.get("id") == tid), None)


def latest() -> dict | None:
    """The text whose place was moved last."""
    ts = [t for t in load()["texts"] if (t.get("place") or {}).get("at")]
    return max(ts, key=lambda t: t["place"]["at"]) if ts else None


# ---- a text on disk --------------------------------------------------------------------------------------------------
def safe_name(title: str, author: str = "") -> str:
    def clean(s):
        return re.sub(r"\s+", " ", re.sub(r"[^\w\s.,'()&-]", "", s or "")).strip(" .")[:80]
    t, a = clean(title) or "Untitled", clean(author)
    return "%s - %s" % (t, a) if a else t


def _slug(s: str) -> str:
    return "-".join(_words(s))[:60] or "text"


def text_of(entry: dict) -> str:
    try:
        return (root() / str(entry.get("file") or "")).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def chapters(text: str) -> list[dict]:
    """[{n, title, start_char}] from CHAPTER / BOOK / PART / Roman / numbered headings (the heading rule of crissa_doc_follow); a
    heading named twice (the printed contents, then the chapter itself) is kept where the chapter starts."""
    try:
        import crissa_doc_follow as F
        head = F._HEAD
    except Exception:  # noqa: BLE001
        head = re.compile(r"^(?:book|chapter|part)\s+(?:[ivxlcdm]+|\d+)\b.*$", re.I)
    found, pos = [], 0
    for raw in str(text or "").split("\n"):
        t = raw.strip()
        if t and len(t) <= 90 and not re.match(r"(?i)(?:table\s+of\s+)?contents\b", t):
            m = head.match(t)
            if m:
                found.append((t, pos + len(raw) - len(raw.lstrip())))
        pos += len(raw) + 1
    last = {re.sub(r"\W+", "", lab.lower()): k for k, (lab, _o) in enumerate(found)}
    out = []
    for k, (lab, off) in enumerate(found):
        if last[re.sub(r"\W+", "", lab.lower())] == k:
            out.append({"n": len(out) + 1, "title": lab[:80], "start_char": off})
    return out if len(out) >= 2 else []


def paragraph_start(text: str, char: int) -> int:
    char = max(0, min(int(char), len(text)))
    i = text.rfind("\n\n", 0, char)
    return 0 if i < 0 else i + 2


def block_text(text: str, char: int) -> str:
    return " ".join(text[paragraph_start(text, char):][:200].split())[:60]


def add(title: str, author: str, kind: str, text: str, source: str, partial: bool = False) -> dict:
    """File a text under its kind and index it; the same title and author is replaced in place (its place kept)."""
    kind = kind if kind in KINDS else "book"
    text = text.replace("\r\n", "\n").strip() + "\n"
    with _LOCK:
        ensure()
        d = load()
        tid = _slug(title + " " + author)
        old = next((t for t in d["texts"] if t.get("id") == tid), None)
        base = safe_name(title, author)
        rel = "%s/%s.txt" % (KINDS[kind], base)
        if old and old.get("file") and old["file"] != rel:
            try:
                (root() / old["file"]).unlink()
            except OSError:
                pass
        p = root() / rel
        tmp = p.with_name(".%s.%d.tmp" % (p.name, os.getpid()))
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, p)
        entry = {"id": tid, "title": title, "author": author, "kind": kind, "file": rel, "source": source,
                 "added": time.strftime("%Y-%m-%d"), "chars": len(text), "chapters": chapters(text),
                 "place": (old or {}).get("place") or None}
        if partial:
            entry["partial"] = True
        d["texts"] = [t for t in d["texts"] if t.get("id") != tid] + [entry]
        save(d)
        return entry


def set_kind(entry: dict, kind: str) -> dict | None:
    """'that's a study': the file moves to the kind's folder (nothing is deleted)."""
    if kind not in KINDS:
        return None
    with _LOCK:
        d = load()
        t = next((x for x in d["texts"] if x.get("id") == entry.get("id")), None)
        if not t:
            return None
        rel = "%s/%s" % (KINDS[kind], Path(t["file"]).name)
        if rel != t["file"]:
            (root() / KINDS[kind]).mkdir(parents=True, exist_ok=True)
            try:
                os.replace(root() / t["file"], root() / rel)
            except OSError:
                return None
            t.update(kind=kind, file=rel)
            save(d)
        return t


# ---- the place -------------------------------------------------------------------------------------------------------
def chapter_at(entry: dict, char: int) -> dict | None:
    got = None
    for c in entry.get("chapters") or []:
        if c["start_char"] <= char:
            got = c
    return got


def set_place(tid: str, char: int, by: str = "her", snap: bool = True) -> dict | None:
    with _LOCK:
        d = load()
        t = next((x for x in d["texts"] if x.get("id") == tid), None)
        if not t:
            return None
        text = text_of(t)
        if snap:
            char = paragraph_start(text, char) if text else 0
        else:
            char = min(char, len(text))
            while char < len(text) and text[char] in "\n ":
                char += 1
        ch = chapter_at(t, char)
        t["place"] = {"chapter": ch["n"] if ch else None, "char": char, "block_text_start": block_text(text, char),
                      "at": time.strftime("%Y-%m-%dT%H:%M:%S"), "by": by}
        save(d)
        return t


def _fraction_words(f: float) -> str:
    for lim, w in ((0.08, "just started"), (0.2, "about a fifth in"), (0.29, "about a quarter in"), (0.4, "about a third in"),
                   (0.58, "about halfway"), (0.72, "about two thirds in"), (0.85, "about three quarters in"), (0.97, "nearly done")):
        if f < lim:
            return w
    return "finished"


def describe(entry: dict) -> str:
    """'Iliad, Book 2, about a third in' (a text not begun: 'Iliad, not started')."""
    pl = entry.get("place") or {}
    if not pl:
        return "%s, not started" % entry.get("title")
    ch = chapter_at(entry, int(pl.get("char") or 0))
    n = max(int(entry.get("chars") or 0), 1)
    return ", ".join(x for x in (entry.get("title"), ch["title"].title() if ch and ch["title"].isupper() else (ch or {}).get("title"),
                                 _fraction_words(int(pl.get("char") or 0) / n)) if x)


def list_line() -> str:
    ts = load()["texts"]
    if not ts:
        return "Your library is empty. Ask me to save a book and it goes in Books."
    rows = ["%s (%s; %s)" % (t["title"], t["kind"], describe(t).split(", ", 1)[1] if ", " in describe(t) else "not started")
            for t in ts]
    return "In your library: " + "; ".join(rows) + "."


# ---- the asks --------------------------------------------------------------------------------------------------------
_TAILF = re.compile(r"[\s,;:.!?]*\b(?:please|aloud|out loud|to me|for me|now|again|where we left off|where we stopped|"
                    r"from where we left off|from where we stopped|from the place we stopped|where we were)\b[\s,;:.!?]*$", re.I)
LIST_ASK = re.compile(r"\bwhat(?:'s| is| do i have| have we got)?\s+(?:in|on)\s+(?:my|the)\s+library\b|\bwhat (?:are|were) we reading\b|"
                      r"\bwhat have we been reading\b|\b(?:show|list)\s+(?:me\s+)?(?:my|the)\s+library\b", re.I)
WHERE_ASK = re.compile(r"\bwhere\s+(?:were|are)\s+we\b|\bwhere did we (?:leave off|stop|get to)\b", re.I)
CONTINUE_ASK = re.compile(r"\b(?:keep reading|carry on(?: reading)?|continue(?: reading)?|pick up(?: reading)?|resume(?: reading)?|"
                          r"go on reading)\b(?P<rest>.*)$", re.I)
SAVE_ASK = re.compile(r"\b(?:save|keep|store|file)\s+(?:a copy(?: of)?|this|that|it\b(?!\s+reading)|the (?:book|text))|"
                      r"\badd\s+(?P<what>.+?)\s+to\s+(?:the|my)\s+library\b|\bsave\s+(?P<t>.+?)\s+(?:to|in)\s+(?:the|my)\s+library\b",
                      re.I)
KIND_ASK = re.compile(r"\b(?:that'?s|it'?s|that is|make (?:it|that))\s+(?:a|an)\s+(?P<k>study|article|book)\b", re.I)
INTAKE_LIST = re.compile(r"\bwhat'?s\s+(?:in|on)\s+(?:my|the)\s+intake\b|\bwhat (?:is|have i got) in (?:my|the) intake\b", re.I)
INTAKE_TAKE = re.compile(r"\b(?:take in|process|go through|file)\s+(?:the\s+|my\s+)?(?:new\s+)?(?:files|intake|what i (?:dropped|put))"
                         r"|\bfile what i (?:dropped|put)\b", re.I)


def parse(text: str) -> dict | None:
    """{'op': list|continue|save|kind|intake_list|intake_take, 'title': str, 'kind': str}; None = not a library ask."""
    t = " ".join(str(text or "").replace("’", "'").split())
    if not t:
        return None
    if INTAKE_LIST.search(t):
        return {"op": "intake_list"}
    if INTAKE_TAKE.search(t):
        return {"op": "intake_take"}
    if LIST_ASK.search(t):
        return {"op": "list"}
    m = KIND_ASK.search(t)
    if m:
        return {"op": "kind", "kind": m.group("k").lower()}
    if WHERE_ASK.search(t):
        return {"op": "continue", "title": ""}
    m = CONTINUE_ASK.search(t)
    if m:
        rest = _TAILF.sub("", re.sub(r"^\s*(?:with|from|on|of|reading)\b\s*", "", m.group("rest").strip(), flags=re.I)).strip(" ,.;:!?")
        rest = _TAILF.sub("", rest).strip(" ,.;:!?")
        rest = re.sub(r"^(?:with|from|on|of)\s+", "", rest, flags=re.I)
        return {"op": "continue", "title": "" if re.fullmatch(r"(?:it|that|this|the book|the text|the story|where we were)?", rest, re.I) else rest}
    m = SAVE_ASK.search(t)
    if m:
        what = (m.group("what") or m.group("t") or "").strip(" ,.;:!?")
        what = "" if re.fullmatch(r"(?:it|this|that|this book|that book|the book|a copy|a copy of it)?", what, re.I) else what
        kind = next((k for k in ("study", "article") if re.search(r"\b%s\b" % k, t, re.I)), "")
        return {"op": "save", "title": what, "kind": kind}
    return None


def pick_continue(title: str, screen_title: str = "", last_recent: bool = False) -> dict | None:
    """The text a 'keep reading' goes on with. A title names it (not in the library: None, today's road). No title: the text on
    the Wall when it is a library text; else the last place moved, but only when no other reading is in the conversation."""
    if title:
        return find(title)
    if screen_title:
        return find(screen_title)
    if last_recent:
        return None
    return latest()


def stretch(text: str, start: int) -> tuple[str, int]:
    """The next shown part: from `start`, at most STRETCH characters, cut at a paragraph end."""
    start = paragraph_start(text, start) if start else 0
    seg = text[start:start + STRETCH]
    if start + STRETCH < len(text):
        cut = seg.rfind("\n\n")
        if cut > STRETCH // 2:
            seg = seg[:cut]
    return seg.strip("\n"), start


def reading_doc(entry: dict, chapter: int | None = None, resume: bool = True) -> dict | None:
    """The doc the reading road shows: from the saved place (resume), a named chapter, or the top."""
    text = text_of(entry)
    if not text.strip():
        return None
    start = 0
    ch = next((c for c in entry.get("chapters") or [] if chapter and c["n"] == chapter), None)
    if ch:
        start = ch["start_char"]
    elif resume and (entry.get("place") or {}).get("char"):
        start = int(entry["place"]["char"])
        if start >= len(text) - 20:
            start = 0
    seg, base = stretch(text, start)
    where = describe(dict(entry, place={"char": base})) if base else "the start"
    return {"step": "library", "title": entry["title"], "text": seg, "ref": str(root() / entry["file"]), "where": "your library, from "
            + (where.split(", ", 1)[1] if ", " in where else where), "lib": {"id": entry["id"], "base": base}}


def resolve_named(n) -> dict | None:
    """reading_source's library step: a named title that is in the library is read from its file (from its top or its chapter)."""
    if not on() or not n or n.get("book"):
        return None
    e = find(str(n.get("title") or ""))
    return reading_doc(e, n.get("chapter"), resume=False) if e else None


# ---- the bookmark watcher --------------------------------------------------------------------------------------------
ACTIVE: dict = {}
_GEN = [0]


def begin_reading(doc: dict, screen_fn, interval: float = 3.0, sleep=time.sleep, max_s: float = 4 * 3600) -> None:
    """A library stretch is on the sheet: keep the place the reading reaches. screen_fn() = the player's screen view (or None)."""
    lib = (doc or {}).get("lib")
    if not on() or not lib:
        return
    with _LOCK:
        _GEN[0] += 1
        gen = _GEN[0]
        ACTIVE.clear()
        ACTIVE.update(id=lib["id"], base=int(lib["base"]), title=doc["title"], stretch=str(doc["text"]), gen=gen)
    threading.Thread(target=_watch, args=(gen, screen_fn, interval, sleep, max_s), name="library-place", daemon=True).start()


def _lead(d: str) -> int:
    s = ACTIVE.get("stretch") or ""
    return s.find(d[:80]) if d else -1


def _watch(gen: int, screen_fn, interval: float, sleep, max_s: float) -> None:
    t0, misses, last, saved = time.time(), 0, None, -1
    while ACTIVE.get("gen") == gen and time.time() - t0 < max_s:
        try:
            sc = screen_fn() or {}
        except Exception:  # noqa: BLE001
            sc = {}
        d = str(sc.get("doc") or "")
        mine = bool(sc.get("up")) and str(sc.get("doc_title") or sc.get("title") or "") == ACTIVE.get("title") and _lead(d) >= 0
        misses = 0 if mine else misses + 1
        if mine and isinstance(sc.get("reading"), dict) and "start" in sc["reading"]:
            last = (_lead(d) + int(sc["reading"]["start"]), _lead(d) + int(sc["reading"].get("end") or sc["reading"]["start"]))
            at = ACTIVE["base"] + last[0]
            if paragraph_start(text_of(get(ACTIVE["id"]) or {}), at) != saved:
                saved = paragraph_start(text_of(get(ACTIVE["id"]) or {}), at)
                set_place(ACTIVE["id"], at, "her")
        if misses >= 3:
            break
        sleep(interval)
    if last and ACTIVE.get("gen") == gen and last[1] >= len(ACTIVE["stretch"]) - 60:
        set_place(ACTIVE["id"], ACTIVE["base"] + len(ACTIVE["stretch"]), "her", snap=False)     # the shown part was read to its end: the next starts after it


def moved(title: str, at: int, doc_head: str, by: str = "him") -> bool:
    """'Read from here' on the page: the place moves to the paragraph he chose (at = offset in the shown text)."""
    if not ACTIVE or title != ACTIVE.get("title"):
        return False
    lead = _lead(doc_head)
    if lead < 0:
        return False
    return set_place(ACTIVE["id"], ACTIVE["base"] + lead + int(at), by) is not None


# ---- save ------------------------------------------------------------------------------------------------------------
def _fetch_default(url: str) -> str:
    from . import own_tools
    return own_tools._fetch(url)


def fetch_whole(title: str, author: str = "", ref: str = "", fetch=None) -> tuple[str, str, bool, str]:
    """(text, source url, partial, '') or ('', '', False, reason). Gutenberg through the search page (the number guard sees the
    number first, then the plain text); a shown page's own address when it is not a Gutenberg one."""
    fetch = fetch or _fetch_default
    if ref and re.match(r"https?://", ref) and "gutenberg.org" not in ref:
        got = fetch(ref)
        return ("", "", False, got) if got.startswith("NOT DONE") or not got.strip() else (got, ref, False, "")
    q = "+".join(re.findall(r"\w+", title) + re.findall(r"\w+", author))
    page = fetch("https://www.gutenberg.org/ebooks/search/?query=" + q)
    if page.startswith("NOT DONE"):
        return "", "", False, page
    want = [w for w in _words(title) if w not in _SKIP]
    for i in list(dict.fromkeys(re.findall(r"/ebooks/(\d+)", page)))[:3]:
        got = fetch("https://www.gutenberg.org/ebooks/%s" % i)
        if got.startswith("NOT DONE") or not got.strip():
            continue
        if want and not set(want) <= set(_words(got[:1500])):
            continue                                              # a wrong book is never filed
        m0 = re.search(r"\*\*\* ?START OF (?:THE|THIS) PROJECT GUTENBERG EBOOK[^*]*\*\*\*", got)
        body = got[m0.end():] if m0 else got
        m1 = re.search(r"\*\*\* ?END OF (?:THE|THIS) PROJECT GUTENBERG EBOOK", body)
        return (body[:m1.start()] if m1 else body).strip(), "https://www.gutenberg.org/ebooks/%s" % i, m1 is None, ""
    return "", "", False, "NOT DONE: no search result named %s" % title


def save_text(title: str, author: str = "", kind: str = "", ref: str = "", fetch=None) -> str:
    """The line she says: where it went (or why it did not)."""
    if not on():
        return ""
    title = " ".join(str(title or "").split())
    if not title:
        return "Tell me which book to save."
    old = find(title)
    if old and old["title"].lower() == title.lower():
        return "%s is already in your library, in %s." % (old["title"], KINDS[old["kind"]])
    text, src, partial, why = fetch_whole(title, author, ref, fetch)
    if not text:
        return "I couldn't save %s: %s" % (title, why.replace("NOT DONE: ", "") or "no text found")
    k = kind if kind in KINDS else ("book" if "gutenberg.org" in src else "article")
    e = add(title, author, k, text, src, partial)
    LAST_FILED.update(id=e["id"], at=time.time())
    return "Saved %s in your library, under %s%s." % (e["title"], KINDS[k], " (only the first part came through)" if partial else "")


LAST_FILED: dict = {"id": "", "at": 0.0}


def kind_line(kind: str) -> str:
    e = get(LAST_FILED.get("id", "")) if time.time() - float(LAST_FILED.get("at") or 0) < 3600 else None
    if not e:
        return "I haven't filed anything just now."
    t = set_kind(e, kind)
    return "Moved %s to %s." % (e["title"], KINDS[kind]) if t else "I couldn't move it."


# ---- intake ----------------------------------------------------------------------------------------------------------
def new_files() -> list[Path]:
    d = intake_dir()
    try:
        return sorted(p for p in d.iterdir() if p.is_file() and not p.name.startswith("."))
    except OSError:
        return []


def intake_line() -> str:
    fs = new_files()
    if not fs:
        return "Your intake folder is empty."
    names = ", ".join(p.name for p in fs[:6]) + (" and %d more" % (len(fs) - 6) if len(fs) > 6 else "")
    return "In your intake: %d new file%s (%s). Say 'take in the new files' and I'll go through them." % (
        len(fs), "" if len(fs) == 1 else "s", names)


def _unique(dest: Path) -> Path:
    if not dest.exists():
        return dest
    for i in range(2, 100):
        c = dest.with_name("%s (%d)%s" % (dest.stem, i, dest.suffix))
        if not c.exists():
            return c
    return dest.with_name("%s (%d)%s" % (dest.stem, int(time.time()), dest.suffix))


def _title_author(stem: str) -> tuple[str, str]:
    t, _, a = stem.partition(" - ")
    return t.strip() or stem, a.strip()


def _plain_text(p: Path) -> str:
    ext = p.suffix.lower()
    try:
        if ext in (".txt", ".text", ".md"):
            return p.read_text(encoding="utf-8", errors="replace")
        if ext == ".docx":
            from . import local_docs
            return local_docs.read_docx(p)[0]
    except Exception:  # noqa: BLE001
        return ""
    return ""


def take_in(gate=None) -> str:
    """Go through every file in Intake/ once: the file intake first, then file it. One summary line."""
    if not on():
        return ""
    ensure()
    if gate is None:
        from . import intake as _in
        gate = _in.gate
    fs = new_files()
    if not fs:
        return "Your intake folder is empty."
    lib, done, refused = [], [], []
    for p in fs:
        try:
            action, sentence, rp = gate(p)
        except Exception as e:  # noqa: BLE001
            action, sentence, rp = "refuse", "the intake check failed (%s)" % type(e).__name__, None
        if action == "refuse":
            dest = _unique(intake_dir() / "Refused" / p.name)
            shutil.move(str(p), str(dest))
            dest.with_name(dest.name + ".reason.txt").write_text((sentence or "refused at intake").strip().splitlines()[0] + "\n",
                                                                 encoding="utf-8")
            refused.append(p.name)
            continue
        text = _plain_text(rp or p)
        dest = _unique(intake_dir() / "Done" / p.name)
        shutil.move(str(p), str(dest))
        if len(text) >= LONG_TEXT:
            title, author = _title_author(p.stem)
            head = text[:3000].lower()
            kind = ("study" if "abstract" in head and re.search(r"\b(?:references|methods|results)\b", text.lower())
                    else "book" if len(text) >= BOOK_CHARS else "article")
            e = add(title, author, kind, text, "his file")
            LAST_FILED.update(id=e["id"], at=time.time())
            lib.append("%s as %s" % (e["title"], kind))
            dest.with_name(dest.name + ".verdict.txt").write_text("filed in Library/%s; %s\n" % (e["file"], sentence or "read"),
                                                                  encoding="utf-8")
        else:
            done.append(p.name)
            dest.with_name(dest.name + ".verdict.txt").write_text("left here; %s\n" % (sentence or "read"), encoding="utf-8")
    bits = []
    if lib:
        bits.append("Filed in the library: " + "; ".join(lib) + ". Say 'that's a study' to change the last one")
    if done:
        bits.append("%d other file%s checked and left in Done" % (len(done), "" if len(done) == 1 else "s"))
    if refused:
        bits.append("%d refused and put in Refused with the reason beside %s" % (len(refused), "it" if len(refused) == 1 else "them"))
    return ". ".join(bits) + "."
