"""The bridge's calls into the Privacy row (build 29, part Q, slice B). DARK behind CRISSA_PRIVACY_MODE (default 0).

With the switch off every function here returns at once and lib/crissa_privacy_mode.py is never imported (a test holds
that). With it on, this file is the one place the bridge's tools ask the module:
  note_open(name, args)   a local document is opened (read_document, fill_template), shown or not
  gate(name, args)        before an outbound road: None = go on, else the plain reason as the tool's result (paused)
  after(ran)              the list of what went out: one line for each outbound call that was not paused
  close(why)              the documents are closed: the lock lifts; in Office the copy buffer clears (the module's doing)
  prompt_lines()          the lines added to the brain's instructions
  close_heard(text)       a short spoken "close the documents" (a pure detector, the keep_heard pattern)
The module's own words are the module's; this file adds none of its own rules.
"""
from __future__ import annotations

import os
import re
import sys
from urllib.parse import urlsplit

from .home import HOME, PACK_ROOT

ENV = "CRISSA_PRIVACY_MODE"
ASK_LINE = ("Repeat an ask back briefly before acting on it, and check with the User whenever the request or where it goes "
            "is unclear.")
LOCK_LINE = "Local documents are open: outside tools are paused until the documents are closed."
OPEN_TOOLS = ("read_document", "fill_template", "review_deliverable")        # list_documents alone opens nothing
CLOSE_MAX_WORDS = 10
_DOC = r"(?:the\s+|these\s+|my\s+|all\s+(?:the\s+)?)?documents?"
CLOSE_HEARD = re.compile(
    r"\b(?:close|shut)\s+%s\b|\b(?:we(?:'re|\s+are)|i(?:'m|\s+am)|that'?s)\s+(?:all\s+)?(?:done|finished|through)\s+with\s+%s\b"
    % (_DOC, _DOC), re.I)


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(ENV) or "").strip().lower() in ("1", "on", "true", "yes")


def _mod():
    try:
        lib = str(PACK_ROOT / "lib")
        if lib not in sys.path:
            sys.path.insert(0, lib)
        import crissa_privacy_mode
        return crissa_privacy_mode
    except Exception:  # noqa: BLE001 - no module in this pack: no lock
        return None


def close_heard(text: str) -> bool:
    """The User asks to close the documents, in a short line. Pure."""
    t = " ".join(str(text or "").split())
    return bool(t) and len(t.split()) <= CLOSE_MAX_WORDS and bool(CLOSE_HEARD.search(t))


def _host(url) -> str:
    try:
        return (urlsplit(str(url or "")).hostname or "").lower()
    except ValueError:
        return ""


def outbound(name: str, args) -> tuple | None:
    """(what, where_to, words) when this call reaches outside this computer, else None. Pure apart from reading the
    configured search addresses."""
    a = args if isinstance(args, dict) else {}
    n = str(name or "")
    if n == "web_search":
        from . import own_tools
        return ("a web search", _host(own_tools.search_url()) or "the search relay", str(a.get("query") or ""))
    if n in ("web_read", "web_read_deep"):
        return ("a web page read", _host(a.get("url")) or "a web page", str(a.get("url") or ""))
    if n == "add_document" and str(a.get("url") or "").strip():
        return ("a web page added", _host(a.get("url")) or "a web page", str(a.get("url") or ""))
    if n == "display":
        what = str(a.get("what") or "").strip().lower() or ("page" if a.get("url") else "lookup" if a.get("query") else "")
        if what == "artifact" or (not what and a.get("html")):
            return ("an HTML artifact shown", "this screen", "(an artifact)")   # Office: a page the model wrote can carry text out
        if what == "page":
            return ("a web page shown", _host(a.get("url")) or "a web page", str(a.get("url") or ""))
        if what == "lookup":
            where = "a search page"
            try:
                from . import display_call
                zd = display_call._lib()
                if zd is not None:
                    where = _host(zd.search_url(str(a.get("query") or a.get("text") or "") or "x")) or where
            except Exception:  # noqa: BLE001
                pass
            return ("a web search shown", where, str(a.get("query") or a.get("text") or ""))
        return None
    if n in ("mail_list", "mail_read", "mail_draft", "mail_send"):
        from . import mail_call
        return mail_call.outside_call(n)                          # (what, the host, a plain phrase): never a subject, an address or a body
    if n == "update_item" and str(a.get("action") or "").strip().lower() == "update":
        return ("a runner update", "the update source", "update")
    if n == "team" and str(a.get("verb") or "").strip().lower() == "file":
        return ("a team job filed", "the team", str(a.get("title") or a.get("job") or "")[:120])
    return None


def open_tools() -> tuple:
    """The tools whose call opens a local document: DERIVED from the manifests' `opens_document` (12-14, gap 6), plus the fixed three."""
    try:
        from . import tool_gate_call
        return tuple(dict.fromkeys(OPEN_TOOLS + tuple(tool_gate_call.opens_names())))
    except Exception:  # noqa: BLE001 - the fixed list stands
        return OPEN_TOOLS


_UNRECORDED = {"n": 0}      # a document was opened but the fact could not be written: outbound roads pause until a close
OUTBOUND_NAMES = ("web_search", "web_read", "web_read_deep", "add_document", "display", "update_item", "team", "mail_list", "mail_read", "mail_draft", "mail_send")
CANNOT_LOAD = "the privacy check could not be loaded"
CANNOT_READ = "the privacy check could not be read"


def _paused(why: str) -> str:
    why = str(why)
    if why.startswith("paused for the rest of this turn"):
        return "NOT DONE: outside tools are %s. Ask again in your next message." % why
    return "NOT DONE: outside tools are %s. Close the documents first, then ask again." % (
        why if why.startswith("paused") else "paused: " + why)


def note_open(name: str, args) -> None:
    """A local document is opened (shown or not). Only the path is kept. Never raises. If the fact cannot be written (the
    module will not load, or the write fails) the outbound roads pause for the rest of the run, until a close."""
    if not on() or str(name or "") not in open_tools():
        return
    a = args if isinstance(args, dict) else {}
    if name == "add_document" and not str(a.get("path") or "").strip():
        return                                                # only a local FILE read into recall opens a document (the manifest's opens_when)
    path = str(a.get("path") if name in ("read_document", "add_document") else a.get("template_path") or "").strip()
    m = _mod()
    try:
        if m is None:
            raise RuntimeError("no module")
        m.note_doc_opened(path or "(a document)", HOME)
    except Exception as e:  # noqa: BLE001
        _UNRECORDED["n"] += 1
        print("[privacy] a document was opened but could not be recorded (%s): outside tools pause" % type(e).__name__, flush=True)


def _own_page_passes(m, args) -> bool:
    """(b30 12-23, CRISSA_OWN_PAGE_AFTER_PRIVATE_READ = 1) the turn fence alone (Home, a private file read this turn) does not pause an
    inline page that has no way out, the same decision the file skill's fence made. The Office lock still pauses it. Never raises."""
    try:
        from . import file_skill_call as fsc
        if fsc.own_page_mode() != "act" or m.locked(HOME):
            return False
        return bool(fsc.page_has_no_way_out((args or {}).get("html"))[0])
    except Exception:  # noqa: BLE001
        return False


def gate(name: str, args) -> str | None:
    """None = the call may go. Else the plain reason, returned as the tool's result: nothing was sent and one 'paused'
    line is written. FAILS CLOSED: once the switch is on, an outbound road that cannot be checked is paused, never sent."""
    if not on():
        return None
    try:
        o = outbound(name, args)
    except Exception:  # noqa: BLE001
        return _paused(CANNOT_READ) if str(name or "") in OUTBOUND_NAMES else None
    if o is None:
        return None
    m = _mod()
    if m is None:
        print("[privacy] the module cannot be loaded while the switch is on: %s paused" % name, flush=True)
        return _paused(CANNOT_LOAD)
    try:
        if o[0] == "an HTML artifact shown" and _own_page_passes(m, args):
            return None
        ok, why = m.may_send(o[0], o[1], HOME)
        if ok and _UNRECORDED["n"] and m.mode(HOME) != "home":
            ok, why = False, "a document was opened and could not be recorded"
    except Exception:  # noqa: BLE001
        ok, why = False, CANNOT_READ
    if ok:
        return None
    try:
        m.log_outside(o[2], o[1], "paused", HOME)
    except Exception as e:  # noqa: BLE001 - a failed log write is printed, never a reason to send
        print("[privacy] the paused line could not be written (%s)" % type(e).__name__, flush=True)
    return _paused(why or "paused")


def after(ran: list) -> None:
    """One line in the list of what went out for each outbound call that was not paused."""
    if not on():
        return
    m = _mod()
    if m is None:
        return
    for c in ran or []:
        if c.get("paused"):
            continue
        try:
            args = c.get("args")
            args = __import__("json").loads(args) if isinstance(args, str) else (args or {})
            o = outbound(c.get("name"), args)
            if o is None:
                continue
            res = str(c.get("result") or "")
            m.log_outside(o[2], o[1], "failed" if res.startswith("NOT DONE") else "sent", HOME)
        except Exception:  # noqa: BLE001
            continue


def close(why: str = "") -> dict | None:
    """The documents are closed. None when the switch is off; else the module's answer {"closed", "mode", "buffer"}."""
    if not on():
        return None
    m = _mod()
    if m is None:
        return None
    try:
        r = m.close_documents(HOME)
        _UNRECORDED["n"] = 0              # the documents are closed: a document that could not be recorded is closed too
        return r
    except Exception:  # noqa: BLE001
        return None


def prompt_lines() -> str:
    """What is added to the brain's instructions: '' while the switch is off."""
    if not on():
        return ""
    out = " " + ASK_LINE
    m = _mod()
    try:
        if m is not None and m.locked(HOME):
            out += " " + LOCK_LINE
    except Exception:  # noqa: BLE001
        pass
    return out
