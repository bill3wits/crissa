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
import tempfile
import time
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

SUPPORTED_EXT = (".pdf", ".xlsx", ".docx", ".csv", ".tsv", ".txt", ".md", ".json", ".yaml", ".yml", ".pptx", ".xls")   # b30 T8: + .pptx, .xls (through intake); a .eml joins only at CRISSA_READ_MAIL_FILES=1 (supported_ext())
MAX_FILE_BYTES = 50 * 1024 * 1024        # 50 MiB file cap
MAX_XML_BYTES = 25 * 1024 * 1024         # 25 MiB per XML member inside zip (zip-bomb guard)
DEFAULT_MAX_CHARS = 8000
HARD_MAX_CHARS = 8000
PART_CHARS = 7000                        # b31 J7: one part of a Word / text file (the header and the notice fit under HARD_MAX_CHARS)
PART_EXTS = (".docx", ".pptx", ".csv", ".tsv", ".txt", ".md", ".json", ".yaml", ".yml")
PDF_TIMEOUT_S = 20.0
OCR_SWITCH_ENV = "CRISSA_PDF_OCR"
OCR_MAX_PAGES_ENV = "CRISSA_PDF_OCR_MAX_PAGES"
OCR_MAX_PAGES = 10
OCR_MIN_PAGE_CHARS = 20
OCR_TIMEOUT_S = 30.0
_OCR_TIMED_OUT: dict = {}     # b31 S108: file name -> the pages whose OCR ran out of time on the file's LAST read (a read with none clears it); a fact for job_chain's record of papers not read


def ocr_timed_out(name) -> list:
    """The pages of this file (a bare name) whose OCR ran out of time the last time the file was read; [] for none."""
    return list(_OCR_TIMED_OUT.get(Path(str(name or "")).name) or [])
OCR_DPI = 200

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
                    "description": "Optional case-insensitive filename or extension filter",
                },
                "path": {
                    "type": "string",
                    "description": (
                        "Optional: a relative subfolder inside the selected folder (for example 'Projects/Acme-Capital') "
                        "or, when the file skill is on, an allowed folder path."
                    ),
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


def pdf_ocr_on(env=None) -> bool:
    """Kill switch CRISSA_PDF_OCR (default 1; 0 = disable local tesseract OCR on scanned PDF pages)."""
    e = os.environ if env is None else env
    return str(e.get(OCR_SWITCH_ENV, "1")).strip().lower() not in ("0", "false", "no", "off", "")


def ocr_max_pages(env=None) -> int:
    e = os.environ if env is None else env
    try:
        v = int(str(e.get(OCR_MAX_PAGES_ENV, OCR_MAX_PAGES)).strip())
        return max(1, min(50, v))
    except (TypeError, ValueError):
        return OCR_MAX_PAGES


def parts_on(env=None) -> bool:
    """Kill switch CRISSA_DOC_PARTS (default 1; 0 = today's reader: a Word or text file is cut at 8,000 characters, no way to read on)."""
    e = os.environ if env is None else env
    return str(e.get("CRISSA_DOC_PARTS", "1")).strip().lower() not in ("0", "false", "no", "off", "")


PARTS_DESC = (
    " A long Word or text file comes in parts of about 7,000 characters: the result says \"part 1 of 5\"; pass part=2, part=3 and so on "
    "to read on until the last part."
)
MARKS_DESC = (
    " When a Word file holds tracked changes, comments or footnotes the result says so; its text is read with all changes accepted "
    "unless you pass changes=\"original\" (the text as it was before the changes). Comments and footnotes follow the text, in the last part."
)


def tool_definition() -> dict:
    """The tool as the brain is shown it: TOOL, with the part / changes arguments while their switches are on."""
    pa, ma = parts_on(), docx_marks_on()
    if not (pa or ma):
        return TOOL
    import copy
    t = copy.deepcopy(TOOL)
    fn = t["function"]
    props = fn["parameters"]["properties"]
    desc = ""
    if pa:
        props["part"] = {"type": "integer", "description": "Optional (Word, text, CSV, slides): which part to read, 1-based; the result says how many parts there are"}
        desc += PARTS_DESC
    if ma:
        props["changes"] = {"type": "string", "enum": ["accepted", "original"],
                            "description": "Optional (.docx): accepted = tracked changes accepted (default); original = the text as it was before the changes"}
        desc += MARKS_DESC
    fn["description"] = fn["description"] + desc
    return t


def tools() -> list:
    return [tool_definition(), LIST_TOOL] if on() else []


def split_parts(text: str, size: int = PART_CHARS) -> list[str]:
    """Cut `text` into pieces of at most `size` characters at line ends where it can; "".join(pieces) == text, always."""
    size = max(200, int(size))
    if len(text) <= size:
        return [text]
    pieces: list[str] = []
    cur = ""
    for line in text.splitlines(keepends=True):
        while len(line) > size:                          # one line longer than a part: cut at a space near the end, else hard
            if cur:
                pieces.append(cur)
                cur = ""
            cut = line.rfind(" ", size // 2, size)
            cut = (cut + 1) if cut > 0 else size
            pieces.append(line[:cut])
            line = line[cut:]
        if len(cur) + len(line) > size:
            pieces.append(cur)
            cur = ""
        cur += line
    if cur:
        pieces.append(cur)
    return pieces


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def _marks_line(marks: dict, mode: str, last_part: int | None) -> str:
    """The fact a Word file's mark-up gives, as a sentence the reader cannot mistake (empty when the file has none)."""
    bits = []
    ins, dels, moves = marks.get("insertions", 0), marks.get("deletions", 0), marks.get("moves", 0)
    if ins or dels or moves:
        t = [_plural(ins, "insertion"), _plural(dels, "deletion")]
        if moves:
            t.append(_plural(moves, "move"))
        bits.append("This Word file has tracked changes: " + ", ".join(t) + ". " + (
            "Its text is shown as it was BEFORE the changes (insertions left out, deletions put back); pass changes=accepted for the text with them accepted."
            if mode == "original" else
            "Its text is shown with ALL changes accepted; pass changes=original for the text as it was before the changes."))
    notes = [_plural(marks.get(k, 0), w) for k, w in (("comments", "comment"), ("footnotes", "footnote"), ("endnotes", "endnote")) if marks.get(k)]
    if notes:
        where = (f"listed after the text, in the last part (part {last_part})" if last_part and last_part > 1 else "listed after the text")
        bits.append("It also holds " + ", ".join(notes) + ", " + where + ".")
    return " ".join(bits)


def handles(name: str) -> bool:
    return on() and str(name or "") in NAMES


def note_asker(level, user_voice) -> None:
    """Called by the bridge on every turn: who is asking."""
    _ASKER["level"], _ASKER["voice"] = level, bool(user_voice)


def _is_user() -> bool:
    from . import job_trust                       # build 30: a background job runs for the User who started it
    return job_trust.on() or (_ASKER["level"] in USER_LEVELS and bool(_ASKER["voice"]))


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


FENCE_MARK_RESOLVED_ENV = "CRISSA_FENCE_MARK_RESOLVED"


def fence_mark_resolved_on(env=None) -> bool:
    """(b30 20 Dec) a private read is marked on the file really opened, and a name 'outputs/NAME' / 'share/NAME' / 'documents/NAME'
    resolves inside that own folder. Default 1; 0 = as before."""
    e = os.environ if env is None else env
    return str(e.get(FENCE_MARK_RESOLVED_ENV, "1")).strip().lower() not in ("0", "off", "false", "no")


def _current_project_hint(s: str) -> str:
    """(b31 12-24, project_current.py, CRISSA_PROJECT_CURRENT) A name that was not found, and the current project holds a file by that
    name: the refusal says the file's full path there. The name is NOT read from there silently: every record of a read (the review
    ledger, a job's list) keeps the path it was given and opens it again later, so a path must mean the same file after the User
    switches project. '' when there is no current project, no such file inside it, a file the listing would not show (hidden,
    protected, secret-like), or a turn that is not the identified User's."""
    try:
        from . import project_current
        cur = project_current.folder() if _is_user() else None
        if cur is None:
            return ""
        hit = (cur / s).resolve(strict=True)
        if not hit.is_file() or cur.resolve() not in hit.parents:
            return ""
        if any(x.startswith(".") for x in hit.relative_to(cur.resolve()).parts) or _is_blocked_path(hit) or _skill_secret(hit):
            return ""                              # only a file the folder's own listing would show is named
        return ". In the current project the file's path is \"%s\"" % (Path("Projects") / hit.relative_to(cur.resolve().parent)).as_posix()
    except Exception:  # noqa: BLE001
        return ""


def _named_folder_roots(label: str) -> list[Path]:
    try:
        if label == "outputs":
            return [_outputs_dir()]
        if label == "documents":
            return [default_docs_dir()]
        if label == "share":
            from . import file_skill_call as fs
            return [Path(os.path.realpath(r)) for r in fs.share_roots()]
    except Exception:  # noqa: BLE001
        pass
    return []


def _named_folder_lookup(s: str) -> tuple[Path | None, Path | None]:
    """'outputs/NAME' (also share/, documents/): (the file inside that folder, or None; the folder named, or None)."""
    parts = Path(s).parts
    if len(parts) < 2 or parts[0].lower() not in ("outputs", "share", "documents"):
        return None, None
    first = None
    for base in _named_folder_roots(parts[0].lower()):
        first = first or base
        try:
            return (base / Path(*parts[1:])).resolve(strict=True), base
        except OSError:
            continue
    return None, first


def _similar_names(folder: Path, s: str, limit: int = 5) -> str:
    """The exact names that DO exist in the folder with a similar stem (names only, at most `limit`)."""
    import difflib
    want = Path(s).stem.lower()
    try:
        names = [f.name for f in folder.iterdir() if f.is_file() and not f.name.startswith(".")]
    except OSError:
        return ""
    hits = [n for n in names if difflib.SequenceMatcher(None, want, Path(n).stem.lower()).ratio() >= 0.6
            or Path(n).stem.lower().startswith(want[:12])]
    hits = _newest_first(folder, hits)[:limit]     # b31 12-25: newest first (alphabetical cut the newest file off the list)
    return (". In %s the names are: %s" % (folder.name, ", ".join(hits))) if hits else ""


def _newest_first(folder: Path, names: list[str]) -> list[str]:
    def _m(n: str) -> float:
        try:
            return (folder / n).stat().st_mtime
        except OSError:
            return 0.0
    return sorted(names, key=lambda n: (-_m(n), n))


_STAMP_TOKENS = ("draft", "checked", "approved")


def _name_tokens(name: str) -> tuple[list[str], str]:
    """(the name's own words, its extension): separators and case do not count; the stamp words are kept as words."""
    import re
    base = str(name or "").strip().replace("\\", "/").rsplit("/", 1)[-1]
    stem, dot, ext = base.rpartition(".")
    if not dot or not ext.isalnum() or len(ext) > 5 or not stem:
        stem, ext = base, ""
    return [t for t in re.split(r"[^a-z0-9]+", stem.lower()) if t], ext.lower()


def _same_file_by_name(folder: Path, s: str) -> tuple[Path | None, str]:
    """(b31 12-25, with CRISSA_FENCE_MARK_RESOLVED) a name that differs from files of the folder only by separators / case / a
    missing stamp or extension: ONE such file = that file; several (DRAFT and CHECKED, versions) = a list, newest first with
    their times, and none is read. Matching is by the name's own words, no word list."""
    want, wext = _name_tokens(s)
    if not want:
        return None, ""
    stamp = [t for t in want if t in _STAMP_TOKENS]
    core = [t for t in want if t not in _STAMP_TOKENS]
    try:
        files = [f for f in folder.iterdir() if f.is_file() and not f.name.startswith(".")]
    except OSError:
        return None, ""
    hits = []
    for f in files:
        toks, ext = _name_tokens(f.name)
        if wext and ext != wext:
            continue
        if [t for t in toks if t not in _STAMP_TOKENS] != core:
            continue
        if stamp and [t for t in toks if t in _STAMP_TOKENS] != stamp:
            continue
        hits.append(f)
    if len(hits) == 1:
        return hits[0].resolve(), ""
    if len(hits) > 1:
        names = _newest_first(folder, [h.name for h in hits])
        rows = ["%s (%s)" % (n, time.strftime("%m-%d %H:%M", time.localtime((folder / n).stat().st_mtime))) for n in names[:8]]
        return None, ". Several files in %s match that name, newest first: %s. Name one of them exactly; none was read" % (
            folder.name, "; ".join(rows))
    return None, ""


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
        if resolved is None and not p.is_absolute() and fence_mark_resolved_on():
            resolved, named = _named_folder_lookup(s)
            if resolved is None and named is not None:
                resolved, _several = _same_file_by_name(named, Path(s).name)
                if resolved is None:
                    return None, f"File not found: {s}" + (_several or _similar_names(named, s))
        if resolved is None:
            return None, f"File not found: {s}" + (_current_project_hint(s) if roots is None and not p.is_absolute() else "")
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


def _docx_walk(elem: ET.Element, mode: str, parts: list[str]) -> None:
    """Collect the text under `elem`. mode "accepted" = every tracked change accepted (inserted text kept, deleted text dropped, a
    move read at its new place); "original" = every change rejected (inserted text dropped, deleted text restored, a move at its old place)."""
    for child in elem:
        tag = child.tag
        if tag in (f"{_W_NS}ins", f"{_W_NS}moveTo"):
            if mode != "original":
                _docx_walk(child, mode, parts)
        elif tag in (f"{_W_NS}del", f"{_W_NS}moveFrom"):
            if mode == "original":
                _docx_walk(child, mode, parts)
        elif tag in (f"{_W_NS}t", f"{_W_NS}delText"):
            if child.text:
                parts.append(child.text)
        elif tag == f"{_W_NS}tab":
            parts.append("\t")
        elif tag in (f"{_W_NS}br", f"{_W_NS}cr"):
            parts.append("\n")
        else:
            _docx_walk(child, mode, parts)


def _docx_paragraph_text(p_elem: ET.Element, mode: str = "accepted") -> str:
    parts: list[str] = []
    _docx_walk(p_elem, mode, parts)
    return "".join(parts).strip()


def _docx_table_lines(tbl_elem: ET.Element, mode: str = "accepted") -> list[str]:
    rows: list[str] = []
    for tr in tbl_elem.findall(f"./{_W_NS}tr"):
        cells: list[str] = []
        for tc in tr.findall(f"./{_W_NS}tc"):
            cell_ps = [_docx_paragraph_text(p, mode) for p in tc.iter(f"{_W_NS}p")]
            cell_text = " ".join(t for t in cell_ps if t).replace("|", "\\|").replace("\n", " ")
            cells.append(cell_text)
        if any(cells):
            rows.append("| " + " | ".join(cells) + " |")
    if len(rows) >= 2:
        ncols = rows[0].count("|") - 1
        sep = "| " + " | ".join("---" for _ in range(max(1, ncols))) + " |"
        rows.insert(1, sep)
    return rows


def _docx_body_blocks(parent: ET.Element) -> list[ET.Element]:
    """Body children, with block-level content controls (<w:sdt>) opened up
    so their paragraphs and tables are read, not dropped."""
    out: list[ET.Element] = []
    for child in list(parent):
        if child.tag == f"{_W_NS}sdt":
            content = child.find(f"./{_W_NS}sdtContent")
            if content is not None:
                out.extend(_docx_body_blocks(content))
        else:
            out.append(child)
    return out


def docx_clauses_on(env=None) -> bool:
    """Kill switch CRISSA_DOCX_CLAUSES (default 1; 0 = Word text as before: no clause numbers, no header / footer text)."""
    e = os.environ if env is None else env
    return str(e.get("CRISSA_DOCX_CLAUSES", "1")).strip().lower() not in ("0", "false", "no", "off", "")


def _roman(n: int, upper: bool) -> str:
    out = ""
    for v, r in ((1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"), (50, "L"), (40, "XL"),
                 (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
        while n >= v:
            out += r
            n -= v
    return out if upper else out.lower()


def _num_format(n: int, fmt: str) -> str | None:
    """One counter value in a Word number format; None when the format cannot be resolved."""
    if fmt == "decimal":
        return str(n)
    if fmt == "decimalZero":
        return f"{n:02d}"
    if fmt in ("lowerLetter", "upperLetter") and n >= 1:
        t = ""
        k = n
        while k > 0:
            k, rem = divmod(k - 1, 26)
            t = chr(97 + rem) + t
        return t if fmt == "lowerLetter" else t.upper()
    if fmt in ("lowerRoman", "upperRoman") and n >= 1:
        return _roman(n, fmt == "upperRoman")
    return None


class _DocxNumbering:
    """The clause numbers Word shows, from numbering.xml level counters (and a paragraph style's own numPr)."""

    def __init__(self, zf: zipfile.ZipFile):
        self.levels: dict[str, dict[int, tuple[int, str, str]]] = {}   # numId -> ilvl -> (start, fmt, lvlText)
        self.style_num: dict[str, tuple[str, int]] = {}                 # styleId -> (numId, ilvl)
        self.counters: dict[str, list[int]] = {}
        self.unresolved = 0
        names = zf.namelist()
        if "word/numbering.xml" in names:
            try:
                self._load_numbering(ET.fromstring(_read_zip_member(zf, "word/numbering.xml")))
            except ET.ParseError:
                self.levels = {}
        if "word/styles.xml" in names:
            try:
                self._load_styles(ET.fromstring(_read_zip_member(zf, "word/styles.xml")))
            except ET.ParseError:
                pass

    def _load_numbering(self, root: ET.Element) -> None:
        abstract: dict[str, dict[int, tuple[int, str, str]]] = {}
        for an in root.findall(f"./{_W_NS}abstractNum"):
            aid = an.attrib.get(f"{_W_NS}abstractNumId", "")
            lv: dict[int, tuple[int, str, str]] = {}
            for lvl in an.findall(f"./{_W_NS}lvl"):
                try:
                    il = int(lvl.attrib.get(f"{_W_NS}ilvl", ""))
                except ValueError:
                    continue
                st = lvl.find(f"./{_W_NS}start")
                nf = lvl.find(f"./{_W_NS}numFmt")
                lt = lvl.find(f"./{_W_NS}lvlText")
                try:
                    start = int(st.attrib.get(f"{_W_NS}val", "1")) if st is not None else 1
                except ValueError:
                    start = 1
                lv[il] = (start, nf.attrib.get(f"{_W_NS}val", "decimal") if nf is not None else "decimal",
                          lt.attrib.get(f"{_W_NS}val", "") if lt is not None else "")
            abstract[aid] = lv
        for num in root.findall(f"./{_W_NS}num"):
            nid = num.attrib.get(f"{_W_NS}numId", "")
            ref = num.find(f"./{_W_NS}abstractNumId")
            if ref is not None and ref.attrib.get(f"{_W_NS}val", "") in abstract:
                self.levels[nid] = dict(abstract[ref.attrib[f"{_W_NS}val"]])

    def _load_styles(self, root: ET.Element) -> None:
        for st in root.findall(f"./{_W_NS}style"):
            sid = st.attrib.get(f"{_W_NS}styleId", "")
            np_ = st.find(f"./{_W_NS}pPr/{_W_NS}numPr")
            if np_ is None:
                continue
            nid = np_.find(f"./{_W_NS}numId")
            il = np_.find(f"./{_W_NS}ilvl")
            if nid is not None:
                try:
                    self.style_num[sid] = (nid.attrib.get(f"{_W_NS}val", ""), int(il.attrib.get(f"{_W_NS}val", "0")) if il is not None else 0)
                except ValueError:
                    pass

    def label(self, p: ET.Element) -> str:
        """The clause number of this paragraph ('6.2'), or '' (no numbering, a bullet, or one that cannot be resolved)."""
        ppr = p.find(f"./{_W_NS}pPr")
        if ppr is None:
            return ""
        np_ = ppr.find(f"./{_W_NS}numPr")
        nid, il = None, 0
        if np_ is not None:
            e = np_.find(f"./{_W_NS}numId")
            l_ = np_.find(f"./{_W_NS}ilvl")
            if e is not None:
                nid = e.attrib.get(f"{_W_NS}val", "")
            try:
                il = int(l_.attrib.get(f"{_W_NS}val", "0")) if l_ is not None else 0
            except ValueError:
                il = 0
        if nid is None:
            ps = ppr.find(f"./{_W_NS}pStyle")
            sn = self.style_num.get(ps.attrib.get(f"{_W_NS}val", "")) if ps is not None else None
            if sn is None:
                return ""
            nid, il = sn
        if nid in ("", "0"):
            return ""
        lv = self.levels.get(nid)
        if not lv or il not in lv:
            self.unresolved += 1
            return ""
        _start, fmt, text = lv[il]
        if fmt == "bullet" or fmt == "none":
            return ""
        cnt = self.counters.setdefault(nid, [])
        while len(cnt) <= il:
            cnt.append(lv.get(len(cnt), (1, "", ""))[0] - 1)
        cnt[il] += 1
        for k in range(il + 1, len(cnt)):
            cnt[k] = lv.get(k, (1, "", ""))[0] - 1
        out = text
        for k in range(il + 1):
            tok = f"%{k + 1}"
            if tok in out:
                kfmt = lv.get(k, (1, "decimal", ""))[1]
                val = _num_format(cnt[k] if k < len(cnt) else 1, kfmt)
                if val is None:
                    self.unresolved += 1
                    return ""
                out = out.replace(tok, val)
        if "%" in out or not out.strip():
            self.unresolved += 1
            return ""
        return out.strip()


def _docx_header_footer_texts(zf: zipfile.ZipFile, root: ET.Element) -> tuple[list[str], list[str]]:
    """Header and footer text, each distinct text once (not once per page / section kind)."""
    names = set(zf.namelist())
    rels: dict[str, str] = {}
    if "word/_rels/document.xml.rels" in names:
        try:
            for r in ET.fromstring(_read_zip_member(zf, "word/_rels/document.xml.rels")):
                tgt = r.attrib.get("Target", "")
                tgt = tgt.lstrip("/")
                rels[r.attrib.get("Id", "")] = tgt if tgt.startswith("word/") else "word/" + tgt
        except ET.ParseError:
            return [], []
    heads: list[str] = []
    foots: list[str] = []
    for sect in root.iter(f"{_W_NS}sectPr"):
        for kind, bucket in (("headerReference", heads), ("footerReference", foots)):
            for ref in sect.findall(f"./{_W_NS}{kind}"):
                member = rels.get(ref.attrib.get(f"{_R_NS}id", ""), "")
                if member not in names:
                    continue
                try:
                    part = ET.fromstring(_read_zip_member(zf, member))
                except ET.ParseError:
                    continue
                txt = "\n".join(t for t in (_docx_paragraph_text(p) for p in part.iter(f"{_W_NS}p")) if t)
                if txt and txt not in bucket:
                    bucket.append(txt)
    return heads, foots


def docx_marks_on(env=None) -> bool:
    """Kill switch CRISSA_DOCX_MARKS (default 1; 0 = today's reader: tracked changes read as accepted without a word about them,
    comments and footnotes not read)."""
    e = os.environ if env is None else env
    return str(e.get("CRISSA_DOCX_MARKS", "1")).strip().lower() not in ("0", "false", "no", "off", "")


def _docx_mark_counts(root: ET.Element) -> dict:
    """How many tracked changes the body holds. A mark on a paragraph's or a row's own properties is not a text change."""
    skip = {id(c) for tag in ("rPr", "trPr", "pPr") for el in root.iter(f"{_W_NS}{tag}") for c in el}
    def n(tag: str) -> int:
        return sum(1 for el in root.iter(f"{_W_NS}{tag}") if id(el) not in skip)
    return {"insertions": n("ins"), "deletions": n("del"), "moves": n("moveFrom")}


def _docx_note_lines(zf: zipfile.ZipFile, member: str, tag: str, label: str) -> list[str]:
    """The comments / footnotes / endnotes of one part, one line each ("" list when the part is absent)."""
    if member not in zf.namelist():
        return []
    try:
        root = ET.fromstring(_read_zip_member(zf, member))
    except (ET.ParseError, ValueError):
        return []
    out: list[str] = []
    for el in root.findall(f"./{_W_NS}{tag}"):
        if el.attrib.get(f"{_W_NS}type", "") in ("separator", "continuationSeparator", "continuationNotice"):
            continue
        txt = " ".join(t for t in (_docx_paragraph_text(p) for p in el.iter(f"{_W_NS}p")) if t)
        if not txt:
            continue
        who = el.attrib.get(f"{_W_NS}author", "")
        out.append(f"[{label} {el.attrib.get(f'{_W_NS}id', '?')}{(' by ' + who) if who else ''}] {txt}")
    return out


def read_docx(path: Path, *, list_only: bool = False, changes: str = "accepted", with_notes: bool = False) -> tuple[str, dict]:
    """changes: "accepted" (the default, as always) or "original" (every tracked change rejected). with_notes: the comments, footnotes
    and endnotes follow the text, and the tracked-change / note counts go to meta. The default call reads exactly as before."""
    clauses = docx_clauses_on()
    marks = docx_marks_on()
    mode = "original" if (marks and str(changes or "").strip().lower() == "original") else "accepted"
    notes: dict[str, list[str]] = {}
    with zipfile.ZipFile(path, "r") as zf:
        if "word/document.xml" not in zf.namelist():
            raise ValueError("Not a valid .docx archive (missing word/document.xml)")
        root = ET.fromstring(_read_zip_member(zf, "word/document.xml"))
        numbering = _DocxNumbering(zf) if clauses else None
        heads, foots = _docx_header_footer_texts(zf, root) if clauses else ([], [])
        if marks and (with_notes or list_only):
            notes["Comments"] = _docx_note_lines(zf, "word/comments.xml", "comment", "Comment")
            notes["Footnotes"] = _docx_note_lines(zf, "word/footnotes.xml", "footnote", "Footnote")
            notes["Endnotes"] = _docx_note_lines(zf, "word/endnotes.xml", "endnote", "Endnote")
    body = root.find(f"./{_W_NS}body")
    if body is None:
        return "", {"format": "docx", "paragraphs": 0, "tables": 0}
    blocks: list[str] = []
    p_count = 0
    t_count = 0
    for child in _docx_body_blocks(body):
        if child.tag == f"{_W_NS}p":
            txt = _docx_paragraph_text(child, mode)
            lab = numbering.label(child) if numbering is not None else ""
            if txt:
                p_count += 1
                blocks.append(f"{lab} {txt}" if lab else txt)
        elif child.tag == f"{_W_NS}tbl":
            t_rows = _docx_table_lines(child, mode)
            if t_rows:
                t_count += 1
                blocks.append("\n".join(t_rows))
    meta = {"format": "docx", "paragraphs": p_count, "tables": t_count}
    if numbering is not None:
        meta["numbering_unresolved"] = numbering.unresolved
    if marks and (with_notes or list_only):
        meta["marks"] = dict(_docx_mark_counts(root), comments=len(notes["Comments"]), footnotes=len(notes["Footnotes"]),
                             endnotes=len(notes["Endnotes"]))
        meta["changes_mode"] = mode
    if list_only:
        meta["chars"] = len("\n\n".join(blocks))
        return f"Word document {path.name}: {p_count} paragraphs, {t_count} tables.", meta
    if heads:
        blocks.insert(0, "[Header] " + "\n".join(heads))
    if foots:
        blocks.append("[Footer] " + "\n".join(foots))
    if with_notes:
        for label in ("Comments", "Footnotes", "Endnotes"):
            if notes.get(label):
                blocks.append(f"[{label}]\n" + "\n".join(notes[label]))
    return "\n\n".join(blocks), meta


# ---------------------------------------------------------------------------
# DOCX redline as DATA (b31 N4): the tracked changes and comments of a Word file, one record each, in the document's order.
# A pure reader: it states what the file records and judges nothing.
# ---------------------------------------------------------------------------
REDLINE_ENV = "CRISSA_JOB_REDLINE"


def redline_mode(env=None) -> str:
    """(CRISSA_JOB_REDLINE, code default 'report'; b31 N4.) A job that reads a Word file with tracked changes or comments: '1' = the fill
    is shown the file's own list of them (kind, clause, author, date, the exact words) beside the accepted text, a clause struck out whole
    is a place the reader and the review can cite, and the filled file says the changes were listed; 'report' = the list is built and kept
    in the job's record and nothing else changes; '0' = the job road of before, to the character. Returns '1' | 'report' | '0'."""
    e = os.environ if env is None else env
    v = str(e.get(REDLINE_ENV, "report")).strip().lower()
    if v in ("0", "false", "no", "off"):
        return "0"
    return "1" if v in ("1", "true", "yes", "on") else "report"


REDLINE_PLACE_ENV = "CRISSA_JOB_REDLINE_PLACE"


def redline_place_on(env=None) -> bool:
    """(CRISSA_JOB_REDLINE_PLACE, code default 0; b31 S2.) 1 = each line of the change list also names the sub-item it sits in ('3.1(d)') and
    shows a few words of the accepted text before and after the change (helpers_call.redline_lines). 0 = the list of before, to the character.
    The reader (docx_redline) always holds the place as data; only the listing reads this switch."""
    e = os.environ if env is None else env
    return str(e.get(REDLINE_PLACE_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


_RL_KIND = {"ins": "inserted", "del": "deleted", "moveFrom": "moved_out", "moveTo": "moved_in"}
_RL_PROPS = ("pPr", "rPr", "sectPr", "tblPr", "trPr", "tcPr")


def _rl_clause_of(line: str) -> str:
    """The clause number a line starts with ('' when it starts with none): the job road's own rule (review_call._SIL_HEAD)."""
    from .review_call import _SIL_HEAD
    m = _SIL_HEAD.match(line or "")
    return m.group(1).lower() if (m and ("." in m.group(1) or m.group(2))) else ""


def _rl_walk(el: ET.Element, st: dict) -> None:
    for ch in el:
        tag = ch.tag
        if not isinstance(tag, str):
            continue
        local = tag[len(_W_NS):] if tag.startswith(_W_NS) else ""
        if local in _RL_PROPS:
            continue
        if local in _RL_KIND:
            outer = st["stack"][-1] if st["stack"] else None
            rec = {"kind": _RL_KIND[local], "buf": [], "author": ch.attrib.get(f"{_W_NS}author", ""),
                   "date": ch.attrib.get(f"{_W_NS}date", ""),
                   "within": ("%s by %s" % (outer["kind"], outer["author"] or "unknown")) if outer else ""}
            rec["a0"] = st["acc_n"]
            st["para"].append(rec)
            st["stack"].append(rec)
            for c in st["open"].values():
                c["buf"].append(" ")
            _rl_walk(ch, st)
            rec["a1"] = st["acc_n"]
            st["stack"].pop()
            for c in st["open"].values():
                c["buf"].append(" ")
        elif local == "commentRangeStart":
            cid = ch.attrib.get(f"{_W_NS}id", "")
            st["open"][cid] = st["open"].get(cid) or {"clause_p": st["para_no"], "buf": []}
        elif local == "commentRangeEnd":
            cid = ch.attrib.get(f"{_W_NS}id", "")
            if cid in st["open"]:
                st["done"][cid] = st["open"].pop(cid)
        elif local in ("t", "delText", "tab", "br", "cr"):
            piece = (ch.text or "") if local in ("t", "delText") else ("\t" if local == "tab" else "\n")
            if piece:
                if local != "delText" and not any(m["kind"] in ("deleted", "moved_out") for m in st["stack"]):
                    st["acc"].append(piece)                 # the accepted reading of this paragraph so far (b31 S2: the place of a change)
                    st["acc_n"] += len(piece)
                if st["stack"]:
                    st["stack"][-1]["buf"].append(piece)
                for c in st["open"].values():
                    c["buf"].append(piece)
        else:
            _rl_walk(ch, st)


_RL_LEAD_ITEM = re.compile(r"^\s*(?:(?:[A-Za-z]\.)?\d+(?:\.\d+)*[.):]?\s+)?(\((?:[A-Za-z]{1,4}|\d{1,2})\))\s")
_RL_INLINE_ITEM = re.compile(r"(?:^|[:;]\s+|[;,]\s+(?:and|or)\s+|\s(?:and|or)\s+)(\((?:[A-Za-z]{1,4}|\d{1,2})\))\s")
RL_CONTEXT_WORDS = 5
RL_CONTEXT_CHARS = 42


def _rl_words_edge(text: str, end: str) -> str:
    """The last (end='before') or first (end='after') few words of a text, cut at a word end, at most RL_CONTEXT_CHARS characters."""
    w = str(text or "").split()
    if not w:
        return ""
    w = w[-RL_CONTEXT_WORDS:] if end == "before" else w[:RL_CONTEXT_WORDS]
    out = " ".join(w)
    while len(out) > RL_CONTEXT_CHARS and len(w) > 1:
        w = w[1:] if end == "before" else w[:-1]
        out = " ".join(w)
    return out[-RL_CONTEXT_CHARS:] if end == "before" else out[:RL_CONTEXT_CHARS]


def _rl_place(clause: str, lead: str, acc: str, a0: int) -> str:
    """The clause plus the sub-item a change sits in: the item the paragraph itself starts with (a lettered or numbered paragraph under a
    clause), then the last item marker standing before the change inside the paragraph ('; (d) is developed ...'). Structure only: a
    parenthesised letter or number that opens a paragraph or follows a colon, a semicolon, 'and' or 'or'. '' when there is no clause."""
    if not clause:
        return ""
    subs = [lead] if lead else []
    last = None
    for m in _RL_INLINE_ITEM.finditer(acc[:a0] + " "):
        last = m.group(1)
    if last and last not in subs:
        subs.append(last)
    return clause + "".join(subs)


def docx_redline(path: Path) -> dict:
    """The tracked changes and comments of a .docx as data, in the document's order (b31 N4).
    {'changes': [{n, kind, text, author, date, clause, within, whole, at}], 'comments': [{n, author, date, text, on, clause}],
     'struck': [{clause, line, author, date}]}.
    kind = what the file records: inserted | deleted | moved_out | moved_in. text = exactly the words of that mark (a mark inside another
    mark keeps its own words and names the outer one in 'within'). author and date are the file's own strings. clause = the clause number of
    the paragraph the mark sits in, by the rule the job road uses for the accepted text (a paragraph that is only in the original reading
    gets its own number from that reading; an unnumbered one takes the numbered line above it). whole = the mark is the whole paragraph
    (a clause struck out whole, or a clause put in whole). 'struck' = the paragraphs that exist only in the original reading, with their
    line as the original reads it. at = the first words of that paragraph (for a mark above the first numbered line). A comment's 'on' = the words its range holds (deleted words included). {} when the file has none."""
    out: dict = {"changes": [], "comments": [], "struck": []}
    try:
        clauses = docx_clauses_on()
        with zipfile.ZipFile(path, "r") as zf:
            if "word/document.xml" not in zf.namelist():
                return out
            root = ET.fromstring(_read_zip_member(zf, "word/document.xml"))
            numbering = _DocxNumbering(zf) if clauses else None
            cmeta: dict = {}
            if "word/comments.xml" in zf.namelist():
                try:
                    croot = ET.fromstring(_read_zip_member(zf, "word/comments.xml"))
                except ET.ParseError:
                    croot = None
                for c in (croot.findall(f"./{_W_NS}comment") if croot is not None else []):
                    txt = " ".join(t for t in (_docx_paragraph_text(p) for p in c.iter(f"{_W_NS}p")) if t)
                    cmeta[c.attrib.get(f"{_W_NS}id", "")] = {"author": c.attrib.get(f"{_W_NS}author", ""),
                                                           "date": c.attrib.get(f"{_W_NS}date", ""), "text": txt}
        body = root.find(f"./{_W_NS}body")
        if body is None:
            return out
        st = {"stack": [], "open": {}, "done": {}, "para": [], "para_no": 0, "acc": [], "acc_n": 0}
        cur = {"acc": "", "orig": ""}              # the numbered line above, in the accepted and in the original reading
        para_clause: dict = {}
        n = 0
        for blk in _docx_body_blocks(body):
            if blk.tag == f"{_W_NS}p":
                paras, own_label = [blk], True
            elif blk.tag == f"{_W_NS}tbl":
                paras, own_label = list(blk.iter(f"{_W_NS}p")), False
            else:
                continue
            for p in paras:
                lab = numbering.label(p) if (own_label and numbering is not None) else ""
                acc, orig = _docx_paragraph_text(p, "accepted"), _docx_paragraph_text(p, "original")
                st["para"], st["para_no"], st["acc"], st["acc_n"] = [], st["para_no"] + 1, [], 0
                _rl_walk(p, st)
                for c in st["open"].values():
                    c["buf"].append(" ")
                line_a = ("%s %s" % (lab, acc)).strip() if acc else ""
                line_o = ("%s %s" % (lab, orig)).strip() if orig else ""
                own = _rl_clause_of(line_a or line_o)
                if line_a:
                    cur["acc"] = _rl_clause_of(line_a) or cur["acc"]
                if line_o:
                    cur["orig"] = _rl_clause_of(line_o) or cur["orig"]
                struck = bool(orig) and not acc
                clause = own or (cur["orig"] if struck else cur["acc"])
                para_clause[st["para_no"]] = clause
                whole = struck or (bool(acc) and not orig)
                first_author = ""
                acc_text = "".join(st["acc"])
                lm = _RL_LEAD_ITEM.match(line_a or line_o)
                lead = lm.group(1) if lm else ""
                for rec in st["para"]:
                    text = "".join(rec["buf"])
                    if not text.strip():
                        continue
                    n += 1
                    place = _rl_place(clause, lead, acc_text, rec.get("a0", 0))
                    first_author = first_author or rec["author"]
                    out["changes"].append({"n": n, "kind": rec["kind"], "text": text, "author": rec["author"], "date": rec["date"],
                                           "clause": clause, "within": rec["within"], "whole": whole,
                                           "at": " ".join((line_a or line_o).split())[:60],
                                           "place": place, "sub": place[len(clause):],
                                           "before": "" if whole else _rl_words_edge(acc_text[:rec.get("a0", 0)], "before"),
                                           "after": "" if whole else _rl_words_edge(acc_text[rec.get("a1", 0):], "after")})
                if struck:
                    out["struck"].append({"clause": clause, "line": line_o, "author": first_author,
                                          "date": next((r["date"] for r in st["para"] if r["author"] == first_author), "")})
        order = []
        for cid, c in list(st["done"].items()) + list(st["open"].items()):
            order.append((c["clause_p"], cid, c))
        order.sort(key=lambda t: (t[0], str(t[1])))
        for i, (pno, cid, c) in enumerate(order, 1):
            meta = cmeta.get(cid)
            if meta is None:
                continue
            out["comments"].append({"n": i, "author": meta["author"], "date": meta["date"], "text": meta["text"],
                                    "on": " ".join("".join(c["buf"]).split()), "clause": para_clause.get(pno, "")})
        for cid, meta in cmeta.items():                   # a comment with no range in the body: listed with no words and no clause
            if cid not in st["done"] and cid not in st["open"]:
                k = len(out["comments"]) + 1
                out["comments"].append({"n": k, "author": meta["author"], "date": meta["date"], "text": meta["text"], "on": "", "clause": ""})
        return out
    except (zipfile.BadZipFile, ET.ParseError, ValueError, KeyError, OSError):
        return {"changes": [], "comments": [], "struck": []}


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


_BUILTIN_DATE_FMTS = {14, 15, 16, 17, 18, 19, 20, 21, 22, 45, 46, 47}
_BUILTIN_PCT_FMTS = {9: 0, 10: 2}
_BUILTIN_CURR_FMTS = {
    5: ("$", 0), 6: ("$", 0), 7: ("$", 2), 8: ("$", 2),
    41: ("", 0), 42: ("$", 0), 43: ("", 2), 44: ("$", 2),
}


def _xlsx_pos_section(fmt: str) -> str:
    """First (positive) section of an Excel numFmt code, splitting on ';' outside quotes and escapes."""
    in_q = False
    esc = False
    for idx, ch in enumerate(fmt):
        if esc:
            esc = False
            continue
        if ch == "\\" and not in_q:
            esc = True
            continue
        if ch == '"':
            in_q = not in_q
        elif ch == ";" and not in_q:
            return fmt[:idx]
    return fmt


def _xlsx_decimals(code: str) -> int:
    m = re.search(r"\.(0+)", code)
    return len(m.group(1)) if m else 0


def _xlsx_style_kinds(zf: zipfile.ZipFile) -> dict[int, tuple]:
    """cellXfs index -> ('date', 0) | ('pct', decimals) | ('elapsed', 0) | ('curr', decimals, sym) | ('mult', decimals, sfx)."""
    if "xl/styles.xml" not in zf.namelist():
        return {}
    try:
        return xlsx_style_kinds_from_bytes(_read_zip_member(zf, "xl/styles.xml"))
    except Exception:
        return {}


def xlsx_style_kinds_from_bytes(raw: bytes) -> dict[int, tuple]:
    root = ET.fromstring(raw)
    codes: dict[int, str] = {}
    nf = root.find(f"./{_S_NS}numFmts")
    if nf is not None:
        for e in nf.findall(f"./{_S_NS}numFmt"):
            try:
                codes[int(e.attrib.get("numFmtId", ""))] = e.attrib.get("formatCode", "")
            except ValueError:
                pass
    out: dict[int, tuple] = {}
    xfs = root.find(f"./{_S_NS}cellXfs")
    if xfs is None:
        return out
    for i, xf in enumerate(xfs.findall(f"./{_S_NS}xf")):
        try:
            fid = int(xf.attrib.get("numFmtId", "0"))
        except ValueError:
            continue
        pos_raw = _xlsx_pos_section(codes.get(fid, ""))
        raw_code = re.sub(r'"[^"]*"|\\.', "", pos_raw)
        code = re.sub(r"\[[^\]]*\]", "", raw_code)
        if fid == 46 or (fid >= 164 and re.search(r"\[(h+|m+|s+)\]", raw_code, re.I)):
            out[i] = ("elapsed", 0)          # [h]:mm = a length of time, never a date
        elif fid in _BUILTIN_PCT_FMTS:
            out[i] = ("pct", _BUILTIN_PCT_FMTS[fid])
        elif "%" in code:
            out[i] = ("pct", _xlsx_decimals(code))
        elif fid in _BUILTIN_DATE_FMTS or (fid >= 164 and re.search(r"[ymd]", code, re.I) and not re.search(r"[0#]", code)):
            out[i] = ("date", 0)
        elif fid in _BUILTIN_CURR_FMTS:
            sym, dec = _BUILTIN_CURR_FMTS[fid]
            out[i] = ("curr", dec, sym)
        elif pos_raw and re.search(r"[0#]", code):
            pos_nobrk = re.sub(r"\[[^\]]*\]", "", pos_raw)
            cm = re.search(r"\[\$([$€£])(?:-[0-9a-fA-F]+)?\]", pos_raw)
            csym = cm.group(1) if cm else ""
            if not csym:
                cm2 = re.search(r"([$€£])", code)
                csym = cm2.group(1) if cm2 else ""
            if not csym:
                cm3 = re.search(r'"\s*([$€£])\s*"|\\([$€£])', pos_nobrk)
                csym = (cm3.group(1) or cm3.group(2)) if cm3 else ""
            if csym:
                out[i] = ("curr", _xlsx_decimals(code), csym)
            else:
                mm = re.search(r'[0#](?:\.(0+))?\s*(?:"([xX])"|\\([xX]))\s*$', pos_nobrk.strip())
                if mm:
                    out[i] = ("mult", len(mm.group(1)) if mm.group(1) else 0, mm.group(2) or mm.group(3))
    return out


def _xlsx_date1904(zf: zipfile.ZipFile) -> bool:
    """True when the workbook's own flag (workbookPr date1904) says its serial dates count from 1904-01-01."""
    try:
        wb = ET.fromstring(_read_zip_member(zf, "xl/workbook.xml"))
    except Exception:
        return False
    pr = wb.find(f"./{_S_NS}workbookPr")
    return pr is not None and str(pr.attrib.get("date1904", "")).strip().lower() in ("1", "true")


def _xlsx_format_number(raw: str, kind: tuple | None, date1904: bool = False) -> str:
    if not kind:
        return raw
    try:
        num = float(raw)
    except (TypeError, ValueError):
        return raw
    if num != num or abs(num) == float("inf"):
        return raw
    if kind[0] == "elapsed":
        if num < 0 or num > 1e7:
            return raw
        mins = int(round(num * 24 * 60))
        return f"{mins // 60}:{mins % 60:02d} [{raw}]"
    if kind[0] == "date":
        if (0 if date1904 else 1) <= num < 2958466:
            import datetime as _dt
            try:
                epoch = _dt.date(1904, 1, 1) if date1904 else _dt.date(1899, 12, 30)
                return (epoch + _dt.timedelta(days=int(num))).isoformat()
            except (OverflowError, ValueError):
                return raw
        return raw
    if kind[0] == "curr":
        dec = kind[1]
        sym = kind[2] if len(kind) > 2 else ""
        sign = "-" if num < 0 else ""
        return f"{sign}{sym}{abs(num):,.{dec}f} [{raw}]"
    if kind[0] == "mult":
        dec = kind[1]
        sfx = kind[2] if len(kind) > 2 else "x"
        return f"{num:.{dec}f}{sfx} [{raw}]"
    pct = f"{num * 100:.{kind[1]}f}%"
    return f"{pct} [{raw}]"


def _xlsx_parse_sheet(zf: zipfile.ZipFile, member: str, shared: list[str], max_rows: int = 500,
                      fresh: dict | None = None, sheet_name: str = "") -> list[list[str]]:
    root = ET.fromstring(_read_zip_member(zf, member))
    sdata = root.find(f"./{_S_NS}sheetData")
    if sdata is None:
        return []
    kinds = _xlsx_style_kinds(zf)
    d1904 = _xlsx_date1904(zf)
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
                    try:
                        _sidx = int(c_el.attrib.get("s", "-1"))
                    except ValueError:
                        _sidx = -1
                    val = _xlsx_format_number(v_el.text, kinds.get(_sidx), d1904)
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
# PDF reader (poppler `pdftotext` / `pdfinfo` subprocess, optional pypdf fallback,
# local `tesseract` OCR fallback on blank/scanned pages — never ocrmypdf)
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


def _ocr_pdf_pages(path: Path, page_numbers: list[int], *, env=None) -> tuple[dict[int, str], dict]:
    """Run local tesseract OCR (Apache-2.0 only; never ocrmypdf) on specific 1-based PDF pages.

    Renders each requested scanned page with pdftoppm into a scratch temp folder and runs
    `tesseract <png> stdout`. Page-capped and timeout-bounded; source PDF is never modified.
    Returns ({page_no: text}, info_dict).
    """
    info: dict = {"used": False, "pages": [], "missing": "", "capped": 0, "errors": [], "timed_out": []}
    if not page_numbers:
        return {}, info
    tesseract = shutil.which("tesseract")
    pdftoppm = shutil.which("pdftoppm")
    if not tesseract:
        info["missing"] = "tesseract"
        return {}, info
    if not pdftoppm:
        info["missing"] = "pdftoppm"
        return {}, info

    cap = ocr_max_pages(env)
    todo = page_numbers[:cap]
    if len(page_numbers) > cap:
        info["capped"] = len(page_numbers) - cap

    results: dict[int, str] = {}
    with tempfile.TemporaryDirectory(prefix="crissa-ocr-") as td:
        tdir = Path(td)
        for pno in todo:
            prefix = tdir / f"p{pno}"
            try:
                rr = subprocess.run(
                    [pdftoppm, "-png", "-r", str(OCR_DPI), "-f", str(pno), "-l", str(pno), str(path), str(prefix)],
                    capture_output=True,
                    text=True,
                    stdin=subprocess.DEVNULL,
                    timeout=OCR_TIMEOUT_S,
                )
                if rr.returncode != 0:
                    info["errors"].append(f"page {pno}: pdftoppm failed (exit {rr.returncode})")
                    continue
                imgs = sorted(tdir.glob(f"p{pno}*.png"))
                if not imgs:
                    info["errors"].append(f"page {pno}: pdftoppm produced no image")
                    continue
                tr = subprocess.run(
                    [tesseract, str(imgs[0]), "stdout"],
                    capture_output=True,
                    text=True,
                    stdin=subprocess.DEVNULL,
                    timeout=OCR_TIMEOUT_S,
                )
                if tr.returncode != 0:
                    info["errors"].append(f"page {pno}: tesseract failed (exit {tr.returncode})")
                    continue
                txt = (tr.stdout or "").strip()
                results[pno] = txt
                info["pages"].append(pno)
                info["used"] = True
            except subprocess.TimeoutExpired:
                info["errors"].append(f"page {pno}: OCR timed out after {int(OCR_TIMEOUT_S)} s")
                info["timed_out"].append(pno)
            except OSError as exc:
                info["errors"].append(f"page {pno}: {type(exc).__name__}")
            finally:
                for img in tdir.glob(f"p{pno}*.png"):
                    try:
                        img.unlink()
                    except OSError:
                        pass
    return results, info


def _split_pdftotext_pages(raw_stdout: str, first_page: int, expected_count: int | None) -> list[tuple[int, str]]:
    """Split pdftotext stdout on form-feeds (\f) into [(1-based page_no, page_text)]."""
    parts = raw_stdout.split("\f")
    # pdftotext emits a trailing form-feed after the last page
    if parts and parts[-1] == "":
        parts = parts[:-1]
    if not parts and expected_count and expected_count > 0:
        parts = [""] * expected_count
    elif not parts:
        parts = [""]
    return [(first_page + i, p.strip()) for i, p in enumerate(parts)]


def _apply_pdf_ocr(path: Path, page_pairs: list[tuple[int, str]], meta: dict, *, env=None) -> tuple[str, dict]:
    """Run local OCR on blank/scanned pages when CRISSA_PDF_OCR is on, tagging every OCR passage [OCR]."""
    blank_pages = [pno for pno, txt in page_pairs if len("".join(txt.split())) < OCR_MIN_PAGE_CHARS]
    if not blank_pages or not pdf_ocr_on(env):
        # No OCR attempted: preserve exact legacy output formatting
        if meta.get("backend") == "pypdf":
            return "\n\n".join(f"--- Page {pno} ---\n{txt}" for pno, txt in page_pairs), meta
        return "\f".join(txt for _, txt in page_pairs).strip(), meta

    ocr_map, oinfo = _ocr_pdf_pages(path, blank_pages, env=env)
    if oinfo.get("timed_out"):
        _OCR_TIMED_OUT[path.name] = list(oinfo["timed_out"])
        meta["ocr_timed_out"] = list(oinfo["timed_out"])
    else:
        _OCR_TIMED_OUT.pop(path.name, None)
    notes: list[str] = []
    if oinfo.get("missing"):
        tool = oinfo["missing"]
        pkg = "tesseract-ocr" if tool == "tesseract" else "poppler-utils"
        meta["ocr_missing"] = tool
        notes.append(
            f"[OCR unavailable: {len(blank_pages)} scanned page(s) had no text layer and '{tool}' is not installed. "
            f"Install {pkg} (e.g. sudo apt install {pkg}) to read scanned pages.]"
        )
    if oinfo.get("capped"):
        notes.append(
            f"[OCR page cap: OCR ran on the first {ocr_max_pages(env)} scanned page(s); "
            f"{oinfo['capped']} more scanned page(s) skipped — pass page_start/page_end to read them.]"
        )
    if oinfo.get("errors"):
        notes.append("[OCR note: " + "; ".join(oinfo["errors"][:3]) + "]")

    if not oinfo.get("used"):
        base = (
            "\n\n".join(f"--- Page {pno} ---\n{txt}" for pno, txt in page_pairs)
            if meta.get("backend") == "pypdf"
            else "\f".join(txt for _, txt in page_pairs).strip()
        )
        if not base.strip():
            meta["no_text_layer"] = True          # (b30) only notes, no page text: the work page still flags the scan (its scan_limit step)
        if notes:
            return ("\n".join(notes) + ("\n\n" + base if base else "")).strip(), meta
        return base, meta

    meta["ocr_used"] = True
    meta["ocr_pages"] = list(oinfo["pages"])
    meta["ocr_chars"] = {int(pno): len("".join(str(t or "").split())) for pno, t in ocr_map.items()}      # S103: the count of characters the OCR recognised, page by page (a fact of the reader)
    blocks: list[str] = list(notes)
    for pno, txt in page_pairs:
        if pno in ocr_map:
            body = ocr_map[pno] or "(no text recognized by OCR)"
            blocks.append(f"--- Page {pno} [OCR] ---\n[OCR] {body}")
        else:
            blocks.append(f"--- Page {pno} ---\n{txt}")
    return "\n\n".join(blocks).strip(), meta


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
        s_pg = max(1, int(page_start)) if page_start is not None else 1
        if page_start is not None and page_start >= 1:
            cmd += ["-f", str(int(page_start))]
        if page_end is not None and page_end >= 1:
            cmd += ["-l", str(int(page_end))]
        cmd += [str(path), "-"]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=PDF_TIMEOUT_S)
        if r.returncode != 0:
            raise RuntimeError(r.stderr.strip() or f"pdftotext failed (exit {r.returncode})")
        e_pg = min(pages, int(page_end)) if (pages and page_end is not None) else (pages or int(page_end or s_pg))
        expected = max(1, e_pg - s_pg + 1) if pages is not None else None
        page_pairs = _split_pdftotext_pages(r.stdout, s_pg, expected)
        return _apply_pdf_ocr(path, page_pairs, meta)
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
    page_pairs = [(idx + 1, (reader.pages[idx].extract_text() or "").strip()) for idx in range(s - 1, e)]
    return _apply_pdf_ocr(path, page_pairs, meta)


_A_NS = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def read_pptx(path: Path, *, list_only: bool = False) -> tuple[str, dict]:
    """(b30 T8) A slide deck's words, slide by slide (plain XML: nothing in the deck runs). Notes and pictures are not read."""
    with zipfile.ZipFile(path, "r") as zf:
        slides = sorted((n for n in zf.namelist() if re.match(r"^ppt/slides/slide\d+\.xml$", n)),
                        key=lambda n: int(re.search(r"(\d+)\.xml$", n).group(1)))
        meta = {"format": "pptx", "slides": len(slides)}
        if list_only:
            return f"Slide deck {path.name}: {len(slides)} slide(s).", meta
        out = []
        for i, n in enumerate(slides[:300], 1):
            root = ET.fromstring(read_zip_member_capped(zf, n))
            paras = []
            for para in root.iter(_A_NS + "p"):
                t = "".join(x.text or "" for x in para.iter(_A_NS + "t")).strip()
                if t:
                    paras.append(t)
            out.append(f"--- Slide {i} ---\n" + "\n".join(paras))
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


def _read_eml(path: Path, *, list_only: bool = False) -> tuple[str, dict]:
    from . import eml_reader
    return eml_reader.read_eml(path, list_only=list_only)


READERS = {".eml": _read_eml}                          # kinds read by a table entry, not by a branch of extract_document_text


def supported_ext() -> tuple:
    """The kinds of paper the kit reads: SUPPORTED_EXT, and a mail file (.eml) only while CRISSA_READ_MAIL_FILES = 1 (ships 0: a .eml is a kind the kit does not read)."""
    from . import eml_reader
    return SUPPORTED_EXT + ((".eml",) if eml_reader.mail_on() else ())


def extract_document_text(
    path: Path,
    *,
    sheet: str = "",
    page_start: int | None = None,
    page_end: int | None = None,
    list_only: bool = False,
    changes: str = "accepted",
    with_notes: bool = False,
) -> tuple[str, dict]:
    """Shared extraction helper (reusable by `read_document` AND future `add_document` ingestion). `changes` / `with_notes` reach only
    the Word reader (b31 J7); every other caller keeps the plain reading."""
    ext = path.suffix.lower()
    if ext in READERS and (ext != ".eml" or supported_ext() != SUPPORTED_EXT):                                    # b31 S103 mend 1: the reader table (data): a kind of paper and the function that reads it
        return READERS[ext](path, list_only=list_only)
    if ext == ".pdf":
        return read_pdf(path, page_start=page_start, page_end=page_end, list_only=list_only)
    if ext == ".xlsx":
        return read_xlsx(path, sheet=sheet, list_only=list_only)
    if ext == ".docx":
        return read_docx(path, list_only=list_only, changes=changes, with_notes=with_notes)
    if ext == ".pptx":
        return read_pptx(path, list_only=list_only)
    if ext == ".xls":
        raise ValueError("an old .xls workbook is read only through the intake's conversion (read_document)")
    if ext in (".csv", ".tsv"):
        return read_csv_file(path, list_only=list_only)
    if ext in supported_ext():
        raw = path.read_text(encoding="utf-8", errors="replace")
        meta = {"format": ext.lstrip("."), "chars": len(raw)}
        if list_only:
            return f"Text file {path.name}: {len(raw)} characters.", meta
        return raw, meta
    raise ValueError(f"Unsupported document type {ext!r}. Supported: {', '.join(supported_ext())}")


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
    from . import intake                                  # (b30 T8) the file intake: the type from the bytes, what reaches outside,
    act, intake_note, read_path = intake.gate(path)       # .xls by a fenced copy, one record line (CRISSA_INTAKE, report by default)
    if act == "refuse" or read_path is None:
        return intake_note
    try:
        return _read_after_intake(path, read_path, intake_note, a)
    finally:
        intake.cleanup(read_path, path)


def _read_after_intake(path: Path, read_path: Path, intake_note: str, a: dict) -> str:
    sheet = str(a.get("sheet") or "").strip()
    p_start = a.get("page_start")
    p_end = a.get("page_end")
    if p_start is not None:
        p_start = int(p_start)
    if p_end is not None:
        p_end = int(p_end)
    list_only = bool(a.get("list_only", False))
    ext = read_path.suffix.lower()
    is_docx = ext == ".docx"
    marks = is_docx and docx_marks_on()
    changes = "original" if (marks and str(a.get("changes") or "").strip().lower() == "original") else "accepted"
    by_part = parts_on() and ext in PART_EXTS
    text, meta = extract_document_text(
        read_path, sheet=sheet, page_start=p_start, page_end=p_end, list_only=list_only,
        **({"changes": changes, "with_notes": not list_only} if is_docx else {})
    )
    mline = _marks_line(meta["marks"], changes, None) if (marks and meta.get("marks")) else ""
    psize = PART_CHARS
    try:
        if a.get("max_chars") is not None:
            psize = max(500, min(PART_CHARS, int(a["max_chars"]) - 1000))
    except (TypeError, ValueError):
        psize = PART_CHARS
    part_no = n_parts = 0
    body = text
    if by_part and not list_only:
        pieces = split_parts(text, psize)
        n_parts = len(pieces)
        try:
            want = int(a.get("part")) if a.get("part") is not None else 1
        except (TypeError, ValueError):
            want = 1
        if want < 1 or want > n_parts:
            return (f"No part {want}: {path.name} has {n_parts} part{'' if n_parts == 1 else 's'} (ask part=1 to part={n_parts}).")
        part_no, body = want, pieces[want - 1]
        if n_parts > 1 and marks and meta.get("marks"):
            mline = _marks_line(meta["marks"], changes, n_parts)
    if _detail_on():
        LAST_DETAIL.update(ok=True, file=path.name, format=meta.get("format"), pages=meta.get("pages"),
                           sheets=meta.get("sheets"), sheet=sheet, page_start=p_start, page_end=p_end,
                           list_only=list_only, text=("" if list_only else body[:WORK_TEXT_CAP]),
                           truncated=(not list_only and len(body) > WORK_TEXT_CAP),
                           ocr_used=bool(meta.get("ocr_used")), ocr_pages=meta.get("ocr_pages") or [],
                           no_text_layer=(not list_only and meta.get("format") == "pdf" and (not text.strip() or bool(meta.get("no_text_layer")))))
    if list_only:
        extra = ""
        if mline:
            extra += " " + _marks_line(meta["marks"], changes, None)
        chars = meta.get("chars")
        if by_part and chars and chars > PART_CHARS:
            n = -(-chars // PART_CHARS)
            extra += f" About {chars} characters: read it in about {n} parts (part=1, part=2, ...)."
        text = text + extra
        return (intake_note + "\n" + text) if intake_note else text
    header_bits = [f"Source: {path.name} ({meta.get('format', 'file')})"]
    if meta.get("pages") is not None:
        header_bits.append(f"pages={meta['pages']}")
    if meta.get("ocr_pages"):
        header_bits.append("ocr_pages=" + ",".join(str(p) for p in meta["ocr_pages"]))
    if meta.get("sheets"):
        header_bits.append("sheets=" + ",".join(meta["sheets"]))
    if meta.get("slides") is not None:
        header_bits.append(f"slides={meta['slides']}")
    if n_parts > 1:
        header_bits.append(f"part {part_no} of {n_parts}")
    header = "[" + " | ".join(header_bits) + "]\n" + ((intake_note + "\n") if intake_note else "")
    if mline:
        header += "[" + mline + "]\n"
    if not body.strip():
        return header + "(no extractable text found)"
    foot = ""
    if n_parts > 1:
        foot = ("\n\n[End of part %d of %d. Pass part=%d to read on.]" % (part_no, n_parts, part_no + 1)
                if part_no < n_parts else "\n\n[That was the last part (%d of %d).]" % (part_no, n_parts))
    return header + body + foot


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
            if resolved.suffix.lower() not in supported_ext():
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
PROJECT_PAGES = {"plan.md": "plan", "readme.md": "readme"}      # the two pages a project folder holds of its own (the project tool writes them)


def _project_page(full_p: Path, doc_roots) -> str:
    """(b31 12-24, CRISSA_LIST_PROJECT_PAGES, default 1) 'plan' / 'readme' when the file is a project folder's OWN page: PLAN.md or README.md
    directly in <a documents folder>/Projects/<name>/. Anywhere else (the documents folder itself, a sub-folder of a project, a folder that is
    not a project) a file of that name is a document like any other: ''. The brain builds a job's document list from this listing, and the two
    pages were printed like a deal's documents; the road that builds the list in code (job_chain.folder_docs) already leaves them out.
    0 = the list as before."""
    if str(os.environ.get("CRISSA_LIST_PROJECT_PAGES", "1")).strip().lower() in ("0", "false", "no", "off", ""):   # 1 = list_documents marks a project folder's own PLAN.md / README.md as the project's own pages, not source documents; 0 = the list as before
        return ""
    kind = PROJECT_PAGES.get(full_p.name.lower())
    if not kind:
        return ""
    try:
        home = full_p.parent.parent
        return kind if any(home == Path(r) / "Projects" for r in (doc_roots or [])) else ""
    except (OSError, ValueError):
        return ""


def _project_page_mark(kind: str) -> str:
    return " | the project's own %s page (about the work itself; not a source document)" % kind


def _siblings_lines(root: Path, found: list, doc_roots=None) -> list[str]:
    """One short line per folder that held a match: the OTHER files in it (names only, at most SIBLING_MAX). A template named
    without the query word still shows. No content; the same allowlisted root and caps as the list. A project folder's own pages
    (_project_page) are named apart, on a line of their own."""
    hit = {r[1] for r in found}
    dirs = {str(Path(r[1]).parent) for r in found}
    by_dir: dict[str, list[str]] = {}
    own: dict[str, list[str]] = {}
    for _m, rel_s, _p, _sz in _scan_root(root):
        d = str(Path(rel_s).parent)
        if d in dirs and rel_s not in hit:
            (own if _project_page(Path(_p), doc_roots) else by_dir).setdefault(d, []).append(Path(rel_s).name)
    out = []
    for d in sorted(by_dir):
        names = by_dir[d][:SIBLING_MAX]
        more = len(by_dir[d]) - len(names)
        out.append("Also in this folder%s: %s%s" % ("" if d == "." else f" ({d})", ", ".join(names),
                                                    f" (+{more} more)" if more > 0 else ""))
    for d in sorted(own):
        out.append("In this folder (%s), the project's own pages (about the work itself; not source documents): %s" % (d, ", ".join(sorted(own[d]))))
    return out


def _check_symlink_segment(base: Path, parts: tuple[str, ...]) -> bool:
    """True when any path segment below `base` exists as a symlink."""
    cur = base
    for seg in parts:
        cur = cur / seg
        try:
            if cur.is_symlink():
                return True
        except OSError:
            return True
    return False


def _has_hidden_segment(parts: tuple[str, ...]) -> bool:
    """True when any path segment is a hidden dot-entry (excluding '.' and '..')."""
    return any(seg.startswith(".") and seg not in (".", "..") for seg in parts)


def _has_symlink_at_or_into_roots(p_abs: Path, bases: list[Path]) -> bool:
    """True when `p_abs` crosses a symlink located inside/at a root, or pointing at/inside a root.
    OS symlinks strictly above all roots (e.g. /var -> /private/var) are allowed."""
    for anc in (p_abs, *p_abs.parents):
        try:
            is_link = anc.is_symlink()
        except OSError:
            return True
        if not is_link:
            continue
        try:
            par_res = anc.parent.resolve(strict=True)
        except OSError:
            par_res = None
        if par_res is not None and any(par_res == b or b in par_res.parents for b in bases):
            return True
        try:
            tgt_res = anc.resolve(strict=True)
        except OSError:
            tgt_res = None
        if tgt_res is not None and any(tgt_res == b or b in tgt_res.parents for b in bases):
            return True
    return False


def _resolve_list_subdir(
    raw_sub: str,
    folder: str,
    folder_explicit: bool,
    *,
    roots: list[Path] | None,
    out_dir: Path | None,
    fs_mod,
    from_subfolder: bool = False,
) -> tuple[list[tuple[str, Path]], str]:
    """Resolve an optional `path` / `subfolder` argument for list_documents safely."""
    if "\x00" in raw_sub:
        return [], "Refused: invalid folder path."
    norm = raw_sub.replace("\\", "/")
    if ".." in Path(norm).parts:
        return [], "Refused: path traversal ('..') is not allowed."
    exp = os.path.expanduser(raw_sub)
    is_win_abs = bool(re.match(r"^[A-Za-z]:", raw_sub))
    is_abs = os.path.isabs(exp) or norm.startswith("/") or is_win_abs
    if from_subfolder and is_abs:
        return [], "Refused: subfolder must be a relative path inside the selected folder."

    candidates: list[tuple[str, Path]] = []
    if roots is not None:
        if folder in ("documents", "all"):
            for r in roots:
                candidates.append(("documents", r.resolve()))
        if folder in ("outputs", "all") and out_dir is not None:
            o = out_dir.resolve()
            if all(p != o for _, p in candidates):
                candidates.append(("outputs", o))
    else:
        if folder in ("documents", "all"):
            for r in _allowed_roots():
                candidates.append(("documents", r.resolve()))
        if folder in ("outputs", "all"):
            o = out_dir.resolve() if out_dir is not None else _outputs_dir()
            if all(p != o for _, p in candidates):
                candidates.append(("outputs", o))
        if fs_mod.on() and (folder == "all" or not folder_explicit):
            for s in fs_mod.share_roots():
                sr = s.resolve()
                if all(p != sr for _, p in candidates):
                    candidates.append(("share", sr))

    if is_abs:
        if fs_mod.on() and roots is None:
            target = norm if (norm.startswith("/") and not os.path.isabs(exp)) else raw_sub
            p, why = fs_mod.list_reach(target)
            if p is None:
                return [], why
            return [("folder", p)], ""
        if is_win_abs:
            return [], "Refused: folder is outside the allowlisted documents folder (<HOME>/documents or CRISSA_DOCS_ROOTS)."
        p_abs = Path(norm if (norm.startswith("/") and not os.path.isabs(exp)) else exp)
        all_bases = [b for _, b in candidates]
        if _has_symlink_at_or_into_roots(p_abs, all_bases):
            return [], "Refused: symlink folders are not listed."
        matched_base = None
        rel_parts: tuple[str, ...] = ()
        for label, base in candidates:
            try:
                rel_parts = p_abs.relative_to(base).parts
                matched_base = (label, base)
                break
            except ValueError:
                continue
        if matched_base is None:
            try:
                resolved_try = p_abs.resolve(strict=True)
            except OSError:
                return [], "Refused: folder is outside the allowlisted documents folder (<HOME>/documents or CRISSA_DOCS_ROOTS)."
            for label, base in candidates:
                try:
                    resolved_try.relative_to(base)
                    matched_base = (label, base)
                    rel_parts = resolved_try.relative_to(base).parts
                    break
                except ValueError:
                    continue
            if matched_base is None:
                return [], "Refused: folder is outside the allowlisted documents folder (<HOME>/documents or CRISSA_DOCS_ROOTS)."
        label, base = matched_base
        if _has_hidden_segment(rel_parts):
            return [], "Refused: hidden folders are not listed."
        if _check_symlink_segment(base, rel_parts):
            return [], "Refused: symlink folders are not listed."
        try:
            resolved = p_abs.resolve(strict=True)
            resolved.relative_to(base)
        except (OSError, ValueError):
            return [], f"Not a folder: {raw_sub}"
        if not resolved.is_dir():
            return [], f"Not a folder: {raw_sub}"
        blocked = _is_blocked_path(resolved)
        if blocked:
            return [], blocked
        if _skill_secret(resolved):
            return [], "Refused: this folder is protected."
        return [(label, resolved)], ""

    hits: list[tuple[str, Path]] = []
    for label, base in candidates:
        tries = [norm]
        if norm.lower().startswith(label + "/"):
            rest = norm.split("/", 1)[1].strip()
            if rest:
                tries.append(rest)
        for sub in tries:
            parts = tuple(p for p in Path(sub).parts if p not in ("", "."))
            if any(p in ("/", "\\") or os.path.isabs(p) for p in parts):
                return [], "Refused: invalid folder path."
            if _has_hidden_segment(parts):
                return [], "Refused: hidden folders are not listed."
            if _check_symlink_segment(base, parts):
                return [], "Refused: symlink folders are not listed."
            cand = base.joinpath(*parts) if parts else base
            if not cand.exists():
                continue
            try:
                resolved = cand.resolve(strict=True)
                resolved.relative_to(base)
            except ValueError:
                return [], "Refused: folder is outside the allowlisted documents folder (<HOME>/documents or CRISSA_DOCS_ROOTS)."
            except OSError:
                continue
            if not resolved.is_dir():
                continue
            blocked = _is_blocked_path(resolved)
            if blocked:
                return [], blocked
            if _skill_secret(resolved):
                return [], "Refused: this folder is protected."
            if fs_mod.on() and roots is None:
                fs_mod.ensure_vault()
                if fs_mod.in_vault(resolved):
                    return [], fs_mod.vault_refusal()
                if fs_mod.office() and label != "documents" and not fs_mod.office_place_ok(resolved):
                    return [], fs_mod.OFFICE_READ_WORDS.replace("reading", "listing")
                row = fs_mod.match_row(resolved)
                if row and not fs_mod.has_yes("secret"):
                    return [], "Refused: this folder is %s; %s." % (row.get("why"), fs_mod.SECRET_YES_WORDS)
            if all(p != resolved for _, p in hits):
                hits.append((label, resolved))
            break
        if hits and folder != "all":
            break
    if not hits:
        return [], f"Not a folder: {raw_sub}"
    return hits, ""


def _run_list_inner(args: dict, *, roots: list[Path] | None = None, out_dir: Path | None = None) -> str:
    if not _is_user():
        return "list_documents works only for the person who is identified here; nothing was listed."
    a = args if isinstance(args, dict) else {}
    raw_folder = str(a.get("folder") or "").strip().lower()
    folder_explicit = bool(raw_folder)
    folder = raw_folder or "documents"
    raw_path = str(a.get("path") or "").strip()
    raw_subfolder = str(a.get("subfolder") or "").strip()
    raw_sub = raw_path or raw_subfolder
    from_subfolder = not raw_path and bool(raw_subfolder)
    if folder not in ("documents", "outputs", "all") and not raw_sub:
        return "list_documents: folder must be 'documents', 'outputs', or 'all'."
    query = str(a.get("query") or "").strip()

    areas: list[tuple[str, Path]] = []
    from . import file_skill_call as _fs
    if raw_sub:
        sub_areas, err = _resolve_list_subdir(
            raw_sub,
            folder if folder in ("documents", "outputs", "all") else "documents",
            folder_explicit,
            roots=roots,
            out_dir=out_dir,
            fs_mod=_fs,
            from_subfolder=from_subfolder,
        )
        if err:
            return err
        areas.extend(sub_areas)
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
    try:
        _proj_roots = [Path(x).resolve() for x in (roots if roots is not None else _allowed_roots())]
    except OSError:
        _proj_roots = []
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
            _pp = _project_page(full_p, _proj_roots)      # b31 12-24: a project folder's own PLAN.md / README.md says what it is
            lines.append(f"- {rel_s} | {_fmt_size(sz)} | {dt} | {full_p}" + (_project_page_mark(_pp) if _pp else ""))
        if query:                                  # part S2: the other files of each folder that held a match (names only)
            lines.extend(_siblings_lines(r, found, _proj_roots))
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
    return cap_tool_output(raw, cap, hint=("pass part (Word, text), page_start/page_end (PDF) or sheet to read further" if parts_on()
                                           else "pass page_start/page_end or sheet to read further"))
