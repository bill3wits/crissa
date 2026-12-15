"""Local document readers: PDF, Excel (.xlsx), Word (.docx), and plain text (build 29 tools pack).

ZERO third-party Python dependencies for .docx and .xlsx (pure stdlib zipfile + xml.etree.ElementTree,
Apache-2.0 clean). PDF extraction uses system `pdftotext` / `pdfinfo` (poppler-utils, invoked as an
external subprocess, never imported/linked) with optional fallback to `pypdf` (BSD-3-Clause) if installed.

SECURITY:
  - Only the identified User may call `read_document` (same `note_asker(level, user_voice)` gate as
    `update_item_call.py`; guests, silent turns, or unnoted turns are refused).
  - Strict allowlist confinement (D-1): default allowed root is ONE folder (`<HOME>/documents`, created
    on first use) plus any folders explicitly listed in `CRISSA_DOCS_ROOTS` — NEVER the whole home
    folder. A secondary blocklist still refuses sensitive dot-directories (`.ssh`, `.gnupg`, `.aws`,
    `.kube`, `.config/gh`, `.env`, etc.) and symlink escapes.
  - Hard byte / capped streaming ZIP decompression (`zf.open(m).read(MAX+1)`, D-3) and a single output
    character cap (`HARD_MAX_CHARS = 8000`, D-2) where the truncation notice always survives.
  - Dark behind `CRISSA_LOCAL_DOCS=1` until proved on real documents and enabled in defaults.
"""
from __future__ import annotations

import csv
import datetime
import io
import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from . import xlsx_fresh
from .home import HOME

NAME = "read_document"
LIST_NAME = "list_documents"
NAMES = (NAME, LIST_NAME)
SWITCH_ENV = "CRISSA_LOCAL_DOCS"
ROOTS_ENV = "CRISSA_DOCS_ROOTS"
OUT_DIR_ENV = "CRISSA_TEMPLATE_OUT_DIR"
USER_LEVELS = ("bau", "allow", "legacy")
LIST_MAX_DEPTH = 4
LIST_MAX_SCAN = 2000

SUPPORTED_EXT = (".pdf", ".xlsx", ".docx", ".csv", ".tsv", ".txt", ".md", ".json", ".yaml", ".yml")
MAX_FILE_BYTES = 50 * 1024 * 1024        # 50 MiB file cap
MAX_XML_BYTES = 25 * 1024 * 1024         # 25 MiB per XML member inside zip (zip-bomb guard)
DEFAULT_MAX_CHARS = 8000
HARD_MAX_CHARS = 8000
PDF_TIMEOUT_S = 20.0

BLOCKED_SEGMENTS = frozenset({
    ".ssh", ".gnupg", ".gpg", ".aws", ".azure", ".kube", ".docker",
    ".netrc", ".npmrc", ".pypirc", ".git-credentials",
})
BLOCKED_SUBPATHS = (
    (".config", "gh"),
    (".config", "gcloud"),
)

TOOL = {
    "type": "function",
    "function": {
        "name": NAME,
        "description": (
            "Read a local document on this computer: PDF (.pdf), Excel (.xlsx), Word (.docx), "
            "CSV/TSV, or plain text/Markdown. Use sheet (for .xlsx) or page_start/page_end (for .pdf) "
            "to inspect a specific sheet or page range, or list_only=true to see the sheet names / "
            "page count first. Works only for the identified User."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Path to the local file (inside <HOME>/documents or configured CRISSA_DOCS_ROOTS)"},
                "sheet": {"type": "string", "description": "Optional (.xlsx): sheet name or 1-based sheet number"},
                "page_start": {"type": "integer", "description": "Optional (.pdf): first page (1-based)"},
                "page_end": {"type": "integer", "description": "Optional (.pdf): last page (1-based, inclusive)"},
                "list_only": {"type": "boolean", "description": "Optional: return only document metadata (sheet names / page count / size)"},
                "max_chars": {"type": "integer", "description": "Optional: max characters to return (default 8000, cap 8000)"},
            },
            "required": ["path"],
        },
    },
}
GLOSS = "read_document, list_documents (list and read local PDF, Excel .xlsx, Word .docx, CSV or text files)"

LIST_TOOL = {
    "type": "function",
    "function": {
        "name": LIST_NAME,
        "description": (
            "List readable local files inside the allowlisted documents folder (<HOME>/documents plus any "
            "configured CRISSA_DOCS_ROOTS) and/or the single template output folder (<HOME>/outputs), "
            "sorted newest first. Use this before read_document or fill_template when you do not know the "
            "exact filename. Works only for the identified User."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "folder": {
                    "type": "string",
                    "enum": ["documents", "outputs", "all"],
                    "description": "Which allowlisted area to list (default 'documents')",
                },
                "query": {
                    "type": "string",
                    "description": "Optional case-insensitive filename/extension filter (e.g. 'harbor' or '.xlsx')",
                },
                "path": {
                    "type": "string",
                    "description": "Optional: a folder to list instead (only when the file skill is on; the home folder and the data drive, no hidden folders)",
                },
            },
            "required": [],
        },
    },
}

_ASKER = {"level": None, "voice": False}

# WORK ON SCREEN (build 29 part P): the structured detail of the last call, handed to the bridge's step event so the
# sheet never scrapes prose. Filled only while CRISSA_WORK_ON_SCREEN is on; the return string is never touched.
LAST_DETAIL: dict = {}
WORK_TEXT_CAP = 6000


def _detail_on() -> bool:
    return str(os.environ.get("CRISSA_WORK_ON_SCREEN", "0")).strip().lower() in ("1", "true", "yes", "on")


def take_detail() -> dict:
    d = dict(LAST_DETAIL)
    LAST_DETAIL.clear()
    return d


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(SWITCH_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def tools() -> list:
    return [TOOL, LIST_TOOL] if on() else []


def handles(name: str) -> bool:
    return on() and str(name or "") in NAMES


def note_asker(level, user_voice) -> None:
    """Called by the bridge on every turn: who is asking."""
    _ASKER["level"], _ASKER["voice"] = level, bool(user_voice)


def _is_user() -> bool:
    return _ASKER["level"] in USER_LEVELS and bool(_ASKER["voice"])


def default_docs_dir() -> Path:
    """Default single allowlisted documents folder (<HOME>/documents), created on first use (D-1)."""
    d = Path(HOME).expanduser() / "documents"
    d.mkdir(parents=True, exist_ok=True)
    return d.resolve()


def _allowed_roots(env=None) -> list[Path]:
    """Strict allowlist (D-1): <HOME>/documents plus any folders listed in CRISSA_DOCS_ROOTS. Never whole $HOME."""
    e = os.environ if env is None else env
    out: list[Path] = []
    try:
        out.append(default_docs_dir())
    except OSError:
        pass
    raw = str(e.get(ROOTS_ENV) or "").strip()
    if raw:
        for part in raw.split(os.pathsep):
            if not part.strip():
                continue
            p = Path(part).expanduser().resolve()
            if p not in out:
                out.append(p)
    return out


def _is_blocked_path(resolved: Path) -> str | None:
    parts = resolved.parts
    for seg in parts:
        if seg in BLOCKED_SEGMENTS:
            return f"refused: path touches protected folder or file '{seg}'"
    for sub in BLOCKED_SUBPATHS:
        n = len(sub)
        for i in range(len(parts) - n + 1):
            if parts[i:i + n] == sub:
                return f"refused: path touches protected folder '{'/'.join(sub)}'"
    if resolved.name == ".env" or resolved.name.startswith(".env."):
        return "refused: environment secret files (.env) are not readable"
    return None


READ_OUTPUTS_ENV = "CRISSA_READ_OUTPUTS"


def read_outputs_on(env=None) -> bool:
    """(14 Dec, his live run: she filled a file and could not open it to show it) read_document may open what list_documents
    lists in the template output folder: ONE more root, read only (this module never writes there; fill_template does, as
    before), the identified User only (the tool's own check), same caps, same blocked names, same Privacy path. Default 1;
    0 = the documents folder only, as before."""
    e = os.environ if env is None else env
    return str(e.get(READ_OUTPUTS_ENV, "1")).strip().lower() not in ("0", "off", "false", "no")


def resolve_readable_file(raw_path: str, *, roots: list[Path] | None = None,
                          read_outputs: bool = False) -> tuple[Path | None, str]:
    """Validate and resolve a readable local file inside allowed roots (read_outputs: the output folder too, read only)."""
    s = str(raw_path or "").strip()
    if not s:
        return None, "read_document needs a file path."
    p = Path(s).expanduser()
    try:
        resolved = p.resolve(strict=True)
    except OSError:
        resolved = None
        if not p.is_absolute() and str(os.environ.get("CRISSA_DOC_REL_PATH", "1")).strip().lower() not in ("0", "false", "no", "off", ""):
            # (14 Dec live run 2, CRISSA_DOC_REL_PATH) the path as list_documents prints it, relative to its folder: tried under each
            # allowed folder; the same allowlist check follows, so '..' out of a folder is refused as before
            for r in (roots if roots is not None else _allowed_roots()):
                try:
                    resolved = (Path(r) / s).resolve(strict=True)
                    break
                except OSError:
                    continue
        if resolved is None:
            return None, f"File not found: {s}"
    if not resolved.is_file():
        return None, f"Not a regular file: {s}"
    allowed = [r.resolve() for r in (roots if roots is not None else _allowed_roots())]
    if roots is None and read_outputs and read_outputs_on():
        try:
            allowed.append(_outputs_dir())
        except OSError:
            pass
    in_root = False
    for r in allowed:
        try:
            resolved.relative_to(r)
            in_root = True
            break
        except ValueError:
            continue
    skill = None
    if roots is None:
        from . import file_skill_call as skill          # HER FILE SKILL (CRISSA_FILE_SKILL, dark): the Home reach, secrets behind a yes
        skill = skill if skill.on() else None
    if skill is not None:
        skill.ensure_vault()
        if skill.in_vault(resolved) and not skill.has_vault_yes(resolved):
            return None, skill.vault_refusal()                 # the Vault is the User's, in every mode: never its content
    if not in_root and skill is not None:
        ok, why = skill.read_reach(resolved)
        if not ok:
            return None, why or "Refused: file is outside the allowlisted documents folder (<HOME>/documents or CRISSA_DOCS_ROOTS)."
        in_root = True
    if not in_root:
        return None, "Refused: file is outside the allowlisted documents folder (<HOME>/documents or CRISSA_DOCS_ROOTS)."
    if skill is not None:
        # the skill's one secret table replaces the short blocked list; a yes the panel's face check wrote lifts it
        gate = skill.secret_gate(resolved)
        if gate:
            return None, gate
        if skill.match_row(resolved) is None and not skill.has_yes("secret"):
            blocked = _is_blocked_path(resolved)
            if blocked:
                return None, blocked
    else:
        blocked = _is_blocked_path(resolved)
        if blocked:
            return None, blocked
    try:
        sz = resolved.stat().st_size
    except OSError as exc:
        return None, f"Cannot stat file: {exc}"
    if sz > MAX_FILE_BYTES:
        return None, f"Refused: file is {sz // (1024 * 1024)} MB (limit is {MAX_FILE_BYTES // (1024 * 1024)} MB)."
    return resolved, ""


def read_zip_member_capped(zf: zipfile.ZipFile, member: str, max_bytes: int = MAX_XML_BYTES) -> bytes:
    """Read a ZIP member through a hard streaming byte cap (D-3), never trusting info.file_size alone."""
    with zf.open(member, "r") as fp:
        data = fp.read(int(max_bytes) + 1)
    if len(data) > int(max_bytes):
        raise ValueError(f"ZIP member {member} exceeds {int(max_bytes)} bytes")
    return data


def _read_zip_member(zf: zipfile.ZipFile, member: str) -> bytes:
    return read_zip_member_capped(zf, member, MAX_XML_BYTES)


# ---------------------------------------------------------------------------
# DOCX reader (stdlib zipfile + ElementTree)
# ---------------------------------------------------------------------------
_W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _docx_paragraph_text(p_elem: ET.Element) -> str:
    parts: list[str] = []
    for elem in p_elem.iter():
        tag = elem.tag
        if tag == f"{_W_NS}t" and elem.text:
            parts.append(elem.text)
        elif tag == f"{_W_NS}tab":
            parts.append("\t")
        elif tag in (f"{_W_NS}br", f"{_W_NS}cr"):
            parts.append("\n")
    return "".join(parts).strip()


def _docx_table_lines(tbl_elem: ET.Element) -> list[str]:
    rows: list[str] = []
    for tr in tbl_elem.findall(f"./{_W_NS}tr"):
        cells: list[str] = []
        for tc in tr.findall(f"./{_W_NS}tc"):
            cell_ps = [_docx_paragraph_text(p) for p in tc.findall(f"./{_W_NS}p")]
            cell_text = " ".join(t for t in cell_ps if t).replace("|", "\\|").replace("\n", " ")
            cells.append(cell_text)
        if any(cells):
            rows.append("| " + " | ".join(cells) + " |")
    if len(rows) >= 2:
        ncols = rows[0].count("|") - 1
        sep = "| " + " | ".join("---" for _ in range(max(1, ncols))) + " |"
        rows.insert(1, sep)
    return rows


def read_docx(path: Path, *, list_only: bool = False) -> tuple[str, dict]:
    with zipfile.ZipFile(path, "r") as zf:
        if "word/document.xml" not in zf.namelist():
            raise ValueError("Not a valid .docx archive (missing word/document.xml)")
        root = ET.fromstring(_read_zip_member(zf, "word/document.xml"))
    body = root.find(f"./{_W_NS}body")
    if body is None:
        return "", {"format": "docx", "paragraphs": 0, "tables": 0}
    blocks: list[str] = []
    p_count = 0
    t_count = 0
    for child in list(body):
        if child.tag == f"{_W_NS}p":
            txt = _docx_paragraph_text(child)
            if txt:
                p_count += 1
                blocks.append(txt)
        elif child.tag == f"{_W_NS}tbl":
            t_rows = _docx_table_lines(child)
            if t_rows:
                t_count += 1
                blocks.append("\n".join(t_rows))
    meta = {"format": "docx", "paragraphs": p_count, "tables": t_count}
    if list_only:
        return f"Word document {path.name}: {p_count} paragraphs, {t_count} tables.", meta
    return "\n\n".join(blocks), meta


# ---------------------------------------------------------------------------
# XLSX reader (stdlib zipfile + ElementTree)
# ---------------------------------------------------------------------------
_S_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_R_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_REL_NS = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_CELL_REF_RE = re.compile(r"^([A-Za-z]+)(\d+)$")


def _col_index(col_letters: str) -> int:
    idx = 0
    for ch in col_letters.upper():
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return idx - 1


def _xlsx_shared_strings(zf: zipfile.ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in zf.namelist():
        return []
    root = ET.fromstring(_read_zip_member(zf, "xl/sharedStrings.xml"))
    out: list[str] = []
    for si in root.findall(f"./{_S_NS}si"):
        texts = [t.text or "" for t in si.iter(f"{_S_NS}t")]
        out.append("".join(texts))
    return out


def _xlsx_sheet_entries(zf: zipfile.ZipFile) -> list[tuple[str, str]]:
    """Return list of (sheet_name, zip_member_path)."""
    if "xl/workbook.xml" not in zf.namelist():
        raise ValueError("Not a valid .xlsx archive (missing xl/workbook.xml)")
    wb = ET.fromstring(_read_zip_member(zf, "xl/workbook.xml"))
    rels: dict[str, str] = {}
    if "xl/_rels/workbook.xml.rels" in zf.namelist():
        rroot = ET.fromstring(_read_zip_member(zf, "xl/_rels/workbook.xml.rels"))
        for rel in rroot.findall(f"./{_REL_NS}Relationship"):
            rid = rel.attrib.get("Id", "")
            tgt = rel.attrib.get("Target", "").lstrip("/")
            if not tgt.startswith("xl/"):
                tgt = "xl/" + tgt
            rels[rid] = tgt
    entries: list[tuple[str, str]] = []
    sheets = wb.find(f"./{_S_NS}sheets")
    if sheets is not None:
        for i, sh in enumerate(sheets.findall(f"./{_S_NS}sheet"), start=1):
            name = sh.attrib.get("name") or f"Sheet{i}"
            rid = sh.attrib.get(f"{_R_NS}id", "")
            target = rels.get(rid) or f"xl/worksheets/sheet{i}.xml"
            if target in zf.namelist():
                entries.append((name, target))
    return entries


def _xlsx_parse_sheet(zf: zipfile.ZipFile, member: str, shared: list[str], max_rows: int = 500,
                      fresh: dict | None = None, sheet_name: str = "") -> list[list[str]]:
    root = ET.fromstring(_read_zip_member(zf, member))
    sdata = root.find(f"./{_S_NS}sheetData")
    if sdata is None:
        return []
    rows: list[list[str]] = []
    for row_el in sdata.findall(f"./{_S_NS}row"):
        if len(rows) >= max_rows:
            break
        cells_by_col: dict[int, str] = {}
        fallback_col = 0
        for c_el in row_el.findall(f"./{_S_NS}c"):
            ref = c_el.attrib.get("r", "")
            m = _CELL_REF_RE.match(ref)
            col = _col_index(m.group(1)) if m else fallback_col
            fallback_col = col + 1
            ctype = c_el.attrib.get("t", "")
            val = ""
            if ctype == "s":
                v_el = c_el.find(f"./{_S_NS}v")
                if v_el is not None and v_el.text is not None:
                    idx = int(v_el.text)
                    val = shared[idx] if 0 <= idx < len(shared) else v_el.text
            elif ctype == "inlineStr":
                val = "".join(t.text or "" for t in c_el.iter(f"{_S_NS}t"))
            elif ctype == "b":
                v_el = c_el.find(f"./{_S_NS}v")
                val = "TRUE" if (v_el is not None and v_el.text == "1") else "FALSE"
            else:
                v_el = c_el.find(f"./{_S_NS}v")
                _k = (sheet_name, ref.upper().replace("$", ""))
                if fresh and _k in fresh["overrides"]:
                    val = fresh["overrides"][_k]                                   # recalculated (xlsx_fresh)
                elif fresh and _k in fresh["unresolved"]:
                    val = fresh["unresolved"][_k][0] + " (saved, may be out of date)"
                elif v_el is not None and v_el.text is not None:
                    val = v_el.text
                else:
                    f_el = c_el.find(f"./{_S_NS}f")
                    if f_el is not None and f_el.text:
                        val = "=" + f_el.text
            if val != "":
                cells_by_col[col] = val.replace("\r", " ").replace("\n", " ").strip()
        if cells_by_col:
            width = max(cells_by_col) + 1
            rows.append([cells_by_col.get(i, "") for i in range(width)])
    return rows


def read_xlsx(path: Path, *, sheet: str = "", list_only: bool = False) -> tuple[str, dict]:
    with zipfile.ZipFile(path, "r") as zf:
        entries = _xlsx_sheet_entries(zf)
        names = [n for n, _ in entries]
        meta = {"format": "xlsx", "sheets": names}
        if list_only:
            return f"Excel workbook {path.name}: {len(names)} sheet(s): " + ", ".join(names), meta
        shared = _xlsx_shared_strings(zf)
        selected = entries
        if sheet:
            q = str(sheet).strip()
            exact = [e for e in entries if e[0].lower() == q.lower()]
            if exact:
                selected = exact
            elif q.isdigit() and 1 <= int(q) <= len(entries):
                selected = [entries[int(q) - 1]]
            else:
                raise ValueError(f"Sheet {q!r} not found. Available sheets: {', '.join(names)}")
        sections: list[str] = []
        fresh = xlsx_fresh.fresh_values(path, zf, entries, shared, _read_zip_member, _xlsx_shared_strings, _xlsx_sheet_entries)
        if fresh.get("note"):
            sections.append(fresh["note"])
            meta["recalculated"] = bool(fresh.get("stale"))
        for sname, member in selected:
            rows = _xlsx_parse_sheet(zf, member, shared, fresh=fresh, sheet_name=sname)
            if not rows:
                sections.append(f"## Sheet: {sname}\n(empty)")
                continue
            width = max(len(r) for r in rows)
            padded = [r + [""] * (width - len(r)) for r in rows]
            lines = [f"## Sheet: {sname} ({len(padded)} rows)"]
            lines.append("| " + " | ".join(c.replace("|", "\\|") for c in padded[0]) + " |")
            lines.append("| " + " | ".join("---" for _ in range(width)) + " |")
            for r in padded[1:]:
                lines.append("| " + " | ".join(c.replace("|", "\\|") for c in r) + " |")
            sections.append("\n".join(lines))
        return "\n\n".join(sections), meta


# ---------------------------------------------------------------------------
# PDF reader (poppler `pdftotext` / `pdfinfo` subprocess, optional pypdf fallback)
# ---------------------------------------------------------------------------
def _pdf_pages_pdfinfo(path: Path) -> int | None:
    exe = shutil.which("pdfinfo")
    if not exe:
        return None
    try:
        r = subprocess.run([exe, str(path)], capture_output=True, text=True, timeout=PDF_TIMEOUT_S)
        if r.returncode == 0:
            for line in r.stdout.splitlines():
                if line.lower().startswith("pages:"):
                    return int(line.split(":", 1)[1].strip())
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return None


def read_pdf(path: Path, *, page_start: int | None = None, page_end: int | None = None,
             list_only: bool = False) -> tuple[str, dict]:
    pages = _pdf_pages_pdfinfo(path)
    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        meta = {"format": "pdf", "pages": pages, "backend": "pdftotext"}
        if list_only:
            p_str = f"{pages} page(s)" if pages is not None else "unknown page count"
            return f"PDF document {path.name}: {p_str}.", meta
        cmd = [pdftotext, "-layout"]
        if page_start is not None and page_start >= 1:
            cmd += ["-f", str(int(page_start))]
        if page_end is not None and page_end >= 1:
            cmd += ["-l", str(int(page_end))]
        cmd += [str(path), "-"]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=PDF_TIMEOUT_S)
        if r.returncode != 0:
            raise RuntimeError(r.stderr.strip() or f"pdftotext failed (exit {r.returncode})")
        return r.stdout.strip(), meta
    try:
        import pypdf  # noqa: PLC0415
    except ImportError as exc:
        raise RuntimeError("No PDF reader is installed on this computer (install poppler-utils or pypdf).") from exc
    reader = pypdf.PdfReader(str(path))
    total = len(reader.pages)
    meta = {"format": "pdf", "pages": total, "backend": "pypdf"}
    if list_only:
        return f"PDF document {path.name}: {total} page(s).", meta
    s = max(1, int(page_start or 1))
    e = min(total, int(page_end or total))
    out = []
    for idx in range(s - 1, e):
        out.append(f"--- Page {idx + 1} ---\n{(reader.pages[idx].extract_text() or '').strip()}")
    return "\n\n".join(out), meta


# ---------------------------------------------------------------------------
# CSV / TSV / plain text reader
# ---------------------------------------------------------------------------
def read_csv_file(path: Path, *, list_only: bool = False) -> tuple[str, dict]:
    delim = "\t" if path.suffix.lower() == ".tsv" else ","
    raw = path.read_text(encoding="utf-8", errors="replace")
    rows = [r for r in csv.reader(io.StringIO(raw), delimiter=delim) if any(c.strip() for c in r)]
    meta = {"format": path.suffix.lower().lstrip("."), "rows": len(rows)}
    if list_only:
        return f"Table {path.name}: {len(rows)} row(s).", meta
    if not rows:
        return "(empty)", meta
    width = max(len(r) for r in rows)
    padded = [r + [""] * (width - len(r)) for r in rows[:500]]
    lines = ["| " + " | ".join(c.replace("|", "\\|").strip() for c in padded[0]) + " |",
             "| " + " | ".join("---" for _ in range(width)) + " |"]
    for r in padded[1:]:
        lines.append("| " + " | ".join(c.replace("|", "\\|").strip() for c in r) + " |")
    return "\n".join(lines), meta


def extract_document_text(
    path: Path,
    *,
    sheet: str = "",
    page_start: int | None = None,
    page_end: int | None = None,
    list_only: bool = False,
) -> tuple[str, dict]:
    """Shared extraction helper (reusable by `read_document` AND future `add_document` ingestion)."""
    ext = path.suffix.lower()
    if ext == ".pdf":
        return read_pdf(path, page_start=page_start, page_end=page_end, list_only=list_only)
    if ext == ".xlsx":
        return read_xlsx(path, sheet=sheet, list_only=list_only)
    if ext == ".docx":
        return read_docx(path, list_only=list_only)
    if ext in (".csv", ".tsv"):
        return read_csv_file(path, list_only=list_only)
    if ext in SUPPORTED_EXT:
        raw = path.read_text(encoding="utf-8", errors="replace")
        meta = {"format": ext.lstrip("."), "chars": len(raw)}
        if list_only:
            return f"Text file {path.name}: {len(raw)} characters.", meta
        return raw, meta
    raise ValueError(f"Unsupported document type {ext!r}. Supported: {', '.join(SUPPORTED_EXT)}")


def cap_tool_output(text: str, cap: int, *, hint: str = "") -> str:
    """Single output cap helper (D-2 / D-5): guarantees len(out) <= cap and always keeps a truncation note."""
    s = str(text)
    limit = max(120, int(cap))
    if len(s) <= limit:
        return s
    extra = ("; " + hint) if hint else ""
    est = len(s) - limit
    suffix = f"\n\n[... truncated {est} more characters{extra} ...]"
    budget = max(0, limit - len(suffix))
    kept = s[:budget].rstrip()
    omitted = max(1, len(s) - len(kept))
    suffix = f"\n\n[... truncated {omitted} more characters{extra} ...]"
    budget2 = max(0, limit - len(suffix))
    kept = s[:budget2].rstrip()
    if len(kept) + len(suffix) > limit:
        return suffix[:limit]
    return kept + suffix


def _run_inner(name: str, args: dict, *, roots: list[Path] | None = None) -> str:
    if not _is_user():
        return "read_document works only for the person who is identified here; nothing was read."
    a = args if isinstance(args, dict) else {}
    path, err = resolve_readable_file(str(a.get("path") or ""), roots=roots, read_outputs=True)
    if err or path is None:
        return err
    sheet = str(a.get("sheet") or "").strip()
    p_start = a.get("page_start")
    p_end = a.get("page_end")
    if p_start is not None:
        p_start = int(p_start)
    if p_end is not None:
        p_end = int(p_end)
    list_only = bool(a.get("list_only", False))
    text, meta = extract_document_text(
        path, sheet=sheet, page_start=p_start, page_end=p_end, list_only=list_only
    )
    if _detail_on():
        LAST_DETAIL.update(ok=True, file=path.name, format=meta.get("format"), pages=meta.get("pages"),
                           sheets=meta.get("sheets"), sheet=sheet, page_start=p_start, page_end=p_end,
                           list_only=list_only, text=("" if list_only else text[:WORK_TEXT_CAP]),
                           truncated=(not list_only and len(text) > WORK_TEXT_CAP),
                           no_text_layer=(not list_only and not text.strip() and meta.get("format") == "pdf"))
    if list_only:
        return text
    header_bits = [f"Source: {path.name} ({meta.get('format', 'file')})"]
    if meta.get("pages") is not None:
        header_bits.append(f"pages={meta['pages']}")
    if meta.get("sheets"):
        header_bits.append("sheets=" + ",".join(meta["sheets"]))
    header = "[" + " | ".join(header_bits) + "]\n"
    if not text.strip():
        return header + "(no extractable text found)"
    return header + text


def _outputs_dir(env=None) -> Path:
    e = os.environ if env is None else env
    raw = str(e.get(OUT_DIR_ENV) or "").strip()
    d = Path(raw).expanduser() if raw else (Path(HOME).expanduser() / "outputs")
    d.mkdir(parents=True, exist_ok=True)
    return d.resolve()


def _fmt_size(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n / (1024 * 1024):.1f} MB"


def _skill_secret(resolved: Path) -> bool:
    """HER FILE SKILL: a secret-like name is never listed (the name table only; reading sniffs the content)."""
    from . import file_skill_call as fs
    return fs.on() and (fs.in_vault(resolved) or (fs.match_row(resolved) is not None and not fs.has_yes("secret")))


def _query_hits(q: str, rel: str) -> bool:
    """(14 Dec live run 2, CRISSA_LIST_QUERY_WORDS, default 1) 'pacific palms' found none of the *_pacific_palms_* files. Every word of
    the query is in the file's path (its folder included), ignoring case and treating space, underscore, hyphen and dot as one separator.
    0 = the whole query as one lower-case piece of the path, as before."""
    if str(os.environ.get("CRISSA_LIST_QUERY_WORDS", "1")).strip().lower() in ("0", "false", "no", "off", ""):
        return q in rel.lower()
    norm = " " + re.sub(r"[\s_\-./\\]+", " ", rel.lower()).strip() + " "
    words = [w for w in re.split(r"[\s_\-./\\]+", q.lower()) if w]
    return bool(words) and all(w in norm for w in words)


def _scan_root(root: Path, *, query: str = "") -> list[tuple[float, str, Path, int]]:
    """Bounded, safe directory walk inside one allowlisted root; ignores hidden items & escaping symlinks."""
    rows: list[tuple[float, str, Path, int]] = []
    root_res = root.resolve()
    if not root_res.is_dir():
        return rows
    q = query.lower().strip()
    scanned = 0
    stack: list[tuple[Path, int]] = [(root_res, 0)]
    while stack and scanned < LIST_MAX_SCAN:
        cur, depth = stack.pop()
        try:
            entries = sorted(cur.iterdir(), key=lambda p: p.name)
        except OSError:
            continue
        for entry in entries:
            if scanned >= LIST_MAX_SCAN:
                break
            scanned += 1
            if entry.name.startswith("."):
                continue
            try:
                resolved = entry.resolve(strict=True)
                rel = resolved.relative_to(root_res)
            except (OSError, ValueError):
                continue
            if _is_blocked_path(resolved):
                continue
            if _skill_secret(resolved):
                continue
            if resolved.is_dir():
                if depth < LIST_MAX_DEPTH and not entry.is_symlink():
                    stack.append((resolved, depth + 1))
                continue
            if not resolved.is_file():
                continue
            if resolved.suffix.lower() not in SUPPORTED_EXT:
                continue
            rel_s = str(rel)
            if q and not _query_hits(q, rel_s):
                continue
            try:
                st = resolved.stat()
            except OSError:
                continue
            rows.append((st.st_mtime, rel_s, resolved, st.st_size))
    rows.sort(key=lambda r: (-r[0], r[1]))
    return rows


SIBLING_MAX = 20


def _siblings_lines(root: Path, found: list) -> list[str]:
    """One short line per folder that held a match: the OTHER files in it (names only, at most SIBLING_MAX). A template named
    without the query word still shows. No content; the same allowlisted root and caps as the list."""
    hit = {r[1] for r in found}
    dirs = {str(Path(r[1]).parent) for r in found}
    by_dir: dict[str, list[str]] = {}
    for _m, rel_s, _p, _sz in _scan_root(root):
        d = str(Path(rel_s).parent)
        if d in dirs and rel_s not in hit:
            by_dir.setdefault(d, []).append(Path(rel_s).name)
    out = []
    for d in sorted(by_dir):
        names = by_dir[d][:SIBLING_MAX]
        more = len(by_dir[d]) - len(names)
        out.append("Also in this folder%s: %s%s" % ("" if d == "." else f" ({d})", ", ".join(names),
                                                    f" (+{more} more)" if more > 0 else ""))
    return out


def _run_list_inner(args: dict, *, roots: list[Path] | None = None, out_dir: Path | None = None) -> str:
    if not _is_user():
        return "list_documents works only for the person who is identified here; nothing was listed."
    a = args if isinstance(args, dict) else {}
    folder = str(a.get("folder") or "documents").strip().lower()
    if folder not in ("documents", "outputs", "all") and not str(a.get("path") or "").strip():
        return "list_documents: folder must be 'documents', 'outputs', or 'all'."
    query = str(a.get("query") or "").strip()

    areas: list[tuple[str, Path]] = []
    from . import file_skill_call as _fs
    if _fs.on() and str(a.get("path") or "").strip() and roots is None:     # HER FILE SKILL: list a folder inside the reach
        p, why = _fs.list_reach(str(a.get("path")))
        if p is None:
            return why
        areas.append(("folder", p))
        folder = "none"
    if folder in ("documents", "all"):
        doc_roots = [r.resolve() for r in (roots if roots is not None else _allowed_roots())]
        for r in doc_roots:
            areas.append(("documents", r))
    if folder in ("outputs", "all"):
        o_dir = out_dir.resolve() if out_dir is not None else _outputs_dir()
        if all(p != o_dir for _, p in areas):
            areas.append(("outputs", o_dir))

    sections: list[str] = []
    total_files = 0
    _wfiles: list = []
    for label, r in areas:
        found = _scan_root(r, query=query)
        total_files += len(found)
        if _detail_on():
            for mtime, rel_s, full_p, sz in found[:80]:
                _wfiles.append({"name": rel_s, "size": _fmt_size(sz),
                                "when": datetime.datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M")})
        hdr = f"[{label}: {r}] ({len(found)} file(s))"
        if not found:
            sections.append(hdr + "\n(none)")
            continue
        lines = [hdr]
        for mtime, rel_s, full_p, sz in found:
            dt = datetime.datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M")
            lines.append(f"- {rel_s} | {_fmt_size(sz)} | {dt} | {full_p}")
        if query:                                  # part S2: the other files of each folder that held a match (names only)
            lines.extend(_siblings_lines(r, found))
        sections.append("\n".join(lines))
    if _detail_on():
        LAST_DETAIL.update(ok=True, folder=folder, files=_wfiles)
    if total_files == 0 and query:
        return "\n\n".join(sections) + f"\n(no matching files for query {query!r})"
    return "\n\n".join(sections)


def run(name: str, args: dict, *, roots: list[Path] | None = None, out_dir: Path | None = None) -> str:
    """One call. Never raises; every return path passes through cap_tool_output (D-5)."""
    LAST_DETAIL.clear()
    if str(name or "") == LIST_NAME:
        try:
            raw = _run_list_inner(args, roots=roots, out_dir=out_dir)
        except Exception as exc:  # noqa: BLE001
            raw = f"list_documents stopped: {exc}"
        return cap_tool_output(raw, DEFAULT_MAX_CHARS, hint="pass query to narrow the list")
    cap = DEFAULT_MAX_CHARS
    try:
        if isinstance(args, dict) and args.get("max_chars") is not None:
            cap = max(500, min(HARD_MAX_CHARS, int(args["max_chars"])))
    except (TypeError, ValueError):
        cap = DEFAULT_MAX_CHARS
    try:
        raw = _run_inner(name, args, roots=roots)
    except Exception as exc:  # noqa: BLE001
        raw = f"read_document stopped: {exc}"
    return cap_tool_output(raw, cap, hint="pass page_start/page_end or sheet to read further")
