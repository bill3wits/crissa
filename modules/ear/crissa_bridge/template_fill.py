"""Bounded template filler: fill a local template into ONE named output folder (build 29 tools pack).

ZERO third-party Python dependencies (pure stdlib zipfile + xml.etree.ElementTree for .docx/.xlsx,
Apache-2.0 clean).

SECURITY:
  - Only the identified User may call `fill_template` (exact same `note_asker(level, user_voice)` gate
    as `update_item_call.py`).
  - NO general file writing: output is strictly confined to ONE directory (`CRISSA_TEMPLATE_OUT_DIR`,
    default `<HOME>/outputs`), plain filenames only (no slashes, no `..`, no hidden dotfiles, no symlink
    escape), and the output extension must match the template extension (cannot write `.sh`/`.py` etc.).
  - Existing files are NEVER overwritten (D-4): a taken filename is refused and the next free numbered
    name is offered.
  - Templates may only be read from allowlisted local roots (`<HOME>/documents` + `CRISSA_DOCS_ROOTS`, D-1),
    and every ZIP member is read through a capped streaming read (`read_zip_member_capped`, D-3).
  - Dark behind `CRISSA_TEMPLATE_TOOL=1` until proved on a real deal rehearsal.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
import io
import math
import os
import re
import threading
import time
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from .home import HOME
from .local_docs import (
    MAX_FILE_BYTES,
    MAX_XML_BYTES,
    USER_LEVELS,
    _read_zip_member,
    xlsx_style_kinds_from_bytes,
    _xlsx_shared_strings,
    _xlsx_sheet_entries,
    cap_tool_output,
    read_zip_member_capped,
    resolve_readable_file,
)

NAME = "fill_template"
SWITCH_ENV = "CRISSA_TEMPLATE_TOOL"
XLSX_TYPED_ENV = "CRISSA_XLSX_TYPED"
OUT_DIR_ENV = "CRISSA_TEMPLATE_OUT_DIR"
TEMPLATE_EXT = (".md", ".txt", ".csv", ".tsv", ".html", ".htm", ".docx", ".xlsx")
PLACEHOLDER_RE = re.compile(r"\{\{\s*([A-Za-z0-9_.-]+)\s*\}\}")
SINGLE_PLACEHOLDER_RE = re.compile(r"^\s*\{\{\s*([A-Za-z0-9_.-]+)\s*\}\}\s*$")
SAFE_FILENAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.-]{0,120}$")
MAX_RESULT_CHARS = 4000

_XLSX_NUM_RE = re.compile(
    r"^(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?$|^\.\d+$"
)
_XLSX_MULT = {
    "k": Decimal("1000"),
    "thousand": Decimal("1000"),
    "m": Decimal("1000000"),
    "mm": Decimal("1000000"),
    "million": Decimal("1000000"),
    "b": Decimal("1000000000"),
    "bn": Decimal("1000000000"),
    "billion": Decimal("1000000000"),
}

_W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_S_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"

TOOL = {
    "type": "function",
    "function": {
        "name": NAME,
        "description": (
            "Fill {{placeholder}} fields in a local template (.md, .txt, .csv, .html, .docx, or .xlsx) "
            "from the allowlisted documents folder and save the filled copy into the single configured output "
            "folder (no general file writing; existing output files are never overwritten). "
            "By default, writes nothing when any placeholder has no value (use 'Not stated' for missing facts, "
            "or pass allow_unfilled=true to write a partial copy). "
            "Templates are files in the documents folder: list_documents shows them (use the name it prints), and inspect_only=true "
            "lists a template's real placeholder names without writing a file; use those names exactly in values. "
            "A bare number given for a percent cell is read as percent points ('6.5' = 6.50 %, '0.75' = 0.75 %); "
            "to give a fraction, write the word fraction ('0.065 fraction') or the % sign. "
            "This tool is for a change of a few values (a rate the User names, a corrected figure). A whole template filled from the "
            "documents beside it is a background job: start_background_job, kind helpers, with the template and the documents; it reads, "
            "works the sums out, fills with a source for every figure and has the file checked. Every figure written here is one that was "
            "read in a document or worked out with calculate; the result names any that was not. "
            "Works only for the identified User."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "template_path": {"type": "string", "description": "Path to the template file"},
                "output_name": {"type": "string", "description": "Plain filename for the filled copy (no path separators)"},
                "values": {
                    "type": "object",
                    "description": "Mapping of placeholder name -> replacement text; the placeholder names are the ones the template lists",
                },
                "inspect_only": {"type": "boolean", "description": "Optional: list placeholders in the template without writing"},
                "allow_unfilled": {
                    "type": "boolean",
                    "description": "Optional: set true to allow writing a partial file with unfilled placeholders (default false)",
                },
            },
            "required": ["template_path"],
        },
    },
}
GLOSS = "fill_template (fill {{placeholders}} in a .md/.txt/.docx/.xlsx template into the single output folder)"

_ASKER = {"level": None, "voice": False}

# WORK ON SCREEN (build 29 part P): the structured detail of the last call for the bridge's step event (see local_docs).
# Filled only while CRISSA_WORK_ON_SCREEN is on; the return string is never touched.
LAST_DETAIL: dict = {}
WRITTEN: dict = {}          # (review loop) the draft this call wrote: the bridge runs the exact check on it at once


_ORIGINS: dict = {"set": None}   # a job that knows each value's origin (job_chain) says so here before its fill; None = this module finds it out


def set_origins(o) -> None:
    _ORIGINS["set"] = dict(o) if isinstance(o, dict) else None


_READERS: dict = {"set": None}   # b31: what each document's reader reported as not found, as field names (job_chain.readers_of); the review reads it


def set_readers(readers) -> None:
    _READERS["set"] = [dict(r) for r in readers if isinstance(r, dict)] if readers else None


_CLAUSE_SHOWN: dict = {"set": None}   # b31 clause-whole: {file: [numbered-line labels]} that stood whole among what the fill was shown (job_chain.clause_whole_for_job)


def set_clause_shown(shown) -> None:
    _CLAUSE_SHOWN["set"] = {str(k): [str(x) for x in v] for k, v in shown.items() if isinstance(v, (list, tuple))} if isinstance(shown, dict) and shown else None


_LATER_EFFECT: dict = {"set": None}   # b31 S33 (CRISSA_FILL_LATER_EFFECT): what the job's brain judged each later clause to do to the clause it names (job_chain)


_LATER_UNJUDGED: dict = {"set": None}   # b31 S35: the later clauses the job's readers met with no judgement (data only)


def set_later_effect(records, unjudged=None) -> None:
    _LATER_EFFECT["set"] = [dict(r) for r in records if isinstance(r, dict)] if records else None
    _LATER_UNJUDGED["set"] = [dict(r) for r in unjudged if isinstance(r, dict)] if unjudged else None


_SUBJECT_PAIRS: dict = {"set": None}   # b31 12-28 (CRISSA_FILL_SUBJECT_PAIRS): the subject records of the chain, their cost and the limit would-lines (job_chain); data only


def set_subject_pairs(records, cost=None, limit_would=None, card=None, card_cost=None) -> None:
    _SUBJECT_PAIRS["set"] = ({"row_card_subject": [dict(r) for r in card or [] if isinstance(r, dict)], "row_card_subject_cost": dict(card_cost) if isinstance(card_cost, dict) else None,
                              "later_effect_subject": [dict(r) for r in records if isinstance(r, dict)] if records else [],
                              "later_effect_subject_cost": dict(cost) if isinstance(cost, dict) else None,
                              "limit_source_subject_would": [dict(r) for r in limit_would or [] if isinstance(r, dict)]}
                             if (records or limit_would or card) else None)


_ROW_CARD: dict = {"set": None}     # b31 S43 (CRISSA_FILL_ROW_CARD): what the brain said each checklist row is about (job_chain); data only


def set_row_card(records, unjudged=None, cost=None) -> None:
    _ROW_CARD["set"] = ({"row_card": [dict(r) for r in records if isinstance(r, dict)], "row_card_unjudged": [dict(r) for r in unjudged or [] if isinstance(r, dict)],
                         "row_card_cost": dict(cost) if isinstance(cost, dict) else None}
                        if (records or unjudged) else None)


_LIMIT_DIRECTION: dict = {"set": None}     # b31 S55 (CRISSA_FILL_LIMIT_DIRECTION): which way the brain's examples say each row's limit runs (job_chain); data only


def set_limit_direction(records, unjudged=None, cost=None) -> None:
    _LIMIT_DIRECTION["set"] = ({"limit_direction": [dict(r) for r in records or [] if isinstance(r, dict)], "limit_direction_unjudged": [dict(r) for r in unjudged or [] if isinstance(r, dict)],
                                "limit_direction_cost": dict(cost) if isinstance(cost, dict) else None}
                               if (records or unjudged) else None)


_ABSENCE: dict = {"set": None}     # b31 S71 (CRISSA_FILL_ABSENCE_CLAIMS): the points each finding says the documents do not address, as the brain answered (job_chain); the checker reads them


def set_absence(records, unjudged=None, cost=None, judged=None) -> None:
    _ABSENCE["set"] = ({"absence_asked": [dict(r) for r in records or [] if isinstance(r, dict)], "absence_unjudged": [dict(r) for r in unjudged or [] if isinstance(r, dict)],
                        "absence_cost": dict(cost) if isinstance(cost, dict) else None,
                        "absence_judged": [dict(r) for r in judged or [] if isinstance(r, dict)]}
                       if (records or unjudged) else None)


_MADE_BY: dict = {"set": None}   # b31 talk-refill (CRISSA_TALK_REFILL_ONE_ROAD): who made the list ('job'), set by job_chain, never by an argument


def set_made_by(who) -> None:
    _MADE_BY["set"] = str(who) if who else None


_PAPERS: dict = {"set": None}   # b31 S108: the papers (as the job's own list names them, in its order) the job read, set by job_chain, never by an argument; a fix round reads the same set


def set_papers(names) -> None:
    _PAPERS["set"] = [str(n) for n in names if str(n).strip()] if names else None


_FIXNOTES: dict = {"removed": None, "stale": None}   # b31 S108 mend 1: set by job_chain only. removed = held rows whose held value the round tried to drop (the held value was kept); stale = rows worked out from a figure of a row the round changed


def set_fix_notes(removed, stale) -> None:
    _FIXNOTES["removed"] = [dict(r) for r in removed if isinstance(r, dict)] if removed else None
    _FIXNOTES["stale"] = [dict(r) for r in stale if isinstance(r, dict)] if stale else None


_TYPED_VERDICT: dict = {"set": None}   # b31 G1b (CRISSA_FILL_TYPED_ROWS): typed rows + span provenance, set by job_chain only


def set_typed_verdict(meta) -> None:
    _TYPED_VERDICT["set"] = dict(meta) if isinstance(meta, dict) and meta else None


_TALK_EDITED: dict = {"set": None}   # b31 talk-refill: {field: 'YYYY-MM-DD'} the rows a conversation turn changed on a job's list, set by job_chain, never by an argument


def set_talk_edited(rows) -> None:
    _TALK_EDITED["set"] = {str(k): str(v) for k, v in rows.items()} if isinstance(rows, dict) and rows else None


_OPEN_ROWS: dict = {"set": None}   # b31 12-28 (the check after the open loop): {field: plain-words note} the rows that stay starred with all answers, or were settled by a third pass


def set_open_rows(rows) -> None:
    _OPEN_ROWS["set"] = {str(k): str(v) for k, v in rows.items() if str(v).strip()} if isinstance(rows, dict) and rows else None


_LIMIT_CONTRADICTED: dict = {"set": None}   # b31 S25: [{row, label, kinds, figures}] the job's limit sums that contradicted each other, set by job_chain, never by an argument


def set_limit_contradicted(rows) -> None:
    _LIMIT_CONTRADICTED["set"] = [dict(r) for r in rows if isinstance(r, dict)] if rows else None


_LIMIT_SOURCE: dict = {"set": None}   # b31 S44 (CRISSA_FILL_LIMIT_SOURCE): [{row, limit_key, value, unit, found_in, verdict, why}] one per limit sum, set by job_chain; data only


def set_limit_source(rows) -> None:
    _LIMIT_SOURCE["set"] = [dict(r) for r in rows if isinstance(r, dict)] if rows else None


_FACE: dict = {"set": None}      # b31 law-quote: lines for the filled file's face (its Notes block), set by job_chain, never by an argument:
                                 # a Word file read with its tracked changes accepted ('<file>: read as accepted; N tracked changes, M comments not shown.')


def set_face_notes(lines) -> None:
    _FACE["set"] = [" ".join(str(x).split())[:300] for x in lines if str(x).strip()][:8] if lines else None


_NOT_READ: dict = {"set": None, "note": ""}   # S100 mend 1 point 6 (CRISSA_FILL_NOT_READ_SAID): the papers a job did not read, set by job_chain, never by an argument


def set_not_read(rows, note: str = "") -> None:
    _NOT_READ["set"] = [dict(r) for r in rows if isinstance(r, dict)] if rows else None
    _NOT_READ["note"] = " ".join(str(note or "").split())[:600] if rows else ""


_BLANK_OK: dict = {"set": None}  # fields that may be written EMPTY (a field that is room for a remark, nothing to add): set by job_chain, never by an argument
BLANK_SOURCE = "left blank: room for a remark, nothing to add"


_ITEM_NOTES: dict = {"set": None}   # b31 12-28 (open loop): {field: the brain's own source / work for it}, appended to that field's footnote when it has one


def set_item_notes(notes) -> None:
    _ITEM_NOTES["set"] = {str(k): str(v) for k, v in notes.items() if str(v).strip()} if isinstance(notes, dict) and notes else None


def set_blank_ok(names) -> None:
    _BLANK_OK["set"] = set(str(n) for n in names) if names else None


def _blank_src(k: str, values: dict) -> dict:
    """The record keys of a field written empty on purpose: {} for any other field."""
    if _BLANK_OK["set"] and k in _BLANK_OK["set"] and not str(values.get(k) or "").strip():
        return {"source": BLANK_SOURCE}
    return {}


def origin_check_on(env=None) -> bool:
    """CRISSA_FILL_ORIGIN (default 1; 0 = no origin marks and no 'no source' note on a fill)."""
    e = os.environ if env is None else env
    return str(e.get("CRISSA_FILL_ORIGIN", "1")).strip().lower() not in ("0", "false", "no", "off", "")


def origins_of(values: dict, found) -> dict:
    """{field: none | document | calculation | words | untraced} for the values that fill a template's fields: a figure with no source is
    'untraced' = it is in no document read for this deal and in no calculation made for it (the ledger the check uses). {} on any trouble."""
    try:
        if _ORIGINS["set"] is not None:
            return dict(_ORIGINS["set"])
        from . import review_call, review_ledger
        snap = review_ledger.snapshot()
        units, _n = review_call.source_units(list(snap["reads"]), None)
        calc = []
        for c in snap["calcs"]:
            calc += review_call.numbers(str(c.get("result") or "")) + list(review_call.calc_inputs(c.get("args") or {}))
        out = {}
        for k in found:
            v = str(values.get(k) or "")
            if not v.strip():
                continue
            if v.strip().lower() == "not stated":
                out[k] = "none"
                continue
            sig = [(a, d, r) for a, d, r in review_call.numbers(v)
                   if not review_call._year(r) and (len(re.sub(r"\D", "", r)) >= 3 or re.search(r"[.%$]", r))]
            kind, bad = "", False
            for a, d, r in sig:
                if review_call.find_number(a, d, units, r):
                    kind = kind or "document"
                elif any(review_call._match(a, d, r, x, xd, xr) for x, xd, xr in calc):
                    kind = "calculation"
                else:
                    bad = True
            out[k] = "untraced" if bad else (kind or ("document" if review_call._norm(v) and any(
                review_call._norm(v) in review_call._norm(u["text"]) for u in units) else "words"))
        return out
    except Exception:  # noqa: BLE001
        return {}


def take_written() -> dict:
    d = dict(WRITTEN)
    WRITTEN.clear()
    return d


def _detail_on() -> bool:
    return str(os.environ.get("CRISSA_WORK_ON_SCREEN", "0")).strip().lower() in ("1", "true", "yes", "on")


def take_detail() -> dict:
    d = dict(LAST_DETAIL)
    LAST_DETAIL.clear()
    return d


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(SWITCH_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def xlsx_typed_on(env=None) -> bool:
    """Kill switch CRISSA_XLSX_TYPED (default 1; 0 = legacy string-only .xlsx fill)."""
    e = os.environ if env is None else env
    return str(e.get(XLSX_TYPED_ENV, "1")).strip().lower() not in ("0", "false", "no", "off", "")


TALK_EDIT_TOOL_SAYS = (" A note or a changed value on a list a job made is one call here: fill_template with only that row's field and its new value, "
                       "said by the User in conversation (at most 3 rows in all on a list); the list is written as a new copy beside the old one, and the old one is kept."
                       " A new list made from the documents by a job carries none of these notes, and a list takes 3 of them at most.")
TALK_EDIT_TOOL_SAYS_OPEN_LOOP = (
    " A note or a changed value on a list a job made is one call here: fill_template with only that row's field and its new value, "
    "ONLY when the User explicitly asks to edit or change specific rows (at most 3 rows in all on a list); the list is written as a new copy beside the old one, and the old one is kept. "
    "NEVER call fill_template to answer a status or check question ('is it checked?', 'what is left open?'): answer those read-only with job_status or review_deliverable."
    " A new list made from the documents by a job carries none of these notes, and a list takes 3 of them at most.")


# THE SHORT CALL (b31 12-27, S100 part C; CRISSA_FILL_SHORT_CALL, 0 | report | 1, ships report): fill_template called with a template and NO values
# (optionally the file name of the checklist the ask is to be reviewed against) is the background job of the typed road: the kit reads every
# document beside the template (job_chain.short_to_job). report = the call is answered as before and a row logs what the job would have been;
# 1 = the job starts, and the tool's description also says so (below); 0 = as before.
SHORT_ENV = "CRISSA_FILL_SHORT_CALL"
SHORT_TOOL_SAYS = (" To fill a whole template from the documents beside it, call this with only template_path (and output_name) and no values: the kit "
                   "reads every document in the template's folder and starts the background job. For a review against a checklist or standard "
                   "that is in the same folder, also pass checklist, that file's name.")
SHORT_CHECKLIST_PROP = {"type": "string", "description": "Optional: the file name of the checklist or standard, in the template's folder, that the review is made against"}
_SHORT_SAID = {"v": False}


def short_call_mode(env=None) -> str:
    e = os.environ if env is None else env
    v = str(e.get(SHORT_ENV, "report")).strip().lower()
    if v in ("0", "off", "false", "no", ""):
        return "0"
    return "1" if v in ("1", "true", "yes", "on") else "report"


def _short_tool(desc: str, fn: dict) -> dict:
    props = dict(fn["parameters"]["properties"], checklist=SHORT_CHECKLIST_PROP)
    return dict(fn, description=desc + SHORT_TOOL_SAYS, parameters=dict(fn["parameters"], properties=props))


def tools() -> list:
    """(b31 S24 round 2) With CRISSA_TALK_REFILL_ONE_ROAD on, the tool's description also says how a change to a finished list is made; off = the description as it was.
    (b31 12-27, S100 C) With CRISSA_FILL_SHORT_CALL at 1 it also says how a whole template is filled by a short call; at report the row
    'fill_short_tool_text_would' (once) holds that text and the description is as it was."""
    if not on():
        return []
    fn = TOOL["function"]
    try:
        from . import job_chain
        if job_chain.talk_refill_on():
            _ol = False
            try:
                from . import open_loop
                _ol = open_loop.on()
            except Exception:  # noqa: BLE001
                _ol = False
            fn = dict(fn, description=fn["description"] + (TALK_EDIT_TOOL_SAYS_OPEN_LOOP if _ol else TALK_EDIT_TOOL_SAYS))
    except Exception:  # noqa: BLE001
        pass
    sm = short_call_mode()
    if sm == "1":
        fn = _short_tool(fn["description"], fn)
    elif sm == "report" and not _SHORT_SAID["v"]:
        _SHORT_SAID["v"] = True
        try:
            from . import display_call
            lf = display_call._JWLOG["fn"]
            if lf is not None:
                lf({"event": "fill_short_tool_text_would", "text": (fn["description"] + SHORT_TOOL_SAYS)[-700:],
                    "new_property": "checklist"})
        except Exception:  # noqa: BLE001
            pass
    return [TOOL] if fn is TOOL["function"] else [dict(TOOL, function=fn)]


def handles(name: str) -> bool:
    return on() and str(name or "") == NAME


def note_asker(level, user_voice) -> None:
    """Called by the bridge on every turn: who is asking."""
    _ASKER["level"], _ASKER["voice"] = level, bool(user_voice)


def _is_user() -> bool:
    from . import job_trust                       # build 30: a background job runs for the User who started it
    return job_trust.on() or _ASKER["level"] in USER_LEVELS and bool(_ASKER["voice"])


def output_dir(env=None) -> Path:
    e = os.environ if env is None else env
    raw = str(e.get(OUT_DIR_ENV) or "").strip()
    base = Path(raw).expanduser() if raw else (Path(HOME) / "outputs")
    return base.resolve()


def clean_output_name(name: str) -> str:
    """An ordinary office name made safe instead of refused ('Deal (final).xlsx' -> 'Deal-final.xlsx', 'Ünïcode deal' -> 'Unicode deal',
    'deal summary – v2' -> 'deal summary - v2'). Path separators and '..' are NOT cleaned: _validate_output_path refuses those."""
    import unicodedata
    t = unicodedata.normalize("NFKD", str(name or "").strip().replace("\u2013", "-").replace("\u2014", "-"))
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"[^A-Za-z0-9 _.-]+", "-", t)
    t = re.sub(r"-{2,}", "-", t)
    t = re.sub(r" {2,}", " ", t).strip(" -._")
    stem, dot, ext = t.rpartition(".")
    if dot and stem.endswith("-"):
        t = stem.rstrip("-") + "." + ext
    return t[:120]


def _validate_output_path(out_root: Path, output_name: str, template_ext: str) -> tuple[Path | None, str]:
    name = str(output_name or "").strip()
    if not name:
        return None, "fill_template needs an output_name (plain filename, no folders)."
    if "/" in name or "\\" in name or ".." in name or name.startswith("."):
        return None, "Refused: output_name must be a plain filename inside the single output folder (no paths or '..')."
    if not SAFE_FILENAME_RE.match(name):
        return None, "Refused: output_name contains unsupported characters."
    if not name.lower().endswith(template_ext):
        name = name + template_ext
    out_root.mkdir(parents=True, exist_ok=True)
    if out_root.is_symlink():
        return None, "Refused: output folder cannot be a symlink."
    candidate = (out_root / name).resolve()
    try:
        candidate.relative_to(out_root.resolve())
    except ValueError:
        return None, "Refused: output path escapes the configured output folder."
    return candidate, ""


def _replace_text(text: str, values: dict[str, str], found: set[str], replaced: set[str]) -> str:
    def _sub(m: re.Match[str]) -> str:
        key = m.group(1)
        found.add(key)
        if key in values:
            replaced.add(key)
            return values[key]
        return m.group(0)
    return PLACEHOLDER_RE.sub(_sub, text)


_OWN: dict = {}                                      # files this process wrote: {path: (time, job epoch)}
OWN_WINDOW_S = 600.0


def one_pair_on() -> bool:
    return str(os.environ.get("CRISSA_FILL_ONE_PAIR", "1")).strip().lower() not in ("0", "false", "no", "off", "")


def _epoch() -> int:
    try:
        from . import job_hold
        return int(job_hold._EPOCH["n"])
    except Exception:  # noqa: BLE001
        return 0


def _is_own(dst: Path) -> bool:
    t = _OWN.get(str(dst))
    return bool(t and time.time() - t[0] <= OWN_WINDOW_S and t[1] == _epoch())


_CALL = threading.local()    # this call's own set-aside list (never one list for the process) and whether this call's write went through
_ASIDE_LIVE: set = set()     # set-aside paths of calls in flight: a start-of-call heal never touches another call's
_ASIDE_LOCK = threading.Lock()
_ASIDE_SUFFIX = ".replaced"


def _stash() -> list:
    """[(original path, aside path)] of THIS call: this job's own earlier pair, set aside until the new write has succeeded."""
    st = getattr(_CALL, "stash", None)
    if st is None:
        st = _CALL.stash = []
    return st


def heal_asides(folder: Path) -> list:
    """Run at the start of every fill and every check, for the draft's folder: a set-aside file whose real file is missing is put back (a kill or a
    power loss in the middle of a write leaves exactly that); one whose real file exists is left for the person and logged, never removed.
    A set-aside of a call in flight is not touched. -> the names put back."""
    import logging
    back = []
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return back
    for n in names:
        if not (n.startswith(".") and n.endswith(_ASIDE_SUFFIX) and len(n) > 1 + len(_ASIDE_SUFFIX)):
            continue
        aside, real = Path(folder) / n, Path(folder) / n[1:-len(_ASIDE_SUFFIX)]
        with _ASIDE_LOCK:
            if str(aside) in _ASIDE_LIVE:
                continue
            try:
                if not aside.is_file():
                    continue
                if real.exists():
                    logging.getLogger(__name__).warning("fill: %s was set aside and %s exists; left for the person", n, real.name)
                    continue
                os.replace(aside, real)
                back.append(real.name)
            except OSError as exc:
                logging.getLogger(__name__).warning("fill: %s could not be put back (%s)", n, type(exc).__name__)
    return back


def _drop_pair(out_root: Path, dst: Path) -> None:
    """This job's own earlier draft, its record and its checked copy (with its record) are replaced, nothing else. They are set aside under a
    hidden name first and removed only when the new write has gone through (run); a write that fails puts them back as they were."""
    from . import review_call, review_stamp
    victims = [dst, review_call.record_path(dst)]
    chk = out_root / review_stamp.tag_name(dst.name, "CHECKED")
    victims += [chk, review_call.record_path(chk)]
    for v in victims:
        try:
            if v.is_file() and v.parent == out_root:
                aside = v.with_name("." + v.name + _ASIDE_SUFFIX)
                with _ASIDE_LOCK:
                    _ASIDE_LIVE.add(str(aside))
                    _stash().append((v, aside))
                os.replace(v, aside)
        except OSError:
            pass
    _OWN.pop(str(dst), None)


def _settle_stash(ok: bool) -> None:
    """ok: the set-aside files are removed. Not ok: the old ones are put back as they were (an atomic replace over any new file)."""
    import logging
    items = list(_stash())
    _stash().clear()
    for orig, aside in items:
        try:
            if ok:
                if aside.exists():
                    aside.unlink()
            elif aside.exists():
                os.replace(aside, orig)
        except OSError as exc:
            logging.getLogger(__name__).warning("fill: %s could not be settled (%s); it stays for the next touch", aside.name, type(exc).__name__)
        else:
            with _ASIDE_LOCK:
                _ASIDE_LIVE.discard(str(aside))
    with _ASIDE_LOCK:                              # a failed settle stays on disk for the next heal, no longer "in flight"
        for _o, aside in items:
            _ASIDE_LIVE.discard(str(aside))


def _next_free_name(out_root: Path, dst: Path) -> str:
    """Return the next unused numbered filename beside dst inside out_root (e.g. oak-brief-2.md)."""
    stem = dst.stem
    ext = dst.suffix
    sm = re.match(r"(?i)^(.*?)[-_ ](DRAFT|CHECKED|APPROVED)$", stem)        # the number goes BEFORE the stamp: deal-2-DRAFT
    stem, stamp = (sm.group(1), f"-{sm.group(2).upper()}") if sm else (stem, "")
    m = re.match(r"^(.*)-(\d+)$", stem)
    base, n = (m.group(1), int(m.group(2)) + 1) if m else (stem, 2)
    while (out_root / f"{base}-{n}{stamp}{ext}").exists():
        n += 1
    return f"{base}-{n}{stamp}{ext}"


def _serialize_preserving_ns(raw_xml: bytes, root: ET.Element) -> bytes:
    """Serialize an ElementTree preserving original XML namespace prefixes (skipping reserved ns<N> prefixes)."""
    for _, (prefix, uri) in ET.iterparse(io.BytesIO(raw_xml), events=("start-ns",)):
        try:
            ET.register_namespace(prefix, uri)
        except ValueError:
            continue
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _fill_docx(src: Path, dst: Path | None, values: dict[str, str]) -> tuple[set[str], set[str]]:
    found: set[str] = set()
    replaced: set[str] = set()
    with zipfile.ZipFile(src, "r") as zin:
        if "word/document.xml" not in zin.namelist():
            raise ValueError("Not a valid .docx template (missing word/document.xml)")
        members: dict[str, bytes] = {}
        total_read = 0
        for info in zin.infolist():
            is_target_xml = info.filename.startswith("word/") and info.filename.endswith(".xml") and (
                info.filename == "word/document.xml"
                or info.filename.startswith("word/header")
                or info.filename.startswith("word/footer")
            )
            limit = MAX_XML_BYTES if is_target_xml else MAX_FILE_BYTES
            data = read_zip_member_capped(zin, info.filename, limit)
            total_read += len(data)
            if total_read > MAX_FILE_BYTES:
                raise ValueError(f"ZIP archive uncompressed size exceeds {MAX_FILE_BYTES} bytes")
            if is_target_xml:
                root = ET.fromstring(data)
                changed = False
                # S9: a placeholder that sits whole inside ONE run is replaced in that run (the run's formatting stays); only a placeholder
                # split across runs falls back to joining the paragraph's runs. A new line in a value is a <w:br/>, not a raw newline.
                for p in root.iter(f"{_W_NS}p"):
                    t_elems = list(p.iter(f"{_W_NS}t"))
                    if not t_elems:
                        continue
                    joined = "".join(el.text or "" for el in t_elems)
                    if "{{" not in joined:
                        continue
                    for el in t_elems:
                        if "{{" in (el.text or ""):
                            nt = _replace_text(el.text or "", values, found, replaced)
                            if nt != el.text:
                                el.text = nt
                                el.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                                changed = True
                    t_elems = list(p.iter(f"{_W_NS}t"))
                    joined = "".join(el.text or "" for el in t_elems)
                    if "{{" in joined:
                        new_text = _replace_text(joined, values, found, replaced)
                        if new_text != joined:
                            t_elems[0].text = new_text
                            t_elems[0].set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                            for extra in t_elems[1:]:
                                extra.text = ""
                            changed = True
                    for run in list(p.iter(f"{_W_NS}r")):
                        for el in list(run.findall(f"{_W_NS}t")):
                            if "\n" in (el.text or ""):
                                parts = el.text.replace("\r\n", "\n").split("\n")
                                el.text = parts[0]
                                at = list(run).index(el)
                                for part in parts[1:]:
                                    at += 1
                                    run.insert(at, ET.Element(f"{_W_NS}br"))
                                    at += 1
                                    nt = ET.Element(f"{_W_NS}t")
                                    nt.text = part
                                    nt.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                                    run.insert(at, nt)
                                changed = True
                if changed:
                    data = _serialize_preserving_ns(data, root)
            members[info.filename] = data
        if dst is not None:
            with zipfile.ZipFile(dst, "w", compression=zipfile.ZIP_DEFLATED) as zout:
                for fname, payload in members.items():
                    zout.writestr(fname, payload)
    return found, replaced


def _parse_xlsx_number(raw: str) -> tuple[Decimal, str] | None:
    """Parse a clean numeric / currency / percent value for a typed Excel cell.

    Returns (Decimal value, kind) where kind is 'percent' | 'currency' | 'number',
    or None if the text should remain a string (e.g. prose, dates, leading-zero ZIP/IDs).
    Percentages are scaled by 1/100 per OOXML convention ('6.5 %' -> Decimal('0.065')).
    """
    s = str(raw or "").strip()
    if not s:
        return None
    neg = False
    if s.startswith("(") and s.endswith(")") and "(" not in s[1:-1] and ")" not in s[1:-1]:
        neg = True
        s = s[1:-1].strip()
    if s.startswith("-"):
        neg = not neg
        s = s[1:].strip()
    elif s.startswith("+"):
        s = s[1:].strip()
    has_currency = False
    if s.startswith("$"):
        has_currency = True
        s = s[1:].strip()
        if s.startswith("-"):
            neg = not neg
            s = s[1:].strip()
        elif s.startswith("+"):
            s = s[1:].strip()
    frac = False
    if re.search(r"\bfractions?\b", s, re.I):             # the brain SAYS it is a fraction ('0.065 fraction'): kept as given
        s = " ".join(re.sub(r"\(?\bfractions?\b\)?", " ", s, flags=re.I).split())
        frac = True
    is_pct = False
    if s.endswith("%"):
        is_pct = True
        s = s[:-1].strip()
    mult = Decimal(1)
    has_mult = False
    if not is_pct:
        m_suf = re.search(r"\s*(thousand|million|billion|mm|bn|[kmb])$", s, re.I)
        if m_suf:
            cand = s[:m_suf.start()].strip()
            if _XLSX_NUM_RE.match(cand):
                mult = _XLSX_MULT[m_suf.group(1).lower()]
                has_mult = True
                s = cand
    if not _XLSX_NUM_RE.match(s):
        return None
    # Preserve leading-zero identifiers (ZIP codes like 02138, account numbers like 0042) as text
    if not has_currency and not is_pct and not has_mult and "," not in s and "." not in s and len(s) > 1 and s.startswith("0"):
        return None
    digits = s.replace(",", "")
    try:
        val = Decimal(digits) * mult
    except InvalidOperation:
        return None
    if is_pct:
        val = val / Decimal("100")
    if neg:
        val = -val
    fval = float(val)
    if not math.isfinite(fval):
        return None
    kind = "percent" if is_pct else ("fraction" if frac else ("currency" if has_currency else "number"))
    return val, kind


def _fmt_xlsx_decimal(val: Decimal) -> str:
    """Clean OOXML numeric string without unnecessary trailing zeros or scientific notation."""
    if val == 0:
        return "0"
    s = format(val.normalize(), "f")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s or "0"


def _fill_xlsx(
    src: Path,
    dst: Path | None,
    values: dict[str, str],
    meta: dict | None = None,
    marks: dict | None = None,
    face: list | None = None,
) -> tuple[set[str], set[str]]:
    """marks (CRISSA_DRAFT_MARKS) = {field: {"note": footnote text, ...}}: a field in it is a worked-out or a missing value. A number cell
    keeps its number and shows the '*' through its number format (a copy of its own style; the template's styles are only appended
    to); a text cell reads 'value*'. The Notes block goes below the last row of the sheet that holds the first marked field."""
    found: set[str] = set()
    replaced: set[str] = set()
    marks = dict(marks or {}) if dst is not None else {}
    tvalues = {k: (str(v) + "*" if k in marks else v) for k, v in values.items()}      # the text a text cell shows
    key_sheet: dict[str, str] = {}
    star_s: dict[int, int | None] = {}
    typed_on = xlsx_typed_on()
    typed_cells: list[dict] = []
    has_formulas = False

    with zipfile.ZipFile(src, "r") as zin:
        if "xl/workbook.xml" not in zin.namelist():
            raise ValueError("Not a valid .xlsx template (missing xl/workbook.xml)")
        members: dict[str, bytes] = {}
        order: list[str] = []
        total_read = 0
        for info in zin.infolist():
            is_target_xml = (
                info.filename == "xl/sharedStrings.xml"
                or info.filename == "xl/workbook.xml"
                or (info.filename.startswith("xl/worksheets/") and info.filename.endswith(".xml"))
            )
            limit = MAX_XML_BYTES if is_target_xml else MAX_FILE_BYTES
            data = read_zip_member_capped(zin, info.filename, limit)
            total_read += len(data)
            if total_read > MAX_FILE_BYTES:
                raise ValueError(f"ZIP archive uncompressed size exceeds {MAX_FILE_BYTES} bytes")
            members[info.filename] = data
            order.append(info.filename)

        # Map worksheet paths -> sheet display names for review.json traceability
        sheet_names: dict[str, str] = {}
        try:
            for sname, smember in _xlsx_sheet_entries(zin):
                sheet_names[smember] = sname
        except Exception:  # noqa: BLE001
            pass

    # Pass 1: snapshot original shared strings before mutating worksheets
    orig_shared: list[str] = []
    sst_root = None
    sst_si_elems: list[ET.Element] = []
    if "xl/sharedStrings.xml" in members:
        sst_root = ET.fromstring(members["xl/sharedStrings.xml"])
        sst_si_elems = list(sst_root.findall(f"./{_S_NS}si"))
        for si in sst_si_elems:
            t_elems = list(si.iter(f"{_S_NS}t"))
            orig_shared.append("".join(el.text or "" for el in t_elems))

    try:
        pct_styles = {i for i, k in xlsx_style_kinds_from_bytes(members.get("xl/styles.xml", b"<x/>")).items() if k[0] == "pct"}
    except Exception:  # noqa: BLE001
        pct_styles = set()

    def _pct_fix(c_el, dec_val, kind, raw=""):
        """A percent-formatted cell: a bare number is PERCENT POINTS ('6.5' -> 6.50 %, '0.75' -> 0.75 %; stored 0.065 / 0.0075),
        whatever its size. A fraction is taken only when the brain said 'fraction' (kind 'fraction') or wrote the unit '%'.
        Returns (value, kind, how it was read or '')."""
        try:
            sidx = int(c_el.attrib.get("s", "-1"))
        except ValueError:
            return dec_val, kind, ""
        if sidx not in pct_styles:
            return dec_val, kind, ""
        shown = _fmt_xlsx_decimal(dec_val * 100)
        if kind == "percent":
            return dec_val, kind, "%s as written, a percent" % str(raw).strip()
        if kind == "fraction":
            return dec_val, "percent", "%s as a fraction (you said fraction) = %s %%" % (str(raw).strip(), shown)
        pts = _fmt_xlsx_decimal(dec_val)
        how = "%s as percent points = %s %%" % (str(raw).strip(), pts)
        if abs(dec_val) < 1:
            how += (" (CHECK THIS: a number under 1 is stored as %s %%, not as %s %%; if you meant %s %%, "
                    "write '%s%%' or '%s fraction')" % (pts, _fmt_xlsx_decimal(dec_val * 100), _fmt_xlsx_decimal(dec_val * 100),
                                                          _fmt_xlsx_decimal(dec_val * 100), pts))
        return dec_val / Decimal("100"), "percent", how

    # Track shared-string indices referenced as non-typed text vs converted to numeric
    sst_used_as_text: set[int] = set()
    sst_converted_numeric: set[int] = set()

    styles_box: dict = {"xml": None}

    def _star_cell(c_el, key):
        """A marked number cell: its number stays, its number format shows the '*' (a copy of the cell's own style, appended)."""
        if key not in marks:
            return
        try:
            from . import review_stamp
            sidx = int(c_el.attrib.get("s", "0"))
            if sidx not in star_s:
                if styles_box["xml"] is None:
                    added = review_stamp.ensure_styles(members)
                    order.extend(a for a in added if a not in order)
                    styles_box["xml"] = members["xl/styles.xml"].decode("utf-8")
                st, new = review_stamp.style_star_xf(styles_box["xml"], sidx)
                styles_box["xml"] = st
                members["xl/styles.xml"] = st.encode("utf-8")
                star_s[sidx] = new
            if star_s[sidx] is not None:
                c_el.attrib["s"] = str(star_s[sidx])
                marks[key]["star"] = "format"
            else:
                marks[key]["star"] = "notes only"
        except Exception:  # noqa: BLE001
            marks[key]["star"] = "notes only"

    # Pass 2: process worksheets
    for fname in order:
        if not (fname.startswith("xl/worksheets/") and fname.endswith(".xml")):
            continue
        raw_xml = members[fname]
        root = ET.fromstring(raw_xml)
        changed = False
        sname = sheet_names.get(fname, Path(fname).stem)
        for c_el in root.iter(f"{_S_NS}c"):
            f_el = c_el.find(f"{_S_NS}f")
            if f_el is not None:
                has_formulas = True
                if typed_on and dst is not None:
                    v_old = c_el.find(f"{_S_NS}v")
                    if v_old is not None:
                        c_el.remove(v_old)
                        changed = True
                continue

            ctype = c_el.attrib.get("t", "")
            ref = c_el.attrib.get("r", "")
            if ctype == "s":
                v_el = c_el.find(f"{_S_NS}v")
                if v_el is None or not (v_el.text or "").strip().isdigit():
                    continue
                idx = int(v_el.text.strip())
                if not (0 <= idx < len(orig_shared)):
                    continue
                joined = orig_shared[idx]
                if "{{" not in joined:
                    continue
                for _kk in PLACEHOLDER_RE.findall(joined):
                    key_sheet.setdefault(_kk, fname)
                m_single = SINGLE_PLACEHOLDER_RE.match(joined) if typed_on else None
                if m_single:
                    key = m_single.group(1)
                    found.add(key)
                    if key in values:
                        parsed = _parse_xlsx_number(values[key])
                        if parsed is not None:
                            dec_val, kind = parsed
                            dec_val, kind, read_as = _pct_fix(c_el, dec_val, kind, values[key])
                            replaced.add(key)
                            sst_converted_numeric.add(idx)
                            num_str = _fmt_xlsx_decimal(dec_val)
                            typed_cells.append({
                                "cell": f"{sname}!{ref}" if ref else sname,
                                "name": key,
                                "raw": values[key],
                                "numeric": int(dec_val) if dec_val == int(dec_val) else float(dec_val),
                                "kind": kind,
                                **({"read_as": read_as} if read_as else {}),
                                **({"starred": True} if key in marks else {}),
                            })
                            if dst is not None:
                                _star_cell(c_el, key)
                                # Preserve style attribute s="..." and all other attrs except t
                                c_el.attrib.pop("t", None)
                                for ch in list(c_el):
                                    c_el.remove(ch)
                                nv = ET.SubElement(c_el, f"{_S_NS}v")
                                nv.text = num_str
                                changed = True
                            continue
                sst_used_as_text.add(idx)
            elif ctype == "inlineStr":
                t_elems = list(c_el.iter(f"{_S_NS}t"))
                if not t_elems:
                    continue
                joined = "".join(el.text or "" for el in t_elems)
                if "{{" not in joined:
                    continue
                for _kk in PLACEHOLDER_RE.findall(joined):
                    key_sheet.setdefault(_kk, fname)
                m_single = SINGLE_PLACEHOLDER_RE.match(joined) if typed_on else None
                if m_single:
                    key = m_single.group(1)
                    found.add(key)
                    if key in values:
                        parsed = _parse_xlsx_number(values[key])
                        if parsed is not None:
                            dec_val, kind = parsed
                            dec_val, kind, read_as = _pct_fix(c_el, dec_val, kind, values[key])
                            replaced.add(key)
                            num_str = _fmt_xlsx_decimal(dec_val)
                            typed_cells.append({
                                "cell": f"{sname}!{ref}" if ref else sname,
                                "name": key,
                                "raw": values[key],
                                "numeric": int(dec_val) if dec_val == int(dec_val) else float(dec_val),
                                "kind": kind,
                                **({"read_as": read_as} if read_as else {}),
                                **({"starred": True} if key in marks else {}),
                            })
                            if dst is not None:
                                _star_cell(c_el, key)
                                c_el.attrib.pop("t", None)
                                for ch in list(c_el):
                                    c_el.remove(ch)
                                nv = ET.SubElement(c_el, f"{_S_NS}v")
                                nv.text = num_str
                                changed = True
                            continue
                new_text = _replace_text(joined, tvalues, found, replaced)
                if new_text != joined:
                    t_elems[0].text = new_text
                    for extra in t_elems[1:]:
                        extra.text = ""
                    changed = True
        if changed:
            members[fname] = _serialize_preserving_ns(raw_xml, root)

    # Pass 3: update sharedStrings.xml (replace text placeholders; scrub converted numeric placeholders so no {{}} remains)
    if sst_root is not None:
        sst_changed = False
        for idx, si in enumerate(sst_si_elems):
            t_elems = list(si.iter(f"{_S_NS}t"))
            if not t_elems:
                continue
            joined = orig_shared[idx]
            if "{{" not in joined:
                continue
            new_text = _replace_text(joined, tvalues, found, replaced)
            if new_text != joined:
                t_elems[0].text = new_text
                for extra in t_elems[1:]:
                    extra.text = ""
                sst_changed = True
        if sst_changed:
            members["xl/sharedStrings.xml"] = _serialize_preserving_ns(members["xl/sharedStrings.xml"], sst_root)

    # Pass 3b (CRISSA_DRAFT_MARKS): the Notes block, below the last row of the sheet of the first marked field
    if (marks or face) and dst is not None:
        try:
            from . import review_stamp
            lines = list(face or []) + [m["note"] for m in marks.values() if m.get("note")]
            sheets = [f for f in order if f.startswith("xl/worksheets/") and f.endswith(".xml")]
            target = next((key_sheet[k] for k in sorted(marks) if k in key_sheet),
                          next((key_sheet[k] for k in sorted(key_sheet)), sheets[0] if sheets else "") if face else (sheets[0] if sheets else ""))
            if lines and target in members:
                tstyle = None
                try:
                    order.extend(a for a in review_stamp.ensure_styles(members) if a not in order)
                    st, tstyle = review_stamp.style_font_xf(members["xl/styles.xml"].decode("utf-8"), bold=True)
                    members["xl/styles.xml"] = st.encode("utf-8")
                except Exception:  # noqa: BLE001
                    tstyle = None
                xml0 = members[target].decode("utf-8")
                xml1 = review_stamp.append_notes_sheet(xml0, lines, tstyle)
                if xml1 != xml0:
                    members[target] = xml1.encode("utf-8")
                    if meta is not None:
                        meta["notes_sheet"] = sheet_names.get(target, Path(target).stem)
        except Exception:  # noqa: BLE001
            pass

    # Pass 4: mark fullCalcOnLoad on xl/workbook.xml whenever formulas exist and typed mode is on
    if typed_on and has_formulas and dst is not None and "xl/workbook.xml" in members:
        from . import xlsx_fresh
        members["xl/workbook.xml"] = xlsx_fresh._set_full_calc_on_load(members["xl/workbook.xml"])

    if dst is not None:
        with zipfile.ZipFile(dst, "w", compression=zipfile.ZIP_DEFLATED) as zout:
            for fname in order:
                zout.writestr(fname, members[fname])

    recalc_info: dict = {}
    if dst is not None and typed_on and has_formulas:
        from . import xlsx_fresh
        recalc_info = xlsx_fresh.recalc_xlsx_file(dst, _read_zip_member, _xlsx_shared_strings, _xlsx_sheet_entries)

    if meta is not None:
        if typed_cells:
            meta["typed_xlsx"] = typed_cells
        if recalc_info:
            meta["recalc"] = recalc_info

    return found, replaced


def _fill_text(src: Path, dst: Path | None, values: dict[str, str]) -> tuple[set[str], set[str]]:
    found: set[str] = set()
    replaced: set[str] = set()
    raw = src.read_text(encoding="utf-8", errors="replace")
    rendered = _replace_text(raw, values, found, replaced)
    if dst is not None:
        dst.write_text(rendered, encoding="utf-8")
    return found, replaced


def _run_inner(name: str, args: dict, *, roots: list[Path] | None = None, out_dir: Path | None = None) -> str:
    if not _is_user():
        return "fill_template works only for the person who is identified here; nothing was written."
    a = args if isinstance(args, dict) else {}
    src, err = resolve_readable_file(str(a.get("template_path") or ""), roots=roots)
    if err or src is None:
        return (err or "") + (_template_list_hint(roots, str(a.get("template_path") or "")) if str(err or "").startswith("File not found") else "")
    ext = src.suffix.lower()
    if ext not in TEMPLATE_EXT:
        return f"Unsupported template type {ext!r}. Supported: {', '.join(TEMPLATE_EXT)}"

    raw_vals = a.get("values") or {}
    if not isinstance(raw_vals, dict):
        return "fill_template: values must be a JSON object mapping placeholder names to strings."
    values = {
        str(k).strip(): str(v)
        for k, v in raw_vals.items()
        if str(k).strip() and v is not None and str(v).strip() != ""
    }
    from . import review_stamp as _rs
    if _rs.marks_on() and not bool(a.get("inspect_only", False)):
        values = {k: _rs.strip_star(v)[0] for k, v in values.items()}      # a star is set by code from the field's origin, never by the writer
        values = {k: v for k, v in values.items() if v.strip()}
    inspect_only = bool(a.get("inspect_only", False))
    allow_unfilled = bool(a.get("allow_unfilled", False))

    filler = _fill_docx if ext == ".docx" else (_fill_xlsx if ext == ".xlsx" else _fill_text)
    if inspect_only:
        found, _ = filler(src, None, {})
        if _detail_on():
            LAST_DETAIL.update(ok=bool(found), inspect_only=True, template=src.name, placeholders=sorted(found))
        if not found:
            return f"Template {src.name} has no {{{{placeholder}}}} fields."
        return f"Template {src.name} placeholders ({len(found)}): " + ", ".join(sorted(found))

    out_root = out_dir.resolve() if out_dir is not None else output_dir()
    asked_name = str(a.get("output_name") or "")
    if asked_name.strip():
        from . import review_stamp as _rs_mark
        asked_name = _rs_mark.strip_mark(asked_name, "fill_template")        # b31 S108: only the review's own write puts CHECKED in a file name
    clean_note = ""
    if asked_name.strip() and not ("/" in asked_name or "\\" in asked_name or ".." in asked_name or asked_name.strip().startswith(".")):
        cleaned = clean_output_name(asked_name)
        if cleaned and cleaned != asked_name.strip():
            clean_note = f" Output name cleaned: {asked_name.strip()!r} -> {cleaned!r}."
            asked_name = cleaned
    dst, oerr = _validate_output_path(out_root, asked_name, ext)
    if oerr or dst is None:
        return oerr
    if str(os.environ.get("CRISSA_JOB_OPEN_LOOP", "0")).strip().lower() in ("1", "true", "yes", "on"):   # only the open loop's check sets a draft aside: at 0 no folder is scanned, no file renamed
        heal_asides(out_root)                                 # a kill in the middle of an earlier write is healed at the next touch
    from . import review_call, review_stamp
    review = review_call.loop_on()                        # (build 29 review loop) a filled file is born DRAFT
    if review and one_pair_on():
        # (14 Dec live run 2, CRISSA_FILL_ONE_PAIR) ONE clean pair per job: a name that ends in -DRAFT / -CHECKED has the stamp stripped
        # and DRAFT put on; a re-fill of this job's OWN draft replaces it (and its record and its CHECKED copy); a file of an earlier
        # job or one the person made keeps its place and the new one takes the collision number BEFORE the stamp (name-2-DRAFT.xlsx)
        dst = dst.with_name(review_stamp.tag_name(dst.name, "DRAFT"))
        if dst.exists() and _is_own(dst):
            _drop_pair(out_root, dst)
        elif dst.exists():
            base = review_stamp.tag_name(dst.name, "DRAFT")[: -len("-DRAFT" + dst.suffix)]
            m = re.match(r"^(.*)-(\d+)$", base)
            stem, n = (m.group(1), int(m.group(2)) + 1) if m else (base, 2)
            while any((out_root / f"{stem}-{n}-{t}{dst.suffix}").exists() for t in ("DRAFT", "CHECKED")):
                n += 1
            dst = out_root / f"{stem}-{n}-DRAFT{dst.suffix}"
    elif review and not review_stamp.tag_of(dst.name):
        dst = dst.with_name(review_stamp.tag_name(dst.name, "DRAFT"))
    if dst.exists():
        free_name = _next_free_name(out_root, dst)
        return (
            f"Refused: {dst.name} already exists in {out_root}; existing files are never overwritten. "
            f"Next free name: {free_name}"
        )

    pre_found, _r0 = filler(src, None, {})
    values, taken, unused = map_values(values, set(pre_found))        # the brain's facts by the template's real names
    notes = key_notes(taken, unused, set(pre_found))
    if _BLANK_OK["set"]:
        for _k in sorted(_BLANK_OK["set"] & set(pre_found)):       # a remark field written empty: a value of '' is its value, not a missing one
            if not str(values.get(_k) or "").strip():
                values[_k] = ""
    if not allow_unfilled:
        pre_found, pre_replaced = filler(src, None, values)
        pre_missing = sorted(pre_found - pre_replaced)
        if pre_missing:
            return (
                f"Nothing written: {len(pre_missing)} of {len(pre_found)} placeholder(s) have no value: "
                f"{', '.join(pre_missing)}. Supply a value for each (use 'Not stated' when absent from the "
                f"documents) and call fill_template again, or pass allow_unfilled=true to write a partial copy."
                + notes
            )

    fill_meta: dict = {}
    if review and origin_check_on():
        fill_meta["origins"] = origins_of(values, pre_found)
    marks: dict = {}
    if review and _rs.marks_on() and (fill_meta.get("origins") or _TALK_EDITED["set"] or _OPEN_ROWS["set"]):
        try:
            marks = _marks_plan(values, fill_meta["origins"], pre_found, str(a.get("template_path") or ""), roots)
        except Exception:  # noqa: BLE001
            marks = {}
    face = list(_FACE["set"] or []) if review else []        # a redline read as accepted: said in the file's Notes block
    face_read = list(face)
    if review and _NOT_READ["set"] and _NOT_READ["note"]:
        face = face + [_NOT_READ["note"]]                       # S100 mend 1 point 6: the papers not read, named in the Notes block
    if ext == ".xlsx":
        found, replaced = _fill_xlsx(src, dst, values, meta=fill_meta, marks=marks, face=face)
    else:
        found, replaced = filler(src, dst, {k: (v + "*" if k in marks else v) for k, v in values.items()} if marks else values)
        if (marks or face) and dst.exists():
            try:
                dst.write_bytes(_rs.add_notes_bytes(dst.read_bytes(), ext, face + [m["note"] for m in marks.values()]))
            except Exception:  # noqa: BLE001
                pass
    if marks:
        fill_meta["marks"] = marks
    if face_read:
        fill_meta["read_as"] = face_read
    _OWN[str(dst)] = (time.time(), _epoch())
    missing = sorted(found - replaced)
    stamp_note = ""
    banner = ""
    if review:
        stamp_note, banner = _draft_it(dst, src, values, replaced, fill_meta=fill_meta)
    if _detail_on():
        LAST_DETAIL.update(ok=True, written=True, template=src.name, output=dst.name, filled=len(replaced),
                           found=len(found), missing=missing, banner=banner,
                           fields=[dict({"name": k, "value": values[k]}, **_blank_src(k, values), **_mark_keys(k, values, fill_meta)) for k in sorted(replaced) if k in values])
    msg = f"Wrote {dst} (filled {len(replaced)} of {len(found)} placeholder(s): {', '.join(sorted(replaced)) or 'none'})."
    if fill_meta.get("typed_xlsx"):
        msg += f" Typed {len(fill_meta['typed_xlsx'])} numeric cell(s)."
        how = [f"{t['name']}: {t['read_as']}" for t in fill_meta["typed_xlsx"] if t.get("read_as")]
        if how:
            msg += " Percent cells read: " + "; ".join(how) + "."
    recalc = fill_meta.get("recalc") or {}
    if recalc.get("engine") == "refused":
        msg += f" Recalc refused: {recalc.get('reason', 'outside link detected')}."
    elif recalc.get("recalculated"):
        msg += f" Recalculated {recalc.get('cells', 0)} formula cell(s) ({recalc.get('engine')})."
    if missing:
        msg += f" Still unfilled: {', '.join(missing)}."
    msg += notes + clean_note
    return msg + stamp_note


_GUESS_NOISE = {"template", "templates"}
_SCAN_CAP = 3000


def _tokens(s: str) -> set:
    return {t for t in re.findall(r"[a-z0-9]+", str(s or "").lower()) if t not in _GUESS_NOISE}


def _template_files(roots=None) -> list:
    """[(name as list_documents prints it, relative to its folder, path)] for every file fill_template can take, in the allowed folders."""
    from .local_docs import _allowed_roots
    out: list = []
    seen = 0
    for root in (roots if roots is not None else _allowed_roots()):
        root = Path(root)
        if not root.is_dir():
            continue
        for p in sorted(root.rglob("*")):
            seen += 1
            if seen > _SCAN_CAP:
                return out
            try:
                rel = p.relative_to(root)
            except ValueError:
                continue
            if any(part.startswith(".") for part in rel.parts):
                continue
            if p.is_file() and p.suffix.lower() in TEMPLATE_EXT:
                out.append((rel.as_posix(), p))
    return out


def _template_list_hint(roots=None, guess: str = "") -> str:
    """When the template path was wrong: answer with the templates that DO exist (names relative to the documents folder, the
    nearest first, at most five) so the next call is right. If ONE file holds every word of the guessed name (same extension) its exact
    name is given to use as it is: nothing is substituted here, the call is made again with that name."""
    import difflib
    try:
        files = _template_files(roots)
        if not files:
            return " No template file is in the documents folder yet: list_documents shows what is there; templates are files with {{fields}} in them."
        g = str(guess or "").strip()
        gtok, gext = _tokens(Path(g).stem), Path(g).suffix.lower()
        gnorm = " ".join(sorted(gtok))

        def score(item):
            rel, _p = item
            name = Path(rel).stem
            r = difflib.SequenceMatcher(None, gnorm, " ".join(sorted(_tokens(name)))).ratio() if gnorm else 0.0
            r += 0.3 * (len(gtok & _tokens(name)) / max(1, len(gtok)))
            r += 0.3 if "template" in rel.lower() else 0.0
            r += 0.1 if gext and Path(rel).suffix.lower() == gext else 0.0
            return -r
        ranked = sorted(files, key=score)
        full = [rel for rel, _p in files if gtok and gtok <= _tokens(Path(rel).stem) and (not gext or Path(rel).suffix.lower() == gext)]
        out = ""
        if len(full) == 1:
            out += (f" Use exactly: {full[0]} (the only file whose name holds every word of {g!r}; it was NOT substituted, "
                    "call fill_template again with this exact name; inspect_only=true lists its fields first).")
        out += " Templates in the documents folder (nearest first): " + "; ".join(rel for rel, _p in ranked[:5])
        out += "." + (f" ({len(files) - 5} more: list_documents shows them.)" if len(files) > 5 else "")
        return out + " Use a name from this list exactly, with inspect_only=true to see its real field names."
    except Exception:  # noqa: BLE001
        return ""


def _norm_key(k: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(k or "").lower()).strip("_")


def _same_meaning(a: str, b: str) -> bool:
    """The one label-meaning rule of the judge (review_call._concepts / _per_unit): every concept of the shorter name is in the
    longer one, both name at least one, and both are per-unit or both are not. No second table."""
    from . import review_call
    ca, cb = review_call.concepts(a), review_call.concepts(b)
    if not ca or not cb or not (ca <= cb or cb <= ca):
        return False
    return review_call.per_unit(a) == review_call.per_unit(b)


def map_values(values: dict, found: set) -> tuple[dict, list, dict]:
    """Take the brain's facts to the template's real names. (mapped values, taken [(sent, field, how)], unused {sent: [nearest fields]}).
    A name that differs only by case, braces or separators is the field. A name that means exactly ONE free field by the judge's meaning
    rule is taken, and said so; a name that means none or more than one is NOT used and the candidates are returned."""
    import difflib
    if not found:
        return dict(values), [], {}
    mapped = {k: v for k, v in values.items() if k in found}
    taken: list = []
    by_norm = {}
    for f in found:
        by_norm.setdefault(_norm_key(f), []).append(f)
    pending = []
    for k, v in values.items():
        if k in found:
            continue
        hit = by_norm.get(_norm_key(k)) or []
        if len(hit) == 1 and hit[0] not in mapped:
            mapped[hit[0]] = v
            taken.append((k, hit[0], "same name, other spelling"))
        else:
            pending.append(k)
    free = sorted(f for f in found if f not in mapped)
    cands = {k: [f for f in free if _same_meaning(_norm_key(k), f)] for k in pending}
    claims: dict = {}
    for k, c in cands.items():
        for f in c:
            claims.setdefault(f, []).append(k)
    unused: dict = {}
    for k in pending:
        c = cands[k]
        if len(c) == 1 and claims[c[0]] == [k]:
            mapped[c[0]] = values[k]
            taken.append((k, c[0], "same meaning"))
        else:
            near = c or difflib.get_close_matches(k, free, n=3, cutoff=0.4) or \
                [f for f in free if _norm_key(k) in f or f in _norm_key(k)][:3]
            unused[k] = near[:4]
    return mapped, taken, unused


def key_notes(taken: list, unused: dict, found: set) -> str:
    """Plain words: which sent names were filled into which field, which were NOT used, and the real field names."""
    out = ""
    if taken:
        out += " Taken by meaning: " + "; ".join(f"{k} was filled into {f} ({how})" for k, f, how in taken) + "."
    if unused:
        out += " NOT used (they match no single field): " + "; ".join(
            f"{k}" + (f" (could mean: {', '.join(n)})" if n else "") for k, n in sorted(unused.items())) + "."
        names = sorted(found)
        if len(names) <= 30:
            out += f" Real fields: {', '.join(names)}."
        else:
            near = sorted({n for ns in unused.values() for n in ns})
            out += (f" Nearest real fields: {', '.join(near)}." if near else "") + " inspect_only=true lists all of them."
    return out


def unknown_key_hint(values: dict, found: set, template: str = "") -> str:
    """Plain hint for supplied keys that match no placeholder (kept for callers): the names meaning one field are taken, the rest are named."""
    _m, taken, unused = map_values(values, set(found))
    return key_notes(taken, unused, set(found)) if (taken or unused) else ""


def _label_of(key: str, labels: dict) -> str:
    lab = " ".join(str((labels or {}).get(key) or "").split())
    return lab or (key.replace("_", " ").replace(".", " ").strip().capitalize() or key)


_ARG_WORDS = {"noi": "NOI", "value": "value", "cap_rate_pct": "cap rate %", "annual_debt_service": "annual debt service",
              "equity_invested": "equity invested", "principal": "loan", "annual_rate_pct": "rate %", "years": "years", "months": "months",
              "io_months": "interest-only months", "after_months": "months after", "rate_pct": "rate %", "cash_flows": "cash flows",
              "loan_amount": "loan", "max_ltv_pct": "max LTV %", "min_dscr": "min DSCR", "total_distributions": "total distributions",
              "min_debt_yield_pct": "min debt yield %"}


def _calc_words(args: dict) -> str:
    """The calculation's inputs in words and plain figures: 'NOI 552,800, value 9,600,000, annual debt service 461,049.04'; an expr is its expression."""
    from . import review_call
    a = args if isinstance(args, dict) else {}
    if str(a.get("action") or "") == "expr":
        return review_call._commas(str(a.get("expression") or ""))[:120]
    out = []
    for k in review_call._INPUT_KEYS.get(str(a.get("action") or ""), ()):
        v = a.get(k)
        if v in (None, ""):
            continue
        out.append("%s %s" % (_ARG_WORDS.get(k, k.replace("_", " ")), review_call._commas("/".join(map(str, v)) if isinstance(v, (list, tuple)) else v)))
    return ", ".join(out)[:160]


def _worked_note(label: str, value: str, calcs: list, units: list) -> str:
    """'* Cash on cash: worked out, not stated in the documents: <the calculation and its inputs> gives 2.731%. Inputs: 552,800 in
    t12.xlsx, T-12!B30; ...'. Every input is named with the document place that states it, or with the earlier calculation that gives it."""
    import json
    from . import review_call
    want = [t for t in review_call.numbers(value) if not review_call._year(t[2])]
    hit, said = [], set()
    for c in reversed(calcs):
        same = json.dumps(c.get("args") or {}, sort_keys=True, default=str)
        if same in said:                 # the same sum run again (a job re-run in one sitting) is named once
            continue
        outs = review_call.numbers(str(c.get("result") or ""))
        ins_ = review_call.calc_inputs(c.get("args") or {})
        if any(review_call._match(a, d, r, x, xd, xr) for a, d, r in want for x, xd, xr in outs) and not any(
                review_call._match(a, d, r, x, xd, xr) for a, d, r in want for x, xd, xr in ins_):     # it GIVES the figure; it does not merely use it
            hit.append(c)
            said.add(same)
        if len(hit) >= 2:
            break
    if not hit and review_call.worked_note_sentence_on() and not review_call._is_figure(value):
        note = _worked_note_sentence(label, want, calcs, units)         # (b30 12-23, C4) a sentence quotes its inputs: name each calculation
        if note:
            return note
    if not hit:
        return "* %s: worked out, not stated in the documents (from figures the documents state)." % label
    parts, ins = [], []
    seen = set()
    for c in reversed(hit):
        args = c.get("args") or {}
        what = " ".join(str(args.get("label") or args.get("action") or "calculation").split())[:60]
        expr = _calc_words(args)
        parts.append("%s%s" % (what, (": " + expr) if expr else ""))
        for v, d, raw in review_call.calc_inputs(args):
            if abs(v) in review_call.UNIT_CONSTANTS and float(v).is_integer():
                continue
            if raw in seen:
                continue
            seen.add(raw)
            u = review_call.find_number(v, d, units, raw)
            shown = review_call._commas(raw) if re.fullmatch(r"\d{4,}(?:\.\d+)?", str(raw)) else raw
            if u:
                ins.append("%s in %s, %s" % (shown, u["file"], u["place"]))
                continue
            earlier = next((e for e in calcs if e is not c and any(review_call._match(v, d, raw, x, xd, xr)
                                                                   for x, xd, xr in review_call.numbers(str(e.get("result") or "")))), None)
            ins.append("%s from the calculation %s" % (shown, " ".join(str((earlier.get("args") or {}).get("label") or "above").split())[:40])
                       if earlier else "%s (no document place found)" % shown)
    return "* %s: worked out, not stated in the documents: %s gives %s. Inputs: %s." % (
        label, "; ".join(parts), value, "; ".join(ins[:8]) or "none")


def _worked_note_sentence(label: str, want: list, calcs: list, units: list) -> str:
    """(b30 12-23, C4; CRISSA_WORKED_NOTE_SENTENCE) The note of a worked-out SENTENCE: each recorded calculation whose RESULT stands in the
    sentence (three at most, a repeat once) with the figure it gives, then every input with the place that states it, a document's place
    before the form's own text. '' when no calculation's result is in the sentence (the plain note stands)."""
    import json
    from . import review_call
    docs_first = [u for u in units if not u.get("form")] + [u for u in units if u.get("form")]
    parts, ins, seen, said = [], [], set(), set()
    for c in calcs:
        args = c.get("args") or {}
        same = json.dumps(args, sort_keys=True, default=str)
        if same in said:
            continue
        outs = review_call.numbers(str(c.get("result") or ""))
        given = next((x for a, d, r in want for x, xd, xr in outs if review_call._match(a, d, r, x, xd, xr)), None)
        if given is None:
            continue
        shown = next((xr for a, d, r in want for x, xd, xr in outs if review_call._match(a, d, r, x, xd, xr)), "")
        said.add(same)
        what = " ".join(str(c.get("label") or args.get("label") or args.get("action") or "calculation").split())[:60]
        expr = _calc_words(args)
        shown = review_call._commas(shown) if re.fullmatch(r"\d{4,}(?:\.\d+)?", str(shown)) else shown
        parts.append("%s%s gives %s" % (what, (": " + expr) if expr else "", shown))
        for v, d, raw in review_call.calc_inputs(args):
            if abs(v) in review_call.UNIT_CONSTANTS and float(v).is_integer():
                continue
            if raw in seen:
                continue
            seen.add(raw)
            u = review_call.find_number(v, d, docs_first, raw)
            show_in = review_call._commas(raw) if re.fullmatch(r"\d{4,}(?:\.\d+)?", str(raw)) else raw
            ins.append("%s in %s, %s" % (show_in, u["file"], u["place"]) if u else "%s (no document place found)" % show_in)
        if len(parts) >= 3:
            break
    if not parts:
        return ""
    return "* %s: worked out, not stated in the documents: %s. Inputs: %s." % (label, "; ".join(parts), "; ".join(ins[:8]) or "none")


def _calc_gives(value: str, calcs: list) -> bool:
    """A recorded calculation GIVES this figure (it is in the result, and not merely one of the inputs)."""
    from . import review_call
    want = [t for t in review_call.numbers(value) if not review_call._year(t[2])]
    for c in calcs:
        outs = review_call.numbers(str(c.get("result") or ""))
        ins_ = review_call.calc_inputs(c.get("args") or {})
        if any(review_call._match(a, d, r, x, xd, xr) for a, d, r in want for x, xd, xr in outs) and not any(
                review_call._match(a, d, r, x, xd, xr) for a, d, r in want for x, xd, xr in ins_):
            return True
    return False


def _marks_plan(values: dict, origins: dict, found, template: str, roots) -> dict:
    """(CRISSA_DRAFT_MARKS) {field: {kind: worked | missing, note}} for the fields whose value is NOT a figure a document states: a value
    the job worked out (origin 'calculation') and a field with no answer ('none'). Code decides it from the origins, never the brain."""
    from . import review_ledger
    todo = {k: o for k, o in (origins or {}).items() if o in ("calculation", "none") and k in found and str(values.get(k) or "").strip()}
    # THE EVIDENCE DECIDES, NOT THE LABEL (12-19, both rehearsals: the coverage ratio came labelled 'document' because the memo states
    # ANOTHER ratio; the file wrote the worked-out one with no star and the check held it): a single figure that no document read states
    # and that a recorded calculation gives is worked out, whatever its origin says. The same reading the check does.
    try:
        from . import review_call
        snap0 = review_ledger.snapshot()
        calcs0 = list(snap0["calcs"])
        units0, _n0 = review_call.source_units(list(snap0["reads"]), None)
        for k in found:
            v = str(values.get(k) or "").strip()
            if k in todo or not v or not calcs0 or not review_call._is_figure(v):
                continue
            n, dd, raw = review_call.numbers(v)[0]
            u = review_call.find_number(n, dd, units0, raw, non_ocr_only=True, label=k)
            if not u and float(n).is_integer() and "$" not in raw and "%" not in raw:
                u = review_call.count_of_rows(n, units0, k)
            if not u and _calc_gives(v, calcs0):
                todo[k] = "calculation"
    except Exception:  # noqa: BLE001 - never worse than the label alone
        pass
    talk = {k: d for k, d in (_TALK_EDITED["set"] or {}).items() if k in found and str(values.get(k) or "").strip()}
    opened = {k: n for k, n in (_OPEN_ROWS["set"] or {}).items() if k in found}      # an empty cell keeps its note: every answer stays in the file
    if not todo and not talk and not opened:
        return {}
    labels: dict = {}
    try:
        from . import job_chain
        labels = job_chain.field_labels(template, roots)
    except Exception:  # noqa: BLE001
        labels = {}
    calcs: list = []
    units: list = []
    if "calculation" in todo.values():
        try:
            from . import review_call
            snap = review_ledger.snapshot()
            calcs = list(snap["calcs"])
            units, _n = review_call.source_units(list(snap["reads"]), None)
        except Exception:  # noqa: BLE001
            pass
    out: dict = {}
    for k in sorted(todo, key=lambda x: (todo[x] != "calculation", x)):
        lab = _label_of(k, labels)
        if todo[k] == "calculation":
            try:
                note = _worked_note(lab, str(values[k]), calcs, units)
            except Exception:  # noqa: BLE001
                note = "* %s: worked out, not stated in the documents." % lab
            out[k] = {"kind": "worked", "note": note, "label": lab}
        else:
            out[k] = {"kind": "missing", "label": lab,
                      "note": "* %s: Not stated: no document read for this job gives it." % lab}
    for k, day in sorted(talk.items()):                    # b31 talk-refill: a cell a conversation turn changed on the job's list says so
        lab = _label_of(k, labels)
        out[k] = {"kind": "talk", "label": lab, "note": "* %s: changed in conversation on %s; the job wrote the other rows." % (lab, day)}
    for k, note in sorted(opened.items()):                  # the check after the open loop: starred, with the answers in plain words
        lab = _label_of(k, labels)
        out[k] = {"kind": "open", "label": lab, "note": "* %s: %s" % (lab, note)}
    for k, own in (_ITEM_NOTES["set"] or {}).items():        # the open loop: the brain's own source and work, beside the kit's own note
        if k in out:
            out[k]["note"] = out[k]["note"].rstrip() + " (" + own[:300] + ")"
    return out


def _mark_keys(k: str, values: dict, fill_meta) -> dict:
    """The record keys of a marked field: starred, mark (worked out | missing), footnote, shown. {} for an unmarked one."""
    m = ((fill_meta or {}).get("marks") or {}).get(k)
    if not m:
        return {}
    out = {"starred": True, "mark": m["kind"], "footnote": m["note"], "shown": str(values.get(k)) + "*"}
    if m.get("star"):
        out["star_how"] = m["star"]
    return out


def _draft_it(dst: Path, src: Path, values: dict, replaced: set, fill_meta: dict | None = None) -> tuple[str, str]:
    """(note for the result line, banner text): the DRAFT stamp inside the file, and the record file beside it."""
    from . import review_call, review_ledger, review_stamp
    note = ""
    try:
        data, where = review_stamp.stamp_bytes(dst.read_bytes(), dst.suffix, review_stamp.DRAFT_TEXT)
        dst.write_bytes(data)            # our own file, written a moment ago: the stamp goes in the same bytes
    except Exception as exc:  # noqa: BLE001
        where = "not stamped inside (%s)" % type(exc).__name__
    try:
        snap = review_ledger.snapshot()
        import time
        rec = {"template": src.name, "template_path": str(src), "output": dst.name, "status": "DRAFT", "made_at": time.time(), "reviews": 0,
               "fields": [dict({"name": k, "value": values[k]}, **({"origin": (fill_meta or {}).get("origins", {}).get(k)}
                                                              if (fill_meta or {}).get("origins", {}).get(k) else {}),
                               **_blank_src(k, values), **_mark_keys(k, values, fill_meta))
                          for k in sorted(replaced) if k in values],
               "reads": snap["reads"], "calcs": snap["calcs"], "deal": snap.get("deal", ""), "deals": snap.get("deals", [])}
        if (fill_meta or {}).get("marks"):
            rec["marks"] = {"on": True, "notes": [m["note"] for m in fill_meta["marks"].values()],
                            **({"notes_sheet": fill_meta["notes_sheet"]} if fill_meta.get("notes_sheet") else {})}
        if fill_meta:
            if fill_meta.get("typed_xlsx"):
                rec["typed_xlsx"] = fill_meta["typed_xlsx"]
            if fill_meta.get("recalc"):
                rec["recalc"] = fill_meta["recalc"]
        if _READERS["set"]:
            rec["readers"] = [dict(r) for r in _READERS["set"]]
        if _CLAUSE_SHOWN["set"]:
            rec["clause_shown"] = {k: list(v) for k, v in _CLAUSE_SHOWN["set"].items()}
        if _LATER_EFFECT["set"]:
            rec["later_effect"] = [dict(r) for r in _LATER_EFFECT["set"]]
        if _LATER_UNJUDGED["set"]:
            rec["later_effect_unjudged"] = [dict(r) for r in _LATER_UNJUDGED["set"]]
        if _SUBJECT_PAIRS["set"]:
            rec["later_effect_subject"] = _SUBJECT_PAIRS["set"]["later_effect_subject"]
            if _SUBJECT_PAIRS["set"]["row_card_subject"]:
                rec["row_card_subject"] = _SUBJECT_PAIRS["set"]["row_card_subject"]
                if _SUBJECT_PAIRS["set"]["row_card_subject_cost"] is not None:
                    rec["row_card_subject_cost"] = _SUBJECT_PAIRS["set"]["row_card_subject_cost"]
            if _SUBJECT_PAIRS["set"]["later_effect_subject_cost"] is not None:
                rec["later_effect_subject_cost"] = _SUBJECT_PAIRS["set"]["later_effect_subject_cost"]
            if _SUBJECT_PAIRS["set"]["limit_source_subject_would"]:
                rec["limit_source_subject_would"] = _SUBJECT_PAIRS["set"]["limit_source_subject_would"]
        if _ROW_CARD["set"]:
            rec["row_card"] = _ROW_CARD["set"]["row_card"]
            rec["row_card_unjudged"] = _ROW_CARD["set"]["row_card_unjudged"]
            if _ROW_CARD["set"]["row_card_cost"] is not None:
                rec["row_card_cost"] = _ROW_CARD["set"]["row_card_cost"]
        if _LIMIT_DIRECTION["set"]:
            rec["limit_direction"] = _LIMIT_DIRECTION["set"]["limit_direction"]
            rec["limit_direction_unjudged"] = _LIMIT_DIRECTION["set"]["limit_direction_unjudged"]
            if _LIMIT_DIRECTION["set"]["limit_direction_cost"] is not None:
                rec["limit_direction_cost"] = _LIMIT_DIRECTION["set"]["limit_direction_cost"]
        if _ABSENCE["set"]:
            rec["absence_asked"] = _ABSENCE["set"]["absence_asked"]
            rec["absence_unjudged"] = _ABSENCE["set"]["absence_unjudged"]
            rec["absence_judged"] = _ABSENCE["set"]["absence_judged"]
            if _ABSENCE["set"]["absence_cost"] is not None:
                rec["absence_cost"] = _ABSENCE["set"]["absence_cost"]
        if (fill_meta or {}).get("read_as"):
            rec["read_as"] = list(fill_meta["read_as"])
        if _LIMIT_CONTRADICTED["set"]:
            rec["limit_contradicted"] = [dict(r) for r in _LIMIT_CONTRADICTED["set"]]
        if _LIMIT_SOURCE["set"]:
            rec["limit_source"] = [dict(r) for r in _LIMIT_SOURCE["set"]]
        if _MADE_BY["set"]:
            rec["made_by"] = _MADE_BY["set"]
        if _NOT_READ["set"]:
            rec["not_read"] = [dict(r) for r in _NOT_READ["set"]]      # S100 mend 1 point 6: the review cannot stamp CHECKED while this is set
        if _FIXNOTES["removed"]:
            rec["fix_removed"] = list(_FIXNOTES["removed"])
        if _FIXNOTES["stale"]:
            rec["stale_rows"] = list(_FIXNOTES["stale"])
        if _PAPERS["set"]:
            rec["papers"] = list(_PAPERS["set"])                      # b31 S108: data only; read by the road's fix-round start
        if _TYPED_VERDICT["set"]:
            rec["typed_verdict"] = dict(_TYPED_VERDICT["set"])
        import json
        with open(review_call.record_path(dst), "x", encoding="utf-8") as f:
            json.dump(rec, f, indent=1)
        WRITTEN.update(name=dst.name, out_dir=str(dst.parent))
        _CALL.wrote = True
        note = (f" It is a DRAFT (stamp: {where}). The check of every figure runs by itself right after this line and its "
                "result follows; say plainly that the file is a draft until it is checked.")
        mk = (fill_meta or {}).get("marks") or {}
        if mk:
            w = [m["label"] for k, m in mk.items() if m["kind"] == "worked" and k in replaced]
            n = [m["label"] for k, m in mk.items() if m["kind"] == "missing" and k in replaced]
            if w:
                note += (" STARRED (worked out, not stated in the documents): " + ", ".join(w[:6]) +
                         ". Say of each, in a few words and once per reply, that it is worked out and not stated in the documents.")
            if n:
                note += " NOT STATED* (name each with what is missing: no document gives it): " + ", ".join(n[:6]) + "."
        _un = sorted(k for k, o in ((fill_meta or {}).get("origins") or {}).items() if o == "untraced" and k in replaced)
        if _un:
            note += (" NO SOURCE: the figure of " + ", ".join("%s (%s)" % (k, values.get(k)) for k in _un[:8]) +
                     " is in no document read and no calculation made for this job. Say so plainly to the User; read the document that "
                     "gives it, or run calculate on it, then fill again under the same name.")
    except Exception:  # noqa: BLE001
        note = " It is a DRAFT (no record file could be written, so it cannot be checked)."
    return note, review_stamp.DRAFT_TEXT


def run(name: str, args: dict, *, roots: list[Path] | None = None, out_dir: Path | None = None) -> str:
    """One call. Never raises; every return path passes through cap_tool_output (D-5)."""
    LAST_DETAIL.clear()
    WRITTEN.clear()
    _CALL.stash, _CALL.wrote = [], False                     # this call's own list; no other call's is touched
    try:
        raw = _run_inner(name, args, roots=roots, out_dir=out_dir)
    except Exception as exc:  # noqa: BLE001
        raw = f"fill_template stopped: {exc}"
    finally:
        _settle_stash(bool(getattr(_CALL, "wrote", False)))      # written: the set-aside files go; any failure (or a stop): they are put back
    return cap_tool_output(raw, MAX_RESULT_CHARS)
