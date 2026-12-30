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
import sys
import threading
import urllib.request
import zipfile
from pathlib import Path

from . import fix_line_facts as _ffl, fix_line_shown as _fls, review_ledger, review_stamp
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


ROW_WHOLE_ENV = "CRISSA_REVIEW_ROW_WHOLE"


def stated_whole_on(env=None) -> bool:
    """(CRISSA_REVIEW_STATED_WHOLE, default 1; 0 = as before: any place that rounds the same way counts as stating the figure.) For the
    scratch-sum decision only, a document states a figure of the file where it shows every digit the file shows: the same number, or the
    file's is the document's rounded. A place that shows fewer digits (a '1.2' beside the file's 1.216) does not state it."""
    e = os.environ if env is None else env
    return str(e.get("CRISSA_REVIEW_STATED_WHOLE", "1")).strip().lower() not in ("0", "false", "no", "off", "")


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
# b31 S61: a dash is a minus sign only when it touches its figure (or the $ before it): "-$500", "-5%". A dash with a space after it
# ("... - $55,877.50 per month", "3 - 5 months", a list item) joins words or marks a range and gives the figure no sign.
_NUM = re.compile(r"(?<![\w.])(\()?\s*(-(?=[$\d.]))?\s*\$?\s*(\d[\d,]*(?:\.\d+)?|\.\d+)\s*(%|x\b|mm\b|bn\b|million\b|billion\b|thousand\b|[kmb]\b)?",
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


def _same_whole(a: float, ad: int, b: float, bd: int) -> bool:
    """a (the file's figure, shown to ad decimals) is stated WHOLE by b (a document's, shown to bd): the same number, or a is b rounded
    to a's own shorter precision. A b that shows fewer digits than a is not it: a's further digits are in no document."""
    if abs(a - b) <= 1e-9 * max(1.0, abs(a), abs(b)):
        return True
    return bd > ad and _same(a, ad, b, bd)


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
                out.append({"file": name, "place": place, "text": body, "ocr": is_ocr,
                            **({"ocr_chars": int((_m or {}).get("ocr_chars", {}).get(int(pno), 0))} if is_ocr and "ocr_chars" in (_m or {}) else {})})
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
            units.extend(struck_units(p, notes, form=is_form))       # b31 N4: a clause the other side struck out whole is a place to cite
        except Exception as exc:  # noqa: BLE001
            notes.append("source %s not read: %s" % (p.name, type(exc).__name__))
    return units[:MAX_UNITS * 4], notes


def _match(v: float, d: int, raw: str, s: float, sd: int, sraw: str, whole: bool = False) -> bool:
    """THE TRACE RULE (tight): the same number, or the same number rounded to the shorter one's own displayed precision
    ($9.6M and 9,600,000; 6.5 and 6.50), or a PERCENT against its decimal (6.5% in a memo, 0.065 in a cell; office files
    store percents as decimals), compared at the same precision: v / 100 against s, to two more decimals. Nothing looser.
    CAN WRONGLY ACCEPT: a 6.5% in a memo against an unrelated 0.065 (a ratio, a rate of something else) that is in a source;
    a rounded figure whose source is a different quantity with the same leading digits (9.6M against 9,640,000 of another line).
    whole (24 Dec): v is the file's figure and s a document's; the same rule, but only where s shows every digit v shows (`_same_whole`).
    The loose rule also takes a file's 1.216x against a memo's '1.2 miles': right for 'is this number anywhere', wrong for 'does a
    document state this figure'."""
    same = _same_whole if whole else _same
    if same(v, d, s, sd):
        return True
    vp, sp = "%" in raw, "%" in sraw
    if vp and not sp and same(v / 100.0, d + 2, s, sd):
        return True
    if sp and not vp and same(v, d, s / 100.0, sd + 2):
        return True
    # 12-23: brackets round a figure of the WRITTEN value are forgiven ('three months of fees ($54,000)' against the fact 54000:
    # prose brackets or an accounting negative, the notation cannot say which). The reader made it negative with no minus in its raw
    # text; it is traced once more by its size. A SOURCE's accounting negative still needs a negative value; a minus is never forgiven.
    # CAN WRONGLY ACCEPT: a bracketed loss in a memo against a source that states the same amount as a gain.
    if v < 0 and "-" not in raw and s > 0:
        return _match(-v, d, raw + "-", s, sd, sraw, whole)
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
                qualify: str = "", strict: bool = False, whole: bool = False) -> dict | None:
    """Prefer a non-OCR unit when one matches; return an OCR unit only when non_ocr_only=False and no non-OCR hit exists.
    label (b30): when given, the number must sit beside words that fit the field's label ('Loan Amount' never clears 'Purchase Price');
    the words are the figure's OWN (its kind and its neighbours), not the whole line.
    whole: only a place that shows every digit of the value (see `_match`); a rounder place is passed by."""
    ocr_hit = None
    quals = _source_qualifiers(label or qualify, units, docs_only=not label) if (label or qualify) else []
    for u in units:
        is_ocr = _unit_is_ocr(u)
        if non_ocr_only and is_ocr:
            continue
        if quals and not all(q.search("%s %s" % (u.get("file", ""), u.get("place", ""))) for q in quals):
            continue
        for v, d, sraw, st, en in _numbers_pos(u["text"]):
            if _match_exact(value, dec, raw, v, d, sraw) if strict else _match(value, dec, raw, v, d, sraw, whole):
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
    "limit_check": ("value", "limit"),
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
_AGAIN_OLD = _fls.AGAIN_OLD                      # b31 S74 mend 1: ONE source for the 'fill again' tail (fix_line_shown)
_AGAIN_NEW = _fls.AGAIN_NEW


def fix_rows_on(env=None) -> bool:
    """(CRISSA_FILL_FIX_ROWS, code default 0; b31 fix-rows.) 1 = a fill of a held draft's template repairs only the rows the checker named,
    so the checker's fix lines no longer say 'fill again under a new name'."""
    e = os.environ if env is None else env
    return str(e.get("CRISSA_FILL_FIX_ROWS", "0")).strip().lower() in ("1", "true", "yes", "on")


def row_fix_words(fix: str) -> str:
    """A fix line as the checker wrote it, or (CRISSA_FILL_FIX_ROWS 1) with its 'fill again under a new name' tail naming the row fix."""
    if not fix_rows_on():
        return fix
    for old, new in zip(_AGAIN_OLD, _AGAIN_NEW):
        fix = fix.replace(old, new)
    return fix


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


def join_calcs_for_record(rec: dict, roots=None) -> dict:
    """(b31 S66, under CRISSA_FILL_PERIOD_JOIN_SUMS; at 0 the record itself comes back.) The review of a list WHATEVER road made it gets the
    period join's calculations a job's review gets: made by the one function (typed_rows.run_period_join_calcs) from the documents the record
    read, kept in the record's calculations (period_join: True; first, as the job made them) when a field of the list carries one of their
    figures. A calculation the record already holds (same arguments and result) is not added twice. Any trouble: the record as it was."""
    try:
        from . import typed_rows
        if not typed_rows.period_join_sums_on():
            return rec
        docs: list[str] = []
        for r in rec.get("reads") or []:
            pth = str((r or {}).get("path") or "")
            if pth and not r.get("own_output") and pth not in docs:
                docs.append(pth)
        if not docs:
            return rec
        fields = None
        try:
            from . import job_chain
            fields = job_chain._placeholders(str(rec.get("template_path") or ""), roots)
        except Exception:  # noqa: BLE001 - no template rows: the join stays untied, its calculations are the same
            fields = None
        made: list[dict] = []
        typed_rows.run_period_join_calcs({}, docs, str(rec.get("template_path") or ""), roots, fields, calc_out=made)
        held = {(json.dumps(c.get("args"), sort_keys=True), str(c.get("result"))) for c in rec.get("calcs") or []}
        new = [m for m in made if (json.dumps(m.get("args"), sort_keys=True), str(m.get("result"))) not in held]
        if not new:
            return rec
        have = [numbers(str(f.get("value") or "")) for f in rec.get("fields") or []]
        if not any(_match(v, d, raw, x, xd, xr) for fig in have for v, d, raw in fig
                   for m in new for x, xd, xr in numbers(str(m.get("result") or ""))):
            return rec
        import time
        at = float(rec.get("made_at") or 0) or time.time()
        add = [{"kind": "calc", "ts": at, "args": m["args"], "result": m["result"], "label": str(m.get("label") or "")[:80],
                "period_join": True} for m in new]
        return dict(rec, calcs=add + list(rec.get("calcs") or []))
    except Exception:  # noqa: BLE001
        return rec


def _save_record(draft: Path, rec: dict) -> None:
    """Our own record file is rewritten whole by a temp file and a rename (a deliverable never is)."""
    p = record_path(draft)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(rec, indent=1), encoding="utf-8")
    os.replace(tmp, p)


def review_not_stated_fr_mode() -> str:
    from . import review_not_stated
    return review_not_stated.fix_round_holds_mode()


def _nothing_traced_on() -> bool:
    try:
        from . import review_not_stated
        return review_not_stated.nothing_traced_mode() == "1"
    except Exception:  # noqa: BLE001
        return False


def load_record(draft: Path) -> dict | None:
    try:
        d = json.loads(record_path(draft).read_text(encoding="utf-8"))
        if (isinstance(d, dict) and str(d.get("output") or "") and Path(str(d["output"])).suffix.lower() != Path(draft).suffix.lower()
                and _nothing_traced_on()):
            return None                                   # a record belongs to the kind of file it was written for (a prose file takes no sheet's record)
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
    elif k == "NOT TRACED" and str(r.get("field")) == "the file":
        first = "no figure of it was traced and no quotation proved at its clause"
    elif k == "MEMO VS LIST":
        first = "%s says %s, but the checklist worked out a different date for it" % (f, v)
    elif k == "STALE":
        first = "%s was worked out from a figure the last round changed" % f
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
        t = job_chain._twins_dir()                    # b31 12-28: an open-loop job's working copy of a blank-cell form (one folder per job)
        if p.is_absolute() and p.parent.parent.resolve() == t.resolve():
            return list(roots if roots is not None else []) + [p.parent.resolve()]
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
                             "ask_fix": _ffl.standard_met(name, _commas(gave[0][2]), _commas(sraw), sdoc["file"], sdoc["place"], other_txt),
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


# ------------------------------------------------------------------ a silent row is PROVED before CHECKED (CRISSA_REVIEW_SILENT_PROOF)
SILENT_ENV = "CRISSA_REVIEW_SILENT_PROOF"
SILENT_KIND = "NOT PROVED SILENT"
SILENT_RUN = 3            # this many words in a row, as a document writes them, are a quote of it
SILENT_REF_MAX = 60       # a clause reference is a short cell (the facts' own line between a figure and a statement)
_SIL_HEAD = re.compile(r"^\s*((?:[A-Za-z]\.)?\d+(?:\.\d+)*)([.):])?\s+\S")                    # '11.1 The Client ...', '9. Data ...', 'B.2 Payment'
_SIL_LABEL = re.compile(r"(?<![\w.,$])((?:[A-Za-z]\.)?\d+(?:\.\d+)*)(?![\w%]|[.,]\d)")


def silent_mode(env=None) -> str:
    """(CRISSA_REVIEW_SILENT_PROOF, default 'report'; b31 12-24: a table row that reads Not stated, or gives no words and no figure of the
    documents, while the row's own clause reference or subject IS in a document that was read and the reader of that document did not
    report the point as not found). '1' = the file stays a DRAFT with the flag NOT PROVED SILENT; 'report' = the record names the fields
    (silent_would, silent_reasons) and nothing is held; '0' = off. Returns '1' | 'report' | '0'."""
    e = os.environ if env is None else env
    v = str(e.get(SILENT_ENV, "report")).strip().lower()
    if v in ("0", "false", "no", "off"):
        return "0"
    return "1" if v in ("1", "true", "yes", "on") else "report"


def _sil_toks(s: str) -> list:
    return re.findall(r"[a-z]+|\d+(?:[.,]\d+)*", str(s or "").lower())


def _sil_grams(toks: list, n: int = SILENT_RUN) -> set:
    return {tuple(toks[i:i + n]) for i in range(len(toks) - n + 1)}


def clause_labels(value: str) -> list:
    """The clause numbers a cell names ('Clause 6.2 and Schedule B clause B.2' -> ['6.2', 'b.2']; '$2,000,000' and '99.9%' -> none)."""
    from . import review_dates
    return [m.group(1).lower() for m in _SIL_LABEL.finditer(review_dates.blank_dates(value))]       # the numbers of a full date are no clause


_CL_WORD = r"(?:clauses?|sections?|articles?)"
_GOV_WORD = re.compile(r"([^\W\d_]+)\s*$")                 # the word that stands directly before a number (letters only; punctuation or a digit before it ends the look)
_GOV_CLAUSE = re.compile(r"^%s$" % _CL_WORD, re.I)
_GOV_JOIN = re.compile(r"^(?:and|or)$", re.I)             # the two words _LEAD_SEP also reads as a list's join


def cell_labels(value: str) -> list:
    """(b31 S23 a2) The clause numbers a CLAUSE-COLUMN cell names: clause_labels, less every number that another word governs. A number is a
    clause label when it stands by itself in the reference ('5', '(3.1)', 'Lease, 3.1'), after the clause word `_CL_WORD` reads ('Clause 5'),
    or after the join of a list that has just named a label ('Clauses 1.4 and 2.1'). A number that stands directly after any OTHER word is
    that word's number ('Effective Date line (line 5)', '(checklist 12)', 'page 3'): by structure, no list of such words."""
    from . import review_dates
    v = review_dates.blank_dates(value)
    out, last_end = [], -1
    for m in _SIL_LABEL.finditer(v):
        w = _GOV_WORD.search(v[:m.start()])
        ok = True
        if w and not m.group(1)[0].isalpha():          # a lettered label ('B.2') is a label by its own form
            word = w.group(1)
            if _GOV_CLAUSE.match(word):
                ok = True
            elif _GOV_JOIN.match(word):
                gap = re.sub(r"\([^()]*\)", " ", v[last_end:w.start()]) if last_end >= 0 else "x"       # what stands between the last label and the join: separators, or a bracket
                ok = not re.search(r"[^\W\d_]", gap)
            else:
                ok = False
        if ok:
            out.append(m.group(1).lower())
            last_end = m.end()
    return out


_LEAD_LABEL = re.compile(r"(?:%s\s+)?((?:[A-Za-z]\.)?\d+(?:\.\d+)*)(?![\w%%]|[.,]\d)" % _CL_WORD, re.I)
_LEAD_SEP = re.compile(r"\s*(?:,|;|&|/|\band\b|\bor\b)\s*", re.I)


def leading_labels(value: str) -> list:
    """The clause numbers a cell BEGINS with ('1.2 "Discloser" means ...' -> ['1.2']; '6.2, 6.3 and 7.1 Each invoice ...' -> three; 'Effective
    Date: 14 December 2026' -> none). Structure only: a number at the very start, then further numbers only across a comma / 'and' / 'or'."""
    from . import review_dates
    s, pos, out = review_dates.blank_dates(value), 0, []
    while True:
        m = _LEAD_LABEL.match(s, pos)
        if not m:
            break
        out.append(m.group(1).lower().strip("."))
        n = _LEAD_SEP.match(s, m.end())
        if not n:
            break
        pos = n.end()
    return out


_LIST_SEG_MAX = 120                      # one part of a cell that lists '<document>, <clause>' references is a document's name and a number, not prose
_LIST_NUMS = re.compile(r"^(?:%s\s+)?(?:(?:[A-Za-z]\.)?\d+(?:\.\d+)*)(?:\s*(?:,|;|&|/|\band\b|\bor\b)\s*(?:(?:[A-Za-z]\.)?\d+(?:\.\d+)*))*$" % _CL_WORD, re.I)


_LIST_END = re.compile(r"(?:%s)\s+(?:[A-Za-z]\.)?\d+(?:\.\d+)*$" % _CL_WORD, re.I)


def listed_labels(value: str) -> list:
    """(b31 quote-proof-holes (i)) The clause numbers of a LONG clause cell that lists its references as parts ('<document>, <clause>' parts
    cut at ';': 'Office Lease, Clause 3.1; First Amendment to Office Lease, Clause 2'). Read by STRUCTURE: a cell with no quotation mark in
    it (a finding has them), each part of it short, the part's own tail after its last comma that is nothing but a clause number or numbers
    ('Clause 3.1', '3.1, 3.2', '4.1 and 4.2'). A part whose tail is words names no clause. Never a word list: the clause word is the one
    `leading_labels` already reads."""
    from . import review_dates
    v = review_dates.blank_dates(str(value or ""))
    if not v.strip() or re.search(r"[\"\u201c\u201d]", v):
        return []
    out: list = []
    for seg in v.split(";"):
        seg = seg.strip()
        if not seg or len(seg) > _LIST_SEG_MAX:
            continue
        pieces = [x.strip() for x in seg.split(",")]
        tail: list = []
        for i in range(len(pieces) - 1, -1, -1):             # from the right, while the piece is a number (list)
            if pieces[i] and _LIST_NUMS.match(pieces[i]):
                tail.insert(0, pieces[i])
            else:
                break
        if not tail:                                         # no comma before the number: '<document> Clause 3.1'
            m = _LIST_END.search(seg)
            if m:
                tail = [m.group(0)]
        for t in tail:
            out += [m.group(1).lower().strip(".") for m in _LEAD_LABEL.finditer(t)]
    return out


def long_refs(value: str) -> list:
    """The clause numbers a LONG clause cell (over SILENT_REF_MAX, or with quotation marks) names: the number it begins with, else the
    parts it lists (`listed_labels`)."""
    return leading_labels(value) or listed_labels(value)


def cell_refs(value: str) -> list:
    """(b31 check-holes (a)) The clause numbers a CLAUSE-COLUMN cell names. A short bare cell is read whole, as clause_labels reads it. A cell
    that carries words after its number (longer than a bare reference, or with quotation marks in it) is read by the number it BEGINS with:
    the brain put the clause number and words into the clause column, and a number inside those words ('Clause 2 does not apply') is not
    the row's reference. A cell that begins with no number names none."""
    v = str(value or "").strip()
    if not v or (len(v) <= SILENT_REF_MAX and not re.search(r"[\"\u201c\u201d]", v)):
        return cell_labels(v)
    return long_refs(v)


def clause_heads(units: list[dict]) -> dict:
    """{file: {clause number: the place whose line starts with it}} for the documents read (never the form itself). A line that starts
    with a number and goes on in words is a numbered clause or heading; a bare whole number needs its own mark ('9. Data ...')."""
    out: dict = {}
    for u in units:
        if u.get("form"):
            continue
        for ln in str(u.get("text") or "").splitlines():
            m = _SIL_HEAD.match(ln)
            if m and ("." in m.group(1) or m.group(2)):
                out.setdefault(u["file"], {}).setdefault(m.group(1).lower(), u)
    return out


def _sil_resolve(label: str, heads: dict):
    """The place of a clause number in one file's heads: its own line, else the first clause under it ('9' -> '9.1')."""
    if label in heads:
        return heads[label]
    return next((u for k, u in heads.items() if k.startswith(label + ".")), None)


def template_rows(template: str, field_names, roots=None) -> list[dict]:
    """The TABLE ROWS of a template that hold two or more fields: [{title, fields: [(column, field)], printed: [text]}], read from the
    template alone (a workbook's rows; the tables of a .docx / .md). [] on any trouble or for a kind with no rows."""
    names = set(field_names)
    try:
        from . import job_chain, local_docs, template_fill
        src, err = local_docs.resolve_readable_file(template, roots=_copied_roots(template, roots))
        if err or src is None or src.suffix.lower() not in READ_KINDS:
            return []
        ph = re.compile(template_fill.PLACEHOLDER_RE)
        table: list = []                                    # [(row key, [(column key, text)])], cells left to right
        if src.suffix.lower() == ".xlsx":
            rows: dict = {}
            for place, text in _xlsx_cells(src):
                m = re.match(r"^(.+)!([A-Z]+)(\d+)$", place)
                if m:
                    rows.setdefault((m.group(1), int(m.group(3))), []).append(((m.group(1), m.group(2)), text))
            for key in sorted(rows):
                table.append((key, sorted(rows[key], key=lambda ct: (len(ct[0][1]), ct[0][1]))))
        else:
            grids = _grids_docx(src) if src.suffix.lower() == ".docx" else _grids_text(src)
            for gi, g in enumerate(grids):
                for ri, row in enumerate(g[1:], 1):
                    table.append(((gi, ri), [((gi, ci), t) for ci, t in enumerate(row)]))
        out = []
        for _key, cells in table:
            fields = []
            for col, text in cells:
                single = ph.fullmatch(str(text).strip())
                if single and single.group(1) in names:
                    fields.append((col, single.group(1)))
            if len(fields) < 2:
                continue
            texts = [str(t) for _c, t in cells]
            out.append({"title": " ".join(job_chain._row_title(texts, ph).split()), "fields": fields,
                        "printed": [" ".join(t.split()) for t in texts if t and not ph.search(t) and re.search(r"[A-Za-z]", t)]})
        return out
    except Exception:  # noqa: BLE001
        return []


def silent_unproved(record: dict, units: list[dict], roots=None, seen: dict | None = None) -> list[dict]:
    """The cells of a clause-by-clause table that say nothing while nothing shows the document is silent. Each hit:
    {field, value, how: 'not stated' | 'no words', by: 'clause' | 'subject', what, file, place, message, says, fix}.
    DECIDED BY STRUCTURE, no list of phrases:
      - the table's rows and columns are the template's own (template_rows);
      - the CLAUSE COLUMN is the column whose short cells name clause numbers that are lines of a document read (clause_heads), in
        two rows at least and half of its filled rows; that document is the one under review. No such column = nothing is judged
        (a finance summary, a memo of lone fields);
      - a cell SAYS NOTHING when it is the fill's own Not stated, or when it shares no run of three words with the document under
        review beyond the row's printed text, and no figure with a document (a clause number is not a figure);
      - a cell is JUDGED when its column is the one answered in the most rows and, among equals, the one that gives the documents'
        words in the most rows (the findings; a column of remarks is not), or when no cell of its row gives any;
      - the point IS THERE when the row's clause reference is a line of a document read, or, with no clause named, when the row's
        title stands in the document under review;
      - silence is PROVED only by the reader of that document: the record's readers list names the field as not found there.
    CAN WRONGLY FLAG: a right 'no clause requires it' written with a clause number beside it and no word of that clause, when no reader
    reported the point (a turn's own fill has no readers). WRONGLY ACCEPTS: an empty sentence that happens to repeat three words or a
    number of the document; a wrong finding with right words; a row whose clause cell is empty and whose title the document never uses."""
    try:
        from .job_chain import NOT_STATED
    except Exception:  # noqa: BLE001
        NOT_STATED = "Not stated"
    marks = review_stamp.marks_on()
    vals: dict = {}
    blank: set = set()
    for f in record.get("fields") or []:
        v = str(f.get("value") if f.get("value") is not None else "")
        if marks:
            v = review_stamp.strip_star(v)[0]
        vals[str(f.get("name"))] = v.strip()
        if not v.strip() or str(f.get("source") or "").startswith("left blank"):
            blank.add(str(f.get("name")))
    rows = template_rows(str(record.get("template_path") or record.get("template") or ""), list(vals), roots)
    if not rows:
        return []
    heads = clause_heads(units)
    if not heads:
        return []
    # the clause column and the document under review
    score: dict = {}
    filled: dict = {}
    for r in rows:
        for col, name in r["fields"]:
            v = vals.get(name, "")
            if not v or v == NOT_STATED:
                continue
            filled[col] = filled.get(col, 0) + 1
            if len(v) > SILENT_REF_MAX:
                continue
            labs = cell_labels(v)
            for file, hs in heads.items():
                if any(_sil_resolve(lab, hs) is not None for lab in labs):
                    score[(col, file)] = score.get((col, file), 0) + 1
    best = sorted(score.items(), key=lambda kv: (-kv[1], str(kv[0])))
    if not best or best[0][1] < 2 or best[0][1] * 2 < filled.get(best[0][0][0], 0):
        return []
    (ccol, dfile), _n = best[0]
    dunits = [u for u in units if u["file"] == dfile and not u.get("form")]
    dgrams: set = set()
    dnums: set = set()
    for u in dunits:
        dgrams |= _sil_grams(_sil_toks(u["text"]))
        dnums |= {round(v, 6) for v, _d, _r in numbers(u["text"])}
    all_heads = {k for hs in heads.values() for k in hs}
    docs = [u for u in units if not u.get("form")]

    def carries(value: str, row: dict, row_labels: list) -> bool:
        own: set = set()
        for t in row["printed"]:
            own |= _sil_grams(_sil_toks(t))
        if (_sil_grams(_sil_toks(value)) - own) & dgrams:
            return True
        skip = set(row_labels) | {lab.split(".")[0] for lab in row_labels}
        for v, d, raw in numbers(value):
            key = re.sub(r"[^\d.]", "", raw).strip(".")
            if _year(raw) or key in skip or ("." in key and key in all_heads):
                continue
            if round(v, 6) in dnums:
                return True
            if (len(re.sub(r"\D", "", raw)) >= 3 or re.search(r"[.%$]", raw)) and find_number(v, d, docs, raw):
                return True
        return False

    proved: dict = {}
    for rd in record.get("readers") or []:
        if isinstance(rd, dict):
            proved.setdefault(Path(str(rd.get("file") or "")).name, set()).update(str(x) for x in rd.get("not_found") or [])
    # each row: is the point there, which cells are judged, which say nothing
    judged_rows = []
    col_carry: dict = {}
    col_n: dict = {}
    for r in rows:
        cname = next((n for c, n in r["fields"] if c == ccol), None)
        if cname is None:
            continue
        labs = cell_labels(vals.get(cname, "")) if len(vals.get(cname, "")) <= SILENT_REF_MAX else []
        cells = []
        for col, name in r["fields"]:
            if col == ccol or name in blank:
                continue
            v = vals.get(name, "")
            ok = v != NOT_STATED and carries(v, r, labs)
            cells.append((col, name, v, ok))
            col_n[col] = col_n.get(col, 0) + 1
            col_carry[col] = col_carry.get(col, 0) + (1 if ok else 0)
        judged_rows.append((r, labs, cells))
    # the findings column: the one the form has answered in the most rows (a finding is owed in every row, a remark is not; a remark
    # with nothing to say is left blank), and among equals the one that gives the documents' words in the most rows (two at least)
    most = max(col_n.values(), default=0)
    top = max((col_carry.get(c, 0) for c in col_n if col_n[c] == most), default=0)
    finding_cols = {c for c in col_n if col_n[c] == most and top >= 2 and col_carry.get(c, 0) == top}
    if seen is not None:                                    # for a replay's table: what was judged
        seen.update(clause_column=ccol, file=dfile, judged=sorted(finding_cols),
                    columns={str(c): [col_carry.get(c, 0), col_n[c]] for c in sorted(col_n, key=str)})
    hits: list[dict] = []
    for r, labs, cells in judged_rows:
        weak = [c for c in cells if not c[3] and c[0] in finding_cols]
        if not weak and cells and not any(c[3] for c in cells):
            weak = [cells[0]]                               # no cell of the row gives anything of the documents
        if not weak:
            continue
        at, lab_hit, file = None, "", dfile
        for lab in labs:                                    # the row's own clause: in the document under review first, else another one read
            _order = [dfile] + [f for f in heads if f != dfile]
            if _cwd().mode() == "1":                        # b31 S58: the document the clause cell names beside the number comes first
                _cc = vals.get(next((n for c, n in r["fields"] if c == ccol), ""), "")
                _nm = _cwd().row_document(lab, [_cc], _cwd().span_titles(clause_spans(units)), {f for f, hs in heads.items() if _sil_resolve(lab, hs) is not None})
                if _nm:
                    _order = [_nm] + [f for f in _order if f != _nm]
            for f2 in _order:
                u = _sil_resolve(lab, heads.get(f2) or {})
                if u is not None:
                    at, lab_hit, file = u, lab, f2
                    break
            if at is not None:
                break
        by = "clause"
        if at is None:
            tt = _sil_toks(r["title"])
            if tt and len("".join(tt)) >= 4:
                at = next((u for u in dunits if tuple(tt) in _sil_grams(_sil_toks(u["text"]), len(tt))), None)
            by = "subject"
        if at is None:
            continue                                        # no clause named and the subject is nowhere in the document: silent
        for _col, name, v, _ok in weak:
            if name in proved.get(Path(file).name, set()):
                continue                                    # the reader of that document reported the point as not found
            how = "not stated" if v == NOT_STATED else "no words"
            what = lab_hit if by == "clause" else r["title"]
            there = ("this row's clause %s is in %s, %s" % (lab_hit, at["file"], at["place"])) if by == "clause" else (
                "this row's subject '%s' is in %s, %s" % (r["title"][:60], at["file"], at["place"]))
            said = ("reads %s" % NOT_STATED) if how == "not stated" else "gives no words and no figure of the documents"
            hits.append({"field": name, "value": v, "how": how, "by": by, "what": what, "file": at["file"], "place": at["place"],
                         "message": "%s: %s %s, but %s, and no reader of that document reported the point as not found" % (
                             SILENT_KIND, name, said, there),
                         "says": "%s, and nothing shows the document is silent on the point" % there,
                         "fix": "%s: %s. Write what it provides on the row's subject in the document's own words (a few exact words or its "
                                "figure); if it does not deal with the subject, say so and quote what it does cover%s" % (name, there, _fls.AGAIN_TAIL)})
    hits += _silent_unshown(record, judged_rows, units, vals, hits)
    return hits


SILENT_UNSHOWN_BY = "clause body not shown"


def _silent_unshown(record: dict, judged_rows: list, units: list[dict], vals: dict, hits: list) -> list[dict]:
    """(b31 clause-whole, S1) A cell that BEGINS with the fill's own Not stated, on a row whose clause reference is a numbered line of a
    document read, while the body of that clause (the line and every sub-clause under it) did not stand whole among what the fill was
    shown: the fill cannot have judged the clause silent. Needs the record's `clause_shown` ({file: [numbered-line labels]}, kept by the
    job); with none, nothing is judged here. A field already named above is not named twice. Same hit shape and the same switch as the
    silent-row check (report: the record names it; 1: the file stays a DRAFT with the flag). By structure only: the cell's first words
    are code's own constant, the clause is the row's own reference, the lines are the document's own."""
    shown_by = record.get("clause_shown")
    fix = record.get("clause_shown_fix") if isinstance(record.get("clause_shown_fix"), dict) else {}       # b31 row-block: the re-written rows of a row-fix round
    fix_fields = set(fix.get("fields") or []) if isinstance(fix.get("shown"), dict) and fix.get("shown") else set()
    if (not isinstance(shown_by, dict) or not shown_by) and not fix_fields:
        return []
    try:
        from .job_chain import NOT_STATED
    except Exception:  # noqa: BLE001
        NOT_STATED = "Not stated"
    spans = clause_spans(units)
    named = {h["field"] for h in hits}
    out: list = []
    for r, labs, cells in judged_rows:
        for _col, name, v, _ok in cells:
            if name in named or not str(v).strip().lower().startswith(NOT_STATED.lower()):
                continue
            for lab in labs:
                f2, block = next(((f, [sp for sp in sps if sp.get("label") and (sp["label"] == lab or sp["label"].startswith(lab + "."))])
                                  for f, sps in spans.items() if any(sp.get("label") and (sp["label"] == lab or sp["label"].startswith(lab + ".")) for sp in sps)),
                                 (None, []))
                if f2 is None:
                    continue
                by = fix["shown"] if name in fix_fields else shown_by       # a re-written row was shown what the fix ask carried; a kept row what the first fill carried
                if not isinstance(by, dict) or not by:
                    continue
                have = set(by.get(Path(f2).name) or [])
                miss = [sp for sp in block if sp["label"] not in have]
                if not miss:
                    continue
                at = miss[0]
                there = "this row's clause %s is in %s, %s" % (lab, f2, at["place"])
                out.append({"field": name, "value": v, "how": "not stated", "by": SILENT_UNSHOWN_BY, "what": lab, "file": f2, "place": at["place"],
                            "message": "%s: %s reads %s, but %s, and its body was not among the lines the fill was shown (not shown: %s)" % (
                                SILENT_KIND, name, NOT_STATED, there, ", ".join(sp["label"] for sp in miss[:6])),
                            "says": "%s, and the fill was not shown it whole" % there,
                            "fix": "%s: %s. Read the clause whole (its line and every sub-clause) and write what it provides on the row's "
                                   "subject in the document's own words; if it does not deal with the subject, say so and quote what it "
                                   "does cover%s" % (name, there, _fls.AGAIN_TAIL)})
                named.add(name)
                break
    return out


# ------------------------------------------------------------------ a quotation is PROVED word for word, at its clause (CRISSA_REVIEW_QUOTE_PROOF)
QUOTE_ENV = "CRISSA_REVIEW_QUOTE_PROOF"
QUOTE_MIN = 3             # this many words in a row between quotation marks are a quotation (the same line as SILENT_RUN); two are a term
QUOTE_KINDS = ("MISQUOTE", "QUOTE NOT AT THE CITED CLAUSE", "QUOTE OF TEXT NOT READ", "NO QUOTE")
_Q_TOK = re.compile(r"[A-Za-z]+|\d+(?:[.,]\d+)*")
_Q_ELIDE = re.compile(r"\[\s*(?:\.\s*){3,}\]|(?:\.\s*){3,}|\u2026")
_Q_DOTTED = re.compile(r"(?<![\w.,$])((?:[A-Za-z]\.\d+|\d+\.\d+)(?:\.\d+)*)(?![\w%]|[.,]\d)")
_Q_CELL = re.compile(r"^.+![A-Z]+\d+$")


def quote_mode(env=None) -> str:
    """(CRISSA_REVIEW_QUOTE_PROOF, default 'report'; b31 12-24, the bar for a legal file: every finding carries its clause and the
    shortest decisive exact quote). In a table with a column of clause references every run of words between double quotation marks
    is looked up word for word in the documents read, AT the clause the row cites, and a row that quotes nothing of its clause is
    named. '1' = the file stays a DRAFT with the flag (MISQUOTE, QUOTE NOT AT THE CITED CLAUSE, QUOTE OF TEXT NOT READ, NO QUOTE);
    'report' = the record names the fields (quote_would, quote_reasons) and nothing is held; '0' = off. Returns '1' | 'report' | '0'."""
    e = os.environ if env is None else env
    v = str(e.get(QUOTE_ENV, "report")).strip().lower()
    if v in ("0", "false", "no", "off"):
        return "0"
    return "1" if v in ("1", "true", "yes", "on") else "report"


QUOTE_IN_FORCE_ENV = "CRISSA_REVIEW_QUOTE_IN_FORCE"
IN_FORCE_KIND = "QUOTE NOT IN FORCE"
_IN_FORCE_HEAD_LINES = 15          # the lines of a document's own start that are read for its date (the first date it writes)


def quote_in_force_mode(env=None) -> str:
    """(CRISSA_REVIEW_QUOTE_IN_FORCE, default 'report'; b31 12-24 fix-sources.) Where the documents read include a later one (by the first
    date each writes in its own opening lines, the order CRISSA_FILL_DOC_LABELS knows) whose own text names a clause by number, and a
    row cites that clause and every quotation it proves is from an EARLIER document: '1' = held with a plain reason and a fix line
    (QUOTE NOT IN FORCE); 'report' = the record and a note name the rows (quote_in_force_would / _reasons), nothing is held; '0' = off.
    Needs the quotation check's table reading (it runs inside quote_proof); with CRISSA_REVIEW_QUOTE_PROOF off it still runs alone."""
    e = os.environ if env is None else env
    v = str(e.get(QUOTE_IN_FORCE_ENV, "report")).strip().lower()
    if v in ("0", "false", "no", "off"):
        return "0"
    return "1" if v in ("1", "true", "yes", "on") else "report"


FIX_LINE_IN_FORCE_ENV = "CRISSA_REVIEW_FIX_LINE_IN_FORCE"


def fix_line_in_force_mode(env=None) -> str:
    """(CRISSA_REVIEW_FIX_LINE_IN_FORCE, default 'report'; b31 S53.) A row held NO QUOTE at a clause that a later document names (a pair the
    job's brain judged 'sets', the same pairs the whole-clause block shows): '1' = the reason's says / where and the fix line name the later
    clause first, with its file and place, as the later text that sets this subject, the cited clause being the earlier text (no claim is made
    about what the later clause does to it; with CRISSA_CLAUSE_WITH_DOCUMENT at 1 only when the pair's earlier clause is the clause the row
    cites in the document the row cites); 'report' = every reason and fix line is as at '0' and the
    record carries what the mended line would be (fix_line_in_force_would); '0' = off, nothing recorded. A row with no pair is never touched."""
    e = os.environ if env is None else env
    v = str(e.get(FIX_LINE_IN_FORCE_ENV, "report")).strip().lower()
    if v in ("0", "false", "no", "off"):
        return "0"
    return "1" if v in ("1", "true", "yes", "on") else "report"


def doc_dates(units: list[dict]) -> dict:
    """{file: (year, month, day)} of the first date each document writes in its first lines (job_chain._first_date's reading); a document
    that writes none is left out (it has no place in the order)."""
    from .job_chain import _first_date
    lines: dict = {}
    for u in units:
        if u.get("form") or _Q_CELL.match(str(u.get("place") or "")):
            continue
        cur = lines.setdefault(u["file"], [])
        if len(cur) < _IN_FORCE_HEAD_LINES:
            cur += [ln.strip() for ln in str(u.get("text") or "").splitlines() if ln.strip()][:_IN_FORCE_HEAD_LINES - len(cur)]
    out: dict = {}
    for f, ls in lines.items():
        dt = _first_date(ls)
        if dt:
            out[f] = dt
    return out


def in_force_hit(proofs: list, dates: dict, spans: dict, heads: dict | None = None, runs: list | None = None) -> dict | None:
    """One row's proofs [(document, cited clause or '')]: {'file', 'clause', 'later'} when EVERY proof is from a document that has a clause
    number cited and a later document (a later first date) whose own text names that clause ('clause / section / article N', N the cited
    number, one of its sub-clauses, or the clause it is under), and no proof is from such a later document; else None.
    CAN WRONGLY FLAG: a later document that names a clause only to keep it ('Section 3.1 is unchanged'), or that says 'clause 2 of this
    Amendment' with the same number. Meaning is not judged here: the note says which document names the clause and the row decides.
    heads (b31 in-force-shown, CRISSA_FILL_IN_FORCE_SHOWN on: in_force_shown.heads_of): a later document counts only when its opening lines tie
    it to the earlier one (in_force_shown.ties: the earlier one's date or title), so a letter that names a clause of the lease is no later
    amendment of it; the answer also carries later_clause, the later document's own number of the clause that names it. None = as before.
    runs (b31 S64, with heads): per proof, the parts of the quoted words as token lists (quote_toks; None for a proof with no words). With them a proof
    counts as REPLACED text only when what is written proves it (replaced_by: the later clause restates the quoted words, or names the clause by number
    and carries its heading), and a row that quotes any clause not so proved quotes text in force and is not named; the answer then also carries
    how = 'restates' when the later clause that proves it does not name the clause by number. None = a clause that is named is named, as before."""
    if heads is not None and runs is not None and len(runs) == len(proofs) and all(r for r in runs):
        return _in_force_hit_proved(proofs, runs, dates, spans, heads)
    first = None
    for file, lab in proofs:
        if not lab or file not in dates:
            return None
        later = None
        later_clause = ""
        how = ""
        for g, gd in sorted(dates.items(), key=lambda kv: kv[1]):
            if g == file or gd <= dates[file]:
                continue
            if heads is not None and not _ifs().ties(g, file, heads, dates):
                continue
            for sp in spans.get(g) or []:
                refs = [m.group(1).lower().strip(".") for m in _Q_CLAUSE_WORD.finditer(sp["text"])]
                if (_ifs().names_clause(sp["text"], lab) if heads is not None else
                        any(r == lab or r.startswith(lab + ".") or lab.startswith(r + ".") for r in refs)):
                    if heads is not None and not _le().admits(file, lab, g, sp.get("label") or "", where="fix-line"):      # b31 S33: the same predicate the block and the proof use
                        continue
                    later = g
                    later_clause = sp.get("label") or ""
                    break
            if later:
                break
            if not later and heads is not None:                  # b31 12-28 (CRISSA_FILL_SUBJECT_PAIRS 1): a later clause the brain picked as changing this clause, naming no number
                for r in _le().in_subject_scope(file, lab):
                    if r.get("later") == g:
                        later, later_clause, how = g, str(r.get("later_clause") or ""), "subject"
                        break
            if later:
                break
        if not later or any(f == later for f, _l in proofs):
            return None
        first = first or ({"file": file, "clause": lab, "later": later} if heads is None else
                          dict({"file": file, "clause": lab, "later": later, "later_clause": later_clause}, **({"how": how} if how else {})))
    return first


def _ifs():
    from . import in_force_shown
    return in_force_shown


def _le():
    from . import later_effect
    return later_effect


def _cwd():
    from . import clause_doc
    return clause_doc


def _nsp():
    from . import not_stated_proof
    return not_stated_proof


def _ab():
    from . import absence_claims
    return absence_claims


RESTATE_RUN = 4            # b31 S64: a later clause restates quoted words when it repeats this many of them in a row (a defined term of three words is not a sentence)


def _longest_run(a: list, b: list) -> int:
    """The length of the longest run of tokens that stands in a row in both lists."""
    best = 0
    for i in range(len(a)):
        for j in range(len(b)):
            k = 0
            while i + k < len(a) and j + k < len(b) and a[i + k] == b[j + k]:
                k += 1
            best = max(best, k)
    return best


def _first_sentence(sp: dict) -> str:
    """The first sentence of a clause, its number left out."""
    text = " ".join(str(sp.get("text") or "").split())
    lab = str(sp.get("label") or "")
    if lab and text.lower().startswith(lab.lower()):
        text = text[len(lab):].lstrip(" .)")
    m = re.match(r"(.+?[.:;])(?:\s|$)", text)
    return m.group(1) if m else text


def _heading_toks(sp: dict) -> list:
    """The tokens of a clause's own heading: the first sentence of the clause, its number left out, when the clause has more words after it
    ('3.5 Early termination by Tenant. At any time ...' -> early termination by tenant); [] for a clause that is that one sentence alone."""
    text = " ".join(str(sp.get("text") or "").split())
    lab = str(sp.get("label") or "")
    if lab and text.lower().startswith(lab.lower()):
        text = text[len(lab):].lstrip(" .)")
    m = re.match(r"(.+?[.:;])(?:\s|$)", text)
    if not m or len(m.group(1)) >= len(text.rstrip()):
        return []
    return quote_toks(m.group(1))


_QUOTED_TERM = re.compile(r"[\"\u201c]([^\"\u201c\u201d]{1,80})[\"\u201d]")


def _defined_term(sp: dict) -> list:
    """The tokens of the term a definition clause opens with ('1.8 "Base Year" means calendar year 2022.' -> base year); [] for any other clause."""
    text = " ".join(str(sp.get("text") or "").split())
    lab = str(sp.get("label") or "")
    if lab and text.lower().startswith(lab.lower()):
        text = text[len(lab):].lstrip(" .)")
    m = re.match(r"[\"\u201c']([^\"\u201c\u201d']{1,80})[\"\u201d']", text)
    return quote_toks(m.group(1)) if m else []


def replaced_by(file: str, lab: str, parts: list, dates: dict, spans: dict, heads: dict) -> dict | None:
    """b31 S64. The later clause that PROVES the quoted words (parts: token lists) of clause lab of `file` are replaced text, or None. A later clause
    qualifies when its document is later than `file`, tied to it by its opening lines (in_force_shown.ties), the job's brain judged it a term the
    parties set (later_effect.admits), and it is ABOUT clause lab: it names the clause by number, or (a definition clause) it puts the term the clause
    defines between quotation marks (it defines it again). About it, it proves the words are replaced when (a) it names the clause and RESTATES them:
    it repeats RESTATE_RUN tokens or more of one part in a row, and the words as a whole do not stand in it unchanged; or (b) it names the clause by
    number and carries the clause's own heading in a row (the clause as a whole is dealt with); or (c) it defines the term again and the words are
    the clause's definition (its first sentence), not carried over unchanged (a term has one meaning). Of several the one that repeats the most wins (then the larger
    share of the words), so a later clause that only relies on the clause does not stand before the one that replaces it.
    {'later', 'later_clause', 'names', 'run'}. NOTHING decides what the later clause means: the proof is words that stand in both places; a clause
    kept or changed in one other part leaves the quoted words in force. A restated run of words with a clause that is not about this one proves nothing
    (stored: 'than twelve (12) months' stands in a clause about the renewal and in the early-termination clause)."""
    own = [sp for sp in spans.get(file) or [] if sp.get("label") == lab]
    htoks = _heading_toks(own[0]) if own else []
    term = _defined_term(own[0]) if own else []
    best = None
    for g, gd in sorted(dates.items(), key=lambda kv: kv[1], reverse=True):
        if g == file or gd <= dates.get(file, gd) or not _ifs().ties(g, file, heads, dates):
            continue
        for sp in spans.get(g) or []:
            if not sp.get("label"):
                continue
            names = _ifs().names_clause(sp["text"], lab)
            if not names and not (term and any(quote_toks(m.group(1)) == term for m in _QUOTED_TERM.finditer(sp["text"]))):
                continue                                    # not about this clause
            lt = quote_toks(sp["text"])
            if all(_run_at(p, lt) >= 0 for p in parts):
                continue                                    # the later clause carries these words unchanged: they stand
            run = max(_longest_run(p, lt) for p in parts)
            titled = bool(names and htoks and _run_at(htoks, lt) >= 0)
            if not names:                                   # it defines the term again: the clause's definition is replaced (a term has one meaning)
                if not own or not all(_run_at(p, quote_toks(_first_sentence(own[0]))) >= 0 for p in parts):
                    continue
            elif run < RESTATE_RUN and not titled:
                continue
            if not _le().admits(file, lab, g, sp["label"], where="fix-line"):
                continue
            share = sum(1 for p in parts for t in p if t in set(lt)) / max(1, sum(len(p) for p in parts))
            cand = {"later": g, "later_clause": sp["label"], "names": names, "run": run, "_k": (run, share)}
            if best is None or cand["_k"] > best["_k"]:
                best = cand
    if best is None:                                        # b31 12-28 (CRISSA_FILL_SUBJECT_PAIRS 1): a later clause the brain picked as changing this clause with no number named; the proof is the pair's own (figures of one unit, or a defined term), and the quoted words must not stand unchanged in it
        for g, gd in sorted(dates.items(), key=lambda kv: kv[1], reverse=True):
            if g == file or gd <= dates.get(file, gd) or not _ifs().ties(g, file, heads, dates):
                continue
            for r in _le().in_subject_scope(file, lab):
                if r.get("later") != g:
                    continue
                lt = quote_toks(" ".join(sp["text"] for sp in spans.get(g) or [] if sp.get("label") == r.get("later_clause")))
                if lt and not all(_run_at(p, lt) >= 0 for p in parts) and _le().admits(file, lab, g, r.get("later_clause"), where="fix-line"):
                    return {"later": g, "later_clause": str(r.get("later_clause")), "names": False, "run": 0, "subject": True}
    return best


def _in_force_hit_proved(proofs: list, runs: list, dates: dict, spans: dict, heads: dict) -> dict | None:
    """in_force_hit with the quoted words: every proof must be replaced text (replaced_by); the answer is the first proof's."""
    first = None
    for (file, lab), parts in zip(proofs, runs):
        if not lab or file not in dates:
            return None
        got = replaced_by(file, lab, parts, dates, spans, heads)
        if got is None:
            return None
        if first is None:
            first = {"file": file, "clause": lab, "later": got["later"], "later_clause": got["later_clause"]}
            if got.get("subject"):
                first["how"] = "subject"
            elif not got["names"]:
                first["how"] = "restates"
    return first


LONE_QUOTE_ENV = "CRISSA_REVIEW_LONE_QUOTE"


def lone_quote_mode(env=None) -> str:
    """(CRISSA_REVIEW_LONE_QUOTE, default 'report'; b31 12-24 check-holes (b).) What becomes of a LONE field (a memo's own summary field, not a
    table row's cell) that NAMES a clause and gives no words of it between quotation marks (NO QUOTE). The foreman's ruling: such a field is
    noted, not held. 'report' = the record (lone_quote_would, lone_quote_reasons) and a note name the fields, nothing is held; '1' = held as a
    table row is (NO QUOTE, under CRISSA_REVIEW_QUOTE_PROOF); '0' = not looked for. This switch governs the NO QUOTE of a lone field ONLY: a lone
    field's MISQUOTE / QUOTE NOT AT THE CITED CLAUSE / QUOTE OF TEXT NOT READ stay under CRISSA_REVIEW_QUOTE_PROOF, as before."""
    e = os.environ if env is None else env
    v = str(e.get(LONE_QUOTE_ENV, "report")).strip().lower()
    if v in ("0", "false", "no", "off"):
        return "0"
    return "1" if v in ("1", "true", "yes", "on") else "report"


QUOTE_MUST_RUN_ENV = "CRISSA_REVIEW_QUOTE_MUST_RUN"
QUOTE_NOT_RUN_KIND = "QUOTATION PROOF NOT RUN"


def quote_must_run_mode(env=None) -> str:
    """(CRISSA_REVIEW_QUOTE_MUST_RUN, code default '0'; b31 quote-proof-holes (i).) The quotation proof must never skip itself in silence. A
    list whose form has a table of rows and whose documents have numbered clauses, and whose clause column the check still cannot find (or
    whose proof broke), got no quotation proof at all: `quote_seen` stayed empty and the list could be stamped CHECKED. '1' = such a list
    stays a DRAFT with the flag QUOTATION PROOF NOT RUN and a true reason; 'report' = the record (quote_not_run_would, quote_not_run_reasons)
    and a note say which proof did not run and why, nothing is held; '0' = not looked for. Needs CRISSA_REVIEW_QUOTE_PROOF on (report or 1).
    Returns '1' | 'report' | '0'."""
    e = os.environ if env is None else env
    v = str(e.get(QUOTE_MUST_RUN_ENV, "0")).strip().lower()
    if v in ("0", "false", "no", "off", ""):
        return "0"
    return "1" if v in ("1", "true", "yes", "on") else "report"


def _cites_clauses(record: dict, rows: list) -> bool:
    """True when a column of the template's table is a column of clause references by its cells alone: two or more of its filled cells name a
    clause number (`cell_refs`), and they are half of that column's filled cells or more."""
    try:
        from .job_chain import NOT_STATED
    except Exception:  # noqa: BLE001
        NOT_STATED = "Not stated"
    vals = {str(f.get("name")): str(f.get("value") if f.get("value") is not None else "").strip() for f in record.get("fields") or []}
    filled: dict = {}
    cites: dict = {}
    for r in rows:
        for col, name in r["fields"]:
            v = vals.get(name, "")
            if not v or v.lower().startswith(NOT_STATED.lower()):
                continue
            filled[col] = filled.get(col, 0) + 1
            if cell_refs(v):                                # a bare reference, or a long cell read by what it begins with / lists
                cites[col] = cites.get(col, 0) + 1
    return any(n >= 2 and n * 2 >= filled.get(c, 0) for c, n in cites.items())


def quote_not_run(record: dict, units: list[dict], roots=None, error: str = "") -> dict | None:
    """The reason the quotation proof did not run on this list, or None when it ran (or none is owed). Owed = the template has table rows
    of two fields or more and a document read has numbered clauses (the structure of a clause-by-clause list): then `_clause_column` must
    find the column of clause references. It does not when no cell names a clause in a way it can read; the proof then returns nothing, and
    that is no pass. error = the exception type when the proof itself broke."""
    if error:
        why = "the quotation check broke while it was running (%s)" % error
    else:
        try:
            found = _clause_column(record, units, roots)
        except Exception as exc:  # noqa: BLE001
            found, error = None, type(exc).__name__
        if found:
            return None
        names = [str(f.get("name")) for f in record.get("fields") or []]
        try:
            rows = template_rows(str(record.get("template_path") or record.get("template") or ""), names, roots)
        except Exception:  # noqa: BLE001
            rows = []
        if not rows:
            return None                                     # no table of rows in this form: no quotation proof is owed
        if not clause_heads(units):
            if not _cites_clauses(record, rows):
                return None                                 # a table whose cells name no clause (a finance summary): no quotation proof is owed
            why = ("no document read has numbered clauses to look the list's clause cells up in (the documents it was made from were not read "
                   "again for this check)")
        else:
            why = "no column of clause references could be found: its clause cells name no clause of the documents read, or name it in a way that cannot be read"
    said = "the quotations could not be checked: %s" % why
    return {"kind": QUOTE_NOT_RUN_KIND, "field": "", "value": "", "proof": "quotation proof", "why": why,
            "message": "%s: %s" % (QUOTE_NOT_RUN_KIND, said), "says": said,
            "fix": "make the list again with each clause cell a short reference (the clause number, with the document's name) so that every "
                   "quotation can be looked up and proved"}


# THE READER'S OWN MARKUP IS NOT DOCUMENT WORDS (b31 quote-proof-holes (ii)). local_docs writes a Word table as '| a | b |' lines with a
# '| --- | --- |' rule after the first row, and puts a Word file's header and footer in as '[Header] ...' / '[Footer] ...' lines. They are the
# reader's, not the document's. The quotation proof compares quotations with the document's own words only, so a quotation that leans on a marker word finds no run.
# PROOF SIDE ONLY: nothing the brain is shown goes through these two functions.
_READER_RULE = re.compile(r"\|\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)*\|?")
_READER_MARK = re.compile(r"\[(?:Header|Footer)\]")


def document_words_only(text: str) -> str:
    """The text with the reader's markup taken out: its [Header] / [Footer] markers, and the table rule lines. The document's own words stay."""
    t = _READER_MARK.sub("", str(text or ""))
    return "\n".join(ln for ln in t.splitlines() if not _READER_RULE.fullmatch(ln.strip()))


def _proof_spans(spans: dict) -> dict:
    """clause_spans, for the proof: the same spans with the reader's markup out of each span's text (a copy; the brain's blocks are not these)."""
    return {f: [dict(sp, text=document_words_only(sp["text"])) for sp in sps] for f, sps in spans.items()}


def quote_spans(s: str) -> list:
    """[(word or number, start, end)] of a text: its words and numbers in order, lower case, every other mark left out."""
    return [(m.group(0).lower(), m.start(), m.end()) for m in _Q_TOK.finditer(str(s or ""))]


def quote_toks(s: str) -> list:
    return [t for t, _a, _b in quote_spans(s)]


def _run_at(q: list, toks: list, start: int = 0) -> int:
    """Where the run q begins in toks (every word and number, in a row, nothing skipped), from start on; -1 = not there."""
    n = len(q)
    if not n:
        return -1
    first = q[0]
    for i in range(start, len(toks) - n + 1):
        if toks[i] == first and toks[i:i + n] == q:
            return i
    return -1


def exact_run(quote: str, text: str) -> str:
    """The text's OWN words for a quote that stands in it word for word (every word and number in a row, nothing skipped, nothing
    added; capitals, spaces and punctuation are not compared): the slice of the text, as the text writes it. '' = not there."""
    q = quote_toks(quote)
    sp = quote_spans(text)
    i = _run_at(q, [t for t, _a, _b in sp])
    if i < 0:
        return ""
    return " ".join(str(text)[sp[i][1]:sp[i + len(q) - 1][2]].split())


def quoted_runs(value: str) -> list:
    """The runs of words a cell puts between double quotation marks (straight or curly), in order; a run is cut at a line break."""
    s = str(value or "").replace("\u201c", '"').replace("\u201d", '"').replace("\u201e", '"')
    out = []
    for line in s.splitlines():
        at = [i for i, ch in enumerate(line) if ch == '"']
        for a, b in zip(at[0::2], at[1::2]):
            run = line[a + 1:b].strip()
            if run:
                out.append(run)
    return out


def reread_runs(value: str, at_cited) -> list:
    """quoted_runs, reread where the order of the marks has shifted (b31 S31). quoted_runs pairs a line's marks in order. A quotation that itself
    holds a quoted term ('"1.8 "Base Year" means calendar year 2022."', or one whose opening mark the writer left off) has an odd or doubled
    mark, so every later pair is shifted by one: the words BETWEEN two quotations (the writer's own) are read as a quotation and held, and
    the quotation that follows is never read. at_cited(parts) says whether the parts of a run (split at an elision) stand letter for letter at
    the cited clause. A line is reread ONLY when some pair of its marks holds two words or more (the proof's own floor for a run) that do NOT stand there; then each stretch
    between two marks that has a mark inside it and stands letter for letter at the cited clause (the document's own words decide) is one
    quotation and its marks are used up, and the marks left are paired in order. The reread is used only when the marks left are an even
    number (else the line is read as before); every run it gives is looked up as any run is, so nothing is accepted that is not in the
    document letter for letter. A line that needs no reread, and every line when no stretch stands at the clause, is read exactly as before."""
    s = str(value or "").replace("\u201c", '"').replace("\u201d", '"').replace("\u201e", '"')
    out: list = []

    def parts_of(run: str) -> list:
        return [p for p in (quote_toks(x) for x in _Q_ELIDE.split(run)) if p]

    for line in s.splitlines():
        at = [i for i, ch in enumerate(line) if ch == '"']
        plain = [(a, b) for a, b in zip(at[0::2], at[1::2])]
        keep = list(plain)
        if len(at) > 2 and len(at) <= 12 and any(
                len(quote_toks(line[a + 1:b])) >= 2 and not at_cited(parts_of(line[a + 1:b])) for a, b in plain):
            used: set = set()
            stretches: list = []
            for x in range(len(at)):
                if x in used:
                    continue
                for y in range(len(at) - 1, x + 1, -1):
                    if y in used or any(k in used for k in range(x, y + 1)):
                        continue
                    run = line[at[x] + 1:at[y]]
                    if len(quote_toks(run)) >= QUOTE_MIN and at_cited(parts_of(run)):
                        stretches.append((at[x], at[y]))
                        used.update(range(x, y + 1))
                        break
            left = [i for i in range(len(at)) if i not in used]
            if stretches and len(left) % 2 == 0:
                keep = sorted(stretches + [(at[a], at[b]) for a, b in zip(left[0::2], left[1::2])])
        for a, b in keep:
            run = line[a + 1:b].strip()
            if run:
                out.append(run)
    return out


QUOTE_RUN_ENV = "CRISSA_REVIEW_QUOTE_RUN"
NOT_STATED_SAYS_ENV = "CRISSA_REVIEW_NOT_STATED_SAYS"
_OPEN_SHOWN_MAX = 700            # characters of a document's opening lines that a reason shows (each line cut at _OPEN_LINE_MAX)
_OPEN_LINE_MAX = 220


def quote_run_on(env=None) -> bool:
    """(CRISSA_REVIEW_QUOTE_RUN, code default 0; b31 nda-holds.) 1 = a table row that carries a run of the cited clause's own words (QUOTE_MIN
    words or more, in a row, as the clause writes them) is PROVED whatever quotation marks the row's cell holds or the clause itself holds
    (the stretch between ANY two of the cell's marks is looked up, not only the pairs the order of the marks makes), and an exact run of the
    document's opening lines (above its first numbered clause) proves a row that cites a clause too. It only ever turns a held row into a
    proved one; a paraphrase and a run that is not at the cited clause stay held. 0 = the proof of before."""
    e = os.environ if env is None else env
    return str(e.get(QUOTE_RUN_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def not_stated_says_on(env=None) -> bool:
    """(CRISSA_REVIEW_NOT_STATED_SAYS, code default 0; b31 nda-holds.) 1 = the NO QUOTE reason of a row that reads Not stated states the facts
    the proof saw (the clause the row names as searched, and that the row has no words, or fewer than QUOTE_MIN words, between double quotation
    marks) and what to put right. The rule is as before; only the reason's words change. 0 = the reason of before."""
    e = os.environ if env is None else env
    return str(e.get(NOT_STATED_SAYS_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def quote_stretches(value: str) -> list:
    """The stretches of a cell's line that lie between ANY two of its double quotation marks (straight or curly), longest first. quoted_runs
    pairs the marks in order, so a quotation that opens with the clause's own quoted term ('"Discloser" means ...') is read as the term
    alone and its closing mark is left over; here every pair of marks of a line gives a stretch (at most 12 marks a line), and the caller
    looks each one up word for word. A stretch is a run only when the clause's own words hold every word of it in a row."""
    s = str(value or "").replace("\u201c", '"').replace("\u201d", '"').replace("\u201e", '"')
    out: list = []
    for line in s.splitlines():
        at = [i for i, ch in enumerate(line) if ch == '"'][:12]
        for x in range(len(at)):
            for y in range(x + 1, len(at)):
                run = line[at[x] + 1:at[y]].strip()
                if run and run not in out:
                    out.append(run)
    return sorted(out, key=lambda r: -len(r))


def _opens_clause(cited: list, doc_spans) -> bool:
    """True when every clause a row cites is the document's FIRST numbered clause or a sub-clause of it (the clause its opening lines stand
    directly above), or the row cites none. The opening lines are the lead-in of that clause: a row that cites it and quotes the opening lines
    is read as citing the lead-in; a row that cites any other clause and quotes the opening lines cites the wrong clause (stays held)."""
    if not cited:
        return True
    top = next((str(sp.get("label") or "") for sp in doc_spans or [] if sp.get("label")), "")
    top = top.split(".")[0]
    return bool(top) and all(lab == top or lab.startswith(top + ".") for lab in cited)


def clause_spans(units: list[dict]) -> dict:
    """{file: [{label, place, text}]} in the document's own order: each numbered clause with ITS OWN words (the line that starts with
    its number and the lines under it, up to the next numbered line; the lines before the first number are label ''). Read from the
    documents' lines (clause_heads' rule for what a numbered line is); a spreadsheet's cells and the form itself are left out."""
    out: dict = {}
    for u in units:
        if u.get("form") or _Q_CELL.match(str(u.get("place") or "")):
            continue
        spans = out.setdefault(u["file"], [])
        for ln in str(u.get("text") or "").splitlines():
            if not ln.strip():
                continue
            m = _SIL_HEAD.match(ln)
            if m and ("." in m.group(1) or m.group(2)):
                spans.append({"label": m.group(1).lower(), "place": u["place"], "text": ln.strip()})
            elif spans:
                spans[-1]["text"] += "\n" + ln.strip()
            else:
                spans.append({"label": "", "place": u["place"], "text": ln.strip()})
    return out


def clause_of_places(units: list[dict]) -> dict:
    """{(file, place): the number of the clause a one-line place stands under} (its own number when the line starts a clause, else the
    numbered line above it). A place of several lines (a page) and a spreadsheet cell have none."""
    out: dict = {}
    cur: dict = {}
    for u in units:
        if u.get("form") or _Q_CELL.match(str(u.get("place") or "")):
            continue
        lines = [ln for ln in str(u.get("text") or "").splitlines() if ln.strip()]
        for ln in lines:
            m = _SIL_HEAD.match(ln)
            if m and ("." in m.group(1) or m.group(2)):
                cur[u["file"]] = m.group(1).lower()
        if len(lines) == 1 and cur.get(u["file"]):
            out[(u["file"], u["place"])] = cur[u["file"]]
    return out


def _under(label: str, cited: str) -> bool:
    """A clause stands under a cited number when it is that number or one of its sub-clauses ('9.2' under '9'; '9' is not under '9.2')."""
    return bool(label) and (label == cited or label.startswith(cited + "."))


def _original_texts(record: dict, roots=None) -> dict:
    """{file name: the text as it was BEFORE its tracked changes} for the Word files this job read that hold tracked changes (the job
    reads a redline with every change accepted; words that stand only in the earlier text were not read). {} on any trouble."""
    out: dict = {}
    try:
        from . import local_docs
        for ev in record.get("reads") or []:
            p, err = resolve_readable_file(str(ev.get("path") or ""), roots=roots, read_outputs=True)
            if err or p is None or p.suffix.lower() != ".docx" or p.name in out or _is_own_output(p):
                continue
            _t, meta = local_docs.read_docx(p, list_only=True)
            mk = meta.get("marks") or {}
            if mk.get("insertions") or mk.get("deletions") or mk.get("moves"):
                out[p.name] = local_docs.read_docx(p, changes="original")[0]
    except Exception:  # noqa: BLE001
        return out
    return out


def listed_marks(record: dict, roots=None) -> list:
    """(b31 R2, comment-quote) The comments and tracked changes of the Word files this job read and was SHOWN: [{file, what, toks}], what =
    'a comment' | 'a tracked change'. A file counts only where the record's own read_as line for it says its changes were listed for the
    fill (`helpers_call.read_as_line`: the listing was in the fill's ask, so the words were put before the brain); of those, only the
    comments and changes the listing kept (`helpers_call.redline_lines` cuts a long block at a line end and says so). Each comment's words
    and the words it is attached to, and each change's words (inserted, struck, moved), are one place each, tokenised as the proof does.
    [] on any trouble. Words found here are proved as 'a comment in <file>' / 'a tracked change in <file>', never against a clause."""
    out: list = []
    try:
        from . import helpers_call, local_docs
        said = [str(x) for x in (record.get("read_as") or []) if isinstance(x, str)]
        if not said:
            return out
        done: set = set()
        for ev in record.get("reads") or []:
            p, err = resolve_readable_file(str(ev.get("path") or ""), roots=roots, read_outputs=True)
            if err or p is None or p.suffix.lower() != ".docx" or p.name in done or _is_own_output(p):
                continue
            done.add(p.name)
            if not any(x.startswith(p.name + ":") and "listed for the fill" in x for x in said):
                continue
            rl = local_docs.docx_redline(p)
            _lines, got = helpers_call.redline_lines(p.name, rl)
            if not got:
                continue
            for c in (rl.get("comments") or [])[:got.get("comments", 0)]:
                for t in (c.get("text"), c.get("on")):
                    if str(t or "").strip():
                        out.append({"file": p.name, "what": "a comment", "toks": quote_toks(helpers_call._rl_cut(t))})
            for c in (rl.get("changes") or [])[:got.get("changes", 0)]:
                if str(c.get("text") or "").strip():
                    out.append({"file": p.name, "what": "a tracked change", "toks": quote_toks(helpers_call._rl_cut(c.get("text")))})
    except Exception:  # noqa: BLE001
        return out
    return out


def _in_marks(parts: list, marks: list) -> tuple:
    """(what, file) of the first listed comment or tracked change whose words hold every part of the run, in order; ('', '') when none."""
    for m in marks:
        pos, ok = 0, bool(m["toks"])
        for q in parts:
            i = _run_at(q, m["toks"], pos)
            if i < 0:
                ok = False
                break
            pos = i + len(q)
        if ok:
            return m["what"], m["file"]
    return "", ""


def _shown_figure(u: dict, v: float, d: int, raw: str) -> str:
    """The figure the place shows that the trace took for the file's (its own digits), for a flag's words."""
    for sv, sd, sraw, _a, _b in numbers_pos(str(u.get("text") or "")):
        if _match(v, d, raw, sv, sd, sraw):
            return sraw
    return "a rounder figure"


def _rov_pairs(res: dict) -> list:
    return list(res.get("cite_corrections") or [])


def _own_value_mode() -> str:
    from . import review_own_value
    return review_own_value.mode()


def row_whole_mode(env=None) -> str:
    """(CRISSA_REVIEW_ROW_WHOLE, default 'report'; b31 12-24, M2.) The row trace of a figure field or a figure inside a text: a place
    states the file's figure only where it shows every digit the file shows (`find_number(..., whole=True)`). A ROUNDER place (a '1.2
    miles' beside a cover of 1.243x, a '1.20%' beside 1.199x, the 11 of a date beside 10.9%) is no trace. '1' = the row is NOT
    TRACED and the file stays a DRAFT; 'report' = the record names the fields (row_whole_would, row_whole_reasons) and nothing is held;
    '0' = the trace as before. A figure a checked calculation gives stays traced; a cell of the table's own clause column is a
    reference, not a figure, and is left out. Returns '1' | 'report' | '0'."""
    e = os.environ if env is None else env
    v = str(e.get(ROW_WHOLE_ENV, "report")).strip().lower()
    if v in ("0", "false", "no", "off"):
        return "0"
    return "1" if v in ("1", "true", "yes", "on") else "report"


def clause_cell_fields(record: dict, units: list[dict], roots=None) -> set:
    """The names of the fields that sit in the table's own column of clause references (found by `_clause_column`, never by a list);
    empty when the file has no such table."""
    try:
        found = _clause_column(record, units, roots)
    except Exception:  # noqa: BLE001
        return set()
    if not found:
        return set()
    ccol, _dfile, rows, _vals, _blank, _heads = found
    return {name for r in rows for col, name in r["fields"] if col == ccol}


CLAUSE_CELL_ENV = "CRISSA_REVIEW_CLAUSE_CELL"


def clause_cell_mode(env=None) -> str:
    """(CRISSA_REVIEW_CLAUSE_CELL, default 'report'; b31 12-24, N1.) A cell of the table's own clause column whose numbers are each a
    numbered line of a document read is a REFERENCE traced to that line, not a figure to match by label ('11.1' in the lease list was
    flagged 'in the lease, line 133, under a different label'). A number that is no numbered line of any document read stays flagged
    and says so. '1' = the cell is traced (or flagged plainly); 'report' = the record names the fields (clause_cell_would,
    clause_cell_reasons) and nothing is held or cleared; '0' = the trace as before. Returns '1' | 'report' | '0'."""
    e = os.environ if env is None else env
    v = str(e.get(CLAUSE_CELL_ENV, "report")).strip().lower()
    if v in ("0", "false", "no", "off"):
        return "0"
    return "1" if v in ("1", "true", "yes", "on") else "report"


def clause_cell_trace(record: dict, units: list[dict], roots=None) -> dict:
    """{field: {labels, found: {label: (file, place)}, missing: [labels], whole}} for each filled cell of the table's own clause column
    (`_clause_column`: the template's rows and the documents' own numbering; no list of words). A label is FOUND when a document read
    has a numbered line with that number (the document under review first), or a line under it ('9' -> '9.1'). `whole` = every number
    of the cell is a clause label (a cell that also holds a fee or a date is left to the old trace). {} when the file has no clause table."""
    try:
        from .job_chain import NOT_STATED
    except Exception:  # noqa: BLE001
        NOT_STATED = "Not stated"
    try:
        found = _clause_column(record, units, roots)
    except Exception:  # noqa: BLE001
        return {}
    if not found:
        return {}
    ccol, dfile, rows, vals, _blank, heads = found
    order = [dfile] + [f for f in heads if f != dfile]
    out: dict = {}
    before = None
    for r in rows:
        for col, name in r["fields"]:
            v = vals.get(name, "")
            if col != ccol or not v or v == NOT_STATED or len(v) > SILENT_REF_MAX:
                continue
            labels = cell_labels(v)
            if not labels:
                continue
            at: dict = {}
            missing: list = []
            for lab in labels:
                _ord = order
                if _cwd().mode() == "1":                    # b31 S58: the document the cell names beside the number comes first
                    _nm = _cwd().row_document(lab, [v], _cwd().span_titles(clause_spans(units)), {f for f, hs in heads.items() if _sil_resolve(lab, hs) is not None})
                    if _nm:
                        _ord = [_nm] + [f for f in order if f != _nm]
                hit = next((u for f in _ord if (u := _sil_resolve(lab, heads.get(f) or {})) is not None), None)
                if hit is None:
                    missing.append(lab)
                else:
                    at[lab] = (hit["file"], hit["place"])
            if missing:                                    # a clause a tracked change deleted is a line of the text as it was before
                if before is None:
                    before = {}
                    for fn, txt in _original_texts(record, roots).items():
                        for ln in str(txt).splitlines():
                            m = _SIL_HEAD.match(ln)
                            if m and ("." in m.group(1) or m.group(2)):
                                before.setdefault(m.group(1).lower(), fn)
                for lab in list(missing):
                    fn = before.get(lab) or next((f for k, f in before.items() if k.startswith(lab + ".")), None)
                    if fn:
                        at[lab] = (fn, "the text before its tracked changes (the clause is deleted in the text read)")
                        missing.remove(lab)
            raws = {str(raw).lower().strip(".") for _v, _d, raw in numbers(v)}
            out[name] = {"labels": labels, "found": at, "missing": missing, "whole": raws <= set(labels)}
    return out


CHANGE_CELL_ENV = "CRISSA_REVIEW_CHANGE_CELL"
CHANGE_CELL_KIND = "CHANGE CELL NOT TRACED"
CODE_ORIGIN = "code"                       # a field's origin when code wrote it from the record (b31 S17 b)
UNCHANGED_ENV = "CRISSA_FILL_UNCHANGED_BY_CODE"
UNCHANGED_TEXT = "No change: the other side's draft has no tracked change to this clause."
NO_LISTING_SAYS = "the other side's changes could not be checked: this list holds no listing of the tracked changes the fill was shown"     # the reason of the fail-closed hold (the fix round reads it)


def unchanged_by_code_on(env=None) -> bool:
    """(CRISSA_FILL_UNCHANGED_BY_CODE, ships 1, code default 0.) The change cell of a clause the listing shows no change to is written by code."""
    e = os.environ if env is None else env
    return str(e.get(UNCHANGED_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def change_cell_closed_on(env=None) -> bool:
    """The change-cell proof acts ('1'): then a list with no listing is held (fails closed). In report mode nothing is held and nothing is said."""
    return change_cell_mode(env) == "1"


def change_cell_mode(env=None) -> str:
    """(CRISSA_REVIEW_CHANGE_CELL, default 'report'; b31 S2.) In a table whose template has a column for the other side's change, a filled cell of
    that column is traced to the tracked changes and comments the job was SHOWN (`listed_marks`' files): a cell whose figures, quoted words or
    words are in no listed change or comment is named, and so is a Not stated cell in a row whose clause has a listed change. '1' = the file
    stays a DRAFT with the flag and a fix line; 'report' = the record (change_cell_would, change_cell_reasons) and a note name the cells,
    nothing is held; '0' = not looked for. Returns '1' | 'report' | '0'."""
    e = os.environ if env is None else env
    v = str(e.get(CHANGE_CELL_ENV, "report")).strip().lower()
    if v in ("0", "false", "no", "off"):
        return "0"
    return "1" if v in ("1", "true", "yes", "on") else "report"


def listed_changes(record: dict, roots=None) -> list:
    """(b31 S2) The tracked changes and comments the job was SHOWN, with their clause: [{file, what: 'change' | 'comment', kind, clause, place,
    text, on, toks}]. Chosen exactly as `listed_marks` chooses (a .docx the job read whose read_as line says its changes were listed for the
    fill; only what the listing kept). [] on any trouble or when nothing was listed."""
    out: list = []
    try:
        from . import helpers_call, local_docs
        said = [str(x) for x in (record.get("read_as") or []) if isinstance(x, str)]
        if not said:
            return out
        done: set = set()
        for ev in record.get("reads") or []:
            p, err = resolve_readable_file(str(ev.get("path") or ""), roots=roots, read_outputs=True)
            if err or p is None or p.suffix.lower() != ".docx" or p.name in done or _is_own_output(p):
                continue
            done.add(p.name)
            if not any(x.startswith(p.name + ":") and "listed for the fill" in x for x in said):
                continue
            rl = local_docs.docx_redline(p)
            _lines, got = helpers_call.redline_lines(p.name, rl)
            if not got:
                continue
            cut = bool(got.get("changes_all", 0) > got.get("changes", 0) or got.get("comments_all", 0) > got.get("comments", 0))      # the listing the brain saw was cut: it is no proof of a clause nobody changed
            for c in (rl.get("comments") or [])[:got.get("comments", 0)]:
                words = " ".join(str(t) for t in (c.get("text"), c.get("on")) if str(t or "").strip())
                if words.strip():
                    out.append({"file": p.name, "what": "comment", "kind": "comment", "clause": str(c.get("clause") or ""),
                                "place": str(c.get("clause") or ""), "text": str(c.get("text") or ""), "on": str(c.get("on") or ""),
                                "toks": quote_toks(words), "cut": cut})
            for c in (rl.get("changes") or [])[:got.get("changes", 0)]:
                if str(c.get("text") or "").strip():
                    out.append({"file": p.name, "what": "change", "kind": str(c.get("kind") or ""), "clause": str(c.get("clause") or ""),
                                "place": str(c.get("place") or c.get("clause") or ""), "text": str(c.get("text") or ""), "on": "",
                                "toks": quote_toks(c.get("text")), "at": str(c.get("at") or ""), "cut": cut})
    except Exception:  # noqa: BLE001
        return []
    return out


_CC_STEM = re.compile(r"[A-Za-z]{5,}")
_CC_ITEM = re.compile(r"(?<![\w.])(\d+(?:\.\d+)*)\s?(\((?:[A-Za-z]{1,4}|\d{1,2})\))")


def local_docs_place_on() -> bool:
    """CRISSA_JOB_REDLINE_PLACE read here, so the sub-item of a change cell is judged only where the listing was made to name sub-items."""
    from . import local_docs
    return local_docs.redline_place_on()


def _template_header_text(template: str, roots=None):
    """({column key: its header cell}, the template's own text outside its table) for a template, read as `template_rows` reads it (a workbook's
    cells; the tables of a .docx / .md). The header of a column is its cell in the last row above the first row that holds a placeholder and
    has two cells or more; the own text is every other cell above it (a title line) or, for a document, the lines outside its tables.
    ({}, '') on any trouble."""
    try:
        from . import local_docs, template_fill
        src, err = local_docs.resolve_readable_file(template, roots=_copied_roots(template, roots))
        if err or src is None or src.suffix.lower() not in READ_KINDS:
            return {}, ""
        ph = re.compile(template_fill.PLACEHOLDER_RE)
        heads: dict = {}
        if src.suffix.lower() == ".xlsx":
            rows: dict = {}
            for place, text in _xlsx_cells(src):
                m = re.match(r"^(.+)!([A-Z]+)(\d+)$", place)
                if m:
                    rows.setdefault((m.group(1), int(m.group(3))), {})[m.group(2)] = text
            first = {}
            for (sh, rn), cells in sorted(rows.items()):
                if sum(1 for t in cells.values() if ph.search(str(t))) >= 2:
                    first.setdefault(sh, rn)
            own: list = []
            for sh, rn0 in first.items():
                above = [(rn, cells) for (s2, rn), cells in sorted(rows.items()) if s2 == sh and rn < rn0]
                hrow = next(((rn, c) for rn, c in reversed(above) if len(c) >= 2), None)
                for rn, cells in above:
                    if hrow and rn == hrow[0]:
                        for col, t in cells.items():
                            heads[(sh, col)] = str(t)
                    else:
                        own += [str(t) for t in cells.values()]
            return heads, " ".join(own)
        grids = _grids_docx(src) if src.suffix.lower() == ".docx" else _grids_text(src)
        for gi, g in enumerate(grids):
            for ci, t in enumerate(g[0] if g else []):
                heads[(gi, ci)] = str(t)
        if src.suffix.lower() == ".docx":
            body = local_docs.read_docx(src)[0]
        else:
            body = src.read_text(encoding="utf-8", errors="replace")
        return heads, " ".join(ln for ln in str(body).splitlines() if not ln.strip().startswith("|"))
    except Exception:  # noqa: BLE001
        return {}, ""


def change_cell_column(record: dict, rows: list, ccol, roots=None) -> tuple:
    """(column key | None, a note) the column of the form that holds the other side's change, found by the template's own tie and no list of
    words: a column's HEADER shares a word stem (the first five letters of a word of five letters or more) with the template's own text
    outside the table (its title: 'a form returned with changes'), the clause column left out. Exactly one such column = it; none or several
    = None and the note says which, so nothing is guessed."""
    heads, own = _template_header_text(str(record.get("template_path") or record.get("template") or ""), roots)
    title = {w.lower()[:5] for w in _CC_STEM.findall(own)}
    cols = {col for r in rows for col, _n in r["fields"]}
    tied = sorted((c for c in cols if c != ccol and title & {w.lower()[:5] for w in _CC_STEM.findall(heads.get(c, ""))}), key=str)
    if len(tied) == 1:
        return tied[0], ""
    if not tied:
        return None, "no column of the form is tied to tracked changes by the form's own title and headers"
    return None, "%d columns of the form share a word with its title; none was taken for the change column" % len(tied)


def change_cell_check(record: dict, units: list[dict], roots=None, seen: dict | None = None) -> list[dict]:
    """THE CHANGE CELLS OF A FORM RETURNED WITH CHANGES, traced to the changes and comments the job was shown (b31 S2). Each hit:
    {field, kind, why, value, clause, file, place, message, says, fix}. DECIDED BY STRUCTURE, no list of phrases:
      - the change column is the one `change_cell_column` finds (the form's own title and headers); no such column = nothing is judged;
      - the trace is against the changes and comments of the Word files whose changes were LISTED for the fill (`listed_changes`); none listed
        = nothing is judged (the brain was shown nothing to copy from);
      - a filled cell is NOT TRACED when a run of words it puts between quotation marks stands in no listed change or comment, when it holds
        figures and not one of them stands in any, or when it holds no figure and no quotation and not one word of five letters or more of it
        shares its first four letters with a word of any (two such words at least);
      - a cell that says Not stated, in a row whose clause cell names a clause that has a listed CHANGE (a comment is not a change), is named.
    CAN WRONGLY FLAG: a paraphrase that shares no figure, quotation or word stem with the listing; a clause cell that is not the row's clause.
    DOES NOT CATCH: a cell with words and figures of the listing put on the wrong sub-item; a free-worded 'no change'. seen gets the note."""
    seen = seen if seen is not None else {}
    try:
        from .job_chain import NOT_STATED
    except Exception:  # noqa: BLE001
        NOT_STATED = "Not stated"
    marks = listed_changes(record, roots)
    if not marks and (record.get("read_as") or not change_cell_closed_on()):
        seen["note"] = "no tracked change was listed for the job, so no change cell was traced"
        return []
    vals: dict = {}
    blank: set = set()
    stamp = review_stamp.marks_on()
    coded: set = set()
    for f in record.get("fields") or []:
        v = str(f.get("value") if f.get("value") is not None else "")
        if stamp:
            v = review_stamp.strip_star(v)[0]
        vals[str(f.get("name"))] = v.strip()
        if not v.strip() or str(f.get("source") or "").startswith("left blank"):
            blank.add(str(f.get("name")))
        if f.get("origin") == CODE_ORIGIN:                  # a cell code wrote from the listing is not a claim of the brain's to trace
            coded.add(str(f.get("name")))
    rows = template_rows(str(record.get("template_path") or record.get("template") or ""), list(vals), roots)
    if not rows:
        return []
    found = _clause_column(record, units, roots)
    ccol = found[0] if found else None
    col, note = change_cell_column(record, rows, ccol, roots)
    if col is None:
        seen["note"] = "change cell column not found: " + note
        return []
    if not marks:                                         # FAILS CLOSED (b31 S17 c): the form has a change column, filled, and the record holds no listing
        cell = next((n for r in rows for c, n in r["fields"] if c == col and n not in blank and n not in coded), "")
        if not cell:
            seen["note"] = "no tracked change was listed for the job, so no change cell was traced"
            return []
        why = NO_LISTING_SAYS
        seen["note"] = "change cell: " + why
        return [{"field": cell, "kind": CHANGE_CELL_KIND, "why": "no listing", "value": vals.get(cell, ""), "clause": "", "file": "",
                 "place": "", "message": "%s: %s" % (CHANGE_CELL_KIND, why), "says": why,
                 "fix": "%s: make the list again from the documents (the job lists the other side's tracked changes), "
                        "then it can be checked" % cell}]       # S78 ruling: this line asks the brain nothing, so it has no fact line and is not shown
    all_toks = [t for m in marks for t in m["toks"]]
    word_set = set(all_toks)
    doc_cache: list = []

    def doc_toks():
        """The words of the documents read (the file's own text, every change accepted), tokenised once: a quotation of the document itself
        is the document's, not an invented change."""
        if not doc_cache:
            doc_cache.append([quote_toks(u.get("text")) for u in units if not u.get("form")])
        return doc_cache[0]
    numbered = {lab for hs in clause_heads(units).values() for lab in hs} | {m["clause"].lower() for m in marks if m["clause"]}
    stems = {t[:4] for t in word_set if len(t) >= 5 and not t.isdigit()}
    out: list = []
    seen["rows"] = 0
    for r in rows:
        cell = next((n for c, n in r["fields"] if c == col), "")
        if not cell or cell in blank or cell in coded:
            continue
        seen["rows"] += 1
        v = vals.get(cell, "")
        cname = next((n for c, n in r["fields"] if ccol is not None and c == ccol), "")
        cvalue = vals.get(cname, "")
        labs = cell_refs(cvalue) if cvalue and cvalue != NOT_STATED else []
        if v == NOT_STATED:
            hit = next((m for m in marks if m["what"] == "change" and m["clause"] and any(
                m["clause"] == lab or m["clause"].startswith(lab + ".") for lab in labs)), None)
            if hit is None and _unnumbered_row(found, labs, cvalue):          # b31 S23 c2: a listed change at no clause number belongs to a row that names no clause number AND shares a word stem with it
                rstems = {w.lower()[:5] for w in _CC_STEM.findall(" ".join([str(r.get("title") or ""), *map(str, r.get("printed") or []), cvalue]))}
                hit = next((m for m in marks if m["what"] == "change" and not m["clause"]
                            and rstems & {w.lower()[:5] for w in _CC_STEM.findall(m.get("at", "") + " " + m["text"])}), None)
            if hit:
                at = ("clause %s" % hit["place"]) if hit["clause"] else "no clause number"
                say = "the cell says Not stated; the file lists a change at %s: %s \"%s\"" % (
                    at, hit["kind"].upper(), " ".join(hit["text"].split())[:60])
                out.append({"field": cell, "kind": CHANGE_CELL_KIND, "why": "says no change", "value": v, "clause": hit["clause"],
                            "file": hit["file"], "place": at if hit["clause"] else "",
                            "message": "%s: %s says Not stated, but %s" % (CHANGE_CELL_KIND, cell, say.split("; ", 1)[1]),
                            "says": say,
                            "fix": "%s: write the change the file lists at %s (its own words, from the list of changes), or put in the cell the "
                                   "reason there is none" % (cell, at),
                            "ask_fix": _ffl.change_says_none(cell, at, hit["kind"].upper(), " ".join(hit["text"].split())[:60])})
            continue
        runs = [quote_toks(q) for q in quoted_runs(v) if quote_toks(q)]
        figs = [quote_toks(raw) for _v, _d, raw in numbers(v) if quote_toks(raw) and str(raw).lower().strip(".") not in numbered]   # a clause number is a place, not a figure
        why = ""
        miss = [q for q in runs if all(_run_at(q, m["toks"]) < 0 for m in marks) and not any(_run_at(q, t) >= 0 for t in doc_toks())]
        item = next((c + i for c, i in _CC_ITEM.findall(v) if any(m["clause"] == c.lower() for m in marks if m["what"] == "change")
                     and not any(m["place"].lower().startswith((c + i).lower()) for m in marks if m["what"] == "change" and m["clause"] == c.lower())), "") \
            if local_docs_place_on() else ""
        if item:
            why = "it puts a change at %s and no listed change sits there" % item
        elif miss:
            why = "words between quotation marks stand in no listed change or comment"
        elif figs and not any(all(t in word_set for t in f) for f in figs):
            why = "its figures stand in no listed change or comment"
        elif not runs and not figs:
            cw = [t for t in quote_toks(v) if len(t) >= 5]
            if len(cw) >= 2 and not any(t[:4] in stems for t in cw):
                why = "no word of it stands in any listed change or comment"
        if why:
            out.append({"field": cell, "kind": CHANGE_CELL_KIND, "why": "not traced", "value": v, "clause": "", "file": marks[0]["file"],
                        "place": "", "message": "%s: %s = \"%s\" - %s" % (CHANGE_CELL_KIND, cell, v[:60], why),
                        "says": why,
                        "fix": "%s: write only a change that the file's list of changes holds, in its words, or Not stated when it lists none "
                               "for this row's clause" % cell, "ask_fix": _ffl.change_not_traced(cell, why)})
    return out


def change_cell_fields(record: dict, roots=None) -> list:
    """(b31 S23 c2) The names of EVERY change cell of the form (the fields of the column `change_cell_column` finds, in the template's order), blank
    ones left out; [] when the form has no such column. Found by the template's own tie, as change_cell_check finds it; no list of words."""
    try:
        units, _n = source_units(list(record.get("reads") or []), roots, template_path=str(record.get("template_path") or ""))
        found = _clause_column(record, units, roots)
        if not found:
            return []
        ccol, _dfile, rows, _vals, blank, _heads = found
        col, _note = change_cell_column(record, rows, ccol, roots)
        if col is None:
            return []
        return [n for r in rows for c, n in r["fields"] if c == col and n not in blank]
    except Exception:  # noqa: BLE001
        return []


def _unnumbered_row(found, labs: list, cvalue: str) -> bool:
    """(b31 S23 c2) True when a row's clause cell names a place and NO clause number ('Opening paragraph', 'Effective Date line (line 5)'): the cell
    is filled, is not Not stated, and `cell_refs` found no number in it. A listed change at no clause number (the opening lines: the effective
    date) belongs to such a row. A row that names a clause number, found in the document or not, is another matter. False when the clause
    column or the document is not known."""
    try:
        from .job_chain import NOT_STATED
    except Exception:  # noqa: BLE001
        NOT_STATED = "Not stated"
    if not found or not str(cvalue or "").strip() or str(cvalue).strip() == NOT_STATED:
        return False
    _ccol, dfile, _rows, _vals, _blank, heads = found
    return dfile in heads and not labs


def _traced_mark(value: str, marks: list):
    """(b31 S23 b2-guard) The listed CHANGE a cell's words carry, or None: the mark's own words (two words or more) stand as a run in the cell,
    or a run the cell puts between quotation marks stands in the mark's words. A run, never single words: no word list, and a clause's own
    words that share a word with a change do not trace."""
    ct = quote_toks(value)
    qs = [quote_toks(q) for q in quoted_runs(value) if quote_toks(q)]
    for m in marks:
        if m["what"] != "change" or not m["toks"]:
            continue
        if (len(m["toks"]) >= 2 and _run_at(m["toks"], ct) >= 0) or any(_run_at(q, m["toks"]) >= 0 for q in qs):
            return m
    return None


def unchanged_change_cells(record: dict, units: list[dict], roots=None, kept: list | None = None) -> list:
    """(b31 S17 b, S23 b2) The cells of the other side's change column that code may write: [{field, clause, labels, said}] for each row whose
    change cell is filled, whose clause cell names a numbered line of the document under review, and where the listing the job was shown names
    NO change at that clause: whatever the fill wrote there (`said`) is the code's to replace, but a clause that carries a comment keeps the
    fill's words unless they are Not stated (a comment is not a change). By structure only: the template's column tie, the document's own numbering, the listing.
    [] when nothing was listed, no change column is found, or no clause column is."""
    try:
        from .job_chain import NOT_STATED
    except Exception:  # noqa: BLE001
        NOT_STATED = "Not stated"
    marks = listed_changes(record, roots)
    if not marks or any(m.get("cut") for m in marks):         # b31 S23 b2: a cut listing names no clause nobody changed
        return []
    found = _clause_column(record, units, roots)
    if not found:
        return []
    ccol, dfile, rows, vals, blank, heads = found
    col, _note = change_cell_column(record, rows, ccol, roots)
    if col is None or dfile not in heads:
        return []
    out: list = []
    for r in rows:
        cell = next((n for c, n in r["fields"] if c == col), "")
        cname = next((n for c, n in r["fields"] if c == ccol), "")
        if not cell or cell in blank or not vals.get(cell, ""):
            continue
        said_ns = vals.get(cell, "") == NOT_STATED
        cvalue = vals.get(cname, "")
        labs = cell_refs(cvalue) if cvalue and cvalue != NOT_STATED else []
        labs = [lab for lab in labs if _sil_resolve(lab, heads[dfile]) is not None]
        if not labs:
            continue
        at = lambda m: m["clause"] and any(            # noqa: E731 - the mark sits at / under / over the clause the row names
            m["clause"] == lab or m["clause"].startswith(lab + ".") or lab.startswith(m["clause"] + ".") for lab in labs)
        if any(m["what"] == "change" and at(m) for m in marks):
            continue
        if not said_ns and any(m["what"] == "comment" and at(m) for m in marks):       # b31 S23 b2: the fill's own words stay where a comment sits (only Not stated was ever replaced there)
            continue
        if not said_ns:                                    # b31 S23 b2-guard: words that trace to ANY listed change (numbered elsewhere, or at no clause number) stay the fill's
            mk = _traced_mark(vals.get(cell, ""), marks)
            if mk is not None:
                if kept is not None:
                    kept.append({"field": cell, "mark": mk["place"] or "no clause number", "text": mk["text"][:60]})
                continue
        out.append({"field": cell, "clause": cname, "labels": labs, "said": vals.get(cell, "")})
    return out


def filled_any(score: dict, score2: dict) -> bool:
    """True when some cell of the table cites a clause of a document read (by either count of _clause_column)."""
    return bool(score or score2)


def _clause_column(record: dict, units: list[dict], roots=None, first_wins=None):
    """The table's column of clause references and the document under review, as silent_unproved and quote_proof read them (the
    template's own rows; the column whose short cells name clause numbers that are lines of a document read). Returns
    (column, file under review, rows, {field: value}, blank fields, clause heads), or None when the file has no such table.
    first_wins (b31 S25; None = CRISSA_REVIEW_CLAUSE_COLUMN is '1'): when two columns qualify as the clause column in the words-after-the-number
    branch, the template's own first field column wins the tie, not the shortest cells (the findings column was taken for it, 6 of 6 lists of one run)."""
    try:
        from .job_chain import NOT_STATED
    except Exception:  # noqa: BLE001
        NOT_STATED = "Not stated"

    marks = review_stamp.marks_on()
    vals: dict = {}
    blank: set = set()
    for f in record.get("fields") or []:
        v = str(f.get("value") if f.get("value") is not None else "")
        if marks:
            v = review_stamp.strip_star(v)[0]
        vals[str(f.get("name"))] = v.strip()
        if not v.strip() or str(f.get("source") or "").startswith("left blank"):
            blank.add(str(f.get("name")))
    rows = template_rows(str(record.get("template_path") or record.get("template") or ""), list(vals), roots)
    heads = clause_heads(units) if rows else {}
    if not rows or not heads:
        return None
    score: dict = {}
    score2: dict = {}                                       # b31 check-holes (a): the same count, reading a cell by the number it BEGINS with
    filled: dict = {}
    size: dict = {}
    for r in rows:                                          # the clause column and the document under review (silent_unproved's rule)
        for col, name in r["fields"]:
            v = vals.get(name, "")
            if not v or v == NOT_STATED:
                continue
            filled[col] = filled.get(col, 0) + 1
            size[col] = size.get(col, 0) + len(v)
            labs = cell_labels(v) if len(v) <= SILENT_REF_MAX else []
            labs2 = long_refs(v) if len(v) > SILENT_REF_MAX else labs
            for file, hs in heads.items():
                if any(_sil_resolve(lab, hs) is not None for lab in labs):
                    score[(col, file)] = score.get((col, file), 0) + 1
                if any(_sil_resolve(lab, hs) is not None for lab in labs2):
                    score2[(col, file)] = score2.get((col, file), 0) + 1
    best = sorted(score.items(), key=lambda kv: (-kv[1], str(kv[0])))
    if best and best[0][1] >= 2 and best[0][1] * 2 >= filled.get(best[0][0][0], 0):
        (ccol, dfile), _n = best[0]                         # the column of bare references, as before
        return ccol, dfile, rows, vals, blank, heads
    # no column of bare references: the brain put words after the number. A findings column also begins with 'Clause 6.2 provides ...', so among
    # the columns that begin with a clause of a document read in half their rows or more, the SHORTEST cells are the references.
    cand = [(k, n) for k, n in score2.items() if n >= 2 and n * 2 >= filled.get(k[0], 0)]
    if not cand:
        if filled_any(score, score2):
            return None
        first = [r["fields"][0][0] for r in rows if r["fields"]]      # b31 talk-refill: no cell of the table cites a clause at all, so the cells cannot show
        return (first[0], max(heads, key=lambda k: (len(heads[k]), str(k))), rows, vals, blank, heads) if first else None     # the column: it is the TEMPLATE's (its rows' first field column), and the proof runs on every row
    tcol = next((r["fields"][0][0] for r in rows if r["fields"]), None)      # b31 S25: the template's own clause column (its first field column) wins a tie of
    fw = (clause_column_mode() == "1") if first_wins is None else bool(first_wins)
    cand.sort(key=lambda kn: (0 if (fw and kn[0][0] == tcol) else 1,      # candidates; the shortest cells only when it is not one
                              size[kn[0][0]] / max(1, filled[kn[0][0]]), -kn[1], str(kn[0])))
    (ccol, dfile), _n = cand[0]
    return ccol, dfile, rows, vals, blank, heads


# ------------------------------------------------------------------ b31 S25: two places where the review went quiet instead of saying so
LIMIT_CONTRADICTED_ENV = "CRISSA_REVIEW_LIMIT_CONTRADICTED"
LIMIT_CONTRADICTED_KIND = "LIMIT CONTRADICTED"
LIMIT_CONTRADICTED_SAYS = ("two sums of the same figures say opposite things about this standard; a person must decide which way the standard runs")
CLAUSE_COLUMN_ENV = "CRISSA_REVIEW_CLAUSE_COLUMN"
CLAUSE_COLUMN_KIND = "CLAUSE COLUMN"


def limit_contradicted_mode(env=None) -> str:
    """(CRISSA_REVIEW_LIMIT_CONTRADICTED, code default 'report'; b31 S25.) A row whose limit sums contradict each other (two sums of the same
    figures with opposite kinds, in one job or across the first round and a fix round) gets no sum, so the fill writes it unaided and the list
    could be stamped. '1' = the row is held with a true reason and the list stays a DRAFT; the hold is for the User and is never sent to a
    fix round; 'report' = the record names the rows (limit_contradicted_would) and nothing a person or the brain sees changes; '0' = off.
    Returns '1' | 'report' | '0'."""
    e = os.environ if env is None else env
    v = str(e.get(LIMIT_CONTRADICTED_ENV, "report")).strip().lower()
    if v in ("0", "false", "no", "off"):
        return "0"
    return "1" if v in ("1", "true", "yes", "on") else "report"


def clause_column_mode(env=None) -> str:
    """(CRISSA_REVIEW_CLAUSE_COLUMN, code default 'report'; b31 S25.) A law list whose clause column (the template's own first column of the
    table) holds no clause reference in most rows while another column does (the two were swapped), or whose clause column cannot be found at
    all: named. '1' = the list stays a DRAFT with the flag and a fix line; 'report' = the record (clause_column_would) names it, nothing is held;
    '0' = not looked for. Returns '1' | 'report' | '0'."""
    e = os.environ if env is None else env
    v = str(e.get(CLAUSE_COLUMN_ENV, "report")).strip().lower()
    if v in ("0", "false", "no", "off"):
        return "0"
    return "1" if v in ("1", "true", "yes", "on") else "report"


def _fnum(x) -> str:
    try:
        f = float(x)
        return str(int(f)) if f == int(f) else ("%g" % f)
    except (TypeError, ValueError):
        return str(x)


def limit_contradicted_entry(fk: str, label: str, kinds: list) -> dict:
    """(b31 S25) The record's entry for one contradicted limit: {row (the template's row number, 0 first; None when the sum names no row),
    label, kinds, figures ('12 months against 9 months')} from the figures key of job_chain._limit_figures_key."""
    parts = str(fk or "").split("|")
    row = None
    if parts and parts[-1].startswith("row:"):
        try:
            row = int(parts[-1][4:])
        except ValueError:
            row = None
    fig = ""
    if len(parts) >= 5:
        unit = lambda u: "" if u in ("", "none") else " " + u        # noqa: E731
        fig = "%s%s against %s%s" % (_fnum(parts[0]), unit(parts[3]), _fnum(parts[1]), unit(parts[4]))
    return {"row": row, "label": str(label or "")[:80], "kinds": [str(k) for k in kinds], "figures": fig}


def _row_field_of(record: dict, row_index, roots=None) -> tuple:
    """(the row's first field in the template's column order, the row's title) for template row number row_index (0 first); ('', '') when
    unknown. The first field names the row; the others of the row stay as they are."""
    try:
        names = [str(f.get("name")) for f in record.get("fields") or []]
        trows = template_rows(str(record.get("template_path") or record.get("template") or ""), names, roots)
        if row_index is None or not (0 <= int(row_index) < len(trows)):
            return "", ""
        r = trows[int(row_index)]
        return (r["fields"][0][1] if r["fields"] else ""), str(r.get("title") or "")
    except Exception:  # noqa: BLE001
        return "", ""


def limit_contradicted_check(record: dict, roots=None) -> list[dict]:
    """(b31 S25) One hit per contradicted limit the record carries (record['limit_contradicted'], written by the job that made the list):
    {field ('' when the sum names no row of the template), row, kinds, figures, label, message, says, fix}. [] when none."""
    out: list = []
    for e in record.get("limit_contradicted") or []:
        if not isinstance(e, dict):
            continue
        field, title = _row_field_of(record, e.get("row"), roots)
        kinds = [str(k) for k in e.get("kinds") or []]
        says = LIMIT_CONTRADICTED_SAYS
        out.append({"field": field, "row": e.get("row"), "kinds": kinds, "figures": str(e.get("figures") or ""), "label": str(e.get("label") or ""),
                    "title": title, "message": "%s: %s (%s): %s (%s%s)" % (LIMIT_CONTRADICTED_KIND, field or str(e.get("label") or "a row"), title or "the row", says,
                                                      str(e.get("figures") or "the same figures"), (", " + " and ".join(kinds)) if kinds else ""),
                    "says": says,
                    "fix": "%s: leave this row for the User to decide which way the standard runs; do not write it again" % (field or "the row"),
                    "ask_fix": _ffl.limit_contradicted(field or "the row", str(e.get("figures") or "the same figures"), kinds)})
    return out


def clause_column_check(record: dict, units: list[dict], roots=None, seen: dict | None = None) -> list[dict]:
    """(b31 S25) THE CLAUSE COLUMN OF A LAW LIST, named when it is empty of clause references or cannot be found. The form's own clause column
    is the first field column of its table (the template's, as `_clause_column` falls back on it). On a table whose documents have numbered
    clauses: when that column carries a clause reference (`cell_refs`) in fewer than half of its filled-or-Not-stated rows, and another
    column carries one in half of the rows or more (two of them at least), the list is named ('swapped'); and when no clause column
    can be found at all although some cell cites one (`_clause_column` returns None), it is named ('not found'). One hit {field, kind, ...}
    or []. Decided by structure: cells' own numbers, the template's column order and header cells; no list of words."""
    try:
        from .job_chain import NOT_STATED
    except Exception:  # noqa: BLE001
        NOT_STATED = "Not stated"
    marks = review_stamp.marks_on()
    vals: dict = {}
    for f in record.get("fields") or []:
        v = str(f.get("value") if f.get("value") is not None else "")
        if marks:
            v = review_stamp.strip_star(v)[0]
        vals[str(f.get("name"))] = v.strip()
    rows = template_rows(str(record.get("template_path") or record.get("template") or ""), list(vals), roots)
    heads = clause_heads(units) if rows else {}
    if not rows or not heads:
        return []
    first = next((r["fields"][0][0] for r in rows if r["fields"]), None)
    if first is None:
        return []
    stat: dict = {}
    for r in rows:
        for col, name in r["fields"]:
            v = vals.get(name, "")
            s = stat.setdefault(col, {"rows": 0, "filled": 0, "labelled": 0, "size": 0})
            s["rows"] += 1
            if v and v != NOT_STATED:
                s["filled"] += 1
                s["size"] += len(v)
                if cell_refs(v):
                    s["labelled"] += 1
    if seen is not None:
        seen["rows"] = stat.get(first, {}).get("rows", 0)
    me = stat.get(first)
    if not me or me["rows"] < 2:
        return []
    alt = _clause_column(record, units, roots, first_wins=True)
    base = _clause_column(record, units, roots, first_wins=False)
    if alt and base and alt[0] != base[0]:               # the tie: the shortest cells were taken, the form's own first column would have been
        heads_of, _own = _template_header_text(str(record.get("template_path") or record.get("template") or ""), roots)
        hd = lambda c: str(heads_of.get(c) or "").strip()           # noqa: E731
        fld = next((n for r in rows for c, n in r["fields"] if c == first), "")
        why = "the clause column was taken to be column %s although the form's own clause column %s also holds clause references" % (
            '"%s"' % hd(base[0]) if hd(base[0]) else str(base[0]), '"%s"' % hd(alt[0]) if hd(alt[0]) else str(alt[0]))
        return [{"field": fld, "kind": "tie_break", "column": hd(alt[0]), "other": hd(base[0]), "labelled": me["labelled"], "rows": me["rows"],
                 "other_labelled": 0, "found_other": False, "says": why, "message": "", "fix": ""}]
    if me["labelled"] * 2 >= me["rows"]:
        return []
    others = [(c, s) for c, s in stat.items() if c != first and s["labelled"] >= 2 and s["labelled"] * 2 >= s["rows"] and s["labelled"] * 2 >= s["filled"]]
    found = _clause_column(record, units, roots)
    heads_of, _own = _template_header_text(str(record.get("template_path") or record.get("template") or ""), roots)
    fld = next((n for r in rows for c, n in r["fields"] if c == first), "")
    hd = lambda c: str(heads_of.get(c) or "").strip()           # noqa: E731
    if others:
        others.sort(key=lambda cs: (cs[1]["size"] / max(1, cs[1]["filled"]), -cs[1]["labelled"], str(cs[0])))      # the reference cells are the shortest
        oc, os_ = others[0]
        why = "the clause column holds no clause references (%d of %d rows); they stand in column %s" % (
            me["labelled"], me["rows"], '"%s"' % hd(oc) if hd(oc) else str(oc))
        return [{"field": fld, "kind": "swapped", "column": hd(first), "other": hd(oc), "labelled": me["labelled"], "rows": me["rows"],
                 "other_labelled": os_["labelled"], "found_other": bool(found and found[0] == oc), "says": why,
                 "message": "%s: %s" % (CLAUSE_COLUMN_KIND, why),
                 "fix": "%s: write the clause references in the column %s and each other column's own words in its own column, where the form puts them" % (
                     fld, '"%s"' % hd(first) if hd(first) else "the form's clause column")}]
    if found is None:
        why = "no column of the list holds clause references that can be found (the clause column has %d of %d rows)" % (me["labelled"], me["rows"])
        return [{"field": fld, "kind": "not_found", "column": hd(first), "other": "", "labelled": me["labelled"], "rows": me["rows"],
                 "other_labelled": 0, "found_other": False, "says": why, "message": "%s: %s" % (CLAUSE_COLUMN_KIND, why),
                 "fix": "%s: write the clause reference of each row in the column %s, where the form puts it" % (
                     fld, '"%s"' % hd(first) if hd(first) else "the form's clause column")}]
    return []


def quote_proof(record: dict, units: list[dict], roots=None, seen: dict | None = None, in_force: list | None = None) -> list[dict]:
    """THE QUOTATIONS OF A CLAUSE-BY-CLAUSE TABLE, each looked up word for word. Each hit:
    {field, kind, value, clause, file, place, message, says, fix}; seen (when given) gets the counts: rows judged, quotations proved.
    DECIDED BY STRUCTURE, no list of phrases:
      - the table's rows and its column of clause references are found as silent_unproved finds them (the template's own rows; the
        column whose short cells name clause numbers that are lines of a document read; that document is the one under review). No
        such column = nothing is judged (a finance summary, a memo of lone fields);
      - a QUOTATION is a run of words between double quotation marks in any other cell of the row; one word alone is a term and is
        not judged; 'Not stated' and the row's own printed text are the form's words, not a document's;
      - the clauses a row CITES are the numbers in its clause cell and the dotted numbers its own cell names beside the quotation
        ('Clause 6.2 ... Schedule B, B.2 ...'); a cited number covers its sub-clauses;
      - PROVED: every word and number of the run stands in a row in the words of a cited clause (an elision '...' splits the run,
        each part is looked up, in order);
      - QUOTE NOT AT THE CITED CLAUSE: the run stands word for word in the document under review, at another clause, which is named;
      - a run that stands word for word in ANOTHER document that was read (a letter, an email, the firm's checklist) is that
        document's quotation and is accepted with its place; so is a run from the opening lines of the document under review, above
        its first numbered clause (the parties, the date: there is no number to cite for them);
      - QUOTE OF TEXT NOT READ: the run stands only in a Word file's text as it was before its tracked changes;
      - MISQUOTE: the run stands in no document read; the flag shows what the cited clause does read at the nearest point;
      - NO QUOTE: no cell of the row carries a quotation (three words in a row or more) proved at a cited clause.
    CAN WRONGLY FLAG: a quotation that leaves words out with no elision mark; quotation marks used for a phrase of the writer's own;
    a clause numbered in a way clause_heads does not read (then the run is looked up in the whole document and accepted there).
    WRONGLY ACCEPTS: a true quotation that does not decide the point; a wrong reading of right words. Meaning is not judged here.
    in_force (b31 fix-sources, CRISSA_REVIEW_QUOTE_IN_FORCE): a list that gets one dict per row whose every proved quotation is from a
    document that a later document amends at the cited clause (see in_force_hit); it changes nothing else here."""
    try:
        from .job_chain import NOT_STATED
    except Exception:  # noqa: BLE001
        NOT_STATED = "Not stated"
    marks = review_stamp.marks_on()
    found = _clause_column(record, units, roots)
    if not found:
        return []
    ccol, dfile, rows, vals, blank, heads = found
    spans = _proof_spans(clause_spans(units))                # b31 quote-proof-holes (ii): the document's own words, not the reader's markup
    dates = doc_dates(units) if in_force is not None else {}
    ifs_on = _ifs().on()                                    # b31 S27 (CRISSA_FILL_IN_FORCE_SHOWN): a later clause the block pairs with a cited clause
    ifs_ctx: list = []
    run_on = quote_run_on()                                 # b31 nda-holds (CRISSA_REVIEW_QUOTE_RUN)
    ns_on = not_stated_says_on()                            # b31 nda-holds (CRISSA_REVIEW_NOT_STATED_SAYS)
    fl_on = fix_line_in_force_mode()                        # b31 S53 (CRISSA_REVIEW_FIX_LINE_IN_FORCE)
    cwd_on = _cwd().mode()                                  # b31 S58 (CRISSA_CLAUSE_WITH_DOCUMENT)
    cwd_titles = _cwd().span_titles(spans) if cwd_on != "0" else {}
    nsp_on = _nsp().mode()                                  # b31 S68 (CRISSA_REVIEW_NOT_STATED_PROOF)
    nsp_would: list = []                                    # b31 S68: per held row that reads Not stated, what the search proof would say
    nsp_titles = _cwd().span_titles(spans) if nsp_on != "0" else {}
    nsp_cites = _nsp().cited_by_rows(rows, ccol, vals, nsp_titles, heads, dfile, _sil_resolve) if nsp_on != "0" else {}
    doc_toks: dict = {}                                     # file -> (tokens, [(place, clause label)] per token)
    for file, sps in spans.items():
        toks, at = [], []
        for sp in sps:
            tt = quote_toks(sp["text"])
            toks += tt
            at += [(sp["place"], sp["label"])] * len(tt)
        doc_toks[file] = (toks, at)
    cells_by_file: dict = {}                                # a spreadsheet read (a fee sheet, the checklist): its cells, each alone
    form_toks: list = []
    for u in units:
        if u.get("form"):
            form_toks.append(quote_toks(u["text"]))
        elif _Q_CELL.match(str(u.get("place") or "")):
            cells_by_file.setdefault(u["file"], []).append((u["place"], quote_toks(u["text"])))
    originals: dict = {}
    orig_read = [False]
    marks_read: list = [None]                               # the listed comments / tracked changes, read once when first needed
    seen_marks: list = []

    def clause_text(file: str, cited: str) -> tuple:
        toks, text = [], []
        for sp in spans.get(file) or []:
            if _under(sp["label"], cited):
                toks += quote_toks(sp["text"])
                text.append(sp["text"])
        return toks, " ".join(text)

    def find_at(parts: list, cited: list) -> tuple:
        """(file, cited number) of the first cited clause whose own words hold every part of the run, in order."""
        for lab in cited:
            for file in [dfile] + [f for f in spans if f != dfile]:
                toks, _t = clause_text(file, lab)
                pos, ok = 0, bool(toks)
                for q in parts:
                    i = _run_at(q, toks, pos)
                    if i < 0:
                        ok = False
                        break
                    pos = i + len(q)
                if ok:
                    return file, lab
        return "", ""

    def pairs_of(lab: str, where: str = "proof", only: str | None = None) -> list:
        """S27: [(earlier file, {later, clause, place, date})] the fix block pairs with clause lab (in_force_shown.paired: the same reading, the
        same number shown); [] with the switch off. b31 S58: only = the one document whose clause lab is meant (the document the row cites)."""
        if not ifs_on or not lab:
            return []
        if not ifs_ctx:
            ifs_ctx.append(_ifs().context(units))
        out = []
        for f in [dfile] + [g for g in spans if g != dfile]:
            if only is not None and f != only:
                continue
            if any(sp.get("label") == lab for sp in spans.get(f) or []):
                out += [(f, ch) for ch in _ifs().paired(ifs_ctx[0], f, lab, where=where)]
        return out

    def find_at2(parts: list, cited: list) -> tuple:
        """find_at, then (switch on) the later clause the block paired with a cited clause: (file, clause) of the first whose own words hold
        every part of the run, in order. The words must stand at that paired clause itself; nothing looser."""
        file, lab = find_at(parts, cited)
        if file or not ifs_on:
            return file, lab
        for c in cited:
            for _f, ch in pairs_of(c):
                toks, _t = clause_text(ch["later"], ch["clause"])
                pos, ok = 0, bool(toks)
                for q in parts:
                    i = _run_at(q, toks, pos)
                    if i < 0:
                        ok = False
                        break
                    pos = i + len(q)
                if ok:
                    later_used.append(ch["later"])
                    later_pairs.append((c, ch["later"], ch["clause"]))
                    return ch["later"], ch["clause"]
        return "", ""

    def find_doc(parts: list, files: list) -> tuple:
        """(file, place, clause there) of the first of these documents that holds every part of the run word for word, in order."""
        for file in files:
            toks, at = doc_toks.get(file, ([], []))
            pos, first = 0, -1
            for q in parts:
                i = _run_at(q, toks, pos)
                if i < 0:
                    first = -1
                    break
                first = i if first < 0 else first
                pos = i + len(q)
            if first >= 0:
                return file, at[first][0], at[first][1]
            for place, ct in cells_by_file.get(file) or []:
                if all(_run_at(q, ct) >= 0 for q in parts):
                    return file, place, ""
        return "", "", ""

    def nearest(q: list, cited: list) -> str:
        """What a cited clause reads at the point where the run is closest to it: the longest part of the run (three words or more)
        that IS in the clause, with the clause's own next words. '' when no three words of the run are there."""
        best_n, best_s = 0, ""
        for lab in cited:
            toks, text = clause_text(dfile, lab)
            sp = quote_spans(text)
            for i in range(len(q)):
                for j in range(len(q), i + max(best_n, QUOTE_MIN - 1), -1):
                    k = _run_at(q[i:j], toks)
                    if k >= 0:
                        a = max(0, k - (4 if i else 0))
                        b = min(len(sp) - 1, k + (j - i) - 1 + (6 if j < len(q) else 0))
                        best_n, best_s = j - i, " ".join(text[sp[a][1]:sp[b][2]].split())
                        break
        return best_s

    col_n: dict = {}                                        # the findings column, as silent_unproved reads it: the one the form has
    col_len: dict = {}                                      # answered in the most rows; among equals the one with the most text
    for r in rows:
        if not any(c == ccol for c, _n in r["fields"]):
            continue
        for col, name in r["fields"]:
            if col != ccol and name not in blank and vals.get(name, ""):
                col_n[col] = col_n.get(col, 0) + 1
                col_len[col] = col_len.get(col, 0) + (0 if vals[name] == NOT_STATED else len(vals[name]))
    fcol = max(col_n, key=lambda c: (col_n[c], col_len[c]), default=None)
    hits: list[dict] = []
    n_rows = n_proved = n_other = 0
    later_used: list = []                                   # S27: the later documents whose paired clause proved a quotation
    later_pairs: list = []                                  # S31: (cited clause, later document, its clause) of each proof made through a pair, for the record
    paired_proved: list = []                                # S31: per row proved through a paired later clause: the row and the pair (data only)
    old_only: list = []                                     # S27: rows that quote only the replaced clause while a later clause was paired
    cwd_would: list = []                                    # b31 S58: per held row, the clause as looked up today and with the document its words name
    for r in rows:
        cname = next((n for c, n in r["fields"] if c == ccol), None)
        if cname is None:
            continue
        cv = vals.get(cname, "")
        cell_labs = cell_refs(cv) if cv != NOT_STATED else []      # b31 check-holes (a): a cell that begins with its number is that reference
        nonref = bool(cv) and cv != NOT_STATED and cname not in blank and not any(
            _sil_resolve(lab, hs) is not None for lab in cell_labs for hs in heads.values())      # filled, and no clause of any document read
        own = [quote_toks(t) for t in r["printed"]] + [quote_toks(r["title"])]
        cells = [(name, vals.get(name, "")) for col, name in r["fields"] if col != ccol and name not in blank and vals.get(name, "")]
        if not cells:
            continue
        fname = next((name for col, name in r["fields"] if col == fcol and name in [n for n, _v in cells]), cells[0][0])
        n_rows += 1
        row_has = False
        row_cited: list = []
        row_proofs: list = []                               # b31 fix-sources: (document, cited clause) of each quotation proved in this row
        row_parts: dict = {}                                # b31 S64: the quoted words (token parts) of the proof at that index of row_proofs
        by_run: list = []                                   # b31 nda-holds: the proofs the run rule made
        scan = list(cells)
        used_before = len(later_used)
        pairs_before = len(later_pairs)
        if cell_labs and not nonref and re.search(r"[\"\u201c\u201d]", cv):     # (a) words between quotation marks in the clause cell are the row's too
            scan.append((cname, cv))
        for name, v in scan:
            cited = list(cell_labs)
            for m in ([] if name == cname else _Q_DOTTED.finditer(v)):      # a dotted number the cell names beside its quotation, when it is a clause read
                lab = m.group(1).lower()
                if lab not in cited and any(_sil_resolve(lab, hs) is not None for hs in heads.values()):
                    cited.append(lab)
            cited = [lab for lab in cited if any(_sil_resolve(lab, hs) is not None for hs in heads.values())]
            row_cited += [lab for lab in cited if lab not in row_cited]
            for run in (reread_runs(v, lambda _ps: bool(cited) and bool(find_at(_ps, cited)[0])) if run_on else quoted_runs(v)):      # b31 S31: with the stretch reading on, a shifted pairing is reread
                parts = [quote_toks(p) for p in _Q_ELIDE.split(run)]
                parts = [p for p in parts if p]
                q = [t for p in parts for t in p]
                if len(q) < 2 or q == quote_toks(NOT_STATED):
                    continue
                if all(any(_run_at(p, o) >= 0 for o in own + form_toks) for p in parts):
                    continue                                # the row's own printed words, or the form's: not a document's
                shown = " ".join(run.split())
                shown = shown if len(shown) <= 90 else shown[:87].rstrip() + "..."
                file, lab = find_at2(parts, cited) if cited else ("", "")
                if file:
                    n_proved += 1
                    row_has = row_has or len(q) >= QUOTE_MIN
                    row_proofs.append((file, lab))
                    row_parts[len(row_proofs) - 1] = parts
                    continue
                file, place, there = find_doc(parts, [dfile])
                if file and cited and not there:            # the document's opening lines, above its first numbered clause: no
                    n_other += 1                            # number could be cited for them; a true quotation, counted apart
                    row_proofs.append((file, ""))
                    if run_on and len(q) >= QUOTE_MIN and _opens_clause(cited, spans.get(dfile)):      # b31 nda-holds (b): an exact run of the opening lines proves the row
                        row_has = True
                        by_run.append({"field": name, "how": "the opening lines of %s, %s" % (file, place)})
                    continue
                if file and cited:
                    where = ("clause %s of %s, %s" % (there, file, place)) if there else "%s, %s" % (file, place)
                    hits.append({"field": name, "kind": QUOTE_KINDS[1], "value": shown, "clause": ", ".join(cited), "file": file, "place": place,
                                 "message": "%s: %s quotes \"%s\" for clause %s, and those words are at %s" % (
                                     QUOTE_KINDS[1], name, shown, ", ".join(cited), where),
                                 "says": "the quoted words are at %s, not at clause %s" % (where, ", ".join(cited)),
                                 "fix": "%s: the words \"%s\" are at %s. Name that clause beside the quotation, or quote the words of clause "
                                        "%s itself%s" % (name, shown, where, ", ".join(cited), _fls.AGAIN_TAIL)})
                    continue
                if file:                                    # no clause cited that is a clause of a document read: proved in the document
                    n_proved += 1
                    row_has = row_has or len(q) >= QUOTE_MIN
                    row_proofs.append((file, ""))
                    continue
                file, place, _there = find_doc(parts, [f for f in list(doc_toks) + list(cells_by_file) if f != dfile])
                if file:
                    n_other += 1                            # another document's own words (a letter, an email, the checklist)
                    row_proofs.append((file, ""))
                    continue
                if marks_read[0] is None:
                    marks_read[0] = listed_marks(record, roots)
                what, mfile = _in_marks(parts, marks_read[0])
                if what:                                    # b31 R2: the words of a comment / tracked change that was listed for the job: proved
                    seen_marks.append({"field": name, "where": "%s in %s" % (what, mfile)})      # there, never at a clause (a comment has none)
                    row_proofs.append((mfile or "", ""))
                    continue
                if not orig_read[0]:
                    orig_read[0] = True
                    originals.update(_original_texts(record, roots))
                ofile = next((fn for fn, text in originals.items()
                              if (lambda toks: all(_run_at(p, toks) >= 0 for p in parts))(quote_toks(document_words_only(text)))), "")
                if ofile:
                    hits.append({"field": name, "kind": QUOTE_KINDS[2], "value": shown, "clause": ", ".join(cited), "file": ofile, "place": "",
                                 "message": "%s: %s quotes \"%s\", and those words stand in %s only as it was before its tracked changes "
                                            "(the file was read with every change accepted)" % (QUOTE_KINDS[2], name, shown, ofile),
                                 "says": "the quoted words are in %s only as it was before its tracked changes" % ofile,
                                 "fix": "%s: \"%s\" is text that a tracked change took out of %s. Quote the text as it reads with the changes "
                                        "accepted, or say in plain words that the earlier text read so%s" % (
                                            name, shown, ofile, _fls.AGAIN_TAIL)})
                    continue
                near = nearest(q, cited) if cited else ""
                hits.append({"field": name, "kind": QUOTE_KINDS[0], "value": shown, "clause": ", ".join(cited), "file": dfile, "place": "",
                             "message": "%s: %s puts \"%s\" between quotation marks, and no document read has those words in a row%s" % (
                                 QUOTE_KINDS[0], name, shown, ("; clause %s reads \"%s\"" % (", ".join(cited), near)) if near else ""),
                             "says": "no document read has the quoted words in a row" + ((": the clause reads \"%s\"" % near) if near else ""),
                             "fix": "%s: copy the words between the quotation marks letter for letter from %s%s, or write them without "
                                    "quotation marks%s" % (
                                        name, dfile, (" (clause %s reads \"%s\")" % (", ".join(cited), near)) if near else "", _fls.AGAIN_TAIL)})
        if run_on and not row_has and not any(h["field"] in [n for n, _v in scan] for h in hits):
            for name, v in scan:                            # b31 nda-holds (a): the stretch between ANY two marks of the cell, at the cited clause
                cited = list(cell_labs)
                for m in ([] if name == cname else _Q_DOTTED.finditer(v)):
                    lab = m.group(1).lower()
                    if lab not in cited and any(_sil_resolve(lab, hs) is not None for hs in heads.values()):
                        cited.append(lab)
                cited = [lab for lab in cited if any(_sil_resolve(lab, hs) is not None for hs in heads.values())]
                for run in quote_stretches(v):
                    parts = [p for p in (quote_toks(x) for x in _Q_ELIDE.split(run)) if p]
                    q = [t for p in parts for t in p]
                    if len(q) < QUOTE_MIN or all(any(_run_at(p, o) >= 0 for o in own + form_toks) for p in parts):
                        continue
                    file, lab = find_at2(parts, cited) if cited else ("", "")
                    how = "clause %s of %s" % (lab, file)
                    if not file:
                        file, place, there = find_doc(parts, [dfile])
                        if not file or (cited and (there or not _opens_clause(cited, spans.get(dfile)))):      # the words are at another clause than the
                            continue                        # one cited (or the opening lines, cited as a clause that does not follow them): that stays held
                        how = ("the opening lines of %s, %s" % (file, place)) if cited else "%s, %s" % (file, place)
                        lab = ""
                    n_proved += 1
                    row_has = True
                    row_proofs.append((file, lab))
                    row_parts[len(row_proofs) - 1] = parts
                    by_run.append({"field": name, "how": how})
                    break
                if row_has:
                    break
        if by_run and seen is not None:
            seen.setdefault("by_run", []).extend(by_run)
        row_later = len(later_used) > used_before          # S27: a quotation of the later clause the block paired: the row quotes the text in force
        for _c, _lf, _lc in later_pairs[pairs_before:]:      # S31: the record keeps which row was proved through which pair
            _e = {"field": fname, "clause": _c, "file": _lf, "later_clause": _lc}
            if _e not in paired_proved:
                paired_proved.append(_e)
        if ifs_on and row_proofs and not row_later and all(lb for _f, lb in row_proofs):      # S27: only the replaced clause is quoted: named, never held
            pr = pairs_of(row_proofs[0][1]) if row_proofs[0][0] == dfile else []
            if pr and all(f0 == pr[0][0] for f0, _l in row_proofs):
                old_only.append({"field": fname, "clause": row_proofs[0][1], "file": pr[0][0], "later": pr[0][1]["later"], "later_clause": pr[0][1]["clause"]})
        if in_force is not None and row_proofs and not row_later and not str(vals.get(fname, "")).lstrip().lower().startswith(NOT_STATED.lower()):      # b31 fix-sources: is the only proof from a document a later one amends at that clause? (b31 S64: a row that says Not stated claims nothing from the clause it quotes as searched)
            ih = in_force_hit(row_proofs, dates, spans, _ifs().heads_of(spans) if _ifs().on() else None,
                              [row_parts.get(i) for i in range(len(row_proofs))])         # b31 S64: with the quoted words; a proof with none = the reading of before
            if ih:
                in_force.append(dict(ih, field=fname, row=r["title"][:60]))
        if not row_has and not any(h["field"] in [n for n, _v in scan] for h in hits):
            name, v = fname, vals.get(fname, "")
            nsp = None
            if nsp_on != "0" and (str(v).lstrip().lower().startswith(NOT_STATED.lower()) or cv == NOT_STATED):      # b31 S68: a Not stated row is proved by the search (b31 S80: also a row whose clause CELL reads Not stated, whatever its finding begins with)
                from . import job_chain as _jc
                nsp = _nsp().judge(title=r["title"], finding=str(v), clause_cell=cv if cv != NOT_STATED else "", spans=spans, heads=heads,
                                   files=[f for f in spans if f in heads or spans[f]], readers=record.get("readers"), field=name,
                                   named_docs=_jc.docs_named_by_titles(nsp_titles, str(v)), cited=_cwd().cited_labels(str(v), nsp_titles),
                                   concepts=concepts, resolve=_sil_resolve, fields=[x.get("name") for x in record.get("fields") or []],
                                   cited_by={f_: [n_ for n_ in ns_ if n_ != cname] for f_, ns_ in nsp_cites.items()})
                nsp_would.append({"field": name, "verdict": nsp["verdict"], "clauses": [dict(c) for c in nsp["clauses"]], "why": list(nsp["why"]),
                                  **({"searched": list(nsp["searched"])} if nsp.get("searched") else {})})
                if nsp_on == "1" and nsp["verdict"] == _nsp().PASS:
                    n_proved += 1
                    continue                                # the search is proved from the documents and the job's readers: nothing to quote
            lab = (row_cited or cell_labs or [""])[0]
            u = None
            for f2 in [dfile] + [f for f in heads if f != dfile]:
                u = _sil_resolve(lab, heads.get(f2) or {}) if lab else None
                if u is not None:
                    break
            only_f = None                                   # b31 S58: the document the row's own words name beside this clause
            if cwd_on != "0" and lab and u is not None:
                _have = {f3 for f3, hs3 in heads.items() if _sil_resolve(lab, hs3) is not None}
                _named = _cwd().row_document(lab, [cv] + [v3 for _n3, v3 in scan if v3 is not cv], cwd_titles, _have)
                _u2 = _sil_resolve(lab, heads.get(_named) or {}) if _named else None
                cwd_would.append({"field": name, "clause": lab, "document_named": _named or _cwd().NO_DOCUMENT,
                                  "today": {"file": u["file"], "place": u["place"]},
                                  "with_document": ({"file": _u2["file"], "place": _u2["place"]} if _u2 is not None else None),
                                  "pairs_today": [[f4, c4["later"], c4["clause"]] for f4, c4 in pairs_of(lab, "fix-line")],
                                  "pairs_with_document": [[f4, c4["later"], c4["clause"]] for f4, c4 in pairs_of(lab, "fix-line", _u2["file"])] if _u2 is not None else None})
                if cwd_on == "1" and _u2 is not None:
                    u, only_f = _u2, _u2["file"]
            what = ("clause %s" % lab) if u is not None else "the documents"
            where = ("%s, %s" % (u["file"], u["place"])) if u is not None else dfile
            said = ("reads %s and quotes nothing of what was searched" % NOT_STATED) if v == NOT_STATED else (
                "gives no words of %s between quotation marks" % what)
            says = "the row carries no exact words of %s" % what
            if nonref:                                      # (a) the clause cell is neither a reference, nor empty, nor Not stated
                shown_c = " ".join(cv.split())
                shown_c = shown_c if len(shown_c) <= 60 else shown_c[:57].rstrip() + "..."
                said = "gives no words of a clause between quotation marks, and its clause cell reads \"%s\", which names no clause of the documents read" % shown_c
                says = "the row's clause cell names no clause of the documents read, and the row carries no exact words of one"
            opened = ""
            if run_on and nonref:                           # b31 nda-holds (b): where the words of the opening lines are, as facts
                head0 = (spans.get(dfile) or [{}])[0]
                if head0.get("label") == "" and head0.get("text"):
                    opened = " | ".join((" ".join(ln.split()) if len(" ".join(ln.split())) <= _OPEN_LINE_MAX
                                         else " ".join(ln.split())[:_OPEN_LINE_MAX - 3].rstrip() + "...")
                                        for ln in str(head0["text"]).splitlines() if ln.strip())[:_OPEN_SHOWN_MAX]
                    says += "; the opening lines of %s (from %s, above its first numbered clause) read: \"%s\"" % (dfile, head0.get("place"), opened)
            if ifs_on and u is not None:                    # S27: the later clauses the block paired with this clause may be quoted for the row
                _lat = []
                for _f, _ch in pairs_of(lab, "fix-line", only_f):
                    _pl = next((sp.get("place") for sp in spans.get(_ch["later"]) or [] if sp.get("label") == _ch["clause"]), "")
                    _one = "clause %s of %s%s, a later document that names it" % (_ch["clause"], _ch["later"], (", " + _pl) if _pl else "")
                    if not (fl_on == "1" and _one in _lat):      # b31 S62: at 1 a pair is named once (the same document read twice stands twice in the spans)
                        _lat.append(_one)
                if _lat:
                    where += "; or " + "; or ".join(_lat)
            fixed_to = ("%s: give the clause number and, between double quotation marks, the words of %s that decide the row's "
                        "subject, letter for letter (%s), then what they mean; where no clause deals with the subject, say what was "
                        "searched and quote what that clause does cover%s" % (name, what, where, _fls.AGAIN_TAIL))
            if opened:
                fixed_to = fixed_to.replace(_fls.AGAIN_HEAD, "; the words of the opening lines may be quoted for the parties and the date: \"%s\"%s" % (opened, _fls.AGAIN_HEAD), 1)
            if ns_on and str(v).lstrip().lower().startswith(NOT_STATED.lower()):      # b31 nda-holds (c): the reason states what the proof saw and what to put right
                said_c = [lb for lb in clause_labels(v) if any(_sil_resolve(lb, hs) is not None for hs in heads.values())]
                marked = [quote_toks(x) for _n, cv2 in scan for x in quoted_runs(cv2)]
                has_words = ("has no words between double quotation marks" if not marked else
                             "has words between double quotation marks, fewer than %d in a row" % QUOTE_MIN)
                clause_s = ("clause %s" % said_c[0]) if said_c else ""
                todo = ("; to show what was searched, put between double quotation marks %d words or more in a row of %s, copied letter for letter, "
                        "and say whether they state the row's subject" % (
                            QUOTE_MIN, ("a line of %s" % clause_s) if clause_s else
                            "one line of the clause searched (name that clause)"))
                says = ("the row reads %s, names %s as the clause searched, and %s" % (NOT_STATED, clause_s, has_words) if clause_s else
                        "the row reads %s and %s" % (NOT_STATED, has_words)) + todo
                fixed_to = ("%s: keep what the row says was searched and add, between double quotation marks, %d words or more in a row of %s "
                            "that come nearest the row's subject, copied letter for letter, then say whether those words state the row's subject (the row reads %s if they do not)%s" % (
                                name, QUOTE_MIN, ("a line of " + clause_s) if clause_s else "a document read", NOT_STATED, _fls.AGAIN_TAIL))
            h_file, h_place, h_clause = (u["file"] if u is not None else dfile), (u["place"] if u is not None else ""), (lab if u is not None else "")
            fl = None
            h_where = ""
            if fl_on != "0" and ifs_on and u is not None:        # b31 S53: the clause IN FORCE first, from the pairs the job's brain judged 'sets'
                _fl_items = []
                for _f, _ch in (pairs_of(lab, "fix-line", only_f) if (lab in cell_labs or not str(v).lstrip().lower().startswith(NOT_STATED.lower())) else []):      # b31 S62: a row that reads Not stated has no clause of its own to claim a later text for: only a clause its CLAUSE CELL cites (a clause its words name as searched is not the row's)
                    _pl = next((sp.get("place") for sp in spans.get(_ch["later"]) or [] if sp.get("label") == _ch["clause"]), "")
                    if (_ch["clause"], _ch["later"]) not in [(c0, f0) for c0, f0, _p0 in _fl_items]:     # a pair is named once (the same document read twice stands twice in the spans)
                        _fl_items.append((_ch["clause"], _ch["later"], _pl))
                if _fl_items:
                    _at = " or ".join(("clause %s of %s (%s)" % (c0, f0, p0)) if p0 else ("clause %s of %s" % (c0, f0)) for c0, f0, p0 in _fl_items)
                    _earlier = "clause %s of %s (%s)" % (lab, u["file"], u["place"])
                    _later_is = "that clause is the later text that sets this subject" if len(_fl_items) == 1 else "each of those clauses is a later text that sets this subject"
                    _chg = "%s, and %s is the earlier text" % (_later_is, _earlier)
                    new_says = "the row carries no exact words of %s, the later text that sets this subject; %s is the earlier text" % (_at, _earlier)
                    new_where = "%s; the earlier text: %s, %s" % (
                        "; or ".join(("%s, %s" % (f0, p0)) if p0 else f0 for _c, f0, p0 in _fl_items), u["file"], u["place"])
                    new_fix = fixed_to
                    if not (ns_on and str(v).lstrip().lower().startswith(NOT_STATED.lower())):
                        new_fix = ("%s: give the clause number and, between double quotation marks, the words of %s that decide the row's "
                                   "subject, letter for letter; %s; then what they mean; where no clause deals with the subject, say what was "
                                   "searched and quote what that clause does cover%s" % (name, _at, _chg, _fls.AGAIN_TAIL))
                        if opened:
                            new_fix = new_fix.replace(_fls.AGAIN_HEAD, "; the words of the opening lines may be quoted for the parties and the date: \"%s\"%s" % (opened, _fls.AGAIN_HEAD), 1)
                    fl = {"field": name, "old_says": says, "old_where": ("%s, %s" % (h_file, h_place)) if h_place else h_file, "old_fix": fixed_to,
                          "new_says": new_says, "new_where": new_where, "new_fix": new_fix,
                          "later": [{"file": f0, "clause": c0, "place": p0} for c0, f0, p0 in _fl_items]}
                    if fl_on == "1":
                        says, fixed_to = new_says, new_fix
                        h_file, h_place, h_clause = _fl_items[0][1], _fl_items[0][2], _fl_items[0][0]
                        h_where = new_where
            if nsp_on == "1" and nsp is not None:            # b31 S68: the reason states the facts of the search and what to put right
                if nsp["verdict"] == _nsp().HOLD_CLAUSE:
                    says, fixed_to = _nsp().hold_words(name, r["title"], nsp["clauses"], NOT_STATED)
                    h_file, h_place, h_clause = nsp["clauses"][0]["file"], nsp["clauses"][0]["place"], nsp["clauses"][0]["clause"]
                    h_where = "%s, %s" % (h_file, h_place) if h_place else h_file
                elif nsp["verdict"] == _nsp().HOLD and nsp["why"]:
                    says, fixed_to = _nsp().unproved_words(name, nsp["why"], NOT_STATED)
            hits.append({"field": name, "kind": QUOTE_KINDS[3], "value": v[:60], "clause": h_clause,
                         "file": h_file, "place": h_place,
                         "message": "%s: %s %s (row '%s')" % (QUOTE_KINDS[3], name, said, r["title"][:60]),
                         "says": says,
                         "fix": fixed_to, **({"fix_line": fl} if fl else {}), **({"where_text": h_where} if h_where else {})})
    if seen is not None:
        seen.update(clause_column=ccol, file=dfile, rows=n_rows, proved=n_proved, other_document=n_other)
        if seen_marks:
            seen.setdefault("from_marks", []).extend(seen_marks)
        if cwd_would:
            seen["clause_with_document"] = cwd_would
        if old_only:
            seen["old_only_paired"] = old_only
        if paired_proved:
            seen["paired_proved"] = paired_proved
        if nsp_would:
            seen["not_stated_proof"] = nsp_would
    return hits


_Q_CLAUSE_WORD = re.compile(r"\b(?:clauses?|sections?|articles?)\s+([A-Za-z]?\.?\d+(?:\.\d+)*)", re.I)


def lone_quote_proof(record: dict, units: list[dict], roots=None, seen: dict | None = None, no_quote: bool = True) -> list[dict]:
    """b31 memo-rows: THE QUOTATIONS OF A LONE FIELD THAT CARRIES A CLAUSE, looked up as quote_proof looks up a table row's (same kinds, same
    words, same rule: every word and number in a row, at the cited clause). A lone field is a field of the template that is not a table
    row's cell (a memo's 'Liability cap as drafted'); it carries a clause when its value names a clause number (a dotted number, or a
    number after the word clause / section / article) that is a numbered line of a document read. Each run of words it puts between
    double quotation marks is looked up in the cited clause (PROVED), else in the documents (QUOTE NOT AT THE CITED CLAUSE), else in the
    text before tracked changes (QUOTE OF TEXT NOT READ), else MISQUOTE; a carrying field with no quotation of three words that is
    proved is NO QUOTE. A field that names no clause is not judged here (a date, a name, a summary). seen gets lone_fields / lone_proved.
    CAN WRONGLY FLAG: a field that cites a clause only in passing ('see clause 4') and gives its own words. WRONGLY ACCEPTS: a true
    quotation that does not decide the point. Meaning is not judged here."""
    try:
        from .job_chain import NOT_STATED
    except Exception:  # noqa: BLE001
        NOT_STATED = "Not stated"
    marks = review_stamp.marks_on()
    vals: dict = {}
    for f in record.get("fields") or []:
        v = str(f.get("value") if f.get("value") is not None else "")
        if marks:
            v = review_stamp.strip_star(v)[0]
        if v.strip() and not str(f.get("source") or "").startswith("left blank"):
            vals[str(f.get("name"))] = v.strip()
    tpl = str(record.get("template_path") or record.get("template") or "")
    in_rows = {name for r in template_rows(tpl, [str(f.get("name")) for f in record.get("fields") or []], roots) for _c, name in r["fields"]}
    lone = {n: v for n, v in vals.items() if n not in in_rows and v != NOT_STATED}
    heads = clause_heads(units)
    if not lone or not heads:
        return []
    spans = _proof_spans(clause_spans(units))                # b31 quote-proof-holes (ii)
    form_toks = [quote_toks(u["text"]) for u in units if u.get("form")]
    doc_toks: dict = {}
    for file, sps in spans.items():
        toks, at = [], []
        for sp in sps:
            tt = quote_toks(sp["text"])
            toks += tt
            at += [(sp["place"], sp["label"])] * len(tt)
        doc_toks[file] = (toks, at)
    originals: dict = {}
    orig_read = [False]
    marks_read: list = [None]                               # b31 R2: the listed comments / tracked changes, read once when first needed
    seen_marks: list = []
    hits: list[dict] = []
    n_lone = n_proved = 0
    for name, v in lone.items():
        cited = []
        for lab in [m.group(1).lower() for m in _Q_DOTTED.finditer(v)] + [m.group(1).lower().strip(".") for m in _Q_CLAUSE_WORD.finditer(v)]:
            if lab and lab not in cited and any(_sil_resolve(lab, hs) is not None for hs in heads.values()):
                cited.append(lab)
        if not cited:
            continue
        n_lone += 1
        proved = False
        bad = False
        for run in quoted_runs(v):
            parts = [p for p in (quote_toks(x) for x in _Q_ELIDE.split(run)) if p]
            q = [t for p in parts for t in p]
            if len(q) < 2 or q == quote_toks(NOT_STATED):
                continue
            if all(any(_run_at(p, o) >= 0 for o in form_toks) for p in parts):
                continue
            shown = " ".join(run.split())
            shown = shown if len(shown) <= 90 else shown[:87].rstrip() + "..."
            at_clause = False
            for lab in cited:
                for file, sps in spans.items():
                    toks = []
                    for sp in sps:
                        if _under(sp["label"], lab):
                            toks += quote_toks(sp["text"])
                    pos, ok = 0, bool(toks)
                    for p in parts:
                        i = _run_at(p, toks, pos)
                        if i < 0:
                            ok = False
                            break
                        pos = i + len(p)
                    if ok:
                        at_clause = True
                        break
                if at_clause:
                    break
            if at_clause:
                proved = proved or len(q) >= QUOTE_MIN
                continue
            was_bad = bad
            bad = True
            where = ""
            for file, (toks, at) in doc_toks.items():
                pos, first = 0, -1
                for p in parts:
                    i = _run_at(p, toks, pos)
                    if i < 0:
                        first = -1
                        break
                    first = i if first < 0 else first
                    pos = i + len(p)
                if first >= 0:
                    where = ("clause %s of %s, %s" % (at[first][1], file, at[first][0])) if at[first][1] else "%s, %s" % (file, at[first][0])
                    break
            if where:
                hits.append({"field": name, "kind": QUOTE_KINDS[1], "value": shown, "clause": ", ".join(cited), "file": "", "place": "",
                             "message": "%s: %s quotes \"%s\" for clause %s, and those words are at %s" % (QUOTE_KINDS[1], name, shown, ", ".join(cited), where),
                             "says": "the quoted words are at %s, not at clause %s" % (where, ", ".join(cited)),
                             "fix": "%s: the words \"%s\" are at %s. Name that clause beside the quotation, or quote the words of clause %s itself%s" % (name, shown, where, ", ".join(cited), _fls.AGAIN_TAIL)})
                continue
            if marks_read[0] is None:
                marks_read[0] = listed_marks(record, roots)
            what, mfile = _in_marks(parts, marks_read[0])
            if what:                                        # b31 R2: a listed comment / tracked change's own words: proved there, not at the clause
                seen_marks.append({"field": name, "where": "%s in %s" % (what, mfile)})
                bad = was_bad                               # a comment's words are no fault, and no quotation of the clause either
                continue
            if not orig_read[0]:
                orig_read[0] = True
                originals.update(_original_texts(record, roots))
            ofile = next((fn for fn, text in originals.items() if (lambda toks: all(_run_at(p, toks) >= 0 for p in parts))(quote_toks(document_words_only(text)))), "")
            if ofile:
                hits.append({"field": name, "kind": QUOTE_KINDS[2], "value": shown, "clause": ", ".join(cited), "file": ofile, "place": "",
                             "message": "%s: %s quotes \"%s\", and those words stand in %s only as it was before its tracked changes "
                                        "(the file was read with every change accepted)" % (QUOTE_KINDS[2], name, shown, ofile),
                             "says": "the quoted words are in %s only as it was before its tracked changes" % ofile,
                             "fix": "%s: \"%s\" is text that a tracked change took out of %s. Quote the text as it reads with the changes accepted, "
                                    "or say in plain words that the earlier text read so%s" % (name, shown, ofile, _fls.AGAIN_TAIL)})
                continue
            hits.append({"field": name, "kind": QUOTE_KINDS[0], "value": shown, "clause": ", ".join(cited), "file": "", "place": "",
                         "message": "%s: %s puts \"%s\" between quotation marks, and no document read has those words in a row" % (QUOTE_KINDS[0], name, shown),
                         "says": "no document read has the quoted words in a row",
                         "fix": "%s: copy the words between the quotation marks letter for letter from the clause, or write them without quotation "
                                "marks%s" % (name, _fls.AGAIN_TAIL)})
        if proved:
            n_proved += 1
        elif not bad and no_quote:
            hits.append({"field": name, "kind": QUOTE_KINDS[3], "value": v[:60], "clause": ", ".join(cited), "file": "", "place": "",
                         "message": "%s: %s names clause %s and gives no words of it between quotation marks" % (QUOTE_KINDS[3], name, ", ".join(cited)),
                         "says": "the field carries no exact words of clause %s" % ", ".join(cited),
                         "fix": "%s: give, between double quotation marks, the words of clause %s that decide the point, letter for letter%s" % (name, ", ".join(cited), _fls.AGAIN_TAIL)})
    if seen is not None:
        seen.update(lone_fields=n_lone, lone_proved=n_proved)
        if seen_marks:
            seen.setdefault("from_marks", []).extend(seen_marks)
    return hits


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
    why: dict[str, dict] = {}                 # flag text -> its reasons (field, value, what the source says, where, kind)
    # b31 S74 (CRISSA_FIX_ROWS_FIX_LINE): a fix line is kept on the reason it was written for
    fixes = _fls.PairedFixes(why, on=_fls.mode() == "1")

    def reason(msg: str, kind: str, field: str, value: str, says: str, where: str = "") -> str:
        why[msg] = {"kind": kind, "field": field, "value": str(value), "says": says, "where": where}
        fixes.seen(msg)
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
        label, a text field's figures without. Built once.
        CRISSA_REVIEW_STATED_WHOLE (24 Dec): 'states' = the place shows every digit the file shows. The row's own trace is the loose
        rounded one, and by it a memo's '1.2 miles' stated a debt cover of 1.216x that only a guessed calculation gives: the guess became
        a scratch note and the file was stamped. A count of rows is whole by itself (an exact count)."""
        if _unstated:
            return _unstated[0]
        whole = stated_whole_on()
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
                    hit = find_number(t[0], t[1], units, t[2], non_ocr_only=True, label=nm, whole=whole) or (
                        count_of_rows(t[0], units, nm) if float(t[0]).is_integer() and "$" not in t[2] and "%" not in t[2] else None)
                else:
                    hit = find_number(t[0], t[1], units, t[2], non_ocr_only=True, whole=whole)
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
    from . import review_own_value as _rov                       # b31 S107: a row's own value, one citation, the sheet's own formulas
    ov_mode = _rov.mode()
    ov_index = None
    ov_failed: list = []                                         # a new check never stops a review: a raise = nothing to say, and one log row
    if ov_mode != "0":
        try:
            ov_index = _rov.RowIndex(units)
        except Exception as exc_ov:  # noqa: BLE001
            ov_failed.append(type(exc_ov).__name__)
    ov_would: list = []
    ov_reasons: list = []
    rw_mode = row_whole_mode()
    rw_would: list = []
    rw_reasons: list = []
    rw_clause: list = []                                   # the clause column's field names, found once and only if a row needs it
    cc_mode = clause_cell_mode()
    cc_would: list = []
    cc_reasons: list = []
    cc_cache: list = []                                    # the clause column's cells, found once (N1)

    def cc_info(name):
        if cc_mode == "0":
            return None
        if not cc_cache:
            cc_cache.append(clause_cell_trace(record, units, roots))
        return cc_cache[0].get(name)


    def rw_rounder(name, v, d, raw, **kw):
        """The place that traces this figure shows FEWER digits than the file does, nothing a checked calculation gives stands behind it,
        and the field is not a cell of the table's clause column. Returns that place (the loose trace's unit) or None."""
        if rw_mode == "0":
            return None
        lo = find_number(v, d, units, raw, **kw)
        if not lo or find_number(v, d, units, raw, whole=True, **kw) or via_calc(v, d, raw, allow_ocr=False):
            return None
        if not rw_clause:
            rw_clause.append(clause_cell_fields(record, units, roots))
        if name in rw_clause[0]:
            return None
        return lo

    def rw_note(name, raw, lo):
        if name not in rw_would:
            rw_would.append(name)
        rw_reasons.append({"field": name, "figure": raw, "file": lo["file"], "place": lo["place"]})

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
        cc = cc_info(name) if value.strip() else None
        if cc and cc_mode == "1" and cc["whole"]:           # N1: a clause reference, traced to the numbered line it names
            if cc["missing"]:
                nums = ", ".join(cc["missing"])
                msg_c = "NOT TRACED: %s = %s names clause %s, but no document read has a numbered line %s" % (name, value, nums, nums)
                row.update(status="NOT TRACED", where="clause %s is no numbered line of any document read" % nums)
                flags.append(reason(msg_c, "NOT TRACED", name, value, "clause %s is no numbered line of any document it read" % nums))
                fixes.append("%s = %s: cite a clause the documents number, or write what the row's clause is in words" % (name, value))
            else:
                where_c = "; ".join("%s: %s, %s" % (k, f, p) for k, (f, p) in cc["found"].items())
                row.update(status="TRACED", where="clause reference, traced to its line (%s)" % where_c)
                traced += 1
            rows.append(row)
            continue
        if _is_figure(value):
            figures += 1
            v, d, raw = numbers(value)[0]
            u = find_number(v, d, units, raw, non_ocr_only=True, label=name)
            if not u and float(v).is_integer() and "$" not in raw and "%" not in raw:
                u = count_of_rows(v, units, name)
            ov_j = None
            if u and ov_index is not None and not (star and marks):
                try:
                    ov_j = _rov.judge(u, v, d, raw, name, units, ov_index)
                except Exception as exc_ov:  # noqa: BLE001
                    ov_j = None
                    ov_failed.append(type(exc_ov).__name__)
                if ov_j:
                    ov_would.append(name)
                    ov_reasons.append(dict({"field": name, "value": value, "kind": ov_j["kind"]}, **(
                        {"note_place": ov_j["note_place"], "note_text": ov_j.get("note_text", ""), "row_value": ov_j["row_value"], "row_place": ov_j["row_place"]}
                        if ov_j["kind"] == "quoted_not_own" else {"own_place": "%s, %s" % (ov_j["unit"]["file"], ov_j["unit"]["place"]),
                                                                  "traced_to": "%s, %s" % (u["file"], u["place"])})))
                    if ov_j["kind"] == "own_instead" and ov_mode == "1":
                        u = ov_j["unit"]                       # the row's own value cell is the trace, the note is not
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
            elif u and ov_j and ov_j["kind"] == "quoted_not_own" and ov_mode == "1":
                msg_q = _rov.quoted_words(name, value, ov_j)
                row.update(status="NOT TRACED", where="only quoted inside a note (%s); the row's own figure is %s" % (ov_j["note_place"], ov_j["row_value"]))
                flags.append(reason(msg_q, "quoted_not_own", name, value, "it is only quoted inside a note; the row's own figure is %s" % ov_j["row_value"],
                                    ov_j["row_place"]))
                fixes.append(_rov.quoted_fix(name, value, ov_j))
            elif u and (rw_lo := rw_rounder(name, v, d, raw, non_ocr_only=True, label=name)) and rw_mode == "1":
                msg_w = "NOT TRACED: %s = %s is in no document to every digit: %s, %s shows only %s" % (
                    name, value, rw_lo["file"], rw_lo["place"], _shown_figure(rw_lo, v, d, raw))
                row.update(status="NOT TRACED", where="only a rounder place has it (%s, %s)" % (rw_lo["file"], rw_lo["place"]))
                flags.append(reason(msg_w, "NOT TRACED", name, value, "no document shows every digit of it; a rounder figure does",
                                    "%s, %s" % (rw_lo["file"], rw_lo["place"])))
                fixes.append("%s = %s: write the figure as a document gives it, or run calculate on it with the source figures and call "
                             "review_deliverable again" % (name, value))
            elif u:
                if rw_lo:
                    rw_note(name, raw, rw_lo)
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
            for v, d, raw in sig:                              # a figure only a ROUNDER place states (M2)
                if (v, d, raw) in bad:
                    continue
                q = name if raw == head_raw else ""
                lo = rw_rounder(name, v, d, raw, qualify=q)
                if lo:
                    if rw_mode == "1":
                        bad.append((v, d, raw))
                    else:
                        rw_note(name, raw, lo)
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
        if cc and cc_mode == "report" and cc["whole"]:       # N1: what armed would trace, and what it would still flag
            was_flagged = row["status"] in ("MISMATCH", "NOT TRACED")
            if cc["missing"]:
                cc_reasons.append({"field": name, "kind": "flagged", "labels": list(cc["missing"]), "file": "", "place": ""})
                cc_would.append(name)
            elif was_flagged:
                f0, p0 = next(iter(cc["found"].values()))
                cc_reasons.append({"field": name, "kind": "traced", "labels": list(cc["labels"]), "file": f0, "place": p0})
                cc_would.append(name)
        rows.append(row)
    standard_met_would: list = []
    if std_mode != "0":
        for h in standard_met(record.get("fields") or [], list(record.get("calcs") or []), calc_rows, copied_opts, units):
            if std_mode == "1":
                flags.append(reason(h["message"], "STANDARD MET BY NUMBER", h["field"], "", h["says"], h["where"]))
                fixes.append(h["fix"], ask=h.get("ask_fix"))
            else:
                standard_met_would.append(h["field"])
    date_trace_would: list = []
    from . import review_dates
    dt_mode = review_dates.trace_mode()
    if dt_mode != "0":
        for h in review_dates.date_trace(record.get("fields") or [], list(record.get("calcs") or []), calc_rows, units,
                                         strip=(lambda v: review_stamp.strip_star(v)[0]) if review_stamp.marks_on() else None,
                                         originals=lambda: _original_texts(record, roots)):
            if dt_mode == "1":
                flags.append(reason(h["message"], "DATE NOT TRACED", h["field"], "", h["says"], h["where"]))
                fixes.append(h["fix"], ask=h.get("ask_fix"))
            else:
                date_trace_would.append({"field": h["field"], "says": h["says"]})
    from . import review_figures as _rfig                       # b31 S67: two checks made of numbers, report only
    sum_inputs_would: list = []
    figure_in_force_would: list = []
    _rf_strip = (lambda v: review_stamp.strip_star(v)[0]) if review_stamp.marks_on() else None
    if _rfig.sum_inputs_mode() != "0":
        try:
            sum_inputs_would = _rfig.sum_inputs(record, units, strip=_rf_strip)
        except Exception as exc:  # noqa: BLE001 - a check that could not be made is said, never a pass in silence
            notes.append("the sum-inputs check could not be made (%s)" % type(exc).__name__)
    if _rfig.figure_in_force_mode() != "0" or _le().subject_mode() == "1":
        try:
            figure_in_force_would = _rfig.figure_in_force(record, units, strip=_rf_strip)
        except Exception as exc:  # noqa: BLE001
            notes.append("the figure-in-force check could not be made (%s)" % type(exc).__name__)
    if _le().subject_mode() == "1" and figure_in_force_would:        # b31 12-28 (CRISSA_FILL_SUBJECT_PAIRS 1): a cell that gives only the EARLIER provision's figure on a row a later paper's clause is listed with is held
        try:
            _dd = {f_: _ifs().date_words(d_) for f_, d_ in doc_dates(units).items()}
            for h in figure_in_force_would:
                if h.get("by") != "subject":
                    continue
                _msg = _rfig.figure_subject_hold_line(h, _dd)
                flags.append(reason(_msg, "FIGURE NOT IN FORCE", h["field"], h["figure"], "the figure stands only in clause %s of %s" % (h["earlier_clause"], h["earlier_file"]), h["earlier_file"]))
                why[_msg].update(later=h["later_file"], later_clause=h["later_clause"], later_date=_dd.get(h["later_file"], ""))
                fixes.append(_rfig.figure_subject_fix_line(h, _dd))
                for row in rows:
                    if row["field"] == h["field"]:
                        row.update(status="FIGURE NOT IN FORCE", where=_msg)
        except Exception as exc:  # noqa: BLE001 - a check that could not be made is said, never a pass in silence
            notes.append("the subject-pairs figure hold could not be made (%s)" % type(exc).__name__)
    figure_in_force_subject_would: list = []
    if _le().subject_mode() == "report" and _rfig.figure_in_force_mode() != "0" and isinstance(record, dict) and record.get("later_effect_subject"):      # b31 12-28 (data only): what the figures check would name if the subject pairs stood
        try:
            with _le().force_subject():
                _fm = dict(record, later_effect=_le().records(record, force=True))
                figure_in_force_subject_would = [h for h in _rfig.figure_in_force(_fm, units, strip=_rf_strip) if h not in figure_in_force_would]
        except Exception as exc:  # noqa: BLE001
            notes.append("the subject-pairs figure check could not be made (%s)" % type(exc).__name__)
    limit_call_would: list = []
    from . import review_limits
    if review_limits.call_mode() != "0":
        for h in review_limits.limit_call(record.get("fields") or [], list(record.get("calcs") or []), calc_rows, units,
                                          strip=(lambda v: review_stamp.strip_star(v)[0]) if review_stamp.marks_on() else None):
            limit_call_would.append({"field": h["field"], "kind": h["kind"], "inside": h["inside"]})
            notes.append("a limit sum was made for this row (%s): %s %s" % (
                h["field"], h["says"], "A finding carries both of its numbers." if h["kind"] == "carried" else "No finding carries both of its numbers."))
    period_join_would: list = []
    period_join_status: list = []
    from . import verdict_checks as _vc
    _pj_mode = _vc.period_join_mode()
    if _pj_mode != "0":
        try:
            _tv = record.get("typed_verdict") if isinstance(record.get("typed_verdict"), dict) else {}
            _pj_flags, _pj_joins, period_join_status = _vc.verdict_rate_period_check(
                record, units, roots=roots, typed_rows=_tv.get("typed_rows"),
            )
        except Exception as exc:  # noqa: BLE001
            _pj_flags, period_join_status = [], ["the period-join check could not be made (%s)" % type(exc).__name__]
        for sn in period_join_status:
            notes.append(sn)
        for h in _pj_flags:
            if _pj_mode == "1":
                msg = "%s: %s — %s" % (h["kind"], h["field"], h["says"])
                flags.append(reason(msg, h["kind"], h["field"], "", h["says"], h.get("row", "")))
                fixes.append(h["fix"], ask=h.get("ask_fix"))
            else:
                period_join_would.append({"field": h["field"], "kind": h["kind"], "says": h["says"]})
        if _pj_mode == "report" and period_join_would:
            notes.append("period join: %d row(s) (%s) would be held; report only, nothing is held" % (
                len(period_join_would), ", ".join(x["field"] for x in period_join_would)))
    limit_verdict_would: list = []
    limit_verdict_could_not_run = ""             # b31 S44 (CRISSA_FILL_LIMIT_SOURCE report): the check says so, in data only, when it could not run
    _lv_mode = _vc.limit_verdict_mode()
    if _lv_mode != "0":
        try:
            _tv = record.get("typed_verdict") if isinstance(record.get("typed_verdict"), dict) else {}
            from . import limit_source as _ls
            if _ls.mode() != "0" and not _tv.get("typed_rows"):
                limit_verdict_could_not_run = "no typed rows in this record: the check reads typed rows only"
            _lv_flags = _vc.verdict_limit_agreement_check(
                record, roots=roots, calc_rows=calc_rows, typed_rows=_tv.get("typed_rows"),
            )
        except Exception as exc:  # noqa: BLE001
            _lv_flags = []
            notes.append("the limit-verdict check could not be made (%s)" % type(exc).__name__)
        for h in _lv_flags:
            if _lv_mode == "1":
                msg = "%s: %s — %s" % (h["kind"], h["field"], h["says"])
                flags.append(reason(msg, h["kind"], h["field"], "", h["says"], h.get("row", "")))
                fixes.append(h["fix"], ask=h.get("ask_fix"))
            else:
                limit_verdict_would.append({"field": h["field"], "kind": h["kind"], "says": h["says"]})
        if _lv_mode == "report" and limit_verdict_would:
            notes.append("limit verdict: %d row(s) (%s) would be held; report only, nothing is held" % (
                len(limit_verdict_would), ", ".join(x["field"] for x in limit_verdict_would)))
    struck_typed_would: list = []
    _st_mode = _vc.struck_typed_mode()
    if _st_mode != "0":
        try:
            _tv = record.get("typed_verdict") if isinstance(record.get("typed_verdict"), dict) else {}
            _st_flags = _vc.verdict_struck_typed_check(
                record, units, roots=roots, typed_rows=_tv.get("typed_rows"),
                struck_span_ids=set(_tv.get("struck_span_ids") or ()),
                span_clause_map=dict(_tv.get("span_clause_map") or {}),
            )
        except Exception as exc:  # noqa: BLE001
            _st_flags = []
            notes.append("the typed struck-clause check could not be made (%s)" % type(exc).__name__)
        for h in _st_flags:
            if _st_mode == "1":
                msg = "%s: %s — %s" % (h["kind"], h["field"], h["says"])
                flags.append(reason(msg, h["kind"], h["field"], "", h["says"], h.get("row", "")))
                fixes.append(h["fix"], ask=h.get("ask_fix"))
            else:
                struck_typed_would.append({"field": h["field"], "kind": h["kind"], "says": h["says"]})
    from . import typed_rows as _tr_mod
    if _tr_mod.limit_dir_second_on():
        try:
            _tv = record.get("typed_verdict") if isinstance(record.get("typed_verdict"), dict) else {}
            if _tv.get("typed_rows"):
                _lay2 = _vc.detect_columns_by_structure(str(record.get("template_path") or ""), [str(f.get("name")) for f in record.get("fields") or []], roots=roots)
                for h in _vc.verdict_limit_dir_second_check(
                    _lay2["rows"], _tv.get("typed_rows"), _tv.get("independent_directions"),
                    error=str(_tv.get("independent_directions_error") or ""),
                ):
                    msg = "%s: %s — %s" % (h["kind"], h["field"], h["says"])
                    flags.append(reason(msg, h["kind"], h["field"], "", h["says"], h.get("row", "")))
                    fixes.append(h["fix"])
        except Exception as exc:  # noqa: BLE001
            flags.append(reason("LIMIT DIRECTION SECOND CHECK FAILED: %s" % type(exc).__name__, "LIMIT DIRECTION SECOND CHECK FAILED", "record", "", str(exc)[:120], ""))
    silent_would: list = []
    silent_reasons: list = []
    silent_seen: dict = {}
    sil_mode = silent_mode()
    if sil_mode != "0":
        try:
            sil_hits = silent_unproved(record, units, roots, seen=silent_seen)
        except Exception as exc:  # noqa: BLE001 - a check that could not be made is said, never a pass in silence
            sil_hits = []
            notes.append("the silent-row check could not be made (%s)" % type(exc).__name__)
        for h in sil_hits:
            if sil_mode == "1":
                flags.append(reason(h["message"], SILENT_KIND, h["field"], h["value"][:34], h["says"], "%s, %s" % (h["file"], h["place"])))
                fixes.append(h["fix"])
                for row in rows:
                    if row["field"] == h["field"]:
                        row.update(status=SILENT_KIND, where=h["says"])
            else:
                silent_would.append(h["field"])
                silent_reasons.append({k: h[k] for k in ("field", "how", "by", "what", "file", "place")})
    fixline_would: list = []
    cwd_would: list = []                                   # b31 S58 (CRISSA_CLAUSE_WITH_DOCUMENT): per held row, the clause looked up today and with its document
    nsp_would: list = []                                   # b31 S68 (CRISSA_REVIEW_NOT_STATED_PROOF): per held row that reads Not stated, what the search proof says
    quote_would: list = []
    quote_reasons: list = []
    quote_seen: dict = {}
    q_mode = quote_mode()
    q_error = ""
    qnr_mode = quote_must_run_mode()
    qnr_would: list = []
    qnr_reasons: list = []
    iff_mode = quote_in_force_mode()
    iff_hits: list = []                                    # b31 fix-sources: filled by the quotation check's own reading of the table
    lone_mode = lone_quote_mode()
    lone_would: list = []
    lone_reasons: list = []
    lone_noted: list = []
    _le_unj: list = []                                     # b31 S35: the later clauses a reader met that the job's brain never judged (data only)
    if q_mode != "0":
        try:
            with _le().scope_of_record(record, _le_unj):        # b31 S33: the units the job's brain judged (at 1 only those stand)
                q_hits = quote_proof(record, units, roots, seen=quote_seen, in_force=iff_hits if iff_mode != "0" else None)
            cwd_would = quote_seen.pop("clause_with_document", [])             # b31 S58: kept apart from quote_seen (its own record key)
            nsp_would = quote_seen.pop("not_stated_proof", [])                 # b31 S68: kept apart from quote_seen (its own record key)
            lone_hits = lone_quote_proof(record, units, roots, seen=quote_seen, no_quote=lone_mode != "0")       # b31 memo-rows: a lone field that carries a clause
            lone_noted = [h for h in lone_hits if h["kind"] == QUOTE_KINDS[3] and lone_mode == "report"]    # check-holes (b): noted, never held
            q_hits = list(q_hits) + [h for h in lone_hits if not any(h is x for x in lone_noted)]
        except Exception as exc:  # noqa: BLE001 - a check that could not be made is said, never a pass in silence
            q_hits = []
            lone_noted = []
            q_error = type(exc).__name__
            notes.append("the quotation check could not be made (%s)" % q_error)
        for h in lone_noted:
            if h["field"] not in lone_would:
                lone_would.append(h["field"])
            lone_reasons.append({k: h[k] for k in ("field", "kind", "clause", "file", "place")})
        if lone_noted:
            notes.append("memo fields that name a clause and give no words of it between quotation marks (noted, not held): %s" % ", ".join(lone_would[:8]))
        for h in q_hits:
            if h.get("fix_line"):                              # b31 S53: what the fix line says in force, and what it said (data only at report)
                fixline_would.append(dict(h["fix_line"], old_fix=row_fix_words(h["fix_line"]["old_fix"]) if quote_seen.get("rows") else h["fix_line"]["old_fix"],
                                          new_fix=row_fix_words(h["fix_line"]["new_fix"]) if quote_seen.get("rows") else h["fix_line"]["new_fix"]))
            if q_mode == "1":
                flags.append(reason(h["message"], h["kind"], h["field"], h["value"][:34], h["says"],
                                    h.get("where_text") or (("%s, %s" % (h["file"], h["place"])) if h["place"] else h["file"])))
                fixes.append(h["fix"])
                if h.get("fix_line") and fix_line_in_force_mode() == "1" and _cwd().mode() == "1":       # b31 S58: the later clauses the line names, kept in the reason (the fix ask shows their words)
                    why[h["message"]].update(later_clauses=[dict(x) for x in h["fix_line"]["later"]])
                for row in rows:
                    if row["field"] == h["field"]:
                        row.update(status=h["kind"], where=h["says"])
            else:
                if h["field"] not in quote_would:
                    quote_would.append(h["field"])
                quote_reasons.append({k: h[k] for k in ("field", "kind", "clause", "file", "place")})
        if q_mode == "1" and quote_seen.get("rows"):
            notes.append("quotations: %d row(s) of the clause table looked at, %d quotation(s) found word for word at their clause, "
                         "%d from another document read" % (quote_seen.get("rows", 0), quote_seen.get("proved", 0), quote_seen.get("other_document", 0)))
    if q_mode != "0" and qnr_mode != "0":                  # b31 quote-proof-holes (i): a quotation proof that did not run is said, never a pass in silence
        try:
            qnr = quote_not_run(record, units, roots, error=q_error)
        except Exception as exc:  # noqa: BLE001
            qnr = quote_not_run(record, units, roots, error=type(exc).__name__)
        if qnr and not quote_seen.get("rows"):
            if qnr_mode == "1":
                flags.append(reason(qnr["message"], QUOTE_NOT_RUN_KIND, "the list", "", qnr["says"], ""))
                fixes.append(qnr["fix"])
            else:
                qnr_would.append("the list")
                qnr_reasons.append({"proof": qnr["proof"], "why": qnr["why"]})
                notes.append("%s: %s; report only, nothing is held" % (QUOTE_NOT_RUN_KIND, qnr["says"]))
    iff_would: list = []
    iff_reasons: list = []
    if iff_mode != "0":                                    # b31 fix-sources: a quotation proved only in a document a later one amends at that clause
        try:
            if q_mode == "0":                              # the quotation check is off: its reading of the table is made for this check alone
                with _le().scope_of_record(record, _le_unj):
                    quote_proof(record, units, roots, in_force=iff_hits)
        except Exception as exc:  # noqa: BLE001 - a check that could not be made is said, never a pass in silence
            iff_hits = []
            notes.append("the in-force check could not be made (%s)" % type(exc).__name__)
        _shown = _ifs().on()                               # b31 in-force-shown: the later document's own clause is named, and its date
        dates_of = doc_dates(units) if (_shown and iff_hits) else {}
        for h in iff_hits:
            said = ("%s quotes only %s for clause %s, and %s, a later document, names that clause" % (h["field"], h["file"], h["clause"], h["later"]))
            _verb = "restates the words of" if h.get("how") == "restates" else ("is listed on one checklist row with" if h.get("how") == "subject" else "names")      # b31 S64: a later clause that proves it by repeating the words does not name the number
            if _shown and h.get("later_clause"):
                said = ("%s quotes only %s for clause %s, and clause %s of %s, a later document, %s that clause" % (
                    h["field"], h["file"], h["clause"], h["later_clause"], h["later"], _verb))
            if iff_mode == "1":
                _msg = "%s: %s" % (IN_FORCE_KIND, said)
                flags.append(reason(_msg, IN_FORCE_KIND, h["field"], "", "the only quotation is from %s, which %s may change at clause %s" % (
                    h["file"], h["later"], h["clause"]), h["file"]))
                if _shown and h.get("later_clause"):
                    why[_msg].update(later=h["later"], later_clause=h["later_clause"], later_date=_ifs().date_words(dates_of.get(h["later"])))
                    fixes.append("%s: clause %s of %s is %s clause %s of %s, a later document%s: read that clause and quote the words that govern "
                                 "today (or say in plain words that %s still governs)%s" % (
                                     h["field"], h["clause"], h["file"], "restated by" if h.get("how") == "restates" else ("listed on one checklist row with" if h.get("how") == "subject" else "named by"), h["later_clause"], h["later"],
                                     (" dated %s" % _ifs().date_words(dates_of.get(h["later"]))) if dates_of.get(h["later"]) else "", h["file"], _fls.AGAIN_TAIL))
                else:
                    fixes.append("%s: clause %s is named by %s, a later document: read what %s says of it and quote the words that govern today "
                                 "(or say in plain words that %s still governs)%s" % (h["field"], h["clause"], h["later"], h["later"], h["file"], _fls.AGAIN_TAIL))
                for row in rows:
                    if row["field"] == h["field"]:
                        row.update(status=IN_FORCE_KIND, where=said)
            else:
                if h["field"] not in iff_would:
                    iff_would.append(h["field"])
                iff_reasons.append({k: h[k] for k in (("field", "clause", "file", "later", "later_clause") if _shown and h.get("later_clause") else ("field", "clause", "file", "later"))})
                if h.get("how"):
                    iff_reasons[-1]["how"] = h["how"]
        if iff_mode == "report" and iff_reasons:
            notes.append("in force: %d row(s) (%s) quote only a document that a later one names at the cited clause; report only, nothing is held" % (
                len(iff_reasons), ", ".join(iff_would[:6])))
            if _shown:                                      # b31 in-force-shown: the same words as the held reason's, in the note
                notes.append("in force, the later clauses: %s" % "; ".join(
                    "%s: clause %s of %s is %s clause %s of %s" % (r["field"], r["clause"], r["file"], "restated by" if r.get("how") == "restates" else ("listed on one checklist row with" if r.get("how") == "subject" else "named by"), r["later_clause"], r["later"])
                    for r in iff_reasons[:6] if r.get("later_clause")))
    quote_in_force_subject_would: list = []
    if _le().subject_mode() == "report" and iff_mode != "0" and isinstance(record, dict) and record.get("later_effect_subject"):      # b31 12-28 (data only): the rows the quotation hold would name if the subject pairs stood
        try:
            _fm2 = dict(record, later_effect=_le().records(record, force=True))
            _h2: list = []
            with _le().force_subject(), _le().scope_of_record(_fm2):
                quote_proof(_fm2, units, roots, in_force=_h2)
            quote_in_force_subject_would = [{k_: h_.get(k_) for k_ in ("field", "clause", "file", "later", "later_clause", "how")} for h_ in _h2
                                            if not any(h_["field"] == x_["field"] for x_ in iff_hits)]
        except Exception as exc:  # noqa: BLE001
            notes.append("the subject-pairs quotation check could not be made (%s)" % type(exc).__name__)
    if _le_unj and isinstance(record, dict):               # b31 S35: kept on the list's review record, never in what the check says
        record["later_effect_unjudged"] = list(record.get("later_effect_unjudged") or []) + [x for x in _le_unj if x not in (record.get("later_effect_unjudged") or [])]
    cch_mode = change_cell_mode()
    cch_would: list = []
    cch_reasons: list = []
    if cch_mode != "0":
        cch_seen: dict = {}
        try:
            cch_hits = change_cell_check(record, units, roots, seen=cch_seen)
        except Exception as exc:  # noqa: BLE001 - a check that could not be made is said, never a pass in silence
            cch_hits = []
            notes.append("the change-cell check could not be made (%s)" % type(exc).__name__)
        if cch_seen.get("note") and "column" in cch_seen["note"]:
            notes.append("change cell: " + cch_seen["note"])
        for h in cch_hits:
            if cch_mode == "1":
                flags.append(reason(h["message"], CHANGE_CELL_KIND, h["field"], h["value"][:34], h["says"], h["place"] or h["file"]))
                fixes.append(h["fix"], ask=h.get("ask_fix"))
                for row in rows:
                    if row["field"] == h["field"]:
                        row.update(status=CHANGE_CELL_KIND, where=h["says"])
            else:
                if h["field"] not in cch_would:
                    cch_would.append(h["field"])
                cch_reasons.append({k: h[k] for k in ("field", "why", "clause", "file", "place")})
        if cch_mode == "report" and cch_would:
            notes.append("change cell: %d cell(s) of the other side's change column (%s) are traced to no listed change, or say Not stated "
                         "where a change is listed; report only, nothing is held" % (len(cch_would), ", ".join(cch_would[:6])))
    ab_mode = _ab().mode()                                 # b31 S71 (CRISSA_FILL_ABSENCE_CLAIMS): a finding that says the documents do not address a point, looked up
    ab_claims: list = []
    ab_status = ""
    if ab_mode != "0":
        try:
            ab_vals = {str(f.get("name")): (review_stamp.strip_star(str(f.get("value") if f.get("value") is not None else ""))[0] if marks
                                            else str(f.get("value") if f.get("value") is not None else "")) for f in record.get("fields") or []}
            ab = _ab().judge([r for r in record.get("absence_asked") or [] if isinstance(r, dict)], ab_vals,
                             [e for e in record.get("absence_judged") or [] if isinstance(e, dict)])
            ab_claims = ab["claims"]
            ab_status = _ab().status_for(record, ab["stale"])
            if ab_mode == "1":
                for fld in dict.fromkeys(c["field"] for c in ab_claims if c["verdict"] == "clause_carries"):
                    mine = [c for c in ab_claims if c["field"] == fld and c["verdict"] == "clause_carries"]
                    says, fix_to = _ab().hold_words(fld, mine)
                    first = mine[0]["clauses"][0]
                    title = next((r["title"] for r in template_rows(str(record.get("template_path") or record.get("template") or ""),
                                                                    [str(f.get("name")) for f in record.get("fields") or []], roots)
                                  if any(n == fld for _c, n in r["fields"])), "")
                    msg = "%s: %s%s" % (_ab().KIND, fld, says[len("the finding"):] + ((" (row '%s')" % title[:60]) if title else ""))
                    flags.append(reason(msg, _ab().KIND, fld, ab_vals.get(fld, "")[:34], says,
                                        ("%s, %s" % (first["file"], first["place"])) if first["place"] else first["file"]))
                    fixes.append(fix_to)
                    for row in rows:
                        if row["field"] == fld:
                            row.update(status=_ab().KIND, where=says)
        except Exception as exc:  # noqa: BLE001 - a check that could not be made is said, never a pass in silence
            ab_claims = []
            ab_status = "the absence-claim check could not be made (%s)" % type(exc).__name__
            notes.append(ab_status)
    cs_mode = _ab().call_mode()                            # b31 S76 (CRISSA_REVIEW_CALL_AGAINST_SUMS): the finding's call, set beside the kit's own limit sums of its row
    cs_would: list = []
    cs_noted: list = []
    cs_status = ""
    cs_asked = [r for r in record.get("absence_asked") or [] if isinstance(r, dict)]
    cs_on = cs_mode != "0" and (ab_mode != "0" or any(r.get("call") in _ab().CALLS for r in cs_asked))
    if cs_on:
        try:
            cs_vals = {str(f.get("name")): (review_stamp.strip_star(str(f.get("value") if f.get("value") is not None else ""))[0] if marks
                                            else str(f.get("value") if f.get("value") is not None else "")) for f in record.get("fields") or []}
            cs_titles: dict = {}
            for r in template_rows(str(record.get("template_path") or record.get("template") or ""), [str(f.get("name")) for f in record.get("fields") or []], roots):
                for _c, n in r["fields"]:
                    cs_titles[n] = r["title"]
            from . import review_limits as _rl
            cs_hits = _rl.limit_call(record.get("fields") or [], list(record.get("calcs") or []), calc_rows, units,
                                     strip=(lambda v: review_stamp.strip_star(v)[0]) if marks else None)
            cs = _ab().call_against(cs_asked, cs_vals, _ab().sums_by_field(cs_hits, cs_titles))
            cs_would, cs_noted = cs["would"], cs["noted"]
            cs_status = _ab().call_status(cs_asked, cs["stale"])
            if cs_mode == "1":
                for e in cs_would:
                    says, fix_to = _ab().call_hold_words(e)
                    fld = e["field"]
                    title = cs_titles.get(fld, "")
                    msg = "%s: %s%s" % (_ab().CALL_KIND, fld, says[len("the finding"):] + ((" (row '%s')" % title[:60]) if title else ""))
                    flags.append(reason(msg, _ab().CALL_KIND, fld, cs_vals.get(fld, "")[:34], says, e["sums"][0]["label"]))
                    fixes.append(fix_to)
                    for row in rows:
                        if row["field"] == fld:
                            row.update(status=_ab().CALL_KIND, where=says)
        except Exception as exc:  # noqa: BLE001 - a check that could not be made is said, never a pass in silence
            cs_would, cs_noted = [], []
            cs_status = "the call-against-sums check could not be made (%s)" % type(exc).__name__
            notes.append(cs_status)
    lc_mode = limit_contradicted_mode()
    lc_would: list = []
    if lc_mode != "0":
        try:
            lc_hits = limit_contradicted_check(record, roots)
        except Exception as exc:  # noqa: BLE001
            lc_hits = []
            notes.append("the contradicted-limit check could not be made (%s)" % type(exc).__name__)
        for h in lc_hits:
            if lc_mode == "1" and h["field"]:
                flags.append(reason(h["message"], LIMIT_CONTRADICTED_KIND, h["field"], "", h["says"], h["figures"]))
                fixes.append(h["fix"], ask=h.get("ask_fix"))
                for row in rows:
                    if row["field"] == h["field"]:
                        row.update(status=LIMIT_CONTRADICTED_KIND, where=h["says"])
            else:
                lc_would.append({k: h[k] for k in ("field", "row", "title", "kinds", "figures", "label")})
    ccol_mode = clause_column_mode()
    ccol_would: list = []
    if ccol_mode != "0":
        try:
            ccol_hits = clause_column_check(record, units, roots)
        except Exception as exc:  # noqa: BLE001
            ccol_hits = []
            notes.append("the clause-column check could not be made (%s)" % type(exc).__name__)
        for h in ccol_hits:
            if ccol_mode == "1" and h["kind"] == "tie_break":
                continue                                 # at 1 the tie is cured in _clause_column (the form's own column is read), nothing to name
            if ccol_mode == "1":
                flags.append(reason(h["message"], CLAUSE_COLUMN_KIND, h["field"], "", h["says"], h["column"]))
                fixes.append(h["fix"])
            else:
                ccol_would.append({k: h[k] for k in ("field", "kind", "column", "other", "labelled", "rows", "other_labelled", "found_other")})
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
    if cc_mode == "report" and cc_reasons:
        n_tr = sum(1 for r in cc_reasons if r["kind"] == "traced")
        notes.append("clause cell: %d clause reference(s) would be traced to their numbered line (%s) and %d would be flagged as no line "
                     "of any document read; report only, nothing is held" % (n_tr, ", ".join(r["field"] for r in cc_reasons if r["kind"] == "traced")[:80],
                                                                             len(cc_reasons) - n_tr))
    cite_would: list = []
    rel_would: list = []
    cite_fixes: list = []
    if ov_mode != "0":
        try:
            cite_would = _rov.citation_differs(list(record.get("fields") or []), rows, {u.get("file") for u in units}, units)
            tpl = str(record.get("template_path") or "")
            rel_would = _rov.relations(tpl if tpl.lower().endswith(".xlsx") and Path(tpl).is_file() else "", deliverable, record.get("typed_xlsx"))
        except Exception:  # noqa: BLE001 - a new check never stops the review
            cite_would, rel_would = [], []
        if ov_mode == "1":
            cite_fixes = _rov.correction_pairs(cite_would)         # not a flag: the stamped copy gets the place the review traced
            for r_ in rel_would:
                msg_r = _rov.relation_words(r_)
                flags.append(reason(msg_r, "relation", r_["name"] or r_["cell"], _rov._fmt(r_["shown"]),
                                    "the sheet's own formula %s gives %s" % (r_["formula"], _rov._fmt(r_["expected"])), r_["cell"]))
                fixes.append("%s: the cell shows %s; the sheet's own formula %s gives %s from the filled cells" % (
                    r_["name"] or r_["cell"], _rov._fmt(r_["shown"]), r_["formula"], _rov._fmt(r_["expected"])))
    if ov_failed:
        try:
            from . import not_read as _nrd_ov
            _nrd_ov.log("review_row_own_value_error", deliverable=Path(deliverable).name, n=len(ov_failed), kinds=sorted(set(ov_failed))[:3])
        except Exception:  # noqa: BLE001
            pass
    if ov_mode == "report" and (ov_would or cite_would or rel_would):
        notes.append("row own value: %d figure(s) rest on a note or another place than their row's own cell, %d footnote(s) cite another place than the trace, "
                     "%d sheet relation(s) do not hold; report only, nothing is held" % (len(ov_reasons), len(cite_would), len(rel_would)))
    if rw_mode == "report" and rw_would:
        notes.append("row trace: %d figure(s) in %s rest on a place that shows fewer digits than the file does (a rounder figure); "
                     "report only, nothing is held" % (len(rw_reasons), ", ".join(rw_would[:6])))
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
    mvl_would: list = []                                     # b31 S107 (27 Dec): a memo may not contradict the list it is made from (CRISSA_REVIEW_MEMO_VS_LIST, ships report)
    mvl_missing: list = []
    try:
        from . import memo_vs_list as _mvl
        if _mvl.mode() != "0":
            found_l, lone_l = _mvl.for_review(record, deliverable, roots)
            if found_l is not None:
                from . import memo_rows as _mrw
                mvl_would, mvl_missing = _mvl.contradictions(record, found_l, lone_l, concepts, _mrw._clean)
                if _mvl.mode() == "1":
                    for c_m in mvl_would:
                        flags.append(reason(_mvl.reason(c_m), "MEMO VS LIST", c_m["field"], c_m["memo_date"],
                                            "the checklist row '%s' worked out %s" % (c_m["row"], " and ".join(c_m["list_dates"])), ""))
                        fixes.append(_mvl.fix(c_m))
    except Exception:  # noqa: BLE001 - a look that cannot be made holds nothing
        mvl_would, mvl_missing = [], []
    ns_candidates: list = []
    try:                                                    # b31 S107: 'Not stated' is a claim that needs its proof (CRISSA_REVIEW_NOT_STATED_CLAIM, ships 1)
        from . import review_not_stated as _rns
        if _rns.claim_mode() != "0":
            cl_ns = _rns.claims(record, units, sys.modules[__name__])
            ns_candidates = _rns.candidates(cl_ns)
            if _rns.claim_mode() == "1":
                for c_ns in cl_ns:
                    flags.append(reason(_rns.words(c_ns), "NOT STATED", c_ns["field"], "Not stated",
                                        "a look at the papers found figures near this row's own label", ""))
                    fixes.append(_rns.fix(c_ns))
    except Exception:  # noqa: BLE001 - a look that cannot be made holds nothing by itself
        pass
    try:
        from . import review_not_stated as _rns2
        nt_on = _rns2.nothing_traced_mode() == "1"
    except Exception:  # noqa: BLE001
        nt_on = False
    fr_agreed: list = []                                    # b31 S107 mend 3: the two hooks of the one-road fill (CRISSA_REVIEW_FIX_ROUND_HOLDS, ships report)
    stale_would: list = []
    try:
        from . import review_not_stated as _rns3
        fr_mode = _rns3.fix_round_holds_mode()
    except Exception:  # noqa: BLE001
        fr_mode = "0"
    if fr_mode != "0":
        try:
            by_row = {r["field"]: r for r in rows}
            for fr in record.get("fix_removed") or []:        # a round removed a held row's figure: it stays held unless the papers hold nothing near the row's label
                f_ = str((fr or {}).get("field") or "")
                r_ = by_row.get(f_)
                if not f_ or not r_ or r_.get("status") in ("TRACED", "TEXT, FIGURES TRACED"):
                    continue
                if not _rns3.stated_places(f_, units, sys.modules[__name__]):
                    fr_agreed.append(f_)
        except Exception:  # noqa: BLE001
            fr_agreed = []
        try:
            calcs_by = {str(c.get("label") or ""): c for c in record.get("calcs") or [] if isinstance(c, dict)}
            by_row = {r["field"]: r for r in rows}
            for s_ in record.get("stale_rows") or []:        # a row worked out from a figure the round changed and not worked out again
                f_, because, lab = str(s_.get("field") or ""), str(s_.get("because") or ""), str(s_.get("calc") or "")
                r_, c_ = by_row.get(f_), calcs_by.get(lab)
                if not r_ or not because:
                    continue
                if c_ is not None and not any(_match(v, d, raw, fv, fd, fr2) for v, d, raw in numbers(str(c_.get("result") or ""))
                                              for fv, fd, fr2 in numbers(str(r_.get("value") or ""))):
                    continue
                stale_would.append(f_)
                if fr_mode == "1":
                    r_.update(status="STALE", where="worked out from %s, which the last round changed" % because)
                    flags.append(reason("STALE: %s was worked out from %s, which the last fix round changed; the figure shown is the earlier one" % (f_, because),
                                        "STALE", f_, str(r_.get("value") or "")[:34], "worked out from %s, which the last fix round changed" % because, ""))
                    fixes.append("%s: worked out from %s, which the last fix round changed; run calculate again with the figures as they are now" % (f_, because))
        except Exception:  # noqa: BLE001
            stale_would = []
    if nt_on and traced == 0 and not flags and not int((quote_seen or {}).get("proved") or 0) and not int((quote_seen or {}).get("lone_proved") or 0):
        flags.append(reason("NOTHING TRACED: no figure of this file was traced and no quotation proved at its clause", "NOT TRACED", "the file", "",
                            "no figure of this file was traced and no quotation proved at its clause"))
        fixes.append("no figure of this file was traced and no quotation proved at its clause; the file stays a draft until a person reads it against the papers")
    return {"rows": rows, "flags": flags, "traced": traced, "figures": figures, "texts": texts, "notes": notes,
            "calcs": calc_rows, "units": len(units), "fixes": [row_fix_words(x) if quote_seen.get("rows") else x for x in fixes],   # (the foreman 12-24) the row-fix words only where the row-fix road runs: a list of clause rows
            "copied_would": copied_would, "copied_note": copied_note,
            "copied_failed": copied_failed, "template_source_would": template_source_would, "standard_met_would": standard_met_would,
            "date_trace_would": date_trace_would, "limit_call_would": limit_call_would,
            **({"sum_inputs_would": sum_inputs_would} if _rfig.sum_inputs_mode() != "0" else {}),
            **({"figure_in_force_would": figure_in_force_would} if _rfig.figure_in_force_mode() != "0" else {}),
            **({"figure_in_force_subject_would": figure_in_force_subject_would} if figure_in_force_subject_would else {}),
            **({"quote_in_force_subject_would": quote_in_force_subject_would} if quote_in_force_subject_would else {}),
            "period_join_would": period_join_would, "period_join_status": period_join_status,
            "limit_verdict_would": limit_verdict_would, "struck_typed_would": struck_typed_would,
            **({"limit_verdict_could_not_run": limit_verdict_could_not_run} if limit_verdict_could_not_run else {}),
            "silent_would": silent_would, "silent_reasons": silent_reasons, "silent_seen": silent_seen,
            "quote_would": quote_would, "quote_reasons": quote_reasons, "quote_seen": quote_seen,
            "quote_in_force_would": iff_would, "quote_in_force_reasons": iff_reasons,
            **({"fix_line_in_force_would": fixline_would} if fixline_would else {}),
            **({"clause_with_document_would": cwd_would} if cwd_would else {}),
            **({"not_stated_proof_would": nsp_would} if nsp_would else {}),
            **({"absence_claims": ab_claims, "absence_claims_status": ab_status} if ab_mode != "0" else {}),
            **({"call_against_sums_would": cs_would, "call_against_sums_noted": cs_noted, "call_against_sums_status": cs_status} if cs_on else {}),
            "lone_quote_would": lone_would, "lone_quote_reasons": lone_reasons,
            "row_whole_would": rw_would, "row_whole_reasons": rw_reasons,
            **({"not_stated_candidates": ns_candidates} if ns_candidates else {}),
            **({"memo_vs_list_would": mvl_would} if mvl_would else {}),
            **({"memo_vs_list_missing": mvl_missing} if mvl_missing else {}),
            **({"fix_removed_agreed": fr_agreed} if fr_agreed else {}),
            **({"stale_would": stale_would} if stale_would else {}),
            **{k_: v_ for k_, v_ in (("row_own_value_would", ov_reasons), ("cite_differs_would", cite_would), ("relation_would", rel_would),
                                    ("cite_corrections", cite_fixes)) if v_},
            "clause_cell_would": cc_would, "clause_cell_reasons": cc_reasons,
            "change_cell_would": cch_would, "change_cell_reasons": cch_reasons,
            "limit_contradicted_would": lc_would, "clause_column_would": ccol_would,
            "quote_not_run_would": qnr_would, "quote_not_run_reasons": qnr_reasons,
            "why": [why.get(f) or flag_reason(f) for f in flags]}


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


def _quote_seen_record(seen) -> dict:
    """What the review record keeps of the quotation proof's counts: rows, proved, other_document, and (S31, data only, only when the
    S27 pairing proved a row) paired_proved: per row proved through a later clause the block paired, the row and the pair."""
    seen = seen or {}
    out = {k: seen.get(k, 0) for k in ("rows", "proved", "other_document")}
    if seen.get("paired_proved"):
        out["paired_proved"] = [dict(x) for x in seen["paired_proved"]]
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
    rec = join_calcs_for_record(rec, roots)        # b31 S66 (CRISSA_FILL_PERIOD_JOIN_SUMS): the period join's calculations, whichever road made the list
    res = check(rec, path, roots=roots)
    try:                                                   # S100 mend 1 point 6 (CRISSA_FILL_NOT_READ_SAID): a paper the job did not read = no CHECKED
        from . import not_read as _nrd
        if rec.get("not_read") and _nrd.mode() != "0":
            if _nrd.on():
                res["flags"] = list(res["flags"]) + [_nrd.flag(rec["not_read"])]
                res["why"] = list(res.get("why") or []) + [dict(flag_reason(res["flags"][-1], field="papers"), kind="NOT READ")]
                res["fixes"] = list(res.get("fixes") or []) + ["A draft stays a DRAFT while papers of its folder were not read: a new job that reads them makes a new list; a fix round on this list keeps the names it had."]
            else:
                _nrd.log("review_not_read_would", deliverable=path.name, n=len(rec["not_read"]))
    except Exception:  # noqa: BLE001 - fail closed: a record that lists papers not read is never CHECKED because a line could not be built
        if rec.get("not_read") and os.environ.get("CRISSA_FILL_NOT_READ_SAID", "1").strip().lower() not in ("0", "off", "false", "no", "", "report"):
            res["flags"] = list(res["flags"]) + ["NOT READ: papers of the folder were not read, so the draft cannot be CHECKED"]
            res["why"] = list(res.get("why") or []) + [{"kind": "NOT READ", "field": "papers", "value": "", "says": "papers of the folder were not read", "where": ""}]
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
    from . import review_dates
    if review_dates.trace_mode() == "report":
        rec["date_trace_would"] = list(res.get("date_trace_would") or [])
    else:
        rec.pop("date_trace_would", None)
    from . import review_limits
    if review_limits.call_mode() != "0":
        rec["limit_call_would"] = list(res.get("limit_call_would") or [])
    else:
        rec.pop("limit_call_would", None)
    from . import verdict_checks as _vc
    if _vc.period_join_mode() == "report":
        rec["period_join_would"] = list(res.get("period_join_would") or [])
        if res.get("period_join_status"):
            rec["period_join_status"] = list(res["period_join_status"])
        else:
            rec.pop("period_join_status", None)
    else:
        rec.pop("period_join_would", None)
        rec.pop("period_join_status", None)
    if _vc.limit_verdict_mode() == "report":
        rec["limit_verdict_would"] = list(res.get("limit_verdict_would") or [])
    else:
        rec.pop("limit_verdict_would", None)
    if res.get("limit_verdict_could_not_run") and _vc.limit_verdict_mode() != "0":
        rec["limit_verdict_could_not_run"] = str(res["limit_verdict_could_not_run"])
    else:
        rec.pop("limit_verdict_could_not_run", None)
    if _vc.struck_typed_mode() == "report":
        rec["struck_typed_would"] = list(res.get("struck_typed_would") or [])
    else:
        rec.pop("struck_typed_would", None)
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
    if silent_mode() == "report":
        rec["silent_would"] = list(res.get("silent_would") or [])
        rec["silent_reasons"] = list(res.get("silent_reasons") or [])
    else:
        rec.pop("silent_would", None)
        rec.pop("silent_reasons", None)
    if _own_value_mode() == "report":                      # b31 S107 mend 1: the would-rows are KEPT in the record (and one log row, shape only)
        for k_ in ("row_own_value_would", "cite_differs_would", "relation_would"):
            if res.get(k_):
                rec[k_] = list(res[k_])
            else:
                rec.pop(k_, None)
        if any(res.get(k_) for k_ in ("row_own_value_would", "cite_differs_would", "relation_would")):
            try:
                from . import not_read as _nrd_ov
                _nrd_ov.log("review_row_own_value_would", deliverable=path.name, own=len(res.get("row_own_value_would") or []),
                            cite=len(res.get("cite_differs_would") or []), relation=len(res.get("relation_would") or []))
            except Exception:  # noqa: BLE001
                pass
    else:
        for k_ in ("row_own_value_would", "cite_differs_would", "relation_would"):
            rec.pop(k_, None)
    rec.pop("not_stated_candidates", None)                 # b31 S107 mend 3: the candidates are a LOG ROW only; a tool can read the record, so it never holds them
    if res.get("not_stated_candidates"):
        try:
            from . import not_read as _nrd_ns
            _nrd_ns.log("review_not_stated_candidates", deliverable=path.name, n=len(res["not_stated_candidates"]),
                        rows=["%s: %s" % (c_["field"], "; ".join(c_["candidates"])) for c_ in res["not_stated_candidates"]][:40],
                        is_="candidates only, not an answer")
        except Exception:  # noqa: BLE001
            pass
    for k_ in ("memo_vs_list_would", "memo_vs_list_missing"):
        if res.get(k_):
            rec[k_] = list(res[k_])
        else:
            rec.pop(k_, None)
    for k_ in ("fix_removed_agreed", "stale_would"):
        if res.get(k_) and review_not_stated_fr_mode() != "0":
            rec[k_] = list(res[k_])
        else:
            rec.pop(k_, None)
    if row_whole_mode() == "report":
        rec["row_whole_would"] = list(res.get("row_whole_would") or [])
        rec["row_whole_reasons"] = list(res.get("row_whole_reasons") or [])
    else:
        rec.pop("row_whole_would", None)
        rec.pop("row_whole_reasons", None)
    if change_cell_mode() == "report":
        rec["change_cell_would"] = list(res.get("change_cell_would") or [])
        rec["change_cell_reasons"] = list(res.get("change_cell_reasons") or [])
    else:
        rec.pop("change_cell_would", None)
        rec.pop("change_cell_reasons", None)
    if limit_contradicted_mode() == "report":
        rec["limit_contradicted_would"] = list(res.get("limit_contradicted_would") or [])
    else:
        rec.pop("limit_contradicted_would", None)
    if clause_column_mode() == "report":
        rec["clause_column_would"] = list(res.get("clause_column_would") or [])
    else:
        rec.pop("clause_column_would", None)
    if quote_must_run_mode() == "report":
        rec["quote_not_run_would"] = list(res.get("quote_not_run_would") or [])
        rec["quote_not_run_reasons"] = list(res.get("quote_not_run_reasons") or [])
    else:
        rec.pop("quote_not_run_would", None)
        rec.pop("quote_not_run_reasons", None)
    if clause_cell_mode() == "report":
        rec["clause_cell_would"] = list(res.get("clause_cell_would") or [])
        rec["clause_cell_reasons"] = list(res.get("clause_cell_reasons") or [])
    else:
        rec.pop("clause_cell_would", None)
        rec.pop("clause_cell_reasons", None)
    if lone_quote_mode() == "report" and quote_mode() != "0":
        rec["lone_quote_would"] = list(res.get("lone_quote_would") or [])
        rec["lone_quote_reasons"] = list(res.get("lone_quote_reasons") or [])
    else:
        rec.pop("lone_quote_would", None)
        rec.pop("lone_quote_reasons", None)
    if quote_mode() == "report":
        rec["quote_would"] = list(res.get("quote_would") or [])
        rec["quote_reasons"] = list(res.get("quote_reasons") or [])
        if (res.get("quote_seen") or {}).get("rows"):
            rec["quote_seen"] = _quote_seen_record(res["quote_seen"])
        else:
            rec.pop("quote_seen", None)
    else:
        for _k in ("quote_would", "quote_reasons", "quote_seen"):
            rec.pop(_k, None)
        if quote_mode() == "1" and (res.get("quote_seen") or {}).get("rows"):       # armed: what the stamp stands on, for the page
            rec["quote_seen"] = _quote_seen_record(res["quote_seen"])
    if res.get("clause_with_document_would"):               # b31 S58: the clause as looked up today and with the document the row's words name
        rec["clause_with_document_would"] = list(res["clause_with_document_would"])
    else:
        rec.pop("clause_with_document_would", None)
    if res.get("not_stated_proof_would"):                   # b31 S68: per held row that reads Not stated, what the search proof says
        rec["not_stated_proof_would"] = list(res["not_stated_proof_would"])
    else:
        rec.pop("not_stated_proof_would", None)
    if "absence_claims" in res:                             # b31 S71: per point a finding says the documents do not address, what the kit's subject match found
        rec["absence_claims"] = list(res["absence_claims"])
        rec["absence_claims_status"] = str(res.get("absence_claims_status") or "")
    else:
        rec.pop("absence_claims", None)
        rec.pop("absence_claims_status", None)
    if "call_against_sums_would" in res:                    # b31 S76: per finding whose call every sum of its row says the opposite of (report: only recorded)
        rec["call_against_sums_would"] = list(res["call_against_sums_would"])
        rec["call_against_sums_noted"] = list(res.get("call_against_sums_noted") or [])
        rec["call_against_sums_status"] = str(res.get("call_against_sums_status") or "")
    else:
        for _k in ("call_against_sums_would", "call_against_sums_noted", "call_against_sums_status"):
            rec.pop(_k, None)
    if res.get("fix_line_in_force_would"):                  # b31 S53: what the fix line of a held row says in force (report) or said and now says (1)
        rec["fix_line_in_force_would"] = list(res["fix_line_in_force_would"])
    else:
        rec.pop("fix_line_in_force_would", None)
    from . import review_figures as _rfig                       # b31 S67
    if _rfig.sum_inputs_mode() != "0":
        rec["sum_inputs_would"] = list(res.get("sum_inputs_would") or [])
    else:
        rec.pop("sum_inputs_would", None)
    if _rfig.figure_in_force_mode() != "0":
        rec["figure_in_force_would"] = list(res.get("figure_in_force_would") or [])
    else:
        rec.pop("figure_in_force_would", None)
    for _k in ("figure_in_force_subject_would", "quote_in_force_subject_would"):          # b31 12-28 (CRISSA_FILL_SUBJECT_PAIRS report): data only
        if res.get(_k):
            rec[_k] = list(res[_k])
        else:
            rec.pop(_k, None)
    if quote_in_force_mode() == "report":
        rec["quote_in_force_would"] = list(res.get("quote_in_force_would") or [])
        rec["quote_in_force_reasons"] = list(res.get("quote_in_force_reasons") or [])
    else:
        rec.pop("quote_in_force_would", None)
        rec.pop("quote_in_force_reasons", None)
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
    try:
        fixes_c = _rov_pairs(res)
        if fixes_c:
            from . import review_own_value as _rov2
            n_c = _rov2.rewrite_file(dst, fixes_c)
            for f_ in rec.get("fields") or []:
                for old_, new_ in fixes_c:
                    if old_ in str(f_.get("footnote") or ""):
                        f_["footnote"] = str(f_["footnote"]).replace(old_, new_)
            rec["cite_corrected"] = [{"old": o, "new": n} for o, n in fixes_c]
            _save_record(path, rec)
            from . import not_read as _nrd_c
            _nrd_c.log("review_citation_corrected", deliverable=dst.name, pairs=len(fixes_c), places_changed=n_c)
    except Exception:  # noqa: BLE001 - a copy whose footnote cannot be corrected stays as stamped
        pass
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


def _open_loop_answer(args, out_dir):
    """CRISSA_JOB_OPEN_LOOP = 1 and a draft the open loop wrote (judge_call's own predicate): the check's answer. Otherwise None (the old review)."""
    try:
        from . import open_loop, judge_call, open_loop_check, template_fill
        if not open_loop.on() or not _is_user():
            return None
        nm = str((args if isinstance(args, dict) else {}).get("deliverable") or "").strip()
        if not nm or "/" in nm or "\\" in nm or ".." in nm or nm.startswith("."):
            return None
        od = Path(out_dir) if out_dir else template_fill.output_dir()
        if not judge_call.is_open_loop_draft(nm, str(od)):
            return None
    except Exception:  # noqa: BLE001 - a fault in the test itself leaves the old road as it was
        return None
    try:
        return open_loop_check.answer_for_tool(nm, od)
    except Exception as exc:  # noqa: BLE001 - never the row review on such a draft
        return "The check's record of %s could not be read (%s); the file stays a DRAFT." % (nm, type(exc).__name__)


def run(name: str, args: dict, *, roots=None, out_dir: Path | None = None, ask=None, today: str = "") -> str:
    with _RUN_LOCK:
        LAST_DETAIL.clear()
        try:
            held = _open_loop_answer(args, out_dir)       # b31 12-28: a draft the open loop wrote is answered from its own check, never row-reviewed
            raw = held if held is not None else _run_inner(name, args, roots=roots, out_dir=out_dir, ask=ask, today=today)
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


def struck_units(path: Path, notes: list | None = None, form: bool = False) -> list[dict]:
    """(b31 N4, CRISSA_JOB_REDLINE) The lines of a Word file that exist only in its original reading (a clause the other side struck out
    whole), as places a row can cite: [{file, place: 'struck clause 7.1', text: the line as the original reads it, struck: True}].
    '1' = returned; 'report' = [] and a note in `notes` says how many would be; '0' or no such line = []. A kept clause that lost some words
    is not here: its words stay as the accepted reading has them."""
    try:
        from . import local_docs
        mode = local_docs.redline_mode()
        if mode == "0" or Path(path).suffix.lower() != ".docx" or not local_docs.docx_marks_on():
            return []
        lines = local_docs.docx_redline(Path(path)).get("struck") or []
        if not lines:
            return []
        if mode != "1":
            if notes is not None:
                notes.append("%s: %d struck line%s would be traced to the original reading (report only)" % (
                    Path(path).name, len(lines), "" if len(lines) == 1 else "s"))
            return []
        out, seen = [], {}
        for s in lines:
            base = "struck clause %s" % s["clause"] if s.get("clause") else "struck line"
            seen[base] = seen.get(base, 0) + 1
            out.append({"file": Path(path).name, "place": base if seen[base] == 1 else "%s (%d)" % (base, seen[base]),
                        "text": s["line"], "struck": True, **({"form": True} if form else {})})
        return out
    except Exception:  # noqa: BLE001
        return []
