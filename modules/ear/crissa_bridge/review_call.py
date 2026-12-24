"""review_deliverable (build 29, the review loop): a deterministic, local check of a filled DRAFT, then CHECKED or not.

THE SHAPE (his words 12-14: 'good review loops', 'impartial judge on all deliverables', 'stamp draft ... have the reviewer
remove that stamp once approved'; ruled by the foreman: THREE STAMP LEVELS): DRAFT (as written, born so by fill_template) /
CHECKED (this tool: every filled figure traced to its source, every sum re-run, nothing left unfilled; with the blind sub
on, it found nothing either) / APPROVED (a person; NOT BUILT, the third level is his).

WHAT IT DOES, no brain, no network, stdlib only:
  1  reads the draft's own record (<draft>.review.json, written by fill_template): every field and value, the sources
     this job read and the calculations it ran;
  2  re-opens the sources THROUGH THE SAME RULES as read_document (allowlisted folders, blocked names, the Privacy / Office
     gate in display_call): a figure is TRACED when its number (normalised: $, commas, %, x, K / M / B, 'million') is found
     in a source place (file + page | sheet!cell | line), or is the output of a recorded calculation that the calculator's
     own code re-runs to the same line AND whose inputs are traced themselves (a source number, an earlier traced result,
     or a unit constant such as 12 or 100);
  3  flags: NOT TRACED, MISMATCH (a calculation that no longer re-runs to its record), PLACEHOLDER left in the file, a
     TOTAL that does not re-add (a 'Total' row against the numbers above it, per column, in a sheet / table);
  4  one verdict. All clear and the loop on: a NEW file name-CHECKED.ext (the DRAFT stamp swapped for 'CHECKED <date> - N
     figures traced', a record file beside it); the draft stays. Any flag: no CHECKED copy; the result lists the flags and
     the bridge takes the sheet off the screen.
Plain text fields (names, prose) are listed and traced when found, never a flag by themselves; a figure INSIDE a text field
(three or more digits, a decimal, %, $) must trace. The blind sub (CRISSA_REVIEW_SUB, default 0) covers prose.
"""
from __future__ import annotations

import datetime
import json
import os
import re
import threading
import urllib.request
import zipfile
from pathlib import Path

from . import review_ledger, review_stamp
from .calculate_call import strip_round_fact
from .home import HOME
from .local_docs import (USER_LEVELS, _read_zip_member, _xlsx_shared_strings, _xlsx_sheet_entries, cap_tool_output,
                         extract_document_text, resolve_readable_file)

NAME = "review_deliverable"
LOOP_ENV = "CRISSA_REVIEW_LOOP"
SUB_ENV = "CRISSA_REVIEW_SUB"
OCR_GATE_ENV = "CRISSA_REVIEW_OCR_GATE"
SOURCES_TAB_ENV = "CRISSA_SOURCES_TAB"
PDF_EXPORT_ENV = "CRISSA_REVIEW_PDF_EXPORT"
MAX_RESULT_CHARS = 4000
MAX_UNITS = 6000
def _pdf_max_pages(env=None) -> int:
    """(b30) Pages of one PDF the judge and the helpers read: 400 by default (a 100-page offering memo is read whole; it was 80).
    CRISSA_PDF_MAX_PAGES sets it (1 to 2000)."""
    e = os.environ if env is None else env
    try:
        return max(1, min(2000, int(str(e.get("CRISSA_PDF_MAX_PAGES", "400")).strip() or "400")))
    except ValueError:
        return 400


MAX_PDF_PAGES = _pdf_max_pages()
SUB_MAX_CHARS = 24000
SUB_MAX_FIGURES = 5
SUB_TIMEOUT_S = 90
UNIT_CONSTANTS = {1, 2, 3, 4, 6, 10, 12, 24, 30, 52, 100, 360, 365, 1000}      # a divisor / a percent / a calendar number
_PLACEHOLDER = re.compile(r"\{\{\s*[A-Za-z0-9_.-]+\s*\}\}")

TOOL = {
    "type": "function",
    "function": {
        "name": NAME,
        "description": (
            "Check a filled DRAFT deliverable in the outputs folder, locally and exactly: every filled figure is traced to a "
            "passage you read (file and place) or to a calculation you ran, sums are re-added, placeholders left are found. "
            "All clear = a new file marked CHECKED is written beside the draft (the draft stays). A failure lists what to "
            "fix. Call it on every file fill_template wrote, before you say the file is done. Works only for the identified User."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "deliverable": {"type": "string", "description": "The draft's file name, as the fill returned it"},
                "export_pdf": {"type": "boolean", "description": "Optional: export a sibling PDF of the CHECKED file via LibreOffice (never overwrites)"},
            },
            "required": ["deliverable"],
        },
    },
}
GLOSS = "review_deliverable (trace every filled figure to its source, re-add sums, write the CHECKED copy)"

_ASKER = {"level": None, "voice": False}
LAST_DETAIL: dict = {}
_TRUST = threading.local()           # (build 30) the judge's worker thread runs for the User who queued it: set by trusted()
_RUN_LOCK = threading.RLock()


def _flag(name: str, default: str) -> bool:
    return str(os.environ.get(name, default)).strip().lower() not in ("0", "false", "no", "off", "")


def loop_on(env=None) -> bool:
    """(CRISSA_REVIEW_LOOP, default 1; 0 = as before: no -DRAFT name, no stamp, no record, no review tool)."""
    e = os.environ if env is None else env
    return str(e.get(LOOP_ENV, "1")).strip().lower() not in ("0", "false", "no", "off")


def derived_on(env=None) -> bool:
    """(CRISSA_REVIEW_DERIVED, default 0 = as before: a figure worked out by hand is flagged until the calculator has made it;
    1 = a figure that is the difference or the sum of two figures the file already traces is checked by code and traced as that)."""
    e = os.environ if env is None else env
    return str(e.get("CRISSA_REVIEW_DERIVED", "0")).strip().lower() in ("1", "true", "yes", "on")


def scratch_calc_on(env=None) -> bool:
    """(CRISSA_REVIEW_SCRATCH_CALC, default 1; 0 = as before: every untraced calculation input is a flag)."""
    e = os.environ if env is None else env
    return str(e.get("CRISSA_REVIEW_SCRATCH_CALC", "1")).strip().lower() not in ("0", "false", "no", "off", "")


def calc_used_by_unstated_on(env=None) -> bool:
    """(CRISSA_REVIEW_CALC_USED_BY_UNSTATED, default 1; 0 = as before: a calculation with an input in no source is a flag when ANY figure of
    the file equals one of its figures). 1 = it is a flag only when a figure that NO document states by itself equals one of them."""
    e = os.environ if env is None else env
    return str(e.get("CRISSA_REVIEW_CALC_USED_BY_UNSTATED", "1")).strip().lower() not in ("0", "false", "no", "off", "")


def period_product_label_on(env=None) -> bool:
    """(CRISSA_REVIEW_PERIOD_PRODUCT_LABEL, default 1; 0 = as before: any per-period word in a row's words makes the place per-unit)."""
    e = os.environ if env is None else env
    return str(e.get("CRISSA_REVIEW_PERIOD_PRODUCT_LABEL", "1")).strip().lower() not in ("0", "false", "no", "off", "")


def copied_mode(env=None) -> str:
    """(CRISSA_REVIEW_COPIED, default 'report'; '1' = a field that only repeats the template's own text in its row holds the file;
    'report' = the record says copied_would and nothing is held; '0' = off). Returns 'on' | 'report' | 'off'."""
    e = os.environ if env is None else env
    v = str(e.get("CRISSA_REVIEW_COPIED", "report")).strip().lower()
    if v in ("0", "false", "no", "off"):
        return "off"
    return "on" if v in ("1", "true", "yes", "on") else "report"


def template_source_mode(env=None) -> str:
    """(CRISSA_REVIEW_TEMPLATE_NOT_SOURCE, default 'report'; the record's OWN template is never evidence of what a document says).
    '1' = its places are not sources; 'report' = counted as before, a note says so and the record names the fields that rest on it
    alone (template_source_would); '0' = off. Returns '1' | 'report' | '0'."""
    e = os.environ if env is None else env
    v = str(e.get("CRISSA_REVIEW_TEMPLATE_NOT_SOURCE", "report")).strip().lower()
    if v in ("0", "false", "no", "off"):
        return "0"
    return "1" if v in ("1", "true", "yes", "on") else "report"


def worked_note_sentence_on(env=None) -> bool:
    """(CRISSA_WORKED_NOTE_SENTENCE, default 1; 0 = as before: a worked-out SENTENCE gets the plain note). The footnote of a sentence names
    each calculation whose result stands in it, with both places of its inputs. It holds nothing."""
    e = os.environ if env is None else env
    return str(e.get("CRISSA_WORKED_NOTE_SENTENCE", "1")).strip().lower() not in ("0", "false", "no", "off", "")


def standard_met_mode(env=None) -> str:
    """(CRISSA_REVIEW_STANDARD_MET, default 'report'; a gap worked from the row's own standard figure when a document states that same
    figure itself). '1' = the file stays a DRAFT with the flag; 'report' = the record names the fields (standard_met_would); '0' = off.
    Returns '1' | 'report' | '0'."""
    e = os.environ if env is None else env
    v = str(e.get("CRISSA_REVIEW_STANDARD_MET", "report")).strip().lower()
    if v in ("0", "false", "no", "off"):
        return "0"
    return "1" if v in ("1", "true", "yes", "on") else "report"


def meaning_mode(env=None) -> str:
    """(CRISSA_REVIEW_MEANING, default '0'; 'report' = in the judge's background check ONLY, a fresh chat is asked whether each number of a
    worked-out sentence is the thing the sentence says; the answer is recorded and holds nothing). Returns 'report' | '0'."""
    e = os.environ if env is None else env
    return "report" if str(e.get("CRISSA_REVIEW_MEANING", "0")).strip().lower() == "report" else "0"


def sub_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(SUB_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def ocr_gate_mode(env=None) -> str:
    """Kill switch CRISSA_REVIEW_OCR_GATE (default '1' = enforce: an OCR-only figure never clears CHECKED alone;
    'report' = note only; '0'/'off' = disabled)."""
    e = os.environ if env is None else env
    v = str(e.get(OCR_GATE_ENV, "1")).strip().lower()
    if v in ("0", "false", "no", "off"):
        return "off"
    if v in ("report", "report-only", "warn"):
        return "report"
    return "on"


def sources_tab_on(env=None) -> bool:
    """Kill switch CRISSA_SOURCES_TAB (default 1; 0 = omit the Sources tab / appendix on CHECKED files)."""
    e = os.environ if env is None else env
    return str(e.get(SOURCES_TAB_ENV, "1")).strip().lower() not in ("0", "false", "no", "off", "")


def pdf_export_on(env=None) -> bool:
    """Kill switch CRISSA_REVIEW_PDF_EXPORT (default 0; 1 = export sibling PDF on CHECKED deliverables)."""
    e = os.environ if env is None else env
    return str(e.get(PDF_EXPORT_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def on(env=None) -> bool:
    from . import template_fill
    return loop_on(env) and template_fill.on(env)


def tools() -> list:
    return [TOOL] if on() else []


def handles(name: str) -> bool:
    return on() and str(name or "") == NAME


def note_asker(level, user_voice) -> None:
    _ASKER["level"], _ASKER["voice"] = level, bool(user_voice)


def _is_user() -> bool:
    from . import job_trust                       # build 30: a background job runs for the User who started it
    return bool(getattr(_TRUST, "on", False)) or job_trust.on() or (_ASKER["level"] in USER_LEVELS and bool(_ASKER["voice"]))


class trusted:
    """(build 30, the judge) `with review_call.trusted():` the calls in this thread count as the identified User's. Only the
    judge's worker uses it, and only for a job a User turn queued (judge_call.enqueue_for checks that)."""

    def __enter__(self):
        _TRUST.on = True
        return self

    def __exit__(self, *a):
        _TRUST.on = False
        return False


def take_detail() -> dict:
    d = dict(LAST_DETAIL)
    LAST_DETAIL.clear()
    return d


# ------------------------------------------------------------------ numbers
_MULT = {"k": 1e3, "thousand": 1e3, "m": 1e6, "mm": 1e6, "million": 1e6, "b": 1e9, "bn": 1e9, "billion": 1e9}
_NUM = re.compile(r"(?<![\w.])(\()?\s*(-)?\s*\$?\s*(\d[\d,]*(?:\.\d+)?|\.\d+)\s*(%|x\b|mm\b|bn\b|million\b|billion\b|thousand\b|[kmb]\b)?",
                  re.I)


# 12-23: brackets right after the number's own words only restate it ('one hundred and twenty (120) days', 'three (3) years'): no negative
_WORDS_BEFORE = re.compile(r"\b(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|"
                           r"seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|million|"
                           r"billion)[\s-]*$", re.I)
# 12-23 (CRISSA_NUM_WORDS_UNIT_BRACKET): ... and up to two plain words after them ('two million dollars ($2,000,000)')
_WORDS_UNIT_BEFORE = re.compile(_WORDS_BEFORE.pattern[:-len(r"[\s-]*$")] + r"(?:[\s-]+[a-z]+){0,2}[\s-]*$", re.I)


def num_words_unit_bracket_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("CRISSA_NUM_WORDS_UNIT_BRACKET", "1")).strip().lower() not in ("0", "false", "no", "off", "")


def _numbers_pos(text: str):
    """[(value, decimals shown, raw, start, end)] for every number in a text (positions in the text)."""
    out = []
    for m in _NUM.finditer(str(text or "")):
        digits = m.group(3).replace(",", "")
        try:
            v = float(digits)
        except ValueError:
            continue
        dec = len(digits.split(".")[1]) if "." in digits else 0
        suf = (m.group(4) or "").lower()
        if suf in _MULT:
            v *= _MULT[suf]
            dec = dec - (len(str(int(_MULT[suf]))) - 1)          # $9.6M shows 10^5: precision -5 (can be negative)
        if m.group(2) or (m.group(1) and suf != "%" and ")" in str(text)[m.end():m.end() + 2]
                          and not (_WORDS_UNIT_BEFORE if num_words_unit_bracket_on() else _WORDS_BEFORE).search(
                              str(text)[max(0, m.start() - 40):m.start()])):
            v = -v
        out.append((v, dec, m.group(0).strip().lstrip("( "), m.start(3), m.end()))
    return out


def numbers(text: str) -> list[tuple[float, int, str]]:
    """[(value, decimals shown, raw)] for every number in a text; $ , ( ) % x K M B million are read, not kept."""
    return [(v, d, raw) for v, d, raw, _s, _e in _numbers_pos(text)]


def numbers_pos(text: str):
    """Public (b30 saycheck): the check's own number reader, with positions: [(value, decimals shown, raw, start, end)]."""
    return _numbers_pos(text)


def year_like(raw: str) -> bool:
    """Public (b30 saycheck): a 4-digit year is not a figure."""
    return _year(raw)


def _same(a: float, ad: int, b: float, bd: int) -> bool:
    """a (shown to ad decimals) is b (shown to bd decimals): equal, or one is the other rounded to the shorter one."""
    if abs(a - b) <= 1e-9 * max(1.0, abs(a), abs(b)):
        return True
    d = min(ad, bd)
    coarse = a if ad <= bd else b
    if abs(coarse) < 10 * 10 ** (-d):               # the coarser side keeps two significant digits ('0' or '5' vouch for nothing)
        return False
    return d < max(ad, bd) and round(a, d) == round(b, d) and abs(a - b) <= 0.5 * 10 ** (-d) + 1e-12


def rounds_to(a: float, ad: int, b: float, bd: int) -> bool:
    """Public (b30 saycheck): the check's rounding rule, `_same`: a (shown to ad decimals) is b (shown to bd), equal or rounded to the shorter."""
    return _same(a, ad, b, bd)


def _is_figure(value: str) -> bool:
    """The whole value is one number expression (a figure field)."""
    t = str(value or "").strip()
    ns = numbers(t)
    return len(ns) == 1 and re.sub(r"[\s$,()%\-.\dxXkKmMbB]|million|billion|thousand|bn|mm", "", t, flags=re.I) == ""


def _year(raw: str) -> bool:
    return bool(re.fullmatch(r"(?:19|20)\d\d", raw))


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(s or "").lower()).strip()


# ------------------------------------------------------------------ source places
def _xlsx_cells(path: Path, sheet: str = "") -> list[tuple[str, str]]:
    """[(Sheet!A1, text)] of one workbook's cells, recalculated values as read_document shows them."""
    from . import xlsx_fresh
    out: list[tuple[str, str]] = []
    with zipfile.ZipFile(path, "r") as zf:
        entries = _xlsx_sheet_entries(zf)
        shared = _xlsx_shared_strings(zf)
        fresh = xlsx_fresh.fresh_values(path, zf, entries, shared, _read_zip_member, _xlsx_shared_strings, _xlsx_sheet_entries)
        import xml.etree.ElementTree as ET
        S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
        for sname, member in entries:
            if sheet and sname.lower() != sheet.lower() and not (sheet.isdigit() and entries[int(sheet) - 1][0] == sname):
                continue
            root = ET.fromstring(_read_zip_member(zf, member))
            for c in root.iter(S + "c"):
                ref = c.attrib.get("r", "")
                t = c.attrib.get("t", "")
                v = c.find(S + "v")
                val = ""
                if t == "s" and v is not None and v.text is not None:
                    i = int(v.text)
                    val = shared[i] if 0 <= i < len(shared) else ""
                elif t == "inlineStr":
                    val = "".join(x.text or "" for x in c.iter(S + "t"))
                elif v is not None and v.text is not None:
                    val = v.text
                    k = (sname, ref.upper())
                    if fresh and k in fresh.get("overrides", {}):
                        val = fresh["overrides"][k]
                if val != "":
                    out.append(("%s!%s" % (sname, ref), str(val)))
            if len(out) > MAX_UNITS:
                break
    return out


def _col_no(col: str) -> int:
    n = 0
    for ch in str(col).upper():
        n = n * 26 + ord(ch) - 64
    return n


def units_of(path: Path, ev: dict | None = None) -> list[dict]:
    """Places in one file: [{file, place, text}]. pdf: a page each; xlsx: a cell each; others: a line each.
    (b30 T8) an old .xls: the cells of its fenced, converted copy (the intake's rule), named as the .xls; refused there = raised."""
    ev = ev or {}
    ext = path.suffix.lower()
    name = path.name
    out: list[dict] = []
    if ext == ".xls":
        from . import intake
        act, why, rp = intake.gate(path)
        if act != "read" or rp is None:
            raise ValueError(why or "refused at intake")
        try:
            return [dict(u, file=name) for u in units_of(rp, ev)]
        finally:
            intake.cleanup(rp, path)
    if ext == ".xlsx":
        cells = _xlsx_cells(path, str(ev.get("sheet") or ""))
        rows: dict[tuple, list[str]] = {}
        heads: dict[tuple, str] = {}
        lefts: dict[tuple, list[tuple[int, str]]] = {}
        for place, text in cells:
            sh, _, ref = place.rpartition("!")
            col, rn = re.sub(r"\d", "", ref), re.sub(r"\D", "", ref)
            lefts.setdefault((sh, rn), []).append((_col_no(col), text))
            rows.setdefault((sh, rn), []).append(text)
            if (sh, col) not in heads and not numbers(text):
                heads[(sh, col)] = text                         # the column's first words: its heading
        for place, text in cells:
            sh, _, ref = place.rpartition("!")
            col, rn = re.sub(r"\d", "", ref), re.sub(r"\D", "", ref)
            out.append({"file": name, "place": place, "text": text,
                        "ctx": " ".join(rows[(sh, rn)]) + " " + heads.get((sh, col), ""),
                        "head": heads.get((sh, col), ""),
                        "left": " ".join(t for c, t in lefts[(sh, rn)] if c < _col_no(col))})
        return out
    if ext == ".pdf":
        ps, pe = ev.get("page_start"), ev.get("page_end")
        text, _m = extract_document_text(path, page_start=int(ps) if ps else None, page_end=int(pe) if pe else None)
        first = int(ps) if ps else 1
        if "--- Page " in text:
            for m in list(re.finditer(r"--- Page (\d+)(\s*\[OCR\])?\s*---\n(.*?)(?=\n--- Page \d+(?:\s*\[OCR\])?\s*---|\Z)", text,
                                      re.S))[:MAX_PDF_PAGES]:
                pno, ocr_tag, body = m.group(1), (m.group(2) or "").strip(), m.group(3)
                is_ocr = bool(ocr_tag) or "[OCR]" in body
                place = "page %s [OCR]" % pno if is_ocr else "page %s" % pno
                out.append({"file": name, "place": place, "text": body, "ocr": is_ocr})
        else:
            for i, pg in enumerate(text.split("\f")[:MAX_PDF_PAGES]):
                if pg.strip():
                    is_ocr = "[OCR]" in pg
                    out.append({"file": name, "place": "page %d%s" % (first + i, " [OCR]" if is_ocr else ""),
                                "text": pg, "ocr": is_ocr})
        return out
    text, _m = extract_document_text(path)
    for i, ln in enumerate(text.splitlines(), 1):
        if ln.strip():
            out.append({"file": name, "place": "line %d" % i, "text": ln, "ocr": "[OCR]" in ln})
        if len(out) > MAX_UNITS:
            break
    return out


def _in_file_skill_ledger(rp: Path) -> bool:
    """The file skill keeps one small ledger of every file it wrote (path + inode); a file in it is hers."""
    try:
        from . import file_skill_call
        e = file_skill_call._ledger().get(str(rp))
        if not e:
            return False
        st = rp.stat()
        return e.get("ino") == st.st_ino and e.get("dev") == st.st_dev
    except Exception:  # noqa: BLE001
        return False


def _is_own_output(p: Path) -> bool:
    """A file she wrote is never a source. Decided by PROVENANCE, never by the name (a seller's 'Offer-DRAFT.pdf' is evidence):
    her record file beside it (<name>.review.json: every fill, checked copy and approved copy has one), the file skill's
    written-ledger, or a place inside her outputs folder."""
    try:
        rp = p.resolve()
    except OSError:
        return False
    if record_path(rp).is_file() or _in_file_skill_ledger(rp):
        return True
    try:
        from .local_docs import _outputs_dir
        out = _outputs_dir()
        return rp == out or out in rp.parents
    except Exception:  # noqa: BLE001
        return False


def source_units(reads: list[dict], roots=None, template_path: str = "") -> tuple[list[dict], list[str]]:
    """The places of every file this job read (once each per read request); (units, notes).
    template_path (12-23, CRISSA_REVIEW_TEMPLATE_NOT_SOURCE): the record's own template; with the switch at 1 it is no source, at report it is
    counted, its places tagged form=True, and a note says so."""
    units: list[dict] = []
    notes: list[str] = []
    seen = set()
    form_mode, form_path = "0", None
    if str(template_path or "").strip():
        form_mode = template_source_mode()
        try:
            form_path = Path(str(template_path)).expanduser().resolve() if form_mode != "0" else None
        except OSError:
            form_path = None
    for ev in reads:
        key = (ev.get("path"), ev.get("sheet"), ev.get("page_start"), ev.get("page_end"))
        if key in seen:
            continue
        seen.add(key)
        p, err = resolve_readable_file(str(ev.get("path") or ""), roots=roots, read_outputs=True)
        if err or p is None:
            notes.append("source %s not reopened: %s" % (ev.get("path"), str(err)[:80]))
            continue
        if _is_own_output(p):
            notes.append("source %s not counted: it is her own output / draft, never evidence" % p.name)
            continue
        is_form = False
        try:
            is_form = form_path is not None and p.resolve() == form_path
        except OSError:
            pass
        if is_form:
            notes.append("source %s is the form itself (the record's own template), %s" % (
                p.name, "not counted as evidence" if form_mode == "1" else "counted for now (report only)"))
            if form_mode == "1":
                continue
        try:
            got = units_of(p, ev)
            units.extend([dict(u, form=True) for u in got] if is_form else got)
        except Exception as exc:  # noqa: BLE001
            notes.append("source %s not read: %s" % (p.name, type(exc).__name__))
    return units[:MAX_UNITS * 4], notes


def _match(v: float, d: int, raw: str, s: float, sd: int, sraw: str) -> bool:
    """THE TRACE RULE (tight): the same number, or the same number rounded to the shorter one's own displayed precision
    ($9.6M and 9,600,000; 6.5 and 6.50), or a PERCENT against its decimal (6.5% in a memo, 0.065 in a cell; office files
    store percents as decimals), compared at the same precision: v / 100 against s, to two more decimals. Nothing looser.
    CAN WRONGLY ACCEPT: a 6.5% in a memo against an unrelated 0.065 (a ratio, a rate of something else) that is in a source;
    a rounded figure whose source is a different quantity with the same leading digits (9.6M against 9,640,000 of another line)."""
    if _same(v, d, s, sd):
        return True
    vp, sp = "%" in raw, "%" in sraw
    if vp and not sp and _same(v / 100.0, d + 2, s, sd):
        return True
    if sp and not vp and _same(v, d, s / 100.0, sd + 2):
        return True
    # 12-23: brackets round a figure of the WRITTEN value are forgiven ('three months of fees ($54,000)' against the fact 54000:
    # prose brackets or an accounting negative, the notation cannot say which). The reader made it negative with no minus in its raw
    # text; it is traced once more by its size. A SOURCE's accounting negative still needs a negative value; a minus is never forgiven.
    # CAN WRONGLY ACCEPT: a bracketed loss in a memo against a source that states the same amount as a gain.
    if v < 0 and "-" not in raw and s > 0:
        return _match(-v, d, raw + "-", s, sd, sraw)
    return False


def _unit_is_ocr(u: dict) -> bool:
    return bool(u.get("ocr")) or "[OCR]" in str(u.get("place") or "") or "[OCR]" in str(u.get("text") or "")


# THE LABEL CHECK (b30 item 3): a figure is cleared only by words that mean what the FIELD means.
# A phrase of the templates' own labels is read as ONE concept first; then each word belongs to exactly ONE group (no word
# sits in two, so a group can never pull in another's words); a generic word (rate, amount, total, price, value, date,
# annual, number ...) names no concept and never clears a figure alone.
_PHRASES = [
    ("net operating income", "noi"), ("debt service coverage", "dscr"), ("debt service", "debtservice"),
    ("loan to value", "ltv"), ("loan to cost", "ltc"), ("debt yield", "debtyield"), ("cap rate", "cap"),
    ("interest rate", "interest"), ("purchase price", "price"), ("sale price", "price"), ("sales price", "price"),
    ("asking price", "price"), ("equity multiple", "equitymultiple"),
]
_SYN = [
    {"price", "purchase", "asking", "consideration", "acquisition", "sale"},
    {"noi"},
    {"cap", "capitalization", "capitalisation"},
    {"loan", "debt", "mortgage", "principal", "financing", "borrow", "borrowed"},
    {"ltv", "leverage", "loantovalue"},
    {"dscr", "coverage"},
    {"debtservice"},
    {"rent", "rental", "lease"},
    {"interest", "coupon"},
]
_GROUP = {w: i for i, g in enumerate(_SYN) for w in g}
GENERIC_WORDS = {"rate", "amount", "total", "price", "value", "date", "annual", "number", "sum", "pct", "percent", "usd",
                 "net", "gross", "the", "and", "for", "from", "per", "with", "est", "new", "all", "yearly", "monthly"}


def _label_words(s: str) -> list:
    t = " ".join(re.sub(r"[^a-z]+", " ", str(s or "").lower()).split())
    for ph, tok in _PHRASES:
        t = re.sub(r"\b%s\b" % ph, tok, t)
    return [w for w in t.split() if len(w) >= 3]


def _concepts(s: str) -> set:
    """The meanings a label names: its group number, or the word's own first four letters; generic words name none."""
    out = set()
    for w in _label_words(s):
        if w in _GROUP:
            out.add(("g", _GROUP[w]))
        elif not any(g.startswith(w) for g in GENERIC_WORDS):      # 'tot' is a short 'total': generic too
            out.add(("w", w[:4]))
    return out


_PER_UNIT = re.compile(r"\bper[\s_]+(?:unit|sf|sqft|sq|square|key|door|bed|room|acre|month|mo)\b|/\s*(?:sf|sqft|unit|key|door|mo)\b|"
                       r"\b(?:psf|psy|monthly)\b", re.I)


def _per_unit(s: str) -> bool:
    """A PER-UNIT measure (per unit / SF / key / door / month, psf, monthly): a different measure from a whole-deal figure."""
    return bool(_PER_UNIT.search(str(s or "").replace("_", " ")))


_PERIOD_W = r"(?:months?|mos?|weeks?|quarters?|years?|days?|payments?|installments?|periods?)"
_TIMES = r"(?:(?<![A-Za-z])x(?![A-Za-z])|[\u00d7*])"
_PRODUCT_HEAD = re.compile(r"(?<![\w.,])\d[\d,]*(?:\.\d+)?\s*(?:%s\s*)?%s\s*[A-Za-z$(\d]" % (_PERIOD_W, _TIMES), re.I)   # 12 months x ..., 12 x ...
_PRODUCT_TAIL = re.compile(r"(?:^|[\s)A-Za-z])%s\s*\d[\d,]*(?:\.\d+)?\s*(?:%s)?\s*$" % (_TIMES, _PERIOD_W), re.I)                # ... x 12, x 12 months


def _explanation_spans(s: str) -> list:
    """The spans of a row title that EXPLAIN it: everything after the first ':' and every '( )'."""
    out = []
    i = s.find(":")
    if i >= 0:
        out.append((i, len(s)))
    out += [(m.start(), m.end()) for m in re.finditer(r"\([^()]*\)", s)]
    return out


def _product_spans(s: str) -> list:
    return [(a, b) for a, b in _explanation_spans(s) if _PRODUCT_HEAD.search(s[a:b]) or _PRODUCT_TAIL.search(s[a:b])]


def period_product_explained(s: str) -> bool:
    """(CRISSA_REVIEW_PERIOD_PRODUCT_LABEL) True when a row title EXPLAINS the figure as a count of periods times a per-period thing, in
    words of its own after a ':' or inside '( )': '12 months x Year 1 monthly fee', '3 months x ...', '12 x monthly rent', '... x 12'.
    Only this shape. 'Rent per month', 'Base rent (monthly)', 'Rent: monthly', 'Cap: 12 months' (no times) are not it.
    WHAT IT CAN WRONGLY ACCEPT: a row that says '12 months x' while the cell in fact holds the monthly number (the sheet's title is
    taken at its word); and a monthly figure that shares a row with such a title (the title is the row's, not the cell's). Number words
    ('twelve months x') are not read."""
    return period_product_label_on() and bool(_product_spans(str(s or "")))


def _drop_period_product(s: str) -> str:
    """The row title without its product explanation (the per-period word there belongs to the explanation, not to the figure)."""
    s = str(s or "")
    if not period_product_label_on():
        return s
    for a, b in sorted(_product_spans(s), reverse=True):
        s = s[:a] + " " + s[b:]
    return s


concepts = _concepts          # the one meaning rule, public: template_fill takes the brain's field names to the template's by it
per_unit = _per_unit


def _label_ok(label: str, ctx: str, *, skip_pu: bool = False, ctx_pu: bool | None = None) -> bool:
    """The number's own words (its line / row) carry a MEANING of the field's label; an unlabelled field or a bare number passes.
    A field with no specific word at all ('Total') needs every word of its label in the line.
    ctx_pu: whether the place is per-unit, when the caller knows it better than the joined words (a row title's product explanation
    removed, the column heading kept); skip_pu: leave the per-unit test out (only to find what it alone refuses)."""
    lw, cw = _label_words(label), _label_words(ctx)
    if not lw or not cw:
        return True
    if not skip_pu and _per_unit(label) != (_per_unit(_drop_period_product(ctx)) if ctx_pu is None else ctx_pu):
        return False                                   # a per-unit line clears only a per-unit field, and the other way round
    want = _concepts(label)
    if want:
        return bool(want & _concepts(ctx))
    return all(any(c.startswith(w) or w.startswith(c) for c in cw) for w in lw)


def _ctx_of(u: dict, sraw: str) -> str:
    if u.get("ctx"):
        return u["ctx"]
    lines = str(u.get("text") or "").splitlines() or [""]
    for i, ln in enumerate(lines):
        if sraw and sraw in ln:
            return (lines[i - 1] + " " if i else "") + ln if str(u.get("place", "")).startswith("page") else ln
    return str(u.get("text") or "")


# THE FIGURE'S KIND (b30 12-18, checker): the label check judges the figure's OWN place, never the whole line or row.
# Cause of the false flags on a correct fill ('rentable_sqft = 21,600' sat beside 'Rentable Area' and under a 'SqFt' heading): the
# old rule read the whole line / row, found '/ Unit', '/ SF' or 'MONTHLY' ANYWHERE in it, called the place per-unit and refused.
# A figure has a kind read from the words right around it and its column heading: an area in square feet, a count of units, money,
# a percent. A field has a kind read from its name. Same kind = cleared; a different known kind = never cleared.
_AREA_W = re.compile(r"\b(?:sq\.?\s?ft\.?|sqft|sf|rsf|gsf|nsf|gla|sqm|square\s+(?:feet|foot|footage|meters?)|area|floor\s+area)\b", re.I)
_AREA_AFTER = re.compile(r"^\s*(?:rentable\s+|net\s+|gross\s+)?(?:sq\.?\s?ft\.?|sqft|sf|rsf|gsf|nsf|square\s+(?:feet|foot|footage))\b", re.I)
_COUNT_AFTER = re.compile(r"^\s*(?:of\s+\d[\d,]*\s+)?(?:units?|keys?|doors?|beds?|rooms?|apartments?|suites?)\b", re.I)
_COUNT_W = re.compile(r"\b(?:units?|keys?|doors?|beds?|rooms?|apartments?|count|number\s+of)\b", re.I)
_MONEY_W = re.compile(r"\b(?:price|rent|rental|loan|noi|cap|rate|cost|value|tax|taxes|income|expenses?|egi|debt|service|equity|fee|"
                      r"payment|payments|revenue|proceeds|principal|interest|reserve|insurance|capex|budget|noi|per)\b", re.I)
_PCT_W = re.compile(r"\b(?:occupancy|vacancy|percent|pct|ltv|dscr|ltc|yield|margin|multiple|coverage|ratio)\b", re.I)
_LOT_W = re.compile(r"\b(?:lot|land|site|parcel|acre|acres|acreage)\b", re.I)
_DELIM = re.compile(r"[|;\n]")


def _label_kind(label: str) -> str:
    t = str(label or "").replace("_", " ")
    if _per_unit(t) or _MONEY_W.search(t):
        return "money"
    if _PCT_W.search(t):
        return "pct"
    if _AREA_W.search(t):
        return "area"
    if _COUNT_W.search(t):
        return "count"
    return "other"


def _local_text(u: dict, start: int, end: int) -> tuple[str, str]:
    """(before, after): the words just before and just after one number in its own place, cut at a bar, a semicolon, a line end
    or the next number; for a spreadsheet cell, its column heading + the text cells to its left."""
    t = str(u.get("text") or "")
    if "head" in u or "left" in u:
        own = " ".join(("%s %s" % (t[:start], t[end:])).split())     # a cell that says '91.67% Occupied' is labelled by its own words
        if _label_words(_NUM.sub(" ", own)):
            return "", own
        return ("%s %s" % (u.get("left") or "", u.get("head") or "")).strip(), ""
    pre = t[max(0, start - 70):start]
    pre = _DELIM.split(pre)[-1]
    nums = list(_NUM.finditer(pre))
    if nums:
        pre = pre[nums[-1].end():]
    post = _DELIM.split(t[end:end + 40])[0]
    nxt = _NUM.search(post)
    if nxt:
        post = post[:nxt.start()]
    return pre.strip(), post.strip()


def _fig_kind(u: dict, raw: str, start: int, end: int) -> str:
    r = str(raw)
    if "$" in r or "$" in str(u.get("text") or "")[max(0, start - 3):start]:
        return "money"
    if "%" in r:
        return "pct"
    if re.search(r"\dx$", r, re.I):
        return "ratio"
    t = str(u.get("text") or "")
    after = t[end:end + 30]
    if _AREA_AFTER.match(after):
        return "area"
    if _COUNT_AFTER.match(after):
        return "count"
    head = str(u.get("head") or "").replace("_", " ")
    if head and re.fullmatch(r"\s*(?:sq\.?\s?ft\.?|sqft|sf|rsf|gsf|nsf|gla|square\s+(?:feet|foot|footage)|(?:rentable\s+|net\s+|gross\s+)?area)\s*", head, re.I):
        return "area"
    if head and re.fullmatch(r"\s*(?:units|unit\s+count|number\s+of\s+units|keys|doors|beds|rooms)\s*", head, re.I):
        return "count"
    pre, _post = _local_text(u, start, end)
    if "head" not in u and re.search(r"(?:area|size|square\s+(?:feet|footage)|sq\.?\s?ft\.?|sf)\s*[:=\-]?\s*$", pre, re.I):
        return "area"
    if "head" not in u and re.search(r"(?:units?|keys|doors)\s*[:=\-]?\s*$", pre, re.I):
        return "count"
    return "plain"


def _kind_verdict(label: str, u: dict, raw: str, start: int, end: int):
    """True (same kind: cleared), False (a different known kind: never cleared), None (no kind to judge by: the words decide)."""
    lk, fk = _label_kind(label), _fig_kind(u, raw, start, end)
    pre, post = _local_text(u, start, end)
    if lk == "area":
        if fk in ("money", "pct", "ratio", "count"):
            return False
        if fk == "area":
            return not (_LOT_W.search("%s %s" % (pre, u.get("left") or "")) and not _LOT_W.search(label.replace("_", " ")))
        return None
    if lk == "count":
        if fk in ("money", "pct", "ratio", "area"):
            return False
        return True if fk == "count" else None
    if lk in ("money", "pct") and fk in ("area", "count"):
        return False
    if lk == "other" and fk == "area" and _LOT_W.search(pre) and not _LOT_W.search(label.replace("_", " ")):
        return False
    return None


def _cell_per_unit(u: dict, start: int, end: int) -> bool | None:
    """Per-unit-ness of a spreadsheet cell judged by its row title's words (product explanation removed) and its column heading,
    kept apart so the heading is never part of the explanation. None when the cell has no title explained as a product."""
    t = str(u.get("text") or "")
    if not ("head" in u or "left" in u) or not period_product_explained(str(u.get("left") or "")):
        return None
    if _label_words(_NUM.sub(" ", " ".join(("%s %s" % (t[:start], t[end:])).split()))):
        return None                                      # the cell's own words label it
    return _per_unit("%s %s" % (_drop_period_product(str(u.get("left") or "")), u.get("head") or ""))


def _label_fits(label: str, u: dict, raw: str, start: int, end: int, sraw: str, skip_pu: bool = False) -> bool:
    v = _kind_verdict(label, u, raw, start, end)
    if v is not None:
        return v
    pre, post = _local_text(u, start, end)
    local = ("%s %s" % (pre, post)).strip()
    if _label_words(local):
        return _label_ok(label, local, skip_pu=skip_pu, ctx_pu=_cell_per_unit(u, start, end))   # the figure's own words decide (per-unit included)
    return _label_ok(label, _ctx_of(u, sraw), skip_pu=skip_pu)          # no words of its own: the label sits on the line before / the whole row


def per_unit_only_place(label: str, units: list[dict], value: float, dec: int, raw: str = ""):
    """(unit, its words) of the first place holding exactly this number whose words share the label's meaning and that is refused ONLY
    by the per-unit test; None when there is none."""
    for u in units:
        for v, d, sraw, st, en in _numbers_pos(u["text"]):
            if _match_exact(value, dec, raw, v, d, sraw) and not _label_fits(label, u, raw, st, en, sraw) \
                    and _label_fits(label, u, raw, st, en, sraw, skip_pu=True):
                return u, _where_label(u, value, dec, raw)
    return None


# A figure NAMED FOR A DOCUMENT is traced in that document (checker 12-18: 'rent_roll_actual_annual_rent' = the memo's $831,000 was
# cleared; the rent roll says $792,000). Only when that kind of document was among the sources read: a workbook that is simply
# called 'Harbor.xlsx' still answers to a field that says 'rent roll' by its words.
_SRC_QUAL = [(re.compile(r"\brent[ _]?roll\b", re.I), re.compile(r"rent[ _]?roll", re.I)),
             (re.compile(r"\bt[ _-]?12\b|\btrailing\b", re.I), re.compile(r"t[ _-]?12|trailing", re.I)),
             (re.compile(r"\b(?:om|offering|memo|memorandum)\b", re.I), re.compile(r"offering|memo|(?:^|[^a-z])om(?:[^a-z]|$)", re.I)),
             (re.compile(r"\bterm[ _]?sheet\b", re.I), re.compile(r"term[ _]?sheet", re.I))]


def _source_qualifiers(label: str, units: list[dict], docs_only: bool = False) -> list:
    """docs_only (a text field's headline figure): only the named DOCUMENTS count; 't12' is a basis, the words may cite another source."""
    t = str(label or "").replace("_", " ")
    out = []
    for i, (lab_re, src_re) in enumerate(_SRC_QUAL):
        if docs_only and i == 1:
            continue
        if lab_re.search(t) and any(src_re.search("%s %s" % (u.get("file", ""), u.get("place", ""))) for u in units):
            out.append(src_re)
    return out


def _match_exact(v: float, d: int, raw: str, s: float, sd: int, sraw: str) -> bool:
    """The very same number (a percent against its decimal included), no rounding."""
    close = lambda a, b: abs(a - b) <= 1e-9 * max(1.0, abs(a), abs(b))  # noqa: E731
    if close(v, s):
        return True
    vp, sp = "%" in raw, "%" in sraw
    return (vp and not sp and close(v / 100.0, s)) or (sp and not vp and close(v, s / 100.0))


def same_figure(v: float, d: int, raw: str, s: float, sd: int, sraw: str) -> bool:
    """Public (b30 saycheck): the check's TRACE RULE, `_match`, for a spoken figure against one source figure."""
    return _match(v, d, raw, s, sd, sraw)


def find_number(value: float, dec: int, units: list[dict], raw: str = "", *, non_ocr_only: bool = False, label: str = "",
                qualify: str = "", strict: bool = False) -> dict | None:
    """Prefer a non-OCR unit when one matches; return an OCR unit only when non_ocr_only=False and no non-OCR hit exists.
    label (b30): when given, the number must sit beside words that fit the field's label ('Loan Amount' never clears 'Purchase Price');
    the words are the figure's OWN (its kind and its neighbours), not the whole line."""
    ocr_hit = None
    quals = _source_qualifiers(label or qualify, units, docs_only=not label) if (label or qualify) else []
    for u in units:
        is_ocr = _unit_is_ocr(u)
        if non_ocr_only and is_ocr:
            continue
        if quals and not all(q.search("%s %s" % (u.get("file", ""), u.get("place", ""))) for q in quals):
            continue
        for v, d, sraw, st, en in _numbers_pos(u["text"]):
            if (_match_exact if strict else _match)(value, dec, raw, v, d, sraw):
                if label and not _label_fits(label, u, raw, st, en, sraw):
                    continue
                if not is_ocr:
                    return u
                if ocr_hit is None:
                    ocr_hit = u
                break
    return None if non_ocr_only else ocr_hit


def count_of_rows(n, units: list[dict], label: str = "") -> dict | None:
    """A COUNT of rows is a figure with its own kind: n is traced when a source table has n cells of the same word in one column
    (22 rows say 'Occupied') and the field's / calculation's own words name that word, or n data rows (the label then names rows /
    units / count). Returns {file, place} of the column, or None. Nothing looser: 23 is no count of any column here."""
    try:
        n = int(n)
    except (TypeError, ValueError):
        return None
    if n < 2:
        return None
    lw = [w for w in re.sub(r"[^a-z]+", " ", str(label).lower()).split() if len(w) >= 4]
    cols: dict[tuple, dict] = {}
    for u in units:
        place = str(u.get("place") or "")
        if "!" not in place or numbers(u["text"]):
            continue
        sh, _, ref = place.rpartition("!")
        col = re.sub(r"\d", "", ref)
        c = cols.setdefault((u["file"], sh, col), {"words": {}, "rows": 0, "head": str(u.get("head") or "")})
        c["words"][u["text"].strip().lower()] = c["words"].get(u["text"].strip().lower(), 0) + 1
    for (f, sh, col), c in cols.items():
        for word, k in c["words"].items():
            if k == n and word != str(c["head"]).strip().lower() and any(word.startswith(w[:4]) or w.startswith(word[:4]) for w in lw if len(word) >= 4):
                return {"file": f, "place": "%s!%s (%d rows of '%s')" % (sh, col, k, word)}
        rows = sum(c["words"].values()) - c["words"].get(str(c["head"]).strip().lower(), 0)
        if rows == n and re.search(r"\b(?:units?|rows?|count|keys?|doors?|number)\b", str(label).replace("_", " "), re.I):
            return {"file": f, "place": "%s!%s (%d rows)" % (sh, col, rows)}
    return None


# ------------------------------------------------------------------ calculations
def rerun(args: dict) -> str:
    """The calculator's own code on the recorded arguments (the same line the job got); '' when it cannot run."""
    from . import calculate_call as C
    saved = dict(C._ASKER)
    C._ASKER["level"], C._ASKER["voice"] = sorted(USER_LEVELS)[0], True
    C.no_round_fact(True)
    try:
        return str(C._run_inner("calculate", dict(args)))
    except Exception as exc:  # noqa: BLE001
        return "ERROR %s" % type(exc).__name__
    finally:
        C.no_round_fact(False)
        C._ASKER.update(saved)
        C.LAST_DETAIL.clear()


_INPUT_KEYS = {
    "cap_rate": ("noi", "value", "cap_rate_pct", "annual_debt_service", "equity_invested"),
    "mortgage": ("principal", "annual_rate_pct", "years", "months", "io_months", "after_months"),
    "npv": ("rate_pct", "cash_flows"),
    "irr": ("cash_flows",),
    "xnpv": ("rate_pct", "cash_flows"),
    "xirr": ("cash_flows",),
    "debt_sizing": ("noi", "value", "loan_amount", "annual_rate_pct", "years", "max_ltv_pct", "min_dscr", "min_debt_yield_pct"),
    "equity_multiple": ("equity_invested", "total_distributions", "cash_flows"),
}


def calc_inputs(args: dict) -> list[tuple[float, int, str]]:
    act = str(args.get("action") or "")
    out: list[tuple[float, int, str]] = []
    if act == "expr":
        return [(abs(v), d, raw.lstrip("- ")) for v, d, raw in numbers(str(args.get("expression") or ""))]   # a minus is an operator here
    for k in _INPUT_KEYS.get(act, ()):
        v = args.get(k)
        if v in (None, ""):
            continue
        for x in (v if isinstance(v, (list, tuple)) else [v]):
            out.extend(numbers(str(x)) or [])
    return out


def _commas(text: str) -> str:
    return re.sub(r"(?<![\d.,])(\d{4,})(\.\d+)?", lambda m: "{:,}".format(int(m.group(1))) + (m.group(2) or ""), str(text))


def calc_inputs_text(args: dict) -> str:
    """The calculation's real inputs in plain figures, from the ledger's own args: '552,800 / 9,600,000' (NOI / value), the expression of
    an expr, 'principal 6,240,000 at 6.25% for 30 years' for a mortgage; otherwise 'name figure' pairs. '' when there are none."""
    a = args if isinstance(args, dict) else {}
    act = str(a.get("action") or "")
    if act == "expr":
        return _commas(str(a.get("expression") or ""))[:60]
    keys = [k for k in _INPUT_KEYS.get(act, ()) if a.get(k) not in (None, "")]
    if act == "cap_rate" and set(keys) == {"noi", "value"}:
        return "%s / %s" % (_commas(a["noi"]), _commas(a["value"]))
    if act == "mortgage" and {"principal", "annual_rate_pct"} <= set(keys):
        t = "principal %s at %s%%" % (_commas(a["principal"]), a["annual_rate_pct"])
        for k, w in (("years", " for %s years"), ("months", " for %s months")):
            if a.get(k) not in (None, ""):
                t += w % a[k]
                break
        return t
    return ", ".join("%s %s" % (k, _commas(a[k] if not isinstance(a[k], (list, tuple)) else "/".join(map(str, a[k])))) for k in keys)[:70]


def _calc_outputs(result: str) -> list[tuple[float, int, str]]:
    return numbers(result)


# ------------------------------------------------------------------ the deliverable
def _grid_xlsx(path: Path) -> list[list[list[str]]]:
    """Per sheet a grid [row][col] of cell text."""
    cells: dict[str, dict[tuple[int, int], str]] = {}
    for place, text in _xlsx_cells(path):
        sh, ref = place.rsplit("!", 1)
        m = re.match(r"([A-Z]+)(\d+)", ref)
        if not m:
            continue
        col = 0
        for ch in m.group(1):
            col = col * 26 + ord(ch) - 64
        cells.setdefault(sh, {})[(int(m.group(2)), col)] = text
    grids = []
    for sh, d in cells.items():
        rows = sorted({r for r, _ in d})
        cols = max(c for _, c in d)
        grids.append([[d.get((r, c), "") for c in range(1, cols + 1)] for r in rows])
    return grids


def _grids_docx(path: Path) -> list[list[list[str]]]:
    import xml.etree.ElementTree as ET
    W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with zipfile.ZipFile(path) as zf:
        root = ET.fromstring(_read_zip_member(zf, "word/document.xml"))
    grids = []
    for tbl in root.iter(W + "tbl"):
        g = []
        for tr in tbl.findall(W + "tr"):
            g.append([" ".join("".join(t.text or "" for t in p.iter(W + "t")) for p in tc.findall(W + "p")).strip()
                      for tc in tr.findall(W + "tc")])
        grids.append(g)
    return grids


def _grids_text(path: Path) -> list[list[list[str]]]:
    raw = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix.lower() in (".csv", ".tsv"):
        import csv
        import io
        return [[r for r in csv.reader(io.StringIO(raw), delimiter="\t" if path.suffix.lower() == ".tsv" else ",")]]
    grids, cur = [], []
    for ln in raw.splitlines():
        if ln.strip().startswith("|") and ln.strip().endswith("|"):
            cells = [c.strip() for c in ln.strip().strip("|").split("|")]
            if all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                continue
            cur.append(cells)
        elif cur:
            grids.append(cur)
            cur = []
    if cur:
        grids.append(cur)
    return grids


def deliverable_text_and_grids(path: Path) -> tuple[str, list]:
    ext = path.suffix.lower()
    if ext == ".xlsx":
        cells = _xlsx_cells(path)
        return "\n".join(t for _p, t in cells), _grid_xlsx(path)
    if ext == ".docx":
        text, _m = extract_document_text(path)
        return text, _grids_docx(path)
    raw = path.read_text(encoding="utf-8", errors="replace")
    return raw, _grids_text(path)


def check_totals(grids: list) -> list[str]:
    """A row labelled Total / Sum is the sum of the plain numbers above it, per column (to the decimals it shows)."""
    flags = []
    for gi, g in enumerate(grids, 1):
        for ri, row in enumerate(g):
            label = next((c for c in row if c.strip()), "")
            if not re.search(r"\b(total|sum)\b", label, re.I) or ri < 2:
                continue
            for ci, cell in enumerate(row):
                if ci == 0 or not _is_figure(cell) or re.search(r"[%x]\s*$", cell.strip(), re.I):
                    continue
                above, rr = [], ri - 1
                while rr >= 0:
                    c2 = g[rr][ci] if ci < len(g[rr]) else ""
                    lab2 = next((c for c in g[rr] if c.strip()), "")
                    if re.search(r"\b(total|sum)\b", lab2, re.I) or not c2.strip():
                        break
                    if _is_figure(c2) and not re.search(r"%\s*$", c2.strip()):
                        above.append(numbers(c2)[0])
                    rr -= 1
                if len(above) < 2:
                    continue
                shown, sd, _r = numbers(cell)[0]
                s = sum(a[0] for a in above)
                d = max([sd] + [a[1] for a in above] + [0])
                if abs(s - shown) > 0.5 * 10 ** (-d) + 1e-9:
                    flags.append("TOTAL does not re-add: table %d, row '%s', column %d shows %s, the %d figures above add to %s"
                                 % (gi, label.strip()[:30], ci + 1, cell.strip(), len(above), ("%.*f" % (d, s)).rstrip("0").rstrip(".") if d else "%d" % round(s)))
    return flags


# ------------------------------------------------------------------ the record file
def record_path(draft: Path) -> Path:
    return draft.with_name(draft.stem + ".review.json")


MAX_REVIEWS = 2


def merge_since_fill(rec: dict) -> dict:
    """The record plus the reads and calculations the job made AFTER the fill (the ledger), without any twin."""
    made = float(rec.get("made_at") or 0)
    out = dict(rec)
    if not made:
        return out
    snap = review_ledger.snapshot()
    seen_r = {(r.get("path"), r.get("sheet"), r.get("page_start"), r.get("page_end")) for r in rec.get("reads") or []}
    seen_c = {(json.dumps(c.get("args"), sort_keys=True), c.get("result")) for c in rec.get("calcs") or []}
    reads, calcs = list(rec.get("reads") or []), list(rec.get("calcs") or [])
    deals = set(rec.get("deals") or ([rec["deal"]] if rec.get("deal") else []))
    deal = bool(deals)
    for r in review_ledger.snapshot_all()["reads"] if deal else snap["reads"]:
        if deal and r.get("deal") not in deals:
            continue                                # a read made for ANOTHER deal never joins this draft
        if r["ts"] > made and (r.get("path"), r.get("sheet"), r.get("page_start"), r.get("page_end")) not in seen_r:
            reads.append(r)
    for c in ([] if deal and not set(snap.get("deals") or []) <= deals else snap["calcs"]):
        if c["ts"] > made and (json.dumps(c.get("args"), sort_keys=True), c.get("result")) not in seen_c:
            calcs.append(c)
    out.update(reads=reads, calcs=calcs)
    return out


def _save_record(draft: Path, rec: dict) -> None:
    """Our own record file is rewritten whole by a temp file and a rename (a deliverable never is)."""
    p = record_path(draft)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(rec, indent=1), encoding="utf-8")
    os.replace(tmp, p)


def load_record(draft: Path) -> dict | None:
    try:
        d = json.loads(record_path(draft).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


# ------------------------------------------------------------------ the check
_STOP = {"the", "and", "for", "from", "with", "total", "amount", "value", "per", "pct", "rate"}


def _tokens(s: str) -> set:
    return {t for t in re.split(r"[^a-z0-9]+", str(s or "").lower()) if len(t) >= 3 and t not in _STOP}


def _first_number(text: str):
    ns = numbers(text)
    return ns[0] if ns else None


def _where_label(u: dict, v, d, raw) -> str:
    """The words a number carries at one source place (what the source calls it): its neighbours or heading, shortened."""
    for sv, sd, sraw, st, en in _numbers_pos(u["text"]):
        if _match(v, d, raw, sv, sd, sraw):
            pre, post = _local_text(u, st, en)
            return " ".join(("%s %s" % (pre, post)).split())[:50]
    return ""


def flag_reason(msg: str, field: str = "") -> dict:
    """The reasons of a flag that has none registered (a blind-sub flag, an old record): read from its own words."""
    kind = str(msg).split(":", 1)[0].strip() or "FLAG"
    return {"kind": kind, "field": field, "value": "", "says": str(msg).split(":", 1)[-1].strip()[:90], "where": ""}


def reason_line(n: int, r: dict, width: int = 135) -> str:
    """One compact line: the field, the value written, the kind of flag, what the source says and where."""
    head = "%d. %s: %s" % (n, r.get("kind") or "FLAG", r.get("field") or "?")
    if r.get("value"):
        head += " = %s" % str(r["value"])[:34]
    line = "%s - %s" % (head, r.get("says") or "")
    if r.get("where"):
        line += " [%s]" % str(r["where"])[:44]
    return line if len(line) <= width else line[:width - 3] + "..."


def reasons_text(whys: list, limit: int = 10, width: int = 135) -> str:
    """The compact reasons, one line each, capped so that ten fit in 1,600 characters."""
    lines = [reason_line(i, r, width) for i, r in enumerate(whys[:limit], 1)]
    if len(whys) > limit:
        lines.append("... and %d more (full list: the .review.json)" % (len(whys) - limit))
    return "\n".join(lines)


def _plain_field(name: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[_\-]+", " ", str(name or "")).strip())[:40]


def spoken_first(whys: list, file_name: str = "") -> str:
    """The one spoken sentence for a held file: the first flag in plain words, and how many more."""
    if not whys:
        return ""
    r = whys[0]
    f = _plain_field(r.get("field"))
    v = str(r.get("value") or "").strip()
    k = r.get("kind")
    if k == "MISMATCH" and "another label" in str(r.get("says")):
        first = "%s is written as %s, but that number is in the documents under another name" % (f, v)
    elif k == "NOT TRACED" and v and not str(r.get("field") or "").startswith("calculation"):
        first = "%s is written as %s, and the documents do not show it" % (f, v)
    elif k == "NOT TRACED" and " has " in str(r.get("field")) and " inside its text" in str(r.get("field")):
        first = "%s, and no document or calculation shows it" % (lambda nm, rest: "%s has %s" % (_plain_field(nm), rest.replace(" inside its text", " in its words")))(
            *str(r.get("field")).split(" has ", 1))
    elif k == "NOT TRACED":
        first = "the %s %s" % (str(r.get("field")).replace("calculation ", "calculation ", 1), str(r.get("says") or "has a figure no document shows"))
    elif k == "MISMATCH":
        first = "%s is written as %s, but %s" % (f, v, str(r.get("says") or "the calculation disagrees"))
    elif k == "TOTAL":
        first = "the total row %s shows %s but %s" % (f, v, r.get("says"))
    elif k == "OCR ONLY":
        first = "%s comes only from a scanned page" % f
    elif k == "COPIED":
        first = "%s %s, so it has no finding of its own" % (f, str(r.get("says") or "only repeats the template's own text"))
    elif k == "PLACEHOLDER left":
        first = "the file still has the empty marker %s" % r.get("field")
    else:
        first = "%s: %s" % (f, str(r.get("says") or k))
    n = len(whys)
    out = "The check found %d problem%s in %s, so it stays a draft. The first: %s%s." % (
        n, "" if n == 1 else "s", _speakable_name(file_name) if file_name else "the file", first,
        (", and %d more" % (n - 1)) if n > 1 else "")
    return out if len(out) <= 380 else out[:377] + "..."


def _speakable_name(name: str) -> str:
    try:
        from . import job_hold
        return job_hold.speakable_name(name)
    except Exception:  # noqa: BLE001
        return str(name)


# ------------------------------------------------------------------ a field that only repeats the template's own row (CRISSA_REVIEW_COPIED)
COPIED_MIN_CHARS, COPIED_MIN_WORDS = 12, 3


NO_ROWS_NOTE = "no rows to compare (this kind of template has no table rows to check)"
READ_KINDS = (".xlsx", ".docx", ".md")


def copied_check_failed(note: str) -> bool:
    """A note of copied_map that is a failure of the check: it was due (a template of a kind it reads) and could not be made."""
    return bool(note) and not str(note).startswith("no rows to compare") and not str(note).startswith("no template named")


def _copied_roots(template: str, roots):
    """The roots the template is opened under; the kit's own compare template lives in its own folder, which is added when (and only when)
    the path's parent IS that folder."""
    try:
        from . import job_chain
        d = job_chain._compare_dir()
        p = Path(str(template)).expanduser()
        if p.is_absolute() and p.parent.resolve() == d.resolve():
            return list(roots if roots is not None else []) + [d]
    except Exception:  # noqa: BLE001
        pass
    return roots


def _copied_rows_xlsx(src: Path, ph, names: set, job_chain) -> dict:
    cells: dict = {}
    for place, text in _xlsx_cells(src):
        m = re.match(r"^(.+)!([A-Z]+)(\d+)$", place)
        if m:
            cells[(m.group(1), m.group(2), int(m.group(3)))] = text
    rows: dict = {}
    for (sh, col, row), text in cells.items():
        rows.setdefault((sh, row), {})[col] = text
    out: dict = {}
    for (sh, row), rc in sorted(rows.items()):
        fixed = [(c, t) for c, t in sorted(rc.items(), key=lambda kv: (len(kv[0]), kv[0]))
                 if not ph.search(t) and len(_norm(t)) >= COPIED_MIN_CHARS and len(_norm(t).split()) >= COPIED_MIN_WORDS]
        if not fixed:
            continue
        for col, text in rc.items():
            single = ph.fullmatch(text.strip())
            if not single or single.group(1) not in names:
                continue
            for fcol, ftext in fixed:
                fh = job_chain._xlsx_header_row(cells, ph, sh, col, row)     # the table's header row, found over the FIELD's column
                out.setdefault(single.group(1), []).append(
                    (ftext, " ".join((cells.get((sh, fcol, fh)) or "").split())[:60] if fh else ""))
    return out


def _copied_rows_grids(grids: list, ph, names: set) -> dict:
    """The same for a document's tables (.docx, .md): the header is the table's first row; a row's fixed cells are the texts a field of
    that row must not merely repeat."""
    out: dict = {}
    for g in grids:
        if not g:
            continue
        head = g[0]
        for row in g[1:]:
            fixed = [(i, t) for i, t in enumerate(row)
                     if not ph.search(t) and len(_norm(t)) >= COPIED_MIN_CHARS and len(_norm(t).split()) >= COPIED_MIN_WORDS]
            if not fixed:
                continue
            for i, text in enumerate(row):
                single = ph.fullmatch(text.strip())
                if not single or single.group(1) not in names:
                    continue
                for fi, ftext in fixed:
                    out.setdefault(single.group(1), []).append(
                        (ftext, " ".join((head[fi] if fi < len(head) else "").split())[:60]))
    return out


def copied_map(template: str, field_names, roots=None) -> tuple[dict, str]:
    """({field: [(a fixed text of its row in the template, that column's header or '')]}, note). Decided from the template alone:
    a field's placeholder sits in a row of a workbook or a document's table; a fixed cell (no placeholder) of that row with at least
    12 characters and 3 words is a text the field must not merely repeat. The note says why no check was made ('' when it was);
    copied_check_failed(note) tells a check that was due and could not be made from a kind with no rows to compare (.txt, .csv, .html)."""
    names = set(field_names)
    if not str(template or "").strip():
        return {}, "no template named in the record, so nothing to compare"
    try:
        from . import job_chain, local_docs, template_fill
        src, err = local_docs.resolve_readable_file(template, roots=_copied_roots(template, roots))
        if err or src is None:
            return {}, "the template could not be opened again under the same read rules"
        ext = src.suffix.lower()
        if ext not in READ_KINDS:
            return {}, NO_ROWS_NOTE
        ph = re.compile(template_fill.PLACEHOLDER_RE)
        if ext == ".xlsx":
            return _copied_rows_xlsx(src, ph, names, job_chain), ""
        grids = _grids_docx(src) if ext == ".docx" else _grids_text(src)
        return _copied_rows_grids(grids, ph, names), ""
    except Exception as exc:  # noqa: BLE001
        return {}, "the template could not be checked (%s)" % type(exc).__name__


def copied_hit(value: str, options) -> tuple[str, str]:
    """(header, text) of the first fixed text the whole value equals once normalised, or is the start of (a cut copy), else ('', '')."""
    nv = _norm(value)
    for text, header in options or []:
        nt = _norm(text)
        if nv and (nv == nt or (len(nv) >= COPIED_MIN_CHARS and len(nv.split()) >= COPIED_MIN_WORDS and nt.startswith(nv))):
            return header, text                                  # the same, or a cut copy (its start)
    return "", ""


def _standard_figures(fixed_opts) -> list[tuple[float, int, str]]:
    """The figures of a row's own fixed texts that are worth comparing: three digits or a mark ($ . %), not a year."""
    out = []
    for text, _h in fixed_opts or []:
        for v, d, raw in numbers(text):
            if not _year(raw) and (len(re.sub(r"\D", "", raw)) >= 3 or re.search(r"[.%$]", raw)):
                out.append((v, d, raw))
    return out


def _place_of(v, d, raw, docs, units) -> str:
    u = find_number(v, d, docs, raw) or find_number(v, d, units, raw)
    return "%s, %s" % (u["file"], u["place"]) if u else "no document place found"


def standard_met(fields, calcs, calc_rows, fixed, units) -> list[dict]:
    """(b30 12-23, C5; CRISSA_REVIEW_STANDARD_MET) 'A gap against a standard the documents themselves meet.' A text field whose template row
    has a fixed text with a figure S (three digits or a mark); a checked calculation (status OK) whose result stands in the field and which
    USES S; while a document place that is NOT the form's own text states S itself. Each hit: {field, message, fix, says, where}.
    CAN WRONGLY FLAG a right gap in a row whose standard figure the contract also states for another thing. WRONGLY ACCEPTS a wrong
    comparison where no document states S, a standard written as a small number (60 days), and every wrong sentence with no calculation."""
    docs = [u for u in units if not u.get("form")]
    hits: list[dict] = []
    if not docs:
        return hits
    for f in fields or []:
        name, val = str(f.get("name")), str(f.get("value"))
        if review_stamp.marks_on():
            val, _st = review_stamp.strip_star(val)
        stds = _standard_figures((fixed or {}).get(name))
        if not stds or not val.strip() or _is_figure(val):
            continue
        in_val = numbers(val)
        done = False
        for j, c in enumerate(calcs or [], 1):
            if done or j > len(calc_rows or []) or (calc_rows[j - 1] or {}).get("status") != "OK":
                continue
            args = c.get("args") or {}
            ins = calc_inputs(args)
            outs = [o for o in numbers(str(c.get("result") or "")) if not any(_match(*o, *i) for i in ins)]
            gave = [o for o in outs if any(_match(*o, *t) for t in in_val)]
            if not gave:
                continue
            for sv, sd, sraw in stds:
                if not any(_match(sv, sd, sraw, *i) for i in ins) or any(_match(sv, sd, sraw, *g) for g in gave):
                    continue
                sdoc = find_number(sv, sd, docs, sraw)
                if not sdoc:
                    continue
                others = [i for i in ins if not _match(sv, sd, sraw, *i) and not (abs(i[0]) in UNIT_CONSTANTS and float(i[0]).is_integer())]
                other_txt = "; ".join("%s is at %s" % (_commas(o[2]), _place_of(o[0], o[1], o[2], docs, units)) for o in others[:2])
                msg = ("STANDARD MET BY NUMBER: %s states %s, worked out from this row's own figure %s, but a document states that same figure "
                       "(%s, %s)%s. A person confirms which is the contract's." % (
                           name, _commas(gave[0][2]), _commas(sraw), sdoc["file"], sdoc["place"],
                           ("; the other figure, %s" % other_txt) if other_txt else ""))
                hits.append({"field": name, "message": msg,
                             "fix": "%s: a document states the row's own figure %s itself (%s, %s)%s, so a gap from it is not a finding unless a person says which "
                                    "is the contract's; compare the firm's standard with what the contract says in the clause, and name the clause" % (
                                        name, _commas(sraw), sdoc["file"], sdoc["place"], ("; the other figure, %s" % other_txt) if other_txt else ""),
                             "says": "a document states the row's own figure %s itself" % _commas(sraw), "where": "%s, %s" % (sdoc["file"], sdoc["place"])})
                done = True
                break
    return hits


MEANING_SYSTEM = (
    "You are an independent reviewer. Each ITEM is a sentence from a filled form, the form's label for it, one calculation the sentence "
    "relies on, and for each number of the calculation the exact words of the place it was taken from. For each item decide one thing: "
    "is every number, in its own place, the thing the sentence says it is? Answer false when a number comes from a place about another "
    "party, another subject or another period. Reply with ONE JSON list: [{\"item\": 1, \"fits\": true or false, \"why\": at most 20 words "
    "that name the number}].")
MEANING_PER_FIELD, MEANING_PER_FILE = 3, 8


def meaning_items(record: dict, units: list[dict], fixed=None, labels=None) -> list[dict]:
    """(b30 12-23, D) Built by code, no brain: for each worked-out field whose value is a sentence, each calculation whose RESULT stands in it
    (3 a field, 8 a file): the form's label, the row's fixed text, the sentence, the calculation, each input with its place and that place's
    words (a document place before the form's own text)."""
    from . import template_fill
    docs_first = [u for u in units if not u.get("form")] + [u for u in units if u.get("form")]
    items: list[dict] = []
    for f in record.get("fields") or []:
        if not (f.get("starred") or f.get("mark") == "worked"):
            continue
        name, val = str(f.get("name")), str(f.get("value"))
        if review_stamp.marks_on():
            val, _st = review_stamp.strip_star(val)
        if not val.strip() or _is_figure(val):
            continue
        in_val = [t for t in numbers(val) if not _year(t[2])]
        n_field = 0
        said: set = set()
        for c in record.get("calcs") or []:
            if n_field >= MEANING_PER_FIELD or len(items) >= MEANING_PER_FILE:
                break
            args = c.get("args") or {}
            same = json.dumps(args, sort_keys=True, default=str)
            if same in said:                       # the same sum run twice in one sitting is asked once
                continue
            ins = calc_inputs(args)
            outs = [o for o in numbers(str(c.get("result") or "")) if not any(_match(*o, *i) for i in ins)]
            if not any(_match(*o, *t) for o in outs for t in in_val):
                continue
            said.add(same)
            inputs = []
            for v, d, raw in ins:
                if abs(v) in UNIT_CONSTANTS and float(v).is_integer():
                    continue
                u = find_number(v, d, docs_first, raw)
                inputs.append({"raw": raw, "place": ("%s, %s" % (u["file"], u["place"])) if u else "no document place found",
                               "words": " ".join(str(u["text"]).split())[:200] if u else ""})
            fx = [t for t, _h in (fixed or {}).get(name) or []]
            items.append({"n": len(items) + 1, "field": name, "label": str((labels or {}).get(name) or name), "fixed": (fx[0][:200] if fx else ""),
                          "sentence": " ".join(val.split())[:400],
                          "calc_label": " ".join(str(c.get("label") or args.get("label") or args.get("action") or "calculation").split())[:60],
                          "calc": template_fill._calc_words(args), "inputs": inputs})
            n_field += 1
    return items


def meaning_messages(items: list[dict]) -> list[dict]:
    parts = []
    for it in items:
        parts.append("ITEM %d\nForm label: %s\n%sSentence: %s\nCalculation (%s): %s\n%s" % (
            it["n"], it["label"], ("The row's own text: %s\n" % it["fixed"]) if it["fixed"] else "", it["sentence"], it["calc_label"], it["calc"],
            "\n".join("Number %s, taken from %s: \"%s\"" % (i["raw"], i["place"], i["words"]) for i in it["inputs"])))
    return [{"role": "system", "content": MEANING_SYSTEM}, {"role": "user", "content": "\n\n".join(parts)}]


def meaning_answers(reply: str, items: list[dict]) -> list[dict]:
    """One answer per item: fits True | False | None. Anything else than a clear true / false, a missing item, or a false whose reason names
    none of the item's numbers is None ('no answer'): never a yes by default."""
    rows = []
    try:
        m = re.search(r"\[.*\]", str(reply or ""), re.S)
        data = json.loads(m.group(0)) if m else []
        rows = [r for r in data if isinstance(r, dict)] if isinstance(data, list) else []
    except Exception:  # noqa: BLE001
        rows = []
    out = []
    for it in items:
        row = next((r for r in rows if r.get("item") == it["n"]), None)
        fits, why = None, ""
        if row is not None and isinstance(row.get("fits"), bool):
            why = " ".join(str(row.get("why") or "").split())[:160]
            fits = row["fits"]
            if fits is False:
                mine = [t for t in numbers(" ".join([it["sentence"], it["calc"]] + [i["raw"] for i in it["inputs"]]))]
                if not any(_match(*a, *b) for a in numbers(why) for b in mine):
                    fits = None
        out.append({"field": it["field"], "calculation": it["calc_label"], "fits": fits, "why": why})
    return out


def meaning_possible(rec: dict) -> bool:
    """Cheap: could this record have an item (a worked-out sentence field and a calculation)? The queue's gate asks before it waits."""
    return bool(rec.get("calcs")) and any((f.get("starred") or f.get("mark") == "worked") and not _is_figure(str(f.get("value")).rstrip("* "))
                                          for f in rec.get("fields") or [])


FIX_HINT = ("If it was worked out from other figures, run calculate on it with the source figures, then call "
            "review_deliverable again; if it is in a document, read that document first.")


def check(record: dict, deliverable: Path, *, roots=None, units: list[dict] | None = None, notes: list[str] | None = None) -> dict:
    """The table and the verdict. {rows, flags, traced, figures, texts, notes, calcs, fixes}."""
    notes = list(notes or [])
    if units is None:
        units, n2 = source_units(list(record.get("reads") or []), roots, template_path=str(record.get("template_path") or ""))
        notes += n2
    rows: list[dict] = []
    flags: list[str] = []
    fixes: list[str] = []
    why: dict[str, dict] = {}                 # flag text -> its reasons (field, value, what the source says, where, kind)

    def reason(msg: str, kind: str, field: str, value: str, says: str, where: str = "") -> str:
        why[msg] = {"kind": kind, "field": field, "value": str(value), "says": says, "where": where}
        return msg

    # calculations first: re-run, then their inputs, in the order they were made
    gate_ocr = ocr_gate_mode()
    good_out: list[tuple[float, int, str]] = []
    ocr_calc_out: list[tuple[float, int, str]] = []
    calc_rows = []
    deferred: list = []
    for i, c in enumerate(record.get("calcs") or [], 1):
        args = c.get("args") or {}
        again = rerun(args)
        rec = str(c.get("result") or "")
        same = [round(x[0], 6) for x in numbers(again)] == [round(x[0], 6) for x in numbers(strip_round_fact(rec))] and not again.startswith("ERROR")
        bad_in, bad_t = [], []
        ocr_in = False
        for v, d, raw in calc_inputs(args):
            if abs(v) in UNIT_CONSTANTS and float(v).is_integer():
                continue
            u_clean = find_number(v, d, units, raw, non_ocr_only=True)
            if not u_clean and float(v).is_integer() and "$" not in raw and "%" not in raw:
                u_clean = count_of_rows(v, units, str(args.get("label") or ""))      # a count of rows is traced to the rows
            if u_clean or any(_match(v, d, raw, g, gd, graw) for g, gd, graw in good_out):
                continue
            u_any = find_number(v, d, units, raw, non_ocr_only=False)
            if u_any or any(_match(v, d, raw, g, gd, graw) for g, gd, graw in ocr_calc_out):
                ocr_in = True
                continue
            bad_in.append(raw)
            bad_t.append((v, d, raw))
        label = str(args.get("label") or args.get("action") or "calculation")
        st = "OK" if same and not bad_in else "FAIL"
        if not same:
            flags.append(reason("MISMATCH: calculation %d (%s) does not re-run to its recorded line" % (i, label), "MISMATCH",
                                "calculation %d (%s)" % (i, label), rec[:40], "re-run gives %s" % again[:40]))
        if bad_in:
            deferred.append((i, label, bad_in, bad_t, rec))       # judged after every calculation is known (scratch_calc_on)
        if st == "OK":
            if ocr_in and gate_ocr != "off":
                ocr_calc_out.extend(numbers(rec))
            else:
                good_out.extend(numbers(rec))
        calc_rows.append({"n": i, "label": label, "status": st, "inputs_bad": bad_in, "rerun_same": same, "ocr_only": ocr_in})
    def cascade(v, d, raw, before=None) -> str:
        """The calculation (made earlier than `before`) that is itself flagged and gave this figure: a flag on the figure is its
        consequence, and the root is that calculation's own untraced input."""
        for j, c in enumerate(calc_rows, 1):
            if before is not None and j >= before:
                break
            if c["status"] == "FAIL" and any(_match(v, d, raw, x, xd, xr) for x, xd, xr in numbers(str(record["calcs"][j - 1].get("result") or ""))):
                return " (the result of calculation %d, which is flagged itself: fix that first)" % j
        return ""

    field_nums = [t for f in record.get("fields") or [] for t in numbers(str(f.get("value")))
                  if not _year(t[2]) and not (abs(t[0]) in UNIT_CONSTANTS and float(t[0]).is_integer())]
    marks = review_stamp.marks_on()
    _unstated: list = []

    def unstated_field_nums() -> list:
        """The figures of the fields that NO document states by itself: the trace the field's own row makes, a figure field with its
        label, a text field's figures without. Built once."""
        if _unstated:
            return _unstated[0]
        out: list = []
        for f in record.get("fields") or []:
            nm, val = str(f.get("name")), str(f.get("value"))
            if marks:
                val, _st = review_stamp.strip_star(val)
            fig = _is_figure(val)
            for t in numbers(val):
                if _year(t[2]) or (abs(t[0]) in UNIT_CONSTANTS and float(t[0]).is_integer()):
                    continue
                if fig and t == numbers(val)[0]:
                    hit = find_number(t[0], t[1], units, t[2], non_ocr_only=True, label=nm) or (
                        count_of_rows(t[0], units, nm) if float(t[0]).is_integer() and "$" not in t[2] and "%" not in t[2] else None)
                else:
                    hit = find_number(t[0], t[1], units, t[2], non_ocr_only=True)
                if not hit:
                    out.append(t)
        _unstated.append(out)
        return out

    for i, label, bad_in, bad_t, rec in deferred:
        # THE RULE (14 Dec, live run 2): a calculation with an input in no source is a FLAG only when one of its figures is IN the
        # file: the untraced input itself, or a result that no checked calculation gives. Otherwise it is a scratch sum (a guess the
        # job replaced) and is listed as a note. Any figure IN the file still has to trace on its own.
        # an input a CHECKED calculation of this record gives (a rounded debt service carried before the mortgage was run) is traced in the
        # file by that calculation; only the figures nothing checked gives make this calculation 'used'
        mine = [t for t in bad_t if not any(_match(*t, g, gd, graw) for g, gd, graw in good_out)] + \
               [t for t in numbers(rec) if not any(_match(*t, g, gd, graw) for g, gd, graw in good_out)]
        used = any(_match(*t, *u) for t in mine for u in field_nums)
        if used and scratch_calc_on() and calc_used_by_unstated_on():
            # CRISSA_REVIEW_CALC_USED_BY_UNSTATED: a figure a document states by itself (the field's own row traces it) does not need this
            # calculation; the calculation is 'used' only by a figure no document states
            used_unstated = any(_match(*t, *u) for t in mine for u in unstated_field_nums())
            if not used_unstated:
                calc_rows[i - 1]["status"] = "SCRATCH"
                notes.append("calculation %d (%s) is a scratch sum, not used in the file (it used %s, which is in no source; its result is "
                             "stated in the documents)" % (i, label, ", ".join(bad_in[:4])))
                continue
        if scratch_calc_on() and not used:
            calc_rows[i - 1]["status"] = "SCRATCH"
            notes.append("calculation %d (%s) is a scratch sum, not used in the file (it used %s, which is in no source; no figure of "
                         "it is in a field)" % (i, label, ", ".join(bad_in[:4])))
            continue
        why_c = "".join(" %s%s." % (raw, cascade(v, d, raw, i)) for v, d, raw in bad_t[:4] if cascade(v, d, raw, i))
        flags.append(reason("NOT TRACED: calculation %d (%s) uses %s, which is in no source it read.%s" % (i, label, ", ".join(bad_in[:4]), why_c),
                            "NOT TRACED", "calculation %d (%s)" % (i, label), "",
                            ("uses %s, which is in no source it read" % ", ".join(bad_in[:4])) + (" (it comes from a flagged calculation)" if why_c else "")))
        fixes.append("calculation %d (%s) uses %s: read the document that gives it, or take the figure from one you read.%s"
                     % (i, label, ", ".join(bad_in[:4]), why_c))

    def via_calc(v, d, raw, *, allow_ocr: bool = True):
        ocr_j = 0
        for j, c in enumerate(calc_rows, 1):
            if c["status"] == "OK" and any(_match(v, d, raw, x, xd, xr) for x, xd, xr in numbers(str(record["calcs"][j - 1].get("result") or ""))):
                if not c.get("ocr_only"):
                    return j
                if allow_ocr and not ocr_j:
                    ocr_j = j
        return ocr_j

    def mismatch(name, v, d, raw, shown):
        """A calculation made for this field (its label shares a word with the field's name) that gives ANOTHER number."""
        ft = _tokens(name)
        for j, c in enumerate(calc_rows, 1):
            lt = _tokens(c["label"])
            if c["status"] == "OK" and ft and lt and (ft <= lt or lt <= ft):     # the same thing by name, not one shared word
                got = _first_number(str(record["calcs"][j - 1].get("result") or ""))
                if got and not _match(v, d, raw, got[0], got[1], got[2]):
                    ins = calc_inputs_text((record["calcs"][j - 1] or {}).get("args") or {})
                    return "MISMATCH: %s says %s, but calculation %d (%s) gives %s" % (name, shown, j, "%s: %s" % (c["label"], ins) if ins else c["label"], got[2])
        return ""

    pool_cache: list = []

    def pool() -> list:
        """The figures this file already traces (every figure of every field, and the calculations' results): the operands a
        difference or a sum in a field's words may be made of. Built once."""
        if pool_cache:
            return pool_cache[0]
        out: list = []
        for g in record.get("fields") or []:
            for t in numbers(str(g.get("value"))):
                if _year(t[2]) or (abs(t[0]) in UNIT_CONSTANTS and float(t[0]).is_integer()):
                    continue
                if find_number(t[0], t[1], units, t[2]) or via_calc(*t):
                    out.append(t)
        for c in good_out:
            out.append(c)
        pool_cache.append(out)
        return out

    def derived(v, d, raw) -> str:
        """'a - b' / 'a + b' when v is the difference or the sum of two DIFFERENT traced figures of this file (each as it is shown)."""
        ps = [p for p in pool() if abs(p[0]) >= 1 and not _same(abs(p[0]), p[1], abs(v), d)]
        for i, a in enumerate(ps):
            for b in ps[i + 1:]:
                for sign, val in (("-", abs(abs(a[0]) - abs(b[0]))), ("+", abs(a[0]) + abs(b[0]))):
                    if _same(abs(v), d, val, min(a[1], b[1])) and abs(abs(v) - val) <= 0.5 * 10 ** (-min(d, a[1], b[1])) + 1e-9:
                        hi, lo = (a, b) if abs(a[0]) >= abs(b[0]) else (b, a)
                        return "%s %s %s" % (hi[2], sign, lo[2])
        return ""

    copied_mode_now = copied_mode()
    copied_on = copied_mode_now != "off"
    std_mode = standard_met_mode()
    copied_would: list = []
    copied_opts: dict = {}
    copied_note = ""
    if copied_on or std_mode != "0":
        copied_opts, copied_note = copied_map(str(record.get("template_path") or record.get("template") or ""),
                                              [str(f.get("name")) for f in record.get("fields") or []], roots)
    copied_failed = copied_on and copied_check_failed(copied_note)
    if copied_failed and copied_mode_now == "on":
        flags.append(reason("CHECK NOT MADE: the template %s could not be opened again, so no field was compared with it" % (
            str(record.get("template") or "?")[:60]), "CHECK NOT MADE",
            "the template %s" % str(record.get("template") or "?")[:60], "", "could not be opened again, so no field was compared with it", "template"))
        fixes.append("the template %s must be there to be compared with: put it back where it was and call review_deliverable again"
                     % str(record.get("template") or "?")[:60])
    traced = 0
    figures = texts = 0
    marks = review_stamp.marks_on()                       # CRISSA_DRAFT_MARKS: the '*' after a worked-out value is read here
    marked = marks and bool((record.get("marks") or {}).get("on"))       # this record's fill set the marks: an unstarred worked-out figure fails
    for f in record.get("fields") or []:
        name, value = str(f.get("name")), str(f.get("value"))
        star = False
        if marks:
            value, star = review_stamp.strip_star(value)       # the star is a mark, never part of the figure traced
            star = star or bool(f.get("starred"))
        row = {"field": name, "value": value, "status": "", "where": ""}
        if not value.strip() and str(f.get("source") or "").startswith("left blank"):
            row.update(status="LEFT BLANK", where="room for a remark, nothing to add")          # a remark field the fill left empty on purpose: nothing to trace or flag
            rows.append(row)
            continue
        if _is_figure(value):
            figures += 1
            v, d, raw = numbers(value)[0]
            u = find_number(v, d, units, raw, non_ocr_only=True, label=name)
            if not u and float(v).is_integer() and "$" not in raw and "%" not in raw:
                u = count_of_rows(v, units, name)
            hit = 0 if u else via_calc(v, d, raw, allow_ocr=False)
            if star and marks:                              # a starred figure is one the job worked out: a checked calculation must give it
                hit_c = via_calc(v, d, raw, allow_ocr=False)
                if hit_c:
                    row.update(status="TRACED", where="calculation %d (%s), re-run and inputs traced; starred, worked out" % (hit_c, calc_rows[hit_c - 1]["label"]))
                    traced += 1
                else:
                    msg_s = "STAR WITHOUT CALCULATION: %s = %s is marked worked out, but no checked calculation gives it" % (name, value)
                    row.update(status="NOT TRACED", where="starred, and no checked calculation gives it")
                    flags.append(reason(msg_s, "NOT TRACED", name, value, "it carries the star of a worked-out figure, but no checked calculation gives it" + (
                        "; a document states it, so write it without the star" if u else "")))
                    fixes.append("%s = %s: run calculate on it with the source figures and call review_deliverable again%s" % (
                        name, value, ("; the document states it (%s, %s), so it may be written without the star" % (u["file"], u["place"])) if u else ""))
            elif u:
                row.update(status="TRACED", where="%s, %s" % (u["file"], u["place"]))
                traced += 1
            elif hit and marked:                            # worked out, no star: the file would pass it off as a stated figure
                msg_u = "UNMARKED: %s = %s is worked out by calculation %d (%s), not stated in any document, but it has no star" % (
                    name, value, hit, calc_rows[hit - 1]["label"])
                row.update(status="NOT TRACED", where="worked out, and not starred")
                flags.append(reason(msg_u, "NOT TRACED", name, value, "no document states it; a calculation gives it, so it must carry the star and a note"))
                fixes.append("%s = %s: fill again under a new name; a worked-out figure is written with a star and a note" % (name, value))
            elif hit:
                row.update(status="TRACED", where="calculation %d (%s), re-run and inputs traced" % (hit, calc_rows[hit - 1]["label"]))
                traced += 1
            else:
                u_ocr = find_number(v, d, units, raw, non_ocr_only=False, label=name)
                hit_ocr = 0 if u_ocr else via_calc(v, d, raw, allow_ocr=True)
                if (u_ocr or hit_ocr) and gate_ocr == "off":
                    where_s = ("%s, %s" % (u_ocr["file"], u_ocr["place"])) if u_ocr else (
                        "calculation %d (%s), re-run and inputs traced" % (hit_ocr, calc_rows[hit_ocr - 1]["label"]))
                    row.update(status="TRACED", where=where_s)
                    traced += 1
                elif u_ocr or hit_ocr:
                    src_desc = ("%s, %s" % (u_ocr["file"], u_ocr["place"])) if u_ocr else (
                        "calculation %d (%s) from [OCR] input" % (hit_ocr, calc_rows[hit_ocr - 1]["label"]))
                    row.update(status="OCR ONLY", ocr_only=True,
                               where="%s — needs a second non-OCR source or the User's eye" % src_desc)
                    msg_ocr = ("OCR ONLY: %s = %s comes only from [OCR] (%s); never cleared by the judge alone "
                               "(needs a second source or the User's eye)" % (name, value, src_desc))
                    if gate_ocr == "report":
                        notes.append(msg_ocr)
                    else:
                        flags.append(reason(msg_ocr, "OCR ONLY", name, value, "only a scanned (OCR) page has it", src_desc))
                        fixes.append("%s = %s: confirm from a second non-OCR document or have the User verify the [OCR] page"
                                     % (name, value))
                else:
                    mm = mismatch(name, v, d, raw, value)
                    other = find_number(v, d, units, raw, non_ocr_only=False, strict=True)
                    pu_hit = None if mm else per_unit_only_place(name, units, v, d, raw)     # refused ONLY by the per-unit word, shares the label's words
                    if pu_hit and period_product_label_on():
                        pu_u, pu_words = pu_hit
                        mm = "MISMATCH: %s = %s, but that number is in %s, %s, whose row says it is per period ('%s'), not the whole amount" % (
                            name, value, pu_u["file"], pu_u["place"], (pu_words or "?")[:50])
                        other = pu_u
                    elif other and not mm:
                        mm = "MISMATCH: %s = %s, but that number is in %s, %s under a different label (not %s)" % (
                            name, value, other["file"], other["place"], name)
                    row.update(status="MISMATCH" if mm else "NOT TRACED", where=mm or "in no source and no checked calculation")
                    casc = "" if mm else cascade(v, d, raw)
                    msg_f = mm or "NOT TRACED: %s = %s%s" % (name, value, casc)
                    if pu_hit and mm.startswith("MISMATCH: %s = " % name) and "whose row says it is per period" in mm:
                        reason(msg_f, "MISMATCH", name, value, "that number is at %s, whose row says it is per period, not the whole amount" % other["place"],
                               "%s, %s" % (other["file"], other["place"]))
                    elif mm and other and mm.startswith("MISMATCH: %s = " % name):
                        reason(msg_f, "MISMATCH", name, value, "that number is in the sources only under another label: '%s'" % (_where_label(other, v, d, raw) or "?"),
                               "%s, %s" % (other["file"], other["place"]))
                    elif mm:
                        reason(msg_f, "MISMATCH", name, value, mm.split(", but ", 1)[-1][:110])
                    else:
                        reason(msg_f, "NOT TRACED", name, value, "no source it read has this figure and no checked calculation gives it" + (
                            " (it comes from a flagged calculation)" if casc else ""))
                    flags.append(msg_f)
                    fixes.append("%s = %s: %s%s" % (name, value, mm.split(": ", 1)[1] if mm else FIX_HINT, casc))
        else:
            texts += 1
            if copied_on and name in copied_opts:
                c_head, c_text = copied_hit(value, copied_opts[name])
                if c_text:
                    if copied_mode_now == "on":
                        msg_c = "COPIED: %s only repeats the template's own %scell" % (name, ("'%s' " % c_head) if c_head else "")
                        flags.append(reason(msg_c, "COPIED", name, value, "only repeats the template's own %scell" % (("'%s' " % c_head) if c_head else ""), "template row"))
                        fixes.append("%s: write what the documents show for this row, with the clause or page it is in; do not repeat the template's text" % name)
                    else:
                        copied_would.append(name)
            sig = [(v, d, raw) for v, d, raw in numbers(value)
                   if not _year(raw) and (len(re.sub(r"\D", "", raw)) >= 3 or re.search(r"[.%$]", raw))]
            head_raw = numbers(value)[0][2] if numbers(value) else ""
            bad = [(v, d, raw) for v, d, raw in sig
                   if not find_number(v, d, units, raw, qualify=name if raw == head_raw else "") and not via_calc(v, d, raw)]
            made = {}
            for v, d, raw in (list(bad) if derived_on() else []):
                dv = derived(v, d, raw)
                if dv:
                    made[raw] = dv
                    bad.remove((v, d, raw))
            ocr_sig = [
                (v, d, raw) for v, d, raw in sig
                if (v, d, raw) not in bad and raw not in made
                and not find_number(v, d, units, raw, non_ocr_only=True)
                and not via_calc(v, d, raw, allow_ocr=False)
            ]
            nv = _norm(value)
            hit = next((u for u in units if nv and nv in _norm(u["text"])), None) if len(nv) >= 4 else None
            if bad:
                names = ", ".join(r for _v, _d, r in bad[:3])
                first = numbers(value)[0] if numbers(value) else None
                mm = next((m for m in (mismatch(name, v, d, raw, raw) for v, d, raw in bad if first and raw == first[2]) if m), "")
                row.update(status="MISMATCH" if mm else "NOT TRACED", where=mm or "figure %s inside the text is in no source" % names)
                casc = "" if mm else "".join(cascade(v, d, raw) for v, d, raw in bad[:3])
                msg_t = mm or "NOT TRACED: %s has %s inside its text%s" % (name, names, casc)
                reason(msg_t, "MISMATCH" if mm else "NOT TRACED", "%s has %s inside its text" % (name, names), "",
                       mm.split(", but ", 1)[-1][:110] if mm else "in no source it read, and no checked calculation made it (worked out by hand? run calculate)%s" % (
                           " (it comes from a flagged calculation)" if casc else ""))
                flags.append(msg_t)
                fixes.append("%s has %s inside its text: %s%s" % (name, names, mm.split(": ", 1)[1] if mm else FIX_HINT, casc))
            elif ocr_sig and gate_ocr != "off":
                names = ", ".join(r for _v, _d, r in ocr_sig[:3])
                row.update(status="OCR ONLY", ocr_only=True,
                           where="figure %s inside text comes only from [OCR]; needs a second source or the User's eye" % names)
                msg_ocr = ("OCR ONLY: %s has %s from [OCR] only; never cleared by the judge alone "
                           "(needs a second source or the User's eye)" % (name, names))
                if gate_ocr == "report":
                    notes.append(msg_ocr)
                else:
                    flags.append(reason(msg_ocr, "OCR ONLY", "%s has %s from [OCR]" % (name, names), "", "only a scanned (OCR) page has it"))
                    fixes.append("%s has %s from [OCR]: confirm from a second non-OCR source or have the User verify it"
                                 % (name, names))
            elif sig:
                traced += len(sig)
                row.update(status="TEXT, FIGURES TRACED", where="%d figure(s) inside the words traced" % len(sig)
                           + "".join("; %s = %s (both traced)" % (kk, m) for kk, m in made.items()))
            elif hit:
                row.update(status="TEXT FOUND", where="%s, %s" % (hit["file"], hit["place"]))
            else:
                row.update(status="TEXT", where="words, not a figure")
        rows.append(row)
    standard_met_would: list = []
    if std_mode != "0":
        for h in standard_met(record.get("fields") or [], list(record.get("calcs") or []), calc_rows, copied_opts, units):
            if std_mode == "1":
                flags.append(reason(h["message"], "STANDARD MET BY NUMBER", h["field"], "", h["says"], h["where"]))
                fixes.append(h["fix"])
            else:
                standard_met_would.append(h["field"])
    template_source_would: list = []
    form_units = [u for u in units if u.get("form")]
    if form_units:                                         # report: the fields that rest on the record's own template alone
        other = [u for u in units if not u.get("form")]
        for f in record.get("fields") or []:
            nm = str(f.get("name"))
            val = str(f.get("value"))
            if marks:
                val, _st = review_stamp.strip_star(val)
            nums = [(v, d, raw) for v, d, raw in numbers(val) if not _year(raw)] if val.strip() else []
            if not _is_figure(val):
                nums = [(v, d, raw) for v, d, raw in nums if len(re.sub(r"\D", "", raw)) >= 3 or re.search(r"[.%$]", raw)]
            else:
                nums = nums[:1]
            head = numbers(val)[0][2] if numbers(val) else ""
            for v, d, raw in nums:
                q = nm if (raw == head) else ""
                if (find_number(v, d, units, raw, qualify=q) and not find_number(v, d, other, raw, qualify=q)
                        and not via_calc(v, d, raw)):
                    template_source_would.append(nm)
                    break
    text, grids = deliverable_text_and_grids(deliverable)
    left = sorted(set(m.group(0) for m in _PLACEHOLDER.finditer(text)))
    for ph in left:
        flags.append(reason("PLACEHOLDER left: %s" % ph, "PLACEHOLDER left", ph, "", "the file still holds the unfilled marker %s" % ph))
        fixes.append("%s is still in the file: fill_template again under a new name with a value for it" % ph)
    tf = check_totals(grids)
    for t in tf:
        m = re.match(r"TOTAL does not re-add: table (\d+), row '(.*?)', column (\d+) shows (\S+), the (\d+) figures above add to (\S+)", t)
        reason(t, "TOTAL", (m.group(2) if m else "a total row") or "a total row", (m.group(4) if m else ""),
               ("the %s figures above add to %s" % (m.group(5), m.group(6))) if m else t[:80],
               ("table %s, column %s" % (m.group(1), m.group(3))) if m else "")
    flags += tf
    fixes += ["%s: fix the figures and fill again under a new name" % t for t in tf]
    return {"rows": rows, "flags": flags, "traced": traced, "figures": figures, "texts": texts, "notes": notes,
            "calcs": calc_rows, "units": len(units), "fixes": fixes, "copied_would": copied_would, "copied_note": copied_note,
            "copied_failed": copied_failed, "template_source_would": template_source_would, "standard_met_would": standard_met_would, "why": [why.get(f) or flag_reason(f) for f in flags]}


# ------------------------------------------------------------------ the blind sub (CRISSA_REVIEW_SUB)
SUB_SYSTEM = (
    "You are an independent reviewer. You see only SOURCE places and a filled DELIVERABLE: nothing else. Pick the %d figures "
    "in the deliverable you trust LEAST. For each, prove it from the sources: give the figure exactly as the deliverable "
    "writes it, the source file, the place, and the exact words of the source that contain it. If a figure is in no source, "
    "say so. Reply with ONE JSON list and nothing else: [{\"figure\": \"...\", \"file\": \"...\", \"place\": \"...\", "
    "\"quote\": \"...\", \"supported\": true|false}]." % SUB_MAX_FIGURES)


def sub_messages(units: list[dict], deliverable_text: str) -> tuple[list[dict], bool]:
    """(messages, cut): a fresh conversation, the sources and the deliverable only, capped."""
    src, used, cut = [], 0, False
    for u in units:
        line = "[%s | %s] %s" % (u["file"], u["place"], u["text"].strip().replace("\n", " ")[:400])
        if used + len(line) > SUB_MAX_CHARS:
            cut = True
            break
        src.append(line)
        used += len(line) + 1
    user = "SOURCES:\n" + "\n".join(src) + "\n\nDELIVERABLE:\n" + deliverable_text[:8000]
    return [{"role": "system", "content": SUB_SYSTEM}, {"role": "user", "content": user}], cut


def ask_brain(messages: list[dict]) -> str:
    """One fresh chat on the brain's own loopback endpoint, no persona, no tools, no session header."""
    from . import connect
    e = connect.endpoint("crissa")
    url = str(e.get("url") or "")
    host = re.match(r"https?://([^/:]+)", url)
    if not host or host.group(1) not in ("127.0.0.1", "localhost", "::1"):
        raise RuntimeError("the sub reviews only on this machine's own brain")
    body = {"model": e.get("model") or "default", "messages": messages, "temperature": 0, "max_tokens": 900,
            "chat_template_kwargs": {"enable_thinking": False}}
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    from . import brain_signal                            # b30 12-18: the drawn head learns 'brain starting' first
    with brain_signal.working("judge"):
        with urllib.request.urlopen(req, timeout=SUB_TIMEOUT_S) as r:
            j = json.loads(r.read().decode())
    return str(((j.get("choices") or [{}])[0].get("message") or {}).get("content") or "")


def sub_findings(reply: str, units: list[dict]) -> tuple[list[str], int]:
    """Check the sub's answer mechanically: (flags, proofs that hold). A citation that does not contain the figure is a flag."""
    m = re.search(r"\[.*\]", reply, re.S)
    try:
        items = json.loads(m.group(0)) if m else None
    except ValueError:
        items = None
    if not isinstance(items, list) or not items:
        return ["SUB: no usable answer from the blind reviewer"], 0
    flags, ok = [], 0
    for it in items[:SUB_MAX_FIGURES]:
        if not isinstance(it, dict):
            continue
        fig, quote = str(it.get("figure") or ""), str(it.get("quote") or "")
        if it.get("supported") is False or not quote.strip():
            flags.append("SUB: %s is unsupported by the sources" % fig[:40])
            continue
        fv = numbers(fig)
        place = [u for u in units if str(it.get("file") or "").lower() in u["file"].lower() and _norm(str(it.get("place") or "")) == _norm(u["place"])]
        hay = place or units
        q = _norm(quote)
        holds = bool(fv) and any(q and q in _norm(u["text"]) for u in hay) and any(
            _same(fv[0][0], fv[0][1], v, d) for v, d, _r in numbers(quote))
        if holds:
            ok += 1
        else:
            flags.append("SUB: its proof for %s does not hold (the cited words are not in the source or lack the figure)" % fig[:40])
    return flags, ok


# ------------------------------------------------------------------ the tool
def table_text(res: dict, limit: int = 14) -> str:
    lines = []
    for r in res["rows"][:limit]:
        lines.append("%s = %s : %s%s" % (r["field"], r["value"][:28], r["status"], (" (%s)" % r["where"]) if r["where"] else ""))
    if len(res["rows"]) > limit:
        lines.append("... and %d more fields" % (len(res["rows"]) - limit))
    return "\n".join(lines)


def build_sources_rows(rec: dict, res: dict) -> list[list[str]]:
    """Build Sources tab / appendix rows from <draft>.review.json and check() results."""
    typed_by_name = {
        str(t.get("name")): t
        for t in (rec.get("typed_xlsx") or [])
        if isinstance(t, dict) and t.get("name")
    }
    rows: list[list[str]] = [["Field", "Filled Value", "Status", "Source / Citation", "Typed Cell"]]
    for r in res.get("rows") or []:
        fld = str(r.get("field") or "")
        tinfo = typed_by_name.get(fld)
        tcell = ""
        if tinfo:
            tcell = "%s (%s)" % (tinfo.get("cell") or "", tinfo.get("numeric"))
        rows.append([fld, str(r.get("value") or ""), str(r.get("status") or ""), str(r.get("where") or ""), tcell])
    calcs = rec.get("calcs") or []
    if calcs:
        rows.append(["", "", "", "", ""])
        rows.append(["Calculation", "Action", "Status", "Result", ""])
        for i, c in enumerate(calcs, 1):
            args = c.get("args") or {}
            st = (res.get("calcs") or [])[i - 1]["status"] if i <= len(res.get("calcs") or []) else ""
            rows.append([
                str(args.get("label") or f"calc_{i}"),
                str(args.get("action") or ""),
                str(st),
                str(c.get("result") or "")[:240],
                "",
            ])
    return rows


def export_checked_pdf(checked_path: Path, *, env=None) -> tuple[Path | None, str]:
    """Export a CHECKED .xlsx/.docx to a sibling .pdf through the xlsx_fresh LibreOffice fence.

    NEVER overwrites an existing .pdf. Refuses .xlsx files that fail scan_outside or Office mode without bwrap.
    Returns (pdf_path, '') on success, or (None, reason).
    """
    from . import xlsx_fresh
    import shutil
    import subprocess
    import tempfile

    ext = checked_path.suffix.lower()
    if ext not in (".xlsx", ".docx"):
        return None, f"PDF export supports .xlsx and .docx (got {ext})"
    pdf_dst = checked_path.with_suffix(".pdf")
    if pdf_dst.exists():
        return None, f"refused: {pdf_dst.name} already exists (PDF export never overwrites)"
    if ext == ".xlsx":
        try:
            with zipfile.ZipFile(checked_path, "r") as zf:
                outside = xlsx_fresh.scan_outside(zf, _read_zip_member)
            if outside:
                return None, "refused: file reaches outside (%s); LibreOffice was not started" % "; ".join(outside[:3])
        except Exception as exc:  # noqa: BLE001
            return None, f"refused: could not scan workbook ({type(exc).__name__})"
    if xlsx_fresh.office_mode(env) and xlsx_fresh.no_network_prefix() is None:
        return None, "Office mode: LibreOffice may only run with no network and this computer cannot give it that"
    exe = xlsx_fresh.soffice_path()
    if not exe:
        return None, "LibreOffice is not installed here"
    try:
        with tempfile.TemporaryDirectory(prefix="crissa-pdf-") as td:
            t = Path(td)
            (t / "in").mkdir()
            (t / "out").mkdir()
            prof = t / "lo-profile" / "user"
            prof.mkdir(parents=True)
            (prof / "registrymodifications.xcu").write_text(xlsx_fresh._XCU, encoding="utf-8")
            src_copy = t / "in" / checked_path.name
            shutil.copyfile(checked_path, src_copy)
            run_env = {"PATH": os.environ.get("PATH", ""), "HOME": str(t), "LANG": "C.UTF-8"}
            pre = xlsx_fresh.no_network_prefix() or []
            if pre:
                pre = pre + ["--tmpfs", "/tmp", "--bind", str(t), str(t)]
            r = subprocess.run(
                pre + [exe, "-env:UserInstallation=file://" + str(t / "lo-profile"), "--headless", "--norestore",
                       "--nolockcheck", "--convert-to", "pdf", "--outdir", str(t / "out"), str(src_copy)],
                capture_output=True, text=True, timeout=xlsx_fresh.LO_TIMEOUT_S, env=run_env, cwd=str(t),
            )
            built = t / "out" / (checked_path.stem + ".pdf")
            if r.returncode != 0 or not built.is_file():
                return None, "LibreOffice could not export PDF"
            data = built.read_bytes()
            with open(pdf_dst, "xb") as fp:
                fp.write(data)
            return pdf_dst, ""
    except FileExistsError:
        return None, f"refused: {pdf_dst.name} already exists (PDF export never overwrites)"
    except Exception as exc:  # noqa: BLE001
        return None, f"PDF export failed ({type(exc).__name__})"


def _meaning_round(rec: dict, path: Path, roots, ask) -> dict:
    """(b30 12-23, D; CRISSA_REVIEW_MEANING = report) The meaning question, once per check, in the judge's thread: {mode, asked, answers}.
    It holds nothing. In Office the answers keep the field and the verdict, not the words."""
    out = {"mode": "report", "asked": 0, "answers": []}
    try:
        units, _n = source_units(list(rec.get("reads") or []), roots, template_path=str(rec.get("template_path") or ""))
        tpl = str(rec.get("template_path") or rec.get("template") or "")
        fixed, _note = copied_map(tpl, [str(f.get("name")) for f in rec.get("fields") or []], roots)
        try:
            from . import job_chain
            labels = job_chain.field_labels(tpl, roots)
        except Exception:  # noqa: BLE001
            labels = {}
        items = meaning_items(rec, units, fixed, labels)
        if not items:
            return out
        out["asked"] = len(items)
        out["answers"] = meaning_answers((ask or ask_brain)(meaning_messages(items)), items)
    except Exception as exc:  # noqa: BLE001
        out["error"] = type(exc).__name__
        return out
    try:
        from . import file_skill_call
        if file_skill_call.office():
            out["answers"] = [{"field": x["field"], "fits": x["fits"]} for x in out["answers"]]
    except Exception:  # noqa: BLE001
        pass
    return out


def _run_inner(name: str, args: dict, *, roots=None, out_dir: Path | None = None, ask=None, today: str = "") -> str:
    if not _is_user():
        return "review_deliverable works only for the person who is identified here; nothing was checked."
    from . import template_fill
    a = args if isinstance(args, dict) else {}
    out_root = (out_dir or template_fill.output_dir()).resolve()
    nm = str(a.get("deliverable") or "").strip()
    if not nm or "/" in nm or "\\" in nm or ".." in nm or nm.startswith("."):
        return "review_deliverable needs the draft's plain file name in the outputs folder."
    path = (out_root / nm).resolve()
    try:
        path.relative_to(out_root)
    except ValueError:
        return "Refused: the file is not in the outputs folder."
    if not path.is_file():
        return "No file %s in the outputs folder." % nm
    if review_stamp.tag_of(path.name) in ("CHECKED", "APPROVED"):
        return "%s is already a %s copy; nothing to do." % (path.name, review_stamp.tag_of(path.name))
    rec = load_record(path)
    if not rec:
        return ("%s has no fill record beside it (%s), so its figures cannot be traced; it stays unchecked."
                % (path.name, record_path(path).name))
    n_done = int(rec.get("reviews") or 0)
    if n_done >= MAX_REVIEWS:
        return ("%s was checked %d times and is still a DRAFT, so no third check runs. Tell the User in one plain sentence that "
                "it is still a draft after %d checks and which figures remain: %s" % (
                    path.name, n_done, n_done, "; ".join(rec.get("last_fixes") or ["see the table"])[:600]))
    rec = merge_since_fill(rec)                    # reads and calculations made AFTER the fill count too (the repair round)
    res = check(rec, path, roots=roots)
    n_now = n_done + 1
    sub_note = ""
    if sub_on() and not res["flags"]:
        try:
            units, _n = source_units(list(rec.get("reads") or []), roots)
            text, _g = deliverable_text_and_grids(path)
            msgs, cut = sub_messages(units, text)
            sub_flags, proofs = sub_findings((ask or ask_brain)(msgs), units)
            res["flags"] += sub_flags
            res["why"] = list(res.get("why") or []) + [flag_reason(f) for f in sub_flags]
            sub_note = " The blind reviewer proved %d figure(s) from the sources%s." % (proofs, " (it saw part of them only)" if cut else "")
        except Exception as exc:  # noqa: BLE001
            res["flags"].append("SUB: the blind reviewer could not run (%s)" % type(exc).__name__)
            res["why"] = list(res.get("why") or []) + [flag_reason(res["flags"][-1])]
    LAST_DETAIL.update(ok=True, deliverable=path.name, rows=res["rows"], flags=list(res["flags"]), traced=res["traced"],
                       figures=res["figures"], verdict="CHECKED" if not res["flags"] else "FAILED", stamp="", notes=res["notes"],
                       why=list(res.get("why") or []), reasons=reasons_text(res.get("why") or []),
                       spoken=spoken_first(res.get("why") or [], path.name) if res["flags"] else "")
    if copied_mode() != "off":
        rec["copied_would"] = list(res.get("copied_would") or [])
        if res.get("copied_note"):
            rec["copied_check"] = "not made: " + res["copied_note"]
        else:
            rec.pop("copied_check", None)
        if res.get("copied_failed"):
            rec["copied_would_hold"] = True               # a check that was due and could not be made: mode 1 holds the file for it
        else:
            rec.pop("copied_would_hold", None)
    if standard_met_mode() == "report":
        rec["standard_met_would"] = list(res.get("standard_met_would") or [])
    else:
        rec.pop("standard_met_would", None)
    if meaning_mode() == "report" and not res["flags"] and getattr(_TRUST, "on", False):       # the judge's thread only, never a turn
        rec["meaning"] = _meaning_round(rec, path, roots, ask)
        LAST_DETAIL.update(meaning_asked=int(rec["meaning"].get("asked") or 0),
                           meaning_no=sum(1 for x in rec["meaning"].get("answers") or [] if x.get("fits") is False))
    else:
        rec.pop("meaning", None)
    if template_source_mode() == "report":
        rec["template_source_would"] = list(res.get("template_source_would") or [])
    else:
        rec.pop("template_source_would", None)
    rec.update(reviews=n_now, last_fixes=res["fixes"][:12], last_flags=res["flags"][:12], last_reasons=list(res.get("why") or [])[:40])
    _save_record(path, rec)
    LAST_DETAIL.update(review_n=n_now)
    if res["flags"]:
        LAST_DETAIL["clear_sheet"] = True
        if n_now >= MAX_REVIEWS:
            tail = ("This was check %d of %d: it STAYS A DRAFT. Tell the User in one plain sentence that it is still a draft after "
                    "%d checks and which figures are not cleared." % (n_now, MAX_REVIEWS, n_now))
        else:
            tail = ("Check %d of %d. Fix each one below, then call review_deliverable on %s again (one more check is allowed); "
                    "if you cannot fix them, tell the User in one plain sentence." % (n_now, MAX_REVIEWS, path.name))
        return ("REVIEW FAILED: %d problem(s) in %s; no CHECKED copy was written. %s\n%s\nTO CLEAR EACH:\n- %s\n---\n%s" % (
            len(res["flags"]), path.name, tail, reasons_text(res.get("why") or [flag_reason(f) for f in res["flags"]]),
            "\n- ".join(res["fixes"][:10] or res["flags"][:10]), table_text(res)))
    date = today or datetime.date.today().isoformat()
    stamp = review_stamp.checked_text(date, res["traced"])
    dst = out_root / review_stamp.tag_name(path.name, "CHECKED")
    if dst.exists():
        return "REVIEW PASSED (%d figures traced) but %s already exists; existing files are never overwritten.\n%s" % (
            res["traced"], dst.name, table_text(res))
    sources_rows = build_sources_rows(rec, res) if sources_tab_on() else None
    where = review_stamp.stamp_file(
        path, dst, stamp,
        detail="%s | draft: %s | sources: %s" % (
            stamp, path.name, ", ".join(sorted({u["file"] for u in (source_units(list(rec.get("reads") or []), roots)[0])}))[:300]),
        sources_rows=sources_rows,
    )
    pdf_note = ""
    pdf_file = ""
    if bool(a.get("export_pdf", False)) or pdf_export_on():
        pdf_path, pdf_err = export_checked_pdf(dst)
        if pdf_path is not None:
            pdf_file = pdf_path.name
            pdf_note = f" Exported PDF: {pdf_path.name}."
        elif pdf_err:
            pdf_note = f" PDF export skipped: {pdf_err}."
    rec2 = dict(rec, status="CHECKED", checked_on=date, traced=res["traced"], draft=path.name, checked_file=dst.name)
    if pdf_file:
        rec2["pdf_file"] = pdf_file
    with open(record_path(dst), "x", encoding="utf-8") as f:
        json.dump(rec2, f, indent=1)
    rec.update(status="DRAFT (checked copy: %s)" % dst.name)
    _save_record(path, rec)
    LAST_DETAIL.update(stamp=stamp, checked_file=dst.name, where=where)
    qual = ""
    if review_stamp.marks_on():
        stars = [f for f in rec.get("fields") or [] if f.get("starred")]
        if stars:
            qual = (" Say the file is checked now, with its DRAFT mark gone. A starred figure stays worked out and not stated in the documents: "
                    "say that in a few words, once per figure; a Not stated* field is named with what is missing.")
    return "REVIEW PASSED: %d figures traced, nothing left over, every sum re-added. Wrote %s (%s; stamp: %s).%s%s%s\n%s" % (
        res["traced"], dst.name, "the draft stays", where, sub_note, pdf_note, qual, table_text(res))


def run(name: str, args: dict, *, roots=None, out_dir: Path | None = None, ask=None, today: str = "") -> str:
    with _RUN_LOCK:
        LAST_DETAIL.clear()
        try:
            raw = _run_inner(name, args, roots=roots, out_dir=out_dir, ask=ask, today=today)
        except Exception as exc:  # noqa: BLE001
            raw = "review_deliverable stopped: %s" % exc
        return cap_tool_output(raw, MAX_RESULT_CHARS)


def run_detail(name: str, args: dict, **kw) -> tuple[str, dict]:
    """(build 30) run() and its detail together, under the lock; the detail of a turn's own check that is waiting to be taken is
    put back afterwards, so the judge's check in the background never steals it."""
    with _RUN_LOCK:
        keep = dict(LAST_DETAIL)
        res = run(name, args, **kw)
        det = take_detail()
        LAST_DETAIL.clear()
        LAST_DETAIL.update(keep)
        return res, det
