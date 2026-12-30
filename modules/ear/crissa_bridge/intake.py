"""THE FILE INTAKE (build 30, T8; his YES 12-16, share PROCEDURE-20261216-file-intake.md): how a file enters Crissa.

His words 12-16: "converted with macros off, or refused if they link out. agree please document that as good file intake procedure."
THE RULE: Crissa READS a file. Nothing in a file RUNS (no macro, script, link, embedded object or query), and nothing in it reaches
outside this computer. A file that would need either is converted with macros off, or refused, and the User is told why.

What this module adds to the build 29 steps (BUILT there: where from, size caps, scan_outside for .xlsx, the LibreOffice fence):
  2  WHAT TYPE, FROM THE BYTES: a .pdf must start %PDF-; an .xlsx / .docx / .pptx must be a zip holding its own main part
     (xl/workbook.xml, word/document.xml, ppt/presentation.xml); an .xls must be an OLE2 compound file; a text file must hold no
     NUL bytes. A name that lies about its bytes (an .exe called deal.pdf, a .docm called .docx) is REFUSED.
  4  REACHES OUTSIDE OR CARRIES CODE:
     .xlsx  xlsx_fresh.scan_outside (built 29): found = read as plain cells only, LibreOffice never opens it (as before);
     .docx / .pptx  the same scan for their parts: external relationships that are not plain hyperlinks (a linked template, a
            linked picture, a linked object: Word fetches those on open), embedded objects, macros, ActiveX: found = read as
            plain text only (this reader is plain XML: it runs nothing) and the User is told which part reached outside;
     .xls   cannot be scanned like a zip: converted on a COPY by LibreOffice in the 29 fence (scratch profile, macros off,
            links never updated, no network by bwrap), then the converted .xlsx is scanned; anything found = REFUSED.
            Behind CRISSA_INTAKE_XLS (default off); off, or no LibreOffice / no network fence here = refused with the reason;
     .pdf   JavaScript, launch actions, embedded files, forms that submit are never run (pdftotext reads text only); now
            the read-out SAYS so when a PDF carries them.
  8  THE RECORD: one line per intake in <state home>/logs/intake.jsonl: time, file, type by bytes, size, what step 4 found,
     the verdict (read / text only / converted / refused). In Office with a document open the line keeps its shape: no file name.

GATE: CRISSA_INTAKE = report (default: everything is recorded and said, nothing more is refused than in build 29: house rule,
a new gate arms report-only) | enforce (a lying type or a refused .xls is refused) | off (no check, no record).
Pure Python + the 29 LibreOffice fence. No network.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import time
import zipfile
from pathlib import Path

GATE_ENV = "CRISSA_INTAKE"
XLS_ENV = "CRISSA_INTAKE_XLS"
MODES = ("report", "enforce", "off")
TEXT_EXT = (".csv", ".tsv", ".txt", ".md", ".json", ".yaml", ".yml", ".eml")
MAIN_PART = {".xlsx": "xl/workbook.xml", ".docx": "word/document.xml", ".pptx": "ppt/presentation.xml"}
OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
PDF_SCAN_BYTES = 50 * 1024 * 1024
READ, TEXT_ONLY, CONVERTED, REFUSED = "read", "text only", "converted", "refused"

_OFFICE_BAD_MEMBER = re.compile(r"(^|/)(vbaProject\.bin$|vbaData\.xml$|embeddings/|activeX/|oleObject\d*\.bin$|customUI/|"
                                r"externalLinks/|connections\.xml$|queryTables/|macrosheets/|dialogsheets/)", re.I)
_REL = re.compile(rb"<Relationship\b[^>]*>", re.I)
_PDF_TOKENS = ((rb"/JavaScript\b", "JavaScript"), (rb"/JS\b", "JavaScript"), (rb"/Launch\b", "a launch action"),
               (rb"/EmbeddedFiles?\b", "attached files"), (rb"/RichMedia\b", "embedded media"), (rb"/XFA\b", "an XFA form"),
               (rb"/SubmitForm\b", "a form that submits"), (rb"/ImportData\b", "a data import"),
               (rb"/GoToR\b", "a link to another file"))


def mode(env=None) -> str:
    e = os.environ if env is None else env
    v = str(e.get(GATE_ENV) or "report").strip().lower()
    return v if v in MODES else "report"


def xls_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(XLS_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


# ------------------------------------------------------------------ step 2: the type, from the bytes
def sniff(path: Path) -> str:
    """What the bytes are: pdf | zip | ole | text | binary | empty."""
    try:
        with open(path, "rb") as f:
            head = f.read(8192)
    except OSError:
        return "unreadable"
    if not head:
        return "empty"
    if head.startswith(b"%PDF-") or head[:1024].find(b"%PDF-") != -1:
        return "pdf"
    if head.startswith(b"PK\x03\x04"):
        return "zip"
    if head.startswith(OLE_MAGIC):
        return "ole"
    if b"\x00" in head and not (head.startswith(b"\xff\xfe") or head.startswith(b"\xfe\xff")):
        return "binary"
    return "text"


def type_problem(path: Path, kind: str) -> str:
    """'' when the bytes are what the name says; else the plain reason."""
    ext = path.suffix.lower()
    if kind in ("unreadable",):
        return "it cannot be read"
    if ext == ".pdf":
        return "" if kind == "pdf" else "its name says PDF but its bytes are %s" % _kind_words(kind)
    if ext in MAIN_PART:
        if kind != "zip":
            return "its name says %s but its bytes are %s" % (ext, _kind_words(kind))
        try:
            with zipfile.ZipFile(path) as zf:
                names = set(zf.namelist())
                ct = zf.read("[Content_Types].xml")[:200000] if "[Content_Types].xml" in names else b""
        except (zipfile.BadZipFile, OSError, KeyError):
            return "its name says %s but it is a broken zip" % ext
        if MAIN_PART[ext] not in names:
            other = next((e for e, m in MAIN_PART.items() if m in names), "")
            return "its name says %s but it holds %s" % (ext, ("a " + other + " document") if other else "no document part")
        if b"macroEnabled" in ct:
            return "its name says %s but it is a macro-enabled document" % ext
        return ""
    if ext == ".xls":
        if kind == "zip":
            return "its name says .xls but it is a newer zip workbook (rename it .xlsx)"
        return "" if kind == "ole" else "its name says .xls but its bytes are %s" % _kind_words(kind)
    if ext in TEXT_EXT:
        return "" if kind in ("text", "empty") else "its name says %s but its bytes are %s" % (ext, _kind_words(kind))
    return ""


def _kind_words(kind: str) -> str:
    return {"pdf": "a PDF", "zip": "a zip archive", "ole": "an old Office (OLE) file", "text": "plain text",
            "binary": "a program or other binary file", "empty": "empty"}.get(kind, kind)


# ------------------------------------------------------------------ step 4: reaches outside or carries code
def scan_office(path: Path) -> list:
    """.docx / .pptx: why this file could reach outside or run something when an office program opens it; [] = nothing."""
    why: list = []
    try:
        with zipfile.ZipFile(path) as zf:
            for info in zf.infolist():
                n = info.filename
                if _OFFICE_BAD_MEMBER.search(n):
                    why.append("it carries %s" % n)
                if n.endswith(".rels") and info.file_size <= 5 * 1024 * 1024:
                    for m in _REL.findall(zf.read(n)):
                        if b'TargetMode="External"' in m and not re.search(rb'Type="[^"]*/hyperlink"', m):
                            t = re.search(rb'Type="[^"]*/([A-Za-z]+)"', m)
                            why.append("it links outside (%s, in %s)" % (t.group(1).decode() if t else "a link", n))
                            break
    except Exception as ex:  # noqa: BLE001 - what cannot be scanned is not trusted
        why.append("it could not be scanned (%s)" % type(ex).__name__)
    return _dedupe(why)


def scan_xlsx(path: Path) -> list:
    from . import xlsx_fresh
    from .local_docs import _read_zip_member
    try:
        with zipfile.ZipFile(path) as zf:
            return list(xlsx_fresh.scan_outside(zf, _read_zip_member))
    except Exception as ex:  # noqa: BLE001
        return ["it could not be scanned (%s)" % type(ex).__name__]


def scan_pdf(path: Path) -> list:
    """What a PDF carries that is never run here (pdftotext reads text only); [] = nothing."""
    try:
        with open(path, "rb") as f:
            raw = f.read(PDF_SCAN_BYTES)
    except OSError:
        return []
    return _dedupe(["it carries %s (not run)" % w for pat, w in _PDF_TOKENS if re.search(pat, raw)])


def _dedupe(xs: list) -> list:
    out = []
    for x in xs:
        if x not in out:
            out.append(x)
    return out[:6]


# ------------------------------------------------------------------ .xls: converted on a copy in the 29 fence
def convert_xls(path: Path, out_dir: Path) -> tuple[Path | None, str]:
    """(the converted .xlsx in out_dir, '') or (None, reason). LibreOffice headless on a COPY, the 29 scratch profile (macros off,
    links never updated), no network (bwrap) or not at all."""
    import shutil
    import subprocess
    from . import xlsx_fresh
    exe = xlsx_fresh.soffice_path()
    if not exe:
        return None, "LibreOffice is not installed here"
    pre = xlsx_fresh.no_network_prefix()
    if not pre:
        return None, "no network fence (bwrap) on this computer, so LibreOffice is not started"
    t = Path(tempfile.mkdtemp(prefix="crissa-xls-", dir=str(out_dir)))
    (t / "in").mkdir()
    (t / "out").mkdir()
    prof = t / "lo-profile" / "user"
    prof.mkdir(parents=True)
    (prof / "registrymodifications.xcu").write_text(xlsx_fresh._XCU, encoding="utf-8")
    src = t / "in" / "book.xls"
    shutil.copyfile(path, src)
    env = {"PATH": os.environ.get("PATH", ""), "HOME": str(t), "LANG": "C.UTF-8"}
    try:
        r = subprocess.run(pre + ["--tmpfs", "/tmp", "--bind", str(t), str(t), exe, "-env:UserInstallation=file://" + str(t / "lo-profile"),
                                  "--headless", "--norestore", "--nolockcheck", "--convert-to", "xlsx:Calc MS Excel 2007 XML",
                                  "--outdir", str(t / "out"), str(src)],
                           capture_output=True, text=True, timeout=xlsx_fresh.LO_TIMEOUT_S, env=env, cwd=str(t))
    except Exception as ex:  # noqa: BLE001
        return None, "LibreOffice failed (%s)" % type(ex).__name__
    out = t / "out" / "book.xlsx"
    if r.returncode != 0 or not out.is_file() or out.stat().st_size > 64 * 1024 * 1024:
        return None, "LibreOffice could not convert the file"
    return out, ""


# ------------------------------------------------------------------ the one call
def check(path: Path, env=None) -> dict:
    """{'kind', 'ext', 'size', 'found': [...], 'verdict': read | text only | refused | convert, 'why', 'note'}.
    'note' is the sentence the read-out carries ('' = nothing to say). Never raises."""
    p = Path(path)
    ext = p.suffix.lower()
    try:
        size = p.stat().st_size
    except OSError:
        size = -1
    kind = sniff(p)
    res = {"kind": kind, "ext": ext, "size": size, "found": [], "verdict": READ, "why": "", "note": ""}
    bad = type_problem(p, kind)
    if bad:
        res.update(verdict=REFUSED, why=bad, note="Refused at intake: %s. Nothing in it was read." % bad)
        return res
    if ext == ".xls":
        res.update(verdict="convert")
        return res
    if ext == ".xlsx":
        res["found"] = scan_xlsx(p)
    elif ext in (".docx", ".pptx"):
        res["found"] = scan_office(p)
    elif ext == ".pdf":
        res["found"] = scan_pdf(p)
    if res["found"]:
        what = "; ".join(res["found"][:3])
        res["verdict"] = TEXT_ONLY
        res["note"] = ("Intake: %s. It was read as plain %s only; nothing in it ran and nothing reached outside."
                       % (what, "cells" if ext == ".xlsx" else "text"))
    return res


def record(res: dict, path: Path, *, verdict: str = "") -> None:
    """One line in <state home>/logs/intake.jsonl. In Office with a document open: no file name (shape only). Never raises."""
    try:
        from .home import HOME
        office = False
        try:
            from . import office_clean
            office = bool(office_clean.active())
        except Exception:  # noqa: BLE001 - unreadable: keep the shape only (fail closed)
            office = True
        row = {"ts": round(time.time(), 3), "kind": res.get("kind"), "ext": res.get("ext"), "size": res.get("size"),
               "found": list(res.get("found") or [])[:6], "verdict": verdict or res.get("verdict"), "why": res.get("why") or ""}
        if not office:
            row["file"] = Path(path).name
        d = Path(HOME) / "logs"
        d.mkdir(parents=True, exist_ok=True)
        with open(d / "intake.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(row, sort_keys=True) + "\n")
    except Exception:  # noqa: BLE001 - a record never costs a read
        pass


def gate(path: Path, env=None) -> tuple[str, str, Path | None]:
    """The read door's call: (action, sentence, path_to_read). action: 'read' (path_to_read = the file, or the converted copy for an
    .xls) | 'refuse' (sentence = why) . With the gate in report, nothing is refused that build 29 read (a lying name is said, then
    read as build 29 did); an .xls that cannot be converted is refused in every mode (build 29 never read one)."""
    m = mode(env)
    p = Path(path)
    if m == "off":
        return "read", "", p
    res = check(p, env)
    if res["verdict"] == REFUSED:
        record(res, p, verdict=REFUSED if m == "enforce" else "read (report: would refuse)")
        if m == "enforce":
            return "refuse", res["note"], None
        return "read", "Intake (report only): %s." % res["why"], p
    if res["verdict"] == "convert":
        if not xls_on(env):
            res.update(why="an old .xls workbook is read only when its conversion is on (CRISSA_INTAKE_XLS)")
            record(res, p, verdict=REFUSED)
            return "refuse", "Refused at intake: %s. Save it as .xlsx and it reads." % res["why"], None
        out, why = convert_xls(p, Path(tempfile.gettempdir()))
        if out is None:
            res.update(why=why)
            record(res, p, verdict=REFUSED)
            return "refuse", "Refused at intake: the old .xls workbook could not be converted safely (%s)." % why, None
        found = scan_xlsx(out)
        if found:
            cleanup(out, p)
            res.update(found=found, why="the converted copy %s" % "; ".join(found[:3]))
            record(res, p, verdict=REFUSED)
            return "refuse", "Refused at intake: %s. Nothing in it was read." % res["why"], None
        record(res, p, verdict=CONVERTED)
        return "read", "Intake: an old .xls workbook, converted on a copy with macros off and no network; the original is untouched.", out
    record(res, p)
    return "read", res["note"], p


def cleanup(read_path: Path | None, original: Path) -> None:
    """Remove a converted copy's scratch folder (crissa-xls-*) once it is read; the original is never touched. Never raises."""
    try:
        import shutil
        if read_path is None or Path(read_path) == Path(original):
            return
        for anc in Path(read_path).parents:
            if anc.name.startswith("crissa-xls-"):
                shutil.rmtree(anc, ignore_errors=True)
                return
    except Exception:  # noqa: BLE001
        pass
