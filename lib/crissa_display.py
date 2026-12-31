"""THE DISPLAY TOOL (the User 2026-10-16: "let's give her that single tool; a display tool so she can show a document or
lookup page in browser in 8x11 size on right side to match house tool").

Her one tool, offered to whatever agent answers her (lib/crissa_agent, OpenAI function tools; an endpoint that refuses
tools is asked without them). It does what the house's display tool does with a page, in the kit's own parts:

    document   her words as a letter: the card beside her (lib/crissa_screen, `doc`) and the sheet window (the player's
               /letter page) in her own browser, 8.5 x 11 on the right of the screen (crissa_window.letter_rect, the
               house's letter_rect formula)
    page       a web address (http or https) in the same sheet window; the card carries the address
    lookup     words to look up: a web search for them (SEARCH_URL, CRISSA_DISPLAY_SEARCH) in the sheet window
    clear      the card comes down and the sheet window closes

The sheet window is kept above other windows (crissa_window, CRISSA_SHEET_ABOVE=0 turns that off). The card being up
is what the Walls read as "a page is up": the browser Wall moves her onto the camera tile, and the desk Wall slides her
to her kept spot when the person has dragged her there (doc_placement). The result she reads back says what is on the
screen now, or NOT DONE and why - never that a page went up when it did not.

A guest never gets the tool (the conductor offers it only to an owner's turn). A pack has it, the house does not
(is_house: the house's display tool is her hands'). Kill: CRISSA_DISPLAY_TOOL=0; =1 offers it on the house too.
"""
from __future__ import annotations

import json
import os
import re
import urllib.parse

import crissa_home

NAME = "display"
ARTIFACT_ENV = "CRISSA_HTML_ARTIFACT"
SHAPE_ENV = "CRISSA_PAGE_SHAPES"
SHAPES = ("letter", "reader", "slide")
SEARCH_URL = "https://duckduckgo.com/?q={q}"
MAX_DOC_CHARS = 20000
MAX_HTML_CHARS = 48000
MAX_SUMMARY_CHARS = 1200
BASE_WHATS = ("document", "page", "lookup", "clear")
WHATS = ("document", "artifact", "page", "lookup", "clear")

SCRIPTS_ENV = "CRISSA_ARTIFACT_SCRIPTS"
_ARTIFACT_CSP_BASE = "default-src 'none'; style-src 'unsafe-inline'; script-src %s; img-src data:; font-src data:;"
_ARTIFACT_CSP = _ARTIFACT_CSP_BASE % "'none'"          # scripts off (the default)
_ARTIFACT_BASE_CSS = (
    ":root{--bg:#10131A;--bg2:#161B25;--hair:#252C3B;--ink:#E9E5DB;--muted:#8E97AB;"
    "--accent:#D9A05B;--accent2:#F0C489;--mint:#6CC2A8;--coral:#E07A5F;color-scheme:dark;}"
    "*{box-sizing:border-box}"
    "html,body{margin:0;padding:0;background:var(--bg);color:var(--ink);"
    "font:15px/1.6 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;-webkit-font-smoothing:antialiased;}"
    "body{padding:24px 28px 36px;}"
    "h1,h2,h3{font-family:Georgia,'Iowan Old Style',serif;font-weight:500;color:var(--accent2);margin:1.2em 0 .45em;line-height:1.25;}"
    "h1:first-child,h2:first-child{margin-top:0}"
    "p{margin:0 0 .85em}ul,ol{margin:0 0 .9em;padding-left:1.35em}li{margin:.25em 0}"
    "table{width:100%;border-collapse:collapse;margin:1em 0;font-size:.94em}"
    "th,td{padding:8px 10px;border-bottom:1px solid var(--hair);text-align:left;vertical-align:top}"
    "th{color:var(--accent2);font-weight:600;background:var(--bg2)}"
    "code,pre{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;background:var(--bg2);"
    "border:1px solid var(--hair);border-radius:4px}"
    "code{padding:1px 5px;font-size:.9em}pre{padding:10px 12px;overflow-x:auto}"
    ".card{background:var(--bg2);border:1px solid var(--hair);border-radius:8px;padding:12px 14px;margin:.75em 0}"
    ".kpi-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:10px;margin:.8em 0}"
    ".kpi{background:var(--bg2);border:1px solid var(--hair);border-radius:8px;padding:10px 12px}"
    ".kpi .k{font-size:11px;text-transform:uppercase;letter-spacing:.08em;color:var(--muted)}"
    ".kpi .v{font-size:20px;font-weight:600;color:var(--accent2);margin-top:2px}"
    ".badge{display:inline-block;padding:2px 8px;border-radius:999px;font-size:12px;background:var(--bg2);border:1px solid var(--hair);color:var(--accent2)}"
    "hr{border:0;border-top:1px solid var(--hair);margin:1.2em 0}"
)

_EXT_TAG_RE = re.compile(r"<\s*(?:iframe|object|embed|applet|base)\b[^>]*>.*?</\s*(?:iframe|object|embed|applet|base)\s*>|<\s*(?:iframe|object|embed|applet|base|link)\b[^>]*/?\s*>", re.I | re.S)
_EXT_SCRIPT_SRC_RE = re.compile(r"<\s*script\b[^>]*\bsrc\s*=\s*[^>]*>.*?</\s*script\s*>", re.I | re.S)
_META_REFRESH_RE = re.compile(r"<\s*meta\b[^>]*http-equiv\s*=\s*[\"']?refresh[^>]*>", re.I)
_EXT_ATTR_URL_RE = re.compile(r"""(\b(?:src|href|action|poster|xlink:href)\s*=\s*["'])\s*(?:https?:|//|ftp:|ws:|wss:)[^"']*(["'])""", re.I)
_EXT_CSS_URL_RE = re.compile(r"""url\(\s*["']?\s*(?:https?:|//|ftp:)[^)]*\)""", re.I)
_EXT_IMPORT_RE = re.compile(r"""@import\s+[^;]+;""", re.I)
_INLINE_SCRIPT_RE = re.compile(r"<\s*script\b[^>]*>.*?</\s*script\s*>|<\s*script\b[^>]*>.*\Z", re.I | re.S)
_ON_HANDLER_RE = re.compile(r"""\s+on[a-z]+\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)""", re.I)
_JS_URL_RE = re.compile(r"""(\b(?:src|href|action|formaction|poster|xlink:href)\s*=\s*["']?)\s*(?:javascript|vbscript|data\s*:\s*text/html)\s*:[^"'>\s]*""", re.I)


def artifact_on(env=None) -> bool:
    """Kill switch CRISSA_HTML_ARTIFACT (default 0 = dark until promoted; 1 = enable rich HTML artifacts in display)."""
    e = os.environ if env is None else env
    return str(e.get(ARTIFACT_ENV, "0")).strip().lower() in ("1", "true", "on", "yes")


def scripts_on(env=None) -> bool:
    """Switch CRISSA_ARTIFACT_SCRIPTS (default 0 = an artifact is plain HTML/CSS: no script, no on*= handler, no javascript: link)."""
    e = os.environ if env is None else env
    return str(e.get(SCRIPTS_ENV, "0")).strip().lower() in ("1", "true", "on", "yes")


def page_shapes_on(env=None) -> bool:
    """Kill switch CRISSA_PAGE_SHAPES (default 0 = dark; 1 = Letter / Reader / Slide page shapes + Reader margin notes)."""
    e = os.environ if env is None else env
    return str(e.get(SHAPE_ENV, "0")).strip().lower() in ("1", "true", "on", "yes")


def _doc_blocks(doc: str) -> list[str]:
    """Block list matching display/crissa-doc.html & crissa-letter.html mdlite numbering (0..N-1)."""
    out: list[str] = []
    para: list[str] = []
    for raw in str(doc or "").replace("\r", "").split("\n"):
        t = raw.strip()
        if not t:
            if para:
                out.append(" ".join(para))
                para = []
            continue
        if re.fullmatch(r"---+", t):
            if para:
                out.append(" ".join(para))
                para = []
            continue
        if re.match(r"^#{1,2}\s+", t) or re.match(r"^[-*+]\s+", t):
            if para:
                out.append(" ".join(para))
                para = []
            out.append(t)
            continue
        para.append(t)
    if para:
        out.append(" ".join(para))
    return out


def resolve_reader_comments(doc: str, comments) -> list[dict]:
    """Normalize Reader margin comments and tie quote-anchored notes to exact [data-b] block indices."""
    if isinstance(comments, str):
        try:
            comments = json.loads(comments)
        except ValueError:
            return []
    if not isinstance(comments, list):
        return []
    blks = _doc_blocks(doc)
    norm_blks = [re.sub(r"[^a-z0-9]+", " ", b.lower()).strip() for b in blks]
    out: list[dict] = []
    for idx, raw in enumerate(comments[:40]):
        if isinstance(raw, str):
            raw = {"note": raw}
        if not isinstance(raw, dict):
            continue
        note = " ".join(str(raw.get("note") or raw.get("text") or "").split())[:400]
        quote = " ".join(str(raw.get("quote") or raw.get("excerpt") or "").split())[:160]
        if not note and not quote:
            continue
        kind = str(raw.get("kind") or "note").strip().lower()
        if kind not in ("note", "flag", "question"):
            kind = "note"
        blk = raw.get("block")
        block_idx: int | None = None
        if isinstance(blk, int) and not isinstance(blk, bool) and 0 <= blk < len(blks):
            block_idx = blk
        elif isinstance(blk, str) and blk.strip().isdigit():
            bi = int(blk.strip())
            if 0 <= bi < len(blks):
                block_idx = bi
        if block_idx is None and quote:
            nq = re.sub(r"[^a-z0-9]+", " ", quote.lower()).strip()
            if len(nq) >= 4:
                for bi, nb in enumerate(norm_blks):
                    if nq in nb:
                        block_idx = bi
                        break
        cid = " ".join(str(raw.get("id") or f"cm{idx + 1}").split())[:24] or f"cm{idx + 1}"
        out.append({"id": cid, "block": block_idx, "quote": quote, "note": note, "kind": kind})
    return out


def sanitize_artifact_html(raw_html: str, title: str = "", scripts: bool | None = None) -> str:
    """Wrap and sanitize an HTML artifact for 100% offline, Office-safe sandboxed iframe rendering.

    Strips external resource loads (script src, link, iframe/object/embed, http/https URLs, @import)
    and injects a strict Content-Security-Policy (default-src 'none') + Crissa's dark obsidian/ember CSS.
    """
    s = str(raw_html or "").replace("\r", "").strip()[:MAX_HTML_CHARS]
    scripts = scripts_on() if scripts is None else bool(scripts)
    s = _EXT_SCRIPT_SRC_RE.sub("", s)
    if not scripts:                                    # a script can navigate its own frame outside carrying text: none runs
        s = _INLINE_SCRIPT_RE.sub("", s)
        s = _ON_HANDLER_RE.sub("", s)
        s = _JS_URL_RE.sub(r"\1#", s)
    s = _EXT_TAG_RE.sub("", s)
    s = _META_REFRESH_RE.sub("", s)
    s = _EXT_ATTR_URL_RE.sub(r"\1#\2", s)
    s = _EXT_CSS_URL_RE.sub("none", s)
    s = _EXT_IMPORT_RE.sub("", s)
    esc_title = (title or "Artifact").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    csp = _ARTIFACT_CSP_BASE % ("'unsafe-inline'" if scripts else "'none'")
    csp_meta = f'<meta http-equiv="Content-Security-Policy" content="{csp}">'
    base_style = f"<style id=\"crissa-artifact-base\">{_ARTIFACT_BASE_CSS}</style>"
    if re.search(r"<\s*html\b", s, re.I):
        if re.search(r"<\s*head\b[^>]*>", s, re.I):
            return re.sub(r"(<\s*head\b[^>]*>)", r"\1\n" + csp_meta + "\n" + base_style, s, count=1, flags=re.I)
        return re.sub(r"(<\s*html\b[^>]*>)", r"\1\n<head><meta charset=\"utf-8\">" + csp_meta + base_style + "</head>", s, count=1, flags=re.I)
    return (
        f"<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
        f"{csp_meta}<title>{esc_title}</title>{base_style}</head>"
        f"<body>{s}</body></html>"
    )

# ---- b30 12-20 (his 'we were supposed to a a draft stamp for when non reviewed'): the PAGE STAMP on a page the brain composes.
# The bar itself is built by the bridge from the tool's own evidence (modules/ear/crissa_bridge/page_stamp.py) and handed in as the
# call's `page_stamp` argument; the bridge removes any such argument the brain wrote. Here: only the two pure steps.
_LABEL_TAGS = "span|div|p|b|strong|em|i|small|mark|label"
_LABEL_EL_RE = re.compile(r"<(%s)\b[^<>]*>\s*([^<>]{1,80}?)\s*</\1\s*>" % _LABEL_TAGS, re.I)
_LABEL_WORDS = {"not", "yet", "checked", "figure", "figures", "traced", "to", "the", "sources", "source", "review", "reviewed",
                "pending", "unreviewed", "in", "progress", "version", "for", "only", "by", "user", "judge", "approved", "draft",
                "stamp", "status", "traced.", "checked.", "on", "at", "of", "and", "a", "all", "sums", "re-added", "re", "added"}


def _is_stamp_phrase(text: str) -> bool:
    """True for a text that is nothing but a stamp phrase: starts DRAFT / CHECKED / APPROVED, then only stamp words, dates, numbers and marks."""
    t = " ".join(str(text or "").replace("&nbsp;", " ").replace("&middot;", " ").split())
    if not t or len(t) > 80 or not re.match(r"(?:DRAFT|CHECKED|APPROVED)\b", t, re.I):
        return False
    rest = re.sub(r"[^\w\s.-]", " ", t, flags=re.U)
    for w in rest.split():
        wl = w.lower().strip(".-")
        if not wl or re.fullmatch(r"\d[\d:.,-]*", wl) or wl in _LABEL_WORDS:
            continue
        return False
    return True


def strip_stamp_labels(html: str) -> tuple[str, int]:
    """(html, n): every small element whose whole text is only a stamp phrase is taken out. A sentence, a table cell, a list item,
    a link, code or a file name is never touched. n = how many were removed."""
    n = 0

    def _sub(m):
        nonlocal n
        if _is_stamp_phrase(m.group(2)):
            n += 1
            return ""
        return m.group(0)
    return _LABEL_EL_RE.sub(_sub, str(html or "")), n


def insert_page_bar(safe_html: str, bar: str) -> str:
    """The bar goes in at the top of the body of an already sanitised document (after <body>, else after </head>, else after <html>)."""
    for pat in (r"<\s*body\b[^>]*>", r"<\s*/\s*head\s*>", r"<\s*html\b[^>]*>"):
        m = re.search(pat, safe_html, re.I)
        if m:
            return safe_html[:m.end()] + "\n" + bar + "\n" + safe_html[m.end():]
    return bar + "\n" + safe_html


TOOL = {
    "type": "function",
    "function": {
        "name": NAME,
        "description": (
            "Show the User something to read on the screen: a document (your own words, laid out as a letter page), a "
            "web page (an http or https address), or a web search for some words - in a letter-sized sheet on the right "
            "of the screen, beside you. Use it when the User asks to see, show, pull up, open or look up something, or "
            "when a list, steps, a recipe or a long answer is better read than heard. If the User has not said which one "
            "(\"a recipe\" with no dish named), ask which first and show nothing yet. 'clear' takes the sheet down. "
            "After it, say one short line about what is up; never read the whole page aloud. Say it is up only when "
            "the result says shown."),
        "parameters": {
            "type": "object",
            "properties": {
                "what": {"type": "string", "enum": list(BASE_WHATS),
                         "description": "document | page | lookup | clear"},
                "title": {"type": "string", "description": "a short heading for the sheet"},
                "text": {"type": "string",
                         "description": "what=document: the words, plain text; blank lines between paragraphs (optional if path is given or a file was just read with read_document)"},
                "path": {"type": "string",
                         "description": "what=document: optional local file path (User only); omit text to show that file or the file just read with read_document"},
                "url": {"type": "string", "description": "what=page: the address, starting http:// or https://"},
                "query": {"type": "string", "description": "what=lookup: the words to search the web for"},
            },
            "required": ["what"],
        },
    },
}


def on(env=None) -> bool:
    env = os.environ if env is None else env
    raw = str(env.get("CRISSA_DISPLAY_TOOL", "")).strip().lower()
    if raw in ("0", "false", "off", "no"):
        return False
    if raw in ("1", "true", "on", "yes"):
        return True
    try:
        return not crissa_home.is_house()
    except Exception:  # noqa: BLE001
        return False


def _tool_spec(env=None) -> dict:
    art = artifact_on(env)
    shapes = page_shapes_on(env)
    if not art and not shapes:
        return TOOL
    f = dict(TOOL["function"])
    props = dict(f["parameters"]["properties"])
    desc = f["description"]
    if art:
        props["what"] = {"type": "string", "enum": list(WHATS), "description": "document | artifact | page | lookup | clear"}
        props["html"] = {
            "type": "string",
            "description": (
                "what=artifact: clean self-contained HTML/CSS/SVG fragment (offline only, no external links/CDN scripts; "
                "dark obsidian/ember theme is preloaded with .card, .kpi-grid, .kpi, .badge, table classes). "
                "Use for structured lists, outlines, comparison tables, deal readouts, and visual summaries instead of long typed replies."
            ),
        }
        desc += (
            " Use what=artifact with clean self-contained HTML (tables, cards, outlines, SVG diagrams) when structured "
            "formatting shows the answer better than plain text or a long spoken list."
        )
    if shapes:
        props["shape"] = {
            "type": "string",
            "enum": list(SHAPES),
            "description": (
                "Page shape: 'letter' (portrait 8.5x11, default), 'reader' (landscape two-column reader over half the Wall "
                "with a margin column for your summary and comments tied to places in the text), or 'slide' (16:9 slide view)."
            ),
        }
        props["summary"] = {
            "type": "string",
            "description": "shape=reader: short executive summary shown in the Reader margin column.",
        }
        props["comments"] = {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "block": {"type": "integer", "description": "0-based paragraph/heading block index in the document"},
                    "quote": {"type": "string", "description": "Short excerpt from the text to tie this comment to"},
                    "note": {"type": "string", "description": "Your margin comment or markup note"},
                    "kind": {"type": "string", "enum": ["note", "flag", "question"]},
                },
            },
            "description": "shape=reader: margin comments anchored to blocks or quotes in the text.",
        }
        desc += (
            " Use shape='reader' with summary and comments when reviewing or marking up a longer document in landscape "
            "two-column layout across half the Wall."
        )
    f["description"] = desc
    f["parameters"] = dict(f["parameters"], properties=props)
    return {"type": "function", "function": f}


def tools(env=None) -> list:
    return [_tool_spec(env)] if on(env) else []


def search_url(query: str, env=None) -> str:
    env = os.environ if env is None else env
    tpl = str(env.get("CRISSA_DISPLAY_SEARCH") or SEARCH_URL)
    if "{q}" not in tpl or not tpl.lower().startswith(("http://", "https://")):
        tpl = SEARCH_URL
    return tpl.replace("{q}", urllib.parse.quote_plus(str(query).strip()))


def _one_question(url: str, what: str, env=None) -> str:
    """Build 31: the one outbound question (lib/crissa_egress.refusal) for a page the sheet window's browser would open:
    "" = go, else the plain sentence. An address on this computer or this network is never refused. Opens nothing."""
    import crissa_egress  # noqa: PLC0415
    return crissa_egress.refusal(url, what, env=env)


def plan(args: dict, env=None) -> dict:
    """What one call asks for: {"what", "card" (the /v1/screen body), "url" (the sheet's address, None = /letter)} or
    {"error"}. Pure: nothing shown."""
    a = args if isinstance(args, dict) else {}
    what = str(a.get("what") or "").strip().lower()
    title = " ".join(str(a.get("title") or "").split())[:80]
    allowed_whats = WHATS if artifact_on(env) else BASE_WHATS
    if not what:
        if artifact_on(env) and a.get("html"):
            what = "artifact"
        else:
            what = "page" if a.get("url") else "lookup" if a.get("query") else "document" if a.get("text") else ""
    if what not in allowed_whats:
        return {"error": "what must be one of %s" % ", ".join(allowed_whats)}
    if what == "clear":
        return {"what": what, "card": {"clear": "all", "by": NAME}, "url": None}
    if what == "artifact":
        raw_html = str(a.get("html") or a.get("text") or "").strip()
        if not raw_html:
            return {"error": "an artifact needs html content"}
        safe_html = sanitize_artifact_html(raw_html, title=title or "Artifact", scripts=scripts_on(env))
        n_chars = len(safe_html)
        ps = a.get("page_stamp")
        if isinstance(ps, dict) and isinstance(ps.get("bar"), str) and ps["bar"]:     # b30 12-20: the bridge's page stamp (CRISSA_PAGE_DRAFT_STAMP)
            cleaned, _n = strip_stamp_labels(raw_html)
            safe_html = insert_page_bar(sanitize_artifact_html(cleaned, title=title or "Artifact", scripts=scripts_on(env)), ps["bar"])
        card = {"clear": "all", "by": NAME, "title": title or "Artifact", "html": safe_html}
        if scripts_on(env):
            card["scripts"] = True                     # the letter's frame then keeps allow-scripts; absent = a bare sandbox
        shape = "letter"
        if page_shapes_on(env):
            req_shape = str(a.get("shape") or "").strip().lower()
            if req_shape in SHAPES:
                shape = req_shape
                card["shape"] = shape
        out = {"what": what, "url": None, "chars": n_chars, "card": card}
        if page_shapes_on(env):
            out["shape"] = shape
        return out
    if what == "document":
        text = str(a.get("text") or "").replace("\r", "").strip()
        if not text:
            return {"error": "a document needs its text"}
        clipped = text[:MAX_DOC_CHARS]
        card = {"clear": "all", "by": NAME, "title": title or "Notes", "doc": clipped,
                "doc_title": title or "Notes"}
        if a.get("secure") is True:
            card["doc_secure"] = "1"                 # b30 12-17: one of the User's own documents (lib/crissa_secure_room.py)
        shape = "letter"
        if page_shapes_on(env):
            req_shape = str(a.get("shape") or "").strip().lower()
            if req_shape in SHAPES:
                shape = req_shape
            card["shape"] = shape
            summary = " ".join(str(a.get("summary") or "").split())[:MAX_SUMMARY_CHARS]
            if summary:
                card["summary"] = summary
            raw_comments = a.get("comments")
            if raw_comments:
                resolved = resolve_reader_comments(clipped, raw_comments)
                if resolved:
                    card["comments"] = json.dumps(resolved)
        out = {"what": what, "url": None, "lines": len(text.splitlines()), "card": card}
        if page_shapes_on(env):
            out["shape"] = shape
        return out
    if what == "lookup":
        q = " ".join(str(a.get("query") or a.get("text") or title).split())[:300]
        if not q:
            return {"error": "a lookup needs the words to search for"}
        u = search_url(q, env)
        _no = _one_question(u, "a web look-up in the sheet window", env)
        if _no:
            return {"error": _no}
        return {"what": what, "url": u, "card": {"clear": "all", "by": NAME, "title": title or q[:80], "url": u}}
    u = str(a.get("url") or "").strip()
    if not u.lower().startswith(("http://", "https://")):
        return {"error": "a page needs an address that starts with http:// or https://"}
    _no = _one_question(u, "a web page in the sheet window", env)
    if _no:
        return {"error": _no}
    return {"what": what, "url": u, "card": {"clear": "all", "by": NAME, "title": title or u[:80], "url": u}}


def shown_line(p: dict) -> str:
    """The line the brain reads after a card went up: one source for run() and the work-on-screen sheet's result."""
    title = (p.get("card") or {}).get("title") or ""
    kind = {
        "document": "document, %d lines" % p.get("lines", 0),
        "artifact": "HTML artifact, %d chars" % p.get("chars", 0),
        "page": "web page",
        "lookup": "web search",
    }[p["what"]]
    shape = str(p.get("shape") or "").strip().lower()
    if shape == "reader":
        return "shown: %s (%s) in the landscape reader on the right half of the screen" % (title, kind)
    if shape == "slide":
        return "shown: %s (%s) in the 16:9 slide display" % (title, kind)
    return "shown: %s (%s) in the sheet on the right of the screen" % (title, kind)


def run(args: dict, *, apply_card, open_sheet, close_sheet, env=None) -> str:
    """One call, done: the card (apply_card(body) -> (status, reply)), then the sheet window (open_sheet(url) -> dict,
    close_sheet() on a clear). Returns the line she reads back: "shown: ...", "cleared", or "NOT DONE: ..."."""
    p = plan(args, env)
    if p.get("error"):
        return "NOT DONE: " + p["error"]
    code, out = apply_card(p["card"])
    if code != 200 or not (out or {}).get("ok"):
        return "NOT DONE: the screen refused it (%s)" % str((out or {}).get("error") or code)[:120]
    if p["what"] == "clear":
        close_sheet()
        return "cleared: the sheet is down"
    win = open_sheet(p["url"]) or {}
    title = p["card"].get("title") or ""
    if not win.get("ok"):
        return ("NOT DONE: the card is up beside you but the sheet window did not open (%s)"
                % str(win.get("message") or win.get("why") or win.get("error") or "no window")[:120])
    return shown_line(p)
