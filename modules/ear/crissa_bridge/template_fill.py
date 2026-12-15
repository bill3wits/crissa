"""Bounded template filler: fill a local template into ONE named output folder (build 29 tools pack).

ZERO third-party Python dependencies (pure stdlib zipfile + xml.etree.ElementTree for .docx/.xlsx,
Apache-2.0 clean).

SECURITY:
  - Only the identified User may call `fill_template` (exact same `note_asker(level, user_voice)` gate
    as `update_item_call.py`).
  - NO general file writing: output is strictly confined to ONE directory (`CRISSA_TEMPLATE_OUT_DIR`,
    default `<HOME>/outputs`), plain filenames only (no slashes, no `..`, no hidden dotfiles, no symlink
    escape), and the output extension must match the template extension (cannot write `.sh`/`.py` etc.).
  - Existing files are NEVER overwritten (D-4): a taken filename is refused and the next free numbered
    name is offered.
  - Templates may only be read from allowlisted local roots (`<HOME>/documents` + `CRISSA_DOCS_ROOTS`, D-1),
    and every ZIP member is read through a capped streaming read (`read_zip_member_capped`, D-3).
  - Dark behind `CRISSA_TEMPLATE_TOOL=1` until proved on a real deal rehearsal.
"""
from __future__ import annotations

import io
import os
import re
import time
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from .home import HOME
from .local_docs import (
    MAX_FILE_BYTES,
    MAX_XML_BYTES,
    USER_LEVELS,
    cap_tool_output,
    read_zip_member_capped,
    resolve_readable_file,
)

NAME = "fill_template"
SWITCH_ENV = "CRISSA_TEMPLATE_TOOL"
OUT_DIR_ENV = "CRISSA_TEMPLATE_OUT_DIR"
TEMPLATE_EXT = (".md", ".txt", ".csv", ".tsv", ".html", ".htm", ".docx", ".xlsx")
PLACEHOLDER_RE = re.compile(r"\{\{\s*([A-Za-z0-9_.-]+)\s*\}\}")
SAFE_FILENAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.-]{0,120}$")
MAX_RESULT_CHARS = 4000

_W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_S_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"

TOOL = {
    "type": "function",
    "function": {
        "name": NAME,
        "description": (
            "Fill {{placeholder}} fields in a local template (.md, .txt, .csv, .html, .docx, or .xlsx) "
            "from the allowlisted documents folder and save the filled copy into the single configured output "
            "folder (no general file writing; existing output files are never overwritten). "
            "By default, writes nothing when any placeholder has no value (use 'Not stated' for missing facts, "
            "or pass allow_unfilled=true to write a partial copy). "
            "Pass inspect_only=true to list the template's placeholders without writing a file. "
            "Works only for the identified User."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "template_path": {"type": "string", "description": "Path to the template file"},
                "output_name": {"type": "string", "description": "Plain filename for the filled copy (no path separators)"},
                "values": {
                    "type": "object",
                    "description": "Mapping of placeholder name -> replacement text (e.g. {\"deal_name\": \"Oak Plaza\"})",
                },
                "inspect_only": {"type": "boolean", "description": "Optional: list placeholders in the template without writing"},
                "allow_unfilled": {
                    "type": "boolean",
                    "description": "Optional: set true to allow writing a partial file with unfilled placeholders (default false)",
                },
            },
            "required": ["template_path"],
        },
    },
}
GLOSS = "fill_template (fill {{placeholders}} in a .md/.txt/.docx/.xlsx template into the single output folder)"

_ASKER = {"level": None, "voice": False}

# WORK ON SCREEN (build 29 part P): the structured detail of the last call for the bridge's step event (see local_docs).
# Filled only while CRISSA_WORK_ON_SCREEN is on; the return string is never touched.
LAST_DETAIL: dict = {}
WRITTEN: dict = {}          # (review loop) the draft this call wrote: the bridge runs the exact check on it at once


def take_written() -> dict:
    d = dict(WRITTEN)
    WRITTEN.clear()
    return d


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
    return [TOOL] if on() else []


def handles(name: str) -> bool:
    return on() and str(name or "") == NAME


def note_asker(level, user_voice) -> None:
    """Called by the bridge on every turn: who is asking."""
    _ASKER["level"], _ASKER["voice"] = level, bool(user_voice)


def _is_user() -> bool:
    return _ASKER["level"] in USER_LEVELS and bool(_ASKER["voice"])


def output_dir(env=None) -> Path:
    e = os.environ if env is None else env
    raw = str(e.get(OUT_DIR_ENV) or "").strip()
    base = Path(raw).expanduser() if raw else (Path(HOME) / "outputs")
    return base.resolve()


def _validate_output_path(out_root: Path, output_name: str, template_ext: str) -> tuple[Path | None, str]:
    name = str(output_name or "").strip()
    if not name:
        return None, "fill_template needs an output_name (plain filename, no folders)."
    if "/" in name or "\\" in name or ".." in name or name.startswith("."):
        return None, "Refused: output_name must be a plain filename inside the single output folder (no paths or '..')."
    if not SAFE_FILENAME_RE.match(name):
        return None, "Refused: output_name contains unsupported characters."
    if not name.lower().endswith(template_ext):
        name = name + template_ext
    out_root.mkdir(parents=True, exist_ok=True)
    if out_root.is_symlink():
        return None, "Refused: output folder cannot be a symlink."
    candidate = (out_root / name).resolve()
    try:
        candidate.relative_to(out_root.resolve())
    except ValueError:
        return None, "Refused: output path escapes the configured output folder."
    return candidate, ""


def _replace_text(text: str, values: dict[str, str], found: set[str], replaced: set[str]) -> str:
    def _sub(m: re.Match[str]) -> str:
        key = m.group(1)
        found.add(key)
        if key in values:
            replaced.add(key)
            return values[key]
        return m.group(0)
    return PLACEHOLDER_RE.sub(_sub, text)


_OWN: dict = {}                                      # files this process wrote: {path: (time, job epoch)}
OWN_WINDOW_S = 600.0


def one_pair_on() -> bool:
    return str(os.environ.get("CRISSA_FILL_ONE_PAIR", "1")).strip().lower() not in ("0", "false", "no", "off", "")


def _epoch() -> int:
    try:
        from . import job_hold
        return int(job_hold._EPOCH["n"])
    except Exception:  # noqa: BLE001
        return 0


def _is_own(dst: Path) -> bool:
    t = _OWN.get(str(dst))
    return bool(t and time.time() - t[0] <= OWN_WINDOW_S and t[1] == _epoch())


def _drop_pair(out_root: Path, dst: Path) -> None:
    """This job's own earlier draft, its record and its checked copy (with its record) are replaced, nothing else."""
    from . import review_call, review_stamp
    stem = dst.name[: -len(dst.suffix)] if dst.suffix else dst.name
    victims = [dst, review_call.record_path(dst)]
    chk = out_root / review_stamp.tag_name(dst.name, "CHECKED")
    victims += [chk, review_call.record_path(chk)]
    for v in victims:
        try:
            if v.is_file() and v.parent == out_root:
                v.unlink()
        except OSError:
            pass
    _OWN.pop(str(dst), None)


def _next_free_name(out_root: Path, dst: Path) -> str:
    """Return the next unused numbered filename beside dst inside out_root (e.g. oak-brief-2.md)."""
    stem = dst.stem
    ext = dst.suffix
    m = re.match(r"^(.*)-(\d+)$", stem)
    base, n = (m.group(1), int(m.group(2)) + 1) if m else (stem, 2)
    while (out_root / f"{base}-{n}{ext}").exists():
        n += 1
    return f"{base}-{n}{ext}"


def _serialize_preserving_ns(raw_xml: bytes, root: ET.Element) -> bytes:
    """Serialize an ElementTree preserving original XML namespace prefixes (skipping reserved ns<N> prefixes)."""
    for _, (prefix, uri) in ET.iterparse(io.BytesIO(raw_xml), events=("start-ns",)):
        try:
            ET.register_namespace(prefix, uri)
        except ValueError:
            continue
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _fill_docx(src: Path, dst: Path | None, values: dict[str, str]) -> tuple[set[str], set[str]]:
    found: set[str] = set()
    replaced: set[str] = set()
    with zipfile.ZipFile(src, "r") as zin:
        if "word/document.xml" not in zin.namelist():
            raise ValueError("Not a valid .docx template (missing word/document.xml)")
        members: dict[str, bytes] = {}
        total_read = 0
        for info in zin.infolist():
            is_target_xml = info.filename.startswith("word/") and info.filename.endswith(".xml") and (
                info.filename == "word/document.xml"
                or info.filename.startswith("word/header")
                or info.filename.startswith("word/footer")
            )
            limit = MAX_XML_BYTES if is_target_xml else MAX_FILE_BYTES
            data = read_zip_member_capped(zin, info.filename, limit)
            total_read += len(data)
            if total_read > MAX_FILE_BYTES:
                raise ValueError(f"ZIP archive uncompressed size exceeds {MAX_FILE_BYTES} bytes")
            if is_target_xml:
                root = ET.fromstring(data)
                changed = False
                # Coalesce split runs inside each paragraph when placeholders exist
                for p in root.iter(f"{_W_NS}p"):
                    t_elems = list(p.iter(f"{_W_NS}t"))
                    if not t_elems:
                        continue
                    joined = "".join(el.text or "" for el in t_elems)
                    if "{{" not in joined:
                        continue
                    new_text = _replace_text(joined, values, found, replaced)
                    if new_text != joined:
                        t_elems[0].text = new_text
                        t_elems[0].set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                        for extra in t_elems[1:]:
                            extra.text = ""
                        changed = True
                if changed:
                    data = _serialize_preserving_ns(data, root)
            members[info.filename] = data
        if dst is not None:
            with zipfile.ZipFile(dst, "w", compression=zipfile.ZIP_DEFLATED) as zout:
                for fname, payload in members.items():
                    zout.writestr(fname, payload)
    return found, replaced


def _fill_xlsx(src: Path, dst: Path | None, values: dict[str, str]) -> tuple[set[str], set[str]]:
    found: set[str] = set()
    replaced: set[str] = set()
    with zipfile.ZipFile(src, "r") as zin:
        if "xl/workbook.xml" not in zin.namelist():
            raise ValueError("Not a valid .xlsx template (missing xl/workbook.xml)")
        members: dict[str, bytes] = {}
        total_read = 0
        for info in zin.infolist():
            is_target_xml = info.filename == "xl/sharedStrings.xml" or (
                info.filename.startswith("xl/worksheets/") and info.filename.endswith(".xml")
            )
            limit = MAX_XML_BYTES if is_target_xml else MAX_FILE_BYTES
            data = read_zip_member_capped(zin, info.filename, limit)
            total_read += len(data)
            if total_read > MAX_FILE_BYTES:
                raise ValueError(f"ZIP archive uncompressed size exceeds {MAX_FILE_BYTES} bytes")
            if is_target_xml:
                root = ET.fromstring(data)
                changed = False
                if info.filename == "xl/sharedStrings.xml":
                    for si in root.findall(f"./{_S_NS}si"):
                        t_elems = list(si.iter(f"{_S_NS}t"))
                        if not t_elems:
                            continue
                        joined = "".join(el.text or "" for el in t_elems)
                        if "{{" not in joined:
                            continue
                        new_text = _replace_text(joined, values, found, replaced)
                        if new_text != joined:
                            t_elems[0].text = new_text
                            for extra in t_elems[1:]:
                                extra.text = ""
                            changed = True
                else:
                    for c_el in root.iter(f"{_S_NS}c"):
                        if c_el.attrib.get("t") == "inlineStr":
                            t_elems = list(c_el.iter(f"{_S_NS}t"))
                            if not t_elems:
                                continue
                            joined = "".join(el.text or "" for el in t_elems)
                            if "{{" not in joined:
                                continue
                            new_text = _replace_text(joined, values, found, replaced)
                            if new_text != joined:
                                t_elems[0].text = new_text
                                for extra in t_elems[1:]:
                                    extra.text = ""
                                changed = True
                if changed:
                    data = _serialize_preserving_ns(data, root)
            members[info.filename] = data
        if dst is not None:
            with zipfile.ZipFile(dst, "w", compression=zipfile.ZIP_DEFLATED) as zout:
                for fname, payload in members.items():
                    zout.writestr(fname, payload)
    return found, replaced


def _fill_text(src: Path, dst: Path | None, values: dict[str, str]) -> tuple[set[str], set[str]]:
    found: set[str] = set()
    replaced: set[str] = set()
    raw = src.read_text(encoding="utf-8", errors="replace")
    rendered = _replace_text(raw, values, found, replaced)
    if dst is not None:
        dst.write_text(rendered, encoding="utf-8")
    return found, replaced


def _run_inner(name: str, args: dict, *, roots: list[Path] | None = None, out_dir: Path | None = None) -> str:
    if not _is_user():
        return "fill_template works only for the person who is identified here; nothing was written."
    a = args if isinstance(args, dict) else {}
    src, err = resolve_readable_file(str(a.get("template_path") or ""), roots=roots)
    if err or src is None:
        return err
    ext = src.suffix.lower()
    if ext not in TEMPLATE_EXT:
        return f"Unsupported template type {ext!r}. Supported: {', '.join(TEMPLATE_EXT)}"

    raw_vals = a.get("values") or {}
    if not isinstance(raw_vals, dict):
        return "fill_template: values must be a JSON object mapping placeholder names to strings."
    values = {
        str(k).strip(): str(v)
        for k, v in raw_vals.items()
        if str(k).strip() and v is not None and str(v).strip() != ""
    }
    inspect_only = bool(a.get("inspect_only", False))
    allow_unfilled = bool(a.get("allow_unfilled", False))

    filler = _fill_docx if ext == ".docx" else (_fill_xlsx if ext == ".xlsx" else _fill_text)
    if inspect_only:
        found, _ = filler(src, None, {})
        if _detail_on():
            LAST_DETAIL.update(ok=bool(found), inspect_only=True, template=src.name, placeholders=sorted(found))
        if not found:
            return f"Template {src.name} has no {{{{placeholder}}}} fields."
        return f"Template {src.name} placeholders ({len(found)}): " + ", ".join(sorted(found))

    out_root = out_dir.resolve() if out_dir is not None else output_dir()
    dst, oerr = _validate_output_path(out_root, str(a.get("output_name") or ""), ext)
    if oerr or dst is None:
        return oerr
    from . import review_call, review_stamp
    review = review_call.loop_on()                        # (build 29 review loop) a filled file is born DRAFT
    if review and one_pair_on():
        # (14 Dec live run 2, CRISSA_FILL_ONE_PAIR) ONE clean pair per job: a name that ends in -DRAFT / -CHECKED has the stamp stripped
        # and DRAFT put on; a re-fill of this job's OWN draft replaces it (and its record and its CHECKED copy); a file of an earlier
        # job or one the person made keeps its place and the new one takes the collision number BEFORE the stamp (name-2-DRAFT.xlsx)
        dst = dst.with_name(review_stamp.tag_name(dst.name, "DRAFT"))
        if dst.exists() and _is_own(dst):
            _drop_pair(out_root, dst)
        elif dst.exists():
            base = review_stamp.tag_name(dst.name, "DRAFT")[: -len("-DRAFT" + dst.suffix)]
            m = re.match(r"^(.*)-(\d+)$", base)
            stem, n = (m.group(1), int(m.group(2)) + 1) if m else (base, 2)
            while any((out_root / f"{stem}-{n}-{t}{dst.suffix}").exists() for t in ("DRAFT", "CHECKED")):
                n += 1
            dst = out_root / f"{stem}-{n}-DRAFT{dst.suffix}"
    elif review and not review_stamp.tag_of(dst.name):
        dst = dst.with_name(review_stamp.tag_name(dst.name, "DRAFT"))
    if dst.exists():
        free_name = _next_free_name(out_root, dst)
        return (
            f"Refused: {dst.name} already exists in {out_root}; existing files are never overwritten. "
            f"Next free name: {free_name}"
        )

    if not allow_unfilled:
        pre_found, pre_replaced = filler(src, None, values)
        pre_missing = sorted(pre_found - pre_replaced)
        if pre_missing:
            return (
                f"Nothing written: {len(pre_missing)} of {len(pre_found)} placeholder(s) have no value: "
                f"{', '.join(pre_missing)}. Supply a value for each (use 'Not stated' when absent from the "
                f"documents) and call fill_template again, or pass allow_unfilled=true to write a partial copy."
            )

    found, replaced = filler(src, dst, values)
    _OWN[str(dst)] = (time.time(), _epoch())
    missing = sorted(found - replaced)
    stamp_note = ""
    banner = ""
    if review:
        stamp_note, banner = _draft_it(dst, src, values, replaced)
    if _detail_on():
        LAST_DETAIL.update(ok=True, written=True, template=src.name, output=dst.name, filled=len(replaced),
                           found=len(found), missing=missing, banner=banner,
                           fields=[{"name": k, "value": values[k]} for k in sorted(replaced) if k in values])
    msg = f"Wrote {dst} (filled {len(replaced)} of {len(found)} placeholder(s): {', '.join(sorted(replaced)) or 'none'})."
    if missing:
        msg += f" Still unfilled: {', '.join(missing)}."
    return msg + stamp_note


def _draft_it(dst: Path, src: Path, values: dict, replaced: set) -> tuple[str, str]:
    """(note for the result line, banner text): the DRAFT stamp inside the file, and the record file beside it."""
    from . import review_call, review_ledger, review_stamp
    note = ""
    try:
        data, where = review_stamp.stamp_bytes(dst.read_bytes(), dst.suffix, review_stamp.DRAFT_TEXT)
        dst.write_bytes(data)            # our own file, written a moment ago: the stamp goes in the same bytes
    except Exception as exc:  # noqa: BLE001
        where = "not stamped inside (%s)" % type(exc).__name__
    try:
        snap = review_ledger.snapshot()
        import time
        rec = {"template": src.name, "output": dst.name, "status": "DRAFT", "made_at": time.time(), "reviews": 0,
               "fields": [{"name": k, "value": values[k]} for k in sorted(replaced) if k in values],
               "reads": snap["reads"], "calcs": snap["calcs"]}
        import json
        with open(review_call.record_path(dst), "x", encoding="utf-8") as f:
            json.dump(rec, f, indent=1)
        WRITTEN.update(name=dst.name, out_dir=str(dst.parent))
        note = (f" It is a DRAFT (stamp: {where}). The check of every figure runs by itself right after this line and its "
                "result follows; say plainly that the file is a draft until it is checked.")
    except Exception:  # noqa: BLE001
        note = " It is a DRAFT (no record file could be written, so it cannot be checked)."
    return note, review_stamp.DRAFT_TEXT


def run(name: str, args: dict, *, roots: list[Path] | None = None, out_dir: Path | None = None) -> str:
    """One call. Never raises; every return path passes through cap_tool_output (D-5)."""
    LAST_DETAIL.clear()
    WRITTEN.clear()
    try:
        raw = _run_inner(name, args, roots=roots, out_dir=out_dir)
    except Exception as exc:  # noqa: BLE001
        raw = f"fill_template stopped: {exc}"
    return cap_tool_output(raw, MAX_RESULT_CHARS)
