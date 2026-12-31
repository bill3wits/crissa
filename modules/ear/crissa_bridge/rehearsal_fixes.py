"""Build 25 item 24: three small fixes from the 12-03 demo rehearsal (RESULT-20261203-demo-rehearsal-findings.md).

Each has its own switch; code default OFF, the shipped defaults file turns each ON. The kill value is 0.

  EAR_BRIDGE_LEAD_IN_REST   (b) a reply that comes after a SCRIPTED lead-in ("Checking the lease for you.") is spoken
                            whole when it does not begin with that lead-in. 1.0.23's rule matched every reply to the
                            clause on the air; a failed match was silence (`rest_empty`).
  EAR_BRIDGE_SAVE_CLAIM     (c) "I've noted ..." / "I've saved ..." with no remember call in the turn is not spoken as
                            done. The claim sentence is replaced by one honest line; the rest of the reply stands.
  EAR_BRIDGE_SERVING_NAME   (d) the model's serving label ('ops') is a machine key, not her name or brain: the model
                            line in her system text no longer hands it over as a name.
"""
from __future__ import annotations

import os
import re

LEAD_IN_ENV = "EAR_BRIDGE_LEAD_IN_REST"
SAVE_ENV = "EAR_BRIDGE_SAVE_CLAIM"
JOB_START_CLAIM_ENV = "CRISSA_JOB_START_CLAIM_CHECK"
SERVING_ENV = "EAR_BRIDGE_SERVING_NAME"
CLARITY_ENV = "EAR_BRIDGE_SERVING_CLARITY"
OWN_CLAUSE_ENV = "EAR_BRIDGE_OWN_CLAUSE_ANSWER"


def _on(name: str) -> bool:
    return os.environ.get(name, "0").strip().lower() in ("1", "true", "yes", "on")


def lead_in_on() -> bool:
    return _on(LEAD_IN_ENV)


def save_claim_on() -> bool:
    return _on(SAVE_ENV)


def job_start_claim_on() -> bool:
    return os.environ.get(JOB_START_CLAIM_ENV, "1").strip().lower() not in ("0", "false", "no", "off", "")


def own_clause_on() -> bool:
    return _on(OWN_CLAUSE_ENV)


def serving_name_on() -> bool:
    return _on(SERVING_ENV)


# ---- (b) -------------------------------------------------------------------------------------------------------------

def _flat(t: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (t or "").lower()).strip()


def rest_after_lead_in(reply: str, clause: str, intro_clause: str, rest: str) -> str:
    """`rest` as the caller found it; when it is empty, the reply is not, and the clause on the air IS the scripted
    lead-in (not the first words of her model's text), the whole reply: it is a new answer, not a continuation."""
    if not lead_in_on() or (rest or "").strip():
        return rest
    if not (reply or "").strip() or not (clause or "").strip():
        return rest
    if " ".join(clause.split()) != " ".join((intro_clause or "").split()):
        # her model's OWN clause: a reply that restates it (most of its words again) is never said twice; a reply that is
        # a different answer (demo run9: 'I'm looking for the lease.' then the lease's facts) is spoken whole
        cw = set(_flat(clause).split())
        if not own_clause_on() or not cw or len(cw & set(_flat(reply).split())) / len(cw) >= 0.5:
            return rest
    if _flat(reply) == _flat(clause):      # no answer of her own after the tools: the lead-in stood in as the reply
        return rest
    return str(reply)


# ---- (c) -------------------------------------------------------------------------------------------------------------

_CLAIM = re.compile(
    r"(?:\bi(?:'ve| have)\s+(?:just\s+)?(?:noted|saved|stored|jotted|written\s+(?:that|it|this)\s+down|remembered|"
    r"made\s+a\s+note|added\s+(?:that|it|this)\s+to\s+(?:my\s+)?(?:notes|memory)|kept\s+(?:that|it|this))"
    r"|\bi(?:'ll| will)\s+remember\s+(?:that|it|this)"
    r"|\b(?:noted|saved|stored)\s*[.!](?:\s|$)"
    r"|\bi(?:'ll| will)\s+(?:make\s+a\s+note|note\s+(?:that|it|this)))", re.I)
_SPLIT = re.compile(r"(?<=[.!?])\s+")
SAVE_NOTE = "I haven't saved that to memory yet; ask me to remember it and I'll store it."


def has_save_claim(text: str) -> bool:
    return bool(_CLAIM.search(text or ""))


def saved_in(tools_ran) -> bool:
    return any(str(n) in ("remember", "add_document") for n in (tools_ran or []))


def check_save_claim(text: str, tools_ran) -> tuple[str, bool]:
    """(text, changed). With the switch on, a sentence that claims a save while no remember / add_document call ran
    this turn is dropped and one plain line stands once at its end; a negative ("I haven't noted") is left alone."""
    if not save_claim_on() or not (text or "").strip() or saved_in(tools_ran):
        return text, False
    parts = _SPLIT.split(text.strip())
    keep, hit = [], False
    for p in parts:
        if _CLAIM.search(p) and not re.search(r"\b(?:not|n't|never|haven't|didn't)\b", p, re.I):
            hit = True
            continue
        keep.append(p)
    if not hit:
        return text, False
    return " ".join(keep + [SAVE_NOTE]).strip(), True


# ---- (c2) build 32 polish: refused start_background_job with false "Starting that now" claim ----------------------------

_JOB_START_CLAIM = re.compile(
    r"(?:\bstarting\s+(?:that|it|this|the\s+(?:job|fill|work|draft|review|check|template|list|memo|analysis))\b"
    r"|\bi(?:'ve| have)\s+(?:just\s+)?(?:started|kicked\s+off|queued|launched)\b"
    r"|\bi(?:'m| am)\s+(?:starting|kicking\s+off|launching|queuing)\b"
    r"|\bstarted\s+(?:the\s+(?:job|fill|work|draft|review|check|template|list|memo|analysis)|that|it)\b"
    r"|\bkicking\s+(?:that|it|this)\s+off\b"
    r"|\b(?:job|fill|run)\s+(?:is|has)\s+(?:now\s+)?(?:started|queued)\b"
    r"|\bi(?:'ll| will)\s+(?:start|kick\s+off)\s+(?:that|it|this|the\s+(?:job|fill|work|draft|review|check|template|list))\b)",
    re.I)
_NEG_GUARD = re.compile(r"\b(?:not|n't|never|haven't|didn't|unable|couldn't|won't|can't|cannot|no\s+second\s+job|did\s+not)\b", re.I)

_REFUSAL_MAP = (
    ("active", re.compile(r"still\s+(?:running|queued)|already\s+runs|already\s+running", re.I),
     "I did not start that job because a job for this template is already queued or running."),
    ("duplicate", re.compile(r"ask\s+nothing\s+new|already\s+has\s+finished|no\s+second\s+job", re.I),
     "I did not start a second job because the previous one already finished and no new change was requested."),
    ("turn_limit", re.compile(r"most\s+one\s+turn\s+starts|were\s+already\s+started\s+in\s+this\s+turn", re.I),
     "I did not start that job because the limit for new jobs in this turn was reached."),
    ("not_identified", re.compile(r"person\s+who\s+is\s+identified|works\s+only\s+for", re.I),
     "I did not start that job because only the identified User can start background jobs."),
    ("unknown_kind", re.compile(r"unknown\s+job\s+kind", re.I),
     "I did not start that job because that job type is not available."),
    ("cleared", re.compile(r"already\s+cleared|checked\s+copy", re.I),
     "I did not start that job because the checked list is already complete."),
)


def has_job_start_claim(text: str) -> bool:
    return bool(_JOB_START_CLAIM.search(text or ""))


def job_start_refusal_kind(refusal: str) -> str:
    raw = str(refusal or "")
    for kind, pat, _msg in _REFUSAL_MAP:
        if pat.search(raw):
            return kind
    return "other"


def _plain_refusal_reason(refusal: str) -> str:
    """Map start_background_job refusals to fixed plain messages without echoing paths or doc names."""
    raw = str(refusal or "")
    for _kind, pat, msg in _REFUSAL_MAP:
        if pat.search(raw):
            return msg
    return "I did not start that job because the request was refused."


def check_job_start_claim(text: str, rm: dict | None) -> tuple[str, bool]:
    """(text, changed). Kill switch CRISSA_JOB_START_CLAIM_CHECK (default 1).
    When start_background_job was refused in this turn (and no job actually started):
    replace any non-negated start claim (or an empty/cut finish_reason=='length' reply) with one plain refusal line."""
    if not job_start_claim_on() or not isinstance(rm, dict):
        return text, False
    refusal = rm.get("job_start_refused")
    if not refusal or rm.get("job_started_in_turn"):
        return text, False
    note = _plain_refusal_reason(str(refusal))
    stripped = (text or "").strip()
    if not stripped:
        if rm.get("finish_reason") == "length":
            return note, True
        return text, False
    parts = _SPLIT.split(stripped)
    keep, hit = [], False
    for p in parts:
        if _JOB_START_CLAIM.search(p) and not _NEG_GUARD.search(p):
            hit = True
            continue
        keep.append(p)
    if not hit:
        if rm.get("finish_reason") == "length":
            return " ".join(keep + [note]).strip(), True
        return text, False
    return " ".join(keep + [note]).strip(), True


# ---- (d) -------------------------------------------------------------------------------------------------------------

# Serving labels: what a local engine is launched as (the house's brain is served as 'ops'), never what she is.
SERVING_NAMES = {"ops", "default", "main", "local", "model", "llm", "server", "served", "crew", "brain", "beast",
                 "chat", "assistant", "gpt", "test"}


def serving_names() -> set[str]:
    extra = {x.strip().lower() for x in os.environ.get("EAR_BRIDGE_SERVING_NAMES", "").split(",") if x.strip()}
    return SERVING_NAMES | extra


def is_serving_name(model: str) -> bool:
    m = str(model or "").strip().split("/")[-1].lower()
    return bool(m) and m in serving_names()


def serving_line(who: str) -> str:
    """The model line when the id is only a serving label."""
    return (" You run on a language model served by %s. Its serving label is a machine key, not a name: never say it "
            "as your name or your brain's name. If they ask which model you are, say only that you run on a language "
            "model on this computer and that you do not know its brand." % who)


# ---- (d2) build 29 part J: clarity about the serving label, not a ban ------------------------------------------------
# His ruling 12-12: "let her know its okay to answer as per the start script or her innate understanding. Just don't
# preclude her from reporting the underlying model for the server named ops. Just clarity not hard coded 'don'ts' list".
# Item 24 (d) cured "I am ops" but told her to say she does not know her brand. With this switch ON (default) a serving
# label gets a line that STATES what the label is (the server's start name, neither the model's name nor hers) and lets her
# answer from what she knows of herself and from what the engine itself reports (a fact read live from the engine on this
# computer, never typed by a person). Kill: EAR_BRIDGE_SERVING_CLARITY=0 = build 28's line exactly.
# The engine's report: GET <root>/get_model_info (SGLang; 0.5 ms here, never /health or /get_server_info, which are slow).
# It is read OFF the turn's path: model_line only reads a cache; a background thread refreshes it (0.5 s timeout, loopback
# only). No answer yet or ever = no "the server reports" clause.
import threading
import time
import urllib.parse
import urllib.request

REPORT_TTL_S = 600.0
REPORT_TIMEOUT_S = 0.5
_SAFE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.\- ]{0,59}")
_report_cache: dict = {}          # root -> (read at, clause text)
_report_busy: set = set()
_report_lock = threading.Lock()


def clarity_on() -> bool:
    return os.environ.get(CLARITY_ENV, "1").strip().lower() not in ("0", "false", "no", "off")


def _root_of(url: str) -> str:
    """The engine's root for a LOOPBACK url (.../v1 or .../v1/chat/completions); "" for any other host."""
    u = urllib.parse.urlsplit(str(url or ""))
    if (u.hostname or "").lower() not in ("127.0.0.1", "localhost", "::1") or u.scheme not in ("http", "https"):
        return ""
    return "%s://%s" % (u.scheme, u.netloc)


def _fetch_info(root: str) -> dict:
    import json  # noqa: PLC0415
    with urllib.request.urlopen(root + "/get_model_info", timeout=REPORT_TIMEOUT_S) as r:   # noqa: S310 - loopback only
        raw = r.read(65536)
    obj = json.loads(raw.decode("utf-8", "replace"))
    return obj if isinstance(obj, dict) else {}


def report_clause(info: dict) -> str:
    """What the engine reports, as a sentence, from the model type alone (an architecture is a code class name, never passed). A path
    ("/model") or anything not name-shaped is never passed. "" when nothing usable."""
    bits = []
    mt = info.get("model_type")
    if isinstance(mt, str) and _SAFE.fullmatch(mt):
        bits.append('model type "%s"' % mt)
    return " The server itself reports its %s." % " and ".join(bits) if bits else ""


def _refresh(root: str) -> None:
    try:
        clause = report_clause(_fetch_info(root))
    except Exception:  # noqa: BLE001 - a silent or slow engine is just no clause
        clause = ""
    with _report_lock:
        _report_cache[root] = (time.time(), clause)
        _report_busy.discard(root)


def engine_report(url: str) -> str:
    """The cached clause for this engine ("" if none yet); never waits: a stale or missing entry starts a refresh."""
    root = _root_of(url)
    if not root:
        return ""
    with _report_lock:
        at, clause = _report_cache.get(root, (0.0, ""))
        stale = time.time() - at > REPORT_TTL_S
        start = stale and root not in _report_busy
        if start:
            _report_busy.add(root)
    if start:
        threading.Thread(target=_refresh, args=(root,), name="engine-report", daemon=True).start()
    return clause


def clarity_line(who: str, label: str, report: str = "") -> str:
    """The model line for a serving label under the clarity rule: facts, and leave to her what she knows."""
    return (' You run on a language model served by %s under the label "%s". That label is the '
            "server's start name, not the model's name and not your name.%s If they ask which model you are, answer "
            "plainly from what you know of yourself%s; if you are not sure, say what you do know and that the label "
            "is only a start name." % (who, label, report, " and from what the server reports" if report else ""))

