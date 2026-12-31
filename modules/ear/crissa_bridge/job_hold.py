"""Build 29 part S: a document job that runs tools is not thrown away by more speech (EAR_BRIDGE_JOB_HOLD, default 0 = today).

THE FAULT (share DIAGNOSIS-20261213-rehearsal-document-job-cancelled.md): words said over the assistant's own short
lead-in line went to the over-line model, which answers STOP to any ask; STOP moved the turn counter and the whole running
job was dropped, its finished reads and sums with it. Every later sentence did the same, so a template was never filled.

WHAT THIS MODULE DOES, with the switch ON (every function is inert with it off):
  A  a JOB is a turn in which a document tool ran (list_documents, read_document, fill_template, calculate, or a skill
     show of the doc-to-deliverable skill), for the identified User only. While a job is in hand, words heard over the
     line or during the tool rounds are HELD (queued as the next turn). Only a real stop cuts at once (the bridge's stop
     words, cancel, never mind, forget it, or the name plus a stop). A stop keeps the held words. A guest's words neither
     hold nor cut the job (they are side talk; nothing of the User's work is reachable by them).
  B  the finished results of a job (clipped) are kept for RECORD_S seconds, for the same session, and handed to the next
     turn as a note so it does not read the documents again. Cleared at the session's end, at a privacy close, on a stop.
  4  a fixed done line when fill_template wrote a file.
  6  a turn that ran a document tool may take JOB_ROUNDS tool rounds.
Pure state and text; the bridge calls it. No network, no brain, no sound.
"""
from __future__ import annotations

import os
import re
import threading
import time

SWITCH_ENV = "EAR_BRIDGE_JOB_HOLD"
JOB_TOOLS = ("list_documents", "read_document", "fill_template", "calculate", "review_deliverable", "ask_helpers")
DOC_TOOLS = ("list_documents", "read_document", "fill_template", "review_deliverable")      # a DOCUMENT job touches a document: a lone calculate is not one (14 Dec)
JOB_ROUNDS = 8                     # (kept for readers; the live limit is job_rounds()) item 6: tool rounds for a turn in which a document tool has run (switch on only)
GRACE_S = 2.0                      # a job still counts this long after its turn ends
RECORD_S = 600.0                   # item B: the finished results are kept this long (10 minutes)
RESULT_CLIP = 1500                 # per tool result, as the bridge clips (a few KB in all)
RECORD_CLIP = 6000                 # the whole note
FALLBACK_RAW_CLIP = 600
SKILL_NAME = "doc-to-deliverable"

_LOCK = threading.RLock()
_JOB: dict = {"open": False, "turn_ran": False, "ended": 0.0, "epoch": 0, "streamed": False}
_REC: dict = {"items": [], "ts": 0.0, "epoch": 0, "fill": None, "review": None}
_EPOCH = {"n": 0}

# a real stop beyond the bridge's own stop words (wake.stop_only is passed in): "cancel that", "forget it", "never mind"
_CUT = re.compile(r"^\W*(?:ok(?:ay)?\W+)?(?:cancel(?:\s+(?:that|it|this|the\s+job))?|never\s*mind(?:\s+(?:that|it))?|"
                  r"forget\s+(?:it|that)|stop(?:\s+(?:that|it|this|the\s+job|working))?|abort)\W*$", re.I)
_ASK_VERB = re.compile(r"\b(?:can|could|would|will|do|does|did|what|when|where|who|why|how|show|tell|fill|read|open|"
                       r"list|find|make|put|add|call|check|calculate|explain|please)\b", re.I)


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(SWITCH_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def keeps_turn_on(env=None) -> bool:
    """(b30 12-18, EAR_BRIDGE_JOB_HOLD_KEEPS_TURN, default 1; kill =0) Words the hold queued behind a job are the NEXT turn,
    as this module says: they never end the job turn's stream nor make it asked again. Before, the bridge's continuation
    rule saw them waiting at her first clause and threw the job's stream away (12-16 14:13:08, 393 characters; 12-18
    11:23:01, 1,430 characters: the walkthrough after fill_template), asking the job again with his words added."""
    e = os.environ if env is None else env
    return str(e.get("EAR_BRIDGE_JOB_HOLD_KEEPS_TURN", "1")).strip().lower() not in ("0", "false", "no", "off")


def reset() -> None:
    with _LOCK:
        _JOB.update(open=False, turn_ran=False, ended=0.0, streamed=False)
        _REC.update(items=[], ts=0.0, fill=None, review=None)
    _facts_clear()


def _facts_clear() -> None:
    try:
        from . import job_facts
        job_facts.clear()                                   # the working-facts store goes with the job (every way a job ends)
    except Exception:  # noqa: BLE001
        pass


def is_job_call(c: dict) -> bool:
    """A document tool call (or a skill show of the doc skill); false with the switch off."""
    return on() and _is_job_call(c)


def _is_job_call(c: dict) -> bool:
    n = str((c or {}).get("name") or "")
    if n in JOB_TOOLS:
        return True
    if n == "skill":
        a = (c or {}).get("args")
        if isinstance(a, str):
            try:
                import json
                a = json.loads(a or "{}")
            except ValueError:
                a = {}
        a = a if isinstance(a, dict) else {}
        return str(a.get("action") or "") in ("show", "read") and SKILL_NAME in str(a.get("name") or "").lower()
    return False


# ── the job in hand ────────────────────────────────────────────────────────────────────────────────────────────
def turn_begin() -> None:
    """A new turn starts. Whether a document tool ran is counted per turn; the record and the epoch are not touched."""
    if not on():
        return
    with _LOCK:
        _JOB.update(open=False, turn_ran=False, streamed=False)


def first_call(name: str) -> bool:
    """(part S3b) A tool call has just streamed in, before it ran: a document tool, or a skill (a document job opens with a
    skill look-up). True = the turn is expected to be a job: no late 'Hang on.', heads down at once."""
    if not on():
        return False
    hit = str(name or "") in JOB_TOOLS or str(name or "") == "skill"
    if hit:
        with _LOCK:
            _JOB["streamed"] = True
    return hit


def job_streaming() -> bool:
    """A job tool call has streamed in or run in this turn (the late first-clause line is not spoken)."""
    with _LOCK:
        return bool(on() and (_JOB["streamed"] or _JOB["turn_ran"]))


DEAL_ISOLATE_ENV = "EAR_BRIDGE_JOB_DEAL_ISOLATE"
_DOC_ERR_PREFIXES = ("Refused", "read_document works only", "Cannot", "Not found")


def deal_isolate_on(env=None) -> bool:
    """Kill switch EAR_BRIDGE_JOB_DEAL_ISOLATE (default 1): isolate stale job_hold / job_facts when switching Projects/ deals or on wrap-up close."""
    e = os.environ if env is None else env
    return str(e.get(DEAL_ISOLATE_ENV, "1")).strip().lower() not in ("0", "false", "no", "off", "")


def _project_name_of_path(path: str) -> str:
    """Case-folded project folder name immediately below 'Projects', or '' if not inside a project folder."""
    from pathlib import PurePath
    parts = PurePath(str(path or "").replace("\\", "/")).parts
    for i, p in enumerate(parts):
        if p == "Projects" and i + 1 < len(parts):
            return parts[i + 1].strip().lower()
    return ""


def _parse_args_dict(raw) -> dict:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            import json
            val = json.loads(raw or "{}")
            return val if isinstance(val, dict) else {}
        except ValueError:
            return {}
    return {}


def _project_name_of_call(c: dict) -> str:
    name = str((c or {}).get("name") or (c or {}).get("tool") or "")
    if name not in ("read_document", "list_documents"):
        return ""
    a = _parse_args_dict((c or {}).get("args"))
    for k in ("path", "folder", "dir", "root", "subdir"):
        val = str(a.get(k) or "").strip()
        if val:
            pn = _project_name_of_path(val)
            if pn:
                return pn
    return ""


def _running_job_for_project(proj_name: str) -> bool:
    """True when a queued/running background job targets `proj_name`."""
    if not proj_name:
        return False
    try:
        from . import job_chain, job_queue
        for j in job_queue._all():
            if str(j.get("state") or "") not in ("queued", "running"):
                continue
            args = j.get("args") if isinstance(j.get("args"), dict) else {}
            keys = job_chain._deal_keys(args) if hasattr(job_chain, "_deal_keys") else []
            if any(_project_name_of_path(k) == proj_name for k in keys):
                return True
            raw = str(args).lower()
            if "projects/" + proj_name in raw or "projects\\" + proj_name in raw:
                return True
    except Exception:  # noqa: BLE001
        return False
    return False


def switch_deal(new_deal: str) -> bool:
    """Prune stale job_hold items/fill/review and job_facts reads from other Projects/ deals when switching to `new_deal`.
    Does nothing if EAR_BRIDGE_JOB_DEAL_ISOLATE=0 or if a background job is currently queued/running for the old deal."""
    if not on() or not deal_isolate_on():
        return False
    want = _project_name_of_path(new_deal)
    if not want:
        return False
    old_names: set[str] = set()
    with _LOCK:
        for it in _REC["items"]:
            pn = _project_name_of_call(it)
            if pn and pn != want:
                old_names.add(pn)
    try:
        from . import job_facts
        with job_facts._LOCK:
            for r in job_facts._READS:
                pn = _project_name_of_path(r.get("path") or "")
                if pn and pn != want:
                    old_names.add(pn)
    except Exception:  # noqa: BLE001
        pass
    try:
        from . import review_ledger
        with review_ledger._LOCK:
            for ev in review_ledger.EVENTS:
                if ev.get("kind") == "read":
                    pn = _project_name_of_path(ev.get("deal") or "") or _project_name_of_path(ev.get("path") or "")
                    if pn and pn != want:
                        old_names.add(pn)
            for d in review_ledger._DECLARED:
                pn = _project_name_of_path(d)
                if pn and pn != want:
                    old_names.add(pn)
    except Exception:  # noqa: BLE001
        pass
    if not old_names:
        return False
    if any(_running_job_for_project(o) for o in old_names):
        return False
    with _LOCK:
        _REC["items"] = [it for it in _REC["items"] if not (_project_name_of_call(it) and _project_name_of_call(it) != want)]
        _REC["fill"] = None
        _REC["review"] = None
    try:
        from . import job_facts
        job_facts.prune_to_deal(new_deal)
    except Exception:  # noqa: BLE001
        pass
    try:
        from . import review_ledger
        review_ledger.prune_to_deal(new_deal)
    except Exception:  # noqa: BLE001
        pass
    return True


def note_ran(ran: list, *, is_user: bool, now: float | None = None) -> bool:
    """The round's finished tool calls. Opens the job when a document tool ran for the identified User and keeps each
    finished document tool's clipped result (item B). Returns True when this turn is a job."""
    if not on() or not is_user:
        return False
    now = time.time() if now is None else now
    hit = False
    if deal_isolate_on():
        seen_deals: dict[str, str] = {}
        for c in ran or []:
            res = str((c or {}).get("result") or "")
            if not res.strip() or res.startswith(_DOC_ERR_PREFIXES):
                continue
            pn = _project_name_of_call(c)
            if pn:
                seen_deals.setdefault(pn, "Projects/" + pn)
        if len(seen_deals) == 1:
            switch_deal(next(iter(seen_deals.values())))
    try:
        from . import job_facts
        job_facts.note_ran(ran, now)                        # the documents' text, kept for the job's working-facts block
    except Exception:  # noqa: BLE001
        pass
    with _LOCK:
        if _REC["items"] and now - _REC["ts"] > RECORD_S:
            _REC.update(items=[], fill=None, review=None)
        for c in ran or []:
            if not _is_job_call(c):
                continue
            hit = True
            name = str(c.get("name") or "")
            res = " ".join(str(c.get("result") or "").split())
            if name == "skill":
                continue                                    # the procedure is not a result of the job
            _REC["items"].append({"tool": name, "args": " ".join(str(c.get("args") or "").split())[:200],
                                  "result": res[:RESULT_CLIP]})
        if hit:
            _JOB.update(open=True, turn_ran=True, ended=0.0, epoch=_EPOCH["n"])
            _REC.update(ts=now, epoch=_EPOCH["n"])
            del _REC["items"][:-20]                         # at most the last twenty calls
    return hit


def turn_end(now: float | None = None) -> None:
    """The turn is over (answered or cancelled): the job stays in hand for the grace, its record stays for RECORD_S."""
    if not on():
        return
    with _LOCK:
        if _JOB["open"]:
            _JOB.update(open=False, ended=time.time() if now is None else now)


def active(now: float | None = None) -> bool:
    """A job is in hand: its turn is running, or it ended less than GRACE_S ago."""
    if not on():
        return False
    now = time.time() if now is None else now
    with _LOCK:
        return bool(_JOB["open"] or (_JOB["ended"] and now - _JOB["ended"] <= GRACE_S))


def turn_is_job() -> bool:
    with _LOCK:
        return bool(on() and _JOB["turn_ran"])


def job_rounds(env=None) -> int:
    """(EAR_BRIDGE_JOB_ROUNDS, default 12; the live run 2 bench: eight rounds ran out before the fill)."""
    e = os.environ if env is None else env
    try:
        n = int(str(e.get("EAR_BRIDGE_JOB_ROUNDS", "")).strip())
        return n if n > 0 else 12
    except ValueError:
        return 12


def rounds_limit(base: int) -> int:
    """Item 6: the tool-round limit of a turn; a turn in which a document tool ran may take job_rounds()."""
    return max(int(base), job_rounds()) if turn_is_job() else int(base)


PUSH_LINE = " Write the template now with the figures you have; mark anything missing as Not stated."
_JOB_ASK = re.compile(r"\b(?:fill|complete|populate)\b[^.?!]{0,80}\btemplate\b", re.I)


def _flag(name: str) -> bool:
    return str(os.environ.get(name, "1")).strip().lower() not in ("0", "false", "no", "off", "")


def one_pair_order_on() -> bool:
    """(EAR_BRIDGE_DONE_LINE_LAST, default 1; 0 = the done line before her words, as before)."""
    return _flag("EAR_BRIDGE_DONE_LINE_LAST")


def job_ask(text: str) -> bool:
    """The turn's words ask for the document job (fill a template), or match the doc-to-deliverable skill."""
    t = str(text or "")
    if _JOB_ASK.search(t):
        return True
    try:
        from . import skills
        hit = skills.match(t, skills.load())
        return bool(hit and hit["name"] == SKILL_NAME)
    except Exception:  # noqa: BLE001
        return False


def fill_push_due(all_ran: list) -> bool:
    """(EAR_BRIDGE_JOB_FILL_PUSH, default 1) True when documents were read (or a template inspected) in this turn and NO real fill ran
    (a fill's result starts 'Wrote'). It does NOT look at the round cap: push_decision() adds that (12-21), so a turn that merely
    read and showed a document is not pushed to fill."""
    if not on() or not _flag("EAR_BRIDGE_JOB_FILL_PUSH"):
        return False
    names = [str(c.get("name") or "") for c in all_ran or []]
    if any(n == "fill_template" and str(c.get("result") or "").startswith("Wrote") for n, c in zip(names, all_ran)):
        return False
    return any(n in ("read_document", "fill_template") for n in names)


def at_cap(rounds: int, limit: int) -> bool:
    """The turn's tool rounds have passed its limit: the same test that turns `again` false in ear_bridge._display_round
    (`rounds <= job_hold.rounds_limit(OWN_TOOL_ROUNDS)`)."""
    return int(rounds) > int(limit)


def push_decision(all_ran: list, *, rounds: int, limit: int) -> str:
    """(EAR_BRIDGE_JOB_FILL_PUSH_AT_CAP_ONLY, default 1; 0 = the 12-14 rule: push whenever fill_push_due)
    'push' = give the one fill-only round; 'skip' = it was due by the old rule but the round cap did not cut the turn
    (a log row is written by the caller); 'no' = not due."""
    if not fill_push_due(all_ran):
        return "no"
    if _flag("EAR_BRIDGE_JOB_FILL_PUSH_AT_CAP_ONLY") and not at_cap(rounds, limit):
        return "skip"
    return "push"


def push_payload(second: dict, fill_tools: list) -> dict:
    """The one more ask: only fill_template offered, forced by NAME (an OpenAI-style named tool_choice, which this endpoint takes),
    and the DO line on the system message. The caller's payload is not changed."""
    out = dict(second, tools=list(fill_tools), tool_choice={"type": "function", "function": {"name": "fill_template"}})
    msgs = list(out.get("messages") or [])
    if msgs and msgs[0].get("role") == "system":
        msgs[0] = dict(msgs[0], content=str(msgs[0].get("content") or "") + PUSH_LINE)
    out["messages"] = msgs
    return out


# ── words heard while a job is in hand (item A) ─────────────────────────────────────────────────────────────────
def is_cut(text: str, stop_only=None) -> bool:
    """A real stop: the bridge's own stop words (wake.stop_only), or cancel / never mind / forget it / stop."""
    t = " ".join(str(text or "").split())
    if not t:
        return False
    if _CUT.match(t):
        return True
    return bool(stop_only is not None and stop_only(t))


_ACK = re.compile(r"^(?:(?:ok(?:ay)?|good|nice|great|thanks?|thank\s+you|right|yes|yeah|yep|perfect|cool|uh\s*huh|"
                  r"mm+\s*hm+|got\s+it|go\s+ahead|keep\s+going|carry\s+on)\b[\s,.!]*)+$", re.I)


def is_remark(text: str) -> bool:
    """Only a bare acknowledgement ("okay", "nice", "got it", "keep going") is not a turn of its own; any other words of the
    User are held, never dropped."""
    return bool(_ACK.match(" ".join(str(text or "").split())))


def decide(text: str, *, is_user: bool, stop_only=None, named: bool = False, residual: str = "") -> dict:
    """What a job in hand does with words heard now. {"do": "cut" | "hold" | "ignore" | "pass", "why": ...}.
    pass = not this module's (no job, or the name plus words that are not a stop: today's road)."""
    if not active():
        return {"do": "pass", "why": "no job"}
    if not is_user:
        return {"do": "ignore", "why": "guest"}
    if named:
        return ({"do": "cut", "why": "name and stop"} if is_cut(residual, stop_only) else {"do": "pass", "why": "name"})
    if is_cut(text, stop_only):
        return {"do": "cut", "why": "stop"}
    if is_remark(text):
        return {"do": "ignore", "why": "remark"}
    return {"do": "hold", "why": "words over the job"}


# ── item B: the record handed to the next turn ──────────────────────────────────────────────────────────────────
def record_note(*, is_user: bool, now: float | None = None) -> str:
    """The note for the next turn: what the last job already read and computed. '' when none, expired, another
    session, or the speaker is not the identified User."""
    if not on() or not is_user:
        return ""
    now = time.time() if now is None else now
    with _LOCK:
        if not _REC["items"] or now - _REC["ts"] > RECORD_S or _REC["epoch"] != _EPOCH["n"]:
            return ""
        lines = ["- %s %s -> %s" % (i["tool"], i["args"], i["result"]) for i in _REC["items"]]
    body = "\n".join(lines)
    if len(body) > RECORD_CLIP:
        body = body[-RECORD_CLIP:]
    return (" What you already read and computed for the job in hand, %d s ago (the finished results):\n%s\nIf this turn "
            "continues that job, use these results and go on to the next step; read a document again only when it was "
            "not read here." % (int(now - _REC["ts"]), body))


def clear(why: str = "") -> bool:
    """The session ended, the documents were closed, or a real stop: the record and the job are gone."""
    with _LOCK:
        had = bool(_REC["items"] or _JOB["open"] or _REC.get("fill") or _REC.get("review"))
        _REC.update(items=[], ts=0.0, fill=None, review=None)
        _JOB.update(open=False, turn_ran=False, ended=0.0)
        _facts_clear()
        if why in ("session_end", "privacy_close"):
            _EPOCH["n"] += 1
        if why == "session_end":
            try:
                from . import board_call
                board_call.session_end()           # an EMPTY board's file goes with the session; a board with lines stays
            except Exception:  # noqa: BLE001
                pass
        return had


# ── item 4: the fixed done line ─────────────────────────────────────────────────────────────────────────────────
_NOT_IN_DOCS = re.compile(r"^\W*(?:not\s+stated|not\s+provided|n/?a|unknown|not\s+available|none\s+provided|tbd)\b", re.I)


def is_not_in_documents(value) -> bool:
    """A field the documents did not give: empty, or starting with not stated / not provided / n/a / unknown / not available /
    none provided / tbd (any case, after trimming)."""
    v = str(value if value is not None else "").strip()
    return not v or bool(_NOT_IN_DOCS.match(v))


def speakable_name(path: str) -> str:
    """A file's base name the way it is said: no folder, underscores and hyphens as spaces (the extension stays)."""
    base = os.path.basename(str(path or "").replace("\\", "/"))
    return re.sub(r"[_\s]+", " ", base.replace("-", " ")).strip()


def note_fill(detail: dict) -> None:
    """fill_template's structured detail (template_fill.take_detail()): kept for this turn's done line."""
    if not on() or not isinstance(detail, dict) or not detail.get("written"):
        return
    vals = [str((f or {}).get("value") if (f or {}).get("value") is not None else "") for f in (detail.get("fields") or [])
            if isinstance(f, dict)]
    stated = sum(1 for v in vals if is_not_in_documents(v))
    with _LOCK:
        _REC["fill"] = {"file": str(detail.get("output") or ""), "filled": int(detail.get("filled") or 0),
                        "left": len(detail.get("missing") or []) + stated,
                        "total": int(detail.get("filled") or 0) + len(detail.get("missing") or []),
                        "draft": bool(detail.get("banner"))}


def note_review(detail: dict) -> None:
    """review_deliverable's detail (review_call.take_detail()): the turn's done line says checked or still a draft."""
    if not on() or not isinstance(detail, dict) or not detail.get("deliverable"):
        return
    with _LOCK:
        _REC["review"] = {"file": str(detail.get("checked_file") or detail.get("deliverable") or ""),
                          "ok": detail.get("verdict") == "CHECKED", "n": int(detail.get("traced") or 0),
                          "flags": len(detail.get("flags") or []), "draft": str(detail.get("deliverable") or ""),
                          "at": time.time(), "n_checks": int(detail.get("review_n") or 0),
                          "spoken": str(detail.get("spoken") or "")}


RECHECK_ENV = "EAR_BRIDGE_JOB_END_RECHECK"


def recheck_on(env=None) -> bool:
    """(EAR_BRIDGE_JOB_END_RECHECK, default 1; 0 = the brain alone asks for a second check, as before)."""
    e = os.environ if env is None else env
    return on(e) and str(e.get(RECHECK_ENV, "1")).strip().lower() not in ("0", "false", "no", "off", "")


def recheck_due() -> str:
    """(14 Dec, live run 2) The draft's file name when the job's last check FAILED and a read or a sum was made after it, and a
    check is still allowed (MAX_REVIEWS): the bridge runs the second check itself at the job's end. '' otherwise."""
    if not recheck_on():
        return ""
    with _LOCK:
        rv = _REC.get("review")
        rv = dict(rv) if rv else None
    if not rv or rv.get("ok") or not rv.get("flags") or not rv.get("draft"):
        return ""
    try:
        from . import review_call, review_ledger
        if rv.get("n_checks", 0) >= review_call.MAX_REVIEWS:
            return ""
        snap = review_ledger.snapshot()
    except Exception:  # noqa: BLE001
        return ""
    if any(e["ts"] > rv["at"] for e in snap["reads"] + snap["calcs"]):
        return rv["draft"]
    return ""


def take_done_line() -> str:
    """The bridge's own sentence when a file was written this turn (plain words, once), '' otherwise."""
    with _LOCK:
        f = _REC.get("fill")
        rv = _REC.get("review")
        _REC["fill"] = None
        _REC["review"] = None
    if rv and rv.get("file"):                                  # the review loop's own sentence beats the fill's
        if rv["ok"]:
            return "Done. The file %s is checked: %d figure%s traced to the documents." % (
                speakable_name(rv["file"]), rv["n"], "" if rv["n"] == 1 else "s")
        if rv.get("spoken"):                                   # the check's own sentence: it names the first flag
            return rv["spoken"]
        return "The check found %d problem%s in %s, so it stays a draft." % (
            rv["flags"], "" if rv["flags"] == 1 else "s", speakable_name(rv["file"]))
    if not f or not f.get("file"):
        return ""
    name = speakable_name(f["file"])
    tail = " It is a draft until it is checked." if f.get("draft") else ""
    if not f["left"]:
        return "Done. The file %s is written: all %d field%s filled.%s" % (
            name, int(f.get("total") or f["filled"]), "" if int(f.get("total") or f["filled"]) == 1 else "s", tail)
    total = int(f.get("total") or f["filled"])
    return "Done. The file %s is written: %d field%s, %d of them not in the documents.%s" % (
        name, total, "" if total == 1 else "s", f["left"], tail)


def raw_clip(text: str) -> str:
    return " ".join(str(text or "").split())[:FALLBACK_RAW_CLIP]


CONTINUE_NOTE = ("Your last ask came back with nothing to say. The job is not finished: call the next tool it needs "
                 "(read, calculate or fill_template), or say in one short sentence what is done.")
CONTINUE_MAX = 2
