"""b31 12-27 (CRISSA_PROJECT_FOLDER_FACTS, S100 part A): EVERY file of the open project, each with one line of what the file IS, read from the file by code.

Why (his first live try of the legal demo, 12-27): every file list the brain saw stopped at six names (the project note) or five (the open
answer); the firm's checklist was file 7, so the brain asked 'What checklist are you referring to?' twice. A name tells the brain little
and the kit knows more: this module reads each file once and says what is in it, as FACTS (never advice, never which answer to give).

A kind line is built from the file itself, never from its name, and holds only what the kit DERIVES (S100 mend 1 point 4: no first line, title,
sheet name, header or line under a table: no word of the document reaches the system message):
  Excel   'Excel workbook, 2 sheets; sheet 1: 14 rows below a header row, 4 columns; sheet 2: ...; 12 KB; modified 2026-12-20'
  Word    'Word document, about 710 words, 2 tables; ...'   PDF 'PDF, 2 pages' (a scan: 'no text layer on its first page (a scan)')
  text    'text, 12 lines, about 90 words'   table 'table (CSV), 40 rows, 5 columns'   template: '... template with 42 places to fill'
  other   'could not be read: <why>' / 'a .xyz file, not a kind the kit reads'
Cached by path + size + mtime. THE TURN'S PATH reads nothing (mode 1: the cache only, inside 50 ms, the rest named and counted as not yet read;
mode report: the would-be text is built by one background worker after the turn). A bound on the characters of one list; the files that do
not fit are listed BY NAME ONLY, and past a second bound the count and 'list_documents shows them': nothing is dropped.
Office: file names and contents are not touched: a count by file type only (the extension; no file is opened).

CRISSA_PROJECT_FOLDER_FACTS: 0 = off (the note and the open answer as before, to the character); report (shipped) = as before, and the bridge log
row 'project_folder_facts_would' holds what the text would be; 1 = the brain reads the new text. Nothing leaves the machine; nothing is written."""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import threading
import time
import zipfile
from pathlib import Path

FACTS_ENV = "CRISSA_PROJECT_FOLDER_FACTS"
ENV = FACTS_ENV
NOTE_MAX_CHARS = 3800          # the per-turn note's list
OPEN_MAX_CHARS = 9000          # the project tool's open answer (asked for, so it may hold more)
LINE_MAX = 460                 # one file's line
FIRST_LINE_MAX = 90
HEADER_CELLS = 8
HEADER_CELL_MAX = 40
SHEET_ROWS_READ = 300          # a sheet's rows are counted up to here ('300 or more')
BIG_FILE_BYTES = 8 * 1024 * 1024
TIME_BUDGET_S = 6.0            # one list's reading time; files not yet read say so and are read on the next turn
CACHE_MAX = 600
_OFF = ("0", "off", "false", "no", "")
_LOCK = threading.Lock()
_CACHE: dict = {}
_LOGGED: dict = {}
_LOG = {"fn": None}


def set_log(fn) -> None:
    """The bridge's own log writer (one 'project_folder_facts_would' row per distinct would-be text); None = no log."""
    _LOG["fn"] = fn


def reset() -> None:
    """Tests: what is held in memory goes, and the log writer with it."""
    wait_idle(5.0)
    _LOG["fn"] = None
    with _LOCK:
        _CACHE.clear()
        _LOGGED.clear()
        _LISTS.clear()


def mode(env=None) -> str:
    """'0' | 'report' | '1' (CRISSA_PROJECT_FOLDER_FACTS, default report)."""
    e = os.environ if env is None else env
    v = str(e.get(FACTS_ENV, "report")).strip().lower()
    if v in _OFF:
        return "0"
    return "1" if v in ("1", "true", "yes", "on") else "report"


# ---------------------------------------------------------------- the files of a folder

def all_files(d: Path) -> list:
    """[(rel, path, size, mtime_ns)] of every file in the folder, fenced as list_documents fences (no hidden item, no blocked or secret-like
    name, no link out), the kinds the kit does not read included. Sorted by path. [] on trouble."""
    from . import local_docs
    out = []
    try:
        root = d.resolve()
        if not root.is_dir():
            return []
        stack, scanned = [(root, 0)], 0
        while stack and scanned < local_docs.LIST_MAX_SCAN:
            cur, depth = stack.pop()
            try:
                entries = sorted(cur.iterdir(), key=lambda p: p.name)
            except OSError:
                continue
            for e in entries:
                scanned += 1
                if e.name.startswith("."):
                    continue
                try:
                    res = e.resolve(strict=True)
                    rel = res.relative_to(root)
                except (OSError, ValueError):
                    continue
                if local_docs._is_blocked_path(res) or local_docs._skill_secret(res):
                    continue
                if res.is_dir():
                    if depth < local_docs.LIST_MAX_DEPTH and not e.is_symlink():
                        stack.append((res, depth + 1))
                    continue
                if not res.is_file():
                    continue
                try:
                    st = res.stat()
                except OSError:
                    continue
                out.append((str(rel), res, st.st_size, st.st_mtime_ns))
    except Exception:  # noqa: BLE001
        return out
    out.sort(key=lambda r: r[0].lower())
    return out


# ---------------------------------------------------------------- one file's line

def _clip(s: str, n: int) -> str:
    s = " ".join(str(s or "").split()).replace('"', "'")
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def _first_line(text: str) -> str:
    for ln in str(text or "").splitlines():
        ln = ln.strip()
        if len(ln) >= 2:
            return _clip(ln, FIRST_LINE_MAX)
    return ""


def _n(n: int, word: str) -> str:
    return "%d %s%s" % (n, word, "" if n == 1 else "s")


def _fields(p: Path) -> int:
    """The template tool's own count of {{places}} in the file (a read; nothing is written); 0 when none or not a kind it fills."""
    try:
        from . import template_fill
        if p.suffix.lower() not in template_fill.TEMPLATE_EXT or p.stat().st_size > 2_000_000:
            return 0
        fill = template_fill._fill_docx if p.suffix.lower() == ".docx" else (
            template_fill._fill_xlsx if p.suffix.lower() == ".xlsx" else template_fill._fill_text)
        return len(fill(p, None, {})[0])
    except Exception:  # noqa: BLE001
        return 0


def _tpl(p: Path, fields: int) -> str:
    return "template with %s to fill" % _n(fields, "place") if fields else ""


def _xlsx_line(p: Path, size: int) -> str:
    """Counts only (S100 mend 1 point 4): no sheet name, no header, no title and no line under a table, so no word of the document is copied."""
    from . import local_docs
    if size > BIG_FILE_BYTES:
        return "Excel workbook (too large to open for this line)"
    f = _fields(p)
    with zipfile.ZipFile(p, "r") as zf:
        entries = local_docs._xlsx_sheet_entries(zf)
        if not entries:
            return "Excel workbook with no sheet"
        shared = local_docs._xlsx_shared_strings(zf)
        parts = []
        for i, (sname, member) in enumerate(entries[:4]):
            rows = local_docs._xlsx_parse_sheet(zf, member, shared, max_rows=SHEET_ROWS_READ, sheet_name=sname)
            cells = [[c for c in r if str(c).strip()] for r in rows]
            cells = [r for r in cells if r]
            if not cells:
                parts.append("sheet %d empty" % (i + 1))
                continue
            h = next((k for k, r in enumerate(cells[:8]) if len(r) >= 2), 0)       # the header row: the first row of two cells or more
            n = len(cells) - h
            below = max(0, n - 1)
            cnt = "%s row%s below a header row" % ("%d or more" % (SHEET_ROWS_READ - 1) if n >= SHEET_ROWS_READ else below, "" if below == 1 else "s")
            parts.append("sheet %d: %s, %s" % (i + 1, cnt, _n(max(len(r) for r in cells[h:h + 8]), "column")))
        more = len(entries) - 4
    lead = "Excel " + (_tpl(p, f) if f else "workbook") + ", %s" % _n(len(entries), "sheet")
    return lead + "; " + "; ".join(parts) + ("; %s more not counted" % _n(more, "sheet") if more > 0 else "")


def _docx_line(p: Path, size: int) -> str:
    from . import local_docs
    if size > BIG_FILE_BYTES:
        return "Word document (too large to open for this line)"
    text, meta = local_docs.read_docx(p)
    words = len(text.split())
    f = _fields(p)
    bits = ["Word " + (_tpl(p, f) if f else "document"), "about %d words" % words]
    if meta.get("tables"):
        bits.append(_n(int(meta["tables"]), "table"))
    return ", ".join(bits)


def _pdf_line(p: Path, size: int) -> str:
    from . import local_docs
    pages = local_docs._pdf_pages_pdfinfo(p)
    exe = shutil.which("pdftotext")
    has_text = None
    if exe:
        try:
            r = subprocess.run([exe, "-f", "1", "-l", "1", "-layout", str(p), "-"], capture_output=True, text=True, timeout=8)
            if r.returncode == 0:
                has_text = bool(r.stdout.strip())
        except (OSError, subprocess.SubprocessError):
            pass
    if pages is None and has_text is None:
        raise ValueError("the PDF did not open")
    head = "PDF" + (", %s" % _n(pages, "page") if pages else "")
    if has_text is False:
        return head + ", no text layer on its first page (a scan)"
    return head


def _text_line(p: Path, size: int) -> str:
    raw = p.read_text(encoding="utf-8", errors="replace")[:2_000_000]
    f = _fields(p)
    return "%s, %s, about %d words" % ("text " + _tpl(p, f) if f else "text", _n(len(raw.splitlines()), "line"), len(raw.split()))


def _table_line(p: Path, size: int) -> str:
    from . import local_docs
    _t, meta = local_docs.read_csv_file(p, list_only=True)
    raw = p.read_text(encoding="utf-8", errors="replace")[:20000].splitlines()
    delim = "\t" if p.suffix.lower() == ".tsv" else ","
    cols = len([c for c in (raw[0].split(delim) if raw else []) if c.strip()])
    f = _fields(p)
    return "%s (%s), %s%s" % ("table" if not f else "table " + _tpl(p, f), p.suffix.lower().lstrip(".").upper(), _n(int(meta.get("rows", 0)), "row"),
                            (", %s" % _n(cols, "column")) if cols else "")


def _pptx_line(p: Path, size: int) -> str:
    from . import local_docs
    _t, meta = local_docs.read_pptx(p, list_only=True)
    return "slide deck, %s" % _n(int(meta.get("slides", 0)), "slide")


def _kind(p: Path, size: int) -> str:
    ext = p.suffix.lower()
    if ext == ".xlsx":
        return _xlsx_line(p, size)
    if ext == ".docx":
        return _docx_line(p, size)
    if ext == ".pdf":
        return _pdf_line(p, size)
    if ext in (".csv", ".tsv"):
        return _table_line(p, size)
    if ext == ".pptx":
        return _pptx_line(p, size)
    if ext in (".txt", ".md", ".json", ".yaml", ".yml"):
        return _text_line(p, size)
    if ext == ".xls":
        return "old-format Excel workbook (.xls); its contents are not read for this line"
    return "a %s file, not a kind the kit reads" % (ext or "no-extension")


def _size_date(size: int, mtime_ns: int) -> str:
    """Size and date: facts the kit derives from the file system."""
    try:
        from . import local_docs
        return "; %s; modified %s" % (local_docs._fmt_size(size), time.strftime("%Y-%m-%d", time.localtime(mtime_ns / 1e9)))
    except Exception:  # noqa: BLE001
        return ""


def cached_line(p: Path, size: int, mtime_ns: int):
    """The line if it is already read (no reading here); None when not."""
    with _LOCK:
        return _CACHE.get((str(p), size, mtime_ns))


def kind_line(p: Path, size: int, mtime_ns: int, *, budget: dict | None = None) -> str:
    """The one-line kind of a file, cached by path + size + mtime. Never raises. A line that could not be made inside the list's time budget
    is said so and is not cached (the next turn reads it)."""
    key = (str(p), size, mtime_ns)
    with _LOCK:
        hit = _CACHE.get(key)
    if hit is not None:
        return hit
    if budget is not None and time.monotonic() > budget["until"]:
        budget["late"] = budget.get("late", 0) + 1
        return "not read yet (the list is long); it is read on the next turn"
    try:
        line = _kind(p, size) + _size_date(size, mtime_ns)
        if len(line) > LINE_MAX:
            line = line[: LINE_MAX - 1].rstrip() + "…"
    except zipfile.BadZipFile:
        line = "could not be read: the file is not a valid %s file" % (p.suffix.lower().lstrip(".") or "document")
    except Exception as exc:  # noqa: BLE001
        why = _clip(str(exc) or type(exc).__name__, 80)
        line = "could not be read: %s" % why
    with _LOCK:
        if len(_CACHE) >= CACHE_MAX:
            _CACHE.clear()
        _CACHE[key] = line
    return line


# ---------------------------------------------------------------- the list

_TYPE = {".xlsx": "Excel workbook", ".xls": "Excel workbook", ".docx": "Word document", ".pdf": "PDF", ".csv": "table", ".tsv": "table",
         ".txt": "text file", ".md": "text file", ".pptx": "slide deck", ".json": "data file", ".yaml": "data file", ".yml": "data file"}


def office_line(files: list) -> str:
    """Office: a count by file type from the extension alone; no file is opened and no name or word of a file is given."""
    counts: dict = {}
    for rel, p, _s, _m in files:
        t = _TYPE.get(p.suffix.lower(), "other file")
        counts[t] = counts.get(t, 0) + 1
    bits = ["%d %s%s" % (n, t, "" if n == 1 else ("es" if t.endswith("s") else "s")) for t, n in sorted(counts.items())]
    return "Its files (%d), by type only: %s." % (len(files), ", ".join(bits) if bits else "none")


NAMES_MAX_CHARS = 2500         # the names-only part of an over-long list; past it the count and where to ask


def _names_part(rest: list, rule: str) -> str:
    """The files that did not fit under the line bound, BY NAME ONLY (never dropped, never 'and N more'); past a second bound, the count and
    where the rest can be listed."""
    if not rest:
        return ""
    names = ", ".join(r[0] for r in rest)
    if len(names) <= NAMES_MAX_CHARS:
        return "\nNot described here (names only, %d file%s): %s" % (len(rest), "" if len(rest) == 1 else "s", names)
    return "\n%d more files are in the folder, not described or named here; %s" % (len(rest), rule)


def _block(files: list, cap: int, rule: str, *, read_only: bool = False, deadline: float | None = None) -> tuple:
    """(text, described, unread): 'Its files (N):' then one line per file while they fit under cap characters, then the rest by name only.
    read_only = the turn path: a line is used only if it is cached (a file not yet read says so, as a fact) and the deadline is never passed."""
    budget = {"until": time.monotonic() + TIME_BUDGET_S}
    head = "Its files (%d):" % len(files)
    lines, used, described, unread = [], len(head), 0, 0
    idx = 0
    for idx, (rel, p, size, mt) in enumerate(files):
        if read_only:
            if deadline is not None and time.monotonic() > deadline:
                break
            c = cached_line(p, size, mt)
            if c is None:
                unread += 1
            body = c if c is not None else "not read yet"
        else:
            body = kind_line(p, size, mt, budget=budget)
        ln = "\n- %s: %s" % (rel, body)
        if used + len(ln) > cap and described >= 1:
            break
        lines.append(ln)
        used += len(ln)
        described += 1
    else:
        idx = len(files)
    rest = files[described:]
    text = head + "".join(lines) + _names_part(rest, rule)
    if unread:
        text += "\n%d of these %d files are not read yet (the kit is reading them); their lines come on a later turn." % (unread, len(files))
    return text, described, unread


def note_text(d: Path, office: bool) -> str:
    """The per-turn note's file part ('' for a folder with no file). Reads the files (the background worker and the tests call this)."""
    files = all_files(d)
    if not files:
        return ""
    if office:
        return office_line(files)
    return _block(files, NOTE_MAX_CHARS, "list_documents shows them.")[0]


def note_for_turn(d: Path, office: bool) -> str:
    """THE TURN'S PATH (mode 1): from what is cached only, inside NOTE_BUDGET_S; a file not yet read is named and counted as a fact, and the
    background worker is started to read it. Nothing is read here."""
    t0 = time.monotonic()
    key = str(d)
    with _LOCK:
        got = _LISTS.get(key)
    if office:
        files = got["files"] if got else None
        warm(d, office=True)
        return office_line(files) if files else ""
    if got is None or time.monotonic() - got["at"] > LIST_REFRESH_S:
        warm(d)
    if got is None:
        return "Its files: the kit is listing them now; list_documents shows them."
    if not got["files"]:
        return ""
    return _block(got["files"], NOTE_MAX_CHARS, "list_documents shows them.", read_only=True, deadline=t0 + NOTE_BUDGET_S)[0]


def open_text(d: Path, office: bool = False) -> str:
    """The project tool's open answer's file part, for the brain (the tool's own path: asked for, so it reads)."""
    files = all_files(d)
    if not files:
        return ""
    with _LOCK:
        _LISTS[str(d)] = {"files": files, "at": time.monotonic()}
    if office:
        return office_line(files)
    return _block(files, OPEN_MAX_CHARS, "list_documents with a query names any of them.")[0]


# ---------------------------------------------------------------- the background worker (S100 mend 1 point 3)
NOTE_BUDGET_S = 0.05           # the turn's own time for the list (cache only)
LIST_REFRESH_S = 10.0          # a folder's list is looked at again in the background when it is older than this
WARM_BUDGET_S = 20.0
_LISTS: dict = {}
_WORKER = {"busy": False}


def _lower() -> None:
    """The worker thread runs at nice 10 (no core is named: the worker is a thread inside the bridge)."""
    try:
        os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 10)
    except Exception:  # noqa: BLE001
        pass


def _submit(fn, *args) -> bool:
    """One job at a time: a job asked for while one runs is dropped (the next turn asks again). True = started."""
    with _LOCK:
        if _WORKER["busy"]:
            return False
        _WORKER["busy"] = True

    def run():
        try:
            _lower()
            fn(*args)
        except Exception:  # noqa: BLE001
            pass
        finally:
            with _LOCK:
                _WORKER["busy"] = False
    threading.Thread(target=run, name="folder-facts-worker", daemon=True).start()
    return True


def _warm_job(d: Path, office: bool) -> None:
    files = all_files(d)
    with _LOCK:
        _LISTS[str(d)] = {"files": files, "at": time.monotonic()}
    if office:
        return
    budget = {"until": time.monotonic() + WARM_BUDGET_S}
    for _rel, p, size, mt in files:
        kind_line(p, size, mt, budget=budget)


def warm(d: Path, office: bool = False) -> bool:
    """List the folder and read every file's line in the background (when a project opens, when its list is old)."""
    return _submit(_warm_job, d, office)


def wait_idle(timeout: float = 10.0) -> bool:
    """Tests: wait for the worker."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        with _LOCK:
            if not _WORKER["busy"]:
                return True
        time.sleep(0.01)
    return False


def _report_job(where: str, d: Path, office: bool, old: str, opened: bool) -> None:
    files = all_files(d)
    if not files:
        return
    new_files = office_line(files) if office else _block(files, OPEN_MAX_CHARS if opened else NOTE_MAX_CHARS, "list_documents shows them.")[0]
    new = (old.split(" Its files: ")[0] + " " + new_files) if where == "note" else (old + "\n" + new_files)
    report(where, d.name, old, new, 0 if office else len(files))


def report_async(where: str, d: Path, office: bool, old: str, opened: bool = False) -> bool:
    """(report mode) The would-be text is built AFTER the turn's path, by the one worker, and logged; the turn waits for nothing."""
    return _submit(_report_job, where, d, office, old, opened)


# ---------------------------------------------------------------- report

def report(where: str, project: str, old: str, new: str, files: int) -> None:
    """(report mode) One bridge-log row with the text the brain WOULD have read, once per distinct text. Never raises, never changes a turn."""
    try:
        fn = _LOG["fn"]
        if fn is None:
            return
        key = (where, project, hashlib.sha1(new.encode("utf-8", "replace")).hexdigest())
        with _LOCK:
            if key in _LOGGED:
                return
            if len(_LOGGED) > 200:
                _LOGGED.clear()
            _LOGGED[key] = 1
        fn({"event": "project_folder_facts_would", "where": where, "project": project, "files": files,
            "chars_old": len(old), "chars_new": len(new), "text": new[:9000]})
    except Exception:  # noqa: BLE001
        pass
