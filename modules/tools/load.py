"""The tools pack on load: insert the index schema, and say what a serve would cover.

Same shape as the kit's own modules (knowledge, presence): an install writes a record under the state home, and a
serve starts only once that record is there. This pack's database is the keyword index her recall already uses
(<home>/memory/index.db, the same two tables as modules/ear/crissa_bridge/own_tools.py). Loading the pack inserts
that schema. It does not re-read her files, and it does not start a process.

CUA and the knowledge lane are named here so the routine has their places. Knowledge is the kit's own lane
(crissa-knowledge.py --install, then the launcher). CUA has no install record yet, so it is not started.
"""
from __future__ import annotations

import json
import re
import sqlite3
import time
from pathlib import Path

# The two statements own_tools._db() runs. Kept here so a pack load creates the file before the first recall.
SCHEMA = """
CREATE TABLE IF NOT EXISTS files(path TEXT PRIMARY KEY, mtime REAL, kind TEXT);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks USING fts5(path UNINDEXED, kind UNINDEXED, title, body);
"""

# name, whether this routine launches it, when, the one line a person reads
SERVE = (
    ("index", False, "on load",
     "the tools index (memory/index.db). The schema is inserted when the pack loads. No process."),
    ("knowledge", False, "when installed",
     "the kit's knowledge lane. crissa-knowledge.py --install writes its record; the launcher serves it."),
    ("cua", False, "when installed",
     "computer use. Not started: this pack has no install record for it yet."),
)


def _record(home: Path) -> dict:
    knowledge = (home / "knowledge" / "install.json").is_file()
    cua = (home / "cua" / "install.json").is_file()
    installed = {"index": (home / "memory" / "index.db").is_file(), "knowledge": knowledge, "cua": cua}
    return {
        "ok": True,
        "schema": "tools-index/1",
        "database": "memory/index.db",
        "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "serves": [{"name": n, "installed": installed[n], "starts": False, "when": when, "line": line}
                   for n, _launch, when, line in SERVE],
    }


_SKILL_NAME = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?$")
_SHIPPED_SKILLS = Path(__file__).resolve().parents[1] / "ear" / "skills"
_CATALOG = "tools-catalog.md"


def _skill_bits(root: Path) -> list:
    """Name and description from each real SKILL.md under root. Symlinks are skipped. At most 12."""
    out = []
    try:
        if root.is_symlink() or not root.is_dir():
            return out
        dirs = sorted(p for p in root.iterdir() if p.is_dir() and not p.is_symlink())
    except OSError:
        return out
    for d in dirs:
        if len(out) >= 12:
            break
        f = d / "SKILL.md"
        try:
            if f.is_symlink() or not f.is_file() or f.stat().st_size > 16 * 1024:
                continue
            lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        if not lines or lines[0].strip() != "---":
            continue
        name, desc = "", ""
        for ln in lines[1:40]:
            if ln.strip() == "---":
                break
            if ln.startswith("name:"):
                name = " ".join(ln.split(":", 1)[1].strip().strip("\"'").split())
            elif ln.startswith("description:"):
                desc = " ".join(ln.split(":", 1)[1].strip().strip("\"'").split())
        if name == d.name and _SKILL_NAME.match(name) and desc:
            out.append("%s: %s" % (name, desc[:300]))
    return out


def _catalog_text(home: Path) -> str:
    """The tools list and the skills found here, for the index Crissa's recall reads.

    ONE SOURCE (12-18): the list is the kit's own, built from the tool manifests (lib/crissa_manual.catalog_text), the same text
    the manual writes to the same file; the five-tool line below is only the fallback when that library is not there."""
    try:
        import sys
        lib = str(Path(__file__).resolve().parents[2] / "lib")
        if lib not in sys.path:
            sys.path.insert(0, lib)
        import crissa_manual
        text = crissa_manual.catalog_text(Path(__file__).resolve().parents[2], home)
        if text.strip() and "Tools (" in text:
            return text
    except Exception:  # noqa: BLE001
        pass
    mine = _skill_bits(home / "skills")
    have = {s.split(":", 1)[0] for s in mine}
    shipped = [s for s in _skill_bits(_SHIPPED_SKILLS) if s.split(":", 1)[0] not in have]
    skills = (mine + shipped)[:12]
    lines = [
        "Tools: recall, read_source, remember, add_document, web_read.",
        "Crissa Tools uses Crissa's connection.",
        "Krew's skills stack on Crissa. Krew uses the Crew model from the Core tab when one is assigned, "
        "and Crissa's connection when it is not.",
    ]
    if skills:
        lines.append("Skills: " + " | ".join(skills) + ".")
    return "\n".join(lines) + "\n"


def _under_home(home: Path, path: Path) -> bool:
    try:
        path.resolve().relative_to(home.resolve())
    except (OSError, ValueError):
        return False
    return True


def _seed_catalog(home: Path, con) -> None:
    """One catalog row in the index, and the same words in memory/docs so a later recall keeps them.
    A symlink is left alone, so the words stay inside this home."""
    text = _catalog_text(home)
    dest = home / "memory" / "docs" / _CATALOG
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        return
    if dest.is_symlink() or dest.parent.is_symlink() or (home / "memory").is_symlink() or not _under_home(home, dest.parent):
        return
    try:
        if not dest.is_file() or dest.read_text(encoding="utf-8") != text:
            dest.write_text(text, encoding="utf-8")
    except OSError:
        return
    if dest.is_symlink() or not _under_home(home, dest):
        return
    path = str(dest.resolve())
    con.execute("DELETE FROM chunks WHERE path = ? OR title = ?", (path, "Crissa tools"))
    con.execute("DELETE FROM files WHERE path = ?", (path,))
    con.execute("INSERT INTO chunks(path, kind, title, body) VALUES (?,?,?,?)",
                (path, "document", "Crissa tools", text[:1200]))
    con.execute("INSERT OR REPLACE INTO files(path, mtime, kind) VALUES (?,?,?)",
                (path, dest.stat().st_mtime, "document"))


def ensure(home) -> dict:
    """Insert the index schema under `home`, and a catalog of the tools and skills. Idempotent. Starts nothing."""
    home = Path(home)
    db = home / "memory" / "index.db"
    created = not db.is_file()
    db.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(db), timeout=5.0)
    try:
        con.executescript(SCHEMA)
        _seed_catalog(home, con)
        con.commit()
    finally:
        con.close()
    rec_path = home / "tools" / "install.json"
    wrote = created or not rec_path.is_file()
    if wrote:
        rec_path.parent.mkdir(parents=True, exist_ok=True)
        rec_path.write_text(json.dumps(_record(home), indent=1) + "\n", encoding="utf-8")
    out = _record(home)
    out["created"] = created
    out["record"] = "tools/install.json" if wrote or rec_path.is_file() else ""
    return out


def routine(home) -> dict:
    """The install-and-serve list. `starts` is false for every row: this function launches nothing."""
    return _record(Path(home))
