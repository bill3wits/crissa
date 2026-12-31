"""The fill job as ONE open loop (b31 12-28, CRISSA_JOB_OPEN_LOOP; ships 0 = every job is today's, byte for byte).

At 1 a fill job is a conversation in the background, like a talk turn nobody waits for: the brain is given the goal, the template's own
labels as its task list, the papers whole (or a tool to read them), a few tools and plain-words skill pages, and works until it calls
`finish`. Code keeps only the promises: nothing leaves the machine (loopback brain only), the person's gate before every request, the
permission gate on the write, a DRAFT born with its marks, the judge queued, time and call budgets.
No sentence in this file tells the brain anything about a kind of figure, date, document or mistake: skills are files (modules/ear/skills/documents,
the office's own pages in <state home>/skills replace them by file name), the work is the brain's.
The brain's own code is NOT run (no sandbox): sums and dates go through the kit's calculator, tables through `sql` (read-only, in memory).
"""
from __future__ import annotations

import difflib
import hashlib
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

ENV = "CRISSA_JOB_OPEN_LOOP"
STEP_TITLE = "Work the papers and fill the %s as a draft"

# ---- budgets: constants, no switch; every cut is SAID in the tool result and counted in the job's record ----
TOOL_CALL_LIMIT = 150          # tool calls one job may make; past it the brain is asked once to finish with what it has
MAX_TOKENS = 30000             # one reply, thinking included (thinking is ON for the work)
TEMPERATURE, TOP_P = 0.6, 0.95
REQUEST_TIMEOUT_S = 1800.0     # one request
FINISH_ROUNDS = 3              # times the brain is sent back for task keys that do not match or are missing
SQL_ROWS = 2000                # rows one sql call returns; more are said to exist, with how to get them
INLINE_FRAC = 0.25             # the papers go into the first message whole when their text is at most this share of the window
CHARS_PER_TOKEN = 3.0
DEFAULT_WINDOW = 131072        # tokens, when the endpoint does not say
IMAGE_MAX_SIDE = 1600          # a picture's long side is brought down to this only when an imaging library is in the kit
IMAGE_MAX_BYTES = 6_000_000    # a picture file larger than this (after any downscale) is not handed over; the brain is told in words
DEADLINE_SHARE = 0.9           # of the job's own time limit the loop uses before it asks for the finish
MIN_REQUEST_S = 30.0           # a request is never given less than this to run (a smaller remainder asks for the finish instead)
PUSH_GRACE_S = 300.0           # the finish-only request after the time is up may run this long
SQL_SECONDS = 10.0             # one sql call may run this long
SQL_CHARS = 40000              # characters one sql result may be
READ_MAX_CHARS = 40000         # characters one read_document call returns (the rest is said to exist, with how to get it)
REPEAT_SAY, REPEAT_END = 3, 6  # the same call with the same arguments: the third gets a plain answer and is counted, the sixth ends the loop
ROOM_SHARE = 0.75              # of the model's window: past it the next tool result says room is short
IMAGE_TOKENS = 1500            # what a picture counts for in the size estimate
TEMPLATE_TEXT_MAX = 60000      # characters of a template's own text shown whole
IMG_EXT = (".jpg", ".jpeg", ".png")
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_SS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
GONE_SAY = "The working copy of this form is gone, so this draft can no longer be checked or %s; a new job is needed."
PAGES_DIR = Path(__file__).resolve().parents[1] / "skills" / "documents"
ALWAYS_PAGES = ("general-documents.md", "answer-form.md")
CHECK_PAGES = ("compare-two-drafts.md",)       # the check after the work reads this page; the working brain is not offered it

SYSTEM = """You are a careful analyst working only from the papers given: text documents, and spreadsheets loaded as SQL tables.
Tools: list_documents, read_document(name, start, length), read_skill(name), sql(query) on the tables (a row number, then columns A, B, C... as displayed, and A_num where the cell is a number), look_at(name, page) for pictures, calculate (the calculator), finish(items).
Every item you report carries its source: document name and place, or table and cell references, or the calculation that produced it.
A value that no paper supports is reported as not stated.
Your output is the items sent with finish: one per task key, each with key, value, how (stated, worked out or not stated), source and work.
The first message lists the papers, the tables and the skill pages you may read."""

_FINISH_TOOL = {"type": "function", "function": {
    "name": "finish", "description": "Send the finished result: one item per task key. May be called again if some keys still need an item.",
    "parameters": {"type": "object", "properties": {"items": {"type": "array", "items": {"type": "object", "properties": {
        "key": {"type": "string"}, "value": {"type": "string"},
        "how": {"type": "string", "enum": ["stated", "worked out", "not stated"]},
        "source": {"type": "string"}, "work": {"type": "string"}}, "required": ["key", "value", "how", "source"]}}}, "required": ["items"]}}}


def _fn(name, desc, props, req):
    return {"type": "function", "function": {"name": name, "description": desc,
                                              "parameters": {"type": "object", "properties": props, "required": req}}}


_TOOLS = [
    _fn("list_documents", "List the papers (name, kind, size, how read) and the SQL tables.", {}, []),
    _fn("read_document", "Read a text paper from character `start`; by default the whole paper (length 0 = to the end).",
        {"name": {"type": "string"}, "start": {"type": "integer"}, "length": {"type": "integer"}}, ["name"]),
    _fn("read_skill", "Read a skill page (a page of plain-words practice) by its file name.", {"name": {"type": "string"}}, ["name"]),
    _fn("sql", "Read-only SQL on the tables (SELECT, WITH, or PRAGMA table_info(table)).", {"query": {"type": "string"}}, ["query"]),
]
_LOOK_TOOL = _fn("look_at", "Look at a picture (or one page of a scanned PDF): the picture itself is shown to you.",
                 {"name": {"type": "string"}, "page": {"type": "integer"}}, ["name"])


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def loopback(url: str) -> bool:
    m = re.match(r"https?://(\[[^\]]+\]|[^/:]+)", str(url or ""))
    return bool(m) and m.group(1).strip("[]") in ("127.0.0.1", "localhost", "::1")


def slug(s, n=28):
    return (re.sub(r"[^0-9a-z]+", "_", str(s).lower()).strip("_") or "x")[:n].strip("_")


def norm(s):
    return re.sub(r"[^0-9a-z]+", "", str(s).lower())


# ------------------------------------------------------------------ the task list = the template itself
_PH = re.compile(r"\{\{\s*([A-Za-z0-9_.-]+)\s*\}\}")
# A cell of a detected table: (text, grid column, grid columns it covers, skipped = a hidden part of a merged cell, index in its row, merged = covers more than one cell)


def _isnum(s):
    return bool(re.fullmatch(r"[\s\d.,#()\-]+", s or ""))


def _int(v, default=0):
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return default


def _docx_tables(path: Path) -> list:
    """[[(row index, [cell, ...]), ...] per table] of a .docx, by the XML alone; a cell is (text, grid column, span, skipped, tc index, merged).
    Grid columns count gridSpan (and gridBefore), so a heading and the cell under it are matched by their grid column, not by their place in the row;
    the lower parts of a vertically merged cell are skipped."""
    W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with zipfile.ZipFile(path) as zf:
        root = ET.fromstring(zf.read("word/document.xml"))
    out = []
    for tbl in root.iter(W + "tbl"):
        rows = []
        for ri, tr in enumerate(tbl.findall(W + "tr")):
            g = 0
            pr = tr.find(W + "trPr")
            gb = pr.find(W + "gridBefore") if pr is not None else None
            if gb is not None:
                g = _int(gb.get(W + "val"), 0)
            cells = []
            for idx, tc in enumerate(tr.findall(W + "tc")):
                tp = tc.find(W + "tcPr")
                span, cont, vm = 1, False, False
                if tp is not None:
                    gs = tp.find(W + "gridSpan")
                    span = max(1, _int(gs.get(W + "val"), 1)) if gs is not None else 1
                    v = tp.find(W + "vMerge")
                    if v is not None:
                        vm = True
                        cont = v.get(W + "val") != "restart"
                text = "\n".join("".join(t.text or "" for t in p.iter(W + "t")) for p in tc.iter(W + "p")).strip()
                cells.append((text, g, span, cont, idx, span > 1 or vm))
                g += span
            rows.append((ri, cells))
        out.append(rows)
    return out


def _xlsx_merges(path: Path) -> dict:
    """{sheet name: [(row1, col1, row2, col2), ...]} of the merged ranges of a workbook."""
    from . import local_docs
    out: dict = {}
    try:
        with zipfile.ZipFile(path) as zin:
            for name, member in local_docs._xlsx_sheet_entries(zin):
                root = ET.fromstring(zin.read(member))
                for mc in root.iter(_SS + "mergeCell"):
                    m = re.match(r"^([A-Z]+)(\d+):([A-Z]+)(\d+)$", (mc.get("ref") or "").upper())
                    if m:
                        out.setdefault(name, []).append((int(m.group(2)), _col_no(m.group(1)), int(m.group(4)), _col_no(m.group(3))))
    except Exception:  # noqa: BLE001
        return {}
    return out


def _xlsx_matrix(path: Path, names: list | None = None) -> list:
    """One 'table' per sheet from the kit's own cell grid: the first row with two or more cells is the header; row index = the sheet's row.
    A cell is (text, column, span, skipped, column, merged); the parts of a merged range other than its first cell are skipped."""
    from . import review_call
    sheets: dict = {}
    for place, text in review_call._xlsx_cells(path):
        m = re.match(r"^(.*)!([A-Z]+)(\d+)$", place)
        if m and str(text).strip():
            sheets.setdefault(m.group(1), {})[(int(m.group(3)), _col_no(m.group(2)))] = str(text).strip()
    merges = _xlsx_merges(path)
    out = []
    for _s, g in sheets.items():
        ncol = max(c for _r, c in g)
        hr = next((r for r in sorted({r for r, _c in g}) if sum(1 for (rr, _c) in g if rr == r) >= 2), None)
        if hr is None:
            continue
        if names is not None:
            names.append(_s)
        mr = merges.get(_s, [])

        def cell(r, c):
            for r1, c1, r2, c2 in mr:
                if r1 <= r <= r2 and c1 <= c <= c2:
                    if (r, c) != (r1, c1):
                        return (g.get((r, c), ""), c - 1, 1, True, c - 1, True)
                    return (g.get((r, c), ""), c - 1, c2 - c1 + 1, False, c - 1, True)
            return (g.get((r, c), ""), c - 1, 1, False, c - 1, False)
        out.append([(r, [cell(r, c) for c in range(1, ncol + 1)]) for r in sorted({r for r, _c in g if r >= hr})])
    return out


def _table_tasks(tables: list) -> tuple:
    """Every empty cell under a header that has other filled cells is one task (row label + column heading, a Source column too); a table
    with several empty answer columns is a checklist. Keys are distinct (a counter on a repeat). A cell that is part of a merged range is
    never an answer cell of its own: a merged cell that is empty is a task left unplaced. -> (tasks, form)."""
    cand = []
    for ti, rows in enumerate(tables):
        if len(rows) < 2:
            continue
        hdr: dict = {}
        for text, g, span, skip, _i, _m in rows[0][1]:
            if not skip:
                for gg in range(g, g + span):
                    hdr[gg] = text
        if len(hdr) < 2 or not all(str(v).strip() for v in hdr.values()):
            continue
        data = []
        for ri, cells in rows[1:]:
            live = [c for c in cells if not c[3]]
            if len(live) < 2:
                data.append((ri, "section", live[0][0] if live else "", [], {}))
                continue
            texts = {c[1]: c[0] for c in live}
            where = {c[1]: c for c in live}
            blanks = [g for g, tx in texts.items() if not tx and g in hdr]
            if blanks and any(texts.values()):
                data.append((ri, "row", texts, blanks, where))
        if any(x[1] == "row" for x in data):
            cand.append((ti, hdr, data))
    tasks, form, multi, used = [], "table", len(cand) > 1, set()
    for ti, hdr, data in cand:
        ans = {b for x in data if x[1] == "row" for b in x[3]}
        if len(ans) > 1:
            form = "checklist"
        section = ""
        for ri, kind, texts, blanks, where in data:
            if kind == "section":
                section = texts
                continue
            lc = next((g for g in sorted(texts) if texts[g] and not _isnum(texts[g]) and g not in blanks), None)
            label = texts[lc] if lc is not None else ""
            rowno = next((texts[g] for g in sorted(texts) if _isnum(texts[g]) and texts[g]), "")
            note = " | ".join("%s: %s" % (hdr[g], texts[g]) for g in sorted(texts) if texts[g] and g != lc and not _isnum(texts[g]) and g in hdr)
            if section:
                note = ("section: %s | " % section + note).strip(" |")
            for g in blanks:
                key = ("t%d_" % (ti + 1) if multi else "") + "r%02d_%s" % (int(rowno) if rowno.isdigit() else ri, slug(label))
                if len(ans) > 1:
                    key += "__" + slug(re.split(r"[(?]", hdr[g])[0], 16)
                base, n = key, 1
                while key in used:
                    n += 1
                    key = "%s_%d" % (base, n)
                used.add(key)
                c = where[g]
                pos = {"t": ti, "r": ri, "c": c[4]}
                if c[5]:
                    pos["merged"] = True
                tasks.append({"key": key, "label": label, "column": hdr[g], "note": note, "rowno": rowno, "pos": pos})
    return tasks, form


def read_template(path: Path, roots=None) -> tuple:
    """-> (tasks, intro text, form, fillable). The kit's own reader finds {{placeholder}} fields (and the label beside each); blank answer cells
    of a Word table or a sheet and a single body field are found here from the file itself. fillable = the kit's fill tool can write it
    (placeholders only)."""
    from . import job_chain, local_docs, template_fill
    ext = path.suffix.lower()
    filler = template_fill._fill_docx if ext == ".docx" else (template_fill._fill_xlsx if ext == ".xlsx" else template_fill._fill_text)
    found, _ = filler(path, None, {})
    try:
        text = str(local_docs.extract_document_text(path)[0])
    except Exception:  # noqa: BLE001
        text = ""
    if found:
        labels = job_chain.field_labels(str(path), roots)
        return ([{"key": k, "label": labels.get(k, ""), "column": "", "note": ""} for k in sorted(found)], text, "placeholders", True)
    tasks, form = [], ""
    try:
        if ext == ".docx":
            tasks, form = _table_tasks(_docx_tables(path))
        elif ext == ".xlsx":
            names: list = []
            tasks, form = _table_tasks(_xlsx_matrix(path, names))
            for t in tasks:
                t["pos"]["sheet"] = names[t["pos"]["t"]]
    except Exception:  # noqa: BLE001
        tasks = []
    if not tasks:
        return ([{"key": "body", "label": " ".join(text.split())[:600], "column": "", "note": "", "pos": {"body": True}}], text, "body", False)
    return tasks, text, form, False


# ------------------------------------------------------------------ skill pages: files, never code
def skill_pages(user_dir=None) -> dict:
    """{file name: text}: the shipped pages, each replaced by an office's own page of the same file name, plus the office's extra pages."""
    pages = {}
    dirs = [PAGES_DIR]
    if user_dir is None:
        try:
            from . import skills
            user_dir = Path(skills.ROOT)
        except Exception:  # noqa: BLE001
            user_dir = None
    if user_dir is not None:
        dirs.append(Path(user_dir))
    for d in dirs:
        try:
            for p in sorted(Path(d).glob("*.md")):
                if p.is_file() and not p.is_symlink() and p.name not in CHECK_PAGES:
                    pages[p.name] = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            pass
    return pages


def _first_line(text: str) -> str:
    return next((x.strip("# ").strip() for x in str(text).splitlines() if x.strip()), "")[:200]


# ------------------------------------------------------------------ the papers
def _picture(path: Path, page: int = 1) -> tuple:
    """-> (jpeg/png bytes, mime, note) or raises ValueError in words. A PDF page is rendered by pdftoppm (the OCR road's own tool); a file is
    downscaled to IMAGE_MAX_SIDE only if an imaging library is already in the kit, else sent as is within IMAGE_MAX_BYTES."""
    if path.suffix.lower() == ".pdf":
        exe = shutil.which("pdftoppm")
        if not exe:
            raise ValueError("pdftoppm is not installed here")
        with tempfile.TemporaryDirectory() as td:
            subprocess.run([exe, "-f", str(page), "-l", str(page), "-r", "130", "-jpeg", str(path), os.path.join(td, "p")],
                           check=True, capture_output=True, timeout=120)
            got = sorted(Path(td).glob("p*.jpg"))
            if not got:
                raise ValueError("that page does not exist")
            raw = got[0].read_bytes()
        mime = "image/jpeg"
    else:
        raw = path.read_bytes()
        mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
    note = ""
    try:
        import io
        from PIL import Image
        im = Image.open(io.BytesIO(raw))
        if max(im.size) > IMAGE_MAX_SIDE:
            im.thumbnail((IMAGE_MAX_SIDE, IMAGE_MAX_SIDE))
            buf = io.BytesIO()
            im.convert("RGB").save(buf, "JPEG", quality=90)
            raw, mime, note = buf.getvalue(), "image/jpeg", "reduced to %dx%d px" % im.size
    except Exception:  # noqa: BLE001 - no imaging library: sent as is
        pass
    if len(raw) > IMAGE_MAX_BYTES:
        raise ValueError("the picture file is %d bytes, over the %d the loop hands over" % (len(raw), IMAGE_MAX_BYTES))
    return raw, mime, note


def _ocr(raw: bytes, mime: str) -> str:
    exe = shutil.which("tesseract")
    if not exe:
        return ""
    try:
        with tempfile.TemporaryDirectory() as td:
            f = os.path.join(td, "p" + (".png" if "png" in mime else ".jpg"))
            Path(f).write_bytes(raw)
            return subprocess.run([exe, f, "stdout"], capture_output=True, text=True, timeout=90).stdout.strip()[:3000]
    except Exception:  # noqa: BLE001
        return ""


class Papers:
    """Every paper of the job: its text by the kit's own reader, spreadsheets as in-memory sqlite tables, pictures to look at."""

    def __init__(self, paths: list, roots=None, note_open=None):
        from . import local_docs
        self.docs, self.rows, self.tables, self.pics, self.refused, self.paths = {}, [], [], {}, [], {}
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        for p in paths:
            p = Path(p)
            name = p.name
            self.paths[name] = p
            try:
                if note_open:
                    note_open(p)
                if p.suffix.lower() in IMG_EXT:
                    self.pics[name] = p
                    self.rows.append((name, "picture", p.stat().st_size, "a picture: look_at"))
                elif p.suffix.lower() == ".xlsx":
                    n = self._load_xlsx(p)
                    self.rows.append((name, "spreadsheet", n, "tables"))
                else:
                    text, meta = local_docs.extract_document_text(p)
                    self.docs[name] = str(text)
                    ocr = bool(meta.get("ocr_used"))
                    if p.suffix.lower() == ".pdf" and (ocr or len(str(text).strip()) < 40):
                        self.pics[name] = p
                    self.rows.append((name, p.suffix.lstrip(".") or "text", len(str(text)), "read by OCR; look_at shows the page" if ocr else "text"))
            except Exception as exc:  # noqa: BLE001
                self.refused.append("%s: %s" % (name, str(exc)[:120]))
        self.db.commit()
        self._sql_until = None
        self.db.set_authorizer(self._auth)
        self.db.set_progress_handler(self._progress, 20000)          # a query past SQL_SECONDS is stopped
        try:
            self.db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 20_000_000)   # no value or blob larger than this (randomblob / zeroblob / repeat)
        except (AttributeError, sqlite3.Error):
            pass

    @staticmethod
    def _auth(action, a1, a2, db, src):
        if action in (21, 20, 31, 33) or (action == 19 and str(a1).lower() == "table_info"):      # SELECT, READ, FUNCTION, RECURSIVE; PRAGMA table_info
            return sqlite3.SQLITE_OK
        return sqlite3.SQLITE_DENY

    def _load_xlsx(self, path: Path) -> int:
        from . import review_call
        sheets: dict = {}
        for place, text in review_call._xlsx_cells(path):
            m = re.match(r"^(.*)!([A-Z]+)(\d+)$", place)
            if m:
                sheets.setdefault(m.group(1), {}).setdefault(int(m.group(3)), {})[m.group(2)] = str(text)
        total = 0
        for sheet, rows in sheets.items():
            cols = sorted({c for r in rows.values() for c in r}, key=lambda c: (len(c), c))
            numeric = {c for c in cols if any(self._num(r.get(c)) is not None for r in rows.values())}
            tn = base = "%s_%s" % (slug(path.stem, 24), slug(sheet, 16))
            k = 1
            while tn in {t[0] for t in self.tables}:
                k += 1
                tn = "%s_%d" % (base, k)
            defs = ["row INTEGER"] + sum([['"%s" TEXT' % c] + (['"%s_num" REAL' % c] if c in numeric else []) for c in cols], [])
            self.db.execute('CREATE TABLE "%s" (%s)' % (tn, ", ".join(defs)))
            for rn in sorted(rows):
                vals = [rn]
                for c in cols:
                    v = rows[rn].get(c)
                    vals.append(v)
                    if c in numeric:
                        vals.append(self._num(v))
                self.db.execute('INSERT INTO "%s" VALUES (%s)' % (tn, ",".join("?" * len(vals))), vals)
            self.tables.append((tn, path.name, sheet, len(rows), len(cols)))
            total += len(rows)
        return total

    _FORMATTED_BRACKET_NUM = re.compile(
        r"^\s*[-+]?(?:[$€£]?\s*\d[\d,]*(?:\.\d+)?(?:\s*%|\s*[xX])?|\d+:\d{2})\s*"
        r"\[([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)\]\s*$"
    )

    @staticmethod
    def _num(v):
        if v is None:
            return None
        s = str(v).strip()
        m = Papers._FORMATTED_BRACKET_NUM.match(s)
        if m:
            try:
                return float(m.group(1))
            except ValueError:
                return None
        cleaned = s.replace(",", "").replace("$", "").replace("€", "").replace("£", "").replace("%", "").strip()
        if len(cleaned) > 1 and cleaned[-1] in ("x", "X"):
            cleaned = cleaned[:-1].strip()
        try:
            return float(cleaned)
        except ValueError:
            return None

    def total_chars(self) -> int:
        return sum(len(t) for t in self.docs.values())

    def listing(self) -> str:
        return "\n".join("%s | %s | %s | %s" % r for r in self.rows) + ("\ntables: " + ", ".join(t[0] for t in self.tables) if self.tables else "")

    def table_lines(self) -> list:
        out = []
        for tn, src, sheet, nr, nc in self.tables:
            cols = [r[1] for r in self.db.execute('PRAGMA table_info("%s")' % tn).fetchall()]
            out.append("- %s  (%s / %s; %d rows x %d cols; columns %s)" % (tn, src, sheet, nr, nc, ", ".join(cols)))
            for r in self.db.execute('SELECT * FROM "%s" ORDER BY row LIMIT 5' % tn).fetchall():
                out.append("    " + " | ".join("" if x is None else str(x) for x in r))
        return out

    def _progress(self):
        return 1 if (self._sql_until and time.time() > self._sql_until) else 0

    def sql(self, query: str, cuts: dict) -> str:
        q = str(query or "").strip().rstrip(";")
        if not re.match(r"(select|with|pragma\s+table_info)\b", q, re.I) or ";" in q:
            return "refused: only one SELECT / WITH query, or PRAGMA table_info(table)"
        self._sql_until = time.time() + SQL_SECONDS
        try:
            cur = self.db.execute(q)
            rows = cur.fetchmany(SQL_ROWS + 1)
            cols = [d[0] for d in cur.description or []]
        except Exception as exc:  # noqa: BLE001
            if time.time() > (self._sql_until or 0):
                cuts["sql_time"] = cuts.get("sql_time", 0) + 1
                return "sql stopped: the query ran longer than %d seconds; make it smaller (a WHERE, a LIMIT, no endless recursion)" % int(SQL_SECONDS)
            return "sql error: %s" % str(exc)[:400]
        finally:
            self._sql_until = None
        out = " | ".join(cols) + "\n" + "\n".join(" | ".join("" if x is None else str(x) for x in r) for r in rows[:SQL_ROWS])
        if len(out) > SQL_CHARS:
            cuts["sql_chars"] = cuts.get("sql_chars", 0) + 1
            out = out[:SQL_CHARS] + "\n[cut: the result is longer than %d characters; select fewer columns or rows, or add a WHERE or LIMIT]" % SQL_CHARS
        elif len(rows) > SQL_ROWS:
            cuts["sql_rows"] = cuts.get("sql_rows", 0) + 1
            out += "\n[cut: more than %d rows exist, %d shown; add a WHERE, or LIMIT %d OFFSET %d, to get the rest]" % (SQL_ROWS, SQL_ROWS, SQL_ROWS, SQL_ROWS)
        return out

    def read(self, name, start=0, length=0, cuts=None) -> str:
        t = self.docs.get(str(name))
        if t is None:
            return "no such text paper: %s (spreadsheets are SQL tables; pictures: look_at)" % name
        start = max(0, whole(start, "start"))
        length = whole(length, "length")
        end = min(len(t), start + length) if length > 0 else len(t)
        if end - start > READ_MAX_CHARS:
            end = start + READ_MAX_CHARS
            if cuts is not None:
                cuts["read_chars"] = cuts.get("read_chars", 0) + 1
        out = t[start:end]
        if end < len(t):
            out += "\n[%d more characters; read_document(name, start=%d) returns the rest]" % (len(t) - end, end)
        return out


def whole(v, name: str) -> int:
    """A tool argument that must be a whole number: None / '' = 0; else an integer, or a ValueError in plain words."""
    if v in (None, ""):
        return 0
    if isinstance(v, bool) or isinstance(v, (list, dict)):
        raise ValueError("%s must be a whole number" % name)
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise ValueError("%s must be a whole number, not %r" % (name, str(v)[:20]))
    if f != int(f):
        raise ValueError("%s must be a whole number, not %r" % (name, str(v)[:20]))
    return int(f)


# ------------------------------------------------------------------ the brain
def _models_url(url: str) -> str:
    return re.sub(r"/chat/completions/?$", "/models", url)


def window_of(url: str, post_get=None) -> int:
    try:
        md = (post_get or (lambda u: json.load(urllib.request.urlopen(u, timeout=15))))(_models_url(url))["data"][0]
        return next((int(md[k]) for k in ("max_model_len", "context_length", "max_context_length") if md.get(k)), DEFAULT_WINDOW)
    except Exception:  # noqa: BLE001
        return DEFAULT_WINDOW


class Cancelled(Exception):
    """The person's stop was heard after the gate of a request: that request is never sent."""


class HttpRefused(Exception):
    def __init__(self, code, body=""):
        super().__init__("HTTP %s" % code)
        self.code, self.body = code, body


class TimedOut(Exception):
    """A request ran past the time it was given."""


def post_json(url: str, body: dict, timeout=None) -> dict:
    """One non-streaming request. Loopback only (checked here as well as where the endpoint is read)."""
    if not loopback(url):
        raise RuntimeError("the open loop works only on this machine's own brain")
    class _NoRedirect(urllib.request.HTTPRedirectHandler):          # this machine's own brain: no proxy, no redirect
        def redirect_request(self, *a, **k):
            return None
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    try:
        with opener.open(req, timeout=float(timeout or REQUEST_TIMEOUT_S)) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raise HttpRefused(e.code, e.read().decode("utf8", "replace")[:500])
    except (socket.timeout, TimeoutError) as e:
        raise TimedOut(str(e))
    except urllib.error.URLError as e:
        if isinstance(getattr(e, "reason", None), (socket.timeout, TimeoutError)):
            raise TimedOut(str(e))
        raise


def _has_image(msgs) -> bool:
    return any(isinstance(m.get("content"), list) and any(x.get("type") == "image_url" for x in m["content"]) for m in msgs)


def _strip_images(msgs) -> None:
    for m in msgs:
        if isinstance(m.get("content"), list):
            m["content"] = [({"type": "text", "text": x.get("_ocr_text", "(the picture could not be shown)")} if x.get("type") == "image_url" else x) for x in m["content"]]


def match_keys(items: list, task_keys: list) -> tuple:
    """-> ({task key: item}, [returned keys that match no task key]). An item whose key IS a task key always takes that key. Any other
    returned key is matched to the nearest task key after case, spaces and punctuation are put aside (equal; else one is the start of the
    other; else a close spelling), only when ONE task key is nearest and no item already holds it."""
    by_norm = {}
    for k in task_keys:
        by_norm.setdefault(norm(k), []).append(k)
    got, bad, near = {}, [], []
    for it in items:
        if not isinstance(it, dict):
            continue
        k = str(it.get("key") or "").strip()
        if k in task_keys:
            got[k] = it
        else:
            near.append((k, it))
    for k, it in near:
        n = norm(k)
        c = by_norm.get(n) or [x for x in task_keys if n and (norm(x).startswith(n) or n.startswith(norm(x))) and min(len(n), len(norm(x))) >= 6]
        if len(c) == 0:
            c = [x for m in difflib.get_close_matches(n, list(by_norm), n=2, cutoff=0.85) for x in by_norm[m]]
        tk = c[0] if len(c) == 1 and c[0] not in got else None
        if tk is None:
            bad.append(k)
        else:
            got[tk] = it
    return got, bad


def estimate_tokens(msgs) -> int:
    """The conversation's size in tokens, by characters (a picture counts for IMAGE_TOKENS, not its bytes)."""
    n = 0
    for m in msgs:
        c = m.get("content")
        if isinstance(c, list):
            for x in c:
                n += IMAGE_TOKENS * CHARS_PER_TOKEN if x.get("type") == "image_url" else len(str(x.get("text") or ""))
        else:
            n += len(str(c or ""))
        n += len(json.dumps(m.get("tool_calls") or ""))
    return int(n / CHARS_PER_TOKEN)


def _groups(msgs) -> list:
    """The messages after the first two, in groups that must stay together: an assistant message with its tool results and any pictures shown after them."""
    out = []
    for m in msgs[2:]:
        if m.get("role") == "assistant" or not out:
            out.append([m])
        else:
            out[-1].append(m)
    return out


def shrink(msgs, budget_tokens: int) -> list:
    """The system and first messages, then as many of the newest groups of the conversation as fit the budget."""
    head, kept = list(msgs[:2]), []
    left = budget_tokens - estimate_tokens(head)
    for g in reversed(_groups(msgs)):
        sz = estimate_tokens(g)
        if sz > left:
            break
        kept.insert(0, g)
        left -= sz
    return head + [m for g in kept for m in g]


class Loop:
    """One conversation. post(body, timeout) -> reply json; before() runs before EVERY request (the person's gate, the heat rule).
    budget_s = the working time of the job (time spent in before() / waited() is the person's, not work)."""

    def __init__(self, *, url, model, papers: Papers, tasks: list, first: str, pages: dict, run_calc, post=None, before=None,
                 budget_s=None, waited=None, is_cancelled=None, log=None, window=None):
        self.url, self.model, self.papers, self.tasks, self.first, self.pages = url, model, papers, tasks, first, pages
        self.run_calc, self.post, self.before, self.is_cancelled, self.log = run_calc, post, before, is_cancelled, log
        self.budget_s, self.waited, self.window = budget_s, waited or (lambda: 0.0), int(window or DEFAULT_WINDOW)
        self._t0, self._w0 = time.time(), float(self.waited())
        self.cuts: dict = {}
        self.got: dict = {}
        self.requests = self.tool_calls = self.finish_calls = 0
        self.secs: list = []
        self.usage: list = []
        self.reasoning_chars: list = []
        self.timeouts: list = []
        self.stop = "finished"
        self.images_sent = self.images_refused = 0
        self.no_pictures = False
        self.seen: dict = {}
        self.room_short = False

    def left(self):
        """Working seconds left (None = no limit): the budget less the time since the start, less the time spent waiting for the person."""
        if self.budget_s is None:
            return None
        return float(self.budget_s) - (time.time() - self._t0 - (float(self.waited()) - self._w0))

    def _tools(self, finish_only=False):
        if finish_only:
            return [_FINISH_TOOL]
        t = list(_TOOLS) + (list(self._calc_tools) if self._calc_tools else []) + ([_LOOK_TOOL] if self.papers.pics else [])
        return t + [_FINISH_TOOL]

    _calc_tools: list = []

    def _one(self, body, timeout):
        self.requests += 1
        if self.before:
            self.before()
        if self.is_cancelled and self.is_cancelled():            # a stop said during a long wait: the request is not sent
            raise Cancelled()
        return self.post(body, timeout)

    def _request(self, msgs, tools, pushed=False):
        left = self.left()
        timeout = REQUEST_TIMEOUT_S if left is None else min(REQUEST_TIMEOUT_S, max(left, PUSH_GRACE_S if pushed else MIN_REQUEST_S))
        body = {"model": self.model, "messages": msgs, "tools": tools, "temperature": TEMPERATURE, "top_p": TOP_P, "max_tokens": MAX_TOKENS,
                "chat_template_kwargs": {"enable_thinking": True}}
        t0 = time.time()
        self.timeouts.append(round(timeout, 1))
        try:
            j = self._one(body, timeout)
        except HttpRefused as e:
            if not _has_image(msgs):
                raise
            self.images_refused += 1
            self.no_pictures = True
            _strip_images(msgs)          # the server refused a picture: said in words, sent again without it (the gate runs again first)
            body["messages"] = msgs
            j = self._one(body, timeout)
        self.secs.append(round(time.time() - t0, 1))
        if j.get("usage"):
            self.usage.append({"prompt": j["usage"].get("prompt_tokens"), "completion": j["usage"].get("completion_tokens")})
        m = (j.get("choices") or [{}])[0].get("message") or {}
        self.reasoning_chars.append(len(str(m.get("reasoning_content") or m.get("reasoning") or "")))      # lengths only: reasoning is never kept
        return (j.get("choices") or [{}])[0], m

    def _exec(self, name, args, pending_images) -> str:
        P = self.papers
        if name == "list_documents":
            return P.listing()
        if name == "read_document":
            return P.read(args.get("name"), args.get("start"), args.get("length"), self.cuts)
        if name == "read_skill":
            t = self.pages.get(str(args.get("name") or "").strip())
            return t if t is not None else "no such skill page: %s (pages: %s)" % (args.get("name"), ", ".join(sorted(self.pages)))
        if name == "sql":
            return P.sql(args.get("query"), self.cuts)
        if name == "calculate":
            return self.run_calc(args)
        if name == "look_at":
            nm, pg = str(args.get("name") or ""), (whole(args.get("page"), "page") or 1)
            p = P.pics.get(nm)
            if p is None:
                return "no such picture: %s (pictures: %s)" % (nm, ", ".join(sorted(P.pics)))
            if self.no_pictures:
                return "pictures cannot be shown by this brain; no picture was sent"
            try:
                raw, mime, note = _picture(p, pg)
            except Exception as exc:  # noqa: BLE001 - a refused picture is words, never the end of the job
                self.cuts["pictures_refused"] = self.cuts.get("pictures_refused", 0) + 1
                return "the picture could not be opened: %s" % str(exc)[:300]
            import base64
            ocr = _ocr(raw, mime)
            url = "data:%s;base64,%s" % (mime, base64.b64encode(raw).decode())
            pending_images.append({"role": "user", "content": [
                {"type": "text", "text": "Picture %s page %d%s:" % (nm, pg, " (" + note + ")" if note else "")},
                {"type": "image_url", "image_url": {"url": url}, "_ocr_text": "the picture could not be shown; text read from it by OCR: " + (ocr or "(none)")},
                *([{"type": "text", "text": "Text the kit's OCR read from it: " + ocr}] if ocr else [])]})
            self.images_sent += 1
            return "picture %s page %d is shown in the next message (%d bytes)" % (nm, pg, len(raw))
        return "no such tool: %s" % name

    def _safe_exec(self, name, args, pending) -> str:
        """A tool call never ends the job: a bad argument or a fault is a tool result in plain words."""
        try:
            return str(self._exec(name, args, pending))
        except Exception as exc:  # noqa: BLE001
            self.cuts["tool_errors"] = self.cuts.get("tool_errors", 0) + 1
            return "that call was not run: %s" % (str(exc)[:200] or type(exc).__name__)

    def _finish(self, args) -> tuple:
        """-> (tool result text, done)."""
        self.finish_calls += 1
        items = args.get("items") if isinstance(args, dict) else None
        if isinstance(items, str):
            try:
                items = json.loads(items)
            except ValueError:
                items = []
        if isinstance(items, dict):
            items = [dict(v, key=k) if isinstance(v, dict) else {"key": k, "value": str(v)} for k, v in items.items()]
        if not isinstance(items, list):
            items = []
        keys = [t["key"] for t in self.tasks]
        got, bad = match_keys(items, keys)
        self.got.update(got)
        missing = [k for k in keys if k not in self.got]
        if not missing and not bad:
            return "received", True
        if self.finish_calls > FINISH_ROUNDS:
            return "received", True
        say = "Not every task key has an item yet."
        if bad:
            say += " These keys you sent are not task keys: %s." % ", ".join(bad)
        if missing:
            say += " These task keys have no item: %s." % ", ".join(missing)
        return say + " Call finish again with items for the task keys that have none (the items already received are kept).", False

    def _calls_of(self, m):
        """The tool calls of a reply, each as (call, name, args); a call whose arguments cannot be read has no arguments."""
        out = []
        for c in (m.get("tool_calls") or []):
            fn = (c or {}).get("function") or {}
            try:
                args = json.loads(fn.get("arguments") or "{}")
                args = args if isinstance(args, dict) else {}
            except (ValueError, TypeError):
                args = {}
            out.append((c, str(fn.get("name") or ""), args))
        return out

    def _answer(self, msgs, m, choice):
        """Run the tool calls of one reply, append their results; -> (done, ended) where ended = the loop must stop now."""
        pending: list = []
        done = ended = False
        for c, name, args in sorted(self._calls_of(m), key=lambda x: x[1] == "finish"):
            if name == "finish":
                out, d = self._finish(args)
                done = done or d
            else:
                self.tool_calls += 1
                key = (name, json.dumps(args, sort_keys=True, default=str))
                self.seen[key] = self.seen.get(key, 0) + 1
                n = self.seen[key]
                if n >= REPEAT_END:
                    self.cuts["repeat_stop"] = self.cuts.get("repeat_stop", 0) + 1
                    self.stop = "the same call six times"
                    ended = True
                    out = "That same call has been made %d times; the loop ends here with what there is." % n
                elif n >= REPEAT_SAY:
                    self.cuts["repeat_calls"] = self.cuts.get("repeat_calls", 0) + 1
                    out = "This call, with these same arguments, was already answered %d times and is counted; it is not run again. Use the answer you have, or call finish." % (n - 1)
                else:
                    out = self._safe_exec(name, args, pending)
            if self.room_short and name != "finish":
                out = "[Room is short: the conversation is past three quarters of the model's window. Finish with what is established.]\n" + out
            if self.log:
                self.log({"tool": name, "args": args if name != "finish" else {"items": len(args.get("items") or []) if isinstance(args.get("items"), list) else 0}, "result_chars": len(out)})
            msgs.append({"role": "tool", "tool_call_id": c.get("id") or "", "content": out})
        msgs.extend(pending)
        return done, ended

    def _finish_only(self, msgs):
        """ONE finish-only request on a conversation cut down to fit: what it sends is kept; whatever it does not give stays missing."""
        from . import job_hold
        self.cuts["length_finish"] = self.cuts.get("length_finish", 0) + 1
        small = shrink(msgs, int(self.window * 0.5)) + [{"role": "user", "content": "The conversation became too long for this model. " + job_hold.PUSH_LINE.strip()}]
        try:
            choice, m = self._request(small, self._tools(finish_only=True), pushed=True)
        except (HttpRefused, TimedOut):
            self.stop = "the model refused the conversation as too long; written with what there is"
            return
        for _c, name, args in self._calls_of(m):
            if name == "finish":
                self._finish(args)
        self.stop = "the conversation was too long for the model; finished with one short request"

    def run(self) -> dict:
        from . import job_hold
        msgs = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": self.first}]
        pushed = False
        done = False
        while not done:
            left = self.left()
            over_time = left is not None and left < MIN_REQUEST_S
            late = over_time or self.tool_calls >= TOOL_CALL_LIMIT
            if late and not pushed:
                pushed = True
                self.stop = "time limit" if over_time else "tool-call limit"
                self.cuts["push"] = 1
                msgs.append({"role": "user", "content": "The working limit is reached. " + job_hold.PUSH_LINE.strip()})
            elif late and pushed and self.cuts.get("push_replies", 0) >= 1:
                self.stop = (self.stop if self.stop != "finished" else "limit") + "; no finish after the push"
                break
            if self.is_cancelled and self.is_cancelled():
                self.stop = "cancelled"
                break
            if not self.room_short and estimate_tokens(msgs) > ROOM_SHARE * self.window:
                self.room_short = True
                self.cuts["room_short"] = 1
            try:
                choice, m = self._request(msgs, self._tools(finish_only=pushed), pushed=pushed)
            except TimedOut:
                self.cuts["request_timeout"] = self.cuts.get("request_timeout", 0) + 1
                if pushed:
                    self.stop = (self.stop if self.stop != "finished" else "time limit") + "; no finish after the push"
                    break
                self.deadline_hit = True
                self.budget_s = 0                      # the time is up: the next round asks for the finish
                self._t0 = time.time() - 1
                continue
            except Cancelled:
                self.stop = "cancelled"
                break
            except HttpRefused as e:
                if e.code != 400 or self.cuts.get("length_finish"):
                    raise
                self._finish_only(msgs)                # a refusal for length: one finish-only request, never nothing
                break
            if pushed:
                self.cuts["push_replies"] = self.cuts.get("push_replies", 0) + 1
            calls = m.get("tool_calls") or []
            msgs.append({k: v for k, v in {"role": "assistant", "content": m.get("content") or "", "tool_calls": calls or None}.items() if v is not None})
            if not calls:
                if choice.get("finish_reason") == "length":
                    self.cuts["reply_length"] = self.cuts.get("reply_length", 0) + 1
                self.cuts["no_tool_reply"] = self.cuts.get("no_tool_reply", 0) + 1
                if self.cuts["no_tool_reply"] > FINISH_ROUNDS + 2:
                    self.stop = "the brain did not call finish"
                    break
                msgs.append({"role": "user", "content": "Send the result with the finish tool: one item per task key."})
                continue
            done, ended = self._answer(msgs, m, choice)
            if ended:
                break
        return {"items": self.got}


# ------------------------------------------------------------------ the first message
def first_message(goal, tasks, templates_text, pages, papers: Papers, window) -> tuple:
    always = [(n, pages[n]) for n in ALWAYS_PAGES if n in pages]
    offered = [(n, _first_line(t)) for n, t in sorted(pages.items()) if n not in ALWAYS_PAGES]
    est = int(papers.total_chars() / CHARS_PER_TOKEN)
    inline = est <= INLINE_FRAC * window
    msg = [goal, ""]
    if always:
        msg.append("How we work here\n\n" + "\n\n".join(t.strip() for _n, t in always) + "\n")
    if offered:
        msg.append("More skill pages you may read with read_skill(name): " + "; ".join("%s (%s)" % o for o in offered) + "\n")
    if templates_text:
        msg.append("The template, as printed:\n" + templates_text[:TEMPLATE_TEXT_MAX] + "\n")
    msg.append("Tasks (key | label | column | note):\n" + "\n".join("%s | %s | %s | %s" % (t["key"], t["label"], t["column"], t["note"]) for t in tasks) + "\n")
    msg.append("Papers (name | kind | size | how read):\n" + papers.listing())
    tl = papers.table_lines()
    if tl:
        msg.append("Spreadsheet tables:\n" + "\n".join(tl))
    if inline:
        msg.append("\nThe text papers, whole:")
        for n, t in papers.docs.items():
            msg.append("===== %s =====\n%s\n" % (n, t.strip("\n")))
    elif papers.docs:
        msg.append("\nThe text papers are long: read what you need with read_document(name, start, length).")
    if papers.pics:
        msg.append("\nPictures you can look at with look_at(name, page=1): " + "; ".join(sorted(papers.pics)))
    if papers.refused:
        msg.append("\nNot readable: " + "; ".join(papers.refused))
    return "\n".join(msg), inline, est


def own_output(p, template=None) -> bool:
    """A file this kit wrote (a DRAFT, a CHECKED copy, a file with a record beside it, a working copy of a form) is never a paper: no pass reads it."""
    from . import job_chain, review_call, review_stamp
    p = Path(p)
    try:
        if review_stamp.tag_of(p.name) in ("DRAFT", "CHECKED") or review_call.record_path(p).is_file():
            return True
        twins = Path(job_chain._twins_dir()).resolve()
        return twins == p.resolve() or twins in p.resolve().parents
    except Exception:  # noqa: BLE001
        return False


def make_note_open():
    """The papers' door, for every pass alike: the person's privacy note, then the file intake gate (a refused paper raises, and is not read)."""
    def note_open(p):
        try:
            from . import office_clean, privacy_calls
            privacy_calls.note_open("read_document", {"path": str(p)})
            office_clean.note_open()
        except Exception:  # noqa: BLE001
            pass
        from . import intake
        if Path(p).suffix.lower() != ".xls":
            act, why, _rp = intake.gate(Path(p))
            if act == "refuse":
                raise ValueError(why)
    return note_open


def sha_of(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def work(*, papers_paths, template_paths, goal, url, model, post=None, before=None, budget_s=None, waited=None, roots=None, user_dir=None,
         run_calc=None, note_open=None, is_cancelled=None, log=None, window=None, pages=None, note_read=None, only_keys=None) -> dict:
    """The whole working part: -> {'items': {task key: item}, 'tasks', 'missing', 'forms', 'summary', 'papers'}. No write.
    only_keys (a fix round): the raw keys the loop is asked for; the other fields of the form stay as they were (see write_filled)."""
    if not loopback(url):
        raise RuntimeError("the open loop works only on this machine's own brain")
    tasks, intro, forms = [], [], []
    for tp in template_paths:
        ts, text, form, fillable = read_template(Path(tp), roots)
        check_writable(Path(tp), ts, fillable)
        stem = Path(tp).stem
        for t in ts:
            t.update(template=str(tp), rawkey=t["key"], form=form, fillable=fillable)
            if len(template_paths) > 1:
                t["key"] = "%s__%s" % (stem, t["key"])
            t["asked"] = only_keys is None or t["rawkey"] in set(only_keys)
        tasks += ts
        intro.append(("(%s)\n" % Path(tp).name if len(template_paths) > 1 else "") + text)
        forms.append("%s: form = %s, %d keys" % (Path(tp).name, form, len(ts)))
    asked = [t for t in tasks if t["asked"]]
    papers = Papers(papers_paths, roots, note_open)
    if note_read:
        for p in papers.paths.values():
            note_read(p, papers.docs.get(p.name, ""))
    pages = pages if pages is not None else skill_pages(user_dir)
    window = window or window_of(url)
    first, inline, est = first_message(goal, asked, "\n".join(intro), pages, papers, window)
    lp = Loop(url=url, model=model, papers=papers, tasks=asked, first=first, pages=pages, run_calc=run_calc or (lambda a: "the calculator is not available"),
              post=post or (lambda body, timeout=None: post_json(url, body, timeout)), before=before, budget_s=budget_s, waited=waited,
              is_cancelled=is_cancelled, log=log, window=window)
    try:
        from . import calculate_call
        lp._calc_tools = calculate_call.loop_tools()          # nothing when the calculator's own switch is off
    except Exception:  # noqa: BLE001
        lp._calc_tools = []
    t0 = time.time()
    lp.run()
    keys = [t["key"] for t in asked]
    missing = [k for k in keys if k not in lp.got]
    summary = {"seconds": round(time.time() - t0, 1), "requests": lp.requests, "tool_calls": lp.tool_calls, "finish_calls": lp.finish_calls,
               "tokens": lp.usage, "reasoning_chars_per_reply": lp.reasoning_chars, "cuts": lp.cuts, "stop": lp.stop, "keys_asked": len(keys),
               "items_returned": len(lp.got), "missing": missing, "window_tokens": window, "text_tokens_estimated": est, "inline_whole": inline,
               "pictures": sorted(papers.pics), "images_sent": lp.images_sent, "images_refused": lp.images_refused, "not_readable": papers.refused,
               "detected": forms, "request_timeouts_s": lp.timeouts,
               "budgets": {"tool_calls": TOOL_CALL_LIMIT, "max_tokens": MAX_TOKENS, "finish_rounds": FINISH_ROUNDS, "sql_rows": SQL_ROWS,
                           "repeat_say": REPEAT_SAY, "repeat_end": REPEAT_END, "room_share": ROOM_SHARE}}
    return {"items": lp.got, "tasks": tasks, "missing": missing, "forms": forms, "summary": summary, "papers": papers, "first": first}


# ------------------------------------------------------------------ in the kit: the job step
def _calc_runner(gated: bool):
    from . import calculate_call, review_ledger

    def run_calc(args: dict) -> str:
        a = args if isinstance(args, dict) else {}
        if not calculate_call.on():
            return "the calculator is switched off"
        with calculate_call.business_days_offered():
            if gated:
                from . import tool_gate_call
                with tool_gate_call.job_road():
                    stop = tool_gate_call.decide_call(calculate_call.NAME, a, "user")
                    res = None if stop is not None else str(calculate_call.run(calculate_call.NAME, a))
                if stop is not None:
                    return "not run: %s" % str(stop)[:200]
            else:
                res = str(calculate_call.run(calculate_call.NAME, a))
        review_ledger.note_calc(a, res, label=str(a.get("label") or ""))
        return res
    return run_calc


# ------------------------------------------------------------------ forms with BLANK answer cells: a placeholder twin, then the kit's own write
# The kit's writer fills {{placeholder}} fields. A template whose answer cells are simply empty (a table's blank cells, a body under a heading)
# is copied to a scratch twin with one {{key}} set in each cell the task list points at (the cell's own paragraph and run, so its style stays);
# the twin then goes through the same write as any placeholder template: gate, origins, DRAFT stamp, stars, footnotes, record, judge.
_XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"


def _w_text(el) -> str:
    return "".join(t.text or "" for t in el.iter(_W + "t")).strip()


def _w_put(el, text: str) -> None:
    """Set text in a w:tc (its first paragraph) or a w:p: the paragraph's own first run when it has one, else a run carrying the paragraph mark's run style."""
    p = el if el.tag == _W + "p" else next(iter(el.findall(_W + "p")), None)
    if p is None:
        p = ET.SubElement(el, _W + "p")
    t = next(iter(p.iter(_W + "t")), None)
    if t is None:
        r = ET.SubElement(p, _W + "r")
        ppr_rpr = p.find(_W + "pPr/" + _W + "rPr")
        if ppr_rpr is not None:
            import copy
            r.insert(0, copy.deepcopy(ppr_rpr))
        t = ET.SubElement(r, _W + "t")
    t.text = text
    t.set(_XML_SPACE, "preserve")


def _body_slot(root):
    """Where a single body goes: the first empty cell under a filled one in a one-column table, else the first empty paragraph after a
    filled one, else a new paragraph before the section properties."""
    body = root.find(_W + "body")
    for tbl in body.iter(_W + "tbl"):
        seen = False
        for tr in tbl.findall(_W + "tr"):
            tcs = tr.findall(_W + "tc")
            if len(tcs) == 1 and _w_text(tcs[0]) == "" and seen:
                return tcs[0]
            seen = seen or any(_w_text(tc) for tc in tcs)
    kids = list(body)
    for i, k in enumerate(kids):
        if k.tag == _W + "p" and _w_text(k) == "" and any(x.tag == _W + "p" and _w_text(x) for x in kids[:i]):
            return k
    p = ET.Element(_W + "p")
    sect = body.find(_W + "sectPr")
    body.insert(list(body).index(sect) if sect is not None else len(body), p)
    return p


def _twin_docx(src: Path, dst: Path, tasks: list) -> dict:
    from . import template_fill
    with zipfile.ZipFile(src) as zin:
        infos = list(zin.infolist())
        members = {i.filename: zin.read(i.filename) for i in infos}
    raw = members["word/document.xml"]
    root = ET.fromstring(raw)
    tbls = list(root.iter(_W + "tbl"))
    unplaced: dict = {}
    for t in tasks:
        pos = t.get("pos") or {}
        try:
            if pos.get("merged"):
                raise KeyError("merged")
            if pos.get("body"):
                slot = _body_slot(root)
            else:
                slot = tbls[pos["t"]].findall(_W + "tr")[pos["r"]].findall(_W + "tc")[pos["c"]]
                if _w_text(slot):
                    slot = None
        except (KeyError, IndexError, TypeError):
            slot = None
        if slot is None:
            unplaced[t["rawkey"]] = ("the cell for it is part of a merged cell" if pos.get("merged") else "the cell for it was not found as an empty cell in the template")
            continue
        _w_put(slot, "{{%s}}" % t["rawkey"])
    members["word/document.xml"] = template_fill._serialize_preserving_ns(raw, root)
    with zipfile.ZipFile(dst, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        for i in infos:
            zout.writestr(i.filename, members[i.filename])
    return unplaced


def _col_letters(n: int) -> str:
    out = ""
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


def _col_no(ref: str) -> int:
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group(0):
        n = n * 26 + ord(ch) - 64
    return n


def _twin_xlsx(src: Path, dst: Path, tasks: list) -> dict:
    from . import local_docs, template_fill
    with zipfile.ZipFile(src) as zin:
        infos = list(zin.infolist())
        members = {i.filename: zin.read(i.filename) for i in infos}
        entries = dict(local_docs._xlsx_sheet_entries(zin))
    roots: dict = {}
    unplaced: dict = {}
    for t in tasks:
        pos = t.get("pos") or {}
        member = entries.get(pos.get("sheet", ""))
        try:
            if pos.get("merged"):
                raise KeyError("merged")
            if member is None:
                raise KeyError("sheet")
            raw, root = roots.setdefault(member, (members[member], None))
            if root is None:
                root = ET.fromstring(raw)
                roots[member] = (raw, root)
            ref = "%s%d" % (_col_letters(pos["c"] + 1), pos["r"])
            row = next(r for r in root.iter(_SS + "row") if r.get("r") == str(pos["r"]))
            cell = next((c for c in row.findall(_SS + "c") if (c.get("r") or "").upper() == ref), None)
            if cell is not None and (cell.find(_SS + "v") is not None or cell.find(_SS + "is") is not None or cell.find(_SS + "f") is not None):
                raise KeyError("not empty")
            if cell is None:
                cell = ET.Element(_SS + "c", {"r": ref})
                kids = list(row)
                at = next((i for i, k in enumerate(kids) if k.tag == _SS + "c" and _col_no((k.get("r") or "A1").upper()) > pos["c"] + 1), len(kids))
                row.insert(at, cell)
            cell.set("t", "inlineStr")
            for k in list(cell):
                cell.remove(k)
            ET.SubElement(ET.SubElement(cell, _SS + "is"), _SS + "t").text = "{{%s}}" % t["rawkey"]
        except (KeyError, StopIteration, TypeError):
            unplaced[t["rawkey"]] = ("the cell for it is part of a merged cell" if pos.get("merged") else "the cell for it was not found as an empty cell in the template")
    for member, (raw, root) in roots.items():
        if root is not None:
            members[member] = template_fill._serialize_preserving_ns(raw, root)
    with zipfile.ZipFile(dst, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        for i in infos:
            zout.writestr(i.filename, members[i.filename])
    return unplaced


def check_writable(path: Path, tasks: list, fillable: bool) -> None:
    """Raises ValueError, before any request, when the kit cannot write this template."""
    ext = Path(path).suffix.lower()
    if fillable or ext in (".docx", ".xlsx") or (ext in (".txt", ".md") and all((t.get("pos") or {}).get("body") for t in tasks)):
        return
    raise ValueError("a %s template with empty answer cells cannot be written by the kit" % (ext or "plain"))


def blank_twin(src: Path, tasks: list, dest_dir: Path) -> tuple:
    """-> (twin path, {raw key: reason} of the tasks that could not be placed). Raises ValueError when the file kind cannot be written."""
    ext = src.suffix.lower()
    dst = Path(dest_dir) / src.name
    if ext == ".docx":
        return dst, _twin_docx(src, dst, tasks)
    if ext == ".xlsx":
        return dst, _twin_xlsx(src, dst, tasks)
    if ext in (".txt", ".md") and all((t.get("pos") or {}).get("body") for t in tasks):
        dst.write_text(src.read_text(encoding="utf-8", errors="replace").rstrip("\n") + "\n\n{{%s}}\n" % tasks[0]["rawkey"], encoding="utf-8")
        return dst, {}
    raise ValueError("a %s template with empty answer cells cannot be written by the kit" % (ext or "plain"))


def _own_note(it: dict) -> str:
    src, wk = str((it or {}).get("source") or "").strip(), str((it or {}).get("work") or "").strip()
    return "; ".join(x for x in (("source: " + src) if src else "", ("work: " + wk) if wk else "") if x)


def _clean_value(v) -> str:
    return str(v or "").replace("{{", "").replace("}}", "").strip()          # a value is never read back as a placeholder


def write_filled(w: dict, src_name: str, output_name: str, roots, deal_keys, paper_names, *, gated: bool, before_write=None, out_dir=None,
                 twin_root=None, keep=None, open_rows=None) -> tuple:
    """The write AFTER the work: values from the items, origins traced from the job's own scoped record (a not stated one has none), the
    kit's own DRAFT marks, stars and footnotes (the brain's own source and work beside the kit's note), the permission gate when gated.
    twin_root: a folder in the kit's own state (never the person's folders, never /tmp) for the working copy of a form with empty answer
    cells; it stays, so the record's template_path (the working copy) reads for as long as the draft can be reviewed or fixed.
    keep (a fix round): {'values': {field: value}, 'origins': {field: origin}} for the fields the loop was not asked for.
    -> (reply text, values, origins, missing task keys)."""
    from . import job_chain, review_ledger, template_fill
    unplaced, tasks = {}, w["tasks"]
    keep = keep or {}
    w["twin"] = ""
    if tasks and not tasks[0].get("fillable", True):
        # a form with empty answer cells: written through a placeholder twin of the template (see blank_twin); what cannot be placed is listed, never dropped
        if twin_root is None:
            w["unplaced"] = {t["key"]: {"value": "", "reason": "no folder for the working copy"} for t in tasks}
            return "Nothing written: there is no folder for the working copy of the form.", {}, {}, []
        twin_dir = Path(twin_root)
        try:
            twin_dir.mkdir(parents=True, exist_ok=True)
            twin, bad = blank_twin(Path(tasks[0].get("template") or src_name), tasks, twin_dir)
        except Exception as exc:  # noqa: BLE001
            shutil.rmtree(twin_dir, ignore_errors=True)
            w["unplaced"] = {t["key"]: {"value": str((w["items"].get(t["key"]) or {}).get("value") or ""), "reason": str(exc)[:160]} for t in tasks}
            return "Nothing written: %s." % str(exc)[:160], {}, {}, []
        w["twin"] = str(twin)
        src_name, roots = str(twin), [twin_dir]
        for t in tasks:
            if t["rawkey"] in bad and t.get("asked", True):
                unplaced[t["key"]] = {"value": str((w["items"].get(t["key"]) or {}).get("value") or ""), "how": str((w["items"].get(t["key"]) or {}).get("how") or ""),
                                      "source": str((w["items"].get(t["key"]) or {}).get("source") or ""), "reason": bad[t["rawkey"]]}
        tasks = [t for t in tasks if t["rawkey"] not in bad]
    w["unplaced"] = unplaced
    values, missing, notes = {}, [], {}
    for t in tasks:
        if not t.get("asked", True):
            values[t["rawkey"]] = _clean_value((keep.get("values") or {}).get(t["rawkey"]))       # a fix round: the rows the check did not hold stay as they were
            continue
        it = w["items"].get(t["key"])
        if it is None:
            values[t["rawkey"]] = ""                 # no item came back: an empty cell, named in the record and the done line
            missing.append(t["key"])
            continue
        v = _clean_value(it.get("value"))
        values[t["rawkey"]] = v if v or str(it.get("how") or "").lower() != "not stated" else job_chain.NOT_STATED
        if _own_note(it):
            notes[t["rawkey"]] = _own_note(it)
    origins = template_fill.origins_of(values, set(values))
    for t in tasks:
        if not t.get("asked", True):
            if (keep.get("origins") or {}).get(t["rawkey"]):
                origins[t["rawkey"]] = keep["origins"][t["rawkey"]]
        elif str((w["items"].get(t["key"]) or {}).get("how") or "").lower() == "not stated":
            origins[t["rawkey"]] = "none"
    a = {"template_path": src_name, "output_name": output_name, "values": values}
    review_ledger.declare_deals(deal_keys)
    template_fill.set_origins(origins)
    template_fill.set_blank_ok({k for k, v in values.items() if not v})
    template_fill.set_papers(paper_names)
    template_fill.set_made_by("job" if job_chain.talk_refill_on() else None)
    template_fill.set_item_notes(notes)
    template_fill.set_open_rows(open_rows)
    try:
        if before_write:
            before_write()
        res = job_chain._gated_fill(a, roots) if gated else template_fill.run(template_fill.NAME, a, roots=roots, out_dir=out_dir)
    finally:
        review_ledger.clear_declared()
        template_fill.set_origins(None)
        template_fill.set_blank_ok(None)
        template_fill.set_papers(None)
        template_fill.set_made_by(None)
        template_fill.set_item_notes(None)
        template_fill.set_open_rows(None)
    return res, values, origins, missing


CUT_WORDS = {"push": "the working limit was reached", "room_short": "the brain was told that room was short",
             "length_finish": "the conversation became too long for the model, so one short request finished it",
             "repeat_calls": "calls repeated three times or more were answered without running", "repeat_stop": "a call repeated six times ended the work",
             "request_timeout": "a request ran out of time", "tool_errors": "calls with bad arguments were answered in words",
             "sql_time": "a query ran too long and was stopped", "sql_rows": "a query result was cut by rows", "sql_chars": "a query result was cut by length",
             "read_chars": "a long paper was read in parts", "pictures_refused": "a picture could not be opened", "reply_length": "a reply was cut by length"}


def cut_say(cuts: dict, stop: str) -> str:
    """The cuts of a run in plain words, for the done line (empty when none)."""
    parts = [CUT_WORDS.get(k, k) + ((" (%d)" % v) if isinstance(v, int) and v > 1 else "") for k, v in sorted(cuts.items()) if k not in ("push_replies", "no_tool_reply")]
    return (" Cut: %s%s." % ("; ".join(parts), (" (stopped at: %s)" % stop) if stop and stop != "finished" else "")) if parts else ""


def fix_round_args(args: dict) -> dict:
    """The args of a fill job the system starts to fix a held draft: marked fix_round, and the goal of the open-loop job that made the draft
    (read from its record), never the words of any turn."""
    out = dict(args, fix_round=True)
    try:
        from . import job_chain, local_docs, template_fill
        src, err = local_docs.resolve_readable_file(job_chain.template_of(args), roots=job_chain._roots(args))
        if src is None or err:
            return out
        best, best_t = "", -1.0
        for p in sorted(template_fill.output_dir().glob("*.review.json")):
            try:
                rec = json.loads(p.read_text(encoding="utf-8"))
                if Path(job_chain.rec_template(rec)).resolve() == src.resolve() and (rec.get("open_loop") or {}).get("goal") and float(rec.get("made_at") or 0) > best_t:
                    best, best_t = str(rec["open_loop"]["goal"]), float(rec.get("made_at") or 0)
            except (OSError, ValueError, TypeError):
                continue
        if best:
            out["goal"] = best
    except Exception:  # noqa: BLE001
        pass
    return out


FULL_KEYS = ("value", "how", "source", "work")


def full_items_path(draft: Path) -> Path:
    """The whole answers of a draft, beside its record (the record keeps a short form of each): what the check compares and rewrites from."""
    from . import review_call
    return review_call.record_path(Path(draft)).with_name(Path(draft).stem + ".open-items.json")


def save_full_items(draft: Path, w: dict) -> None:
    items = {t["rawkey"]: {k: str((w["items"].get(t["key"]) or {}).get(k) or "") for k in FULL_KEYS} for t in w["tasks"] if w["items"].get(t["key"])}
    p = full_items_path(draft)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(items, indent=1), encoding="utf-8")
    os.replace(tmp, p)


def load_full_items(draft: Path) -> dict | None:
    try:
        d = json.loads(full_items_path(draft).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def _patch_record(wr: dict, w: dict, goal: str, src: Path, extra=None) -> None:
    """The written draft's record names the person's own template (source_template) beside the working copy it was made through, and keeps
    the goal and each item's own how / source / work."""
    from . import review_call
    path = Path(str(wr.get("out_dir") or "")) / str(wr.get("name") or "")
    rec = review_call.load_record(path)
    if not rec:
        return
    if w.get("twin"):
        rec["source_template"] = str(src)
        rec["working_copy"] = w["twin"]
    rec["open_loop"] = {"goal": goal[:2000], "stop": w["summary"].get("stop"), "cuts": w["summary"].get("cuts"),
                        "items": {t["rawkey"]: {k: str((w["items"].get(t["key"]) or {}).get(k) or "")[:600] for k in ("value", "how", "source", "work")}
                                  for t in w["tasks"] if w["items"].get(t["key"])}}
    rec["open_loop"]["template"] = str(src)
    asked = [t["rawkey"] for t in w["tasks"] if t.get("asked", True)]
    if len(asked) != len(w["tasks"]):
        rec["open_loop"]["asked"] = asked                       # a fix round: the check holds these rows only and keeps the others as they are
    if w.get("unplaced"):
        rec["open_loop"]["unplaced"] = sorted({t["rawkey"] for t in w["tasks"] if t["key"] in w["unplaced"]})
    try:
        rec["open_loop"]["sha256"] = sha_of(path)               # what the file held when this job wrote it: the check touches no other file
    except OSError:
        pass
    rec["open_loop"].update({k: v for k, v in (extra or {}).items() if v is not None})       # what the check after the work needs to make the second pass
    review_call._save_record(path, rec)
    try:
        save_full_items(path, w)
    except OSError as exc:
        import logging
        logging.getLogger(__name__).warning("open loop: the whole answers of %s were not saved (%s)", path.name, type(exc).__name__)
        try:
            rec = review_call.load_record(path) or rec
            rec["open_loop"]["whole_answers_saved"] = False       # the check will say so and stop, never rewrite a short value
            review_call._save_record(path, rec)
        except Exception:  # noqa: BLE001
            pass


def run(job: dict, queue=None) -> dict:
    """The job's one step at CRISSA_JOB_OPEN_LOOP = 1: -> {'result', 'line'} like job_chain.step_fill."""
    from . import helpers_call, job_chain, job_queue, local_docs, review_ledger, template_fill
    jid, args = job["id"], job.get("args") or {}
    template = job_chain.template_of(args)
    roots = job_chain._roots(args)
    src, err = local_docs.resolve_readable_file(template, roots=roots)
    if err or src is None:
        raise job_chain.ChainStop("The template could not be read: %s" % str(err)[:140])
    ts, _text, form, fillable = read_template(src, roots)       # a form with empty answer cells is written through a placeholder twin (write_filled)
    try:
        check_writable(src, ts, fillable)
    except ValueError as exc:
        raise job_chain.ChainStop("The template could not be filled: %s." % str(exc)[:140])
    only, keep = None, None
    if args.get("fix_round"):                                   # a fix round: the loop is asked for the held rows only (keys); the rest stays as it was
        try:
            h = job_chain.held_draft(args, template, roots, [t["key"] for t in ts])
        except Exception:  # noqa: BLE001
            h = None
        if h and h.get("named"):
            only, keep = list(h["named"]), {"values": h.get("held") or {}, "origins": h.get("origins") or {}}
            wc = str((h.get("rec") or {}).get("working_copy") or "")
            if wc and not Path(wc).exists():
                raise job_chain.ChainStop(GONE_SAY % "fixed")
    paths, refused = [], []
    for d in job_chain.job_papers(args):
        p, e = local_docs.resolve_readable_file(d, roots=roots, read_outputs=True)
        if p is not None and not e and own_output(p):
            refused.append("%s: a file this kit wrote is never a paper" % d)
        else:
            (paths.append(p) if (p is not None and not e) else refused.append("%s: %s" % (d, str(e)[:80])))
    if not paths:
        raise job_chain.ChainStop("The papers could not be read, so the %s was not filled." % job_chain.template_title(args))
    url, model = helpers_call.brain_endpoint()                      # loopback only, or it raises
    goal = str(args.get("goal") or "").strip() or "Fill the %s from the papers given." % job_chain.template_title(args)
    gate = queue.gate_wait if (queue is not None and hasattr(queue, "gate_wait")) else None
    from . import brain_signal

    def before():
        if gate:
            gate("open loop")

    def post(body, timeout=None):
        with brain_signal.working("job"):
            return post_json(url, body, timeout)

    note_open = make_note_open()

    def note_read(p, text):
        review_ledger.note_read({"path": str(p)}, text or "ok")

    lim = float(job.get("limit_s") or job_queue.DEFAULT_LIMIT_S)
    used0 = max(0.0, time.time() - float(job.get("started") or time.time()) - float(job.get("waited_s") or 0))
    budget = DEADLINE_SHARE * lim - used0                                   # working time left: the person's own waiting is not counted
    cancelled = (lambda: job_queue.is_cancelling(job)) if hasattr(job_queue, "is_cancelling") else None
    with review_ledger.scoped():
        w = work(papers_paths=paths, template_paths=[src], goal=goal, url=url, model=model, post=post, before=before, budget_s=budget,
                 waited=job_queue.waited_total, roots=roots, run_calc=_calc_runner(True), note_open=note_open, note_read=note_read,
                 is_cancelled=cancelled, only_keys=only)

        def before_write():
            if not job_queue.begin_write(jid):
                raise job_chain.ChainStop("cancelled before the write")
        res, values, origins, missing = write_filled(w, template, job_chain.output_name(args), roots, job_chain._deal_keys(args),
                                                     job_chain.job_papers(args), gated=True, before_write=before_write,
                                                     twin_root=job_chain._twins_dir() / str(jid), keep=keep)
        fields = [t["rawkey"] for t in w["tasks"]]
    wr = template_fill.take_written()
    try:
        (job_queue.note_written(jid, str(wr.get("name") or "")) if wr else job_queue.clear_written(jid))
    except Exception:  # noqa: BLE001
        pass
    if not wr:
        raise job_chain.ChainStop("The template could not be filled: %s" % re.sub(r"\s+", " ", res)[:160])
    unplaced = w.get("unplaced") or {}
    summ = dict(w["summary"], refused=refused, written=wr.get("name"), form=form, road="open_loop",
                items={t["rawkey"]: {k: str((w["items"].get(t["key"]) or {}).get(k) or "")[:600] for k in ("how", "source", "work")}
                       for t in w["tasks"] if w["items"].get(t["key"])},
                **({"unplaced": unplaced} if unplaced else {}), **({"fix_round_keys": only} if only else {}))
    d = job_chain._load(jid)
    d["open_loop"] = summ
    d["values"], d["written"], d["origins"] = values, wr, origins
    job_chain._store(jid, d)
    try:
        ok_names = {r[0] for r in w["papers"].rows}                         # only a paper that was read (the intake refused none of these)
        _patch_record(wr, w, goal, src, extra={"papers": [str(p) for p in paths if p.name in ok_names], "roots": [str(r) for r in roots] if roots else None,
                                               "output_name": job_chain.output_name(args), "deal_keys": list(job_chain._deal_keys(args) or []),
                                               "paper_names": list(job_chain.job_papers(args)), "twin_root": str(job_chain._twins_dir() / str(jid))})
    except Exception:  # noqa: BLE001
        pass
    queued = ""
    try:
        from . import judge_call, open_loop_check, review_call
        if review_call.loop_on() and judge_call.on():
            queued = open_loop_check.enqueue(wr["name"], wr["out_dir"]) or ""      # the check after the work: a second blind pass (the row review is not for this road)
    except Exception:  # noqa: BLE001
        queued = ""
    try:                                                    # the work page is told where the check stands; the check's job joins the same sheet
        from . import open_loop_check
        if queued:
            job_queue.work("link", jid, other=queued)
        open_loop_check.to_page(jid, wr["name"], "pending" if queued else "not_made", "" if queued else "the check could not be queued")
    except Exception:  # noqa: BLE001
        pass
    name = job_chain.template_title(args)
    n_ns = sum(1 for v in values.values() if v == job_chain.NOT_STATED)
    miss_say = (", %d left empty because the brain gave no item (%s)" % (len(missing), ", ".join(missing[:8]))) if missing else ""
    if unplaced:
        miss_say += ", %d answers could not be placed in the form and are in the job's record (%s)" % (len(unplaced), ", ".join(list(unplaced)[:8]))
    cut_line = cut_say(w["summary"]["cuts"], w["summary"]["stop"])
    line = "Done: the %s is filled as a draft%s%s; %s.%s" % (
        name, (", %d of %d fields said Not stated" % (n_ns, len(fields))) if n_ns else "", miss_say,
        "the checker is on it" if queued else "the checker could not be queued, so it stays a draft", cut_line)
    return {"result": "Wrote %s (%d of %d fields filled, %d Not stated%s); checker job %s.%s" % (
        wr["name"], len(fields) - len(missing) - n_ns - len(unplaced), len(fields), n_ns, miss_say, queued or "not queued", cut_line), "line": line}
