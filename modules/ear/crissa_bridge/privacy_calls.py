"""The bridge's calls into the Privacy row (build 29, part Q, slice B). DARK behind CRISSA_PRIVACY_MODE (default 0).

With the switch off every function here returns at once and lib/crissa_privacy_mode.py is never imported (a test holds
that). With it on, this file is the one place the bridge's tools ask the module:
  note_open(name, args)   a local document is opened (read_document, fill_template), shown or not
  gate(name, args)        before an outbound road: None = go on, else the plain reason as the tool's result (paused)
  after(ran)              the list of what went out: one line for each outbound call that was not paused
  close(why)              the documents are closed: the lock lifts; in Office the copy buffer clears (the module's doing)
  prompt_lines()          the lines added to the brain's instructions
  close_heard(text)       a short spoken "close the documents" (a pure detector, the keep_heard pattern)
  brain_gate(url)         (build 31) before words leave for a brain: raises BrainNotHere in Office when the address is elsewhere
  note_reader(name, args) (build 31) a tool that hands local text to the brain starts the lock in Office, by its declaration
The module's own words are the module's; this file adds none of its own rules.
"""
from __future__ import annotations

import json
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


class BrainNotHere(PermissionError):
    """Office is on and the brain being called is not on this computer: nothing was sent. An OSError on purpose: a caller that
    treats a brain that cannot be reached as a failed call treats this the same way, with no new except clause."""


# what is said for a turn that was not sent (the owner hears it; the reply road answers with it instead of the reach-error line)
BRAIN_NOT_HERE_SAY = ("Office mode is on, and my chat service is not on this computer, so I did not send that. Connect one on "
                      "this computer, or choose Home on the Privacy row.")


def _office_on_record() -> bool:
    """With no module to ask, the state file itself: no file = nobody ever chose Office = False; a file that says Home = False;
    a file that says Office, or one that is there and cannot be read = True."""
    try:
        d = json.loads((HOME / "privacy_mode.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return False
    except (OSError, ValueError):
        return True
    return not isinstance(d, dict) or str(d.get("mode") or "home").strip().lower() == "office"


OFFLINE_BRAIN_SAY = ("Offline mode is on, and my chat service is not on this computer or this network, so I did not send that. "
                     "Connect one here, or turn offline mode off.")
KILL_BRAIN_SAY = ("Kill-search is on, and my chat service is outside this network, so I did not send that. Connect one here, or "
                  "turn kill-search off.")


def _one_question(url) -> None:
    """(build 31) The one outbound question (crissa_egress.refusal) for the brain's address: raises BrainNotHere, with the
    sentence to speak in `.say`, when offline mode or kill-search refuses it. The Office lock keeps its own, stricter check
    and its own sentence (brain_gate below). The module missing: offline mode still refuses any address but this computer."""
    try:
        import crissa_egress
    except Exception:  # noqa: BLE001
        e = os.environ
        if (str(e.get("CRISSA_OFFLINE") or "").strip().lower() in ("1", "on", "true", "yes")
                and str(e.get("CRISSA_ONE_QUESTION", "1")).strip().lower() not in ("0", "off", "false", "no", "report")
                and _host(url) not in ("127.0.0.1", "localhost", "::1")):
            err = BrainNotHere("Offline mode is on (CRISSA_OFFLINE) and its check could not be loaded, so nothing was sent to a "
                               "brain that is not on this computer.")
            err.say = OFFLINE_BRAIN_SAY
            raise err
        return
    no = crissa_egress.refusal(str(url or ""), "the chat service")
    if not no:
        return
    why = crissa_egress.why_killed()
    if why == crissa_egress.OFFICE:
        return
    print("[one question] %s: the brain at %s is not on this network: not sent" % (why, _host(url) or "that address"), flush=True)
    err = BrainNotHere(no)
    err.say = OFFLINE_BRAIN_SAY if why == crissa_egress.OFFLINE else KILL_BRAIN_SAY
    raise err


def brain_gate(url) -> None:
    """(build 31, CRISSA_OFFICE_BRAIN_HERE) asked at the bridge's wires just before a request leaves for a brain. An address on
    this computer returns at once, no state read. In Office (or with its state unreadable) any other address raises
    BrainNotHere. A module that cannot be loaded: the state file is read instead (a person in Home keeps a brain elsewhere).
    (build 31, CRISSA_ONE_QUESTION) FIRST the one outbound question: in offline mode or under kill-search no words go to a brain
    that is not on this computer or this network, privacy switch or no privacy switch."""
    _one_question(url)
    if not on():
        return
    try:
        host = (urlsplit(str(url or "")).hostname or "").lower()
    except ValueError:
        host = ""
    if host in ("127.0.0.1", "localhost", "::1"):
        return
    m = _mod()
    if m is None or not hasattr(m, "brain_refusal"):
        if str(os.environ.get("CRISSA_OFFICE_BRAIN_HERE", "1")).strip().lower() in ("0", "off", "false", "no"):
            return
        if not _office_on_record():
            return
        raise BrainNotHere(CANNOT_LOAD)
    why = m.brain_refusal(url, HOME)
    if why:
        print("[privacy] Office is on and the brain at %s is not on this computer: not sent" % (host or "that address"), flush=True)
        raise BrainNotHere(why)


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


# A READER OF LOCAL TEXT STARTS THE LOCK IN OFFICE (build 31; audit 12-23 finding 7). The lock used to start only where one of
# the document tools recorded its own open; recall, read_source and the project tool hand the brain the User's own text and
# started nothing, so the web tools stayed available beside it. Now the start is read from each tool's declaration
# (tool_gate.lock_on_read): `call` = here, before the tool runs (tool road, display_call._run); `own_text` = the tool says so
# itself when its result carried the User's own text (own_tools); `never` = names only. OFFICE ONLY: in Home nothing is
# recorded and nothing changes. Kill: CRISSA_OFFICE_LOCK_ON_READ=0.
READ_ENV = "CRISSA_OFFICE_LOCK_ON_READ"
OWN_RECORD = ("read_document", "fill_template", "review_deliverable", "add_document", "ask_helpers", "approve_deliverable")   # these record their own open, with the path, in both modes


def read_lock_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(READ_ENV, "1")).strip().lower() not in ("0", "off", "false", "no")     # build 31: in Office a tool that hands local text to the brain starts the document lock; 0 = as before


def note_reader(name: str, args=None, *, own_text: bool = False) -> bool:
    """True when the Office lock was started for this call. Never raises. A fact that cannot be written pauses the outbound
    roads until a close, like note_open."""
    if not on() or not read_lock_on():
        return False
    n = str(name or "")
    if not own_text:
        if n in OWN_RECORD:
            return False
        try:
            from . import tool_gate_call
            when = tool_gate_call.lock_on_read(n)
        except Exception:  # noqa: BLE001 - what it reads cannot be known
            when = "call"
        if when != "call":
            return False
    m = _mod()
    try:
        if m is None:
            if not _office_on_record():
                return False
            raise RuntimeError("no module")
        if m.mode(HOME) != "office":
            return False
        m.note_doc_opened("(%s)" % (n or "a tool"), HOME)
    except Exception as e:  # noqa: BLE001
        _UNRECORDED["n"] += 1
        print("[privacy] local text was read but could not be recorded (%s): outside tools pause" % type(e).__name__, flush=True)
    try:
        from . import office_clean
        office_clean.note_open()                  # the next log line already knows
    except Exception:  # noqa: BLE001
        pass
    return True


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
