"""Fresh totals for read_document on an .xlsx (build 29, CRISSA_DOC_FRESH_TOTALS; default on, 0 = today's reader).

THE FAULT: an .xlsx stores, for each formula cell, the value the LAST PROGRAM WITH A CALCULATION ENGINE worked out (the <v> under the
<f>). A script that edits one rent with zipfile or a library that only writes cells leaves every total as it was, so a reader that
trusts the stored value reports yesterday's totals (two-run proof 12-13: 1 of 2 right with stale totals, 4 of 4 with an office-saved file).

HOW THE TRADE DOES IT (looked up): openpyxl's data_only=True returns the stored value and None when there is none; it never
calculates (its docs say so). Excel and LibreOffice decide by their own load setting: Excel recalculates on open when the workbook's
calcPr says fullCalcOnLoad="1" (or the file came from an older calc engine); LibreOffice's 'Recalculation on File Load' for Excel 2007+
files defaults to 'Never recalculate' except for files NOT written by Excel / LibreOffice, and a headless convert honours the same
setting, which a profile can set to 'Always' (Calc/Formula/Load OOXMLRecalcMode = 0). calcChain.xml is only an order hint, never proof.

WHAT THIS DOES (read-only: the source file is only opened for reading; nothing is written beside it):
  1. Re-evaluates every formula it can PROVE it handles (numbers, cell and range references, other sheets, + - * / ^ unary minus %,
     SUM AVERAGE MIN MAX COUNT ABS ROUND) from the cells' current inputs.
  2. A formula cell with NO stored value, or a stored value that disagrees with its formula, is CERTAIN to be stale. A stored value
     that agrees is fine. A formula it cannot evaluate, with everything else agreeing, is UNKNOWN and left as saved (no sign of doubt).
  3. When staleness is certain: the values come from LibreOffice headless if some formula could not be proven (its own scratch
     profile and temp folder, a COPY is converted, never a window), else from the evaluation. A cell that could not be recalculated is
     named, with its saved value marked as possibly out of date. The tool says so in plain words at the top of the sheet text.
Standard library only. Never raises out of `fresh_values`: any failure means 'no override', and a sentence says why.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

SWITCH_ENV = "CRISSA_DOC_FRESH_TOTALS"
LO_ENV = "CRISSA_DOC_RECALC_LIBREOFFICE"
_S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_REF = re.compile(r"^([A-Za-z]+)(\d+)$")
LO_TIMEOUT_S = 90
MAX_CHANGES_SHOWN = 8
MAX_FORMULA_CELLS = 20000


def _off(v) -> bool:
    return str(v if v is not None else "").strip().lower() in ("0", "off", "false", "no")


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return not _off(e.get(SWITCH_ENV, "1"))


def lo_on(env=None) -> bool:
    e = os.environ if env is None else env
    return not _off(e.get(LO_ENV, "1"))


class Unsupported(Exception):
    """A formula this module cannot prove it handles (the reason is the message)."""


class Cell:
    __slots__ = ("kind", "value", "formula", "cached")

    def __init__(self, kind, value, formula, cached):
        self.kind, self.value, self.formula, self.cached = kind, value, formula, cached   # kind: n | s | b | e | z (blank)


# ---- reading every sheet's cells (values, formulas, whether a stored value exists) ------------------------------------------

def _col(letters: str) -> int:
    i = 0
    for ch in letters.upper():
        i = i * 26 + (ord(ch) - 64)
    return i


def parse_cells(zf: zipfile.ZipFile, member: str, shared: list, read_member) -> dict:
    root = ET.fromstring(read_member(zf, member))
    sd = root.find(f"./{_S}sheetData")
    out: dict = {}
    if sd is None:
        return out
    for c in sd.iter(f"{_S}c"):
        ref = (c.attrib.get("r") or "").upper().replace("$", "")
        if not _REF.match(ref):
            continue
        t = c.attrib.get("t", "")
        v = c.find(f"{_S}v")
        f = c.find(f"{_S}f")
        ftext = None
        if f is not None:
            ftext = (f.text or "").strip()
            if not ftext or f.attrib.get("t") in ("shared", "array", "dataTable"):
                ftext = "\0unsupported:" + (f.attrib.get("t") or "empty") + " formula"
        cached = v is not None and v.text is not None and v.text != ""
        if t == "s":
            idx = int(v.text) if cached and v.text.lstrip("-").isdigit() else -1
            val = shared[idx] if 0 <= idx < len(shared) else (v.text if cached else "")
            kind = "s"
        elif t == "inlineStr":
            val, kind, cached = "".join(x.text or "" for x in c.iter(f"{_S}t")), "s", True
        elif t == "b":
            val, kind = (v.text == "1") if cached else False, "b"
        elif t == "e":
            val, kind = (v.text or "") if cached else "", "e"
        elif t == "str":
            val, kind = (v.text or "") if cached else "", "s"
        else:
            kind = "n"
            val = 0.0
            if cached:
                try:
                    val = float(v.text)
                except ValueError:
                    kind, val = "s", v.text
        if ftext is None and not cached:
            continue
        out[ref] = Cell(kind, val, ftext, cached)
    return out


# ---- the evaluator ------------------------------------------------------------------------------------------------------------

_TOK = re.compile(r"""\s*(?:
    (?P<num>\d+\.?\d*(?:[eE][+-]?\d+)?|\.\d+)
  | (?P<str>"(?:[^"]|"")*")
  | (?P<ref>(?:(?:'(?:[^']|'')+'|[A-Za-z_][A-Za-z0-9_.]*)!)?\$?[A-Za-z]{1,3}\$?\d+(?::\$?[A-Za-z]{1,3}\$?\d+)?)(?![A-Za-z0-9_(])
  | (?P<fn>[A-Za-z_][A-Za-z0-9_.]*)\(
  | (?P<op>[-+*/^(),%&=<>])
)""", re.X)


def _tokens(s: str) -> list:
    out, i = [], 0
    s = s.strip()
    if s.startswith("="):
        s = s[1:]
    while i < len(s):
        m = _TOK.match(s, i)
        if not m or m.end() == i:
            raise Unsupported("cannot read %r" % s[i:i + 12].strip())
        i = m.end()
        out.append((m.lastgroup, m.group(m.lastgroup)))
    return out


def _num(x, what=""):
    if isinstance(x, bool):
        return 1.0 if x else 0.0
    if isinstance(x, (int, float)):
        return float(x)
    raise Unsupported("text where a number is needed")


def _flat(args):
    for a in args:
        if isinstance(a, list):
            for x in a:
                yield x, True
        else:
            yield a, False


def _nums(args, need_one=True):
    got = []
    for x, in_range in _flat(args):
        if isinstance(x, bool) or x is None:
            if not in_range:
                got.append(_num(x or 0))
            continue
        if isinstance(x, (int, float)):
            got.append(float(x))
        elif not in_range:
            raise Unsupported("text argument")
    return got


def _round(args):
    if len(args) != 2 or isinstance(args[0], list) or isinstance(args[1], list):
        raise Unsupported("ROUND arguments")
    import decimal
    x, d = decimal.Decimal(repr(_num(args[0]))), int(_num(args[1]))
    return float(x.quantize(decimal.Decimal(1).scaleb(-d), rounding=decimal.ROUND_HALF_UP))   # a spreadsheet rounds half away from zero


_FUNCS = {
    "SUM": lambda a: sum(_nums(a)),
    "MIN": lambda a: (min(_nums(a)) if _nums(a) else 0.0),
    "MAX": lambda a: (max(_nums(a)) if _nums(a) else 0.0),
    "COUNT": lambda a: float(len([1 for x, _r in _flat(a) if isinstance(x, (int, float)) and not isinstance(x, bool)])),
    "AVERAGE": lambda a: (sum(_nums(a)) / len(_nums(a)) if _nums(a) else _raise("division by zero")),
    "ABS": lambda a: abs(_num(a[0])) if len(a) == 1 and not isinstance(a[0], list) else _raise("ABS arguments"),
    "ROUND": _round,
}


def _raise(msg):
    raise Unsupported(msg)


def _split_ref(tok: str, here: str):
    sheet = here
    if "!" in tok:
        sh, tok = tok.rsplit("!", 1)
        sheet = sh[1:-1].replace("''", "'") if sh.startswith("'") else sh
    return sheet, tok.replace("$", "").upper()


class Evaluator:
    """cells: {sheet: {ref: Cell}}. value(sheet, ref) = the fresh value of the cell (formula cells evaluated from their inputs)."""

    def __init__(self, cells: dict):
        self.cells = cells
        self.names = {k.lower(): k for k in cells}
        self.memo: dict = {}
        self.busy: set = set()

    def value(self, sheet: str, ref: str):
        key = (sheet, ref)
        if key in self.memo:
            r = self.memo[key]
            if isinstance(r, Unsupported):
                raise r
            return r
        c = self.cells.get(sheet, {}).get(ref)
        if c is None:
            return None
        if c.formula is None:
            return c.value if c.kind != "z" else None
        if key in self.busy:
            raise Unsupported("circular reference")
        if c.formula.startswith("\0unsupported:"):
            err = Unsupported(c.formula.split(":", 1)[1])
            self.memo[key] = err
            raise err
        self.busy.add(key)
        try:
            toks = _tokens(c.formula)
            p = _Parser(self, toks, sheet)
            val = p.run()
            self.memo[key] = val
            return val
        except Unsupported as e:
            self.memo[key] = e
            raise
        finally:
            self.busy.discard(key)

    def rng(self, sheet: str, a: str, b: str):
        ma, mb = _REF.match(a), _REF.match(b)
        c1, c2 = sorted((_col(ma.group(1)), _col(mb.group(1))))
        r1, r2 = sorted((int(ma.group(2)), int(mb.group(2))))
        if (c2 - c1 + 1) * (r2 - r1 + 1) > 50000:
            raise Unsupported("range too large")
        sh = self.names.get(sheet.lower())
        if sh is None:
            raise Unsupported("unknown sheet %s" % sheet)
        out = []
        for r in range(r1, r2 + 1):
            for c in range(c1, c2 + 1):
                out.append(self.value(sh, _letters(c) + str(r)))
        return out


def _letters(n: int) -> str:
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


class _Parser:
    def __init__(self, ev: Evaluator, toks: list, sheet: str):
        self.ev, self.t, self.i, self.sheet = ev, toks, 0, sheet

    def run(self):
        v = self.expr()
        if self.i != len(self.t):
            raise Unsupported("unread rest of formula")
        if isinstance(v, list):
            raise Unsupported("a range as a result")
        return v

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else (None, None)

    def eat(self, op):
        if self.peek() == ("op", op):
            self.i += 1
            return True
        return False

    def expr(self):
        v = self.term()
        while True:
            if self.eat("+"):
                v = _num(self.sc(v)) + _num(self.sc(self.term()))
            elif self.eat("-"):
                v = _num(self.sc(v)) - _num(self.sc(self.term()))
            else:
                k, tx = self.peek()
                if k == "op" and tx in "&=<>":
                    raise Unsupported("operator " + tx)
                return v

    def term(self):
        v = self.power()
        while True:
            if self.eat("*"):
                v = _num(self.sc(v)) * _num(self.sc(self.power()))
            elif self.eat("/"):
                d = _num(self.sc(self.power()))
                if d == 0:
                    raise Unsupported("division by zero")
                v = _num(self.sc(v)) / d
            else:
                return v

    def power(self):
        v = self.unary()
        while self.eat("^"):
            v = _num(self.sc(v)) ** _num(self.sc(self.unary()))
        return v

    def unary(self):
        if self.eat("-"):
            return -_num(self.sc(self.unary()))
        if self.eat("+"):
            return _num(self.sc(self.unary()))
        v = self.primary()
        while self.eat("%"):
            v = _num(self.sc(v)) / 100.0
        return v

    def sc(self, v):
        if isinstance(v, list):
            raise Unsupported("a range where one value is needed")
        return 0.0 if v is None else v

    def primary(self):
        k, tx = self.peek()
        if k == "num":
            self.i += 1
            return float(tx)
        if k == "str":
            raise Unsupported("text in a formula")
        if k == "ref":
            self.i += 1
            if ":" in tx:
                head, b = tx.rsplit(":", 1)
                sheet, a = _split_ref(head, self.sheet)
                return self.ev.rng(sheet, a, b.replace("$", "").upper())
            sheet, ref = _split_ref(tx, self.sheet)
            sh = self.ev.names.get(sheet.lower())
            if sh is None:
                raise Unsupported("unknown sheet %s" % sheet)
            return self.ev.value(sh, ref)
        if k == "fn":
            self.i += 1
            name = tx.upper()
            if name not in _FUNCS:
                raise Unsupported("function " + name)
            args = []
            if not self.eat(")"):
                while True:
                    args.append(self.expr())
                    if self.eat(","):
                        continue
                    if self.eat(")"):
                        break
                    raise Unsupported("bad argument list")
            return _FUNCS[name](args)
        if self.eat("("):
            v = self.expr()
            if not self.eat(")"):
                raise Unsupported("missing )")
            return v
        raise Unsupported("cannot read the formula")


# ---- LibreOffice (a COPY, its own scratch profile, headless) -----------------------------------------------------------------

def _item(path: str, name: str, value: str) -> str:
    return '<item oor:path="%s"><prop oor:name="%s" oor:op="fuse"><value>%s</value></prop></item>\n' % (path, name, value)


# Every key below was looked up in this box's own schema (/usr/lib/libreoffice/share/registry/main.xcd) for its package, path and type:
# Calc Formula/Load/OOXMLRecalcMode int (0 = always recalculate); Calc Content/Update/Link int (2 = never update links on load);
# Common Security/Scripting/MacroSecurityLevel int (3 = very high: only signed macros from trusted places, and none are trusted);
# DisableMacrosExecution boolean; BlockUntrustedRefererLinks boolean. Belt and braces: the file is also refused BEFORE this (scan_outside).
_XCU = ('<?xml version="1.0" encoding="UTF-8"?>\n<oor:items xmlns:oor="http://openoffice.org/2001/registry" '
        'xmlns:xs="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">\n'
        + _item("/org.openoffice.Office.Calc/Formula/Load", "OOXMLRecalcMode", "0")
        + _item("/org.openoffice.Office.Calc/Content/Update", "Link", "2")
        + _item("/org.openoffice.Office.Common/Security/Scripting", "MacroSecurityLevel", "3")
        + _item("/org.openoffice.Office.Common/Security/Scripting", "DisableMacrosExecution", "true")
        + _item("/org.openoffice.Office.Common/Security/Scripting", "BlockUntrustedRefererLinks", "true")
        + '</oor:items>\n')
_LO_CACHE: dict = {}


_BAD_MEMBER = re.compile(r"(^|/)(externalLinks/|connections\.xml$|queryTables/|vbaProject\.bin$|embeddings/|activeX/|macrosheets/|"
                         r"dialogsheets/|ctrlProps/|customUI/|vbaData\.xml$)", re.I)
_BAD_FUNC = re.compile(r"\b(WEBSERVICE|FILTERXML|DDE|RTD|CALL|REGISTER(?:\.ID)?|SQL\.REQUEST|EXEC|IMPORTDATA|IMAGE)\s*\(", re.I)
_BAD_REF = re.compile(r"://|\[\d+\]|\\\\|'[^']*[/\\][^']*\[[^\]]+\][^']*'!|^\s*=?\s*\[", re.I)
_FORMULA_XML = re.compile(rb"<(?:f|formula|formula1|formula2|definedName)\b[^>]*>([^<]*)<", re.I)
_EXT_REL = re.compile(rb"<Relationship\b[^>]*>", re.I)


def scan_outside(zf: zipfile.ZipFile, read_member) -> list:
    """Why this file could make a program call out or run code on load or recalculation (plain words); [] = nothing found.
    A refusal, not a sentence: a file with any of these is never handed to LibreOffice (which does not pass through the egress gate)."""
    why: list = []
    try:
        for n in zf.namelist():
            if _BAD_MEMBER.search(n):
                why.append("it carries %s" % n)
            if n.endswith(".rels"):
                for m in _EXT_REL.findall(read_member(zf, n)):
                    if b'TargetMode="External"' in m and not re.search(rb'Type="[^"]*/hyperlink"', m):
                        why.append("%s has an external link that is not a plain hyperlink" % n)
                        break
            if n.endswith(".xml") and (n.startswith("xl/worksheets/") or n == "xl/workbook.xml"):
                for m in _FORMULA_XML.findall(read_member(zf, n)):
                    t = m.decode("utf-8", "replace")
                    f = _BAD_FUNC.search(t)
                    if f:
                        why.append("a formula uses %s()" % f.group(1).upper())
                    elif _BAD_REF.search(t):
                        why.append("a formula points outside the workbook")
        ct = read_member(zf, "[Content_Types].xml") if "[Content_Types].xml" in zf.namelist() else b""
        if b"macroEnabled" in ct or b"vbaProject" in ct:
            why.append("it is a macro workbook")
    except Exception as ex:  # noqa: BLE001 - what cannot be scanned is not trusted
        why.append("it could not be scanned (%s)" % type(ex).__name__)
    seen, out = set(), []
    for w in why:
        if w not in seen:
            seen.add(w)
            out.append(w)
    return out[:6]


_NETNS: dict = {}


def no_network_prefix() -> list | None:
    """An argv prefix that gives a program NO network (bwrap --unshare-net), proven once by running it here; None where it does
    not work (so nothing half-working is ever used)."""
    if "p" in _NETNS:
        return _NETNS["p"]
    pre = None
    exe = shutil.which("bwrap")
    if exe:
        cand = [exe, "--unshare-net", "--die-with-parent", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc"]
        try:
            if subprocess.run(cand + ["true"], capture_output=True, timeout=15).returncode == 0:
                pre = cand
        except Exception:  # noqa: BLE001
            pre = None
    _NETNS["p"] = pre
    return pre


def office_mode(env=None) -> bool:
    """The Privacy row is on and the mode is Office (or cannot be read: fail closed). Home / switch off = False."""
    try:
        from . import privacy_calls
        if not privacy_calls.on(env):
            return False
        m = privacy_calls._mod()
        if m is None:
            return True
        return str(m.mode(privacy_calls.HOME)).strip().lower() != "home"
    except Exception:  # noqa: BLE001
        return True


def soffice_path():
    return shutil.which("soffice") or shutil.which("libreoffice")


def libreoffice_values(path: Path, read_member, shared_reader, entries_reader) -> tuple[dict | None, str]:
    """({sheet: {ref: Cell}} of a LibreOffice-recalculated COPY, '') or (None, reason). The source is only copied from."""
    exe = soffice_path()
    if not exe:
        return None, "LibreOffice is not installed here"
    try:
        st = path.stat()
        key = (str(path), st.st_mtime_ns, st.st_size)
        if key in _LO_CACHE:
            return _LO_CACHE[key]
        with tempfile.TemporaryDirectory(prefix="crissa-recalc-") as td:
            t = Path(td)
            (t / "in").mkdir()
            (t / "out").mkdir()
            prof = t / "lo-profile" / "user"
            prof.mkdir(parents=True)
            (prof / "registrymodifications.xcu").write_text(_XCU, encoding="utf-8")
            src = t / "in" / "book.xlsx"
            shutil.copyfile(path, src)
            env = {"PATH": os.environ.get("PATH", ""), "HOME": str(t), "LANG": "C.UTF-8"}
            pre = no_network_prefix() or []
            if pre:
                pre = pre + ["--tmpfs", "/tmp", "--bind", str(t), str(t)]     # LibreOffice wants a writable /tmp for its pipe
            r = subprocess.run(pre + [exe, "-env:UserInstallation=file://" + str(t / "lo-profile"), "--headless", "--norestore",
                                "--nolockcheck", "--convert-to", "xlsx:Calc MS Excel 2007 XML", "--outdir", str(t / "out"), str(src)],
                               capture_output=True, text=True, timeout=LO_TIMEOUT_S, env=env, cwd=str(t))
            out = t / "out" / "book.xlsx"
            if r.returncode != 0 or not out.is_file() or out.stat().st_size > 64 * 1024 * 1024:
                res = (None, "LibreOffice could not open the file")
            else:
                with zipfile.ZipFile(out) as zf:
                    ents = entries_reader(zf)
                    sh = shared_reader(zf)
                    res = ({n: parse_cells(zf, m, sh, read_member) for n, m in ents}, "")
        if len(_LO_CACHE) > 8:
            _LO_CACHE.clear()
        _LO_CACHE[key] = res
        return res
    except Exception as ex:  # noqa: BLE001
        return None, "LibreOffice failed (%s)" % type(ex).__name__


# ---- the one call local_docs makes ----------------------------------------------------------------------------------------------

def fmt(x) -> str:
    if isinstance(x, bool):
        return "TRUE" if x else "FALSE"
    if isinstance(x, (int, float)):
        if abs(x - round(x)) < 1e-9 and abs(x) < 1e15:
            return str(int(round(x)))
        return ("%.10g" % x)
    return str(x)


def _same(a, b) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool) and not isinstance(b, bool):
        return abs(a - b) <= 1e-7 * max(1.0, abs(a), abs(b))
    return a == b


def fresh_values(path: Path, zf: zipfile.ZipFile, entries: list, shared: list, read_member, shared_reader=None,
                 entries_reader=None, env=None) -> dict:
    """{"overrides": {(sheet, ref): text}, "unresolved": {(sheet, ref): (saved_text, reason)}, "note": str, "stale": bool, "engine": str}.
    Empty overrides and note when the file looks fresh (or has no formulas) or when the switch is 0. Never raises."""
    out = {"overrides": {}, "unresolved": {}, "note": "", "stale": False, "engine": ""}
    try:
        if not on(env):
            return out
        cells = {n: parse_cells(zf, m, shared, read_member) for n, m in entries}
        fcells = [(s, r) for s, d in cells.items() for r, c in d.items() if c.formula is not None]
        if not fcells or len(fcells) > MAX_FORMULA_CELLS:
            return out
        ev = Evaluator(cells)
        fresh, bad = {}, {}
        for s, r in fcells:
            try:
                fresh[(s, r)] = ev.value(s, r)
            except Unsupported as e:
                bad[(s, r)] = str(e)
        missing = [k for k in fcells if not cells[k[0]][k[1]].cached]
        disagree = [k for k in fresh if cells[k[0]][k[1]].cached and not _same(cells[k[0]][k[1]].value, fresh[k])
                    and isinstance(fresh[k], (int, float)) and cells[k[0]][k[1]].kind in ("n", "b")]
        # a missing value on a formula that proves out is still stale: nobody calculated it
        if not missing and not disagree:
            return out
        out["stale"] = True
        use = dict(fresh)
        engine = "by working the formulas out again from the cells they read"
        lo_vals = None
        lo_reason = ""
        if bad and lo_on(env) and shared_reader and entries_reader:
            outside = scan_outside(zf, read_member)
            if outside:
                lo_reason = "this file reaches outside (%s); not recalculated, LibreOffice was not started" % "; ".join(outside[:3])
            elif office_mode(env) and no_network_prefix() is None:
                lo_reason = "Office mode: LibreOffice may only run with no network and this computer cannot give it that"
            else:
                lo_vals, lo_reason = libreoffice_values(path, read_member, shared_reader, entries_reader)
        if lo_vals is not None:
            engine = "with LibreOffice (a copy was recalculated)"
            use = {}
            for s, r in fcells:
                c = lo_vals.get(s, {}).get(r)
                if c is not None and c.kind in ("n", "b", "s") and c.cached:
                    use[(s, r)] = c.value
                elif (s, r) in fresh:
                    use[(s, r)] = fresh[(s, r)]
        changes = []
        for k in fcells:
            c = cells[k[0]][k[1]]
            if k in use and use[k] is not None:
                new = fmt(use[k])
                out["overrides"][k] = new
                if not c.cached or not _same(c.value, use[k]):
                    changes.append("%s!%s %s -> %s" % (k[0], k[1], fmt(c.value) if c.cached else "(no saved value)", new))
            else:
                saved = fmt(c.value) if c.cached else "(no saved value)"
                out["unresolved"][k] = (saved, "; ".join(x for x in (bad.get(k), lo_reason) if x) or "could not be worked out")
        n_bad = len(missing) + len(disagree)
        words = ("NOTE: the totals in this file were not recalculated since it was changed (%d formula cell(s) had no saved value or a "
                 "saved value that does not match its formula). " % n_bad)
        if out["unresolved"]:
            ks = list(out["unresolved"])[:MAX_CHANGES_SHOWN]
            words += ("I recalculated what I could %s, but I could NOT recalculate: %s. Their saved values (marked 'saved') may be "
                      "out of date. " % (engine, ", ".join("%s!%s (%s)" % (s, r, out["unresolved"][(s, r)][1]) for s, r in ks)))
        else:
            words += "I recalculated them %s; the figures below are the recalculated ones. " % engine
        if changes:
            words += "Changed: " + "; ".join(changes[:MAX_CHANGES_SHOWN]) + (" (+%d more). " % (len(changes) - MAX_CHANGES_SHOWN)
                                                                              if len(changes) > MAX_CHANGES_SHOWN else ". ")
        words += "The file itself was not changed."
        out["note"] = words
        out["engine"] = engine
        return out
    except Exception as ex:  # noqa: BLE001
        return {"overrides": {}, "unresolved": {}, "note": "NOTE: I could not check whether the totals in this file are current (%s); "
                "treat the formula cells as possibly out of date." % type(ex).__name__, "stale": False, "engine": ""}


def _set_full_calc_on_load(wb_bytes: bytes) -> bytes:
    """Ensure xl/workbook.xml carries <calcPr fullCalcOnLoad=\"1\"/> so Excel recalculates on open."""
    import io
    for _, (prefix, uri) in ET.iterparse(io.BytesIO(wb_bytes), events=("start-ns",)):
        try:
            ET.register_namespace(prefix, uri)
        except ValueError:
            continue
    root = ET.fromstring(wb_bytes)
    cp = root.find(f"./{_S}calcPr")
    if cp is None:
        cp = ET.SubElement(root, f"{_S}calcPr")
    cp.set("fullCalcOnLoad", "1")
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _apply_formula_cache(sheet_bytes: bytes, updated_cells: dict) -> tuple[bytes, int]:
    """Write fresh cached <v> values into formula <c> cells of one worksheet, preserving all styles and XML."""
    import io
    for _, (prefix, uri) in ET.iterparse(io.BytesIO(sheet_bytes), events=("start-ns",)):
        try:
            ET.register_namespace(prefix, uri)
        except ValueError:
            continue
    root = ET.fromstring(sheet_bytes)
    n_updated = 0
    for c in root.iter(f"{_S}c"):
        f_el = c.find(f"{_S}f")
        if f_el is None:
            continue
        ref = (c.attrib.get("r") or "").upper().replace("$", "")
        if ref not in updated_cells:
            continue
        kind, val = updated_cells[ref]
        v_el = c.find(f"{_S}v")
        if v_el is None:
            v_el = ET.SubElement(c, f"{_S}v")
        if kind == "n":
            c.attrib.pop("t", None)
            v_el.text = fmt(val)
        elif kind == "b":
            c.set("t", "b")
            v_el.text = "1" if val else "0"
        elif kind == "s":
            c.set("t", "str")
            v_el.text = str(val)
        elif kind == "e":
            c.set("t", "e")
            v_el.text = str(val)
        else:
            continue
        n_updated += 1
    return ET.tostring(root, encoding="utf-8", xml_declaration=True), n_updated


def recalc_xlsx_file(path: Path, read_member, shared_reader, entries_reader, env=None) -> dict:
    """Recalculate formula cells in a newly filled .xlsx through the xlsx_fresh fence (scan_outside first).

    Preserves 100% of the template's styles and XML by writing recalculated <v> caches back into the
    workbook's formula cells and setting fullCalcOnLoad=\"1\" on xl/workbook.xml. Never raises.
    """
    out = {"ok": False, "recalculated": False, "engine": "none", "cells": 0, "reason": "", "outside": []}
    try:
        with zipfile.ZipFile(path, "r") as zf:
            entries = entries_reader(zf)
            shared = shared_reader(zf)
            cells = {n: parse_cells(zf, m, shared, read_member) for n, m in entries}
            fcells = [(s, r) for s, d in cells.items() for r, c in d.items() if c.formula is not None]
            if not fcells or len(fcells) > MAX_FORMULA_CELLS:
                out.update(ok=True, reason="no formulas" if not fcells else "too many formula cells")
                return out
            outside = scan_outside(zf, read_member)
            if outside:
                out.update(
                    ok=False,
                    engine="refused",
                    outside=outside,
                    reason="this file reaches outside (%s); not recalculated, LibreOffice was not started"
                           % "; ".join(outside[:3]),
                )
                return out

        lo_vals = None
        lo_reason = ""
        if lo_on(env):
            if office_mode(env) and no_network_prefix() is None:
                lo_reason = "Office mode: LibreOffice may only run with no network and this computer cannot give it that"
            else:
                lo_vals, lo_reason = libreoffice_values(path, read_member, shared_reader, entries_reader)

        updates: dict[str, dict[str, tuple[str, object]]] = {}
        engine = ""
        if lo_vals is not None:
            engine = "libreoffice"
            for s, r in fcells:
                c = lo_vals.get(s, {}).get(r)
                if c is not None and c.cached and c.kind in ("n", "b", "s", "e"):
                    updates.setdefault(s, {})[r] = (c.kind, c.value)
        else:
            ev = Evaluator(cells)
            engine = "evaluator"
            for s, r in fcells:
                try:
                    val = ev.value(s, r)
                except Unsupported:
                    continue
                if val is not None:
                    kind = "b" if isinstance(val, bool) else ("n" if isinstance(val, (int, float)) else "s")
                    updates.setdefault(s, {})[r] = (kind, val)

        member_by_sheet = {s: m for s, m in entries}
        sheet_by_member = {m: s for s, m in entries}
        n_updated = 0
        tmp = path.with_name(path.name + ".recalc.tmp")
        try:
            with zipfile.ZipFile(path, "r") as zin, zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as zout:
                for info in zin.infolist():
                    data = zin.read(info.filename)
                    if info.filename == "xl/workbook.xml":
                        data = _set_full_calc_on_load(data)
                    elif info.filename in sheet_by_member:
                        sh = sheet_by_member[info.filename]
                        if sh in updates:
                            data, cnt = _apply_formula_cache(data, updates[sh])
                            n_updated += cnt
                    zout.writestr(info, data)
            os.replace(tmp, path)
        finally:
            if tmp.exists():
                try:
                    tmp.unlink()
                except OSError:
                    pass

        out.update(
            ok=True,
            recalculated=n_updated > 0,
            engine=engine,
            cells=n_updated,
            reason=lo_reason if engine != "libreoffice" else "",
        )
        return out
    except Exception as ex:  # noqa: BLE001
        out["reason"] = "recalc failed (%s)" % type(ex).__name__
        return out
