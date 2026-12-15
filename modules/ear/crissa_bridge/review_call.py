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
import urllib.request
import zipfile
from pathlib import Path

from . import review_ledger, review_stamp
from .home import HOME
from .local_docs import (USER_LEVELS, _read_zip_member, _xlsx_shared_strings, _xlsx_sheet_entries, cap_tool_output,
                         extract_document_text, resolve_readable_file)

NAME = "review_deliverable"
LOOP_ENV = "CRISSA_REVIEW_LOOP"
SUB_ENV = "CRISSA_REVIEW_SUB"
MAX_RESULT_CHARS = 4000
MAX_UNITS = 6000
MAX_PDF_PAGES = 80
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
            "properties": {"deliverable": {"type": "string", "description": "The draft's file name, e.g. summary-DRAFT.xlsx"}},
            "required": ["deliverable"],
        },
    },
}
GLOSS = "review_deliverable (trace every filled figure to its source, re-add sums, write the CHECKED copy)"

_ASKER = {"level": None, "voice": False}
LAST_DETAIL: dict = {}


def _flag(name: str, default: str) -> bool:
    return str(os.environ.get(name, default)).strip().lower() not in ("0", "false", "no", "off", "")


def loop_on(env=None) -> bool:
    """(CRISSA_REVIEW_LOOP, default 1; 0 = as before: no -DRAFT name, no stamp, no record, no review tool)."""
    e = os.environ if env is None else env
    return str(e.get(LOOP_ENV, "1")).strip().lower() not in ("0", "false", "no", "off")


def scratch_calc_on(env=None) -> bool:
    """(CRISSA_REVIEW_SCRATCH_CALC, default 1; 0 = as before: every untraced calculation input is a flag)."""
    e = os.environ if env is None else env
    return str(e.get("CRISSA_REVIEW_SCRATCH_CALC", "1")).strip().lower() not in ("0", "false", "no", "off", "")


def sub_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(SUB_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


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
    return _ASKER["level"] in USER_LEVELS and bool(_ASKER["voice"])


def take_detail() -> dict:
    d = dict(LAST_DETAIL)
    LAST_DETAIL.clear()
    return d


# ------------------------------------------------------------------ numbers
_MULT = {"k": 1e3, "thousand": 1e3, "m": 1e6, "mm": 1e6, "million": 1e6, "b": 1e9, "bn": 1e9, "billion": 1e9}
_NUM = re.compile(r"(?<![\w.])(\()?\s*(-)?\s*\$?\s*(\d[\d,]*(?:\.\d+)?|\.\d+)\s*(%|x\b|mm\b|bn\b|million\b|billion\b|thousand\b|[kmb]\b)?",
                  re.I)


def numbers(text: str) -> list[tuple[float, int, str]]:
    """[(value, decimals shown, raw)] for every number in a text; $ , ( ) % x K M B million are read, not kept."""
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
        if m.group(2) or (m.group(1) and ")" in str(text)[m.end():m.end() + 2]):
            v = -v
        out.append((v, dec, m.group(0).strip().lstrip("( ")))
    return out


def _same(a: float, ad: int, b: float, bd: int) -> bool:
    """a (shown to ad decimals) is b (shown to bd decimals): equal, or one is the other rounded to the shorter one."""
    if abs(a - b) <= 1e-9 * max(1.0, abs(a), abs(b)):
        return True
    d = min(ad, bd)
    return d < max(ad, bd) and round(a, d) == round(b, d) and abs(a - b) <= 0.5 * 10 ** (-d) + 1e-12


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


def units_of(path: Path, ev: dict | None = None) -> list[dict]:
    """Places in one file: [{file, place, text}]. pdf: a page each; xlsx: a cell each; others: a line each."""
    ev = ev or {}
    ext = path.suffix.lower()
    name = path.name
    out: list[dict] = []
    if ext == ".xlsx":
        for place, text in _xlsx_cells(path, str(ev.get("sheet") or "")):
            out.append({"file": name, "place": place, "text": text})
        return out
    if ext == ".pdf":
        ps, pe = ev.get("page_start"), ev.get("page_end")
        text, _m = extract_document_text(path, page_start=int(ps) if ps else None, page_end=int(pe) if pe else None)
        first = int(ps) if ps else 1
        if "--- Page " in text:
            for m in re.finditer(r"--- Page (\d+) ---\n(.*?)(?=\n--- Page \d+ ---|\Z)", text, re.S):
                out.append({"file": name, "place": "page %s" % m.group(1), "text": m.group(2)})
        else:
            for i, pg in enumerate(text.split("\f")[:MAX_PDF_PAGES]):
                if pg.strip():
                    out.append({"file": name, "place": "page %d" % (first + i), "text": pg})
        return out
    text, _m = extract_document_text(path)
    for i, ln in enumerate(text.splitlines(), 1):
        if ln.strip():
            out.append({"file": name, "place": "line %d" % i, "text": ln})
        if len(out) > MAX_UNITS:
            break
    return out


def source_units(reads: list[dict], roots=None) -> tuple[list[dict], list[str]]:
    """The places of every file this job read (once each per read request); (units, notes)."""
    units: list[dict] = []
    notes: list[str] = []
    seen = set()
    for ev in reads:
        key = (ev.get("path"), ev.get("sheet"), ev.get("page_start"), ev.get("page_end"))
        if key in seen:
            continue
        seen.add(key)
        p, err = resolve_readable_file(str(ev.get("path") or ""), roots=roots, read_outputs=True)
        if err or p is None:
            notes.append("source %s not reopened: %s" % (ev.get("path"), str(err)[:80]))
            continue
        try:
            units.extend(units_of(p, ev))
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
    return False


def find_number(value: float, dec: int, units: list[dict], raw: str = "") -> dict | None:
    for u in units:
        for v, d, sraw in numbers(u["text"]):
            if _match(value, dec, raw, v, d, sraw):
                return u
    return None


# ------------------------------------------------------------------ calculations
def rerun(args: dict) -> str:
    """The calculator's own code on the recorded arguments (the same line the job got); '' when it cannot run."""
    from . import calculate_call as C
    saved = dict(C._ASKER)
    C._ASKER["level"], C._ASKER["voice"] = sorted(USER_LEVELS)[0], True
    try:
        return str(C._run_inner("calculate", dict(args)))
    except Exception as exc:  # noqa: BLE001
        return "ERROR %s" % type(exc).__name__
    finally:
        C._ASKER.update(saved)
        C.LAST_DETAIL.clear()


_INPUT_KEYS = {
    "cap_rate": ("noi", "value", "cap_rate_pct", "annual_debt_service", "equity_invested"),
    "mortgage": ("principal", "annual_rate_pct", "years", "months", "after_months"),
    "npv": ("rate_pct", "cash_flows"),
    "irr": ("cash_flows",),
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
    for r in snap["reads"]:
        if r["ts"] > made and (r.get("path"), r.get("sheet"), r.get("page_start"), r.get("page_end")) not in seen_r:
            reads.append(r)
    for c in snap["calcs"]:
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


FIX_HINT = ("If it was worked out from other figures, run calculate on it with the source figures, then call "
            "review_deliverable again; if it is in a document, read that document first.")


def check(record: dict, deliverable: Path, *, roots=None, units: list[dict] | None = None, notes: list[str] | None = None) -> dict:
    """The table and the verdict. {rows, flags, traced, figures, texts, notes, calcs, fixes}."""
    notes = list(notes or [])
    if units is None:
        units, n2 = source_units(list(record.get("reads") or []), roots)
        notes += n2
    rows: list[dict] = []
    flags: list[str] = []
    fixes: list[str] = []
    # calculations first: re-run, then their inputs, in the order they were made
    good_out: list[tuple[float, int, str]] = []
    calc_rows = []
    deferred: list = []
    for i, c in enumerate(record.get("calcs") or [], 1):
        args = c.get("args") or {}
        again = rerun(args)
        rec = str(c.get("result") or "")
        same = [round(x[0], 6) for x in numbers(again)] == [round(x[0], 6) for x in numbers(rec)] and not again.startswith("ERROR")
        bad_in, bad_t = [], []
        for v, d, raw in calc_inputs(args):
            if abs(v) in UNIT_CONSTANTS and float(v).is_integer():
                continue
            if find_number(v, d, units, raw) or any(_match(v, d, raw, g, gd, graw) for g, gd, graw in good_out):
                continue
            bad_in.append(raw)
            bad_t.append((v, d, raw))
        label = str(args.get("label") or args.get("action") or "calculation")
        st = "OK" if same and not bad_in else "FAIL"
        if not same:
            flags.append("MISMATCH: calculation %d (%s) does not re-run to its recorded line" % (i, label))
        if bad_in:
            deferred.append((i, label, bad_in, bad_t, rec))       # judged after every calculation is known (scratch_calc_on)
        if st == "OK":
            good_out.extend(numbers(rec))
        calc_rows.append({"n": i, "label": label, "status": st, "inputs_bad": bad_in, "rerun_same": same})
    field_nums = [t for f in record.get("fields") or [] for t in numbers(str(f.get("value")))
                  if not _year(t[2]) and not (abs(t[0]) in UNIT_CONSTANTS and float(t[0]).is_integer())]
    for i, label, bad_in, bad_t, rec in deferred:
        # THE RULE (14 Dec, live run 2): a calculation with an input in no source is a FLAG only when one of its figures is IN the
        # file: the untraced input itself, or a result that no checked calculation gives. Otherwise it is a scratch sum (a guess the
        # job replaced) and is listed as a note. Any figure IN the file still has to trace on its own.
        mine = list(bad_t) + [t for t in numbers(rec) if not any(_match(*t, g, gd, graw) for g, gd, graw in good_out)]
        used = any(_match(*t, *u) for t in mine for u in field_nums)
        if scratch_calc_on() and not used:
            calc_rows[i - 1]["status"] = "SCRATCH"
            notes.append("calculation %d (%s) is a scratch sum, not used in the file (it used %s, which is in no source; no figure of "
                         "it is in a field)" % (i, label, ", ".join(bad_in[:4])))
            continue
        flags.append("NOT TRACED: calculation %d (%s) uses %s, which is in no source it read" % (i, label, ", ".join(bad_in[:4])))
        fixes.append("calculation %d (%s) uses %s: read the document that gives it, or take the figure from one you read"
                     % (i, label, ", ".join(bad_in[:4])))

    def via_calc(v, d, raw):
        for j, c in enumerate(calc_rows, 1):
            if c["status"] == "OK" and any(_match(v, d, raw, x, xd, xr) for x, xd, xr in numbers(str(record["calcs"][j - 1].get("result") or ""))):
                return j
        return 0

    def mismatch(name, v, d, raw, shown):
        """A calculation made for this field (its label shares a word with the field's name) that gives ANOTHER number."""
        ft = _tokens(name)
        for j, c in enumerate(calc_rows, 1):
            lt = _tokens(c["label"])
            if c["status"] == "OK" and ft and lt and (ft <= lt or lt <= ft):     # the same thing by name, not one shared word
                got = _first_number(str(record["calcs"][j - 1].get("result") or ""))
                if got and not _match(v, d, raw, got[0], got[1], got[2]):
                    return "MISMATCH: %s says %s, but calculation %d (%s) gives %s" % (name, shown, j, c["label"], got[2])
        return ""

    traced = 0
    figures = texts = 0
    for f in record.get("fields") or []:
        name, value = str(f.get("name")), str(f.get("value"))
        row = {"field": name, "value": value, "status": "", "where": ""}
        if _is_figure(value):
            figures += 1
            v, d, raw = numbers(value)[0]
            u = find_number(v, d, units, raw)
            hit = 0 if u else via_calc(v, d, raw)
            if u:
                row.update(status="TRACED", where="%s, %s" % (u["file"], u["place"]))
                traced += 1
            elif hit:
                row.update(status="TRACED", where="calculation %d (%s), re-run and inputs traced" % (hit, calc_rows[hit - 1]["label"]))
                traced += 1
            else:
                mm = mismatch(name, v, d, raw, value)
                row.update(status="MISMATCH" if mm else "NOT TRACED", where=mm or "in no source and no checked calculation")
                flags.append(mm or "NOT TRACED: %s = %s" % (name, value))
                fixes.append("%s = %s: %s" % (name, value, mm.split(": ", 1)[1] if mm else FIX_HINT))
        else:
            texts += 1
            sig = [(v, d, raw) for v, d, raw in numbers(value)
                   if not _year(raw) and (len(re.sub(r"\D", "", raw)) >= 3 or re.search(r"[.%$]", raw))]
            bad = [(v, d, raw) for v, d, raw in sig if not find_number(v, d, units, raw) and not via_calc(v, d, raw)]
            nv = _norm(value)
            hit = next((u for u in units if nv and nv in _norm(u["text"])), None) if len(nv) >= 4 else None
            if bad:
                names = ", ".join(r for _v, _d, r in bad[:3])
                mm = next((m for m in (mismatch(name, v, d, raw, raw) for v, d, raw in bad) if m), "")
                row.update(status="MISMATCH" if mm else "NOT TRACED", where=mm or "figure %s inside the text is in no source" % names)
                flags.append(mm or "NOT TRACED: %s has %s inside its text" % (name, names))
                fixes.append("%s has %s inside its text: %s" % (name, names, mm.split(": ", 1)[1] if mm else FIX_HINT))
            elif sig:
                traced += len(sig)
                row.update(status="TEXT, FIGURES TRACED", where="%d figure(s) inside the words traced" % len(sig))
            elif hit:
                row.update(status="TEXT FOUND", where="%s, %s" % (hit["file"], hit["place"]))
            else:
                row.update(status="TEXT", where="words, not a figure")
        rows.append(row)
    text, grids = deliverable_text_and_grids(deliverable)
    left = sorted(set(m.group(0) for m in _PLACEHOLDER.finditer(text)))
    for ph in left:
        flags.append("PLACEHOLDER left: %s" % ph)
        fixes.append("%s is still in the file: fill_template again under a new name with a value for it" % ph)
    tf = check_totals(grids)
    flags += tf
    fixes += ["%s: fix the figures and fill again under a new name" % t for t in tf]
    return {"rows": rows, "flags": flags, "traced": traced, "figures": figures, "texts": texts, "notes": notes,
            "calcs": calc_rows, "units": len(units), "fixes": fixes}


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
    if review_stamp.tag_of(path.name) == "CHECKED":
        return "%s is already a CHECKED copy; nothing to do." % path.name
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
            sub_note = " The blind reviewer proved %d figure(s) from the sources%s." % (proofs, " (it saw part of them only)" if cut else "")
        except Exception as exc:  # noqa: BLE001
            res["flags"].append("SUB: the blind reviewer could not run (%s)" % type(exc).__name__)
    LAST_DETAIL.update(ok=True, deliverable=path.name, rows=res["rows"], flags=list(res["flags"]), traced=res["traced"],
                       figures=res["figures"], verdict="CHECKED" if not res["flags"] else "FAILED", stamp="", notes=res["notes"])
    rec.update(reviews=n_now, last_fixes=res["fixes"][:12], last_flags=res["flags"][:12])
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
            len(res["flags"]), path.name, tail, "\n".join(res["flags"][:10]), "\n- ".join(res["fixes"][:10] or res["flags"][:10]),
            table_text(res)))
    date = today or datetime.date.today().isoformat()
    stamp = review_stamp.checked_text(date, res["traced"])
    dst = out_root / review_stamp.tag_name(path.name, "CHECKED")
    if dst.exists():
        return "REVIEW PASSED (%d figures traced) but %s already exists; existing files are never overwritten.\n%s" % (
            res["traced"], dst.name, table_text(res))
    where = review_stamp.stamp_file(path, dst, stamp, detail="%s | draft: %s | sources: %s" % (
        stamp, path.name, ", ".join(sorted({u["file"] for u in (source_units(list(rec.get("reads") or []), roots)[0])}))[:300]))
    rec2 = dict(rec, status="CHECKED", checked_on=date, traced=res["traced"], draft=path.name, checked_file=dst.name)
    with open(record_path(dst), "x", encoding="utf-8") as f:
        json.dump(rec2, f, indent=1)
    rec.update(status="DRAFT (checked copy: %s)" % dst.name)
    _save_record(path, rec)
    LAST_DETAIL.update(stamp=stamp, checked_file=dst.name, where=where)
    return "REVIEW PASSED: %d figures traced, nothing left over, every sum re-added. Wrote %s (%s; stamp: %s).%s\n%s" % (
        res["traced"], dst.name, "the draft stays", where, sub_note, table_text(res))


def run(name: str, args: dict, *, roots=None, out_dir: Path | None = None, ask=None, today: str = "") -> str:
    LAST_DETAIL.clear()
    try:
        raw = _run_inner(name, args, roots=roots, out_dir=out_dir, ask=ask, today=today)
    except Exception as exc:  # noqa: BLE001
        raw = "review_deliverable stopped: %s" % exc
    return cap_tool_output(raw, MAX_RESULT_CHARS)
