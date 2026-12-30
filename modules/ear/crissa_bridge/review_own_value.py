"""b31 S107: A ROW'S OWN VALUE, ONE CITATION, A SHEET'S OWN FORMULAS. One switch, CRISSA_REVIEW_ROW_OWN_VALUE (0 | report | 1; ships report).

The fault (12-27, a wrong sheet stamped CHECKED on any brain): a T-12's NOTE cell read 'Actual T-12 NOI (lower than OM broker NOI $573,000)'. The
checker traced the broker's 573,000 to that note while the row's own value cell said 552,800. A note that QUOTES a figure is no value of its row.

(1) QUOTED, NOT OWN. A figure traced to a place of a TABLE (a spreadsheet cell, a csv line, a line of a PDF page laid out in columns) is looked at by
STRUCTURE only. The place is a NOTE when its cell is not a bare number (the number stands inside words); a place is an OWN VALUE when the cell is
a bare number. Where the traced place is a note and a bare-number cell of the SAME ROW holds a figure that is not the filled value, the figure is
named (reason quoted_not_own) with both places. Where the note is the only place and a bare-number cell of another row (or another paper's table)
states the figure under the label, the checker traces to that own cell (the citation is the own cell's). No word decides: not 'note', not 'NOI'.
(2) ONE CITATION. The footnote of a worked-out field names where each input is stated ('552,800 in t12.xlsx, T12!B15'), written by the fill with a
search that knows no label. Where a field of the sheet holds the same figure and the review traced it in ANOTHER PAPER than the one the note cites (and the cited
place does not fit that field's words), the two disagree (reason citation): the review's trace is the one it stands behind.
(3) RELATIONS FROM THE TEMPLATE'S OWN FORMULAS. A cell the template holds as a formula (B16 = B6-B14) is recomputed from the filled sheet's own cells
and compared with what the filled cell shows; a difference beyond rounding is named (reason relation). Only a formula the file itself holds is used;
no relation is invented here. Supported: + - * / ^ ( ), unary minus, a percent sign, cell and range references (also across sheets), SUM, AVERAGE,
MIN, MAX, ABS, ROUND. Any other formula is left alone. A cell the filled file still holds as a formula is recalculated by the reader itself and
cannot differ.

Modes: '0' off (every record and verdict as before); 'report' (default) the record names what would be held and nothing is held; '1' holds the file
as a DRAFT with the reason. CAN WRONGLY NAME: a sheet whose note column is meant as the row's value (a figure written only as words in the
value column); a row with several bare numbers where the filled figure is none of them on purpose. CAN MISS: a figure quoted in prose of a PDF
(no columns), a wrong-row figure that stands bare in its own cell (the rent of another row), a relation the template does not hold as a formula."""
from __future__ import annotations

import csv
import io
import os
import re
import zipfile

ENV = "CRISSA_REVIEW_ROW_OWN_VALUE"
_BARE = re.compile(r"^\s*[\(\-\u2212]?\s*[$\u20ac\u00a3]?\s*[\(\-\u2212]?\s*\d[\d,]*(?:\.\d+)?\s*(?:%|x|X|\))?\s*\*?\s*$")
_REF = re.compile(r"^([A-Za-z]+)(\d+)$")


def mode(env=None) -> str:
    """(CRISSA_REVIEW_ROW_OWN_VALUE, code default and shipped value 'report'.) '0' | 'report' | '1'."""
    e = os.environ if env is None else env
    v = str(e.get(ENV, "report")).strip().lower()
    if v in ("0", "false", "no", "off"):
        return "0"
    return "1" if v in ("1", "true", "yes", "on") else "report"


def _rc():
    from . import review_call
    return review_call


def is_bare(text) -> bool:
    """A cell that is a number and nothing else (a $, a comma, a %, an x, brackets and a star allowed)."""
    return bool(_BARE.match(str(text or "")))


def _quotes(text, v, d, raw) -> bool:
    """The cell holds the figure INSIDE words: letters stand before it ('lower than OM broker NOI $573,000'). A cell that opens with the figure and
    then names its unit ('91.67% Occupied', '24 Units (22 Occupied)') is that figure's own value cell, not a quote."""
    rc = _rc()
    text = str(text or "")
    hit = False
    for fv, fd, sraw, st, en in rc._numbers_pos(text):
        if rc._match(v, d, raw, fv, fd, sraw):
            if not re.search(r"[A-Za-z]", text[:st]):
                return False
            hit = True
    return hit


def _cell_place(place: str):
    """(sheet, col, row) of 'Sheet!C15', or None."""
    sh, _, ref = str(place).rpartition("!")
    m = _REF.match(ref)
    if not sh or not m:
        return None
    return sh, m.group(1).upper(), int(m.group(2))


def _is_xlsx_cell(u: dict) -> bool:
    return "!" in str(u.get("place", "")) and _cell_place(u.get("place", "")) is not None


class RowIndex:
    """The bare-number cells of every spreadsheet row of the units, found once."""

    def __init__(self, units):
        self.units = units
        self._rows: dict = {}
        for u in units:
            cp = _cell_place(u.get("place", "")) if "!" in str(u.get("place", "")) else None
            if not cp:
                continue
            sh, col, rn = cp
            self._rows.setdefault((u.get("file"), sh, rn), []).append((col, u))

    def own_cells(self, u: dict) -> list:
        """The units of u's row that are bare numbers (not u itself)."""
        cp = _cell_place(u.get("place", ""))
        if not cp:
            return []
        sh, col, rn = cp
        return [x for c, x in self._rows.get((u.get("file"), sh, rn), []) if c != col and is_bare(x.get("text"))]


def _line_cells(file: str, line: str) -> list:
    """The cells of a table line: a csv line by the csv reader, a line of a PDF page by tabs, bars or two spaces. One cell = no table."""
    if str(file).lower().endswith(".csv"):
        try:
            return [c for c in next(csv.reader(io.StringIO(line)), [])]
        except Exception:  # noqa: BLE001
            return [line]
    return [c for c in re.split(r"\t|\s{2,}|\s*\|\s*", line.strip()) if c != ""]


def _match_lines(u: dict, v, d, raw) -> list:
    """Every line of a unit's text that holds a figure matching the filled one."""
    rc = _rc()
    text = str(u.get("text") or "")
    out = []
    for fv, fd, sraw, st, en in rc._numbers_pos(text):
        if rc._match(v, d, raw, fv, fd, sraw):
            a = text.rfind("\n", 0, st) + 1
            b = text.find("\n", en)
            ln = text[a:b if b >= 0 else len(text)]
            if ln not in out:
                out.append(ln)
    return out


def _same_form(raw: str, cell_text: str) -> bool:
    """A row's own figure is comparable with the filled one when it has the same number form: both percents or neither, both multiples or
    neither, and not a year (a year column beside a note is no value)."""
    rc = _rc()
    c = str(cell_text).strip()
    if ("%" in str(raw)) != ("%" in c):
        return False
    if (str(raw).strip().lower().endswith("x")) != (c.lower().rstrip("*").endswith("x")):
        return False
    return not rc._year(re.sub(r"[^\d]", "", c))


def _differs(cells: list, v, d, raw) -> list:
    """The comparable bare-number cells of a row, [] when one of them IS the filled figure (then the row's own value agrees)."""
    rc = _rc()
    own = [c for c in cells if is_bare(c) and _same_form(raw, c)]
    if not own or any(any(rc._match(v, d, raw, fv, fd, sr) for fv, fd, sr in rc.numbers(c)) for c in own):
        return []
    return own


def _quote_only(u: dict, v, d, raw) -> bool:
    """The unit holds the figure ONLY inside words of a table cell (a note), nowhere as a plain value. Structure only: a spreadsheet cell
    that is not a bare number with letters before the figure; a table line (two or more columns) whose cell with the figure is such a
    cell. A unit with any plain occurrence (a bare cell, a cell that opens with the figure, prose with no columns) is not quote-only."""
    rc = _rc()
    if _is_xlsx_cell(u):
        if is_bare(u.get("text")) or not any(rc._match(v, d, raw, fv, fd, sr) for fv, fd, sr in rc.numbers(u.get("text") or "")):
            return False
        return _quotes(u.get("text"), v, d, raw)
    if not str(u.get("place", "")).startswith(("line ", "page ")):
        return False
    lines = _match_lines(u, v, d, raw)
    if not lines:
        return False
    for ln in lines:
        cells = _line_cells(u.get("file", ""), ln)
        if len(cells) < 2 or not any(is_bare(c) for c in cells):
            return False                                        # no value column beside the words: a plain statement
        holding = [c for c in cells if any(rc._match(v, d, raw, fv, fd, sr) for fv, fd, sr in rc.numbers(c))]
        if any(is_bare(c) or not _quotes(c, v, d, raw) for c in holding):
            return False
    return True


def _note_row_own(u: dict, v, d, raw, index: RowIndex) -> list:
    """The comparable own figures of the row(s) a quote-only unit sits in, [] when the row has none or one of them agrees."""
    if _is_xlsx_cell(u):
        return _differs([x["text"] for x in index.own_cells(u)], v, d, raw)
    out = []
    for ln in _match_lines(u, v, d, raw):
        diff = _differs(_line_cells(u.get("file", ""), ln), v, d, raw)
        if not diff:
            return []
        out += diff
    return out


def judge(u: dict, v, d, raw, name: str, units: list, index: RowIndex) -> dict | None:
    """What to say about the unit u that traced the figure; the whole look is taken first, so the answer does not depend on the order of the
    papers or the cells. None = nothing to say. {'kind': 'own_instead', 'unit'}: u only quotes the figure and another place states it plainly
    under the label (that place is the trace). {'kind': 'quoted_not_own', ...}: every place that has the figure only quotes it, and each
    quoting row holds another comparable figure of its own."""
    rc = _rc()
    if not _quote_only(u, v, d, raw):
        return None
    good = [x for x in units if not _quote_only(x, v, d, raw)]
    alt = rc.find_number(v, d, good, raw, non_ocr_only=True, label=name) if good else None
    if alt:
        return {"kind": "own_instead", "unit": alt}
    notes = sorted((x for x in units if _quote_only(x, v, d, raw)), key=lambda x: (str(x.get("file")), str(x.get("place"))))
    if any(not _note_row_own(x, v, d, raw, index) for x in notes):
        return None                                             # a quoting place with no figure of its own against it: the quote is all there is
    x = u if _note_row_own(u, v, d, raw, index) else notes[0]
    own = _note_row_own(x, v, d, raw, index)
    if _is_xlsx_cell(x):
        first = next(c for c in index.own_cells(x) if str(c["text"]).strip() == str(own[0]).strip())
        row_place = "%s, %s" % (first["file"], first["place"])
    else:
        row_place = "%s, %s (the same line)" % (x["file"], x["place"])
    return {"kind": "quoted_not_own", "note_place": "%s, %s" % (x["file"], x["place"]),
            "note_text": " ".join(str(x.get("text") or "").split())[:80] if _is_xlsx_cell(x) else "",
            "row_value": _shown(own[0]), "row_place": row_place}


def _shown(text) -> str:
    """A bare whole number as people read it: 552800 -> 552,800 (anything else as the cell shows it)."""
    t = str(text).strip()
    return "{:,}".format(int(t)) if re.fullmatch(r"\d{4,}", t) else t


def quoted_words(name: str, value: str, j: dict) -> str:
    return ("QUOTED, NOT OWN: %s = %s is only quoted inside a note at %s; that row's own figure is %s at %s"
            % (name, value, j["note_place"], j["row_value"], j["row_place"]))


def quoted_fix(name: str, value: str, j: dict) -> str:
    """The fix line states facts and asks; it never names which figure to keep."""
    return ("%s = %s: the cell %s quotes %s%s; the row's own cell %s holds %s; say from the paper which figure states %s"
            % (name, value, j["note_place"], value, (" in the words '%s'" % j["note_text"]) if j.get("note_text") else "",
               j["row_place"], j["row_value"], name))


# ------------------------------------------------------------------ (2) one citation
_IN = re.compile(r"(\S+) in ")


def footnote_inputs(note: str, files) -> list:
    """[(raw figure, 'file, place')] of a worked-out footnote's 'Inputs: 552,800 in t12.xlsx, T12!B15; ...' part, by the files the job read."""
    out = []
    tail = str(note or "").split("Inputs:", 1)[-1] if "Inputs:" in str(note or "") else ""
    for part in tail.split(";"):
        part = part.strip().rstrip(".")
        m = _IN.match(part)
        if not m:
            continue
        rest = part[m.end():]
        for fn in files:
            if rest.startswith(fn + ", "):
                out.append((m.group(1), "%s, %s" % (fn, rest[len(fn) + 2:].strip())))
                break
    return out


def _cited_fits(cited: str, name: str, v, d, raw, units) -> bool:
    """The cited place states the figure under the words of the field that the review traced it for (the same label rule the trace uses)."""
    rc = _rc()
    for u in units or []:
        if "%s, %s" % (u.get("file"), u.get("place")) == cited:
            return bool(rc.find_number(v, d, [u], raw, label=name))
    return False


def citation_differs(fields: list, rows: list, files, units=None) -> list:
    """Where the footnote of a worked-out field cites an input to another place than the review's own trace of a field that holds that figure."""
    rc = _rc()
    by_name = {str(r.get("field")): r for r in rows}
    traced = []
    for f in fields:
        r = by_name.get(str(f.get("name"))) or {}
        if r.get("status") == "TRACED" and r.get("where") and "calculation" not in r["where"] and _fig(r.get("value")):
            traced.append((f, r))
    out = []
    for f in fields:
        for raw, cited in footnote_inputs(f.get("footnote", ""), files):
            nums = rc.numbers(raw)
            if not nums:
                continue
            v, d, rw = nums[0]
            for g, r in traced:
                nv = rc.numbers(r["value"])
                if nv and rc._match(v, d, rw, nv[0][0], nv[0][1], nv[0][2]) and r["where"].split(", ")[0] != cited.split(", ")[0] and not _cited_fits(
                        cited, str(g.get("name")), v, d, rw, units):
                    out.append({"field": str(f.get("name")), "input": raw, "cited": cited, "traced_field": str(g.get("name")), "traced": r["where"]})
                    break
    return out


def _fig(value) -> bool:
    return _rc()._is_figure(str(value or ""))


def correction_pairs(cites: list) -> list:
    """[(old words, new words)] that put the review's own trace in a footnote: '864,000 in om.pdf, page 2' -> '864,000 in t12.xlsx, T12!B2'."""
    out = []
    for c in cites:
        pair = ("%s in %s" % (c["input"], c["cited"]), "%s in %s" % (c["input"], c["traced"]))
        if pair not in out:
            out.append(pair)
    return out


def rewrite_file(path, pairs: list) -> int:
    """Our own stamped copy: each old footnote words replaced by the new ones, in the text parts of an office file (a zip) or in a text file.
    Returns how many places were changed; 0 when the words are not found (a file that split them across runs is left as it is)."""
    from html import escape
    from pathlib import Path
    pth = Path(path)
    n = 0
    try:
        data = pth.read_bytes()
        if data[:2] == b"PK":
            import io
            src = zipfile.ZipFile(io.BytesIO(data))
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as out:
                for info in src.infolist():
                    blob = src.read(info.filename)
                    if info.filename.lower().endswith((".xml", ".rels")) and b"<" in blob[:200]:
                        txt = blob.decode("utf-8", "replace")
                        for old, new in pairs:
                            for o, w in ((escape(old, quote=False), escape(new, quote=False)), (old, new)):
                                if o in txt:
                                    n += txt.count(o)
                                    txt = txt.replace(o, w)
                                    break
                        blob = txt.encode("utf-8")
                    out.writestr(info, blob)
            if n:
                pth.write_bytes(buf.getvalue())
        else:
            txt = data.decode("utf-8")
            for old, new in pairs:
                n += txt.count(old)
                txt = txt.replace(old, new)
            if n:
                pth.write_text(txt, encoding="utf-8")
    except Exception:  # noqa: BLE001 - a copy that cannot be corrected keeps its words; the record still names the difference
        return 0
    return n


# ------------------------------------------------------------------ (3) the sheet's own formulas
_S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def formulas_of(path) -> dict:
    """{(sheet, 'B16'): formula text} of the cells an xlsx holds as formulas (shared formulas without their own text are left out)."""
    rc = _rc()
    import xml.etree.ElementTree as ET
    out: dict = {}
    try:
        with zipfile.ZipFile(path, "r") as zf:
            for sname, member in rc._xlsx_sheet_entries(zf):
                root = ET.fromstring(rc._read_zip_member(zf, member))
                for c in root.iter(_S + "c"):
                    f = c.find(_S + "f")
                    if f is not None and (f.text or "").strip():
                        out[(sname, c.attrib.get("r", "").upper())] = f.text.strip()
    except Exception:  # noqa: BLE001 - a file that cannot be read has no relations to check
        return {}
    return out


def _num(text):
    s = str(text or "").strip().rstrip("*").strip()
    if not s:
        return None
    pct = s.endswith("%")
    s = s.rstrip("%").replace("$", "").replace(",", "").replace("x", "").strip()
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    try:
        x = float(s)
    except ValueError:
        return None
    x = -x if neg else x
    return x / 100.0 if pct else x


_TOK = re.compile(r"\s*(?:(\d+\.?\d*(?:[eE][+-]?\d+)?)|((?:'[^']+'|[A-Za-z_][\w\.]*)!)?(\$?[A-Za-z]{1,3}\$?\d+(?::\$?[A-Za-z]{1,3}\$?\d+)?)|([A-Za-z]+)(?=\()|(.))")


class _Skip(Exception):
    pass


def _col_no(c):
    n = 0
    for ch in c.upper():
        n = n * 26 + ord(ch) - 64
    return n


def _col_name(n):
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def evaluate(formula: str, sheet: str, cell_value) -> float | None:
    """The value of a simple formula from cell_value(sheet, 'B6') -> number | None (None = blank or not a number). None when anything is unsupported."""
    toks = []
    pos = 0
    f = formula.lstrip("=")
    while pos < len(f):
        m = _TOK.match(f, pos)
        if not m or m.end() == pos:
            if f[pos:].strip() == "":
                break
            return None
        pos = m.end()
        if m.group(1):
            toks.append(("n", float(m.group(1))))
        elif m.group(3):
            toks.append(("r", (m.group(2) or "", m.group(3))))
        elif m.group(4):
            toks.append(("f", m.group(4).upper()))
        elif m.group(5) and m.group(5).strip():
            toks.append(("o", m.group(5)))
    i = [0]

    def peek():
        return toks[i[0]] if i[0] < len(toks) else (None, None)

    def take():
        t = peek()
        i[0] += 1
        return t

    def ref_cells(prefix, ref):
        sh = prefix[:-1].strip("'") if prefix else sheet
        parts = ref.replace("$", "").split(":")
        a = _REF.match(parts[0])
        b = _REF.match(parts[-1])
        if not a or not b:
            raise _Skip()
        c1, c2 = sorted((_col_no(a.group(1)), _col_no(b.group(1))))
        r1, r2 = sorted((int(a.group(2)), int(b.group(2))))
        if (c2 - c1 + 1) * (r2 - r1 + 1) > 5000:
            raise _Skip()
        return [(sh, "%s%d" % (_col_name(c), r)) for c in range(c1, c2 + 1) for r in range(r1, r2 + 1)], len(parts) == 2

    def atom():
        k, v = take()
        if k == "n":
            x = v
        elif k == "r":
            cells, is_range = ref_cells(*v)
            if is_range:
                raise _Skip()                              # a bare range outside a function
            x = cell_value(*cells[0])
            if x is None:
                raise _Skip()
        elif k == "f":
            if take() != ("o", "("):
                raise _Skip()
            args = []
            if peek() == ("o", ")"):
                take()
            else:
                while True:
                    k2, v2 = peek()
                    if k2 == "r" and (i[0] + 1 >= len(toks) or toks[i[0] + 1][1] in (",", ")")) and ":" in v2[1]:
                        take()
                        cells, _r = ref_cells(*v2)
                        args.append([cell_value(*c) for c in cells])
                    else:
                        args.append(expr())
                    t = take()
                    if t == ("o", ")"):
                        break
                    if t != ("o", ","):
                        raise _Skip()
            flat = [y for a in args for y in (a if isinstance(a, list) else [a])]
            nums = [y for y in flat if y is not None]
            if v == "SUM":
                x = sum(nums)
            elif v == "AVERAGE" and nums:
                x = sum(nums) / len(nums)
            elif v == "MIN" and nums:
                x = min(nums)
            elif v == "MAX" and nums:
                x = max(nums)
            elif v == "ABS" and len(args) == 1 and not isinstance(args[0], list):
                x = abs(args[0])
            elif v == "ROUND" and len(args) == 2 and not isinstance(args[0], list):
                x = round(args[0], int(args[1]))
            else:
                raise _Skip()
        elif (k, v) == ("o", "("):
            x = expr()
            if take() != ("o", ")"):
                raise _Skip()
        elif (k, v) == ("o", "-"):
            x = -power()
        elif (k, v) == ("o", "+"):
            x = power()
        else:
            raise _Skip()
        while peek() == ("o", "%"):
            take()
            x /= 100.0
        return x

    def power():
        x = atom()
        while peek() == ("o", "^"):
            take()
            x = x ** atom()
        return x

    def term():
        x = power()
        while peek() in (("o", "*"), ("o", "/")):
            op = take()[1]
            y = power()
            if op == "/":
                if y == 0:
                    raise _Skip()
                x /= y
            else:
                x *= y
        return x

    def expr():
        x = term()
        while peek() in (("o", "+"), ("o", "-")):
            op = take()[1]
            y = term()
            x = x + y if op == "+" else x - y
        return x

    try:
        x = expr()
        if i[0] != len(toks):
            return None
        return float(x)
    except (_Skip, ZeroDivisionError, OverflowError, ValueError, RecursionError):
        return None


def _tol(x: float) -> float:
    ax = abs(x)
    if ax >= 1000:
        return max(0.5, 1e-4 * ax)
    if ax >= 1:
        return 0.01 + 1e-3 * ax
    return 0.005


def relations(template_path, deliverable_path, typed=None) -> list:
    """[{cell, name, formula, expected, shown}] where a formula the template (or the filled file) holds, recomputed from the filled file's own cells,
    is not what the filled cell shows. The filled cell must be a plain value (a cell the file still holds as a formula is recalculated by the reader)."""
    rc = _rc()
    from pathlib import Path
    try:
        tf = formulas_of(template_path) if template_path else {}
        df = formulas_of(deliverable_path)
        cells = {k: v for k, v in rc._xlsx_cells(Path(deliverable_path))}
    except Exception:  # noqa: BLE001
        return []
    if not tf and not df:
        return []
    names = {str(t.get("cell")): str(t.get("name")) for t in (typed or []) if isinstance(t, dict)}

    def cell_value(sh, ref):
        return _num(cells.get("%s!%s" % (sh, ref)))

    out = []
    for (sh, ref), formula in sorted({**tf}.items()):
        if (sh, ref) in df:
            continue                                         # still a formula in the filled file: the reader recalculates it
        shown = _num(cells.get("%s!%s" % (sh, ref)))
        if shown is None:
            continue
        exp = evaluate(formula, sh, cell_value)
        if exp is None or abs(exp - shown) <= _tol(exp):
            continue
        out.append({"cell": "%s!%s" % (sh, ref), "name": names.get("%s!%s" % (sh, ref), ""), "formula": formula, "expected": exp, "shown": shown})
    return out


def relation_words(r: dict) -> str:
    name = r.get("name") or r["cell"]
    return "RELATION: %s shows %s, but the sheet's own formula %s gives %s from the filled cells" % (
        name, _fmt(r["shown"]), r["formula"], _fmt(r["expected"]))


def _fmt(x: float) -> str:
    return ("{:,.0f}".format(x) if abs(x - round(x)) < 1e-9 else "{:,.4f}".format(x).rstrip("0").rstrip("."))
