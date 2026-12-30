"""Her helpers (build 30, T3 + T4): fresh chats of her own brain that each read ONE document and bring back cited facts.

WHY (his words 12-14: 'her own skills and subs ... her to her comms'; 12-16: 'fewer agents'): one read_document call
returns about three pages, so a 100-page offering memo costs her 30+ tool rounds inside one turn. A helper reads the
whole document in its own fresh conversation and hands her a short fact sheet instead. Helpers are not characters or a
team: the same brain, a fresh chat, a fixed job, read-only.

THE SHAPE (generalised from the blind reviewer, review_call CRISSA_REVIEW_SUB):
  run_helper(brief, document, tools=("read_document", "calculate"))
    1  the document is opened by CODE under read_document's own rules (the allowlisted folders, the Vault, the blocked
       names, the 50 MB cap: local_docs.resolve_readable_file) and split into places (a page, a cell, a line:
       review_call.units_of);
    2  the places go to a fresh chat of THIS MACHINE's brain (loopback only; a remote brain is refused), in parts of
       max_chars_per_part, at most max_parts parts; no persona, no tools, temperature 0;
    3  the helper answers ONE JSON object: facts [{fact, figure, place, quote}], calcs [{label, action, args}], not_found;
    4  CODE checks every fact: the quote must be in the cited place of this document, and the figure (when there is one)
       must be in the quote. A fact that fails is NOT VERIFIED and never reaches her as a fact;
    5  'calculate' in tools: the helper's calcs run through the calculator's own code (calculate_call), the result is
       code's, never the helper's;
    6  the read is noted in the review loop's record (review_ledger), so the judge can trace a figure a helper found.
  run_helpers(jobs) runs several side by side and gathers one page:
    - at most helpers_max at a time (config/crissa-helpers.json; CRISSA_HELPERS_MAX; the card bench T0 sets the number);
    - a time limit each (seconds_per_helper);
    - the heat stop (Tctl 85, a half 90, the card 90; Krew part U's rule, read here without Krew): a helper is not
      STARTED while the machine is over a line; once the wait runs out the rest are reported as held for heat.
  - HER FACE FIRST (the T0 bench 12-16: any helper chat on :8000 while she speaks doubles the drawn head's chunk time and
    drops her to tiles, even one): every helper chat asks the Priority gate (lib/face_first_gate.py, lane 'other') before it
    starts; with Priority = Speech it starts only between her lines (her pauses, or when she is not on the air), with
    Priority = Tasks at once. The wait is capped (face_first_max_wait_s); the helper's own time limit starts after it.
    CRISSA_HELPERS_FACE_FIRST=off skips the gate (A/B only).
  It is synchronous: the job queue (T5) runs it as kind 'helpers' (register_on(job_queue)), one step, from its own thread.

WHAT IT NEVER DOES: write a file, call outside this machine, run a shell, read outside read_document's folders, use a
tool other than read_document / calculate. Identified User only. Office: allowed (it reads documents like
read_document; the dispatcher notes the document open, the lock starts).

SWITCH: CRISSA_HELPERS (default off). Off = the tool is not offered and run_helpers refuses.
"""
from __future__ import annotations

import contextlib
import concurrent.futures as cf
import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from .home import PACK_ROOT

NAME = "ask_helpers"
SWITCH_ENV = "CRISSA_HELPERS"
CONFIG_ENV = "CRISSA_HELPERS_CONFIG"
ALLOWED_TOOLS = ("read_document", "calculate")
USER_LEVELS = ("bau", "allow", "legacy")
DEFAULTS = {
    "helpers_max": 3,                 # the T0 card bench 12-16 (RESULT-20261216-b30-helper-bench.md): 3; 4 tripped the heat stop
    "helpers_hard_max": 4,            # never more, whatever the config says (Krew part U's worker cap)
    "seconds_per_helper": 180,
    "max_chars_per_part": 48000,      # about 12k tokens of places per chat
    "max_parts": 6,                   # a document bigger than this is read in part, and the sheet says so
    "max_facts_per_part": 25,
    "max_tokens": 3000,
    "max_tokens_fact_field": 3600,    # b31 S82: the limit when each fact also carries its `field` (the stored lease readers reach 11,185 characters with 42 facts; a tag is about 46 characters a fact)
    "heat": {"cpu": 85.0, "half": 90.0, "card": 90.0},
    "heat_wait_s": 120,
    "result_chars": 8000,
    "face_first_max_wait_s": 600,     # the longest a helper chat waits for her to finish speaking (his 12-16: a draft may wait)
}
FACE_ENV = "CRISSA_HELPERS_FACE_FIRST"   # hold (default) | off. The bench: ANY helper chat while she speaks breaks the drawn head
MAX_JOBS = 8
BRIEF_MAX = 4500                  # b30 12-23: a template-driven brief (the fields + the row's printed cells) is longer than a hand-written one

TOOL = {
    "type": "function",
    "function": {
        "name": NAME,
        "description": (
            "Hand documents to helpers: each helper reads ONE whole local document (PDF, Excel, Word, CSV or text, in the "
            "documents folder) in a fresh chat and brings back a fact sheet; every fact carries its page or cell and is "
            "checked by code against the document. Use it for long documents or several at once instead of reading them "
            "page by page. Helpers run side by side (a few at a time). Works only for the identified User."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "jobs": {
                    "type": "array",
                    "description": "One entry per document (at most 8).",
                    "items": {
                        "type": "object",
                        "properties": {
                            "document": {"type": "string", "description": "The file's path as list_documents prints it"},
                            "brief": {"type": "string",
                                      "description": "What to find in it: the figures this job needs, named as the User asked "
                                                     "for them"},
                            "calculate": {"type": "boolean",
                                          "description": "Optional: let the helper ask the calculator for derived figures"},
                        },
                        "required": ["document", "brief"],
                    },
                },
            },
            "required": ["jobs"],
        },
    },
}
GLOSS = "ask_helpers (helpers read whole documents side by side and bring back cited facts)"

_ASKER = {"level": None, "voice": False}
LAST_DETAIL: dict = {}
_LOCK = threading.Lock()


# ------------------------------------------------------------------ switch, asker, config
def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(SWITCH_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def tools() -> list:
    return [TOOL] if on() else []


def handles(name: str) -> bool:
    return on() and str(name or "") == NAME


def note_asker(level, user_voice) -> None:
    _ASKER["level"], _ASKER["voice"] = level, bool(user_voice)


def _is_user() -> bool:
    from . import job_trust                       # build 30: a background job runs for the User who started it
    return job_trust.on() or (_ASKER["level"] in USER_LEVELS and bool(_ASKER["voice"]))


def take_detail() -> dict:
    d = dict(LAST_DETAIL)
    LAST_DETAIL.clear()
    return d


def config(env=None) -> dict:
    """DEFAULTS <- the job queue's helpers_max (config/job-queue.json, ONE number for both) <- config/crissa-helpers.json
    (or CRISSA_HELPERS_CONFIG; it carries no helpers_max in the kit) <- CRISSA_HELPERS_MAX / CRISSA_HELPER_SECONDS.
    helpers_max is clamped to 1..helpers_hard_max (DEFAULTS' hard max is never raised by a file)."""
    e = os.environ if env is None else env
    cfg = json.loads(json.dumps(DEFAULTS))
    raw = None
    p = Path(str(e.get(CONFIG_ENV) or "").strip() or (PACK_ROOT / "config" / "crissa-helpers.json"))
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            for k, v in raw.items():
                if k == "heat" and isinstance(v, dict):
                    cfg["heat"].update({kk: float(vv) for kk, vv in v.items() if kk in cfg["heat"]})
                elif k in cfg and k not in ("helpers_hard_max",) and isinstance(v, (int, float)) and not isinstance(v, bool):
                    cfg[k] = v
    except (OSError, ValueError, TypeError):
        pass
    if not (isinstance(raw, dict) and "helpers_max" in raw):
        try:                                                     # ONE number for side by side: the job queue's (config/job-queue.json)
            from . import job_queue
            cfg["helpers_max"] = int(job_queue.helpers_max())
        except Exception:  # noqa: BLE001 - no queue in this pack: the default stands
            pass
    for env_key, k in (("CRISSA_HELPERS_MAX", "helpers_max"), ("CRISSA_HELPER_SECONDS", "seconds_per_helper")):
        try:
            if str(e.get(env_key) or "").strip():
                cfg[k] = int(str(e.get(env_key)).strip())
        except ValueError:
            pass
    cfg["helpers_max"] = max(1, min(int(DEFAULTS["helpers_hard_max"]), int(cfg["helpers_max"])))
    return cfg


# ------------------------------------------------------------------ heat (Krew part U's rule, read without Krew)
def _cmd_out(exe: str, args: list[str]) -> str | None:
    if not shutil.which(exe):
        return None
    try:
        p = subprocess.run([exe, *args], capture_output=True, text=True, timeout=10, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None
    return p.stdout if p.returncode == 0 else None


def read_heat() -> dict:
    """{'cpu': Tctl, 'half': the hotter Tccd, 'card': the hottest card} for whatever could be read."""
    h: dict[str, float] = {}
    s = _cmd_out("sensors", [])
    if s:
        m = re.search(r"^Tctl:\s*\+?(-?[\d.]+)", s, re.M)
        if m:
            h["cpu"] = float(m.group(1))
        ccd = [float(x) for x in re.findall(r"^Tccd\d+:\s*\+?(-?[\d.]+)", s, re.M)]
        if ccd:
            h["half"] = max(ccd)
    n = _cmd_out("nvidia-smi", ["--query-gpu=temperature.gpu", "--format=csv,noheader"])
    if n:
        v = [float(x) for x in re.findall(r"^\s*(\d+(?:\.\d+)?)\s*$", n, re.M)]
        if v:
            h["card"] = max(v)
    return h


def heat_over(h: dict, limits: dict) -> str:
    """'' when under every line, else the plain reason."""
    names = {"cpu": "processor", "half": "processor half", "card": "card"}
    return ", ".join("%s %g C (line %g C)" % (names[k], h[k], limits[k]) for k in ("cpu", "half", "card")
                     if k in h and k in limits and h[k] >= limits[k])


# ------------------------------------------------------------------ her face first (the Priority gate)
def face_first_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(FACE_ENV, "hold")).strip().lower() not in ("off", "0", "false", "no")


def default_gate(cfg: dict):
    """The Priority gate, armed for helpers (whatever HOUSE_FACE_FIRST says for other callers); None = off or not loadable
    (a gate that cannot load never blocks work: the same fail-open rule as the gate's own state read)."""
    if not face_first_on():
        return None
    try:
        import sys
        lib = str(PACK_ROOT / "lib")
        if lib not in sys.path:
            sys.path.insert(0, lib)
        import face_first_gate as F
        return F.Gate(enabled=True, max_wait_s=float(cfg.get("face_first_max_wait_s") or 600))
    except Exception:  # noqa: BLE001
        return None


def _admit(gate, label: str, cap_s: float = 600.0, own_turn: bool = False) -> str:
    """'' when the chat may start; the gate's outcome is logged by the gate itself."""
    out = ""
    if gate is not None:
        try:
            a = gate.admit(lane="other", label=label)
            out = "" if a.outcome != "cap" else "cap"
        except Exception:  # noqa: BLE001 - fail open
            out = ""
    try:                                          # b30 F1: not between two lines of one reply, not while he is being heard
        from . import quiet_state
        if gate is not None and quiet_state.wait_quiet(label, max_wait_s=float(cap_s or 600), own_turn=bool(own_turn)) == "cap":
            out = "cap"
    except Exception:  # noqa: BLE001
        pass
    return out


# ------------------------------------------------------------------ the brain (loopback only)
SYSTEM = (
    "You are a careful reader helping an analyst. You see a BRIEF and the PLACES of ONE document (each place starts with its "
    "name in brackets, e.g. [page 3] or [Rent Roll!C7]). Find what the brief asks for in these places only. Never guess and never use outside knowledge. "
    "For every fact give: fact (one short line), figure (the number exactly as the document writes it, or \"\"), place "
    "(the name inside the brackets, e.g. \"page 3\" or \"Rent Roll!C7\", never the document's name), quote (the exact words of that place "
    "that contain the figure, at most 25 words). List the brief's items you could not find in not_found.%s "
    "Reply with ONE compact JSON object and nothing else (no code fence, no indentation, one fact per line): {\"facts\": [{\"fact\": \"...\", \"figure\": \"...\", \"place\": \"...\", "
    "\"quote\": \"...\"}], %s\"not_found\": [\"...\"]}.")
CALC_LINE = (" When the brief asks for a figure worked out from others (a ratio, a sum, a payment), do not work it out: "
             "list it in calcs as {\"label\": \"...\", \"action\": one of expr | cap_rate | mortgage | npv | irr | date_diff, "
             "\"args\": {...the calculator's own arguments, each figure taken from a fact above...}}.")


def brain_endpoint() -> tuple[str, str]:
    """(url, model) of THIS machine's brain, or raise: a helper never reads a document on a brain elsewhere."""
    from . import connect
    e = connect.endpoint("crissa")
    url = str(e.get("url") or "")
    host = re.match(r"https?://(\[[^\]]+\]|[^/:]+)", url)
    h = host.group(1).strip("[]") if host else ""
    if h not in ("127.0.0.1", "localhost", "::1"):
        raise RuntimeError("helpers read only on this machine's own brain")
    return url, str(e.get("model") or "default")


def ask_brain(messages: list[dict], *, timeout: float, max_tokens: int, response_format: dict | None = None) -> str:
    url, model = brain_endpoint()
    body = {"model": model, "messages": messages, "temperature": 0, "max_tokens": int(max_tokens),
            "chat_template_kwargs": {"enable_thinking": False}}
    if response_format is not None:
        body["response_format"] = response_format
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    from . import brain_signal                            # b30 12-18: the drawn head learns 'brain starting' first
    with brain_signal.working("helper"):
        with urllib.request.urlopen(req, timeout=max(5.0, float(timeout))) as r:
            j = json.loads(r.read().decode())
    _FINISH.value = str(((j.get("choices") or [{}])[0].get("finish_reason")) or "")[:30]
    return str(((j.get("choices") or [{}])[0].get("message") or {}).get("content") or "")


_CTX = {"t": 0.0, "v": None}


def brain_context_tokens(timeout: float = 2.0) -> int | None:
    """The serving brain's max_model_len, read once a minute by a loopback GET of its /v1/models (the address is the bridge's own brain address
    and brain_endpoint refuses any host but this computer). None when it cannot be read: the caller then keeps today's cap."""
    now = time.time()
    if now - _CTX["t"] < 60.0:
        return _CTX["v"]
    _CTX["t"] = now
    _CTX["v"] = None
    try:
        url, _model = brain_endpoint()
        base = re.sub(r"/chat/completions/?$", "", url.rstrip("/"))
        req = urllib.request.Request(base + "/models", headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            j = json.loads(r.read().decode())
        for m in (j.get("data") or []):
            n = int(m.get("max_model_len") or 0)
            if n > 0:
                _CTX["v"] = n
                break
    except Exception:  # noqa: BLE001 - an unreadable brain is no room, never a failed job
        _CTX["v"] = None
    return _CTX["v"]


# ------------------------------------------------------------------ one helper
def parts_of(units: list[dict], max_chars: int, max_parts: int) -> tuple[list[list[str]], bool]:
    """The places as '[place] text' lines (ONE document per helper: its name is said once, above them; the 12-16 live run with
    '[file | place]' had the brain cite the file name as the place), in parts of at most max_chars; (parts, cut)."""
    parts: list[list[str]] = [[]]
    used = 0
    for u in units:
        line = "[%s] %s" % (u["place"], re.sub(r"\s+", " ", str(u["text"])).strip())
        if len(line) > max_chars:
            line = line[:max_chars]
        if used + len(line) + 1 > max_chars and parts[-1]:
            if len(parts) >= max_parts:
                return parts, True
            parts.append([])
            used = 0
        parts[-1].append(line)
        used += len(line) + 1
    return [p for p in parts if p], False


def _json_obj(reply: str) -> dict | None:
    s = re.sub(r"<think>.*?</think>", "", str(reply or ""), flags=re.S)
    m = re.search(r"\{.*\}", s, re.S)
    if not m:
        return _salvage(s)
    try:
        o = json.loads(m.group(0))
    except ValueError:
        return _salvage(s)
    return o if isinstance(o, dict) else None


def _salvage(s: str) -> dict | None:
    """b30 F3 (his live run 12-16): an answer that hit the token limit ends in the middle of its last fact, so the whole JSON would not
    parse and the helper reported 'nothing it could prove' with 20 good facts in hand. Keep every COMPLETE fact object before the cut
    (code still checks each one against its page); the part is marked cut. CRISSA_HELPERS_SALVAGE=0 undoes."""
    if str(os.environ.get("CRISSA_HELPERS_SALVAGE", "1")).strip().lower() in ("0", "false", "no", "off"):
        return None
    m = re.search(r'"facts"\s*:\s*\[', s)
    if not m:
        return None
    dec, i, facts = json.JSONDecoder(), m.end(), []
    while True:
        j = re.compile(r"[\s,]*").match(s, i).end()
        if j >= len(s) or s[j] != "{":
            break
        try:
            obj, i = dec.raw_decode(s, j)
        except ValueError:
            break
        if isinstance(obj, dict):
            facts.append(obj)
    return {"facts": facts, "salvaged": True} if facts else None


_CELL = re.compile(r"^(?P<sheet>.+)!(?P<col>[A-Z]+)(?P<row>\d+)$")


def _words(s: str) -> list[str]:
    return re.findall(r"[a-z]+", str(s or "").lower().replace("_", " "))


def quote_in(quote: str, text: str) -> bool:
    """The quote is in the text: its words in the same order (spaces, underscores, punctuation, line breaks ignored) and
    every number it holds is a number of the text ($ , % K M read as review_call reads them; 268,000 is 268000).
    Nothing looser: a word or a number that is not there fails it."""
    from .review_call import _same, numbers
    qw, tw = _words(quote), _words(text)
    it = iter(tw)
    if qw and not all(w in it for w in qw):               # an in-order subsequence of the place's words
        return False
    tn = numbers(text)
    qn = numbers(quote)
    if not qw and not qn:
        return False
    return all(any(_same(v, d, tv, td) for tv, td, _r in tn) for v, d, _r in qn)


def _row_text(units: list[dict], u: dict) -> str:
    """A spreadsheet cell's whole row (label beside value), for a quote that spans the row; else the place's own text."""
    m = _CELL.match(u["place"])
    if not m:
        return u["text"]
    pre, row = m.group("sheet") + "!", m.group("row")
    same = []
    for x in units:
        mx = _CELL.match(x["place"]) if x["file"] == u["file"] and x["place"].startswith(pre) else None
        if mx and mx.group("row") == row:
            same.append(x["text"])
    return " ".join(same) or u["text"]


FIGURE_MAX = 60            # a figure of this many characters or fewer is a figure, as always
STATEMENT_MAX = 240        # a longer one is a STATEMENT: kept whole up to the quote's own limit


def statement_whole_on(env=None) -> bool:
    """(CRISSA_FACT_STATEMENT_WHOLE, default 1; 0 = as before: the figure is cut at 60 characters and only its first number is looked at)."""
    e = os.environ if env is None else env
    return str(e.get("CRISSA_FACT_STATEMENT_WHOLE", "1")).strip().lower() not in ("0", "false", "no", "off", "")


def _statement(raw: str) -> tuple[str, bool]:
    """(text kept, cut): a statement up to STATEMENT_MAX stays whole; a longer one is cut at the last whole word (a word is never split,
    so a number never is) and ends with ' [...]'."""
    raw = " ".join(raw.split())
    if len(raw) <= STATEMENT_MAX:
        return raw, False
    room = STATEMENT_MAX - len(" [...]")
    head = raw[:room]
    if raw[room] != " ":
        head = head.rsplit(" ", 1)[0] if " " in head else head
    return head.rstrip() + " [...]", True


EMPTY_ENV = "CRISSA_FACT_EMPTY_REFUSED"
EMPTY_WHY = "no figure and no statement: the fact line only names the field asked for"
REPLY_TEXT_MAX = 24000      # b31 S79: one reply's text kept in the job's own record (a reply is at most max_tokens long)
NOT_FOUND_ALL_MAX = 200     # a reader's whole not-found list, kept beside the twelve its page shows


def empty_mode(env=None) -> str:
    """(CRISSA_FACT_EMPTY_REFUSED, default 1; b31 12-24: a fact with no figure whose fact line only names a field the brief asked for
    carries nothing). 1 = it is refused (left out, counted in 'empty', and it does not spend the facts a part may bring back);
    'report' = counted and kept; 0 = as before. Returns 'on' | 'report' | 'off'."""
    e = os.environ if env is None else env
    v = str(e.get(EMPTY_ENV, "1")).strip().lower()
    if v in ("0", "false", "no", "off"):
        return "off"
    return "report" if v in ("report", "report-only", "warn") else "on"


def names_only(fact: str, asked) -> str:
    """The asked field's label that a fact line only repeats, else ''. `asked`: the labels the brief named, as code wrote them
    ('Indemnity: Finding'). A line repeats a label when it holds every word of it and at most ONE word more ('Finding for indemnity'):
    the name of a slot, not what a document says. A line that says more ('Indemnity finding: the Client alone indemnifies'), or that
    leaves a word of the label out ('Data-breach notification: not addressed in this document'), is a statement."""
    fw = _words(fact)
    if not fw:
        return ""
    fs = set(fw)
    for lab in asked or ():
        lw = set(_words(lab))
        if lw and lw <= fs and sum(1 for w in fw if w not in lw) <= 1:
            return str(lab)
    return ""


def carries_nothing(it: dict, asked) -> bool:
    """A fact with an empty figure whose fact line is only the name of a field asked for (the stored law run 12-23: 16 of a reader's 39
    facts, 'Finding for indemnity' = nothing, each with a quote of the clause that code then dropped)."""
    return isinstance(it, dict) and not str(it.get("figure") or "").strip() and bool(names_only(str(it.get("fact") or ""), asked))


QUOTE_ENV = "CRISSA_FILL_QUOTE"
WORDS_MAX = 400            # a fact's own exact words, as kept
PLACE_WORDS_MAX = 700      # a place (a clause's line) up to this long is carried whole; a longer one (a page) by the words quoted from it
PLACES_MAX = 60            # places carried per document
SAME_WORDS_WHY = "no figure, and the same words of the same place as a fact already kept"
READ_AS_ENV = "CRISSA_JOB_READ_AS"


READER_REPLY_ENV = "CRISSA_READER_REPLY_KEPT"
_FINISH = threading.local()          # b31 S79: the finish reason of this thread's last brain reply (a record; nothing is asked differently)


def reply_kept_mode(env=None) -> str:
    """(CRISSA_READER_REPLY_KEPT, code default 0; the kit ships 1.) b31 S79, record only; nothing the reader is asked changes.
    0 = nothing recorded (the base). 1 = SHAPE ONLY, in the job's own record per reader part: the finish reason, the reply's length,
    whether it parsed whole, the counts found / not found and `all_fields_not_found_beside_facts` (every template field listed as not
    found AND a fact returned). text = the shape plus the reply's own text in <job>.chain.json beside the facts (for a rehearsal or a
    diagnosis the User turns on; while Office holds a document open the text is a length mark; the file goes with the job's record
    at an Office close). Anything else reads as 0."""
    e = os.environ if env is None else env
    v = str(e.get(READER_REPLY_ENV, "0")).strip().lower()
    return "text" if v == "text" else ("1" if v in ("1", "true", "yes", "on") else "0")


def reply_kept_on(env=None) -> bool:
    return reply_kept_mode(env) != "0"


FACT_FIELD_ENV = "CRISSA_READER_FACT_FIELD"
FIELD_NONE = "none"


def fact_field_on(env=None) -> bool:
    """(CRISSA_READER_FACT_FIELD, code default 0; ships 0.) b31 S82. 0 = the reader is asked and read as the base. 1 = the reader answers by a
    closed schema: each fact carries `field`, an enum of this job's template labels + "none", and not_found is an array of the same enum
    (the labels are named once in the brief as a plain list, no longer in a sentence to copy). A label a kept fact is tagged with is dropped
    from not_found by its enum key, and the reader's record says so. Brain-facing: six rehearsals before any 1."""
    e = os.environ if env is None else env
    return str(e.get(FACT_FIELD_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def fact_field_system(system: str) -> str:
    """The shape example of the reader's system text with the `field` key first (no sentence is added)."""
    return system.replace('{\"facts\": [{\"fact\"', '{\"facts\": [{\"field\": \"...\", \"fact\"', 1)


def fact_field_labels(labels) -> list:
    """The enum's labels: each once, in the job's order, never empty and never a label spelled "none" in any case (that word is the enum's own)."""
    return [x for x in dict.fromkeys(str(x) for x in labels or ()) if x.strip() and x.strip().lower() != FIELD_NONE]


def fact_field_format(labels: list, calc_ok: bool) -> dict:
    """The closed schema of one reader answer: facts [{field, fact, figure, place, quote}] with field one of the labels or "none"; not_found
    an array of the labels; calcs when the reader may ask for the calculator. Each label once, in the job's order."""
    enum = fact_field_labels(labels)
    s = {"type": "string"}
    fact = {"type": "object", "properties": {"field": {"type": "string", "enum": enum + [FIELD_NONE]}, "fact": s, "figure": s, "place": s, "quote": s},
            "required": ["field", "fact", "figure", "place", "quote"], "additionalProperties": False}
    props = {"facts": {"type": "array", "items": fact}}
    req = ["facts"]
    if calc_ok:
        props["calcs"] = {"type": "array", "items": {"type": "object", "properties": {"label": s, "action": s, "args": {"type": "object"}},
                                                     "required": ["label", "action", "args"]}}
        req.append("calcs")
    props["not_found"] = {"type": "array", "items": {"type": "string", "enum": enum}}
    req.append("not_found")
    return {"type": "json_schema", "json_schema": {"name": "reader_facts_by_field", "strict": True,
                                                   "schema": {"type": "object", "properties": props, "required": req, "additionalProperties": False}}}


def quote_on(env=None) -> bool:
    """(CRISSA_FILL_QUOTE, code default 0 = as before; the kit ships 1. b31 12-24, the bar for a legal file: every finding carries its
    clause and the shortest decisive exact quote.) On, for a job whose template has table rows with printed cells (a checklist-shaped
    form; job_chain.quote_job): a reader's verified quote is kept as the document's own words (never dropped), the words of every place
    a fact cites go to the fill with the clause they stand under, a fact with no figure that only names a field is kept with its
    quoted words as its statement, and the fill is asked for clause + exact quote + meaning. Every other job is untouched."""
    e = os.environ if env is None else env
    return str(e.get(QUOTE_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def read_as_on(env=None) -> bool:
    """(CRISSA_JOB_READ_AS, default 1; 0 = as before.) A Word file with tracked changes, comments or footnotes is read by a job with
    every change accepted and without its notes; on, the reader counts them (the word reader's own count, CRISSA_DOCX_MARKS) and the
    filled file says so on its face."""
    e = os.environ if env is None else env
    return str(e.get(READ_AS_ENV, "1")).strip().lower() not in ("0", "false", "no", "off", "")


def read_as_of(path: Path) -> dict:
    """{'changes': n, 'comments': n, 'footnotes': n} for a Word file a job reads as accepted (only the counts above zero); {} for any
    other file, a clean one, or with the switch off."""
    if path.suffix.lower() != ".docx" or not read_as_on():
        return {}
    try:
        from . import local_docs
        if not local_docs.docx_marks_on():
            return {}
        _t, meta = local_docs.read_docx(path, list_only=True)
        mk = meta.get("marks") or {}
        out = {"changes": int(mk.get("insertions", 0)) + int(mk.get("deletions", 0)) + int(mk.get("moves", 0)),
               "comments": int(mk.get("comments", 0)), "footnotes": int(mk.get("footnotes", 0)) + int(mk.get("endnotes", 0))}
        return {k: v for k, v in out.items() if v}
    except Exception:  # noqa: BLE001
        return {}


REDLINE_CHANGE_MAX = 900     # one change's words as listed (a clause struck out whole up to this long); a longer one is cut and says so
REDLINE_MAX = 6000           # one file's block, in characters. MEASURED: the stored NDA fill asks were 15,259 to 16,284 characters; the block
                             # of the NDA's 22 changes and 2 comments is 4,176 (a quarter more); the cap of 6,000 is 37 % of the smallest
REDLINE_JOB_MAX = 9000       # every file's block together
_RL_WORD = {"inserted": "INSERTED", "deleted": "DELETED", "moved_out": "MOVED OUT (the words stood here and were moved elsewhere)",
            "moved_in": "MOVED IN (the words were moved here from elsewhere)"}


def _rl_cut(text: str) -> str:
    t = " ".join(str(text or "").split())
    return t if len(t) <= REDLINE_CHANGE_MAX else t[:REDLINE_CHANGE_MAX].rstrip() + " [cut: the change goes on]"


def redline_lines(name: str, rl: dict, limit: int = REDLINE_MAX, place: bool | None = None) -> tuple:
    """([lines], {'changes': n listed, 'changes_all': n, 'comments': n listed, 'comments_all': n}) for one Word file: a heading that says
    what the block is, then one line per tracked change in the document's order (the clause it sits in, what the file records, who and
    when, the words exactly), then one line per comment (who, when, the clause, the words it is attached to, its words). Facts only.
    Cut at `limit` at a line end, comments kept first, and the cut is said. ([], {}) for a file with neither.
    place (CRISSA_JOB_REDLINE_PLACE; None = read the switch): each line names the sub-item the change sits in and carries a few words of the
    accepted text before and after it, so a struck phrase is tied to its sub-item (b31 S2)."""
    if place is None:
        from . import local_docs
        place = local_docs.redline_place_on()
    ch = [c for c in (rl or {}).get("changes") or [] if isinstance(c, dict)]
    cm = [c for c in (rl or {}).get("comments") or [] if isinstance(c, dict)]
    if not ch and not cm:
        return [], {}
    head = ("TRACKED CHANGES IN %s (the file's own record. The text of this document elsewhere in this ask is read with every change "
            "accepted. One line a change, in the document's order: the clause it is in, what the file records, who and when, the words exactly):"
            % name)
    if place:
        head = head[:-2] + (", and where it sits: the clause's sub-item, then \"at:\" a few words of the accepted text each side, [here] its place):")
    clines = []
    for c in cm:
        on = (" on the words \"%s\"" % _rl_cut(c.get("on"))) if str(c.get("on") or "").strip() else ""
        clines.append("COMMENT %s%s, %s%s%s: \"%s\"" % (
            c.get("n"), (" at clause %s" % c["clause"]) if c.get("clause") else "", c.get("author") or "no author named",
            (" (%s)" % c["date"]) if c.get("date") else "", on, _rl_cut(c.get("text"))))
    keep_c, used = [], 0
    for ln in clines:
        if used + len(ln) + 1 > limit // 3:
            break
        keep_c.append(ln)
        used += len(ln) + 1
    lines = [head]
    used = len(head) + 1 + used
    n_ch = 0
    for c in ch:
        where = ("clause %s" % (c.get("place") if place and c.get("place") else c["clause"])) if c.get("clause") else (
            "the paragraph that starts \"%s\"" % c.get("at", ""))
        what = _RL_WORD.get(c.get("kind"), str(c.get("kind")).upper())
        if c.get("whole") and c.get("kind") == "deleted":
            what += " (the whole line is struck out; it is not in the accepted text)"
        elif c.get("whole") and c.get("kind") == "inserted":
            what += " (a whole new line)"
        if c.get("within"):
            what += " (inside a change recorded as: %s)" % c["within"]
        ln = "%s. [%s] %s, %s%s: \"%s\"" % (c.get("n"), where, what, c.get("author") or "no author named",
                                            (" (%s)" % c["date"]) if c.get("date") else "", _rl_cut(c.get("text")))
        if place and (c.get("before") or c.get("after")):
            b, a2 = str(c.get("before") or ""), str(c.get("after") or "")
            ln += " (at: \"%s[here]%s\")" % (("..." + b + " ") if b else "",
                                              ((" " if re.match(r"\w", a2) else "") + a2 + ("..." if re.search(r"\w", a2) else "")) if a2 else "")
        if used + len(ln) + 1 > limit:
            break
        lines.append(ln)
        used += len(ln) + 1
        n_ch += 1
    got = {"changes": n_ch, "changes_all": len(ch), "comments": len(keep_c), "comments_all": len(cm)}
    if n_ch < len(ch) or len(keep_c) < len(cm):
        lines.append("[cut: %d further changes and %d further comments of this file are not listed]" % (len(ch) - n_ch, len(cm) - len(keep_c)))
    return lines + keep_c, got


def redline_into(wt: str, d: dict) -> str:
    """The text of the fill's ask that carries the documents' words (wt, '' when none), with each Word file's list of tracked changes
    and comments after it (CRISSA_JOB_REDLINE = 1, set per file when the file was read; report keeps the list and shows none). The ask
    of a job whose files carry none is returned as it came, to the character."""
    blocks = []
    for doc in (d or {}).get("docs") or []:
        ra = doc.get("read_as") if isinstance(doc, dict) else None
        if isinstance(ra, dict) and ra.get("redline_shown") and ra.get("redline"):
            blocks.append(str(ra["redline"]))
    if not blocks:
        return wt
    out, used = [], 0
    for b in blocks:
        if used + len(b) + 2 > REDLINE_JOB_MAX:
            out.append("[cut: the tracked changes of a further file are not listed]")
            break
        out.append(b)
        used += len(b) + 2
    return (wt + "\n\n" if wt else "") + "\n\n".join(out)


def read_as_line(name: str, ra: dict) -> str:
    """'<file>: read as accepted; 22 tracked changes, 2 comments not shown.' ('' when there is nothing to say). A file whose changes were
    listed for the fill (CRISSA_JOB_REDLINE = 1) says so instead: '<file>: read as accepted; its 22 tracked changes and 2 comments were
    listed for the fill.'"""
    if not ra:
        return ""
    if ra.get("redline_shown") and isinstance(ra.get("listed"), dict) and ra["listed"]:
        g = ra["listed"]
        bits = []
        if g.get("changes_all"):
            bits.append("%d tracked change%s" % (g["changes_all"], "" if g["changes_all"] == 1 else "s"))
        if g.get("comments_all"):
            bits.append("%d comment%s" % (g["comments_all"], "" if g["comments_all"] == 1 else "s"))
        miss = (g.get("changes_all", 0) - g.get("changes", 0)) + (g.get("comments_all", 0) - g.get("comments", 0))
        tail = " (%d of them cut for length)" % miss if miss > 0 else ""
        rest = ra.get("footnotes")
        note = (" %d footnote%s not shown." % (rest, "" if rest == 1 else "s")) if rest else ""
        return "%s: read as accepted; its %s were listed for the fill%s.%s" % (name, " and ".join(bits), tail, note)
    n = int(ra.get("changes") or 0)
    bits = []
    if n:
        bits.append("%d tracked change%s" % (n, "" if n == 1 else "s"))
    for k, w in (("comments", "comment"), ("footnotes", "footnote")):
        if ra.get(k):
            bits.append("%d %s%s" % (ra[k], w, "" if ra[k] == 1 else "s"))
    head = "read as accepted; " if n else "read without its notes; "
    return "%s: %s%s not shown." % (name, head, ", ".join(bits))


def place_words(facts: list, units: list[dict]) -> list:
    """[{place, clause, text}] for the places the kept facts cite, in the document's order: the place's own text when it is one
    clause's line (up to PLACE_WORDS_MAX), else the exact words each fact quoted from it. A spreadsheet cell is left out (its figure
    is the fact), and so is a place of fewer than four words."""
    from .review_call import clause_of_places, quote_toks
    cl = clause_of_places(units)
    order = {(u["file"], u["place"]): i for i, u in enumerate(units)}
    by_place = {(u["file"], u["place"]): u for u in units}
    out, seen = [], set()
    for f in sorted(facts, key=lambda f: order.get((f.get("file"), f.get("place")), 10 ** 9)):
        key = (f.get("file"), f.get("place"))
        u = by_place.get(key)
        if u is None or _CELL.match(str(u["place"])):
            continue
        whole = " ".join(str(u["text"]).split())
        text = whole if len(whole) <= PLACE_WORDS_MAX else str(f.get("words") or "")
        if not text or (key, text.lower()) in seen or len(quote_toks(text)) < 4:
            continue
        seen.add((key, text.lower()))
        out.append({"place": u["place"], "clause": cl.get(key, ""), "text": text[:PLACE_WORDS_MAX]})
        if len(out) >= PLACES_MAX:
            break
    return out


CLAUSES_MAX = 150          # numbered lines carried per document (b31 law-repair)


def clause_lines(units: list[dict]) -> list:
    """[{label, text}] for the documents' own numbered lines, in order (review_call.clause_spans: a numbered line with the lines under it up
    to the next number; the lines above the first number and a spreadsheet's cells are left out). Each text is cut at PLACE_WORDS_MAX.
    The fill's repair shows a clause line the row cites; the source check knows a clause number is a line of a document read."""
    from .review_call import clause_spans
    out: list = []
    for sps in clause_spans(units).values():
        for sp in sps:
            if sp.get("label") and len(out) < CLAUSES_MAX:
                out.append({"label": sp["label"], "text": " ".join(str(sp["text"]).split())[:PLACE_WORDS_MAX]})
    return out


TABLES_ENV = "CRISSA_FILL_TABLES"
TABLE_ROWS_MAX = 40          # data rows carried per document (b31 reader-table); a longer table is cut and says so
TABLE_ROW_CHARS = 300
TABLE_CHARS = 3000           # characters of table rows carried per document
_TABLE_DASH = re.compile(r"^[\s|:\-]+$")


def tables_mode(env=None) -> str:
    """(CRISSA_FILL_TABLES, code default 0; b31 12-24 reader-table.) For a job that kept the documents' own words: 1 = the rows of every
    table of a Word or text document are carried by code among the document's own words, with the numbered line the table stands under,
    whatever the reader chose to keep (the reader answers for the lines it judges; a replacing table it skipped was never shown to the
    fill); report = the same is worked out and counted in the job file (tables), nothing is shown; 0 = the words of before, to the
    character. Returns '1' | 'report' | '0'."""
    e = os.environ if env is None else env
    v = str(e.get(TABLES_ENV, "0")).strip().lower()
    if v in ("1", "true", "yes", "on"):
        return "1"
    return "report" if v == "report" else "0"


def _row_line(u: dict) -> str:
    """The text of a one-line place that is a table row ('| a | b |'), else ''. A page (several lines) and a spreadsheet cell are never one."""
    t = str(u.get("text") or "").strip()
    if not (str(u.get("place") or "").startswith("line ") and "\n" not in t and t.startswith("|") and t.endswith("|") and t.count("|") >= 3):
        return ""
    return t


def table_words(units: list[dict], have: list) -> dict:
    """The rows of the tables of one document that the kept words lack: {'words': [{place, clause, text}], 'rows', 'chars', 'cut', 'added' (characters the words block grows by)}.
    A table = two or more one-line places in a row that each read '| ... |' (a Word table as the reader gives it; the dashes row is not
    carried). For every table with a data row not among `have` (the places already carried), its header row, each missing row and the
    line the table stands under (the place just above it, when that is one line and not itself a row) are returned, in the document's
    order. A table whose data rows are all carried is left alone. By position and shape only: no word decides. At most TABLE_ROWS_MAX
    data rows and TABLE_CHARS characters of rows in all; past that the table is cut ('cut': True)."""
    from .review_call import clause_of_places
    cl = clause_of_places(units)
    held = {str(w.get("place")) for w in have if isinstance(w, dict)}
    out: list = []
    rows = chars = 0
    cut = False
    i, n = 0, len(units)
    while i < n:
        if not _row_line(units[i]):
            i += 1
            continue
        j = i
        while j < n and _row_line(units[j]) and units[j].get("file") == units[i].get("file"):
            j += 1
        run = [u for u in units[i:j] if not _TABLE_DASH.match(_row_line(u))]
        if len(run) >= 2:
            head, data = run[0], run[1:]
            miss = [u for u in data if str(u["place"]) not in held]
            if miss:
                lead = units[i - 1] if i > 0 and units[i - 1].get("file") == units[i].get("file") and not _row_line(units[i - 1]) else None
                want = ([lead] if lead is not None and str(lead.get("text") or "").strip() and "\n" not in str(lead["text"]).strip()
                        and str(lead["place"]) not in held else []) + [head] + miss
                for u in want:
                    is_data = any(u is m for m in miss)
                    t = " ".join(str(u["text"]).split())[:PLACE_WORDS_MAX if u is lead else TABLE_ROW_CHARS]
                    if is_data and (rows >= TABLE_ROWS_MAX or chars + len(t) > TABLE_CHARS):
                        cut = True
                        break
                    if is_data:
                        rows += 1
                        chars += len(t)
                    out.append({"place": u["place"], "clause": cl.get((u["file"], u["place"]), ""), "text": t, "file": u["file"]})
        i = j
    words = [{k: v for k, v in w.items() if k != "file"} for w in out]
    return {"words": words, "rows": rows, "chars": chars, "cut": cut, "added": sum(len(w["text"]) + 40 for w in words)}


def merge_words(have: list, extra: list, units: list[dict]) -> list:
    """`have` and `extra` (words entries) in the document's own order, a place once (the entry already in `have` stands)."""
    order = {str(u["place"]): k for k, u in enumerate(units)}
    seen: set = set()
    out: list = []
    for w in sorted(list(have) + list(extra), key=lambda w: order.get(str(w.get("place")), 10 ** 9)):
        if str(w.get("place")) in seen:
            continue
        seen.add(str(w.get("place")))
        out.append(w)
    return out


HEAD_LINES_MAX = 8         # a document's own opening lines carried (b31 doc-governs)
HEAD_LINE_CHARS = 240
HEAD_CHARS = 900


def document_head(units: list[dict]) -> list:
    """The lines a document writes before its first numbered line (its title, its parties and date, its recitals), verbatim, in order:
    at most HEAD_LINES_MAX lines, each cut at HEAD_LINE_CHARS, HEAD_CHARS in all. [] for a spreadsheet or a document that opens with a
    numbered line. Found by position (review_call.clause_spans: the lines above the first number); no word decides anything."""
    from .review_call import clause_spans
    out: list = []
    used = 0
    for sps in clause_spans(units).values():
        for sp in sps:
            if sp.get("label"):
                return out
            for ln in str(sp.get("text") or "").splitlines():
                ln = " ".join(ln.split())[:HEAD_LINE_CHARS]
                if not ln:
                    continue
                if len(out) >= HEAD_LINES_MAX or used + len(ln) > HEAD_CHARS:
                    return out
                out.append(ln)
                used += len(ln)
    return out


# ------------------------------------------------------------------ the WHOLE clause a checklist row points to (b31 clause-whole, S1)
CLAUSE_WHOLE_ENV = "CRISSA_FILL_CLAUSE_WHOLE"
WHOLE_ROW_CHARS = 3500       # characters of clause lines shown for one checklist row (measured over the three invented matters: see the result page)
WHOLE_ASK_CHARS = 12000      # characters of clause lines shown for the whole ask (measured: 10.2 thousand Harborview, 9.3 lease, 5.0 NDA; the fill ask of those matters is 15 to 16 thousand without them)
WHOLE_NAMED_MAX = 8          # clauses a block names that are followed one hop, at most, for one row
WHOLE_CHILD_MAX = 12         # sub-clauses of one named clause or schedule, at most
WHOLE_USES_MAX = 12          # clauses that use one defined term, at most (document order)
WHOLE_CHANGERS_MAX = 3       # b31 in-force-shown: later clauses shown ahead of one pointed clause, at most
_WH_KW = r"(?:clauses?|sections?|articles?|paragraphs?|schedules?|annex(?:es)?|appendix|appendices)"
_WH_LABEL = r"(?:[A-Za-z]\.)?\d+(?:\.\d+)*"
_WH_REF = re.compile(r"(?i)\b(%s)\s+(%s|(?-i:[A-Z])\b)" % (_WH_KW, _WH_LABEL))
_WH_MORE = re.compile(r"(?i)\s*(?:,|;|&|\band\b|\bor\b|\bto\b)\s*(?:(%s)\s+)?(%s|(?-i:[A-Z])\b)" % (_WH_KW, _WH_LABEL))
_WH_DEF = re.compile(r"^\s*(?:(?:[A-Za-z]\.)?\d+(?:\.\d+)*[.)]?\s+)?[\"\u201c]([A-Z][A-Za-z0-9 \-']{1,50}?)[\"\u201d]")
_WH_CAPS = re.compile(r"\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*")


def clause_whole_on(env=None) -> bool:
    """(CRISSA_FILL_CLAUSE_WHOLE, code default 0.) For a checklist-shaped form the fill is shown, besides the facts and the places' own
    words, the WHOLE numbered clause each row points to, the clauses and schedules that clause names by number, and the document's own
    definition of a capitalised term the row's printed standard uses. 1 = shown; 0 = the ask of before, to the character."""
    e = os.environ if env is None else env
    return str(e.get(CLAUSE_WHOLE_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def _wh_norm(s) -> str:
    return " " + re.sub(r"[^a-z0-9]+", " ", str(s or "").lower()).strip() + " "


def _wh_sing(w: str) -> str:
    return w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w


def refs_in(text: str) -> list:
    """The clause numbers a text names after a word that introduces one ('Clause 6.2 and Schedule B' -> ['6.2', 'b'];
    'Clauses 3.2, 3.3' -> ['3.2', '3.3']). By position and shape: the introducing word, then a number (or, after a schedule-like word,
    one capital letter), then further numbers across a comma, 'and', 'or', 'to'. A figure with no such word before it names nothing."""
    out: list = []
    s = str(text or "")
    pos = 0
    while True:
        m = _WH_REF.search(s, pos)
        if not m:
            break
        kw, lab = m.group(1).lower(), m.group(2)
        pos = m.end()
        if (m.start() == 0 or s[m.start() - 1] == "\n") and kw.startswith(("schedule", "annex", "appendi")) and (m.group(1).isupper() or re.match(r"\s*[-\u2013\u2014:]", s[pos:pos + 3])):
            continue                                                  # a schedule heading that opens its line names nothing
        while True:
            if lab.isalpha() and not kw.startswith(("schedule", "annex", "appendi")):
                pass
            elif lab.lower().strip(".") not in out:
                out.append(lab.lower().strip("."))
            n = _WH_MORE.match(s, pos)
            if not n:
                break
            kw = (n.group(1) or kw).lower()
            lab = n.group(2)
            pos = n.end()
    return out


def _wh_spans(units: list[dict]) -> dict:
    """{file: [span]} for the documents that number their clauses (at least three numbered lines whose number has a point in it)."""
    from .review_call import clause_spans
    out = {}
    for f, sps in clause_spans(units).items():
        if sum(1 for sp in sps if sp.get("label") and "." in sp["label"]) >= 3:
            out[f] = sps
    return out


def _wh_block(sps: list, label: str) -> list:
    """The spans of one clause as a document writes it: the numbered line itself and every sub-clause of it, in the document's order
    ('9' = 9, 9.1, 9.2 ...). A bare letter ('a', from 'Schedule A') = every numbered line that begins 'a.'."""
    label = str(label or "").lower().strip(".")
    if not label:
        return []
    pre = label + "."
    return [sp for sp in sps if sp.get("label") and (sp["label"] == label or sp["label"].startswith(pre))]


def _wh_cells(units: list[dict]) -> list:
    """[(file, row key, [cell text])] for the rows of the spreadsheets and of the '| a | b |' tables among the documents read."""
    rows: dict = {}
    out: list = []
    for u in units:
        if u.get("form"):
            continue
        place = str(u.get("place") or "")
        m = re.match(r"^(.+)!([A-Z]+)(\d+)$", place)
        if m:
            rows.setdefault((u["file"], m.group(1), int(m.group(3))), []).append((len(m.group(2)), m.group(2), str(u.get("text") or "")))
            continue
        t = str(u.get("text") or "").strip()
        if "\n" not in t and t.startswith("|") and t.endswith("|") and t.count("|") >= 3:
            out.append((u["file"], place, [c.strip() for c in t.strip("|").split("|")]))
    for key, cs in rows.items():
        out.append((key[0], "%s!%d" % (key[1], key[2]), [t for _l, _c, t in sorted(cs)]))
    return out


def _wh_defs(sps: list) -> dict:
    """{normalised defined term: (label of its span, the line)} for a document's definition lines: a line that begins (after its number)
    with a capitalised term between quotation marks."""
    out: dict = {}
    for sp in sps:
        for ln in str(sp.get("text") or "").splitlines():
            m = _WH_DEF.match(ln)
            if m:
                k = " ".join(_wh_sing(w) for w in _wh_norm(m.group(1)).split())
                out.setdefault(k, (sp.get("label") or "", " ".join(ln.split())))
    return out


def later_effect_cands(ctx: tuple, files: list) -> list:
    """The units the brain judges (b31 S35): every numbered clause of a tied later document that names ANY clause of an earlier one.
    ctx = in_force_shown.context(units); files = the earlier documents in the order given. (b31 S44: one function for the block and the early ask.)"""
    from . import in_force_shown as ifs
    from . import later_effect as _le
    _all_spans, _dates, _heads = ctx
    _labs = {f: list(dict.fromkeys(str(sp["label"]) for sp in (_all_spans.get(f) or []) if sp.get("label"))) for f in files}
    return _le.candidates(ctx, [
        (f, lab, ch) for f in files for lab in _labs[f]
        for ch in ifs.changers(_all_spans, _dates, _heads, f, lab, files, raw=True)])


def clause_whole(rows: list, units: list[dict], facts: list, order: list | None = None, *,
                 row_chars: int = WHOLE_ROW_CHARS, ask_chars: int = WHOLE_ASK_CHARS, in_force: bool = False, judge=None) -> dict:
    """For each checklist row, the clauses CODE puts before the fill. rows = review_call.template_rows (title, printed); units = the
    documents' places (never the form); facts = [(file name, fact dict)] as the readers kept them; order = the document file names, the
    one that governs first (else the order of the units).
    Per row, in three tiers (all pointed clauses of all rows first, then the clauses those name, then definitions; when a cap bites the
    later tier and the later row go first, and what was dropped is listed):
      1 POINTED: each clause the row points to, whole (the line and every sub-clause): the clause numbers written in the checklist's own
        row of a spreadsheet or table among the documents read (the row whose cell is the row's title, other cells read for 'clause 4',
        a schedule letter ...), and the clause of each fact whose words name the row's title.
      2 NAMED: one hop: each clause or schedule that a shown clause names by number, in the same document.
      3 DEFINITION: the document's own definition line of a capitalised term the row's printed text uses.
    A clause is shown whole or its lines past the cap are dropped and listed; a document that does not number its clauses has none.
    Returns {rows: [{title, blocks: [{file, label, kind, by, text}], dropped: [{file, label, kind}], pointed: [..]}], shown: {file: [labels]}, chars, cut}.
    NO word of a matter decides anything: only the checklist's numbers, the fact's clause and the document's own numbered lines.
    in_force (b31 in-force-shown, CRISSA_FILL_IN_FORCE_SHOWN): a pointed clause that a LATER document's numbered clause names (in_force_shown.changers:
    the same reading the in-force check makes) is shown AFTER the later document's clause, each block carrying a bracket of facts (note); the
    later clause is a block of kind 'changer'. False = the answer of before, to the character.
    judge (b31 S33, CRISSA_FILL_LATER_EFFECT; only with in_force): a callable given the pairs the later documents name (later_effect.candidates) and
    returning the judged pairs (later_effect.judged_map) or None; the pairs stage then reads only the pairs the one predicate admits."""
    spans = _wh_spans(units)
    if not rows or not spans:
        return {"rows": [], "shown": {}, "chars": 0, "cut": False}
    files = [f for f in (order or []) if f in spans] + [f for f in spans if f not in (order or [])]
    cells = _wh_cells(units)
    defs = {f: _wh_defs(spans[f]) for f in files}
    plan: list = []
    for r in rows:
        title = str(r.get("title") or "")
        tn = _wh_norm(title)
        point: list = []
        if len(tn.strip()) >= 3:
            for f, _pl, cs in cells:
                if any(_wh_norm(c) == tn for c in cs):
                    for c in cs:
                        if _wh_norm(c) != tn:
                            point += [x for x in refs_in(c) if x not in point]
            for f, fact in facts:
                if tn in _wh_norm(fact.get("fact")):
                    for x in ([str(fact["clause"]).lower()] if fact.get("clause") else []) + refs_in(fact.get("figure")):
                        if x not in point:
                            point.append(x)
        terms = []
        for t in r.get("printed") or []:
            if _wh_norm(t) == tn:                                      # the row's name is not its standard
                continue
            for m in _WH_CAPS.finditer(str(t)):
                k = " ".join(_wh_sing(w) for w in _wh_norm(m.group(0)).split())
                if k and k not in terms:
                    terms.append(k)
        plan.append({"title": title, "point": point, "terms": terms})
    got = {"rows": [], "shown": {}, "chars": 0, "cut": False}
    for p in plan:
        got["rows"].append({"title": p["title"], "pointed": list(p["point"]), "blocks": [], "see": [], "dropped": [], "_chars": 0})
    taken: set = set()

    def add(i: int, f: str, sp: dict, kind: str, by: str, text: str | None = None, place: str | None = None, note: str = "") -> bool:
        key = (f, sp.get("label"), place or sp.get("place"))
        row = got["rows"][i]
        t = text if text is not None else str(sp.get("text") or "")
        if key in taken:                                   # shown for an earlier row: this row is pointed to it
            if (f, sp.get("label") or "") not in [(x["file"], x["label"]) for x in row["see"]] and kind != "definition":
                row["see"].append({"file": f, "label": sp.get("label") or ""})
            return True
        if row["_chars"] + len(t) > row_chars or got["chars"] + len(t) > ask_chars:
            row["dropped"].append({"file": f, "label": sp.get("label") or "", "kind": kind})
            got["cut"] = True
            return False
        taken.add(key)
        row["blocks"].append(dict({"file": f, "label": sp.get("label") or "", "kind": kind, "by": by, "text": t}, **({"note": note} if note else {})))
        row["_chars"] += len(t)
        got["chars"] += len(t)
        got["shown"].setdefault(f, [])
        if sp.get("label") and (text is None or text == sp.get("text")) and sp["label"] not in got["shown"][f]:
            got["shown"][f].append(sp["label"])
        return True

    pointed: list = [[] for _ in plan]
    if in_force:
        from . import in_force_shown as ifs
        _all_spans, _dates, _heads = ifs.context(units)
    for i, p in enumerate(plan):                                       # tier 1: pointed
        for lab in p["point"]:
            for f in files:
                blk = _wh_block(spans[f], lab)
                for sp in blk:
                    if add(i, f, sp, "clause", lab):
                        pointed[i].append((f, sp))
    for i, p in enumerate(plan):                                       # tier 2: one hop, in the same document
        hop: list = []
        for f, sp in pointed[i]:
            for lab in refs_in(sp.get("text")):
                for sp2 in _wh_block(spans[f], lab)[:WHOLE_CHILD_MAX]:
                    if (f, sp2.get("label")) not in [(h[0], h[1].get("label")) for h in hop]:
                        hop.append((f, sp2, sp.get("label") or ""))
        for f, sp2, by in hop[:WHOLE_NAMED_MAX * WHOLE_CHILD_MAX]:
            add(i, f, sp2, "named", by)
    for i, p in enumerate(plan):                                       # tier 3: the document's own definition of a term the standard uses
        for k in p["terms"]:
            for f in files:
                hit = defs[f].get(k)
                if hit:
                    sp = next((s for s in spans[f] if s.get("label") == hit[0] and hit[1] in " ".join(str(s["text"]).split())), None)
                    if sp is not None:
                        add(i, f, sp, "definition", k, text=hit[1], place="def:" + k)
    for i, p in enumerate(plan):                                       # tier 4: the clauses of that document that use the defined term
        for k in p["terms"]:
            for f in files:
                if k not in defs[f]:
                    continue
                n = 0
                for sp in spans[f]:
                    if sp.get("label") and sp["label"] != defs[f][k][0] and (" " + k + " ") in (" " + " ".join(_wh_sing(w) for w in _wh_norm(sp["text"]).split()) + " ") and n < WHOLE_USES_MAX:
                        n += 1
                        add(i, f, sp, "uses", k)
    _le_scope = None
    if in_force and judge is not None:                                 # b31 S33: the brain's one reading of what each later clause does, before the pairs are chosen
        from . import later_effect as _le
        _cands = later_effect_cands((_all_spans, _dates, _heads), files)        # b31 S35: EVERY numbered clause of a tied later document that names ANY clause of an earlier one
        _le_scope = _le.scope(judge(_cands) if (_cands or _le.subject_mode() == "1") else None, getattr(judge, "unjudged", None))      # b31 12-28: at subject-pairs 1 a chain with no number-naming unit still has its subject pairs
    if in_force:                                                       # b31 S27: the pairs last, whole, from the front; what no longer fits is dropped from the END
        with (_le_scope if _le_scope is not None else contextlib.nullcontext()):
            for i, p in enumerate(plan):                                   # and counted, so no clause the plain block shows is lost to a pair and none is cut
                row = got["rows"][i]
                for lab in p["point"]:
                    for f in files:
                        blk = _wh_block(spans[f], lab)
                        chs = ifs.paired((_all_spans, _dates, _heads), f, lab, files) if blk else []
                        shown_chs: list = []
                        at = next((k for k, b in enumerate(row["blocks"]) if b["file"] == f and b["label"] == lab and b["kind"] == "clause"), len(row["blocks"]))
                        for ch in chs:
                            sps = _wh_block(_all_spans.get(ch["later"]) or [], ch["clause"])
                            need = sum(len(str(sp2.get("text") or "")) for sp2 in sps if (ch["later"], sp2.get("label"), sp2.get("place")) not in taken)
                            if not sps or row["_chars"] + need > row_chars or got["chars"] + need > ask_chars:
                                row["dropped"].append({"file": ch["later"], "label": ch["clause"], "kind": "changer"})
                                got["cut"] = True
                                continue
                            n0 = len(row["blocks"])
                            for sp2 in sps:
                                add(i, ch["later"], sp2, "changer", lab, note=ifs.note_later(lab, f, ch, _dates) if sp2.get("label") == ch["clause"] else "")
                            new = row["blocks"][n0:]
                            del row["blocks"][n0:]
                            row["blocks"][at:at] = new
                            at += len(new)
                            shown_chs.append(ch)
                        if shown_chs and at <= len(row["blocks"]) and row["blocks"][at:at + 1] and row["blocks"][at]["label"] == lab and row["blocks"][at]["file"] == f:
                            row["blocks"][at]["note"] = ifs.note_earlier(lab, shown_chs, _dates)
    for r in got["rows"]:
        r.pop("_chars", None)
    return got


def shown_clause_labels(units: list[dict], words: dict, whole: dict | None = None) -> dict:
    """{file: [numbered-line labels]}: the clause lines whose every line stands, word for word, among what the fill was shown: the
    places' own words (words = {file: [entry]}) and the whole clauses carried by code (`whole`, clause_whole's answer). The record
    keeps it, so the checker can tell a clause that was NOT shown from one the fill read and judged silent."""
    out: dict = {}
    norm = lambda t: " ".join(str(t or "").split())  # noqa: E731
    for f, sps in _wh_spans(units).items():
        shown = [norm(w.get("text")) for w in (words.get(f) or []) if isinstance(w, dict)]
        for r in (whole or {}).get("rows") or []:
            shown += [norm(b.get("text")) for b in r.get("blocks") or [] if b.get("file") == f]
        labs = []
        for sp in sps:
            if not sp.get("label"):
                continue
            lines = [norm(x) for x in str(sp.get("text") or "").splitlines() if x.strip()]
            if lines and all(any(ln in s for s in shown) for ln in lines):
                labs.append(sp["label"])
        out[f] = labs
    return out


def verify_fact(it: dict, units: list[dict]) -> tuple[dict | None, str]:
    """(fact with its cite, '') when CODE finds it; (None, why) otherwise.
    The figure must be a number of the cited place (a spreadsheet: the cited CELL); the quote must be in that place (a
    spreadsheet: in the cell's row). A place the helper named wrongly (a file name, a page that is not there) is looked up
    by code: the first place that holds both the quote and the figure becomes the cite (placed_by_code).
    12-23 (CRISSA_FACT_STATEMENT_WHOLE): a figure of more than 60 characters is a STATEMENT and is kept whole (never cut inside a word or a
    number: the firm's insurance standard was cut inside '$2,000,000' and the fact vanished); every number of a statement, and every
    further number of a figure, must be a number of the place or of its row."""
    from .review_call import _norm, _same, numbers
    whole = statement_whole_on()
    fact = str(it.get("fact") or "").strip()[:200]
    raw_fig = str(it.get("figure") or "").strip()
    cut = False
    if whole and len(raw_fig) > FIGURE_MAX:
        fig, cut = _statement(raw_fig)
    else:
        fig = raw_fig[:FIGURE_MAX]
    statement = whole and len(raw_fig) > FIGURE_MAX
    place = str(it.get("place") or "").strip()
    quote = str(it.get("quote") or "").strip()
    if not fact or not quote:
        return None, "no quote"
    fv = numbers(fig) if fig else []
    if fig and not fv and _norm(fig) not in _norm(quote) and not statement:
        return None, "the figure %s is not in the quoted words" % fig[:20]
    body = fig[:-len(" [...]")] if cut else fig
    misses: list[str] = []

    def holds(u: dict) -> bool:
        if fv and not statement and not any(_same(fv[0][0], fv[0][1], v, d) for v, d, _r in numbers(u["text"])):
            return False
        if not (quote_in(quote, u["text"]) or quote_in(quote, _row_text(units, u))):
            return False
        if whole and fv and (statement or len(fv) > 1):
            have = numbers(u["text"]) + numbers(_row_text(units, u))
            for v, d, r in (fv if statement else fv[1:]):
                if not any(_same(v, d, hv, hd) for hv, hd, _x in have):
                    if not misses:
                        misses.append("the number %s of the figure is not at %s" % (r, str(u["place"])[:30]))
                    return False
        if statement and not (quote_in(body, u["text"]) or quote_in(body, _row_text(units, u))):
            return False                                    # a statement's own words must be the place's words, in order
        return True

    at = [u for u in units if _norm(u["place"]) == _norm(place)]
    hit = next((u for u in at if holds(u)), None)
    by_code = False
    if hit is None:
        hit = next((u for u in units if holds(u)), None)
        by_code = hit is not None
        if hit is None:
            if misses:
                return None, misses[0]
            return None, ("the quoted words are not at %s" % place[:30]) if at else (
                "the place %r is not in the document, and the quote is in no place of it" % place[:30])
    f = {"fact": fact, "figure": fig, "file": hit["file"], "place": hit["place"], "quote": quote[:240]}
    if quote_on():                                         # the document's OWN words for the quote, when it stands there word for word
        from .review_call import exact_run
        w = exact_run(quote, hit["text"])
        if w:
            f["words"] = w[:WORDS_MAX]
    if statement:
        f["kind"] = "statement"
        if cut:
            f["cut"] = True
    if by_code:
        f["placed_by_code"] = True
    return f, ""


def calc_guard_mode(env=None) -> str:
    """CRISSA_HELPER_CALC_GUARD: 'report' (default: a helper's calculation runs as before and an input in no fact writes ONE log row) |
    '1' (such a calculation is not run, with the chain's own refusal words) | '0' (off)."""
    e = os.environ if env is None else env
    v = str(e.get("CRISSA_HELPER_CALC_GUARD", "report")).strip().lower()
    if v in ("0", "false", "no", "off"):
        return "off"
    return "on" if v in ("1", "true", "yes", "on") else "report"


def _log_guard_row(row: dict) -> None:
    """One row in logs/helper-calc-guard.jsonl. With a document open in Office the row keeps its shape (counts), never the figures."""
    try:
        from . import file_skill_call
        from .home import HOME
        if file_skill_call.office():
            row = {"event": row.get("event"), "ts": row.get("ts"), "without_source": len(row.get("without_source") or []), "would": row.get("would")}
        p = Path(HOME) / "logs" / "helper-calc-guard.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
    except Exception:  # noqa: BLE001
        pass


def _run_calc(c: dict, facts: list | None = None, calcs_so_far: list | None = None, note: bool = True) -> dict | None:
    """One calculation, gated and noted for the judge. facts (the helper's road only; the chain guards its own sums before it comes here):
    the helper's checked facts, so that an input in none of them meets the chain's guard (job_chain._inputs_without_source)."""
    from . import calculate_call
    if not isinstance(c, dict):
        return None
    action = str(c.get("action") or "").strip()
    args = c.get("args") if isinstance(c.get("args"), dict) else {}
    if action not in calculate_call.sums_actions():
        return {"label": str(c.get("label") or "")[:80], "result": "not run: unknown action %r" % action[:20]}
    a = dict(args, action=action)
    if action in calculate_call.LIMIT_ACTIONS and not a.get("label"):
        a["label"] = str(c.get("label") or "")[:80]               # b31 limit-sum: the result names the checklist row the sum was made for
    if facts is not None and calc_guard_mode() != "off":
        try:
            from . import job_chain
            bad_in = job_chain._inputs_without_source(c, {"docs": [{"facts": list(facts), "calcs": list(calcs_so_far or [])}]})
        except Exception:  # noqa: BLE001
            bad_in = []
        if bad_in:
            _log_guard_row({"event": "helper_calc_guard", "ts": round(time.time(), 1), "expr": str(args.get("expression") or action)[:120],
                            "without_source": list(bad_in), "would": "not run"})
            if calc_guard_mode() == "on":
                return {"label": str(c.get("label") or action)[:80], "args": a,
                        "result": "not run: the figure %s is in no fact and no SUM" % ", ".join(bad_in[:3])}
    try:
        from . import tool_gate_call                          # the same Office gate as her own calls (one road, two callers)
        with tool_gate_call.job_road():
            stop = tool_gate_call.decide_call(calculate_call.NAME, a, "user")
            if stop is None:                                  # b31 one road: the calculator itself runs on the job's road too (its own checks ran before)
                res = str(calculate_call.run(calculate_call.NAME, a))[:600]
    except Exception:  # noqa: BLE001
        stop = "NOT DONE: the permission check could not be loaded"
    if stop is not None:
        return {"label": str(c.get("label") or action)[:80], "args": a, "result": "not run: %s" % str(stop)[:200]}
    if note and not res.startswith(("calculate works only", "calculate stopped", "calculate:")):      # b31 S66: note=False = a caller that keeps the calculation itself
        try:
            from . import review_ledger
            review_ledger.note_calc(a, res, label=str(c.get("label") or ""), row=str(c.get("_row") or ""))   # the judge re-runs it and traces its inputs
        except Exception:  # noqa: BLE001
            pass
    return {"label": str(c.get("label") or action)[:80], "args": a, "result": res}


def _norm_label(s) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(s or "").lower()).strip()


def _field_hits(asked: list, lines: list) -> int:
    """How many of the asked field labels a not-found list names: a line that is the label or starts with it (the match job_chain.readers_of makes)."""
    ls = [_norm_label(x) for x in lines]
    n = 0
    for a in asked:
        L = _norm_label(a)
        if L and any(x == L or x.startswith(L + " ") for x in ls):
            n += 1
    return n


def _note_reply(out: dict, reply: str, o, i: int, total: int, asked: list, finish: str, keep_text: bool = False) -> None:
    """b31 S79: one reader part's record: shape always; the reply's text only by the Office rule (office_clean.mark: a length mark while
    Office holds a document open). Never raises; changes nothing the reader does."""
    try:
        from . import office_clean
        text = str(reply or "")
        o = o if isinstance(o, dict) else None
        nf = [str(x) for x in ((o or {}).get("not_found") or [])][:NOT_FOUND_ALL_MAX]
        nfacts = len((o or {}).get("facts") or [])
        hits = _field_hits(asked, nf)
        rec = {"part": i, "of": total, "finish": finish, "reply_chars": len(text),
               "parsed": "none" if o is None else ("salvaged" if o.get("salvaged") else "whole"),
               "facts_in_reply": nfacts, "facts_kept": 0, "not_found": len(nf), "fields_not_found": hits, "fields_asked": len(asked),
               "all_fields_not_found_beside_facts": bool(asked) and hits == len(asked) and nfacts > 0}
        out.setdefault("reply_record", []).append(rec)
        if keep_text:                                      # mode text only: the words, or a length mark in Office
            out.setdefault("reply_text", []).append(office_clean.mark(text[:REPLY_TEXT_MAX]))
    except Exception:  # noqa: BLE001 - a record is never worth a failed read
        pass


def _ask_reader(msgs: list, timeout: float, max_tokens: int, rfmt, out: dict, state: dict | None = None, ffc: dict | None = None) -> str:
    """The reader's ask. With a closed schema (CRISSA_READER_FACT_FIELD) a brain that refuses it (HTTP 400 / 422) is asked once more without
    it; the refusal is COUNTED (ffc['refused']) and remembered in `state`, which run_helpers shares by job, so every later part of that job is
    asked without the schema at once (ffc['without'] counts the parts asked without it). That is NOT the 0 road: the brief still has the
    new list sentence, the system example still has `field`, the limit is still the larger one; the enum is held by code (a key outside
    it reads as none)."""
    state = state if state is not None else {}
    ffc = ffc if ffc is not None else {"refused": 0, "without": 0}
    if rfmt is None:
        return ask_brain(msgs, timeout=timeout, max_tokens=max_tokens)
    if state.get("refused"):
        ffc["without"] += 1
        return ask_brain(msgs, timeout=timeout, max_tokens=max_tokens)
    try:
        return ask_brain(msgs, timeout=timeout, max_tokens=max_tokens, response_format=rfmt)
    except urllib.error.HTTPError as exc:
        if exc.code not in (400, 422):
            raise
        state["refused"] = True
        ffc["refused"] += 1
        ffc["without"] += 1
        out["notes"].append("the brain refused the closed schema; this part and the rest of the job were asked without it")
        return ask_brain(msgs, timeout=timeout, max_tokens=max_tokens)


def run_helper(brief: str, document: str, *, tools=ALLOWED_TOOLS, roots=None, ask=None, cfg: dict | None = None,
               deadline: float | None = None, user: bool | None = None, gate="default", own_turn: bool = False, asked=None,
               quotes: bool = False, state: dict | None = None) -> dict:
    """One helper on one document. Never raises: {'ok', 'document', 'file', 'facts', 'unverified', 'calcs',
    'not_found', 'parts', 'cut', 'seconds', 'waited_s' (for her pause), 'notes', 'error'}.
    b31 12-24: asked = the labels of the template's fields the brief names (the job's, by code); 'empty' = the facts that carried nothing
    (carries_nothing); 'not_found_all' = the reader's whole not-found list (the page shows twelve).
    b31 law-quote: quotes (the job's word, by code, with CRISSA_FILL_QUOTE on) = each fact keeps its exact words and its clause, a fact
    that only names a field is kept with its quoted words as its statement ('promoted'), and 'words' lists the cited places' own text;
    'read_as' = the tracked changes / comments / footnotes of a Word file read as accepted (CRISSA_JOB_READ_AS)."""
    t0 = time.time()
    cfg = cfg or config()
    out = {"ok": False, "document": str(document or "")[:200], "file": "", "facts": [], "unverified": [], "calcs": [],
           "not_found": [], "not_found_all": [], "empty": 0, "parts": 0, "cut": False, "seconds": 0.0, "waited_s": 0.0, "notes": [],
           "error": "", "answered": 0, "cut_parts": 0}          # answered = the parts of the paper the brain gave a usable answer for (S100 mend 3: a count, not a sentence)
    asked = [str(x) for x in asked if str(x).strip()] if isinstance(asked, (list, tuple)) else []
    e_mode = empty_mode() if asked else "off"
    q_on = bool(quotes) and bool(asked) and quote_on()
    promoted_seen: set = set()
    keep_reply = reply_kept_on()
    keep_text = reply_kept_mode() == "text"
    ff_on = fact_field_on() and bool(asked)               # b31 S82: the closed schema, only for a reader that was given the template's labels
    ff_set = set(fact_field_labels(asked)) if ff_on else set()
    schema_state = state if isinstance(state, dict) else {}   # b31 S82 mend: one per job (run_helpers); a refusal is remembered here
    ffc = {"refused": 0, "without": 0}
    nf_by_part: dict = {}
    fact_part: list = []

    def done(err: str = "") -> dict:
        out.update(error=err, ok=not err, seconds=round(time.time() - t0, 1))
        return out

    bad = [t for t in (tools or ()) if t not in ALLOWED_TOOLS]
    if bad:
        return done("refused: a helper uses only %s (asked: %s)" % (", ".join(ALLOWED_TOOLS), ", ".join(map(str, bad))))
    if "read_document" not in (tools or ()):
        return done("refused: a helper needs read_document")
    if not (user if user is not None else _is_user()):
        return done("helpers work only for the person who is identified here; nothing was opened")
    if not str(brief or "").strip():
        return done("a helper needs a brief: what to find")
    from . import local_docs, review_call
    path, err = local_docs.resolve_readable_file(str(document or ""), roots=roots, read_outputs=True)
    if err or path is None:
        return done(err or "not found")
    out["file"] = path.name
    try:
        import hashlib
        _h = hashlib.sha256()
        with open(path, "rb") as _fh:
            for _blk in iter(lambda: _fh.read(1 << 20), b""):
                _h.update(_blk)
        out["sha"] = _h.hexdigest()[:32]                 # b31 S108 mend 6: the paper's bytes, so 'the same paper' is name and bytes
    except OSError:
        pass
    try:                                                  # (T9) the Office lock starts HERE too: a queued helpers job has no dispatcher in front
        from . import office_clean, privacy_calls
        privacy_calls.note_open("read_document", {"path": str(path)})
        office_clean.note_open()
    except Exception:  # noqa: BLE001 - note_open records its own failure (outbound roads pause)
        pass
    if path.suffix.lower() != ".xls":                     # (b30 T8) the file intake, as read_document has it (an .xls passes it in units_of)
        from . import intake
        act, why, _rp = intake.gate(path)
        if act == "refuse":
            return done(why)
        if why:
            out["notes"].append(why)
    try:
        units = review_call.units_of(path, {})
    except Exception as exc:  # noqa: BLE001
        return done("%s could not be read: %s" % (path.name, type(exc).__name__))
    if not units:
        return done("%s has no readable text (a scanned page needs OCR, not built yet)" % path.name)
    from . import not_read as _nrm
    if all(u.get("ocr") and "ocr_chars" in u for u in units) and not sum(int(u["ocr_chars"]) for u in units) and _nrm.mode() != "0":
        out["no_text"] = True                              # S103: the reader's own count: OCR ran on every page and recognised no character; nothing to ask the brain
        return done("%s has no readable text (OCR recognised nothing on its %d scanned page%s)" % (path.name, len(units), "" if len(units) == 1 else "s"))
    if path.suffix.lower() == ".eml":                      # S103 mend 1: a mail's attachments are named; a paper inside it nobody read
        try:
            from . import eml_reader
            out["attachments"] = [a[0] for a in eml_reader.attachments(path)]
        except Exception:  # noqa: BLE001 - the mail's own text was read above; its attachment list is a record
            pass
    ra = read_as_of(path)                                  # a redline is read as accepted, and the job says so (b31 law-quote)
    if ra and path.suffix.lower() == ".docx" and local_docs.redline_mode() != "0":    # b31 N4: its changes as a list, built here, shown by redline_into
        lines, got = redline_lines(path.name, local_docs.docx_redline(path))
        if lines and local_docs.redline_mode() == "1":
            ra = dict(ra, redline="\n".join(lines), listed=got, redline_shown=True)
        elif lines:
            out["notes"].append("%s: report only: %d tracked changes and %d comments would be listed for the fill (%d characters)" % (
                path.name, got["changes_all"], got["comments_all"], len("\n".join(lines))))
        units = units + review_call.struck_units(path, out["notes"])
    if ra:
        out["read_as"] = ra
        out["notes"].append(read_as_line(path.name, ra))
    clause_at = review_call.clause_of_places(units) if q_on else {}
    try:
        from . import review_ledger
        review_ledger.note_read({"path": str(path)}, "read by a helper")     # the judge can trace what a helper found
    except Exception:  # noqa: BLE001
        pass
    calc_ok = "calculate" in (tools or ())
    parts, cut = parts_of(units, int(cfg["max_chars_per_part"]), int(cfg["max_parts"]))
    out.update(parts=len(parts), cut=cut)
    system = SYSTEM % (CALC_LINE if calc_ok else "", "\"calcs\": [...], " if calc_ok else "")
    rfmt = fact_field_format(asked, calc_ok) if ff_on else None
    if ff_on:
        system = fact_field_system(system)
    seen = set()
    if gate == "default":
        gate = default_gate(cfg)
    from . import reader_cut as _rc
    work = [(i, part, 0) for i, part in enumerate(parts, 1)]      # (part number, its places, 0 whole / 1 a half of a cut part)
    halves: dict = {}

    def half_done(pi: int, ok: bool) -> None:
        h = halves[pi]
        h["done"] += 1
        h["ok"] += 1 if ok else 0
        if h["done"] >= h["n"]:
            if h["ok"] >= h["n"]:
                out["answered"] += 1
            else:
                out["cut_parts"] += 1
    while work:
        i, part, depth = work.pop(0)
        tw = time.time()
        if _admit(gate, "helper:%s:%d" % (path.name[:60], i), float(cfg.get("face_first_max_wait_s") or 600), own_turn=own_turn) == "cap":
            out["notes"].append("part %d started after the longest wait for her pause" % i)
        out["waited_s"] = round(out["waited_s"] + time.time() - tw, 1)
        if deadline is None:
            deadline = time.time() + float(cfg["seconds_per_helper"])    # the time limit starts once she lets the first chat go
        left = deadline - time.time()
        if left <= 3:
            out["unverified"].append({"why": "time limit: part %d of %d not read" % (i, len(parts))})
            out["cut"] = True
            for _h in halves.values():                    # S103 mend 2: a part split in halves that the time limit ended is a cut part (never neither answered nor cut)
                if _h["done"] < _h["n"]:
                    _h["done"] = _h["n"]
                    out["cut_parts"] += 1
            break
        msgs = [{"role": "system", "content": system},
                {"role": "user", "content": "BRIEF: %s\n\nDOCUMENT: %s\nPLACES (part %d of %d):\n%s" % (
                    str(brief).strip()[:BRIEF_MAX], path.name, i, len(parts), "\n".join(part))}]
        _FINISH.value = ""
        without_before = ffc["without"]
        try:
            reply = (ask or (lambda m: _ask_reader(m, left, max(int(cfg["max_tokens"]), int(cfg.get("max_tokens_fact_field") or 0)) if ff_on else int(cfg["max_tokens"]), rfmt, out, schema_state, ffc)))(msgs)
        except Exception as exc:  # noqa: BLE001
            out["unverified"].append({"why": "part %d: the brain did not answer (%s)" % (i, type(exc).__name__)})
            if depth:
                half_done(i, False)
            continue
        o = _json_obj(reply)
        _fin = str(getattr(_FINISH, "value", "") or "")
        _rc.log_ask(path.name, i, len(parts), depth, _fin, reply, o, int(cfg["max_tokens"]))
        _was_cut = _rc.is_cut(_fin, o)
        if _was_cut and _rc.mode() != "0":                # S103 mend 1: a cut answer; at 1 the part is split in two and each half asked once
            if _rc.mode() == "1" and depth < _rc.SPLITS_PER_PART and len(part) >= 2:
                h1, h2 = _rc.split(part)
                out["notes"].append("part %d: the answer was cut; its places are asked again in two halves" % i)
                out["cut_splits"] = int(out.get("cut_splits") or 0) + 1
                halves[i] = {"n": 2, "done": 0, "ok": 0}
                work[0:0] = [(i, h1, 1), (i, h2, 1)]
                continue
            if _rc.mode() == "report" and depth == 0:
                _rc.log_would(path.name, i, len(part), _fin)
        facts_before = len(out["facts"])
        part_without = ff_on and ffc["without"] > without_before
        if keep_reply:                                    # b31 S79: what the reader answered, as a record (the code below is as it was)
            _note_reply(out, reply, o, i, len(parts), asked, str(getattr(_FINISH, "value", "") or ""), keep_text)
            if ff_on and out.get("reply_record"):
                out["reply_record"][-1]["without_schema"] = bool(part_without)
        if o is None:
            out["unverified"].append({"why": "part %d: no usable answer" % i})
            if depth:
                half_done(i, False)
            continue
        if _was_cut:                                      # S103 mend 2: a cut part is NOT an answered part at EVERY value (its facts are kept, the paper is `part`)
            if depth:
                half_done(i, False)
            else:
                out["cut_parts"] += 1
        elif depth:
            half_done(i, True)
        else:
            out["answered"] += 1
        if o.get("salvaged"):
            out["cut"] = True
            out["notes"].append("part %d: the answer was cut at the token limit; the %d complete facts before the cut were kept" % (
                i, len(o.get("facts") or [])))
        took = 0
        _facts_in = list(o.get("facts") or [])
        for _fi, it in enumerate(_facts_in):
            pf = None
            if e_mode != "off" and carries_nothing(it, asked):
                out["empty"] += 1
                if e_mode == "on":                             # refused before the part's limit: an empty fact spends none of it
                    if q_on:                                   # ... unless its quote stands word for word at its place: those words are
                        pf, _w = verify_fact(it, units)        # what the document says for the field, and they are its statement
                        if pf is not None and not pf.get("words"):
                            pf = None
                    if pf is None:
                        out["unverified"].append({"fact": str(it.get("fact") or "")[:120], "why": EMPTY_WHY})
                        continue
                    pkey = (pf["file"], pf["place"], pf["words"].lower())
                    pw = review_call.quote_toks(pf["words"])
                    said = any(kf["place"] == pf["place"] and kf["file"] == pf["file"] and len(review_call.quote_toks(kf.get("figure"))) >= 3 and (
                        review_call._run_at(review_call.quote_toks(kf["figure"]), pw) >= 0 or review_call._run_at(pw, review_call.quote_toks(kf["figure"])) >= 0)
                        for kf in out["facts"])            # a fact already kept states these words of this place (three in a row or more)
                    if pkey in promoted_seen or said:
                        out["unverified"].append({"fact": str(it.get("fact") or "")[:120], "why": SAME_WORDS_WHY})
                        continue
                    promoted_seen.add(pkey)
                    pf["figure"], _cut = _statement(pf["words"])
                    pf["kind"] = "quote"
                    out["promoted"] = int(out.get("promoted") or 0) + 1
            took += 1
            if took > int(cfg["max_facts_per_part"]):
                if _rc.mode() != "0":                          # S103 mend 2: the cap's silent loss, counted (real facts only: not the refused empty ones); at 0 nothing is counted
                    _n_drop = sum(1 for r in _facts_in[_fi:] if isinstance(r, dict) and not (e_mode == "on" and carries_nothing(r, asked)))
                    out["dropped"] = int(out.get("dropped") or 0) + _n_drop
                    if _rc.mode() == "report" and _n_drop:
                        _rc.log_dropped(path.name, i, _n_drop, "report")
                break
            if not isinstance(it, dict):
                continue
            f, why = (pf, "") if pf is not None else verify_fact(it, units)
            if f is None:
                out["unverified"].append({"fact": str(it.get("fact") or "")[:120], "why": why})
                continue
            if q_on and clause_at.get((f["file"], f["place"])):
                f["clause"] = clause_at[(f["file"], f["place"])]
            if ff_on:                                          # b31 S82: the tie is the enum key the reader wrote, exactly; anything else is none
                fk = str(it.get("field") or "")
                f["field"] = fk if fk in ff_set else FIELD_NONE
                fact_part.append(f)
            key = (f["fact"].lower(), f["figure"], f["place"])
            if key not in seen:
                seen.add(key)
                out["facts"].append(f)
        if keep_reply and out.get("reply_record"):
            out["reply_record"][-1]["facts_kept"] = len(out["facts"]) - facts_before
        if calc_ok:
            for c in list(o.get("calcs") or [])[:8]:
                r = _run_calc(c, facts=out["facts"], calcs_so_far=out["calcs"])
                if r:
                    out["calcs"].append(r)
        for k, nf in enumerate(list(o.get("not_found") or [])[:NOT_FOUND_ALL_MAX]):
            s = str(nf).strip()[:80]
            if s and k < 12 and s not in out["not_found"]:
                out["not_found"].append(s)
            if s and s not in out["not_found_all"] and len(out["not_found_all"]) < NOT_FOUND_ALL_MAX:
                out["not_found_all"].append(s)
            if ff_on and s:
                nf_by_part.setdefault(i, [])
                if s not in nf_by_part[i]:
                    nf_by_part[i].append(s)
    if keep_reply and out.get("reply_record"):
        out["all_fields_not_found_beside_facts"] = any(r.get("all_fields_not_found_beside_facts") for r in out["reply_record"])
    found = {f["fact"].lower() for f in out["facts"]}
    out["not_found"] = [n for n in out["not_found"] if n.lower() not in found]
    out["not_found_all"] = [n for n in out["not_found_all"] if n.lower() not in found]
    if ff_on:                                                     # b31 S82: a label a KEPT fact is tagged with is not also not found (the enum key, no word match)
        took: dict = {}
        for f in out["facts"]:
            if f.get("field") in ff_set:
                took.setdefault(f["field"], f.get("place") or "")
        out["not_found"] = [n for n in out["not_found"] if n not in took]
        out["not_found_all"] = [n for n in out["not_found_all"] if n not in took]
        dropped = [{"label": n, "place": took[n], "part": pi} for pi in sorted(nf_by_part) for n in nf_by_part[pi] if n in took]
        out["fact_field"] = {"tagged": sum(1 for f in out["facts"] if f.get("field") in ff_set),
                             "untagged": sum(1 for f in out["facts"] if f.get("field") not in ff_set), "not_found_dropped": dropped,
                             "schema_refused": ffc["refused"], "parts_without_schema": ffc["without"]}
        for rec in out.get("reply_record") or []:
            rec["not_found_dropped"] = [d for d in dropped if d["part"] == rec.get("part")]
    if path.suffix.lower() == ".pdf" and len(units) >= review_call.MAX_PDF_PAGES:
        out["cut"] = True                                         # the reader's page cap (the judge reads the same pages)
    if q_on and out["facts"]:
        try:
            out["words"] = place_words(out["facts"], units)
        except Exception:  # noqa: BLE001 - the facts stand without them
            out["words"] = []
        if tables_mode() != "0":                                  # b31 reader-table: the rows of a table the reader kept nothing of
            try:
                tw = table_words(units, out.get("words") or [])
                if tw["rows"]:
                    shown = tables_mode() == "1"
                    if shown:
                        out["words"] = merge_words(out.get("words") or [], tw["words"], units)
                    out["tables"] = {"rows": tw["rows"], "chars": tw["chars"], "shown": shown, "cut": tw["cut"], "added": tw["added"]}
            except Exception:  # noqa: BLE001 - the words stand as they were
                pass
        try:
            out["clauses"] = clause_lines(units)                  # b31 law-repair: the document's numbered lines (a clause number is a line of it)
        except Exception:  # noqa: BLE001
            out["clauses"] = []
        try:
            out["head"] = document_head(units)                    # b31 doc-governs: the lines above its first numbered line, verbatim
        except Exception:  # noqa: BLE001
            out["head"] = []
    if out["parts"] and not out["answered"] and not out["cut_parts"]:
        return done("no part of the paper was answered (0 of %d)" % out["parts"])          # S100 mend 3: not 'found nothing': nothing was read
    return done("" if out["facts"] or out["not_found"] else "the helper found nothing it could prove")


# ------------------------------------------------------------------ several, side by side, and the page
def _job_waiting():
    try:
        from . import job_queue
        return job_queue.waiting()
    except Exception:  # noqa: BLE001
        return contextlib.nullcontext()


def _width_now(width: int) -> int:
    """b30 F1: while a conversation is open at most ONE helper chat at a time; helpers_max applies when the session is quiet."""
    try:
        from . import quiet_state
        return quiet_state.width_for(width)
    except Exception:  # noqa: BLE001
        return width


def run_helpers(jobs: list[dict], *, roots=None, ask=None, cfg: dict | None = None, heat=None, sleep=time.sleep,
                user: bool | None = None, env=None, gate="default", own_turn: bool = False) -> dict:
    """Several helpers, at most helpers_max at a time, a time limit each, the heat stop before every start.
    {'ok', 'results': [per job, in the order given], 'held': [...], 'page': str, 'seconds'}. Never raises."""
    t0 = time.time()
    if not on(env):
        return {"ok": False, "results": [], "held": [], "page": "Helpers are switched off (CRISSA_HELPERS).", "seconds": 0.0}
    cfg = cfg or config(env)
    who = user if user is not None else _is_user()
    js = [j for j in (jobs or []) if isinstance(j, dict)][:MAX_JOBS]
    if not js:
        return {"ok": False, "results": [], "held": [], "page": "No helper jobs were given.", "seconds": 0.0}
    heat = heat or read_heat
    job_state: dict = {}                                         # b31 S82: what one job's readers share (a refused schema)
    limits = dict(cfg["heat"])
    results: list[dict | None] = [None] * len(js)
    held: list[dict] = []
    width = int(cfg["helpers_max"])
    per = float(cfg["seconds_per_helper"])
    if gate == "default":
        gate = default_gate(cfg)                                 # one gate for all helpers: one release per pause between them
    allow = per + 10 + (float(cfg["face_first_max_wait_s"]) if gate is not None else 0.0)

    def one(i: int) -> dict:
        j = js[i]
        calc = j.get("calculate")
        if isinstance(calc, str):                                # the brain sends 'True' / 'False' as text
            calc = calc.strip().lower() in ("1", "true", "yes", "on")
        t = ("read_document", "calculate") if calc else ("read_document",)
        if isinstance(j.get("tools"), (list, tuple)):
            t = tuple(j["tools"])
        jcfg = dict(cfg, max_facts_per_part=int(j["max_facts_per_part"])) if j.get("max_facts_per_part") else cfg      # S103 mend 2: a paper's own cap (READER_CUT = 1)
        return run_helper(str(j.get("brief") or ""), str(j.get("document") or ""), tools=t, roots=roots, ask=ask, cfg=jcfg,
                          user=who, gate=gate, own_turn=own_turn, asked=j.get("fields"), quotes=bool(j.get("quotes")), state=job_state)

    def failed(i: int, why: str, secs: float = 0.0) -> dict:
        return {"ok": False, "document": str(js[i].get("document") or "")[:200], "file": "", "facts": [], "unverified": [],
                "calcs": [], "not_found": [], "not_found_all": [], "empty": 0, "parts": 0, "cut": True, "seconds": round(secs, 1),
                "waited_s": 0.0, "notes": [], "error": why}

    pool = cf.ThreadPoolExecutor(max_workers=width, thread_name_prefix="helper")
    running: dict = {}
    nxt = 0
    try:
        while nxt < len(js) or running:
            while nxt < len(js) and len(running) < _width_now(width):   # start what may start (ONE at a time while a conversation is open)
                hot = heat_over(heat(), limits)
                if hot and running:
                    break                                          # a helper finishing is the wait; look again after it
                waited = 0.0
                with _job_waiting():                               # S103 mend 1: a heat hold is waiting, not the job's working time
                    while hot and waited < float(cfg["heat_wait_s"]):
                        sleep(10)
                        waited += 10
                        hot = heat_over(heat(), limits)
                if hot:                                            # nothing running and still over a line: hold the rest
                    held.extend({"document": str(js[k].get("document") or "")[:200], "why": "held for heat: " + hot}
                                for k in range(nxt, len(js)))
                    nxt = len(js)
                    break
                running[pool.submit(one, nxt)] = (nxt, time.time())
                nxt += 1
            if not running:
                break
            done, _ = cf.wait(list(running), timeout=allow, return_when=cf.FIRST_COMPLETED)
            now = time.time()
            for f in list(running):
                i, started = running[f]
                if f in done:
                    try:
                        results[i] = f.result()
                    except Exception as exc:  # noqa: BLE001
                        results[i] = failed(i, "stopped: %s" % type(exc).__name__, now - started)
                    del running[f]
                elif now - started > allow:                        # past its time: reported, never waited on again
                    f.cancel()
                    results[i] = failed(i, "stopped: past its time limit", now - started)
                    del running[f]
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    res = [r for r in results if r is not None]
    page = gather_page(res, held, limit=int(cfg["result_chars"]))
    return {"ok": any(r.get("ok") for r in res), "results": res, "held": held, "page": page,
            "seconds": round(time.time() - t0, 1)}


def gather_page(results: list[dict], held: list[dict] | None = None, *, limit: int = 8000) -> str:
    """One page: each document's checked facts with their places, its calculations, what was not found, what failed."""
    held = held or []
    n_ok = sum(1 for r in results if r.get("ok"))
    lines = ["HELPERS: %d document(s), %d completed%s. Every fact below was checked against its page or cell by code." % (
        len(results) + len(held), n_ok, (", %d held for heat" % len(held)) if held else "")]
    for r in results:
        name = r.get("file") or r.get("document") or "?"
        lines.append("")
        if r.get("error") and not r.get("facts"):
            lines.append("== %s: NOT READ (%s)" % (name, r["error"]))
            continue
        lines.append("== %s: %d fact(s)%s%s" % (name, len(r.get("facts") or []),
                                                 ", %d not verified (left out)" % len(r["unverified"]) if r.get("unverified") else "",
                                                 ", READ IN PART" if r.get("cut") else ""))
        for f in r.get("facts") or []:
            lines.append("- %s%s [%s, %s]" % (f["fact"], (" = " + f["figure"]) if f.get("figure") and f["figure"] not in f["fact"] else "",
                                              f["file"], f["place"]))
        for c in r.get("calcs") or []:
            lines.append("- calculated: %s -> %s" % (c.get("label"), str(c.get("result") or "")[:160]))
        if r.get("not_found"):
            lines.append("- not found in it: %s" % "; ".join(r["not_found"][:10]))
    for h in held:
        lines.append("")
        lines.append("== %s: NOT STARTED (%s)" % (h.get("document"), h.get("why")))
    page = "\n".join(lines)
    if len(page) > limit:
        page = page[:max(0, limit - 60)].rstrip() + "\n[... the page is cut here; ask helpers about fewer documents ...]"
    return page


# ------------------------------------------------------------------ the tool
def run(name: str, args: dict, *, roots=None, ask=None, heat=None, sleep=time.sleep, gate="default") -> str:
    """Her tool call. Never raises."""
    LAST_DETAIL.clear()
    if not _is_user():
        return "ask_helpers works only for the person who is identified here; nothing was opened."
    a = args if isinstance(args, dict) else {}
    jobs = a.get("jobs")
    if isinstance(jobs, str):
        try:
            jobs = json.loads(jobs)
        except ValueError:
            jobs = None
    if not isinstance(jobs, list) or not jobs:
        return "ask_helpers needs jobs: a list of {document, brief}."
    if len(jobs) > MAX_JOBS:
        return "ask_helpers takes at most %d documents at once; nothing was opened." % MAX_JOBS
    jobs = [{k: v for k, v in j.items() if k not in ("fields", "quotes")} if isinstance(j, dict) else j for j in jobs]   # 'fields' / 'quotes' are the job road's own words, by code
    try:
        r = run_helpers(jobs, roots=roots, ask=ask, heat=heat, sleep=sleep, user=True, gate=gate, own_turn=True)   # 12-21: the turn's own tool call
    except Exception as exc:  # noqa: BLE001
        return "ask_helpers stopped: %s" % type(exc).__name__
    LAST_DETAIL.update(ok=r["ok"], seconds=r["seconds"], held=len(r["held"]),
                       documents=[{"file": x.get("file") or x.get("document"), "facts": len(x.get("facts") or []),
                                   "unverified": len(x.get("unverified") or []), "empty": int(x.get("empty") or 0),
                                   "error": x.get("error")} for x in r["results"]])
    return r["page"]


# ------------------------------------------------------------------ the job queue's door (T5, job_queue.py on b30-20261216)
JOB_KIND = "helpers"
JOB_RESULT_CHARS = 1500             # what the queue stores per step


def _job_items(args) -> list:
    a = args if isinstance(args, dict) else {}
    items = a.get("jobs") if isinstance(a.get("jobs"), list) else a.get("briefs")
    out = [x for x in (items or []) if isinstance(x, dict)]
    return out if _every_paper(a) else out[:MAX_JOBS]


def _every_paper(a: dict) -> bool:
    """b31 S103 (CRISSA_READ_EVERY_PAPER = 1): a template-driven job (not a compare) reads every paper it was given, in batches of MAX_JOBS."""
    try:
        from . import job_chain, read_every_paper
        return read_every_paper.on() and job_chain.wants_chain(a)
    except Exception:  # noqa: BLE001
        return False


def run_in_batches(items: list, cfg: dict, gate) -> dict:
    """run_helpers over every item, MAX_JOBS at a time, one batch after the other: the width, the Priority gate, the quiet-state limit and the
    heat stop are run_helpers' own, so no more asks are in flight than for one batch. The results keep the order given; the held and the
    seconds are summed. A paper whose batch was held for heat is named in held and read by nobody."""
    if len(items) <= MAX_JOBS:
        return run_helpers(items, cfg=cfg, user=True, gate=gate)
    results, held, secs = [], [], 0.0
    for k in range(0, len(items), MAX_JOBS):
        r = run_helpers(items[k:k + MAX_JOBS], cfg=cfg, user=True, gate=gate)
        results.extend(r["results"])
        held.extend(r["held"])
        secs += float(r.get("seconds") or 0.0)
        if r["held"]:                                          # held for heat: the papers of the later batches wait with them (named, read by nobody)
            why = str(r["held"][0].get("why") or "held for heat")
            held.extend({"document": str(x.get("document") or "")[:200], "why": why} for x in items[k + MAX_JOBS:])
            break
    return {"ok": any(x.get("ok") for x in results), "results": results, "held": held,
            "page": gather_page(results, held, limit=int(cfg["result_chars"])), "seconds": round(secs, 1)}


def job_steps(args) -> list:
    """ONE step: the helpers fan out inside it, side by side (a step per helper would run them one after the other)."""
    names = [Path(str(x.get("document") or "?")).name for x in _job_items(args)]
    first = ["Helpers read %s" % (", ".join(names[:4]) + (" and %d more" % (len(names) - 4) if len(names) > 4 else ""))] \
        if names else ["Run the helpers"]
    from . import job_chain                          # b30: a template given = the job goes on (sums, fill) by itself
    try:                                             # b31 12-28 CRISSA_JOB_OPEN_LOOP = 1: one step, the brain's own working (a fault in the new module never touches a job at 0)
        from . import open_loop
        if open_loop.on() and job_chain.wants_chain(args):
            return [open_loop.STEP_TITLE % job_chain.template_title(args)]
    except Exception:  # noqa: BLE001
        pass
    return first + (job_chain.steps_for(args) if job_chain.wants_chain(args) else [])


class _QueueGate:
    """The queue's own Priority gate (one gate for the queue and its helpers: one release per pause between them all)."""

    def __init__(self, gate_wait):
        self.gate_wait = gate_wait

    def admit(self, lane="other", label="", **_k):
        self.gate_wait(label or "helpers")
        return type("A", (), {"outcome": "released"})()


def _work_reads(queue, jid: str, results: list) -> None:
    """(CRISSA_JOB_WORK_STEPS) one 'read' step per document the helpers went through (the passages their checked facts cite; a sheet as a
    table), then one 'calculate' step per sum the helper worked out inside it. Never raises; nothing is written anywhere."""
    try:
        if queue is None or not hasattr(queue, "work") or not queue.work("active", jid):
            return
        for r in results or []:
            fname = str(r.get("file") or r.get("document") or "")
            fname = fname.replace("\\", "/").rsplit("/", 1)[-1]
            if not fname:
                continue
            facts = [f for f in (r.get("facts") or []) if isinstance(f, dict)]
            ext = fname.rsplit(".", 1)[-1].lower() if "." in fname else ""
            if not r.get("ok") and not facts:
                queue.work("step", jid, tool="read_document", args={"path": fname}, result=str(r.get("error") or "")[:300],
                           detail={"ok": False, "file": fname})
                continue
            if ext in ("xlsx", "csv", "tsv"):
                text = "| Place | Passage | Figure |\n| --- | --- | --- |\n" + "\n".join(
                    "| %s | %s | %s |" % (str(f.get("place") or "")[:60], str(f.get("quote") or f.get("fact") or "").replace("|", "/")[:200],
                                        str(f.get("figure") or "")[:60]) for f in facts)
            else:
                text = "\n".join("%s: %s" % (str(f.get("place") or "")[:40], str(f.get("quote") or f.get("fact") or "")[:240]) for f in facts)
            queue.work("step", jid, tool="read_document", args={"path": fname}, result="read by a helper",
                       detail={"ok": True, "file": fname, "format": ext, "text": text, "truncated": bool(r.get("cut"))})
            for c in r.get("calcs") or []:
                _work_calc(queue, jid, c)
    except Exception:  # noqa: BLE001 - the page is never worth a failed job
        pass


def _work_calc(queue, jid: str, c: dict, detail: dict | None = None) -> None:
    """One 'calculate' step from a sum {label, args, result} (the calculator's own detail when it was just taken)."""
    a = dict(c.get("args") or {}) if isinstance(c.get("args"), dict) else {}
    act = str(a.pop("action", "") or "")
    d = dict(detail or {})
    if not d.get("ok"):
        d = {"ok": not str(c.get("result") or "").startswith(("not run", "calculate stopped", "calculate works", "calculate:")),
             "action": act, "label": c.get("label") or act, "inputs": {k: v for k, v in a.items() if isinstance(v, (str, int, float))},
             "formula": "", "headline": ""}
    d.setdefault("label", c.get("label") or act)
    queue.work("step", jid, tool="calculate", args={"action": act}, result=str(c.get("result") or "")[:600], detail=d)


def _paper_chars(item: dict) -> int:
    """A paper's size in characters of its own text (the places a helper reads), for sharing the facts cap by size; 1 when it cannot be measured."""
    try:
        from . import local_docs, review_call
        path, err = local_docs.resolve_readable_file(str(item.get("document") or ""), roots=None, read_outputs=True)
        if err or path is None:
            return 1
        return max(1, sum(len(str(u.get("text") or "")) for u in review_call.units_of(path, {})))
    except Exception:  # noqa: BLE001
        return 1


def _merge_label_parts(r: dict, n: int, cfg: dict) -> dict:
    """(b31 S108 LABELS.) The results are n papers x parts, the parts one after the other: the facts of a later part join its paper's first result
    (a fact already there, by its words and place, once), its not-found names join and drop any a part found; one result per paper."""
    res = list(r["results"])
    first = res[:n]
    for k in range(n, len(res)):
        base, extra = first[k % n], res[k]
        if not isinstance(base, dict) or not isinstance(extra, dict):
            continue
        seen = {(str(f.get("fact") or "").lower(), str(f.get("place") or "")) for f in base.get("facts") or [] if isinstance(f, dict)}
        for f in extra.get("facts") or []:
            key = (str(f.get("fact") or "").lower(), str(f.get("place") or ""))
            if key not in seen:
                base.setdefault("facts", []).append(f)
                seen.add(key)
        for n_ in extra.get("not_found") or []:
            if n_ not in base.setdefault("not_found", []):
                base["not_found"].append(n_)
        for key in ("unverified", "calcs", "notes", "reply_record"):       # lists: joined, a line once
            base.setdefault(key, [])
            base[key] = list(base[key]) + [x for x in (extra.get(key) or []) if x not in base[key]]
        for key in ("answered", "cut_parts", "empty", "parts", "promoted", "dropped", "cut_splits"):       # the counters the single-call read keeps: summed, so a fully answered paper reads fully answered
            if key in base or key in extra:
                base[key] = int(base.get(key) or 0) + int(extra.get(key) or 0)
        for key in ("seconds", "waited_s"):
            base[key] = round(float(base.get(key) or 0.0) + float(extra.get(key) or 0.0), 1)
        base["ok"] = bool(base.get("ok") or extra.get("ok"))
        base["cut"] = bool(base.get("cut") or extra.get("cut"))
        base["all_fields_not_found_beside_facts"] = bool(base.get("all_fields_not_found_beside_facts") or extra.get("all_fields_not_found_beside_facts"))
        for n_ in extra.get("not_found_all") or []:
            if n_ not in base.setdefault("not_found_all", []) and len(base["not_found_all"]) < NOT_FOUND_ALL_MAX:
                base["not_found_all"].append(n_)
        seen_w = {(str(w.get("place")), str(w.get("text")).lower()) for w in base.get("words") or [] if isinstance(w, dict)}
        for w in extra.get("words") or []:                                # the quoted places: each once, by place and text
            if isinstance(w, dict) and (str(w.get("place")), str(w.get("text")).lower()) not in seen_w and len(base.setdefault("words", [])) < PLACES_MAX:
                base["words"].append(w)
                seen_w.add((str(w.get("place")), str(w.get("text")).lower()))
        if isinstance(extra.get("fact_field"), dict):
            ff = base.setdefault("fact_field", {})
            for key, v in extra["fact_field"].items():
                if isinstance(v, int):
                    ff[key] = int(ff.get(key) or 0) + v
                elif isinstance(v, list):
                    ff[key] = list(ff.get(key) or []) + v
        if extra.get("error") and not base.get("error") and not extra.get("facts"):
            base["error"] = extra["error"]
    for b in first:
        if isinstance(b, dict):
            found = {str(f.get("fact") or "").lower() for f in b.get("facts") or [] if isinstance(f, dict)}
            b["not_found"] = [x for x in b.get("not_found") or [] if str(x).lower() not in found]
            b["not_found_all"] = [x for x in b.get("not_found_all") or [] if str(x).lower() not in found]
    return dict(r, results=first, page=gather_page(first, r.get("held") or [], limit=int(cfg["result_chars"])))


def job_step(job: dict, step_index: int, step_title: str, *, queue=None):
    """fn(job, step_index, step_title) for kind 'helpers'. job['args'] = {'jobs' | 'briefs': [{document, brief, calculate?}]}.
    The job was filed by the identified User (start_background_job refuses anyone else), so it runs as the User's.
    Returns {'result': the page (cut to the queue's 1500), 'line': the sentence said when the job ends}."""
    from . import job_chain
    if (job or {}).get("road") == "open_loop" and job_chain.wants_chain((job or {}).get("args")):     # b31 12-28: the road the job was made for (its record), never the switch as it stands now
        if step_index == 0:
            from . import open_loop
            return open_loop.run(job, queue=queue)            # the fill job as one open loop (open_loop.py)
        return {"result": "done in the first step", "line": ""}
    if step_index > 0 and job_chain.wants_chain((job or {}).get("args")):
        return job_chain.run_step(job, step_index)            # the sums, then the fill (job_chain.py)
    items = _job_items((job or {}).get("args"))
    if not items:
        return {"result": "No documents were given to the helpers.", "line": "The helpers had no documents to read."}
    cfg = config()
    if job_chain.wants_chain((job or {}).get("args")):          # b30 12-18: each helper is told the template's fields, by code
        fb = job_chain.field_brief((job or {}).get("args"))
        if fb:
            fw = job_chain.field_words((job or {}).get("args"))       # b31: the same labels, so a fact that only names one is told from a statement
            qj = job_chain.quote_job((job or {}).get("args"))          # b31 law-quote: a checklist-shaped form = the documents' own words are kept
            items0 = items
            items = [dict(x, brief=str(x.get("brief") or "Every fact this document states.").strip() + fb, fields=fw,
                          **({"quotes": True} if qj else {})) for x in items]
            n_parts = job_chain.label_parts((job or {}).get("args"))
            if n_parts > 1:                                           # b31 S108 LABELS (CRISSA_READ_EVERY_PAPER = 1): the labels past the first call are asked in further calls for the same paper, the same words
                for k in range(1, n_parts):
                    fbk = job_chain.field_brief((job or {}).get("args"), part=k)
                    fwk = job_chain.field_words((job or {}).get("args"), part=k)
                    if fbk:
                        items += [dict(x, brief=str(x.get("brief") or "Every fact this document states.").strip() + fbk, fields=fwk,
                                       **({"quotes": True} if qj else {})) for x in items0]
            else:
                _n_left = job_chain.labels_not_asked((job or {}).get("args"))
                if _n_left:
                    from . import read_every_paper as _rep
                    if _rep.mode() == "report":
                        _rep.log("labels_not_asked", job=str((job or {}).get("id") or ""), labels_not_asked=_n_left, papers=len(items0), per_call=job_chain.LABELS_PER_CALL)
            cfg = dict(cfg, max_facts_per_part=max(int(cfg.get("max_facts_per_part") or 0), 40))
    from . import reader_cut, read_every_paper
    if reader_cut.mode() == "1":                                 # S103 mend 1: a part's facts cap follows the paper's share of the facts text
        _room = read_every_paper.room_chars(brain_context_tokens(), read_every_paper.OTHER_CHARS_DEFAULT, int(cfg["max_tokens"]), 19000)["chars"]
        _caps = read_every_paper.facts_caps([_paper_chars(x) for x in items], _room, int(cfg.get("max_facts_per_part") or 25))
        items = [dict(x, max_facts_per_part=c) for x, c in zip(items, _caps)]
    gate = _QueueGate(queue.gate_wait) if queue is not None and hasattr(queue, "gate_wait") else "default"
    r = run_in_batches(items, cfg, gate)
    if len(items) > len(_job_items((job or {}).get("args"))):
        r = _merge_label_parts(r, len(_job_items((job or {}).get("args"))), cfg)       # b31 S108 LABELS: one result per paper again
    if job_chain.wants_chain((job or {}).get("args")) and (job or {}).get("id"):
        _work_reads(queue, job["id"], r["results"])        # b30 12-19: each document the helpers read is a step of the work page
    n_ok = sum(1 for x in r["results"] if x.get("ok"))
    n_f = sum(len(x.get("facts") or []) for x in r["results"])
    line = "The helpers finished: they went through %d of %d document%s, and %d fact%s checked against their pages." % (
        n_ok, len(items), "" if len(items) == 1 else "s", n_f, "" if n_f == 1 else "s")
    if r["held"]:
        line += " %d waited out for heat." % len(r["held"])
    if job_chain.enabled() and (job or {}).get("id"):
        n_kept = job_chain.save_facts(job["id"], r["results"], held=r.get("held"))
        if not n_kept and job_chain.wants_chain(job.get("args")):
            raise job_chain.ChainStop("The helpers found no facts they could check, so the %s was not filled." % job_chain.template_title(job.get("args")))
    if job_chain.wants_chain(job.get("args")):
        line = ""                                             # the job is not over: the last step's sentence is the one said
    page = r["page"]
    if len(page) > JOB_RESULT_CHARS:
        page = page[:JOB_RESULT_CHARS - 70].rstrip() + "\n[... cut; ask_helpers on one document gives its whole sheet ...]"
    return {"result": page, "line": line}


def _validate_args(a) -> str:
    from . import job_chain
    return job_chain.validate(a)


def register_on(queue) -> bool:
    """Register kind 'helpers' on the job queue module (the bridge calls it beside judge_call.register(), BEFORE the queue starts).
    uses_brain=True: the queue asks the Priority gate before the step; inside it every helper chat asks the SAME gate."""
    try:
        queue.register_kind(JOB_KIND, lambda job, i, title: job_step(job, i, title, queue=queue),
                            label="Helpers read the documents", default_steps=job_steps, uses_brain=True, one_step=True,
                            validate=_validate_args)
        return True
    except Exception:  # noqa: BLE001
        return False
