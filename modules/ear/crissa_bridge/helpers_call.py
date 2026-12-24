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

import concurrent.futures as cf
import json
import os
import re
import shutil
import subprocess
import threading
import time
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


def ask_brain(messages: list[dict], *, timeout: float, max_tokens: int) -> str:
    url, model = brain_endpoint()
    body = {"model": model, "messages": messages, "temperature": 0, "max_tokens": int(max_tokens),
            "chat_template_kwargs": {"enable_thinking": False}}
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    from . import brain_signal                            # b30 12-18: the drawn head learns 'brain starting' first
    with brain_signal.working("helper"):
        with urllib.request.urlopen(req, timeout=max(5.0, float(timeout))) as r:
            j = json.loads(r.read().decode())
    return str(((j.get("choices") or [{}])[0].get("message") or {}).get("content") or "")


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


def _run_calc(c: dict, facts: list | None = None, calcs_so_far: list | None = None) -> dict | None:
    """One calculation, gated and noted for the judge. facts (the helper's road only; the chain guards its own sums before it comes here):
    the helper's checked facts, so that an input in none of them meets the chain's guard (job_chain._inputs_without_source)."""
    from . import calculate_call
    if not isinstance(c, dict):
        return None
    action = str(c.get("action") or "").strip()
    args = c.get("args") if isinstance(c.get("args"), dict) else {}
    if action not in calculate_call.ACTIONS:
        return {"label": str(c.get("label") or "")[:80], "result": "not run: unknown action %r" % action[:20]}
    a = dict(args, action=action)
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
        stop = tool_gate_call.decide_call(calculate_call.NAME, a, "user")
    except Exception:  # noqa: BLE001
        stop = "NOT DONE: the permission check could not be loaded"
    if stop is not None:
        return {"label": str(c.get("label") or action)[:80], "args": a, "result": "not run: %s" % str(stop)[:200]}
    res = str(calculate_call.run(calculate_call.NAME, a))[:600]
    if not res.startswith(("calculate works only", "calculate stopped", "calculate:")):
        try:
            from . import review_ledger
            review_ledger.note_calc(a, res, label=str(c.get("label") or ""))   # the judge re-runs it and traces its inputs
        except Exception:  # noqa: BLE001
            pass
    return {"label": str(c.get("label") or action)[:80], "args": a, "result": res}


def run_helper(brief: str, document: str, *, tools=ALLOWED_TOOLS, roots=None, ask=None, cfg: dict | None = None,
               deadline: float | None = None, user: bool | None = None, gate="default", own_turn: bool = False) -> dict:
    """One helper on one document. Never raises: {'ok', 'document', 'file', 'facts', 'unverified', 'calcs',
    'not_found', 'parts', 'cut', 'seconds', 'waited_s' (for her pause), 'notes', 'error'}."""
    t0 = time.time()
    cfg = cfg or config()
    out = {"ok": False, "document": str(document or "")[:200], "file": "", "facts": [], "unverified": [], "calcs": [],
           "not_found": [], "parts": 0, "cut": False, "seconds": 0.0, "waited_s": 0.0, "notes": [], "error": ""}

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
    try:
        from . import review_ledger
        review_ledger.note_read({"path": str(path)}, "read by a helper")     # the judge can trace what a helper found
    except Exception:  # noqa: BLE001
        pass
    calc_ok = "calculate" in (tools or ())
    parts, cut = parts_of(units, int(cfg["max_chars_per_part"]), int(cfg["max_parts"]))
    out.update(parts=len(parts), cut=cut)
    system = SYSTEM % (CALC_LINE if calc_ok else "", "\"calcs\": [...], " if calc_ok else "")
    seen = set()
    if gate == "default":
        gate = default_gate(cfg)
    for i, part in enumerate(parts, 1):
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
            break
        msgs = [{"role": "system", "content": system},
                {"role": "user", "content": "BRIEF: %s\n\nDOCUMENT: %s\nPLACES (part %d of %d):\n%s" % (
                    str(brief).strip()[:BRIEF_MAX], path.name, i, len(parts), "\n".join(part))}]
        try:
            reply = (ask or (lambda m: ask_brain(m, timeout=left, max_tokens=int(cfg["max_tokens"]))))(msgs)
        except Exception as exc:  # noqa: BLE001
            out["unverified"].append({"why": "part %d: the brain did not answer (%s)" % (i, type(exc).__name__)})
            continue
        o = _json_obj(reply)
        if o is None:
            out["unverified"].append({"why": "part %d: no usable answer" % i})
            continue
        if o.get("salvaged"):
            out["cut"] = True
            out["notes"].append("part %d: the answer was cut at the token limit; the %d complete facts before the cut were kept" % (
                i, len(o.get("facts") or [])))
        for it in list(o.get("facts") or [])[:int(cfg["max_facts_per_part"])]:
            if not isinstance(it, dict):
                continue
            f, why = verify_fact(it, units)
            if f is None:
                out["unverified"].append({"fact": str(it.get("fact") or "")[:120], "why": why})
                continue
            key = (f["fact"].lower(), f["figure"], f["place"])
            if key not in seen:
                seen.add(key)
                out["facts"].append(f)
        if calc_ok:
            for c in list(o.get("calcs") or [])[:8]:
                r = _run_calc(c, facts=out["facts"], calcs_so_far=out["calcs"])
                if r:
                    out["calcs"].append(r)
        for nf in list(o.get("not_found") or [])[:12]:
            s = str(nf).strip()[:80]
            if s and s not in out["not_found"]:
                out["not_found"].append(s)
    found = {f["fact"].lower() for f in out["facts"]}
    out["not_found"] = [n for n in out["not_found"] if n.lower() not in found]
    if path.suffix.lower() == ".pdf" and len(units) >= review_call.MAX_PDF_PAGES:
        out["cut"] = True                                         # the reader's page cap (the judge reads the same pages)
    return done("" if out["facts"] or out["not_found"] else "the helper found nothing it could prove")


# ------------------------------------------------------------------ several, side by side, and the page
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
        return run_helper(str(j.get("brief") or ""), str(j.get("document") or ""), tools=t, roots=roots, ask=ask, cfg=cfg,
                          user=who, gate=gate, own_turn=own_turn)

    def failed(i: int, why: str, secs: float = 0.0) -> dict:
        return {"ok": False, "document": str(js[i].get("document") or "")[:200], "file": "", "facts": [], "unverified": [],
                "calcs": [], "not_found": [], "parts": 0, "cut": True, "seconds": round(secs, 1), "waited_s": 0.0,
                "notes": [], "error": why}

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
    try:
        r = run_helpers(jobs, roots=roots, ask=ask, heat=heat, sleep=sleep, user=True, gate=gate, own_turn=True)   # 12-21: the turn's own tool call
    except Exception as exc:  # noqa: BLE001
        return "ask_helpers stopped: %s" % type(exc).__name__
    LAST_DETAIL.update(ok=r["ok"], seconds=r["seconds"], held=len(r["held"]),
                       documents=[{"file": x.get("file") or x.get("document"), "facts": len(x.get("facts") or []),
                                   "unverified": len(x.get("unverified") or []), "error": x.get("error")} for x in r["results"]])
    return r["page"]


# ------------------------------------------------------------------ the job queue's door (T5, job_queue.py on b30-20261216)
JOB_KIND = "helpers"
JOB_RESULT_CHARS = 1500             # what the queue stores per step


def _job_items(args) -> list:
    a = args if isinstance(args, dict) else {}
    items = a.get("jobs") if isinstance(a.get("jobs"), list) else a.get("briefs")
    return [x for x in (items or []) if isinstance(x, dict)][:MAX_JOBS]


def job_steps(args) -> list:
    """ONE step: the helpers fan out inside it, side by side (a step per helper would run them one after the other)."""
    names = [Path(str(x.get("document") or "?")).name for x in _job_items(args)]
    first = ["Helpers read %s" % (", ".join(names[:4]) + (" and %d more" % (len(names) - 4) if len(names) > 4 else ""))] \
        if names else ["Run the helpers"]
    from . import job_chain                          # b30: a template given = the job goes on (sums, fill) by itself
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


def job_step(job: dict, step_index: int, step_title: str, *, queue=None):
    """fn(job, step_index, step_title) for kind 'helpers'. job['args'] = {'jobs' | 'briefs': [{document, brief, calculate?}]}.
    The job was filed by the identified User (start_background_job refuses anyone else), so it runs as the User's.
    Returns {'result': the page (cut to the queue's 1500), 'line': the sentence said when the job ends}."""
    from . import job_chain
    if step_index > 0 and job_chain.wants_chain((job or {}).get("args")):
        return job_chain.run_step(job, step_index)            # the sums, then the fill (job_chain.py)
    items = _job_items((job or {}).get("args"))
    if not items:
        return {"result": "No documents were given to the helpers.", "line": "The helpers had no documents to read."}
    cfg = config()
    if job_chain.wants_chain((job or {}).get("args")):          # b30 12-18: each helper is told the template's fields, by code
        fb = job_chain.field_brief((job or {}).get("args"))
        if fb:
            items = [dict(x, brief=str(x.get("brief") or "Every fact this document states.").strip() + fb) for x in items]
            cfg = dict(cfg, max_facts_per_part=max(int(cfg.get("max_facts_per_part") or 0), 40))
    gate = _QueueGate(queue.gate_wait) if queue is not None and hasattr(queue, "gate_wait") else "default"
    r = run_helpers(items, cfg=cfg, user=True, gate=gate)
    if job_chain.wants_chain((job or {}).get("args")) and (job or {}).get("id"):
        _work_reads(queue, job["id"], r["results"])        # b30 12-19: each document the helpers read is a step of the work page
    n_ok = sum(1 for x in r["results"] if x.get("ok"))
    n_f = sum(len(x.get("facts") or []) for x in r["results"])
    line = "The helpers finished: they went through %d of %d document%s, and %d fact%s checked against their pages." % (
        n_ok, len(items), "" if len(items) == 1 else "s", n_f, "" if n_f == 1 else "s")
    if r["held"]:
        line += " %d waited out for heat." % len(r["held"])
    if job_chain.enabled() and (job or {}).get("id"):
        n_kept = job_chain.save_facts(job["id"], r["results"])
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
